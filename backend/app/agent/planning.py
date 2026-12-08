"""Plans in the database: drafting, answering, approving, and copying to Google (D-054, D-055).

    start      a new draft for 7 days from a date; older unapproved drafts are discarded
    draft      run the planner (in the background) and save its draft and questions
    answer     apply the person's answer to a question
    approve    the person approved: the plan becomes their schedule for its days
    copy       put the approved plan's sessions in the DewBetter calendar in Google

The model never writes to Google. Only `copy` does, after the person approved, and it copies
exactly the sessions they saw (D-055).
"""

import json
import logging
import uuid
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime, time, timedelta
from time import perf_counter

import httpx2 as httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agent import load, loop, rules_planner, wishes
from app.agent.constraints import WINDOWS, check
from app.agent.loop import AgentFailed, Step
from app.agent.problem import DAYS_PER_PLAN, Draft, Problem, Slot
from app.agent.questions import Question, apply_edits
from app.calendar import connection as google_connection
from app.calendar import google
from app.calendar import tools as calendar_tools
from app.config import get_settings
from app.db import SessionLocal
from app.models import (
    CalendarPreferences,
    Plan,
    PlanQuestion,
    PlanSession,
    PlanStep,
    PlanUse,
    User,
)
from app.models.choices import (
    CopyStatus,
    GoogleConnectionStatus,
    PlannedBy,
    PlanStatus,
    PlanStepKind,
    SessionTimeSetBy,
    TimeOfDay,
)

logger = logging.getLogger(__name__)

# The API's background tasks open their own database session with this. Tests replace it.
session_factory: Callable[[], Session] = SessionLocal
# A draft with no new step for this long was cut off, e.g. by a server restart.
STALE_AFTER = timedelta(minutes=15)


class PlanningError(Exception):
    """The request can't be done. The message is safe to show the person."""


class OutOfDate(PlanningError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


# --- starting and drafting -----------------------------------------------------------------------


def start(
    db: Session, user: User, first_day: date | None, time_zone: str, wishes_text: str | None = None
) -> Plan:
    preferences = db.get(CalendarPreferences, user.id)
    if preferences is None:  # planning without Google: the phone's zone and the usual times
        preferences = CalendarPreferences(
            user_id=user.id,
            time_zone=time_zone,
            morning_time=calendar_tools.DEFAULT_MORNING,
            evening_time=calendar_tools.DEFAULT_EVENING,
        )
        db.add(preferences)
        db.flush()
    zone = calendar_tools.parse_time_zone(preferences.time_zone)
    today = _now().astimezone(zone).date()
    first_day = first_day or today
    latest_start = today + timedelta(days=calendar_tools.MAX_DAYS_AHEAD - DAYS_PER_PLAN + 1)
    if not today <= first_day <= latest_start:
        raise PlanningError("A plan can start from today up to 54 days ahead")

    for plan in db.scalars(
        select(Plan).where(
            Plan.user_id == user.id, Plan.status.in_([PlanStatus.DRAFTING, PlanStatus.REVIEW])
        )
    ):
        if plan.status == PlanStatus.DRAFTING and not _stale(db, plan):
            raise PlanningError("A plan is already being drafted")
        plan.status = PlanStatus.DISCARDED

    plan = Plan(
        user_id=user.id,
        first_day=first_day,
        status=PlanStatus.DRAFTING,
        time_zone=preferences.time_zone,
        morning_time=preferences.morning_time,
        evening_time=preferences.evening_time,
        wishes=(wishes_text or "").strip() or None,
    )
    db.add(plan)
    db.commit()
    return plan


def _stale(db: Session, plan: Plan) -> bool:
    last_step = db.scalar(select(func.max(PlanStep.created_at)).where(PlanStep.plan_id == plan.id))
    return _now() - max(plan.updated_at, last_step or plan.updated_at) > STALE_AFTER


def mark_if_stale(db: Session, plan: Plan) -> None:
    if plan.status == PlanStatus.DRAFTING and _stale(db, plan):
        plan.status = PlanStatus.FAILED
        plan.note = "Planning stopped before it finished. Plan again."
        db.commit()


def draft_in_background(plan_id: uuid.UUID) -> None:
    """The API's background task: draft with a database session of its own."""
    with session_factory() as db:
        draft(db, plan_id)


def draft(db: Session, plan_id: uuid.UUID) -> None:
    """Make the plan's draft: the model if it's turned on, the rules planner if not, or if the
    model fails. Each step is saved as it happens, so the app can show progress."""
    plan = db.get(Plan, plan_id)
    user = db.get(User, plan.user_id)
    trace = Trace(db, plan)
    settings = get_settings()
    try:
        last_day = plan.first_day + timedelta(days=DAYS_PER_PLAN - 1)
        busy, calendar = load.read_busy(db, user, plan.first_day, last_day)
        plan.busy = None if busy is None else load.busy_to_json(busy)
        problem = load.build(db, user, plan, busy, _now(), calendar)
        plan.rules_digest = load.digest(list(problem.rules), list(problem.clashes))
        trace.note(_calendar_note(busy, calendar))
        if not problem.rules:
            raise PlanningError("Add products to an active routine first")
        if plan.wishes:
            read = _read_wishes(plan.wishes, problem, trace)
            problem = replace(problem, wishes=read.wishes)
            plan.wishes_read = {
                **wishes.to_json(read),
                "labels": wishes.labels(problem, read.wishes),
            }

        tools = None
        if settings.planner == "assistant":
            trace.note(f"Planning with {settings.planner_model}.")
            try:
                tools = loop.run(problem, trace.record, settings.planner_model)
                plan.planned_by, plan.model = PlannedBy.ASSISTANT, settings.planner_model
            except (AgentFailed, httpx.HTTPError) as error:
                reason = str(error) if isinstance(error, AgentFailed) else "Ollama didn't answer"
                plan.note = f"The assistant didn't finish ({reason}), so the rules planned it."
                trace.note(plan.note)
        if tools is None:
            tools = rules_planner.plan(problem, trace.record)
            plan.planned_by = PlannedBy.RULES
        save_draft(db, plan, problem, tools.draft, tools.questions)
        plan.status = PlanStatus.REVIEW
    except (PlanningError, AgentFailed) as error:
        plan.status, plan.note = PlanStatus.FAILED, str(error)
        trace.note(str(error))
    except Exception:
        logger.exception("Planning %s failed", plan_id)
        db.rollback()
        plan = db.get(Plan, plan_id)
        plan.status, plan.note = PlanStatus.FAILED, "Something went wrong while planning."
    db.commit()


def _read_wishes(text: str, problem: Problem, trace: "Trace") -> wishes.ReadWishes:
    """The person's wishes, read by the planning model and checked (wishes.py). Without the
    model, the whole text is shown back as not used."""
    settings = get_settings()
    if settings.planner != "assistant":
        trace.note("Your wishes need the planning model, which is off, so this week ignores them.")
        return wishes.ReadWishes(unread=(text,))
    started = perf_counter()
    try:
        reply = wishes.ask_model(text, problem, settings.planner_model)
    except (httpx.HTTPError, ValueError):
        trace.note(
            "Couldn't read your wishes (the model didn't answer), so this week ignores them."
        )
        return wishes.ReadWishes(unread=(text,))
    trace.record(
        Step(
            kind=PlanStepKind.MODEL,
            text=f"Read the wishes: {json.dumps(reply, ensure_ascii=False)}",
            duration_ms=round((perf_counter() - started) * 1000),
        )
    )
    read = wishes.check(reply, problem, text)
    understood = "; ".join(wishes.labels(problem, read.wishes)) or "nothing"
    unread = f" Couldn't use: {'; '.join(read.unread)}." if read.unread else ""
    ignored = (
        f" Ignored {len(read.ignored)} reading(s) not in what you wrote." if read.ignored else ""
    )
    trace.note(f"Wishes understood: {understood}.{unread}{ignored}")
    return read


def _calendar_note(busy: list | None, calendar: str) -> str:
    if calendar == "not_connected":
        return "No Google Calendar is connected, so there are no busy times to plan around."
    if busy is None:
        return "Couldn't read Google Calendar, so busy times aren't checked."
    found = "1 busy time" if len(busy) == 1 else f"{len(busy)} busy times"
    return f"Read busy times from Google Calendar: {found} this week."


class Trace:
    """Saves each step of planning as a row of plan_steps, committed at once."""

    def __init__(self, db: Session, plan: Plan) -> None:
        self.db, self.plan = db, plan
        self.position = db.scalar(
            select(func.coalesce(func.max(PlanStep.position), 0)).where(PlanStep.plan_id == plan.id)
        )

    def record(self, step: Step) -> None:
        self.position += 1
        self.db.add(
            PlanStep(
                plan_id=self.plan.id,
                position=self.position,
                kind=step.kind,
                text=step.text,
                tool=step.tool,
                arguments=step.arguments,
                result=step.result,
                duration_ms=step.duration_ms,
                prompt_tokens=step.prompt_tokens,
                output_tokens=step.output_tokens,
            )
        )
        self.db.commit()

    def note(self, text: str, kind: str = PlanStepKind.NOTE) -> None:
        self.record(Step(kind=kind, text=text))


# --- the draft in the database -------------------------------------------------------------------


def save_draft(
    db: Session, plan: Plan, problem: Problem, draft: Draft, questions: list[Question]
) -> None:
    """Write the draft as the plan's sessions, and its questions. Replaces what was there."""
    plan.sessions.clear()
    db.flush()
    for slot in sorted(draft.occupied()):
        rules = sorted(
            (problem.rule(key) for key in draft.in_slot(slot)),
            key=lambda rule: (rule.routine, rule.position, rule.product),
        )
        if slot in draft.picked:
            set_by = SessionTimeSetBy.PERSON
        elif slot in draft.times:
            set_by = SessionTimeSetBy.PLANNER
        else:
            set_by = SessionTimeSetBy.USUAL
        session = PlanSession(
            day=slot.day,
            part=slot.part,
            start_time=draft.time_of(problem, slot),
            time_set_by=set_by,
        )
        session.uses = [
            PlanUse(
                user_id=plan.user_id,
                schedule_rule_id=rule.rule_id,
                product_name=rule.product,
                routine_name=rule.routine,
                position=position,
            )
            for position, rule in enumerate(rules)
        ]
        plan.sessions.append(session)
    plan.skipped = [
        {"rule": str(problem.rule(key).rule_id), "slot": str(slot)}
        for key, slot in sorted(draft.skipped)
    ]
    if plan.wishes_read is not None:
        # A new value, not a change in place, so it's saved.
        not_kept = [miss.text for miss in wishes.misses(problem, draft)]
        plan.wishes_read = {**plan.wishes_read, "not_kept": not_kept}
    if questions is not None and not plan.questions:
        plan.questions = [
            PlanQuestion(
                position=number,
                kind=question.kind,
                day=question.slot.day,
                part=question.slot.part,
                rule_ids=[str(problem.rule(key).rule_id) for key in question.rules],
                title=question.title,
                detail=question.detail,
                ruled_out=question.ruled_out,
                choices=[
                    {
                        "label": choice.label,
                        "detail": choice.detail,
                        "kind": choice.kind,
                        "edits": [_edit_with_ids(problem, edit) for edit in choice.edits],
                    }
                    for choice in question.choices
                ],
            )
            for number, question in enumerate(questions, start=1)
        ]
    db.flush()


def _edit_with_ids(problem: Problem, edit: dict) -> dict:
    """Rule keys like "r2" last one planning run; rule IDs last."""
    if "rule" not in edit:
        return dict(edit)
    return {**edit, "rule": str(problem.rule(edit["rule"]).rule_id)}


def _edit_with_keys(keys: dict[str, str], edit: dict) -> dict:
    if "rule" not in edit:
        return dict(edit)
    if edit["rule"] not in keys:
        raise OutOfDate("Your routines changed since this plan was drafted. Plan again.")
    return {**edit, "rule": keys[edit["rule"]]}


def load_draft(plan: Plan, problem: Problem) -> tuple[Draft, dict[str, str]]:
    """The draft as saved, and the map from rule IDs to this problem's keys."""
    keys = {str(rule.rule_id): rule.key for rule in problem.rules}
    draft = Draft()
    for session in plan.sessions:
        slot = Slot(session.day, session.part)
        for use in session.uses:
            if use.schedule_rule_id is not None and str(use.schedule_rule_id) in keys:
                draft.uses.setdefault(keys[str(use.schedule_rule_id)], set()).add(slot)
        if session.time_set_by != SessionTimeSetBy.USUAL:
            draft.times[slot] = session.start_time
        if session.time_set_by == SessionTimeSetBy.PERSON:
            draft.picked.add(slot)
    for skip in plan.skipped:
        if skip["rule"] in keys:
            draft.skipped.add((keys[skip["rule"]], Slot.parse(skip["slot"])))
    return draft, keys


def _open_questions(plan: Plan, keys: dict[str, str], leave_out: PlanQuestion | None = None):
    return [
        Question(
            kind=row.kind,
            slot=Slot(row.day, row.part),
            rules=[keys.get(rule_id, rule_id) for rule_id in row.rule_ids],
            title=row.title,
            detail=row.detail,
            ruled_out=row.ruled_out,
            choices=[],
        )
        for row in plan.questions
        if row.answer is None and row is not leave_out
    ]


def current_problem(db: Session, user: User, plan: Plan) -> Problem:
    """The plan's problem as it stands now, refusing if the routines changed since drafting."""
    busy = None if plan.busy is None else load.busy_from_json(plan.busy)
    problem = load.build(db, user, plan, busy, _now())
    if load.digest(list(problem.rules), list(problem.clashes)) != plan.rules_digest:
        raise OutOfDate("Your routines changed since this plan was drafted. Plan again.")
    if plan.wishes_read:
        problem = replace(problem, wishes=wishes.from_json(plan.wishes_read).wishes)
    return problem


# --- the person's part ---------------------------------------------------------------------------


def answer(
    db: Session, user: User, plan: Plan, question_id: uuid.UUID, choice: int, at: time | None
) -> None:
    if plan.status != PlanStatus.REVIEW:
        raise PlanningError("This plan isn't waiting for answers")
    row = next((q for q in plan.questions if q.id == question_id), None)
    if row is None:
        raise PlanningError("No such question in this plan")
    if row.answer is not None:
        raise PlanningError("That question is already answered")
    if not 0 <= choice < len(row.choices):
        raise PlanningError("No such choice")

    problem = current_problem(db, user, plan)
    draft, keys = load_draft(plan, problem)
    picked = row.choices[choice]
    edits = [_edit_with_keys(keys, edit) for edit in picked["edits"]]
    slot = Slot(row.day, row.part)
    if picked["kind"] == "pick_time":
        if at is None:
            raise PlanningError("Pick a time")
        earliest, latest = WINDOWS[slot.part]
        if not earliest <= at <= latest:
            raise PlanningError(f"Pick a time from {earliest:%H:%M} to {latest:%H:%M}")
        if problem.starts_at(slot, at) <= problem.now:
            raise PlanningError("That time has already passed")
        edits.append({"op": "time", "slot": str(slot), "time": at.strftime("%H:%M")})

    changed = apply_edits(draft, edits)
    still_open = _open_questions(plan, keys, leave_out=row)
    left = [i for i in check(problem, changed) if not any(q.covers(i) for q in still_open)]
    left = [i for i in left if i.code != "in_the_past"]
    if left:
        raise PlanningError(f"That no longer fits: {left[0].text}. Plan again.")

    save_draft(db, plan, problem, changed, None)
    row.answer, row.answered_at = choice, _now()
    row.answered_time = at if picked["kind"] == "pick_time" else None
    label = picked["label"] if at is None else f"{picked['label']}: {at:%H:%M}"
    Trace(db, plan).note(f"Answered question {row.position}: {label}", PlanStepKind.PERSON)
    db.commit()


def approve(db: Session, user: User, plan: Plan) -> None:
    if plan.status != PlanStatus.REVIEW:
        raise PlanningError("Only a plan waiting for review can be approved")
    if any(row.answer is None for row in plan.questions):
        raise PlanningError("Answer every question first")
    problem = current_problem(db, user, plan)
    draft, _ = load_draft(plan, problem)
    # Sessions that started while the plan waited are simply over; anything else is a fault.
    left = [i for i in check(problem, draft) if i.code != "in_the_past"]
    if left:
        raise PlanningError(f"This plan no longer fits: {left[0].text}. Plan again.")
    plan.status, plan.approved_at = PlanStatus.APPROVED, _now()
    plan.copy_status = CopyStatus.COPYING if _connected(db, user) else CopyStatus.NOT_COPIED
    Trace(db, plan).note("Approved the plan.", PlanStepKind.PERSON)
    db.commit()


def _connected(db: Session, user: User) -> bool:
    connection = google_connection.get_connection(db, user)
    return connection is not None and connection.status == GoogleConnectionStatus.CONNECTED


def start_copy(db: Session, user: User, plan: Plan) -> None:
    """Copy again, e.g. after reconnecting Google or a failed copy."""
    if plan.status != PlanStatus.APPROVED:
        raise PlanningError("Only an approved plan can be copied")
    if not _connected(db, user):
        raise PlanningError("Connect Google Calendar first")
    plan.copy_status = CopyStatus.COPYING
    db.commit()


# --- copying to Google ---------------------------------------------------------------------------


def copy_in_background(plan_id: uuid.UUID) -> None:
    with session_factory() as db:
        copy(db, plan_id)


def copy(db: Session, plan_id: uuid.UUID) -> None:
    """Make Google Calendar match the plan for the days it's in force, from today on: remove
    the events of older plans on those days, and add this plan's sessions."""
    plan = db.get(Plan, plan_id)
    user = db.get(User, plan.user_id)
    zone = calendar_tools.parse_time_zone(plan.time_zone)
    now = _now().astimezone(zone)
    last = plan.first_day + timedelta(days=DAYS_PER_PLAN - 1)
    schedule = load.in_force(db, user, max(now.date(), plan.first_day), last)
    our_days = {day for day, plan_id_in_force in schedule.items() if plan_id_in_force == plan.id}
    failed = False
    try:
        older = db.scalars(
            select(PlanSession).where(
                PlanSession.plan_id != plan.id,
                PlanSession.plan_id.in_(select(Plan.id).where(Plan.user_id == user.id)),
                PlanSession.day.in_(our_days),
                PlanSession.google_event_id.is_not(None),
            )
        ).all()
        for session in older:
            try:
                calendar_tools.delete_session(db, user, session.google_event_id)
            except calendar_tools.UnknownEvent:
                pass  # already gone
            except google.GoogleError:
                failed = True  # kept, so copying again retries the removal
                continue
            session.google_event_id = None
            db.commit()
        for session in plan.sessions:
            start = datetime.combine(session.day, session.start_time, zone)
            if session.day not in our_days or session.google_event_id or start <= now:
                continue
            try:
                session.google_event_id = calendar_tools.create_session(
                    db, user, _routine_session(session)
                )
            except (google.GoogleError, calendar_tools.ToolError):
                failed = True  # logged in calendar_sync_log by the tool; the rest go on
            db.commit()
    except google_connection.NotConnected:
        failed = True
    plan.copy_status = CopyStatus.FAILED if failed else CopyStatus.COPIED
    db.commit()


def _routine_session(session: PlanSession) -> calendar_tools.RoutineSession:
    routines = list(dict.fromkeys(use.routine_name for use in session.uses))
    return calendar_tools.RoutineSession(
        event_date=session.day,
        time_of_day=TimeOfDay(session.part),
        routine_name=" · ".join(routines),
        product_names=tuple(use.product_name for use in session.uses),
        schedule_rule_ids=tuple(
            use.schedule_rule_id for use in session.uses if use.schedule_rule_id is not None
        ),
        start_time=session.start_time,
    )
