import uuid

from fastapi import APIRouter, BackgroundTasks, Query, status

from app.core.dependencies import (
    CurrentUser,
    DBSession,
    RequireBookingParticipant,
    RequireRequester,
    RequireTutor,
    RequireBookingAdmin,
)
from app.domain.tutoring_requests.models.tutoring_request import TutoringRequest
from app.domain.session_bookings.schemas.booking import (
    BookingAccept,
    BookingMeetingLinkUpdate,
    BookingCancel,
    BookingCreate,
    BookingDecline,
    BookingDispute,
    BookingResponse,
    AdminBookingReview,
)
from app.domain.session_bookings.services.booking_service import (
    BookingService,
)

router = APIRouter(
    prefix="/session-bookings",
    tags=["Session Bookings"],
)


# =====================================================
# CREATE BOOKING - PARENT / ADULT LEARNER
# =====================================================


@router.post(
    "/requests/{request_id}",
    response_model=BookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def create_booking(
    request_id: uuid.UUID,
    payload: BookingCreate,
    current_user: RequireRequester,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    service = BookingService(db)

    return await service.create_booking(
        current_user,
        request_id,
        payload,
        background_tasks=background_tasks,
    )


# =====================================================
# LIST MY BOOKINGS - AUTHENTICATED USERS
# =====================================================


@router.get(
    "/mine",
    response_model=list[BookingResponse],
)
async def list_my_bookings(
    current_user: CurrentUser,
    db: DBSession,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
):
    service = BookingService(db)

    return await service.list_my_bookings(
        current_user,
        limit,
        offset,
    )


@router.get("/admin", response_model=list[BookingResponse])
async def list_all_bookings(
    _: RequireBookingAdmin,
    db: DBSession,
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
):
    from sqlalchemy import select
    from sqlalchemy.orm import selectinload
    from app.domain.session_bookings.models.lesson_booking import LessonBooking
    from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
    from app.domain.agreements.models.tutoring_agreement import TutoringAgreement
    from app.domain.payments.models.payment import Payment
    from app.domain.tutors.models.tutor_profile import TutorProfile

    bookings = list((await db.scalars(
        select(LessonBooking)
        .options(
            selectinload(LessonBooking.tutor_profile).selectinload(TutorProfile.user),
            selectinload(LessonBooking.requester),
            selectinload(LessonBooking.tutoring_request).selectinload(TutoringRequest.subject),
            selectinload(LessonBooking.tutoring_request).selectinload(TutoringRequest.location),
            selectinload(LessonBooking.location),
            selectinload(LessonBooking.monthly_arrangement),
        )
        .order_by(LessonBooking.created_at.desc())
        .limit(limit).offset(offset)
    )).all())
    if not bookings:
        return []

    booking_ids = [item.id for item in bookings]
    arrangement_ids = [item.monthly_arrangement_id for item in bookings if item.monthly_arrangement_id]
    agreements = list((await db.scalars(
        select(TutoringAgreement).where(TutoringAgreement.booking_id.in_(booking_ids))
    )).all())
    agreements_by_booking = {item.booking_id: item for item in agreements}

    payments = list((await db.scalars(
        select(Payment).where(
            (Payment.booking_id.in_(booking_ids)) |
            (Payment.monthly_arrangement_id.in_(arrangement_ids) if arrangement_ids else False)
        ).order_by(Payment.created_at.desc())
    )).all())
    payments_by_booking = {}
    for payment in payments:
        key = payment.booking_id
        if key is None and payment.monthly_arrangement_id:
            key = next((b.id for b in bookings if b.monthly_arrangement_id == payment.monthly_arrangement_id), None)
        if key is not None and key not in payments_by_booking:
            payments_by_booking[key] = payment

    from app.core.cloudinary_service import get_tutor_profile_picture_url
    rows = []
    for booking in bookings:
        tutor_profile = booking.tutor_profile
        tutor_user = tutor_profile.user if tutor_profile else None
        requester = booking.requester
        request = booking.tutoring_request
        arrangement = booking.monthly_arrangement
        agreement = agreements_by_booking.get(booking.id)
        payment = payments_by_booking.get(booking.id)
        picture_url = (
            get_tutor_profile_picture_url(tutor_profile.profile_picture_key)
            if tutor_profile and tutor_profile.profile_picture_key else None
        )
        response = BookingResponse.model_validate(booking).model_copy(update={
            "tutor_name": (f"{tutor_user.first_name} {tutor_user.last_name}".strip() if tutor_user else None),
            "tutor_profile_picture_url": picture_url,
            "requester_name": (f"{requester.first_name} {requester.last_name}".strip() if requester else None),
            "requester_email": requester.email if requester else None,
            "requester_phone": requester.phone_number if requester else None,
            "subject_name": request.subject.name if request and request.subject else None,
            "tutoring_mode": (request.tutoring_mode.value if request and hasattr(request.tutoring_mode, "value") else (str(request.tutoring_mode) if request else None)),
            "location_name": booking.location.name if booking.location else (request.location.name if request and request.location else None),
            "contract_start_date": arrangement.period_start if arrangement else None,
            "contract_end_date": arrangement.period_end if arrangement else None,
            "contract_months": arrangement.duration_months if arrangement else None,
            "monthly_fee_minor": arrangement.monthly_fee_minor if arrangement else None,
            "arrangement_status": arrangement.status.value if arrangement and hasattr(arrangement.status, "value") else (str(arrangement.status) if arrangement else None),
            "preferred_lesson_days": arrangement.preferred_lesson_days if arrangement else [],
            "meet_greet_at": arrangement.meet_greet_at if arrangement else None,
            "agreement_id": agreement.id if agreement else None,
            "agreement_status": agreement.status.value if agreement and hasattr(agreement.status, "value") else (str(agreement.status) if agreement else None),
            "agreement_revision": agreement.revision if agreement else None,
            "agreement_terms": agreement.terms if agreement else None,
            "payment_status": payment.status.value if payment and hasattr(payment.status, "value") else (str(payment.status) if payment else None),
            "payment_amount_minor": payment.amount_minor if payment else None,
        })
        rows.append(response)
    return rows


# =====================================================
# GET BOOKING - AUTHENTICATED USERS
# =====================================================


@router.get(
    "/{booking_id}",
    response_model=BookingResponse,
)
async def get_booking(
    booking_id: uuid.UUID,
    current_user: CurrentUser,
    db: DBSession,
):
    service = BookingService(db)

    return await service.get_booking(
        current_user,
        booking_id,
    )


# =====================================================
# ACCEPT BOOKING - TUTOR ONLY
# =====================================================


@router.post(
    "/{booking_id}/accept",
    response_model=BookingResponse,
)
async def accept_booking(
    booking_id: uuid.UUID,
    payload: BookingAccept,
    current_user: RequireTutor,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    service = BookingService(db)

    return await service.accept_booking(
        current_user,
        booking_id,
        payload,
        background_tasks,
    )



@router.patch("/{booking_id}/meeting-link", response_model=BookingResponse)
async def update_meeting_link(
    booking_id: uuid.UUID,
    payload: BookingMeetingLinkUpdate,
    current_user: RequireTutor,
    db: DBSession,
):
    return await BookingService(db).update_meeting_link(
        current_user, booking_id, payload.meeting_link
    )

# =====================================================
# DECLINE BOOKING - TUTOR ONLY
# =====================================================


@router.post(
    "/{booking_id}/decline",
    response_model=BookingResponse,
)
async def decline_booking(
    booking_id: uuid.UUID,
    payload: BookingDecline,
    current_user: RequireTutor,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    service = BookingService(db)

    return await service.decline_booking(
        current_user,
        booking_id,
        payload.reason,
        background_tasks,
    )


# =====================================================
# LEGACY CONFIRM BOOKING - EXISTING BOOKINGS ONLY
# =====================================================


@router.post(
    "/{booking_id}/confirm",
    response_model=BookingResponse,
)
async def confirm_booking(
    booking_id: uuid.UUID,
    current_user: RequireRequester,
    db: DBSession,
):
    service = BookingService(db)

    return await service.confirm_booking(
        current_user,
        booking_id,
    )


# =====================================================
# CANCEL BOOKING - PARTICIPANTS
# =====================================================


@router.post(
    "/{booking_id}/cancel",
    response_model=BookingResponse,
)
async def cancel_booking(
    booking_id: uuid.UUID,
    payload: BookingCancel,
    current_user: RequireBookingParticipant,
    db: DBSession,
):
    service = BookingService(db)

    return await service.cancel_booking(
        current_user,
        booking_id,
        payload.reason,
    )


# =====================================================
# REPORT SESSION COMPLETION - TUTOR ONLY
# =====================================================


@router.post(
    "/{booking_id}/complete",
    response_model=BookingResponse,
)
async def complete_booking(
    booking_id: uuid.UUID,
    current_user: RequireTutor,
    db: DBSession,
):
    service = BookingService(db)

    return await service.complete_booking(
        current_user,
        booking_id,
    )


# =====================================================
# ACKNOWLEDGE COMPLETION - PARENT / ADULT LEARNER
# =====================================================


@router.post(
    "/{booking_id}/acknowledge-completion",
    response_model=BookingResponse,
)
async def acknowledge_completion(
    booking_id: uuid.UUID,
    current_user: RequireRequester,
    db: DBSession,
):
    service = BookingService(db)

    return await service.acknowledge_completion(
        current_user,
        booking_id,
    )


# =====================================================
# DISPUTE COMPLETION - PARENT / ADULT LEARNER
# =====================================================


@router.post(
    "/{booking_id}/dispute-completion",
    response_model=BookingResponse,
)
async def dispute_completion(
    booking_id: uuid.UUID,
    payload: BookingDispute,
    current_user: RequireRequester,
    db: DBSession,
):
    service = BookingService(db)

    return await service.dispute_completion(
        current_user,
        booking_id,
        payload.reason,
    )


@router.post("/admin/{booking_id}/resolve-dispute", response_model=BookingResponse)
async def resolve_booking_dispute(
    booking_id: uuid.UUID,
    payload: AdminBookingReview,
    admin: RequireBookingAdmin,
    db: DBSession,
):
    return await BookingService(db).admin_review_dispute(
        admin, booking_id, payload.resolution, payload.notes
    )
