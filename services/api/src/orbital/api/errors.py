"""Error responses: one format for malformed requests and physical limits.

Both are HTTP 422 with ``{"detail": [{"type", "loc", "msg", ...}]}``, the shape
FastAPI uses for validation errors, so clients handle a single format.
"""

from __future__ import annotations

import math
from typing import Any

from fastapi import FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from orbital.core.errors import DomainError


def _json_safe(value: Any) -> Any:
    """Replace non-finite floats, which JSON cannot carry, with their names."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)  # "nan", "inf", "-inf"
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, list | tuple):
        return [_json_safe(item) for item in value]
    return value


async def _validation_error(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    # The default handler echoes the rejected input; a NaN there would turn the
    # 422 into a 500 when the response is serialized.
    return JSONResponse(
        status_code=422, content={"detail": _json_safe(jsonable_encoder(error.errors()))}
    )


async def _domain_error(_request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, DomainError)
    return JSONResponse(
        status_code=422,
        content={
            "detail": [{"type": error.code, "loc": ["body", *error.loc], "msg": error.message}]
        },
    )


def install(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _validation_error)
    app.add_exception_handler(DomainError, _domain_error)
