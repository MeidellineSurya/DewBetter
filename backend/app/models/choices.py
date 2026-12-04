"""Allowed values for the schema's fixed-choice columns.

Each column stores plain text, and a named CHECK constraint limits it to these values
(see DECISION_LOG.md D-011). The API layer in Phase 3 reuses the same enums for validation.
"""

from enum import StrEnum


class SkinType(StrEnum):
    NORMAL = "normal"
    DRY = "dry"
    OILY = "oily"
    COMBINATION = "combination"


class SkinConcern(StrEnum):
    ACNE = "acne"
    AGING = "aging"
    HYPERPIGMENTATION = "hyperpigmentation"
    REDNESS = "redness"


class TimeOfDay(StrEnum):
    """When a product is used, as set in a routine's schedule rule."""

    AM = "am"
    PM = "pm"
    BOTH = "both"  # morning and evening
    EITHER = "either"  # the scheduler picks


class FrequencyKind(StrEnum):
    DAILY = "daily"
    EVERY_N_DAYS = "every_n_days"  # every_n_days = 2 means every other day
    TIMES_PER_WEEK = "times_per_week"
    WEEKDAYS = "weekdays"  # specific days, 0 = Monday ... 6 = Sunday


class InteractionKind(StrEnum):
    """How two ingredients must be kept apart."""

    AVOID_SAME_DAY = "avoid_same_day"
    AVOID_SAME_SESSION = "avoid_same_session"  # fine on one day if one is AM and the other PM
    USE_WITH_CAUTION = "use_with_caution"  # a flag for the user, not a hard scheduling rule


class ConflictSource(StrEnum):
    """Why two products are marked as never-together."""

    INGREDIENT_RULE = "ingredient_rule"  # derived from an ingredient interaction
    USER = "user"  # the user declared it


class IngredientSource(StrEnum):
    """Where a row of the ingredient database comes from (DECISION_LOG.md D-025)."""

    COSING = "cosing"  # the EU CosIng inventory snapshot
    CURATED = "curated"  # added by us, for a label name CosIng lacks; must carry a citation


class MatchMethod(StrEnum):
    """How a label entry was matched to a database ingredient (DECISION_LOG.md D-027)."""

    EXACT = "exact"  # same INCI name after normalizing
    ALIAS = "alias"  # same as one of the ingredient's other names, e.g. its INCI USA name
    FUZZY = "fuzzy"  # close enough in spelling, e.g. an OCR misread; has a score below 1


class FlagSeverity(StrEnum):
    """How prominently a personalized flag is shown."""

    WARNING = "warning"  # something the user said they avoid
    CAUTION = "caution"  # a cited reason to be careful, given this user's profile
    INFO = "info"  # cited advice that applies to everyone using the ingredient


class CleanupMethod(StrEnum):
    """How a scan's text became its ingredient list (DECISION_LOG.md D-037)."""

    MODEL = "model"  # the fine-tuned cleanup model
    SPLITTER = "splitter"  # the rule-based splitter, by choice (typed lists, or model turned off)
    SPLITTER_FALLBACK = "splitter_fallback"  # the splitter, because the model failed


class ScanInputMethod(StrEnum):
    PHOTO_OCR = "photo_ocr"
    TYPED = "typed"


class CalendarAction(StrEnum):
    CREATE = "create"
    UPDATE = "update"
    DELETE = "delete"


class SyncStatus(StrEnum):
    SUCCEEDED = "succeeded"
    FAILED = "failed"


class PlanStatus(StrEnum):
    """Where a week's plan is in its life (DECISION_LOG.md D-054)."""

    DRAFTING = "drafting"  # the planner is working on it
    REVIEW = "review"  # ready for the person to see, perhaps with questions to answer
    APPROVED = "approved"  # the person approved it: their schedule for its days
    DISCARDED = "discarded"  # replaced by a newer draft before it was approved
    FAILED = "failed"  # no plan could be made; `note` says why


class PlannedBy(StrEnum):
    ASSISTANT = "assistant"  # the planning model
    RULES = "rules"  # the rules planner, because the model failed or is turned off


class CopyStatus(StrEnum):
    """Whether an approved plan's sessions are in Google Calendar."""

    NOT_COPIED = "not_copied"  # no Google Calendar, or not approved yet
    COPYING = "copying"
    COPIED = "copied"
    FAILED = "failed"  # some sessions didn't reach Google; copying again retries them


class SessionTimeSetBy(StrEnum):
    USUAL = "usual"  # the person's usual morning or evening time
    PLANNER = "planner"  # moved by the planner, within 90 minutes, around a busy time
    PERSON = "person"  # picked by the person, answering a question


class QuestionKind(StrEnum):
    BUSY = "busy"  # a session is busy, with nothing free nearby
    SHORT = "short"  # a product can't have a turn it's due


class PlanStepKind(StrEnum):
    """One entry in a plan's trace."""

    NOTE = "note"  # something the code did, like reading the calendar
    MODEL = "model"  # a reply from the model
    TOOL = "tool"  # a tool call, its arguments and its result
    NUDGE = "nudge"  # a reminder sent when the model replied without calling a tool
    PERSON = "person"  # the person answered a question or approved the plan


class GoogleConnectionStatus(StrEnum):
    """Whether DewBetter can currently reach a person's Google Calendar."""

    CONNECTED = "connected"
    # Google ended access (expired, revoked, or unused): only the person can renew it.
    NEEDS_RECONNECT = "needs_reconnect"
    # The person disconnected. The row stays, to remember a calendar they chose to keep.
    DISCONNECTED = "disconnected"
