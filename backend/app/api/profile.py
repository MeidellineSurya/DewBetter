"""The current user's skin profile. Each user has at most one, so there is no ID in the path."""

from fastapi import APIRouter, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import not_found
from app.auth.dependencies import CurrentUser, DbSession
from app.models import AvoidedIngredient, SkinProfile, User
from app.schemas.profile import AvoidedIngredientOut, ProfileIn, ProfileOut

router = APIRouter(prefix="/profile", tags=["profile"])


def _load_profile(db: Session, user: User) -> SkinProfile | None:
    return db.scalar(
        select(SkinProfile)
        .where(SkinProfile.user_id == user.id)
        .options(selectinload(SkinProfile.avoided_ingredients))
    )


def _to_out(profile: SkinProfile) -> ProfileOut:
    return ProfileOut(
        skin_type=profile.skin_type,
        is_sensitive=profile.is_sensitive,
        concerns=profile.concerns,
        avoided_ingredients=[
            AvoidedIngredientOut(name=a.raw_name, reason=a.reason, ingredient_id=a.ingredient_id)
            for a in profile.avoided_ingredients
        ],
        updated_at=profile.updated_at,
    )


@router.get("")
def get_profile(user: CurrentUser, db: DbSession) -> ProfileOut:
    profile = _load_profile(db, user)
    if profile is None:
        raise not_found("Profile")
    return _to_out(profile)


@router.put("")
def put_profile(
    body: ProfileIn, user: CurrentUser, db: DbSession, response: Response
) -> ProfileOut:
    """Create the profile, or replace it entirely. 201 when created, 200 when replaced."""
    profile = _load_profile(db, user)
    created = profile is None
    if created:
        profile = SkinProfile(user_id=user.id)
        db.add(profile)

    profile.skin_type = body.skin_type.value if body.skin_type else None
    profile.is_sensitive = body.is_sensitive
    profile.concerns = [concern.value for concern in body.concerns]

    # Delete the old list before inserting the new one. In a single flush SQLAlchemy inserts
    # before it deletes, which would trip the unique (profile, name) constraint whenever the
    # new list repeats an old name.
    profile.avoided_ingredients.clear()
    db.flush()
    profile.avoided_ingredients.extend(
        AvoidedIngredient(raw_name=item.name, reason=item.reason)
        for item in body.avoided_ingredients
    )

    db.commit()
    db.refresh(profile)
    response.status_code = status.HTTP_201_CREATED if created else status.HTTP_200_OK
    return _to_out(profile)
