"""The current user's products. Every query is scoped to the user (DECISION_LOG.md D-019)."""

import uuid

from fastapi import APIRouter, status
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.api.errors import not_found
from app.auth.dependencies import CurrentUser, DbSession
from app.models import Product, ProductIngredient, User
from app.schemas.product import ProductIn, ProductIngredientOut, ProductOut, ProductUpdate

router = APIRouter(prefix="/products", tags=["products"])


def get_owned_product(db: Session, user: User, product_id: uuid.UUID) -> Product:
    """The user's product, or 404. Another user's product is also a 404."""
    product = db.scalar(
        select(Product)
        .where(Product.id == product_id, Product.user_id == user.id)
        .options(selectinload(Product.ingredients))
    )
    if product is None:
        raise not_found("Product")
    return product


def _replace_ingredients(db: Session, product: Product, names: list[str]) -> None:
    # Delete first, then insert: see the note in api/profile.py about flush order.
    product.ingredients.clear()
    db.flush()
    product.ingredients.extend(
        ProductIngredient(position=position, raw_name=name)
        for position, name in enumerate(names, start=1)
    )


def _to_out(product: Product) -> ProductOut:
    return ProductOut(
        id=product.id,
        name=product.name,
        brand=product.brand,
        notes=product.notes,
        ingredients=[
            ProductIngredientOut(
                position=line.position, name=line.raw_name, ingredient_id=line.ingredient_id
            )
            for line in product.ingredients
        ],
        created_at=product.created_at,
        updated_at=product.updated_at,
    )


@router.get("")
def list_products(user: CurrentUser, db: DbSession) -> list[ProductOut]:
    products = db.scalars(
        select(Product)
        .where(Product.user_id == user.id)
        .options(selectinload(Product.ingredients))
        .order_by(Product.name, Product.created_at)
    )
    return [_to_out(product) for product in products]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_product(body: ProductIn, user: CurrentUser, db: DbSession) -> ProductOut:
    product = Product(user_id=user.id, name=body.name, brand=body.brand, notes=body.notes)
    db.add(product)
    _replace_ingredients(db, product, body.ingredients)
    db.commit()
    db.refresh(product)
    return _to_out(product)


@router.get("/{product_id}")
def get_product(product_id: uuid.UUID, user: CurrentUser, db: DbSession) -> ProductOut:
    return _to_out(get_owned_product(db, user, product_id))


@router.patch("/{product_id}")
def update_product(
    product_id: uuid.UUID, body: ProductUpdate, user: CurrentUser, db: DbSession
) -> ProductOut:
    product = get_owned_product(db, user, product_id)
    changes = body.model_dump(exclude_unset=True)

    for field in ("name", "brand", "notes"):
        if field in changes:
            setattr(product, field, changes[field])
    if "ingredients" in changes:
        _replace_ingredients(db, product, changes["ingredients"])

    db.commit()
    db.refresh(product)
    return _to_out(product)


@router.delete("/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_product(product_id: uuid.UUID, user: CurrentUser, db: DbSession) -> None:
    """Also removes the product from every routine (database cascade). Scans keep their text."""
    db.delete(get_owned_product(db, user, product_id))
    db.commit()
