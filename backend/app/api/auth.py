"""Registration, login, token refresh and logout (DECISION_LOG.md D-017, D-018)."""

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.errors import conflict, violated_constraint
from app.auth.dependencies import CurrentUser, DbSession
from app.auth.passwords import (
    burn_verification_time,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.auth.tokens import create_access_token, hash_refresh_token, new_refresh_token
from app.config import get_settings
from app.models import RefreshToken, User
from app.schemas.auth import LoginRequest, RefreshRequest, RegisterRequest, TokenPair, UserOut
from app.security import rate_limit

router = APIRouter(prefix="/auth", tags=["auth"])

# One message for unknown email and wrong password, so login can't be used to probe accounts.
_BAD_LOGIN = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Incorrect email or password"
)
_BAD_REFRESH = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or expired refresh token"
)


def _issue_tokens(db: Session, user: User) -> TokenPair:
    """Create an access token and store a new refresh token. The caller commits."""
    settings = get_settings()
    refresh_token = new_refresh_token()
    db.add(
        RefreshToken(
            user_id=user.id,
            token_hash=hash_refresh_token(refresh_token),
            expires_at=datetime.now(UTC) + timedelta(days=settings.refresh_token_ttl_days),
        )
    )
    return TokenPair(
        access_token=create_access_token(user.id),
        refresh_token=refresh_token,
        expires_in=settings.access_token_ttl_minutes * 60,
    )


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit.per_address(rate_limit.REGISTER)],
)
def register(body: RegisterRequest, db: DbSession) -> TokenPair:
    user = User(email=body.email, password_hash=hash_password(body.password))
    db.add(user)
    try:
        db.flush()
    except IntegrityError as error:
        db.rollback()
        if violated_constraint(error) == "uq_users_email":
            raise conflict("An account with this email already exists") from None
        raise
    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/login", dependencies=[rate_limit.per_address(rate_limit.LOGIN)])
def login(body: LoginRequest, db: DbSession) -> TokenPair:
    # Also per account, so guessing one person's password from many addresses is slow too.
    rate_limit.check(rate_limit.LOGIN_ACCOUNT, body.email)
    user = db.scalar(select(User).where(User.email == body.email))
    if user is None:
        burn_verification_time(body.password)
        raise _BAD_LOGIN
    if not verify_password(body.password, user.password_hash):
        raise _BAD_LOGIN

    # Upgrade hashes made with older, weaker parameters while we have the plain password.
    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)

    tokens = _issue_tokens(db, user)
    db.commit()
    return tokens


@router.post("/refresh", dependencies=[rate_limit.per_address(rate_limit.REFRESH)])
def refresh(body: RefreshRequest, db: DbSession) -> TokenPair:
    """Swap a refresh token for a new pair. Each refresh token works exactly once."""
    now = datetime.now(UTC)
    # FOR UPDATE locks the row, so two simultaneous refreshes with the same token can't both win.
    stored = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == hash_refresh_token(body.refresh_token))
        .with_for_update()
    )
    if stored is None:
        raise _BAD_REFRESH

    if stored.revoked_at is not None:
        # A used or logged-out token came back. The likeliest explanation is that it was
        # stolen, so end every session for this user and make them log in again.
        db.execute(
            update(RefreshToken)
            .where(RefreshToken.user_id == stored.user_id, RefreshToken.revoked_at.is_(None))
            .values(revoked_at=now)
        )
        db.commit()
        raise _BAD_REFRESH

    if stored.expires_at <= now:
        raise _BAD_REFRESH

    stored.revoked_at = now
    tokens = _issue_tokens(db, db.get(User, stored.user_id))
    db.commit()
    return tokens


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
def logout(body: RefreshRequest, db: DbSession) -> None:
    """Revoke a refresh token. Doesn't need an access token, so an app whose access token has
    expired can still log out. Unknown or already-revoked tokens also return 204."""
    stored = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == hash_refresh_token(body.refresh_token)
        )
    )
    if stored is not None and stored.revoked_at is None:
        stored.revoked_at = datetime.now(UTC)
        db.commit()


@router.get("/me")
def me(user: CurrentUser) -> UserOut:
    return UserOut(id=user.id, email=user.email, created_at=user.created_at)
