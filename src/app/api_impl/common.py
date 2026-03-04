from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Any, Dict, Optional, List, Tuple

from sqlalchemy import select, desc
from sqlalchemy.orm import Session

from app.errors import AppError
from app import models_db as m

ORDER_RATE_LIMIT_MINUTES = int(os.getenv("ORDER_RATE_LIMIT_MINUTES", "2"))


def dt_now() -> datetime:
    return datetime.utcnow()


def to_decimal(x: Any) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def normalize_payload(body: Any) -> Dict[str, Any]:
    if isinstance(body, dict):
        return body
    if hasattr(body, "model_dump"):
        data = body.model_dump()
        if isinstance(data, dict):
            return data
    if hasattr(body, "dict"):
        data = body.dict()
        if isinstance(data, dict):
            return data
    if hasattr(body, "__dict__"):
        data = dict(body.__dict__)
        if isinstance(data, dict):
            return data
    raise AppError("VALIDATION_ERROR", "Invalid request body", 400)


def product_to_response(p: m.ProductEntity) -> Dict[str, Any]:
    return {
        "id": str(p.id),
        "seller_id": str(p.seller_id) if p.seller_id else None,
        "name": p.name,
        "description": p.description,
        "price": float(p.price),
        "stock": int(p.stock),
        "category": p.category,
        "status": p.status.value if hasattr(p.status, "value") else str(p.status),
        "created_at": p.created_at.isoformat(),
        "updated_at": p.updated_at.isoformat(),
    }


def order_to_response(o: m.OrderEntity, promo_code: Optional[str]) -> Dict[str, Any]:
    return {
        "id": str(o.id),
        "user_id": str(o.user_id),
        "status": o.status.value if hasattr(o.status, "value") else str(o.status),
        "promo_code": promo_code,
        "total_amount": float(o.total_amount),
        "discount_amount": float(o.discount_amount),
        "items": [
            {
                "id": str(i.id),
                "product_id": str(i.product_id),
                "quantity": int(i.quantity),
                "price_at_order": float(i.price_at_order),
            }
            for i in o.items
        ],
        "created_at": o.created_at.isoformat(),
        "updated_at": o.updated_at.isoformat(),
    }


def last_operation_time(session: Session, user_id: uuid.UUID, op_type: m.OperationType) -> Optional[datetime]:
    q = (
        select(m.UserOperationEntity.created_at)
        .where(m.UserOperationEntity.user_id == user_id, m.UserOperationEntity.operation_type == op_type)
        .order_by(desc(m.UserOperationEntity.created_at))
        .limit(1)
    )
    return session.execute(q).scalar_one_or_none()


def rate_limit_check(session: Session, user_id: uuid.UUID, op_type: m.OperationType) -> None:
    last = last_operation_time(session, user_id, op_type)
    if last is None:
        return
    if (dt_now() - last) < timedelta(minutes=ORDER_RATE_LIMIT_MINUTES):
        raise AppError("ORDER_LIMIT_EXCEEDED", "Order operation rate limit exceeded", 429)


def require_owner_or_admin(principal, owner_user_id: uuid.UUID) -> None:
    if principal.role == "ADMIN":
        return
    if str(owner_user_id) != principal.user_id:
        raise AppError("ORDER_OWNERSHIP_VIOLATION", "Order belongs to another user", 403)


def load_products_for_items(session: Session, items: List[Dict[str, Any]]) -> Dict[uuid.UUID, m.ProductEntity]:
    ids = [uuid.UUID(it["product_id"]) for it in items]
    rows = session.execute(select(m.ProductEntity).where(m.ProductEntity.id.in_(ids))).scalars().all()
    return {p.id: p for p in rows}


def check_catalog_and_stock(products: Dict[uuid.UUID, m.ProductEntity], items: List[Dict[str, Any]]) -> None:
    insufficient: List[Dict[str, Any]] = []
    for it in items:
        pid = uuid.UUID(it["product_id"])
        qty = int(it["quantity"])

        p = products.get(pid)
        if p is None:
            raise AppError("PRODUCT_NOT_FOUND", f"Product {pid} not found", 404)
        if p.status != m.ProductStatus.ACTIVE:
            raise AppError("PRODUCT_INACTIVE", f"Product {pid} is inactive", 409)
        if int(p.stock) < qty:
            insufficient.append({"product_id": str(pid), "requested": qty, "available": int(p.stock)})

    if insufficient:
        raise AppError("INSUFFICIENT_STOCK", "Not enough stock", 409, {"items": insufficient})


def reserve_stock(products: Dict[uuid.UUID, m.ProductEntity], items: List[Dict[str, Any]]) -> None:
    for it in items:
        pid = uuid.UUID(it["product_id"])
        qty = int(it["quantity"])
        products[pid].stock = int(products[pid].stock) - qty


def restore_stock(session: Session, order: m.OrderEntity) -> None:
    for oi in order.items:
        p = session.execute(select(m.ProductEntity).where(m.ProductEntity.id == oi.product_id)).scalar_one()
        p.stock = int(p.stock) + int(oi.quantity)


def calc_total(items: List[Tuple[Decimal, int]]) -> Decimal:
    total = Decimal("0.00")
    for price, qty in items:
        total += price * Decimal(qty)
    return total


def apply_promo(session: Session, promo_code: Optional[str], total: Decimal) -> Tuple[Optional[m.PromoCodeEntity], Decimal, Decimal]:
    if not promo_code:
        return None, Decimal("0.00"), total

    promo: Optional[m.PromoCodeEntity] = session.execute(select(m.PromoCodeEntity).where(m.PromoCodeEntity.code == promo_code)).scalar_one_or_none()
    if promo is None:
        raise AppError("PROMO_CODE_INVALID", "Promo code invalid", 422)

    now = dt_now()
    if (not promo.active) or int(promo.current_uses) >= int(promo.max_uses) or not (promo.valid_from <= now <= promo.valid_until):
        raise AppError("PROMO_CODE_INVALID", "Promo code invalid", 422)

    if total < to_decimal(promo.min_order_amount):
        raise AppError("PROMO_CODE_MIN_AMOUNT", "Order amount below promo min", 422)

    discount = Decimal("0.00")
    if promo.discount_type == m.PromoDiscountType.PERCENTAGE:
        discount = (total * to_decimal(promo.discount_value) / Decimal("100.00"))
        cap = total * Decimal("0.70")
        if discount > cap:
            discount = cap
    else:
        discount = min(to_decimal(promo.discount_value), total)

    new_total = total - discount
    promo.current_uses = int(promo.current_uses) + 1
    return promo, discount, new_total


def recalculate_existing_promo(promo: m.PromoCodeEntity, total: Decimal) -> Tuple[Decimal, Decimal]:
    now = dt_now()
    if (not promo.active) or int(promo.current_uses) > int(promo.max_uses) or not (promo.valid_from <= now <= promo.valid_until):
        raise AppError("PROMO_CODE_INVALID", "Promo code invalid", 422)
    if total < to_decimal(promo.min_order_amount):
        raise AppError("PROMO_CODE_MIN_AMOUNT", "Order amount below promo min", 422)

    discount = Decimal("0.00")
    if promo.discount_type == m.PromoDiscountType.PERCENTAGE:
        discount = (total * to_decimal(promo.discount_value) / Decimal("100.00"))
        cap = total * Decimal("0.70")
        if discount > cap:
            discount = cap
    else:
        discount = min(to_decimal(promo.discount_value), total)
    return discount, total - discount
