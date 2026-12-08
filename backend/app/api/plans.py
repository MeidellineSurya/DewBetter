"""Planning the week: drafts, questions, approval, the copy in Google, and the trace (D-054).

POST /plans                    start a draft; the planner runs in the background
GET  /plans/current            the approved plan in force today
GET  /plans/{id}               a plan, with its progress while it's being drafted
POST /plans/{id}/answers       answer one of its questions
POST /plans/{id}/approve       approve it; copying to Google starts in the background
POST /plans/{id}/copy          copy it to Google again, e.g. after reconnecting
GET  /plans/{id}/trace         every step of how it was planned
"""

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, time, timedelta

from fastapi import APIRouter, BackgroundTasks, status
from sqlalchemy import func, select

from app.agent import load, planning
from app.agent.problem import DAYS_PER_PLAN, WINDOWS
from app.api.errors import conflict, not_found, unprocessable
from app.auth.dependencies import CurrentUser, DbSession
from app.calendar import tools as calendar_tools
from app.models import Plan, PlanStep, ProductScheduleRule, User
from app.models.choices import CopyStatus, PlanStatus
from app.schemas.plan import (
    AnswerIn,
    ChoiceOut,
    DayOut,
    PlanIn,
    PlanOut,
    ProgressOut,
    QuestionOut,
    SessionOut,
    StepOut,
    SummaryOut,
    UseOut,
    WishesOut,
)
from app.security import rate_limit

router = APIRouter(prefix="/plans", tags=["plans"])

# What the planner is doing, in words for the person, by the tool it last called.
DOING = {
    "get_routines": "Reading your routines",
    "get_busy_times": "Checking your calendar",
    "suggest_days": "Finding days for each product",
    "schedule": "Placing products",
    "set_time": "Moving a session around a busy time",
    "check_plan": "Checking the week",
    "ask_person": "Writing a question for you",
    "finish": "Finishing",
}


@contextmanager
def _as_http_errors() -> Iterator[None]:
    try:
        yield
    except planning.OutOfDate as error:
        raise conflict(str(error)) from None
    except planning.PlanningError as error:
        raise conflict(str(error)) from None
    except calendar_tools.ToolError as error:
        raise unprocessable(str(error)) from None


def _owned(db: DbSession, user: User, plan_id: uuid.UUID) -> Plan:
    plan = db.get(Plan, plan_id)
    if plan is None or plan.user_id != user.id:
        raise not_found("Plan")
    planning.mark_if_stale(db, plan)
    return plan


@router.post(
    "",
    status_code=status.HTTP_202_ACCEPTED,
    dependencies=[rate_limit.per_user(rate_limit.PLAN)],
)
def start_plan(
    body: PlanIn, user: CurrentUser, db: DbSession, background: BackgroundTasks
) -> PlanOut:
    with _as_http_errors():
        plan = planning.start(db, user, body.first_day, body.time_zone, body.wishes)
    background.add_task(planning.draft_in_background, plan.id)
    return plan_out(db, user, plan)


@router.get("/current")
def current_plan(user: CurrentUser, db: DbSession) -> PlanOut:
    """The approved plan that is the person's schedule today."""
    # "Today" in the zone the latest plan was made for.
    zone_name = db.scalar(
        select(Plan.time_zone)
        .where(Plan.user_id == user.id, Plan.status == PlanStatus.APPROVED)
        .order_by(Plan.approved_at.desc())
    )
    if zone_name is None:
        raise not_found("Plan")
    today = datetime.now(UTC).astimezone(calendar_tools.parse_time_zone(zone_name)).date()
    plan_id = load.in_force(db, user, today, today).get(today)
    if plan_id is None:
        raise not_found("Plan")
    return plan_out(db, user, db.get(Plan, plan_id))


@router.get("/{plan_id}")
def get_plan(plan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> PlanOut:
    return plan_out(db, user, _owned(db, user, plan_id))


@router.post("/{plan_id}/answers")
def answer_question(
    plan_id: uuid.UUID, body: AnswerIn, user: CurrentUser, db: DbSession
) -> PlanOut:
    plan = _owned(db, user, plan_id)
    with _as_http_errors():
        planning.answer(db, user, plan, body.question_id, body.choice, body.picked_time)
    return plan_out(db, user, plan)


@router.post("/{plan_id}/approve")
def approve_plan(
    plan_id: uuid.UUID, user: CurrentUser, db: DbSession, background: BackgroundTasks
) -> PlanOut:
    plan = _owned(db, user, plan_id)
    with _as_http_errors():
        planning.approve(db, user, plan)
    if plan.copy_status == CopyStatus.COPYING:
        background.add_task(planning.copy_in_background, plan.id)
    return plan_out(db, user, plan)


@router.post("/{plan_id}/copy")
def copy_plan(
    plan_id: uuid.UUID, user: CurrentUser, db: DbSession, background: BackgroundTasks
) -> PlanOut:
    plan = _owned(db, user, plan_id)
    with _as_http_errors():
        planning.start_copy(db, user, plan)
    background.add_task(planning.copy_in_background, plan.id)
    return plan_out(db, user, plan)


@router.get("/{plan_id}/trace")
def plan_trace(plan_id: uuid.UUID, user: CurrentUser, db: DbSession) -> list[StepOut]:
    plan = _owned(db, user, plan_id)
    steps = db.scalars(
        select(PlanStep).where(PlanStep.plan_id == plan.id).order_by(PlanStep.position)
    )
    return [StepOut.model_validate(step, from_attributes=True) for step in steps]


# --- the plan as the app shows it ---------------------------------------------------------------


def plan_out(db: DbSession, user: User, plan: Plan) -> PlanOut:
    db.refresh(plan)
    zone = calendar_tools.parse_time_zone(plan.time_zone)
    busy = load.busy_from_json(plan.busy)
    days = [plan.first_day + timedelta(days=n) for n in range(DAYS_PER_PLAN)]
    open_rows = [q for q in plan.questions if q.answer is None]
    day_outs = []
    for day in days:
        start = datetime.combine(day, WINDOWS["am"][0], zone)
        end = datetime.combine(day + timedelta(days=1), time(), zone)
        day_outs.append(
            DayOut(
                day=day,
                busy=[
                    f"{max(b.start, start).strftime('%H:%M')}–"
                    f"{'24:00' if b.end >= end else b.end.strftime('%H:%M')}"
                    for b in busy
                    if b.start < end and start < b.end
                ],
                sessions=[
                    SessionOut(
                        part=s.part,
                        start_time=s.start_time,
                        time_set_by=s.time_set_by,
                        products=[
                            UseOut(product_name=u.product_name, routine_name=u.routine_name)
                            for u in s.uses
                        ],
                    )
                    for s in plan.sessions
                    if s.day == day
                ],
                open_questions=[q.part for q in open_rows if q.day == day],
            )
        )

    steps = db.execute(
        select(func.count(PlanStep.id), func.max(PlanStep.position)).where(
            PlanStep.plan_id == plan.id
        )
    ).one()
    last_tool = db.scalar(
        select(PlanStep.tool)
        .where(PlanStep.plan_id == plan.id, PlanStep.tool.is_not(None))
        .order_by(PlanStep.position.desc())
    )
    return PlanOut(
        id=plan.id,
        first_day=plan.first_day,
        last_day=days[-1],
        status=plan.status,
        planned_by=plan.planned_by,
        model=plan.model,
        note=plan.note,
        wishes=plan.wishes,
        wishes_read=(
            WishesOut(
                understood=plan.wishes_read.get("labels", []),
                unread=plan.wishes_read.get("unread", []),
                not_kept=plan.wishes_read.get("not_kept", []),
            )
            if plan.wishes_read
            else None
        ),
        calendar_checked=plan.busy is not None,
        copy_status=plan.copy_status,
        approved_at=plan.approved_at,
        created_at=plan.created_at,
        progress=ProgressOut(
            steps=steps[0],
            doing=DOING.get(last_tool, "Getting ready") if plan.status == "drafting" else None,
        ),
        summary=SummaryOut(
            sessions=len(plan.sessions),
            open_questions=len(open_rows),
            kept_apart=_kept_apart(db, user, plan),
        ),
        days=day_outs,
        questions=[
            QuestionOut(
                id=q.id,
                position=q.position,
                kind=q.kind,
                day=q.day,
                part=q.part,
                title=q.title,
                detail=q.detail,
                ruled_out=q.ruled_out,
                choices=[
                    ChoiceOut(label=c["label"], detail=c["detail"], kind=c["kind"])
                    for c in q.choices
                ],
                answer=q.answer,
                answered_time=q.answered_time,
            )
            for q in plan.questions
        ],
    )


def _kept_apart(db: DbSession, user: User, plan: Plan) -> list[str]:
    """The clashes both of whose products are in the plan: "AHA toner & Night serum"."""
    rule_ids = {u.schedule_rule_id for s in plan.sessions for u in s.uses if u.schedule_rule_id}
    if not rule_ids:
        return []
    product_ids = set(
        db.scalars(
            select(ProductScheduleRule.product_id).where(ProductScheduleRule.id.in_(rule_ids))
        )
    )
    return [" & ".join(clash.names) for clash in load.clashes_for(db, user, product_ids)]
