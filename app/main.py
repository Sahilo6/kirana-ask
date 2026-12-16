"""The web API. Two routes, typed replies, and ONE error shape for every 4xx:

{"error": {"code": "...", "message": "..."}}
"""

import os

from fastapi import FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import data

app = FastAPI(title="Kirana Ask", version="0.1.0")


# ---------- reply shapes (FastAPI checks every reply against these, and /docs shows them) ----------
class Health(BaseModel):
    status: str
    env: str
    rows: int


class SalesReply(BaseModel):
    item: str | None
    store: str | None
    month: str | None
    units: int
    amount_inr: int
    rows: int


# ---------- one error shape ----------
class ApiError(Exception):
    """An error we raise on purpose, e.g. an unknown item."""

    def __init__(self, status: int, code: str, message: str):
        self.status, self.code, self.message = status, code, message


def error_json(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


@app.exception_handler(ApiError)
async def on_api_error(_request: Request, exc: ApiError) -> JSONResponse:
    return error_json(exc.status, exc.code, exc.message)


@app.exception_handler(RequestValidationError)
async def on_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
    # FastAPI's default is a 422 with a long list. We answer 400, in our one shape.
    first = exc.errors()[0]
    where = ".".join(str(p) for p in first.get("loc", []) if p != "query")
    return error_json(400, "bad_request", f"{where}: {first.get('msg', 'invalid value')}")


@app.exception_handler(StarletteHTTPException)
async def on_http_error(_request: Request, exc: StarletteHTTPException) -> JSONResponse:
    # Starlette raises this for unknown routes (404) and wrong methods (405).
    code = "not_found" if exc.status_code == 404 else "http_error"
    return error_json(exc.status_code, code, str(exc.detail))


def check_known(name: str, value: str | None, allowed: list[str]) -> None:
    if value is not None and value not in allowed:
        raise ApiError(400, f"unknown_{name}", f"{name} must be one of: {', '.join(allowed)}")


# ---------- routes ----------
@app.get("/api/health", response_model=Health)
def health() -> Health:
    return Health(status="ok", env=os.environ.get("ENV_NAME", "local"), rows=len(data.ROWS))


@app.get("/api/sales", response_model=SalesReply)
def sales(
    item: str | None = None,
    store: str | None = None,
    month: str | None = Query(None, pattern=r"^\d{4}-\d{2}$", description="like 2026-03"),
) -> SalesReply:
    check_known("item", item, data.items())
    check_known("store", store, data.stores())
    check_known("month", month, data.months())
    total = data.total_sales(item=item, store=store, month=month)
    return SalesReply(item=item, store=store, month=month, **total)
