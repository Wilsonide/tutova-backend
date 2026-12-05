import uuid
from datetime import date, datetime, timezone

from fastapi import (
    APIRouter,
    BackgroundTasks,
    Header,
    HTTPException,
    Query,
    Request,
    status,
)
from pydantic import BaseModel, Field
from app.core.config import settings
from sqlalchemy import or_, select

from app.core.dependencies import (
    CurrentUser,
    DBSession,
    RequireBookingAdmin,
    RequireTutor,
)
from app.domain.payments.models.payment import Payment
from app.domain.payments.models.payout import (
    PaymentRefund,
    PayoutRecipient,
    TutorPayout,
    BusinessPayoutConfiguration,
)
from app.domain.payments.schemas.payment import (
    PaymentCheckoutResponse,
    PaymentResponse,
    PayoutEligibleResponse,
    PayoutRecipientCreate,
    PayoutRecipientResponse,
    PayoutResponse,
    RefundCreate,
    RefundResponse,
    TutorEarningsSummary,
)
from app.domain.payments.services.payment_service import PaymentService
from app.domain.session_bookings.schemas.booking import BookingCreate
from app.domain.tutors.models.tutor_profile import TutorProfile

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.post(
    "/bookings/{booking_id}/initialize",
    response_model=PaymentCheckoutResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initialize_booking_payment(
    booking_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    payment = await PaymentService(db).initialize_booking_payment(
        current_user, booking_id, idempotency_key
    )
    return PaymentCheckoutResponse(
        payment_id=payment.id,
        booking_id=payment.booking_id,
        checkout_url=payment.checkout_url,
        provider_reference=payment.provider_reference,
        amount_minor=payment.amount_minor,
        tutoring_amount_minor=payment.tutoring_amount_minor,
        tutor_commission_minor=payment.tutor_commission_minor,
        learner_fee_minor=payment.learner_fee_minor,
        currency=payment.currency,
        commission_bps=payment.commission_bps,
        platform_fee_minor=payment.platform_fee_minor,
        tutor_earning_minor=payment.tutor_earning_minor,
        status=payment.status,
    )


@router.post(
    "/requests/{request_id}/initialize",
    response_model=PaymentCheckoutResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initialize_request_payment(
    request_id: uuid.UUID,
    payload: BookingCreate,
    current_user: CurrentUser,
    db: DBSession,
    idempotency_key: str = Header(alias="Idempotency-Key"),
):
    payment = await PaymentService(db).initialize_request_payment(
        current_user, request_id, payload, idempotency_key
    )
    return PaymentCheckoutResponse(
        payment_id=payment.id,
        booking_id=payment.booking_id,
        tutoring_request_id=payment.tutoring_request_id,
        checkout_url=payment.checkout_url,
        provider_reference=payment.provider_reference,
        amount_minor=payment.amount_minor,
        tutoring_amount_minor=payment.tutoring_amount_minor,
        tutor_commission_minor=payment.tutor_commission_minor,
        learner_fee_minor=payment.learner_fee_minor,
        currency=payment.currency,
        commission_bps=payment.commission_bps,
        platform_fee_minor=payment.platform_fee_minor,
        tutor_earning_minor=payment.tutor_earning_minor,
        status=payment.status,
    )


@router.get("/mine", response_model=list[PaymentResponse])
async def list_my_payments(current_user: CurrentUser, db: DBSession):
    return await PaymentService(db).list_for_user(current_user)


@router.post("/webhook", status_code=status.HTTP_200_OK)
async def paystack_webhook(
    request: Request,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    await PaymentService(db).handle_webhook(
        await request.body(),
        request.headers.get("x-paystack-signature"),
        background_tasks,
    )
    return {"success": True}


@router.post("/reference/{reference}/verify", response_model=PaymentResponse)
async def verify_payment_reference(
    reference: str,
    current_user: CurrentUser,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    service = PaymentService(db)
    payment = await db.scalar(
        select(Payment).where(
            Payment.provider_reference == reference,
            or_(
                Payment.requester_user_id == current_user.id,
                Payment.tutor_profile_id.in_(
                    select(TutorProfile.id).where(
                        TutorProfile.user_id == current_user.id
                    )
                ),
            ),
        )
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    return await service.verify_reference(reference, background_tasks)


@router.get("/payout-readiness")
async def get_payout_readiness(_: CurrentUser, db: DBSession):
    configuration = await db.get(BusinessPayoutConfiguration, 1)
    enabled = bool(
        settings.PAYOUTS_ENABLED
        and configuration is not None
        and configuration.payouts_enabled
    )
    return {
        "payouts_enabled": enabled,
        "payment_provider": settings.PAYMENT_PROVIDER.upper(),
        "message": (
            "Tutor payouts are enabled."
            if enabled
            else "Tutor disbursements are not enabled. Tutova's business payout setup must be completed and explicitly activated by an administrator."
        ),
    }


@router.get("/admin/payout-configuration")
async def get_admin_payout_configuration(_: RequireBookingAdmin, db: DBSession):
    configuration = await db.get(BusinessPayoutConfiguration, 1)
    if configuration is None:
        configuration = BusinessPayoutConfiguration(id=1, business_legal_name="Tutova Learning Ltd")
        db.add(configuration)
        await db.commit()
        await db.refresh(configuration)

    provider_configured = (
        settings.PAYMENT_PROVIDER.upper() == "PAYSTACK"
        and bool(settings.PAYSTACK_SECRET_KEY.strip())
    )
    banks_ok = False
    balance_ok = False
    ngn_balance_minor = None
    provider_mode = (
        "LIVE" if settings.PAYSTACK_SECRET_KEY.startswith("sk_live_")
        else "TEST" if settings.PAYSTACK_SECRET_KEY.startswith("sk_test_")
        else "UNKNOWN"
    )
    provider_error = None
    if provider_configured:
        from app.domain.payments.paystack import PaystackProvider, PaystackError
        provider = PaystackProvider(
            settings.PAYSTACK_SECRET_KEY,
            base_url=settings.PAYSTACK_BASE_URL,
            timeout_seconds=settings.PAYSTACK_TIMEOUT_SECONDS,
        )
        try:
            banks = await provider.list_banks()
            banks_ok = bool(banks)
            balances = await provider.get_balances()
            balance_ok = any(item["currency"] == "NGN" for item in balances)
            ngn_balance_minor = next(
                (int(item["balance_minor"]) for item in balances if item["currency"] == "NGN"),
                0,
            )
        except PaystackError:
            provider_error = "Paystack API verification failed. Check the secret key, account access and network configuration."

    checks = {
        "provider_configured": provider_configured,
        "provider_api_reachable": balance_ok and banks_ok,
        "bank_directory_available": banks_ok,
        "ngn_balance_available": balance_ok,
        "registered_business_confirmed": configuration.registered_business_confirmed,
        "transfers_enabled_confirmed": configuration.transfers_enabled_confirmed,
        "settlement_account_confirmed": configuration.settlement_account_confirmed,
        "webhook_configured_confirmed": configuration.webhook_configured_confirmed,
        "deployment_payouts_gate": settings.PAYOUTS_ENABLED,
    }
    can_enable = all(checks.values())
    return {
        "business_legal_name": configuration.business_legal_name,
        "payouts_enabled": bool(configuration.payouts_enabled and settings.PAYOUTS_ENABLED),
        "can_enable": can_enable,
        "provider": settings.PAYMENT_PROVIDER.upper(),
        "provider_mode": provider_mode,
        "ngn_balance_minor": ngn_balance_minor,
        "checks": checks,
        "provider_error": provider_error,
        "enabled_at": configuration.enabled_at,
        "message": "All checks passed. Payouts can be explicitly enabled." if can_enable else "Complete every required business and Paystack check before enabling disbursements.",
    }


class BusinessPayoutConfigurationUpdate(BaseModel):
    business_legal_name: str = Field(min_length=3, max_length=180)
    registered_business_confirmed: bool
    transfers_enabled_confirmed: bool
    settlement_account_confirmed: bool
    webhook_configured_confirmed: bool
    payouts_enabled: bool


@router.put("/admin/payout-configuration")
async def update_admin_payout_configuration(
    payload: BusinessPayoutConfigurationUpdate,
    current_user: RequireBookingAdmin,
    db: DBSession,
):
    configuration = await db.get(BusinessPayoutConfiguration, 1, with_for_update=True)
    if configuration is None:
        configuration = BusinessPayoutConfiguration(id=1)
        db.add(configuration)
    configuration.business_legal_name = payload.business_legal_name.strip()
    configuration.registered_business_confirmed = payload.registered_business_confirmed
    configuration.transfers_enabled_confirmed = payload.transfers_enabled_confirmed
    configuration.settlement_account_confirmed = payload.settlement_account_confirmed
    configuration.webhook_configured_confirmed = payload.webhook_configured_confirmed

    if payload.payouts_enabled:
        if not settings.PAYOUTS_ENABLED:
            raise HTTPException(
                status_code=409,
                detail="Set PAYOUTS_ENABLED=true in the backend deployment environment before activating business payouts.",
            )
        # Re-check the external provider immediately before enabling.
        if settings.PAYMENT_PROVIDER.upper() != "PAYSTACK" or not settings.PAYSTACK_SECRET_KEY.strip():
            raise HTTPException(status_code=409, detail="Configure Paystack using a server-side secret key first.")
        from app.domain.payments.paystack import PaystackProvider, PaystackError
        provider = PaystackProvider(
            settings.PAYSTACK_SECRET_KEY,
            base_url=settings.PAYSTACK_BASE_URL,
            timeout_seconds=settings.PAYSTACK_TIMEOUT_SECONDS,
        )
        try:
            banks = await provider.list_banks()
            balances = await provider.get_balances()
        except PaystackError as exc:
            raise HTTPException(status_code=502, detail="Paystack readiness checks failed. Payouts remain disabled.") from exc
        if not banks or not any(item["currency"] == "NGN" for item in balances):
            raise HTTPException(status_code=409, detail="Paystack bank directory or NGN balance endpoint is unavailable.")
        if not all((
            configuration.registered_business_confirmed,
            configuration.transfers_enabled_confirmed,
            configuration.settlement_account_confirmed,
            configuration.webhook_configured_confirmed,
        )):
            raise HTTPException(status_code=409, detail="Confirm registered business status, transfers permission, settlement account and transfer webhook before enabling payouts.")
        configuration.payouts_enabled = True
        configuration.enabled_by_user_id = current_user.id
        configuration.enabled_at = datetime.now(timezone.utc)
    else:
        configuration.payouts_enabled = False
        configuration.enabled_by_user_id = None
        configuration.enabled_at = None

    await db.commit()
    await db.refresh(configuration)
    return {"success": True, "payouts_enabled": configuration.payouts_enabled}


@router.get("/banks")
async def list_supported_banks(_: CurrentUser):
    from app.core.config import settings
    from app.domain.payments.paystack import PaystackProvider, PaystackError

    if settings.PAYMENT_PROVIDER.upper() != "PAYSTACK":
        raise HTTPException(status_code=503, detail="Bank directory is unavailable.")
    provider = PaystackProvider(
        settings.PAYSTACK_SECRET_KEY,
        base_url=settings.PAYSTACK_BASE_URL,
        timeout_seconds=settings.PAYSTACK_TIMEOUT_SECONDS,
    )
    try:
        banks = await provider.list_banks()
    except PaystackError as exc:
        raise HTTPException(status_code=502, detail="Could not load the bank directory.") from exc
    return banks


# Tutor payout destination. Raw bank account number is sent to Paystack and is not stored by Tutova.
@router.put("/payout-destination", response_model=PayoutRecipientResponse)
async def set_payout_destination(
    payload: PayoutRecipientCreate, current_user: RequireTutor, db: DBSession
):
    return await PaymentService(db).save_payout_recipient(
        current_user, **payload.model_dump()
    )


@router.get("/payout-destination", response_model=PayoutRecipientResponse)
async def get_payout_destination(current_user: RequireTutor, db: DBSession):
    from app.domain.tutors.models.tutor_profile import TutorProfile

    tutor_id = await db.scalar(
        select(TutorProfile.id).where(TutorProfile.user_id == current_user.id)
    )
    recipient = await db.scalar(
        select(PayoutRecipient).where(
            PayoutRecipient.tutor_profile_id == tutor_id,
            PayoutRecipient.is_active.is_(True),
        )
    )
    if recipient is None:
        raise HTTPException(
            status_code=404, detail="No payout destination has been configured."
        )
    return recipient


@router.post(
    "/payouts/request/{payment_id}",
    response_model=PayoutResponse,
    status_code=status.HTTP_201_CREATED,
)
async def request_tutor_payout(
    payment_id: uuid.UUID,
    current_user: RequireTutor,
    db: DBSession,
    earning_period_start: date | None = Query(default=None),
):
    return await PaymentService(db).request_payout(
        current_user, payment_id, earning_period_start=earning_period_start
    )


@router.get("/payouts/eligible", response_model=list[PayoutEligibleResponse])
async def list_eligible_payouts(current_user: RequireTutor, db: DBSession):
    return await PaymentService(db).list_eligible_payouts(current_user)


@router.get("/earnings/summary", response_model=TutorEarningsSummary)
async def get_tutor_earnings_summary(current_user: RequireTutor, db: DBSession):
    return await PaymentService(db).get_earnings_summary(current_user)


@router.get("/payouts/mine", response_model=list[PayoutResponse])
async def list_my_payouts(current_user: RequireTutor, db: DBSession):
    return await PaymentService(db).list_payouts_for_user(current_user)


@router.get("/admin/payouts", response_model=list[PayoutResponse])
async def list_all_payouts(_: RequireBookingAdmin, db: DBSession):
    return await PaymentService(db).list_all_payouts()


@router.post("/admin/payouts/{payout_id}/process", response_model=PayoutResponse)
async def process_tutor_payout(
    payout_id: uuid.UUID, _: RequireBookingAdmin, db: DBSession
):
    return await PaymentService(db).process_payout(payout_id)


@router.post("/admin/payouts/{payout_id}/retry", response_model=PayoutResponse)
async def retry_tutor_payout(
    payout_id: uuid.UUID, _: RequireBookingAdmin, db: DBSession
):
    return await PaymentService(db).retry_payout(payout_id)


class PayoutOtpPayload(BaseModel):
    otp: str = Field(min_length=4, max_length=12)


@router.post("/admin/payouts/{payout_id}/finalize", response_model=PayoutResponse)
async def finalize_tutor_payout(
    payout_id: uuid.UUID,
    payload: PayoutOtpPayload,
    _: RequireBookingAdmin,
    db: DBSession,
):
    return await PaymentService(db).finalize_payout(payout_id, payload.otp)


@router.post("/admin/payouts/{payout_id}/verify", response_model=PayoutResponse)
async def verify_tutor_payout(
    payout_id: uuid.UUID, _: RequireBookingAdmin, db: DBSession
):
    return await PaymentService(db).verify_payout(payout_id)


@router.post(
    "/admin/{payment_id}/refund",
    response_model=RefundResponse,
    status_code=status.HTTP_201_CREATED,
)
async def initiate_refund(
    payment_id: uuid.UUID,
    payload: RefundCreate,
    current_user: RequireBookingAdmin,
    db: DBSession,
):
    return await PaymentService(db).request_refund(
        current_user, payment_id, payload.amount_minor, payload.reason
    )


@router.get("/admin/refunds", response_model=list[RefundResponse])
async def list_all_refunds(_: RequireBookingAdmin, db: DBSession):
    return await PaymentService(db).list_all_refunds()


@router.post("/admin/refunds/{refund_id}/verify", response_model=RefundResponse)
async def verify_refund(refund_id: uuid.UUID, _: RequireBookingAdmin, db: DBSession):
    return await PaymentService(db).verify_refund(refund_id)


@router.get("/admin", response_model=list[PaymentResponse])
async def list_all_payments(_: RequireBookingAdmin, db: DBSession):
    """Return payment records for administrator request and payment oversight."""
    return list(
        (await db.scalars(select(Payment).order_by(Payment.created_at.desc()))).all()
    )


@router.get("/{payment_id}", response_model=PaymentResponse)
async def get_payment(payment_id: uuid.UUID, current_user: CurrentUser, db: DBSession):
    payment = await db.scalar(
        select(Payment).where(
            Payment.id == payment_id,
            or_(
                Payment.requester_user_id == current_user.id,
                Payment.tutor_profile_id.in_(
                    select(TutorProfile.id).where(
                        TutorProfile.user_id == current_user.id
                    )
                ),
            ),
        )
    )
    if payment is None:
        raise HTTPException(status_code=404, detail="Payment not found.")
    return payment
