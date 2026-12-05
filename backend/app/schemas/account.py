"""Request and response shapes for /account (DECISION_LOG.md D-060)."""

from pydantic import BaseModel

from app.schemas.auth import LoginPassword
from app.schemas.common import StrictInput


class DeleteAccountIn(StrictInput):
    password: LoginPassword  # asked again, even though the person is signed in
    # Also delete the DewBetter calendar and its events from Google, if there is one.
    remove_google_calendar: bool


class DeleteAccountOut(BaseModel):
    # False with Google connected means the DewBetter calendar is still in Google: access had
    # ended, so only the person can remove it there.
    google_calendar_removed: bool
