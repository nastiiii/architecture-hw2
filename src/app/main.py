from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.errors import app_error_handler, unhandled_error_handler, AppError, error_response
from app.logging_mw import JsonLoggingMiddleware
from app.manual_routes import router as manual_router
from generated.main import app as generated_app


app = FastAPI(title="Marketplace API (Contract-first)", version="1.0.0")
app.add_middleware(JsonLoggingMiddleware)
app.add_exception_handler(AppError, app_error_handler)
app.add_exception_handler(Exception, unhandled_error_handler)


@app.exception_handler(RequestValidationError)
async def request_validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    details = {
        "violations": [
            {
                "field": ".".join(str(x) for x in err.get("loc", [])),
                "message": err.get("msg", "validation error"),
            }
            for err in exc.errors()
        ]
    }
    return JSONResponse(status_code=400, content=error_response("VALIDATION_ERROR", "Validation failed", details))


app.include_router(manual_router)
app.include_router(generated_app.router)
