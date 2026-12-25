"""The web API. Three routes, typed replies, and ONE error shape for every 4xx:

{"error": {"code": "...", "message": "..."}}
"""

import os
import re
from typing import Annotated

from fastapi import Depends, FastAPI, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app import data
from app.check import check
from app.provider import Provider, build_prompt, get_provider, provider_name

app = FastAPI(title="Kirana Ask", version="0.1.0")


# ---------- reply shapes (FastAPI checks every reply against these, and /docs shows them) ----------
class Health(BaseModel):
    status: str
    env: str
    rows: int
    provider: str
    version: str


class SalesReply(BaseModel):
    item: str | None
    store: str | None
    month: str | None
    units: int
    amount_inr: int
    rows: int


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")  # an unknown field is a 400, not silently ignored
    question: str = Field(min_length=3, max_length=300)


class AskReply(BaseModel):
    answer: str
    facts: dict
    model: str
    checked: bool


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
    return Health(
        status="ok", env=os.environ.get("ENV_NAME", "local"), rows=len(data.ROWS), provider=provider_name(),
        version="1.1",
    )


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


# ---------- ask in words ----------
MONTHS = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3, "apr": 4, "april": 4,
    "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7, "aug": 8, "august": 8, "sep": 9, "sept": 9,
    "september": 9, "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}  # fmt: skip
MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August",
               "September", "October", "November", "December"]  # fmt: skip
YEAR = 2026  # the sales file covers 2026 only


def pick(question: str) -> tuple[str | None, str | None]:
    """Code, not the model, picks the item and the month, by plain word match."""
    words = re.findall(r"[a-z]+", question.lower())
    item = next((w for w in words if w in data.items()), None)
    month_no = next((MONTHS[w] for w in words if w in MONTHS), None)
    month = f"{YEAR}-{month_no:02d}" if month_no else None
    return item, month


def period_label(month: str | None) -> str:
    if month is None:
        return f"all of {YEAR}"
    return f"{MONTH_NAMES[int(month[5:7]) - 1]} {YEAR}"


def llm() -> Provider:
    """A FastAPI dependency, so tests can swap in another provider with dependency_overrides."""
    return get_provider()


@app.post("/api/ask", response_model=AskReply)
def ask(body: AskRequest, provider: Annotated[Provider, Depends(llm)]) -> AskReply:
    item, month = pick(body.question)
    total = data.total_sales(item=item, month=month)
    facts = {
        "item": item or "all items",
        "period": period_label(month),
        "units": total["units"],
        "amount_inr": total["amount_inr"],
    }
    reply = provider.write(build_prompt(facts))  # the model's only job: words
    answer, checked, _unsupported = check(reply.text, facts)  # code checks every number
    return AskReply(answer=answer, facts=facts, model=provider.model, checked=checked)


# --- Lab P6: the jobs routes ---
from app.jobs_api import router as jobs_router  # noqa: E402

app.include_router(jobs_router)
