import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, EmailStr, StringConstraints

from app.schemas.common import StrictInput


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


# Validated by email-validator (syntax only, no DNS lookups), then lowercased to match the
# database's lowercase-email constraint.
Email = Annotated[EmailStr, BeforeValidator(_strip), AfterValidator(str.lower)]

# Length is the only rule (DECISION_LOG.md D-018). Not stripped: spaces are allowed and count.
# The upper bound caps hashing work per request.
NewPassword = Annotated[str, StringConstraints(min_length=12, max_length=128)]
# Login doesn't re-apply the length rule: a wrong password is a 401, not a 422.
LoginPassword = Annotated[str, StringConstraints(max_length=128)]


class RegisterRequest(StrictInput):
    email: Email
    password: NewPassword


class LoginRequest(StrictInput):
    email: Email
    password: LoginPassword


class RefreshRequest(StrictInput):
    refresh_token: Annotated[str, StringConstraints(min_length=1, max_length=200)]


class TokenPair(BaseModel):
    access_token: str
    refresh_token: str
    token_type: Literal["bearer"] = "bearer"
    # Seconds until the access token expires.
    expires_in: int


class UserOut(BaseModel):
    id: uuid.UUID
    email: str
    created_at: datetime
