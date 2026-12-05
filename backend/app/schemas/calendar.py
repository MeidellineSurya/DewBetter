"""Request and response shapes for /calendar."""

from datetime import datetime, time
from enum import StrEnum
from typing import Annotated
from zoneinfo import available_timezones

from pydantic import BaseModel, Field, field_validator

from app.schemas.common import StrictInput, TimeZoneName


def known_zone(value: str) -> str:
    if value not in available_timezones():
        raise ValueError("unknown time zone")
    return value


class GoogleState(StrEnum):
    UNAVAILABLE = "unavailable"  # this server has no Google client set up
    NOT_CONNECTED = "not_connected"
    CONNECTED = "connected"
    NEEDS_RECONNECT = "needs_reconnect"  # Google ended access


class PreferencesOut(BaseModel):
    morning_time: time
    evening_time: time
    time_zone: str | None  # null until the app has said where the person is


class CalendarOut(BaseModel):
    google: GoogleState
    connected_at: datetime | None
    # Whether a DewBetter calendar exists in their Google account, as far as we know.
    has_calendar: bool
    last_copied_at: datetime | None
    preferences: PreferencesOut


class PreferencesIn(StrictInput):
    morning_time: time
    evening_time: time
    time_zone: TimeZoneName

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, value: str) -> str:
        return known_zone(value)

    @field_validator("morning_time", "evening_time")
    @classmethod
    def _local(cls, value: time) -> time:
        if value.tzinfo is not None or value.second or value.microsecond:
            raise ValueError("use a local time in whole minutes, like 07:30")
        return value


class ConnectStartIn(StrictInput):
    # Where in the app Google's answer goes, e.g. dewbetter://google-calendar.
    return_url: Annotated[str, Field(min_length=1, max_length=500)]


class ConnectStartOut(BaseModel):
    authorization_url: str  # Google's consent page


class ConnectCompleteIn(StrictInput):
    state: Annotated[str, Field(min_length=1, max_length=200)]
    code: Annotated[str, Field(min_length=1, max_length=2000)]
    time_zone: TimeZoneName  # the phone's, used until the person sets their usual times

    @field_validator("time_zone")
    @classmethod
    def _zone(cls, value: str) -> str:
        return known_zone(value)


class DisconnectIn(StrictInput):
    remove_calendar: bool  # delete the DewBetter calendar and its events from Google


class DisconnectOut(BaseModel):
    calendar_removed: bool
    # False if Google couldn't confirm; the person can check in their Google Account.
    access_ended: bool


class BusyOut(BaseModel):
    start: datetime
    end: datetime  # exclusive
