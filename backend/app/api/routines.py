"""The current user's routines and the schedule rule for each product in them.

A rule is addressed by its routine and product, PUT /routines/{routine_id}/products/{product_id},
because a product appears at most once per routine (DECISION_LOG.md D-020).
"""

import uuid

from fastapi import APIRouter, Response, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.api.errors import conflict, not_found, unprocessable, violated_constraint
from app.api.products import get_owned_product
from app.auth.dependencies import CurrentUser, DbSession
from app.models import Product, ProductScheduleRule, Routine, User
from app.schemas.routine import (
    RoutineIn,
    RoutineOrderIn,
    RoutineOut,
    RoutineUpdate,
    ScheduleRuleIn,
    ScheduleRuleOut,
    frequency_from_rule,
    frequency_to_columns,
)

router = APIRouter(prefix="/routines", tags=["routines"])

_DUPLICATE_NAME = "You already have a routine with this name"


def _routines_query(user: User):
    return (
        select(Routine)
        .where(Routine.user_id == user.id)
        .options(selectinload(Routine.schedule_rules).selectinload(ProductScheduleRule.product))
    )


def _get_owned_routine(db: Session, user: User, routine_id: uuid.UUID) -> Routine:
    routine = db.scalar(_routines_query(user).where(Routine.id == routine_id))
    if routine is None:
        raise not_found("Routine")
    return routine


def _rule_to_out(rule: ProductScheduleRule) -> ScheduleRuleOut:
    return ScheduleRuleOut(
        product_id=rule.product_id,
        product_name=rule.product.name,
        time_of_day=rule.time_of_day,
        frequency=frequency_from_rule(rule),
    )


def _in_order(routine: Routine) -> list[ProductScheduleRule]:
    """The routine's rules in application order."""
    return sorted(
        routine.schedule_rules, key=lambda rule: (rule.position, rule.product.name.casefold())
    )


def _to_out(routine: Routine) -> RoutineOut:
    rules = _in_order(routine)
    return RoutineOut(
        id=routine.id,
        name=routine.name,
        is_active=routine.is_active,
        rules=[_rule_to_out(rule) for rule in rules],
        created_at=routine.created_at,
        updated_at=routine.updated_at,
    )


def _commit_or_409_on_duplicate_name(db: Session) -> None:
    try:
        db.commit()
    except IntegrityError as error:
        db.rollback()
        if violated_constraint(error) == "uq_routines_user_id_name":
            raise conflict(_DUPLICATE_NAME) from None
        raise


@router.get("")
def list_routines(user: CurrentUser, db: DbSession) -> list[RoutineOut]:
    routines = db.scalars(_routines_query(user).order_by(Routine.name))
    return [_to_out(routine) for routine in routines]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_routine(body: RoutineIn, user: CurrentUser, db: DbSession) -> RoutineOut:
    routine = Routine(user_id=user.id, name=body.name, is_active=body.is_active)
    db.add(routine)
    _commit_or_409_on_duplicate_name(db)
    return _to_out(_get_owned_routine(db, user, routine.id))


@router.get("/{routine_id}")
def get_routine(routine_id: uuid.UUID, user: CurrentUser, db: DbSession) -> RoutineOut:
    return _to_out(_get_owned_routine(db, user, routine_id))


@router.patch("/{routine_id}")
def update_routine(
    routine_id: uuid.UUID, body: RoutineUpdate, user: CurrentUser, db: DbSession
) -> RoutineOut:
    routine = _get_owned_routine(db, user, routine_id)
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(routine, field, value)
    _commit_or_409_on_duplicate_name(db)
    return _to_out(_get_owned_routine(db, user, routine_id))


@router.delete("/{routine_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_routine(routine_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Removes the routine and its rules. The products themselves are kept."""
    db.delete(_get_owned_routine(db, user, routine_id))
    db.commit()


@router.put("/{routine_id}/products/{product_id}")
def set_schedule_rule(
    routine_id: uuid.UUID,
    product_id: uuid.UUID,
    body: ScheduleRuleIn,
    user: CurrentUser,
    db: DbSession,
    response: Response,
) -> ScheduleRuleOut:
    """Add the product to the routine with this rule, or replace its rule if already there.
    201 when added, 200 when replaced."""
    routine = _get_owned_routine(db, user, routine_id)
    product: Product = get_owned_product(db, user, product_id)

    rule = next((r for r in routine.schedule_rules if r.product_id == product.id), None)
    created = rule is None
    if created:
        # A new product goes last in the routine's order.
        last = max((r.position for r in routine.schedule_rules), default=-1)
        rule = ProductScheduleRule(
            user_id=user.id, routine_id=routine.id, product_id=product.id, position=last + 1
        )
        db.add(rule)

    rule.time_of_day = body.time_of_day.value
    for column, value in frequency_to_columns(body.frequency).items():
        setattr(rule, column, value)

    db.commit()
    db.refresh(rule)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _rule_to_out(rule)


@router.delete("/{routine_id}/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_from_routine(
    routine_id: uuid.UUID, product_id: uuid.UUID, user: CurrentUser, db: DbSession
) -> None:
    routine = _get_owned_routine(db, user, routine_id)
    rule = next((r for r in routine.schedule_rules if r.product_id == product_id), None)
    if rule is None:
        raise not_found("Product in this routine")
    db.delete(rule)
    db.commit()


@router.put("/{routine_id}/order")
def set_routine_order(
    routine_id: uuid.UUID, body: RoutineOrderIn, user: CurrentUser, db: DbSession
) -> RoutineOut:
    """Set the order products are applied in. The list must name every product in the routine
    exactly once; anything else is a 422, so a stale screen can't drop or duplicate one."""
    routine = _get_owned_routine(db, user, routine_id)
    rules = {rule.product_id: rule for rule in routine.schedule_rules}
    if len(body.product_ids) != len(rules) or set(body.product_ids) != set(rules):
        raise unprocessable("List every product in this routine exactly once")
    for position, product_id in enumerate(body.product_ids):
        rules[product_id].position = position
    db.commit()
    return _to_out(_get_owned_routine(db, user, routine_id))
