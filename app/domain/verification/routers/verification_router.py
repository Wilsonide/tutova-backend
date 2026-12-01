import uuid
from typing import Annotated

from fastapi import APIRouter, File, Query, Request, UploadFile, status

from app.core.dependencies import (
    DBSession,
    RequireBookingAdmin,
    RequireTutor,
)
from app.domain.tutors.schemas.tutor import (
    IdentityDocumentDownloadResponse,
    IdentityDocumentUploadResponse,
)
from app.domain.verification.schemas.verification import (
    AdminVerificationResponse,
    VerificationReviewRequest,
    VerificationStatusResponse,
    VerificationSubmission,
    NdaAcceptanceRequest,
)
from app.domain.verification.schemas.referee import (
    RefereeConsentPageResponse,
    RefereeConsentSubmission,
    AdminTutorRefereeResponse,
    TutorRefereeEmailUpdateRequest,
    TutorRefereeInviteRequest,
    TutorRefereeResponse,
    SafeguardingReviewRequest,
)
from app.domain.verification.services.referee_service import RefereeService
from app.domain.verification.services.identity_document_service import (
    IdentityDocumentService,
    settings,
)
from app.domain.verification.services.verification_service import (
    VerificationService,
)

router = APIRouter(
    prefix="/verification",
    tags=["Tutor Verification"],
)


@router.post(
    "/tutor/referees",
    response_model=list[TutorRefereeResponse],
    status_code=status.HTTP_200_OK,
)
async def invite_tutor_referees(
    payload: TutorRefereeInviteRequest,
    current_user: RequireTutor,
    db: DBSession,
):
    return await RefereeService(db).invite(current_user, payload)


@router.patch(
    "/tutor/referees/{referee_id}/email",
    response_model=TutorRefereeResponse,
)
async def update_tutor_referee_email(
    referee_id: uuid.UUID,
    payload: TutorRefereeEmailUpdateRequest,
    current_user: RequireTutor,
    db: DBSession,
):
    return await RefereeService(db).update_referee_email(
        current_user, referee_id, payload
    )


@router.get("/tutor/referees", response_model=list[TutorRefereeResponse])
async def list_tutor_referees(current_user: RequireTutor, db: DBSession):
    return await RefereeService(db).list_mine(current_user)


@router.get(
    "/admin/{verification_id}/referees",
    response_model=list[AdminTutorRefereeResponse],
)
async def list_verification_referees(
    verification_id: uuid.UUID, current_user: RequireBookingAdmin, db: DBSession
):
    return await RefereeService(db).list_for_verification_admin(
        current_user, verification_id
    )


@router.get("/referee/{token}", response_model=RefereeConsentPageResponse)
async def get_referee_consent_form(token: str, db: DBSession):
    return await RefereeService(db).get_consent_page(token)


@router.post("/referee/{token}/consent", response_model=RefereeConsentPageResponse)
async def submit_referee_consent(
    token: str,
    payload: RefereeConsentSubmission,
    request: Request,
    db: DBSession,
):
    client_ip = request.client.host if request.client else None
    return await RefereeService(db).submit_consent(
        token, payload, client_ip=client_ip
    )


@router.post(
    "/admin/{verification_id}/safeguarding-review",
    response_model=AdminVerificationResponse,
)
async def review_safeguarding_flag(
    verification_id: uuid.UUID,
    data: SafeguardingReviewRequest,
    current_user: RequireBookingAdmin,
    db: DBSession,
):
    result = await VerificationService(db).review_safeguarding_flag(
        current_user, verification_id, data
    )
    await db.commit()
    return result


@router.get("/tutor/nda")
async def get_tutor_nda(current_user: RequireTutor):
    from app.core.config import settings
    from app.domain.verification.nda import TUTOR_NDA_TEXT
    return {"version": settings.CURRENT_NDA_VERSION, "content": TUTOR_NDA_TEXT}


@router.post("/tutor/nda/accept", response_model=VerificationStatusResponse)
async def accept_tutor_nda(
    data: NdaAcceptanceRequest,
    current_user: RequireTutor,
    db: DBSession,
    request: Request,
):
    client_ip = request.client.host if request.client else None
    result = await VerificationService(db).accept_nda(
        current_user,
        data.version,
        client_ip=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@router.post(
    "/tutor/submit",
    response_model=VerificationStatusResponse,
    status_code=status.HTTP_201_CREATED,
)
async def submit_verification(
    data: VerificationSubmission,
    current_user: RequireTutor,
    db: DBSession,
    request: Request,
):
    client_ip = request.client.host if request.client else None
    result = await VerificationService(db).submit(
        current_user,
        data,
        client_ip=client_ip,
        user_agent=request.headers.get("user-agent"),
    )
    await db.commit()
    return result


@router.get(
    "/tutor/me",
    response_model=VerificationStatusResponse,
)
async def get_my_verification(
    current_user: RequireTutor,
    db: DBSession,
):
    return await VerificationService(db).get_my_status(current_user)


@router.get(
    "/admin/pending",
    response_model=list[AdminVerificationResponse],
)
async def list_pending_verifications(
    current_user: RequireBookingAdmin,
    db: DBSession,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
):
    return await VerificationService(db).list_pending(
        current_user,
        limit,
    )


@router.post(
    "/admin/{verification_id}/review",
    response_model=AdminVerificationResponse,
)
async def review_verification(
    verification_id: uuid.UUID,
    data: VerificationReviewRequest,
    current_user: RequireBookingAdmin,
    db: DBSession,
):
    result = await VerificationService(db).review(
        current_user,
        verification_id,
        data,
    )
    await db.commit()
    if result.status.value in {"APPROVED", "REJECTED"}:
        from app.domain.authentication.models.user import User
        from app.core.email_service import send_tutor_verification_result
        import asyncio
        tutor = await db.get(User, result.tutor_user_id)
        if tutor and tutor.email:
            await asyncio.to_thread(
                send_tutor_verification_result,
                tutor.email,
                f"{tutor.first_name} {tutor.last_name}".strip(),
                result.status.value,
                result.review_notes,
            )
    return result


@router.post(
    "/tutor/identity-document",
    response_model=IdentityDocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_identity_document(
    db: DBSession,
    user: RequireTutor,
    file: UploadFile = File(...),
):
    service = IdentityDocumentService(db)

    result = await service.upload(user, file)

    await db.commit()

    # Delete the previous asset only after the new key is committed.
    service.delete_old_document(result["old_key"])

    return IdentityDocumentUploadResponse(
        message=result["message"],
        identity_document_type=file.content_type,
    )


@router.get(
    "/admin/{verification_id}/identity-document",
    response_model=IdentityDocumentDownloadResponse,
)
async def get_identity_document_download(
    verification_id: uuid.UUID,
    db: DBSession,
    admin: RequireBookingAdmin,
):
    service = IdentityDocumentService(db)

    download_url = await service.get_admin_download_url(
        admin,
        verification_id,
    )

    return IdentityDocumentDownloadResponse(
        download_url=download_url,
        expires_in_seconds=settings.CLOUDINARY_IDENTITY_DOCUMENT_URL_TTL_SECONDS,
    )
