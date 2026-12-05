import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Query, status

from app.core.dependencies import DBSession, RequireBookingAdmin
from app.domain.authentication.models.user import UserStatus
from app.domain.tutors.schemas.admin_tutor import (
    AdminTutorListResponse,
    AdminTutorResponse,
    AdminTutorStatusUpdate,
)
from app.domain.tutors.services.admin_tutor_service import AdminTutorService

router = APIRouter(
    prefix="/admin/tutors",
    tags=["Admin - Tutors"],
)


@router.get(
    "",
    response_model=AdminTutorListResponse,
)
async def list_tutors(
    db: DBSession,
    admin: RequireBookingAdmin,
    page: Annotated[int, Query(ge=1)] = 1,
    profile_completion: Annotated[
        Literal["complete", "incomplete"] | None,
        Query(),
    ] = None,
    verification_completion: Annotated[
        Literal["complete", "incomplete"] | None,
        Query(),
    ] = None,
    per_page: Annotated[int, Query(ge=1, le=100)] = 20,
    search: Annotated[str | None, Query(max_length=150)] = None,
    account_status: Annotated[
        UserStatus | None,
        Query(alias="status"),
    ] = None,
):
    return await AdminTutorService(db).list_tutors(
        page=page,
        per_page=per_page,
        search=search,
        account_status=account_status,
        profile_completion=profile_completion,
        verification_completion=verification_completion,
    )


@router.get(
    "/{user_id}",
    response_model=AdminTutorResponse,
)
async def get_tutor(
    user_id: uuid.UUID,
    db: DBSession,
    admin: RequireBookingAdmin,
):
    return await AdminTutorService(db).get_tutor(user_id)


@router.patch(
    "/{user_id}/status",
    response_model=AdminTutorResponse,
)
async def update_tutor_status(
    user_id: uuid.UUID,
    data: AdminTutorStatusUpdate,
    db: DBSession,
    admin: RequireBookingAdmin,
    background_tasks: BackgroundTasks,
):
    service = AdminTutorService(db)
    previous = await service.get_tutor(user_id)
    result = await service.update_tutor_status(
        user_id=user_id,
        new_status=data.status,
        reason=data.reason,
    )

    await db.commit()

    if (
        data.status in {UserStatus.SUSPENDED, UserStatus.INACTIVE}
        and (
            previous.status != result.status
            or previous.status_reason != result.status_reason
        )
    ):
        from app.core.email_service import send_tutor_account_status_update

        background_tasks.add_task(
            send_tutor_account_status_update,
            result.email,
            f"{result.first_name} {result.last_name}".strip(),
            data.status.value,
            data.reason or "",
        )

    return result
