import uuid
import asyncio
from urllib.parse import urlsplit
from datetime import datetime, timezone, timedelta
from fastapi import BackgroundTasks, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.domain.authentication.models.user import User, UserRole
from app.domain.agreements.models.tutoring_agreement import TutoringAgreement, AgreementStatus
from app.domain.agreements.schemas.agreement import AgreementChangeRequest, AgreementLearnerDecision, LearnerScheduleProposal, MeetAndGreetUpdate
from app.domain.session_bookings.schemas.booking import TutorScheduleAccept
from app.domain.notifications.models.notification import NotificationType
from app.domain.notifications.services.notification_service import NotificationService
from app.domain.payments.models.payment import Payment, PaymentStatus
from app.domain.session_bookings.models.lesson_booking import LessonBooking, BookingStatus
from app.domain.tutoring_requests.models.tutoring_request import TutoringRequest
from app.domain.session_bookings.repositories.booking_repository import BookingRepository
from app.domain.tutors.models.tutor_profile import TutorProfile
from app.domain.tutoring_requests.models.tutoring_request import TutoringRequest, TutoringMode

class AgreementService:
    def __init__(self, db: AsyncSession): self.db=db

    async def _send_agreement_email(
        self, agreement: TutoringAgreement, actor: User, event: str,
        audience: str, notes: str | None = None,
    ) -> None:
        """Send negotiation emails after commit; delivery failures never undo state changes."""
        from app.core.email_service import send_agreement_update_email

        requester = await self.db.get(User, agreement.requester_user_id)
        tutor_profile = await self.db.scalar(
            select(TutorProfile).options(selectinload(TutorProfile.user))
            .where(TutorProfile.id == agreement.tutor_profile_id)
        )
        tutor_user = tutor_profile.user if tutor_profile else None
        actor_name = f"{actor.first_name} {actor.last_name}".strip() or "A Tutova user"
        recipients = []
        if audience in {"LEARNER", "BOTH"} and requester:
            recipients.append((requester.email, requester.first_name))
        if audience in {"TUTOR", "BOTH"} and tutor_user:
            recipients.append((tutor_user.email, tutor_user.first_name))

        for email, recipient_name in recipients:
            if email:
                await asyncio.to_thread(
                    send_agreement_update_email, email, recipient_name, actor_name,
                    event, str(agreement.id), dict(agreement.terms or {}), notes,
                )

    @staticmethod
    def _snapshot(booking: LessonBooking) -> dict:
        return {
            "start_at": booking.start_at.isoformat(), "end_at": booking.end_at.isoformat(),
            "duration_minutes": booking.duration_minutes, "location_id": str(booking.location_id) if booking.location_id else None,
            "lesson_notes": booking.lesson_notes,
            "lesson_days": [], "lesson_start_time": None, "lesson_end_time": None,
            "monthly_fee": str(booking.monthly_fee) if booking.monthly_fee is not None else None,
            "gross_amount_minor": booking.gross_amount_minor, "currency": booking.currency,
        }

    async def create_for_booking(
        self, booking: LessonBooking, preferred_lesson_days: list[str] | None = None
    ) -> TutoringAgreement:
        existing = await self.db.scalar(
            select(TutoringAgreement).where(TutoringAgreement.booking_id == booking.id)
        )
        if existing:
            return existing
        terms = self._snapshot(booking)
        if preferred_lesson_days is None and booking.monthly_arrangement_id:
            from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
            arrangement_for_days = await self.db.get(MonthlyTutoringArrangement, booking.monthly_arrangement_id)
            preferred_lesson_days = arrangement_for_days.preferred_lesson_days if arrangement_for_days else []
        terms["lesson_days"] = preferred_lesson_days or []
        terms["lesson_start_time"] = None
        terms["lesson_end_time"] = None
        terms["schedule_timezone"] = "Africa/Lagos"
        from app.domain.locations.models.location import Location
        from app.domain.subjects.models.subject import Subject
        from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
        request = await self.db.get(TutoringRequest, booking.tutoring_request_id)
        if request:
            subject = await self.db.get(Subject, request.subject_id)
            terms["subject"] = subject.name if subject else "Tutoring subject"
            terms["tutoring_mode"] = request.tutoring_mode.value
        if booking.location_id:
            venue = await self.db.get(Location, booking.location_id)
            terms["venue"] = venue.name if venue else "Venue to be confirmed"
        arrangement = (
            await self.db.get(MonthlyTutoringArrangement, booking.monthly_arrangement_id)
            if booking.monthly_arrangement_id else None
        )
        if arrangement:
            terms.update({
                "duration_months": arrangement.duration_months,
                "commission_bps": arrangement.commission_bps,
                "platform_fee_minor": arrangement.platform_fee_minor,
                "tutor_commission_minor": arrangement.tutor_commission_minor,
                "learner_fee_minor": arrangement.learner_fee_minor,
                "tutor_earning_minor": arrangement.tutor_earning_minor,
                "learner_total_minor": arrangement.monthly_fee_minor * arrangement.duration_months + arrangement.learner_fee_minor,
                "commission_schedule": arrangement.commission_schedule or [],
            })
        agreement = TutoringAgreement(
            booking_id=booking.id,
            tutoring_request_id=booking.tutoring_request_id,
            requester_user_id=booking.requester_user_id,
            tutor_profile_id=booking.tutor_profile_id,
            status=AgreementStatus.PENDING_TUTOR_REVIEW,
            revision=1,
            terms=terms,
            revision_history=[],
        )
        self.db.add(agreement)
        await self.db.flush()
        return agreement

    async def list_mine(self, user: User):
        query = (
            select(TutoringAgreement)
            .options(
                selectinload(TutoringAgreement.tutor).selectinload(TutorProfile.user),
                selectinload(TutoringAgreement.requester),
                selectinload(TutoringAgreement.tutoring_request).selectinload(TutoringRequest.learner),
                selectinload(TutoringAgreement.booking).selectinload(LessonBooking.monthly_arrangement),
                selectinload(TutoringAgreement.booking).selectinload(LessonBooking.location),
            )
            .order_by(TutoringAgreement.created_at.desc())
        )
        if user.role == UserRole.TUTOR:
            query = query.where(
                TutoringAgreement.tutor_profile_id.in_(
                    select(TutorProfile.id).where(TutorProfile.user_id == user.id)
                )
            )
        elif user.role in {UserRole.PARENT, UserRole.ADULT_LEARNER}:
            query = query.where(TutoringAgreement.requester_user_id == user.id)
        elif user.role not in {UserRole.ADMIN, UserRole.SUPER_ADMIN}:
            raise HTTPException(403, "You cannot view tutoring agreements.")

        agreements = list((await self.db.scalars(query)).all())
        response = []
        for agreement in agreements:
            tutor_user = agreement.tutor.user if agreement.tutor else None
            requester = agreement.requester
            request = agreement.tutoring_request
            booking = agreement.booking
            learner = request.learner if request else None
            arrangement = booking.monthly_arrangement if booking else None

            tutor_name = (
                f"{tutor_user.first_name} {tutor_user.last_name}".strip()
                if tutor_user else "Tutor"
            )
            requester_name = (
                f"{requester.first_name} {requester.last_name}".strip()
                if requester else "Learner"
            )
            learner_name = (
                f"{learner.first_name} {learner.last_name}".strip()
                if learner else (
                    requester_name if requester and requester.role == UserRole.ADULT_LEARNER
                    else None
                )
            )

            if arrangement:
                contract_start = arrangement.period_start
                contract_end = arrangement.period_end
            elif booking:
                # A single-lesson booking has a one-day service period.
                contract_start = booking.start_at.date()
                contract_end = booking.end_at.date()
            else:
                contract_start = contract_end = None

            venue = None
            if booking and booking.location:
                venue = booking.location.name
            elif booking and booking.meeting_link:
                venue = "Online lesson"
            else:
                venue = (agreement.terms or {}).get("venue") or "To be confirmed"

            # The booking is considered paid only when a successful payment
            # record exists. Agreement acceptance/booking confirmation alone
            # must never be presented as proof of payment.
            paid_payment_id = (
                await self.db.scalar(
                    select(Payment.id).where(
                        Payment.booking_id == agreement.booking_id,
                        Payment.status == PaymentStatus.PAID,
                    ).limit(1)
                )
                if agreement.booking_id else None
            )

            item = {
                "id": agreement.id,
                "booking_id": agreement.booking_id,
                "tutoring_request_id": agreement.tutoring_request_id,
                "requester_user_id": agreement.requester_user_id,
                "tutor_profile_id": agreement.tutor_profile_id,
                "status": agreement.status,
                "revision": agreement.revision,
                "terms": agreement.terms,
                "revision_history": agreement.revision_history,
                "tutor_reviewed_at": agreement.tutor_reviewed_at,
                "learner_accepted_at": agreement.learner_accepted_at,
                "tutor_notes": agreement.tutor_notes,
                "learner_notes": agreement.learner_notes,
                "created_at": agreement.created_at,
                "updated_at": agreement.updated_at,
                "tutor_name": tutor_name,
                "requester_name": requester_name,
                "learner_name": learner_name,
                "contract_start_date": contract_start,
                "contract_end_date": contract_end,
                "venue": venue,
                "meeting_link": booking.meeting_link if booking else None,
                "payment_completed": paid_payment_id is not None,
            }
            response.append(item)
        return response

    async def tutor_accept(
        self, user: User, agreement_id: uuid.UUID, payload: TutorScheduleAccept
    ):
        tutor_id = await self.db.scalar(
            select(TutorProfile.id).where(TutorProfile.user_id == user.id)
        )
        agreement = await self.db.scalar(
            select(TutoringAgreement)
            .where(TutoringAgreement.id == agreement_id)
            .with_for_update()
        )
        if agreement is None:
            raise HTTPException(404, "Agreement not found.")
        if tutor_id is None or agreement.tutor_profile_id != tutor_id:
            raise HTTPException(403, "You are not the tutor for this agreement.")
        if agreement.status not in {
            AgreementStatus.PENDING_TUTOR_REVIEW,
            AgreementStatus.CHANGES_REQUESTED,
        }:
            raise HTTPException(409, "This agreement is not awaiting tutor review.")

        terms = dict(agreement.terms or {})
        previous_terms = dict(terms)
        is_counterproposal = bool(terms.get("lesson_start_time") and terms.get("lesson_end_time"))

        booking = await self.db.scalar(
            select(LessonBooking)
            .where(LessonBooking.id == agreement.booking_id)
            .with_for_update()
        )
        if booking is None:
            raise HTTPException(404, "The booking linked to this agreement no longer exists.")

        # The tutor controls the proposed first lesson independently from the
        # recurring days and recurring start time. Parent preferences are not
        # used as validation constraints.
        lagos = timezone(timedelta(hours=1))
        arrangement = None
        if booking.monthly_arrangement_id:
            from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
            arrangement = await self.db.scalar(
                select(MonthlyTutoringArrangement)
                .where(MonthlyTutoringArrangement.id == booking.monthly_arrangement_id)
                .with_for_update()
            )

        first_start_local = payload.start_at.astimezone(lagos)
        duration_minutes = payload.duration_minutes or booking.duration_minutes
        first_end_local = first_start_local + timedelta(minutes=duration_minutes)
        if first_end_local.date() != first_start_local.date():
            raise HTTPException(422, "The first lesson must finish on the same day it starts.")
        start_at = first_start_local.astimezone(timezone.utc)
        end_at = first_end_local.astimezone(timezone.utc)
        if start_at <= datetime.now(timezone.utc):
            raise HTTPException(422, "The first lesson date and time must be in the future.")
        if arrangement and not (
            arrangement.period_start <= first_start_local.date() <= arrangement.period_end
        ):
            raise HTTPException(422, "The first lesson must fall within the tutoring contract period.")

        start_hour, start_minute = map(int, payload.lesson_start_time.split(":"))
        recurring_end_minutes = start_hour * 60 + start_minute + duration_minutes
        if recurring_end_minutes >= 24 * 60:
            raise HTTPException(422, "A recurring lesson must finish on the same day it starts.")
        recurring_end_time = (
            f"{recurring_end_minutes // 60:02d}:{recurring_end_minutes % 60:02d}"
        )

        repo = BookingRepository(self.db)
        await repo.lock_requester(booking.requester_user_id)
        await repo.lock_tutor(booking.tutor_profile_id)
        if await repo.has_tutor_conflict(booking.tutor_profile_id, start_at, end_at, exclude_booking_id=booking.id):
            raise HTTPException(409, "Tutor is unavailable at the first proposed lesson time.")
        if await repo.has_requester_conflict(booking.requester_user_id, start_at, end_at, exclude_booking_id=booking.id):
            raise HTTPException(409, "Learner has another booking at the first proposed lesson time.")

        booking.start_at = start_at
        booking.end_at = end_at
        booking.duration_minutes = duration_minutes
        terms["start_at"] = start_at.isoformat()
        terms["end_at"] = end_at.isoformat()
        terms["duration_minutes"] = duration_minutes
        terms["first_lesson_date"] = first_start_local.date().isoformat()
        terms["first_lesson_start_time"] = first_start_local.strftime("%H:%M")
        terms["first_lesson_end_time"] = first_end_local.strftime("%H:%M")
        terms["lesson_days"] = payload.lesson_days
        terms["lesson_start_time"] = payload.lesson_start_time
        terms["lesson_end_time"] = recurring_end_time
        terms["schedule_timezone"] = "Africa/Lagos"
        if is_counterproposal:
            agreement.revision_history = (agreement.revision_history or []) + [{
                "revision": agreement.revision,
                "terms": previous_terms,
                "changed_at": datetime.now(timezone.utc).isoformat(),
                "changed_by": str(user.id),
                "reason": "Tutor counterproposal",
                "proposed_by": "TUTOR",
            }]
            agreement.revision += 1
        agreement.terms = terms
        agreement.status = AgreementStatus.PENDING_LEARNER_APPROVAL
        agreement.tutor_reviewed_at = datetime.now(timezone.utc)
        if arrangement:
            arrangement.preferred_lesson_days = payload.lesson_days

        await NotificationService(self.db).create(
            agreement.requester_user_id,
            NotificationType.AGREEMENT_READY_FOR_LEARNER,
            "Tutoring agreement ready for review",
            "Your tutor proposed the first lesson date and time, plus independent recurring lesson days and times. Review and accept the schedule to enable payment.",
            {"agreement_id": str(agreement.id), "booking_id": str(agreement.booking_id)},
        )
        await self.db.commit()
        await self.db.refresh(agreement)
        await self._send_agreement_email(
            agreement, user, "COUNTERPROPOSAL" if is_counterproposal else "PROPOSAL",
            "LEARNER",
        )
        return agreement

    async def tutor_request_changes(self,user:User,agreement_id:uuid.UUID,payload:AgreementChangeRequest):
        tutor_id=await self.db.scalar(select(TutorProfile.id).where(TutorProfile.user_id==user.id))
        agreement=await self.db.scalar(select(TutoringAgreement).where(TutoringAgreement.id==agreement_id).with_for_update())
        if agreement is None: raise HTTPException(404,"Agreement not found.")
        if tutor_id is None or agreement.tutor_profile_id!=tutor_id: raise HTTPException(403,"You are not the tutor for this agreement.")
        if agreement.status not in {AgreementStatus.PENDING_TUTOR_REVIEW,AgreementStatus.CHANGES_REQUESTED}: raise HTTPException(409,"This agreement cannot be revised now.")
        booking=await self.db.scalar(select(LessonBooking).where(LessonBooking.id==agreement.booking_id).with_for_update())
        if booking is None:
            raise HTTPException(404,"The booking linked to this agreement no longer exists.")
        request=await self.db.get(TutoringRequest,agreement.tutoring_request_id)
        start=payload.start_at
        if start.tzinfo is None or start.utcoffset() is None: raise HTTPException(422,"The proposed start time must include a timezone.")
        start=start.astimezone(timezone.utc); end=start + timedelta(minutes=payload.duration_minutes)
        if start<=datetime.now(timezone.utc): raise HTTPException(422,"The proposed lesson time must be in the future.")
        lagos_start = start.astimezone(timezone(timedelta(hours=1)))
        lagos_end = end.astimezone(timezone(timedelta(hours=1)))
        if lagos_end.date() != lagos_start.date():
            raise HTTPException(422, "The first lesson must finish on the same day it starts.")
        if booking.monthly_arrangement_id:
            from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
            arrangement = await self.db.get(MonthlyTutoringArrangement, booking.monthly_arrangement_id)
            if arrangement and not (arrangement.period_start <= lagos_start.date() <= arrangement.period_end):
                raise HTTPException(422, "The proposed schedule must fall within the paid monthly tutoring period.")
        if request and request.tutoring_mode in {TutoringMode.IN_PERSON, TutoringMode.HYBRID}:
            if payload.location_id is None:
                raise HTTPException(422,"A venue is required for in-person or hybrid tutoring.")
            from app.domain.locations.models.location import Location
            location = await self.db.get(Location, payload.location_id)
            if location is None or not location.is_active:
                raise HTTPException(422,"The proposed venue is unavailable.")
            tutor_profile = await self.db.scalar(select(TutorProfile).options(selectinload(TutorProfile.locations)).where(TutorProfile.id == booking.tutor_profile_id))
            from app.domain.tutoring_requests.services.tutoring_request_service import TutoringRequestService
            if tutor_profile is None or not await TutoringRequestService(self.db)._tutor_serves_location(tutor_profile, payload.location_id):
                raise HTTPException(422,"The proposed venue is outside the tutor's registered service area.")
        # Meeting links are arranged separately after both parties accept
        # the schedule; a counterproposal must not require a link.
        meeting_link = None
        repo=BookingRepository(self.db)
        await repo.lock_requester(booking.requester_user_id); await repo.lock_tutor(booking.tutor_profile_id)
        if await repo.has_tutor_conflict(booking.tutor_profile_id,start,end,exclude_booking_id=booking.id): raise HTTPException(409,"Tutor is unavailable at the proposed time.")
        if await repo.has_requester_conflict(booking.requester_user_id,start,end,exclude_booking_id=booking.id): raise HTTPException(409,"Learner has another booking at the proposed time.")
        old_terms=agreement.terms
        booking.start_at=start; booking.end_at=end; booking.duration_minutes=payload.duration_minutes
        # The active meeting link is assigned only when the tutor schedules
        # the meet-and-greet; schedule negotiation never creates a second link.
        booking.meeting_link = None
        booking.location_id=payload.location_id if request and request.tutoring_mode in {TutoringMode.IN_PERSON, TutoringMode.HYBRID} else None
        booking.lesson_notes=payload.lesson_notes
        from app.domain.locations.models.location import Location
        venue = await self.db.get(Location, booking.location_id) if booking.location_id else None
        new_terms = self._snapshot(booking)
        new_terms["venue"] = venue.name if venue else ("Online lesson" if booking.meeting_link else "Venue to be confirmed")
        new_terms["lesson_days"] = payload.lesson_days
        new_terms["lesson_start_time"] = payload.lesson_start_time
        new_terms["lesson_end_time"] = payload.lesson_end_time
        new_terms["first_lesson_date"] = lagos_start.date().isoformat()
        new_terms["first_lesson_start_time"] = lagos_start.strftime("%H:%M")
        new_terms["first_lesson_end_time"] = lagos_end.strftime("%H:%M")
        new_terms["schedule_timezone"] = "Africa/Lagos"
        agreement.revision += 1; agreement.revision_history=(agreement.revision_history or []) + [{"revision":agreement.revision-1,"terms":old_terms,"changed_at":datetime.now(timezone.utc).isoformat(),"changed_by":str(user.id),"reason":payload.notes}]
        agreement.terms=new_terms; agreement.tutor_notes=payload.notes; agreement.tutor_reviewed_at=datetime.now(timezone.utc); agreement.status=AgreementStatus.PENDING_LEARNER_APPROVAL
        await NotificationService(self.db).create(agreement.requester_user_id,NotificationType.AGREEMENT_READY_FOR_LEARNER,"Tutor proposed revised agreement terms","Your tutor proposed changes to the lesson schedule or arrangement. Review the updated agreement.",{"agreement_id":str(agreement.id),"booking_id":str(booking.id)})
        await self.db.commit()
        await self.db.refresh(agreement)
        await self._send_agreement_email(agreement, user, "PROPOSAL", "LEARNER", payload.notes)
        return agreement

    async def learner_counterproposal(self, user: User, agreement_id: uuid.UUID, payload: LearnerScheduleProposal):
        agreement = await self.db.scalar(select(TutoringAgreement).where(TutoringAgreement.id == agreement_id).with_for_update())
        if agreement is None:
            raise HTTPException(404, "Agreement not found.")
        if agreement.requester_user_id != user.id:
            raise HTTPException(403, "You are not authorised to revise this agreement.")
        if agreement.status != AgreementStatus.PENDING_LEARNER_APPROVAL:
            raise HTTPException(409, "This agreement is not awaiting your response.")
        booking = await self.db.scalar(select(LessonBooking).where(LessonBooking.id == agreement.booking_id).with_for_update())
        if booking is None:
            raise HTTPException(404, "The booking linked to this agreement no longer exists.")
        lagos = timezone(timedelta(hours=1))
        local_start = payload.start_at.astimezone(lagos)
        end_local = local_start + timedelta(minutes=payload.duration_minutes)
        if local_start <= datetime.now(lagos):
            raise HTTPException(422, "The first lesson date and time must be in the future.")
        if end_local.date() != local_start.date():
            raise HTTPException(422, "The first lesson must finish on the same day it starts.")
        if booking.monthly_arrangement_id:
            from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
            arrangement = await self.db.get(MonthlyTutoringArrangement, booking.monthly_arrangement_id)
            if arrangement and not (arrangement.period_start <= local_start.date() <= arrangement.period_end):
                raise HTTPException(422, "The proposed first lesson must fall within the tutoring contract period.")
        start_utc, end_utc = local_start.astimezone(timezone.utc), end_local.astimezone(timezone.utc)
        hour, minute = map(int, payload.lesson_start_time.split(":"))
        recurring_end = hour * 60 + minute + payload.duration_minutes
        if recurring_end >= 1440:
            raise HTTPException(422, "A recurring lesson must finish on the same day it starts.")
        repo = BookingRepository(self.db)
        await repo.lock_requester(booking.requester_user_id)
        await repo.lock_tutor(booking.tutor_profile_id)
        if await repo.has_tutor_conflict(booking.tutor_profile_id, start_utc, end_utc, exclude_booking_id=booking.id):
            raise HTTPException(409, "The tutor is unavailable at the proposed first lesson time.")
        if await repo.has_requester_conflict(booking.requester_user_id, start_utc, end_utc, exclude_booking_id=booking.id):
            raise HTTPException(409, "The learner has another booking at the proposed first lesson time.")
        old_terms = dict(agreement.terms or {})
        booking.start_at, booking.end_at, booking.duration_minutes = start_utc, end_utc, payload.duration_minutes
        booking.meeting_link = None
        terms = dict(old_terms)
        terms.update({
            "start_at": start_utc.isoformat(), "end_at": end_utc.isoformat(),
            "duration_minutes": payload.duration_minutes,
            "first_lesson_date": local_start.date().isoformat(),
            "first_lesson_start_time": local_start.strftime("%H:%M"),
            "first_lesson_end_time": end_local.strftime("%H:%M"),
            "lesson_days": payload.lesson_days,
            "lesson_start_time": payload.lesson_start_time,
            "lesson_end_time": f"{recurring_end // 60:02d}:{recurring_end % 60:02d}",
            "schedule_timezone": "Africa/Lagos",
        })
        agreement.revision_history = (agreement.revision_history or []) + [{
            "revision": agreement.revision, "terms": old_terms,
            "changed_at": datetime.now(timezone.utc).isoformat(),
            "changed_by": str(user.id), "reason": payload.notes, "proposed_by": "LEARNER",
        }]
        agreement.revision += 1
        agreement.terms = terms
        agreement.learner_notes = payload.notes
        agreement.status = AgreementStatus.PENDING_TUTOR_REVIEW
        agreement.learner_accepted_at = None
        tutor = await self.db.get(TutorProfile, agreement.tutor_profile_id)
        if tutor:
            await NotificationService(self.db).create(tutor.user_id, NotificationType.AGREEMENT_READY_FOR_LEARNER,
                "Learner sent a schedule counterproposal", "Review the learner's revised first lesson and recurring schedule. Accept it or send another proposal.",
                {"agreement_id": str(agreement.id), "booking_id": str(booking.id)})
        await self.db.commit()
        await self.db.refresh(agreement)
        await self._send_agreement_email(
            agreement, user, "COUNTERPROPOSAL", "TUTOR", payload.notes
        )
        return agreement

    async def tutor_decide(
        self,
        user: User,
        agreement_id: uuid.UUID,
        decision: str,
        notes: str | None = None,
        background_tasks: BackgroundTasks | None = None,
    ):
        tutor_id = await self.db.scalar(select(TutorProfile.id).where(TutorProfile.user_id == user.id))
        agreement = await self.db.scalar(select(TutoringAgreement).where(TutoringAgreement.id == agreement_id).with_for_update())
        if agreement is None:
            raise HTTPException(404, "Agreement not found.")
        if tutor_id is None or agreement.tutor_profile_id != tutor_id:
            raise HTTPException(403, "You are not authorised to decide on this agreement.")
        if decision == "ACCEPT" and agreement.status != AgreementStatus.PENDING_TUTOR_REVIEW:
            raise HTTPException(409, "This agreement is not awaiting tutor review.")
        if decision == "CANCEL" and agreement.status not in {AgreementStatus.PENDING_TUTOR_REVIEW, AgreementStatus.PENDING_LEARNER_APPROVAL}:
            raise HTTPException(409, "This agreement is no longer open for cancellation.")
        booking = await self.db.scalar(select(LessonBooking).where(LessonBooking.id == agreement.booking_id).with_for_update())
        if booking is None:
            raise HTTPException(404, "The booking linked to this agreement no longer exists.")
        if decision == "CANCEL":
            agreement.status = AgreementStatus.CANCELLED
            agreement.tutor_notes = notes
            booking.status = BookingStatus.CANCELLED
            booking.cancelled_at = datetime.now(timezone.utc)
            booking.cancellation_reason = notes or "Tutor cancelled during schedule negotiation."
            await NotificationService(self.db).create(agreement.requester_user_id, NotificationType.BOOKING_DECLINED,
                "Tutor cancelled schedule negotiation", "The tutor cancelled this tutoring arrangement before an agreement was reached.",
                {"agreement_id": str(agreement.id), "booking_id": str(booking.id)})
            if booking.tutoring_request_id:
                from app.domain.tutoring_requests.services.tutoring_request_service import TutoringRequestService

                await TutoringRequestService(self.db).reopen_after_failed_agreement(
                    booking.tutoring_request_id,
                    agreement.tutor_profile_id,
                    background_tasks,
                )
        elif decision == "ACCEPT":
            terms = agreement.terms or {}
            if not terms.get("lesson_days") or not terms.get("lesson_start_time") or not terms.get("lesson_end_time"):
                raise HTTPException(409, "A complete recurring schedule is required before acceptance.")
            if booking.start_at <= datetime.now(timezone.utc):
                raise HTTPException(409, "The proposed first lesson has passed. Submit a revised proposal.")
            agreement.status = AgreementStatus.SIGNED
            agreement.tutor_reviewed_at = datetime.now(timezone.utc)
            agreement.learner_accepted_at = datetime.now(timezone.utc)
            booking.status = BookingStatus.PENDING_CONFIRMATION
            booking.confirmed_at = None
            if booking.monthly_arrangement_id:
                from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
                arrangement = await self.db.get(MonthlyTutoringArrangement, booking.monthly_arrangement_id)
                if arrangement:
                    arrangement.preferred_lesson_days = list(terms.get("lesson_days") or [])
            await NotificationService(self.db).create(agreement.requester_user_id, NotificationType.AGREEMENT_SIGNED,
                "Tutor accepted your counterproposal", "Both parties have agreed to the tutoring schedule. Payment is now available.",
                {"agreement_id": str(agreement.id), "booking_id": str(booking.id)})
        else:
            raise HTTPException(422, "Choose ACCEPT or CANCEL.")
        await self.db.commit()
        await self.db.refresh(agreement)
        await self._send_agreement_email(
            agreement, user, "CANCELLED" if decision == "CANCEL" else "AGREED",
            "BOTH", notes,
        )
        return agreement

    async def schedule_meet_and_greet(
        self, user: User, agreement_id: uuid.UUID, payload: MeetAndGreetUpdate
    ):
        tutor_id = await self.db.scalar(
            select(TutorProfile.id).where(TutorProfile.user_id == user.id)
        )
        agreement = await self.db.scalar(
            select(TutoringAgreement)
            .where(TutoringAgreement.id == agreement_id)
            .with_for_update()
        )
        if agreement is None:
            raise HTTPException(404, "Agreement not found.")
        if tutor_id is None or agreement.tutor_profile_id != tutor_id:
            raise HTTPException(403, "Only the assigned tutor can schedule the meet and greet.")
        if agreement.status != AgreementStatus.SIGNED:
            raise HTTPException(409, "The tutoring schedule must be accepted by both parties before arranging the meet and greet.")
        now = datetime.now(timezone.utc)
        meet_at = payload.meet_greet_at.astimezone(timezone.utc)
        if meet_at <= now:
            raise HTTPException(422, "The meet-and-greet time must be in the future.")
        booking = await self.db.scalar(
            select(LessonBooking)
            .where(LessonBooking.id == agreement.booking_id)
            .with_for_update()
        )
        if booking is None:
            raise HTTPException(404, "The booking linked to this agreement no longer exists.")
        request = await self.db.get(TutoringRequest, agreement.tutoring_request_id)
        arrangement = None
        if booking.monthly_arrangement_id:
            from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement, MonthlyArrangementStatus
            arrangement = await self.db.scalar(
                select(MonthlyTutoringArrangement)
                .where(MonthlyTutoringArrangement.id == booking.monthly_arrangement_id)
                .with_for_update()
            )
            if arrangement is None or arrangement.status != MonthlyArrangementStatus.ACTIVE:
                raise HTTPException(409, "The parent/learner must complete payment before the meet and greet can be scheduled.")
        paid_payment = await self.db.scalar(
            select(Payment.id).where(
                Payment.status == PaymentStatus.PAID,
                Payment.booking_id == booking.id,
            )
        )
        if paid_payment is None:
            raise HTTPException(409, "A verified successful payment is required before the meet and greet can be scheduled.")
        link = (payload.meeting_link or "").strip() or None
        if request and request.tutoring_mode in {TutoringMode.ONLINE, TutoringMode.HYBRID} and not link:
            raise HTTPException(422, "A valid meeting link is required for an online or hybrid meet and greet.")
        if request and request.tutoring_mode == TutoringMode.IN_PERSON and link:
            raise HTTPException(422, "Meeting links are not applicable to in-person tutoring.")
        booking.meeting_link = link  # one canonical active link; progress logs may replace it later
        if arrangement:
            arrangement.meet_greet_at = meet_at
        terms = dict(agreement.terms or {})
        terms["meet_greet_at"] = meet_at.isoformat()
        # Keep the meeting URL only on LessonBooking.meeting_link. Progress-log
        # updates replace this same canonical field and retain their own history.
        terms.pop("meeting_link", None)
        agreement.terms = terms
        await NotificationService(self.db).create(
            agreement.requester_user_id,
            NotificationType.AGREEMENT_READY_FOR_LEARNER,
            "Meet and greet scheduled",
            "Your tutor scheduled the meet and greet. Open your booking to view the meeting details.",
            {"agreement_id": str(agreement.id), "booking_id": str(booking.id)},
        )
        await self.db.commit()
        await self.db.refresh(agreement)
        return agreement

    async def learner_decide(
        self,
        user: User,
        agreement_id: uuid.UUID,
        payload: AgreementLearnerDecision,
        background_tasks: BackgroundTasks | None = None,
    ):
        agreement=await self.db.scalar(select(TutoringAgreement).where(TutoringAgreement.id==agreement_id).with_for_update())
        if agreement is None: raise HTTPException(404,"Agreement not found.")
        if agreement.requester_user_id!=user.id: raise HTTPException(403,"You are not authorised to decide on this agreement.")
        if payload.decision == "ACCEPT" and agreement.status != AgreementStatus.PENDING_LEARNER_APPROVAL:
            raise HTTPException(409,"This agreement is not awaiting your approval.")
        if payload.decision == "CANCEL" and agreement.status not in {AgreementStatus.PENDING_TUTOR_REVIEW, AgreementStatus.PENDING_LEARNER_APPROVAL}:
            raise HTTPException(409,"This agreement is no longer open for cancellation.")
        booking=await self.db.scalar(select(LessonBooking).where(LessonBooking.id==agreement.booking_id).with_for_update())
        if booking is None:
            raise HTTPException(404,"The booking linked to this agreement no longer exists.")
        notifications = NotificationService(self.db)
        tutor_profile = await self.db.get(TutorProfile, agreement.tutor_profile_id)
        if payload.decision=="CANCEL":
            agreement.status=AgreementStatus.CANCELLED; agreement.learner_notes=payload.notes
            booking.status=BookingStatus.CANCELLED; booking.cancelled_at=datetime.now(timezone.utc); booking.cancellation_reason=payload.notes or "Learner declined the tutoring agreement."
            if tutor_profile:
                await notifications.create(tutor_profile.user_id, NotificationType.BOOKING_DECLINED,
                    "Learner cancelled schedule negotiation", "The parent/learner cancelled this tutoring arrangement before an agreement was reached.",
                    {"agreement_id": str(agreement.id), "booking_id": str(booking.id)})
            if booking.tutoring_request_id:
                from app.domain.tutoring_requests.services.tutoring_request_service import TutoringRequestService

                await TutoringRequestService(self.db).reopen_after_failed_agreement(
                    booking.tutoring_request_id,
                    agreement.tutor_profile_id,
                    background_tasks,
                )
            paid_payment = await self.db.scalar(select(Payment.id).where(Payment.booking_id == booking.id, Payment.status == PaymentStatus.PAID))
            if paid_payment is not None:
                from app.domain.authentication.models.user import UserRole, UserStatus
                admins = list((await self.db.scalars(select(User).where(User.role.in_([UserRole.ADMIN, UserRole.SUPER_ADMIN]), User.status == UserStatus.ACTIVE))).all())
                for admin in admins:
                    await notifications.create(admin.id, NotificationType.ADMIN_NEW_TUTORING_REQUEST, "Agreement declined after payment — refund review required", "The learner declined the tutoring agreement after payment. Review the payment and determine the appropriate refund action.", {"agreement_id": str(agreement.id), "booking_id": str(booking.id), "payment_id": str(paid_payment)})
        else:
            terms = agreement.terms or {}
            if not terms.get("lesson_days") or not terms.get("lesson_start_time") or not terms.get("lesson_end_time"):
                raise HTTPException(409, "The tutor and learner must agree on recurring lesson days and times before signing.")
            if booking.start_at <= datetime.now(timezone.utc):
                raise HTTPException(409,"This proposed lesson time has passed. Ask the tutor to revise the agreement.")
            agreement.status=AgreementStatus.SIGNED; agreement.learner_accepted_at=datetime.now(timezone.utc); agreement.learner_notes=payload.notes
            # Schedule agreement unlocks checkout, but the booking is not confirmed
            # or active until Paystack verifies a successful payment.
            booking.status=BookingStatus.PENDING_CONFIRMATION; booking.confirmed_at=None
            if booking.monthly_arrangement_id:
                from app.domain.session_bookings.models.monthly_arrangement import MonthlyTutoringArrangement
                arrangement = await self.db.scalar(
                    select(MonthlyTutoringArrangement)
                    .where(MonthlyTutoringArrangement.id == booking.monthly_arrangement_id)
                    .with_for_update()
                )
                if arrangement:
                    arrangement.preferred_lesson_days = list(terms.get("lesson_days") or [])
            if tutor_profile:
                await notifications.create(tutor_profile.user_id,NotificationType.AGREEMENT_SIGNED,"Tutoring agreement accepted","The learner accepted the tutoring agreement. The schedule is agreed; the booking will be confirmed after successful payment.",{"agreement_id":str(agreement.id),"booking_id":str(booking.id)})
        await self.db.commit()
        await self.db.refresh(agreement)
        await self._send_agreement_email(
            agreement, user,
            "CANCELLED" if payload.decision == "CANCEL" else "AGREED",
            "BOTH", payload.notes,
        )
        return agreement
