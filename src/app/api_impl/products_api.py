from __future__ import annotations

import uuid
from typing import Any, Dict, Optional

from fastapi import Response, Header
from sqlalchemy import select, func, desc, and_

from app.db import db_session
from app.errors import AppError
from app.security import get_principal, require_role
from app import models_db as m
from app.api_impl.common import product_to_response, to_decimal, dt_now, normalize_payload


def listProducts(
    page: int = 0,
    size: int = 20,
    status: Optional[str] = None,
    category: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
) -> Dict[str, Any]:
    get_principal(authorization)

    with db_session() as session:
        conds = []
        if status:
            conds.append(m.ProductEntity.status == m.ProductStatus(status))
        if category:
            conds.append(m.ProductEntity.category == category)

        base = select(m.ProductEntity)
        if conds:
            base = base.where(and_(*conds))

        total_q = select(func.count()).select_from(base.subquery())
        total = int(session.execute(total_q).scalar_one())

        q = base.order_by(desc(m.ProductEntity.created_at)).offset(page * size).limit(size)
        rows = session.execute(q).scalars().all()

        return {"items": [product_to_response(p) for p in rows], "totalElements": total, "page": page, "size": size}


def createProduct(body: Any, response: Response, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    require_role(principal, {"SELLER", "ADMIN"})
    payload = normalize_payload(body)

    with db_session() as session:
        p = m.ProductEntity(
            id=uuid.uuid4(),
            seller_id=uuid.UUID(principal.user_id) if principal.role == "SELLER" else None,
            name=payload["name"],
            description=payload.get("description"),
            price=to_decimal(payload["price"]),
            stock=int(payload["stock"]),
            category=payload["category"],
            status=m.ProductStatus(payload["status"]),
        )
        session.add(p)
        response.status_code = 201
        return product_to_response(p)


def getProductById(id: str, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    get_principal(authorization)
    pid = uuid.UUID(id)

    with db_session() as session:
        p = session.execute(select(m.ProductEntity).where(m.ProductEntity.id == pid)).scalar_one_or_none()
        if p is None:
            raise AppError("PRODUCT_NOT_FOUND", f"Product {id} not found", 404)
        return product_to_response(p)


def updateProduct(id: str, body: Any, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    require_role(principal, {"SELLER", "ADMIN"})
    pid = uuid.UUID(id)
    payload = normalize_payload(body)

    with db_session() as session:
        p: Optional[m.ProductEntity] = session.execute(select(m.ProductEntity).where(m.ProductEntity.id == pid)).scalar_one_or_none()
        if p is None:
            raise AppError("PRODUCT_NOT_FOUND", f"Product {id} not found", 404)

        if principal.role == "SELLER" and (p.seller_id is None or str(p.seller_id) != principal.user_id):
            raise AppError("ACCESS_DENIED", "Access denied", 403)

        p.name = payload["name"]
        p.description = payload.get("description")
        p.price = to_decimal(payload["price"])
        p.stock = int(payload["stock"])
        p.category = payload["category"]
        p.status = m.ProductStatus(payload["status"])
        p.updated_at = dt_now()

        return product_to_response(p)


def deleteProduct(id: str, authorization: Optional[str] = Header(default=None)) -> None:
    principal = get_principal(authorization)
    require_role(principal, {"SELLER", "ADMIN"})
    pid = uuid.UUID(id)

    with db_session() as session:
        p: Optional[m.ProductEntity] = session.execute(select(m.ProductEntity).where(m.ProductEntity.id == pid)).scalar_one_or_none()
        if p is None:
            raise AppError("PRODUCT_NOT_FOUND", f"Product {id} not found", 404)

        if principal.role == "SELLER" and (p.seller_id is None or str(p.seller_id) != principal.user_id):
            raise AppError("ACCESS_DENIED", "Access denied", 403)

        p.status = m.ProductStatus.ARCHIVED
        p.updated_at = dt_now()
        return None
