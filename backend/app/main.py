from __future__ import annotations

import logging
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.config import Settings, get_settings
from app.errors import AppError, ERROR_MESSAGES
from app.routers import accounts, auth, budgets, categories, health, imports, stats, transactions

logger = logging.getLogger(__name__)


def _error_payload(code: str, message: str, detail: Any) -> dict[str, Any]:
    return {"code": code, "message": message, "detail": detail}


def create_app() -> FastAPI:
    settings = Settings()
    app = FastAPI(title="Bookkeeping API", version="0.1.0")
    app.state.settings = settings
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )

    @app.on_event("startup")
    def validate_configuration() -> None:
        current_settings = get_settings()
        current_settings.validate_startup()

    @app.exception_handler(AppError)
    def handle_app_error(_: Request, exc: AppError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=_error_payload(exc.code, exc.message, exc.detail),
        )

    @app.exception_handler(RequestValidationError)
    def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        detail = [
            {
                "field": ".".join(str(part) for part in error.get("loc", []) if part != "body"),
                "message": error.get("msg", "参数无效"),
            }
            for error in exc.errors()
        ]
        return JSONResponse(
            status_code=422,
            content=_error_payload("VALIDATION_ERROR", ERROR_MESSAGES["VALIDATION_ERROR"], detail),
        )

    @app.exception_handler(HTTPException)
    def handle_http_error(_: Request, exc: HTTPException) -> JSONResponse:
        code = "NOT_FOUND" if exc.status_code == 404 else "HTTP_ERROR"
        message = ERROR_MESSAGES.get(code, str(exc.detail) if isinstance(exc.detail, str) else "请求失败")
        detail = exc.detail if isinstance(exc.detail, (dict, list)) else None
        return JSONResponse(status_code=exc.status_code, content=_error_payload(code, message, detail))

    @app.exception_handler(Exception)
    def handle_unexpected_error(_: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled application error", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=_error_payload("INTERNAL_ERROR", ERROR_MESSAGES["INTERNAL_ERROR"], None),
        )

    app.include_router(health.router, prefix="/api/v1")
    app.include_router(auth.router, prefix="/api/v1")
    app.include_router(accounts.router, prefix="/api/v1")
    app.include_router(categories.router, prefix="/api/v1")
    app.include_router(transactions.router, prefix="/api/v1")
    app.include_router(imports.router, prefix="/api/v1")
    app.include_router(stats.router, prefix="/api/v1")
    app.include_router(budgets.router, prefix="/api/v1")
    return app


app = create_app()
