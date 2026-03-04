from __future__ import annotations

import uuid
from decimal import Decimal
from typing import Any, Dict, Optional, List, Tuple

from fastapi import Response, Header
from sqlalchemy import select, func

from app.db import db_session
from app.errors import AppError
from app.security import get_principal, require_role
from app import models_db as m
from app.api_impl.common import (
    rate_limit_check,
    require_owner_or_admin,
    load_products_for_items,
    check_catalog_and_stock,
    reserve_stock,
    restore_stock,
    calc_total,
    apply_promo,
    recalculate_existing_promo,
    to_decimal,
    dt_now,
    order_to_response,
    normalize_payload,
)


def createOrder(body: Any, response: Response, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    require_role(principal, {"USER", "ADMIN"})
    user_id = uuid.UUID(principal.user_id)
    payload = normalize_payload(body)

    items = payload["items"]
    promo_code = payload.get("promo_code")

    with db_session() as session:
        rate_limit_check(session, user_id, m.OperationType.CREATE_ORDER)

        active = session.execute(
            select(func.count())
            .select_from(m.OrderEntity)
            .where(m.OrderEntity.user_id == user_id, m.OrderEntity.status.in_([m.OrderStatus.CREATED, m.OrderStatus.PAYMENT_PENDING]))
        ).scalar_one()
        if int(active) > 0:
            raise AppError("ORDER_HAS_ACTIVE", "User already has active order", 409)

        products = load_products_for_items(session, items)
        check_catalog_and_stock(products, items)
        reserve_stock(products, items)

        price_items: List[Tuple[Decimal, int]] = []
        order = m.OrderEntity(
            id=uuid.uuid4(),
            user_id=user_id,
            status=m.OrderStatus.CREATED,
            promo_code_id=None,
            total_amount=Decimal("0.00"),
            discount_amount=Decimal("0.00"),
        )
        session.add(order)

        for it in items:
            pid = uuid.UUID(it["product_id"])
            qty = int(it["quantity"])
            price = to_decimal(products[pid].price)
            price_items.append((price, qty))
            oi = m.OrderItemEntity(
                id=uuid.uuid4(),
                order_id=order.id,
                product_id=pid,
                quantity=qty,
                price_at_order=price,
            )
            session.add(oi)

        total = calc_total(price_items)
        promo, discount, new_total = apply_promo(session, promo_code, total)
        order.discount_amount = discount
        order.total_amount = new_total
        order.promo_code_id = promo.id if promo else None
        order.updated_at = dt_now()

        session.add(m.UserOperationEntity(id=uuid.uuid4(), user_id=user_id, operation_type=m.OperationType.CREATE_ORDER))

        response.status_code = 201
        session.flush()
        session.refresh(order)
        promo_str = promo.code if promo else None
        return order_to_response(order, promo_str)


def getOrderById(id: str, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    oid = uuid.UUID(id)

    with db_session() as session:
        order: Optional[m.OrderEntity] = session.execute(select(m.OrderEntity).where(m.OrderEntity.id == oid)).scalar_one_or_none()
        if order is None:
            raise AppError("ORDER_NOT_FOUND", f"Order {id} not found", 404)

        if principal.role == "SELLER":
            raise AppError("ACCESS_DENIED", "Access denied", 403)
        require_owner_or_admin(principal, order.user_id)

        promo_code = None
        if order.promo_code_id:
            promo = session.execute(select(m.PromoCodeEntity).where(m.PromoCodeEntity.id == order.promo_code_id)).scalar_one_or_none()
            promo_code = promo.code if promo else None

        return order_to_response(order, promo_code)


def updateOrder(id: str, body: Any, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    oid = uuid.UUID(id)
    payload = normalize_payload(body)

    with db_session() as session:
        order: Optional[m.OrderEntity] = session.execute(select(m.OrderEntity).where(m.OrderEntity.id == oid)).scalar_one_or_none()
        if order is None:
            raise AppError("ORDER_NOT_FOUND", f"Order {id} not found", 404)

        if principal.role == "SELLER":
            raise AppError("ACCESS_DENIED", "Access denied", 403)
        require_owner_or_admin(principal, order.user_id)

        if order.status != m.OrderStatus.CREATED:
            raise AppError("INVALID_STATE_TRANSITION", "Update allowed only in CREATED", 409)

        rate_limit_check(session, order.user_id, m.OperationType.UPDATE_ORDER)
        restore_stock(session, order)

        for oi in list(order.items):
            session.delete(oi)

        items = payload["items"]
        products = load_products_for_items(session, items)
        check_catalog_and_stock(products, items)
        reserve_stock(products, items)

        price_items: List[Tuple[Decimal, int]] = []
        for it in items:
            pid = uuid.UUID(it["product_id"])
            qty = int(it["quantity"])
            price = to_decimal(products[pid].price)
            price_items.append((price, qty))
            session.add(m.OrderItemEntity(id=uuid.uuid4(), order_id=order.id, product_id=pid, quantity=qty, price_at_order=price))

        total = calc_total(price_items)

        promo_code = None
        promo_obj: Optional[m.PromoCodeEntity] = None
        discount = Decimal("0.00")
        new_total = total

        if order.promo_code_id:
            promo_obj = session.execute(select(m.PromoCodeEntity).where(m.PromoCodeEntity.id == order.promo_code_id)).scalar_one_or_none()
            promo_code = promo_obj.code if promo_obj else None

            if promo_obj and total >= to_decimal(promo_obj.min_order_amount):
                discount, new_total = recalculate_existing_promo(promo_obj, total)
                order.promo_code_id = promo_obj.id
            else:
                if promo_obj and int(promo_obj.current_uses) > 0:
                    promo_obj.current_uses = int(promo_obj.current_uses) - 1
                order.promo_code_id = None
                promo_code = None
                discount = Decimal("0.00")
                new_total = total

        order.discount_amount = discount
        order.total_amount = new_total
        order.updated_at = dt_now()

        session.add(m.UserOperationEntity(id=uuid.uuid4(), user_id=order.user_id, operation_type=m.OperationType.UPDATE_ORDER))

        session.flush()
        session.refresh(order)

        return order_to_response(order, promo_code)


def cancelOrder(id: str, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    oid = uuid.UUID(id)

    with db_session() as session:
        order: Optional[m.OrderEntity] = session.execute(select(m.OrderEntity).where(m.OrderEntity.id == oid)).scalar_one_or_none()
        if order is None:
            raise AppError("ORDER_NOT_FOUND", f"Order {id} not found", 404)

        if principal.role == "SELLER":
            raise AppError("ACCESS_DENIED", "Access denied", 403)
        require_owner_or_admin(principal, order.user_id)

        if order.status not in (m.OrderStatus.CREATED, m.OrderStatus.PAYMENT_PENDING):
            raise AppError("INVALID_STATE_TRANSITION", "Cancel allowed only from CREATED/PAYMENT_PENDING", 409)

        restore_stock(session, order)

        promo_code = None
        if order.promo_code_id:
            promo = session.execute(select(m.PromoCodeEntity).where(m.PromoCodeEntity.id == order.promo_code_id)).scalar_one_or_none()
            if promo and int(promo.current_uses) > 0:
                promo.current_uses = int(promo.current_uses) - 1
            promo_code = promo.code if promo else None
            order.promo_code_id = None

        order.status = m.OrderStatus.CANCELED
        order.updated_at = dt_now()

        session.flush()
        session.refresh(order)
        return order_to_response(order, promo_code)
