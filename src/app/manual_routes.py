from __future__ import annotations

from typing import Any, Optional

from fastapi import APIRouter, Header, Body

from app.api_impl.health_api import healthGet
from app.api_impl.auth_api import authLogin, authRefresh
from app.api_impl.products_api import getProductById, listProducts

router = APIRouter()


@router.get("/health")
def health_route():
    return healthGet()


@router.post("/auth/login")
def auth_login_route(body: Any = Body(...)):
    return authLogin(body)


@router.post("/auth/refresh")
def auth_refresh_route(body: Any = Body(...)):
    return authRefresh(body)


@router.get("/products/{id}")
def get_product_route(id: str, authorization: Optional[str] = Header(default=None)):
    return getProductById(id=id, authorization=authorization)


@router.get("/products")
def list_products_route(
    page: int = 0,
    size: int = 20,
    status: Optional[str] = None,
    category: Optional[str] = None,
    authorization: Optional[str] = Header(default=None),
):
    return listProducts(page=page, size=size, status=status, category=category, authorization=authorization)
