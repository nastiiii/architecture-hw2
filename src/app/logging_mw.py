from __future__ import annotations

import json
import time
import uuid
from typing import Callable, Awaitable, Optional

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response

from app.security import get_current_user_id, reset_current_user_id, set_current_authorization

SENSITIVE_FIELDS = {"password"}


def _mask_sensitive(raw: Optional[str]) -> Optional[str]:
    if raw is None:
        return None
    try:
        payload = json.loads(raw)
    except Exception:
        return raw

    def mask(obj):
        if isinstance(obj, dict):
            out = {}
            for k, v in obj.items():
                if k.lower() in SENSITIVE_FIELDS:
                    out[k] = "***"
                else:
                    out[k] = mask(v)
            return out
        if isinstance(obj, list):
            return [mask(x) for x in obj]
        return obj

    return json.dumps(mask(payload), ensure_ascii=False)


class JsonLoggingMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        start = time.time()
        request_id = str(uuid.uuid4())
        reset_current_user_id()
        set_current_authorization(request.headers.get("authorization"))

        body_bytes = b""
        body_text: Optional[str] = None
        if request.method in ("POST", "PUT", "DELETE"):
            try:
                body_bytes = await request.body()
                body_text = body_bytes.decode("utf-8", errors="ignore")
            except Exception:
                body_text = None
                body_bytes = b""

        async def receive() -> dict:
            return {"type": "http.request", "body": body_bytes, "more_body": False}

        request = Request(request.scope, receive)

        request.state.request_id = request_id

        response = await call_next(request)

        duration_ms = int((time.time() - start) * 1000)

        user_id = get_current_user_id()
        log = {
            "request_id": request_id,
            "method": request.method,
            "endpoint": request.url.path,
            "status_code": response.status_code,
            "duration_ms": duration_ms,
            "user_id": user_id,
            "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        if body_text is not None:
            log["request_body"] = _mask_sensitive(body_text)

        print(json.dumps(log, ensure_ascii=False))
        response.headers["X-Request-Id"] = request_id
        return response
