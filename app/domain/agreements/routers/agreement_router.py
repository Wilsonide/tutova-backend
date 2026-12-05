import uuid

from fastapi import APIRouter, BackgroundTasks

from app.core.dependencies import CurrentUser, DBSession, RequireRequester, RequireTutor
from app.domain.agreements.schemas.agreement import (
    AgreementChangeRequest,
    AgreementLearnerDecision,
    AgreementResponse,
    LearnerScheduleProposal,
    MeetAndGreetUpdate,
)
from app.domain.agreements.services.agreement_service import AgreementService
from app.domain.session_bookings.schemas.booking import TutorScheduleAccept

router = APIRouter(prefix="/agreements", tags=["Tutoring Agreements"])


@router.get("/mine", response_model=list[AgreementResponse])
async def list_my_agreements(current_user: CurrentUser, db: DBSession):
    return await AgreementService(db).list_mine(current_user)


@router.post("/{agreement_id}/tutor-accept", response_model=AgreementResponse)
async def tutor_accept_agreement(
    agreement_id: uuid.UUID,
    payload: TutorScheduleAccept,
    current_user: RequireTutor,
    db: DBSession,
):
    return await AgreementService(db).tutor_accept(current_user, agreement_id, payload)


@router.post("/{agreement_id}/tutor-request-changes", response_model=AgreementResponse)
async def tutor_request_agreement_changes(
    agreement_id: uuid.UUID,
    payload: AgreementChangeRequest,
    current_user: RequireTutor,
    db: DBSession,
):
    return await AgreementService(db).tutor_request_changes(
        current_user, agreement_id, payload
    )


@router.post("/{agreement_id}/learner-decision", response_model=AgreementResponse)
async def learner_decide_agreement(
    agreement_id: uuid.UUID,
    payload: AgreementLearnerDecision,
    current_user: RequireRequester,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    return await AgreementService(db).learner_decide(
        current_user, agreement_id, payload, background_tasks
    )


@router.post(
    "/{agreement_id}/learner-counterproposal", response_model=AgreementResponse
)
async def learner_counterproposal(
    agreement_id: uuid.UUID,
    payload: LearnerScheduleProposal,
    current_user: RequireRequester,
    db: DBSession,
):
    return await AgreementService(db).learner_counterproposal(
        current_user, agreement_id, payload
    )


@router.post("/{agreement_id}/tutor-decision", response_model=AgreementResponse)
async def tutor_decide_agreement(
    agreement_id: uuid.UUID,
    payload: AgreementLearnerDecision,
    current_user: RequireTutor,
    db: DBSession,
    background_tasks: BackgroundTasks,
):
    return await AgreementService(db).tutor_decide(
        current_user, agreement_id, payload.decision, payload.notes, background_tasks
    )


@router.post("/{agreement_id}/meet-and-greet", response_model=AgreementResponse)
async def schedule_meet_and_greet(
    agreement_id: uuid.UUID,
    payload: MeetAndGreetUpdate,
    current_user: RequireTutor,
    db: DBSession,
):
    return await AgreementService(db).schedule_meet_and_greet(
        current_user, agreement_id, payload
    )
