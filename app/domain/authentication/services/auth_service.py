import asyncio
import hashlib
import html
import logging
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import jwt
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    hash_password,
    hash_refresh_token,
    new_refresh_token,
    verify_password,
)
from app.domain.authentication.models import (
    EmailVerificationToken,
    AccountType,
    PasswordResetToken,
    RefreshSession,
    User,
    UserRole,
    UserStatus,
)
from app.domain.authentication.repositories.refresh_session_repository import (
    RefreshSessionRepository,
)
from app.domain.authentication.repositories.user_repository import UserRepository
from app.domain.authentication.schemas.auth import (
    ChangePasswordRequest,
    ForgotPasswordRequest,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
)


class AuthenticationError(Exception):
    pass


class AccountConflictError(Exception):
    pass


class AccountUnavailableError(Exception):
    pass


logger = logging.getLogger(__name__)


class AuthService:
    def __init__(self, db: AsyncSession):
        self.db = db
        self.users = UserRepository(db)
        self.sessions = RefreshSessionRepository(db)

    async def _issue_tokens(self, user: User) -> tuple[str, str]:
        role = user.role.value if isinstance(user.role, UserRole) else str(user.role)

        access_token = create_access_token(
            subject=str(user.id),
            role=role,
        )

        refresh_token = new_refresh_token()

        refresh_expires_at = datetime.now(UTC) + timedelta(
            days=settings.REFRESH_TOKEN_DAYS
        )

        session = RefreshSession(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=refresh_expires_at,
        )

        await self.sessions.create(session)

        return access_token, refresh_token

    async def register(
        self,
        payload: RegisterRequest,
    ) -> tuple[User, str, str]:
        email = str(payload.email).strip().lower()

        existing_user = await self.users.get_by_email(email)

        if existing_user:
            raise AccountConflictError("An account with this email already exists.")

        phone_number = payload.phone_number.strip() if payload.phone_number else None

        if phone_number:
            existing_phone = await self.users.get_by_phone(phone_number)

            if existing_phone:
                raise AccountConflictError(
                    "An account with this phone number already exists."
                )

        role_map = {
            AccountType.PARENT: UserRole.PARENT,
            AccountType.ADULT_LEARNER: UserRole.ADULT_LEARNER,
            AccountType.TUTOR: UserRole.TUTOR,
        }

        # Public registration must never create an administrator account.
        if payload.account_type not in role_map:
            raise AuthenticationError(
                "This account type cannot be registered publicly."
            )

        user = User(
            first_name=payload.first_name.strip(),
            last_name=payload.last_name.strip(),
            email=email,
            phone_number=phone_number,
            password_hash=hash_password(payload.password),
            role=role_map[payload.account_type],
            account_type=payload.account_type,
            status=UserStatus.ACTIVE,
        )

        try:
            await self.users.create(user)

            access_token, refresh_token = await self._issue_tokens(user)

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise

        await self.db.refresh(user)

        return user, access_token, refresh_token

    async def login(
        self,
        payload: LoginRequest,
    ) -> tuple[User, str, str]:
        email = str(payload.email).strip().lower()

        user = await self.users.get_by_email(email)

        if not user or not verify_password(
            payload.password,
            user.password_hash,
        ):
            raise AuthenticationError("Invalid email or password.")

        if user.status != UserStatus.ACTIVE:
            raise AccountUnavailableError(
                "This account is not currently available for login."
            )

        try:
            access_token, refresh_token = await self._issue_tokens(user)

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise

        return user, access_token, refresh_token

    async def refresh(
        self,
        refresh_token: str,
    ) -> tuple[User, str, str]:
        token_hash = hash_refresh_token(refresh_token)

        session = await self.sessions.get_valid_session(token_hash)

        if not session:
            raise AuthenticationError("Invalid or expired refresh token.")

        user = await self.users.get_by_id(session.user_id)

        if not user or user.status != UserStatus.ACTIVE:
            await self.db.rollback()
            raise AccountUnavailableError("This account is not available.")

        try:
            # Rotate the refresh token: the old one becomes unusable.
            await self.sessions.revoke(session)

            access_token, new_token = await self._issue_tokens(user)

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise

        return user, access_token, new_token

    async def logout(self, refresh_token: str | None) -> None:
        if not refresh_token:
            return

        session = await self.sessions.get_valid_session(
            hash_refresh_token(refresh_token)
        )

        if session:
            try:
                await self.sessions.revoke(session)
                await self.db.commit()

            except Exception:
                await self.db.rollback()
                raise

    async def authenticate_access_token(self, token: str) -> User:
        try:
            payload = jwt.decode(
                token,
                settings.JWT_SECRET_KEY,
                algorithms=[settings.JWT_ALGORITHM],
            )

            if payload.get("type") != "access":
                raise AuthenticationError("Invalid access token.")

            subject = payload.get("sub")

            if not subject:
                raise AuthenticationError("Invalid access token.")

            user_id = uuid.UUID(subject)

        except AuthenticationError:
            raise

        except (jwt.InvalidTokenError, ValueError, TypeError):
            raise AuthenticationError("Invalid or expired access token.")

        user = await self.users.get_by_id(user_id)

        if not user or user.status != UserStatus.ACTIVE:
            raise AccountUnavailableError("This account is not available.")

        return user

    async def change_password(
        self,
        user: User,
        payload: ChangePasswordRequest,
    ) -> None:
        if not verify_password(
            payload.current_password,
            user.password_hash,
        ):
            raise AuthenticationError("Current password is incorrect.")

        if payload.current_password == payload.new_password:
            raise AuthenticationError(
                "Your new password must be different from your current password."
            )

        try:
            user.password_hash = hash_password(payload.new_password)
            user.must_change_password = False

            # Changing a password invalidates every existing refresh session.
            await self.sessions.revoke_all_for_user(user.id)

            await self.db.commit()

        except Exception:
            await self.db.rollback()
            raise

    @staticmethod
    def _hash_reset_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    @staticmethod
    def _send_password_reset_email(recipient: str, reset_url: str) -> None:
        from app.core.email_service import _send_email

        safe_url = html.escape(reset_url, quote=True)
        expiry_minutes = settings.PASSWORD_RESET_TOKEN_MINUTES
        text_content = "\n".join([
            "Hello,",
            "",
            "We received a request to reset your Tutova password.",
            "",
            f"Use this secure link to choose a new password: {reset_url}",
            "",
            f"This link expires in {expiry_minutes} minutes and can only be used once.",
            "",
            "If you did not request this change, ignore this email.",
            "",
            "The Tutova Team",
        ])
        html_content = (
            '<div style="font-family:Arial,sans-serif;color:#263445;max-width:560px;margin:auto">'
            '<div style="background:#102A56;color:#fff;padding:24px;text-align:center"><h1>Tutova</h1></div>'
            '<div style="padding:28px"><h2 style="color:#102A56">Reset your password</h2>'
            '<p>We received a request to reset your Tutova password.</p>'
            f'<p><a href="{safe_url}" style="display:inline-block;background:#1769D2;color:#fff;'
            'padding:13px 22px;border-radius:8px;text-decoration:none">Reset password</a></p>'
            f'<p>This link expires in {expiry_minutes} minutes and can only be used once.</p>'
            '<p>If you did not request this change, you can safely ignore this email.</p>'
            '<p>The Tutova Team</p></div></div>'
        )
        _send_email(recipient, "Reset your Tutova password", text_content, html_content)

    @staticmethod
    def _hash_email_token(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    async def send_email_confirmation(self, user: User) -> None:
        if user.is_email_verified:
            return
        now = datetime.now(UTC)
        recent = await self.db.scalar(
            select(func.max(EmailVerificationToken.created_at)).where(
                EmailVerificationToken.user_id == user.id
            )
        )
        if recent is not None:
            if recent.tzinfo is None:
                recent = recent.replace(tzinfo=UTC)
            if recent > now - timedelta(seconds=60):
                return
        try:
            previous_tokens = await self.db.scalars(
                select(EmailVerificationToken)
                .where(
                    EmailVerificationToken.user_id == user.id,
                    EmailVerificationToken.used_at.is_(None),
                )
                .with_for_update()
            )
            for previous in previous_tokens:
                previous.used_at = now
            raw_token = secrets.token_urlsafe(48)
            token = EmailVerificationToken(
                user_id=user.id,
                token_hash=self._hash_email_token(raw_token),
                expires_at=now + timedelta(hours=24),
            )
            self.db.add(token)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        verify_url = (
            f"{settings.FRONTEND_BASE_URL.rstrip('/')}/verify-email?token={raw_token}"
        )
        from app.core.email_service import _send_email
        await asyncio.to_thread(
            _send_email,
            user.email,
            "Confirm your Tutova email address",
            "\n".join([
                f"Hello {user.first_name},",
                "",
                "Thank you for creating a Tutova account. Confirm your email address using this secure link:",
                verify_url,
                "",
                "This link expires in 24 hours and can only be used once.",
                "",
                "If you did not create this account, you can ignore this email.",
                "",
                "The Tutova Team",
            ]),
            (
                '<div style="font-family:Arial,sans-serif;color:#263445;max-width:560px;margin:auto">'
                '<div style="background:#102A56;color:white;padding:24px;text-align:center">'
                '<h1 style="margin:0">Tutova</h1></div>'
                f'<div style="padding:28px"><h2>Confirm your email address</h2>'
                f'<p>Hello {html.escape(user.first_name)},</p>'
                '<p>Thank you for creating a Tutova account. Confirm your email address '
                'to complete your registration.</p>'
                f'<p><a href="{html.escape(verify_url, quote=True)}" '
                'style="display:inline-block;background:#1769D2;color:#fff;padding:13px 22px;'
                'border-radius:8px;text-decoration:none">Confirm email</a></p>'
                '<p>This link expires in 24 hours and can only be used once.</p>'
                '<p>If you did not create this account, you can ignore this email.</p>'
                '<p>The Tutova Team</p></div></div>'
            ),
        )

    async def verify_email(self, raw_token: str) -> None:
        token_hash = self._hash_email_token(raw_token)
        now = datetime.now(UTC)
        try:
            token = await self.db.scalar(
                select(EmailVerificationToken)
                .where(EmailVerificationToken.token_hash == token_hash)
                .with_for_update()
            )
            if token is None or token.used_at is not None:
                raise AuthenticationError("This confirmation link is invalid or has expired.")
            expires_at = token.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= now:
                token.used_at = now
                await self.db.commit()
                raise AuthenticationError("This confirmation link is invalid or has expired.")
            user = await self.users.get_by_id(token.user_id)
            if user is None:
                raise AuthenticationError("This confirmation link is invalid or has expired.")
            user.is_email_verified = True
            token.used_at = now
            await self.db.commit()
        except AuthenticationError:
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def request_password_reset(self, payload: ForgotPasswordRequest) -> None:
        """Issue a short-lived, single-use reset token without disclosing account existence."""
        email = str(payload.email).strip().lower()
        user = await self.users.get_by_email(email)

        # Keep the public response identical for unknown and known accounts.
        if user is None:
            return

        if (settings.EMAIL_PROVIDER.upper() == "RESEND" and not settings.RESEND_API_KEY) or (settings.EMAIL_PROVIDER.upper() == "SMTP" and (not settings.SMTP_HOST or not settings.SMTP_FROM_EMAIL)):
            logger.warning("Password reset email is not configured; request not sent.")
            return

        now = datetime.now(UTC)
        recent_request = await self.db.scalar(
            select(func.max(PasswordResetToken.created_at)).where(
                PasswordResetToken.user_id == user.id
            )
        )
        if recent_request is not None:
            if recent_request.tzinfo is None:
                recent_request = recent_request.replace(tzinfo=UTC)
            if recent_request > now - timedelta(seconds=60):
                return

        try:
            previous_tokens = await self.db.scalars(
                select(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.used_at.is_(None),
                )
                .with_for_update()
            )
            for previous in previous_tokens:
                previous.used_at = now

            raw_token = secrets.token_urlsafe(48)
            reset_token = PasswordResetToken(
                user_id=user.id,
                token_hash=self._hash_reset_token(raw_token),
                expires_at=now
                + timedelta(minutes=settings.PASSWORD_RESET_TOKEN_MINUTES),
            )
            self.db.add(reset_token)
            await self.db.commit()
        except Exception:
            await self.db.rollback()
            raise

        reset_url = (
            f"{settings.FRONTEND_BASE_URL.rstrip('/')}/reset-password?token={raw_token}"
        )
        try:
            await asyncio.to_thread(
                self._send_password_reset_email,
                user.email,
                reset_url,
            )
        except Exception:
            # Do not reveal account existence or SMTP details through the public API.
            logger.exception("Unable to deliver Tutova password reset email.")

    async def reset_password(self, payload: ResetPasswordRequest) -> None:
        token_hash = self._hash_reset_token(payload.token)
        now = datetime.now(UTC)

        try:
            reset_token = await self.db.scalar(
                select(PasswordResetToken)
                .where(PasswordResetToken.token_hash == token_hash)
                .with_for_update()
            )
            if reset_token is None or reset_token.used_at is not None:
                raise AuthenticationError(
                    "This password reset link is invalid or has expired."
                )

            expires_at = reset_token.expires_at
            if expires_at.tzinfo is None:
                expires_at = expires_at.replace(tzinfo=UTC)
            if expires_at <= now:
                reset_token.used_at = now
                await self.db.commit()
                raise AuthenticationError(
                    "This password reset link is invalid or has expired."
                )

            user = await self.users.get_by_id(reset_token.user_id)
            if user is None:
                raise AuthenticationError(
                    "This password reset link is invalid or has expired."
                )

            user.password_hash = hash_password(payload.new_password)
            user.must_change_password = False
            reset_token.used_at = now

            await self.sessions.revoke_all_for_user(user.id)

            other_tokens = await self.db.scalars(
                select(PasswordResetToken)
                .where(
                    PasswordResetToken.user_id == user.id,
                    PasswordResetToken.id != reset_token.id,
                    PasswordResetToken.used_at.is_(None),
                )
                .with_for_update()
            )
            for other in other_tokens:
                other.used_at = now

            await self.db.commit()
        except AuthenticationError:
            raise
        except Exception:
            await self.db.rollback()
            raise

    async def update_phone_number(
        self,
        user: User,
        phone_number: str | None,
    ) -> User:
        cleaned_phone = phone_number.strip() if phone_number else None

        if cleaned_phone == user.phone_number:
            return user

        if cleaned_phone:
            existing_phone = await self.users.get_by_phone(cleaned_phone)

            if existing_phone and existing_phone.id != user.id:
                raise AccountConflictError(
                    "An account with this phone number already exists."
                )

        try:
            user.phone_number = cleaned_phone

            # A changed phone number must be verified again.
            user.is_phone_verified = False

            await self.db.commit()
            await self.db.refresh(user)

            return user

        except Exception:
            await self.db.rollback()
            raise
