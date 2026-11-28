"""Uniform error envelope: ``{"error": {code, message, retryable, correlation_id,
details}}``. ``code`` and ``details[].code`` are stable identifiers that the web
client translates; ``message`` is an English fallback for developers and logs."""

from __future__ import annotations

import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

logger = logging.getLogger("glowlabs.api")


class ApiError(Exception):
    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        *,
        retryable: bool = False,
        details: list[dict[str, Any]] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.retryable = retryable
        self.details = details or []


def not_found(code: str = "not_found") -> ApiError:
    return ApiError(404, code, "Resource not found.")


def _envelope(
    status: int, code: str, message: str, retryable: bool, details: list[dict[str, Any]]
) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={
            "error": {
                "code": code,
                "message": message,
                "retryable": retryable,
                "correlation_id": str(uuid.uuid4()),
                "details": details,
            }
        },
    )


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return _envelope(exc.status_code, exc.code, exc.message, exc.retryable, exc.details)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        details = [
            {
                "field": ".".join(str(p) for p in err["loc"] if p not in ("body", "query", "path")),
                "code": err["type"],
            }
            for err in exc.errors()
        ]
        return _envelope(422, "validation_error", "Request validation failed.", False, details)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {404: "not_found", 405: "method_not_allowed"}.get(exc.status_code, "http_error")
        return _envelope(exc.status_code, code, str(exc.detail), False, [])

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        response = _envelope(500, "internal_error", "Unexpected server error.", True, [])
        # Log the type only: exception text may carry request data.
        logger.error("unhandled error: %s", type(exc).__name__, exc_info=exc)
        return response
