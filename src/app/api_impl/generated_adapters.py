from __future__ import annotations

from fastapi import Response
from fastapi.responses import JSONResponse

from app.api_impl import auth_api, health_api, orders_api, products_api, promo_api

try:
    from generated.apis.auth_api_base import BaseAuthApi
    from generated.apis.products_api_base import BaseProductsApi
    from generated.apis.orders_api_base import BaseOrdersApi
    from generated.apis.promo_codes_api_base import BasePromoCodesApi
    from generated.apis.health_api_base import BaseHealthApi
except Exception:
    BaseAuthApi = object
    BaseProductsApi = object
    BaseOrdersApi = object
    BasePromoCodesApi = object
    BaseHealthApi = object


class AuthApiAdapter(BaseAuthApi):
    def auth_login(self, auth_login_request):
        return auth_api.authLogin(auth_login_request)

    def auth_refresh(self, auth_refresh_request):
        return auth_api.authRefresh(auth_refresh_request)

    def auth_register(self, auth_register_request):
        return auth_api.authRegister(auth_register_request)


class ProductsApiAdapter(BaseProductsApi):
    def create_product(self, product_create):
        response = Response()
        payload = products_api.createProduct(product_create, response)
        return JSONResponse(status_code=response.status_code or 201, content=payload)

    def delete_product(self, id: str):
        products_api.deleteProduct(id)
        return Response(status_code=204)

    def get_product_by_id(self, id: str):
        return products_api.getProductById(id)

    def list_products(self, page: int, size: int, status: str, category: str):
        return products_api.listProducts(page=page, size=size, status=status, category=category)

    def update_product(self, id: str, product_update):
        return products_api.updateProduct(id, product_update)


class OrdersApiAdapter(BaseOrdersApi):
    def cancel_order(self, id: str):
        return orders_api.cancelOrder(id)

    def create_order(self, order_create_request):
        response = Response()
        payload = orders_api.createOrder(order_create_request, response)
        return JSONResponse(status_code=response.status_code or 201, content=payload)

    def get_order_by_id(self, id: str):
        return orders_api.getOrderById(id)

    def update_order(self, id: str, order_update_request):
        return orders_api.updateOrder(id, order_update_request)


class PromoCodesApiAdapter(BasePromoCodesApi):
    def create_promo_code(self, promo_code_create_request):
        response = Response()
        promo_api.createPromoCode(promo_code_create_request, response)
        return Response(status_code=response.status_code or 201)


class HealthApiAdapter(BaseHealthApi):
    def health_get(self):
        return health_api.healthGet()
