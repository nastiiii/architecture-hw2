from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Dict, Optional

from fastapi import Response, Header

from app.db import db_session
from app.security import get_principal, require_role
from app import models_db as m
from app.api_impl.common import to_decimal, normalize_payload


def createPromoCode(body: Any, response: Response, authorization: Optional[str] = Header(default=None)) -> Dict[str, Any]:
    principal = get_principal(authorization)
    require_role(principal, {"SELLER", "ADMIN"})
    payload = normalize_payload(body)

    with db_session() as session:
        promo = m.PromoCodeEntity(
            id=uuid.uuid4(),
            code=payload["code"],
            discount_type=m.PromoDiscountType(payload["discount_type"]),
            discount_value=to_decimal(payload["discount_value"]),
            min_order_amount=to_decimal(payload["min_order_amount"]),
            max_uses=int(payload["max_uses"]),
            current_uses=0,
            valid_from=datetime.fromisoformat(payload["valid_from"].replace("Z", "+00:00")).replace(tzinfo=None),
            valid_until=datetime.fromisoformat(payload["valid_until"].replace("Z", "+00:00")).replace(tzinfo=None),
            active=bool(payload["active"]),
        )
        session.add(promo)
        response.status_code = 201
        return {"status": "created"}
