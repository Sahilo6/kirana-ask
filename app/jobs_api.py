"""Lab P6: the jobs routes. They never do the slow work; they only write it down.

    POST /api/jobs        {"month": "2026-11"}  ->  202 at once: the job, state "queued"
    GET  /api/jobs/{id}                          ->  the job as it is now; "done" carries the note

Errors use the app's one shape, through the handlers in app/main.py:
a bad month is a 400 (Pydantic), an unknown job id is a 404.
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Path
from pydantic import BaseModel, ConfigDict, Field

from app import jobs

router = APIRouter(prefix="/api/jobs", tags=["jobs"])


class JobRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$", examples=["2026-11"])


class Job(BaseModel):
    job_id: str
    month: str
    state: str                     # queued | running | done | failed
    created: bool = False          # True only on the call that made the job
    source: str | None = None      # api | schedule
    created_at: str | None = None
    updated_at: str | None = None
    note: str | None = None        # set when done
    written_by: str | None = None  # "model" (check passed) or "code" (check failed)
    check: str | None = None       # pass | fail
    error: str | None = None       # set when failed


def as_job(row: dict, created: bool = False) -> Job:
    return Job(**{k: v for k, v in row.items() if k in Job.model_fields}, created=created)


@router.post("", response_model=Job, status_code=202)
def create(body: JobRequest) -> Job:
    """Write the job and queue one message. Asking again for the same month returns the same job."""
    row, created = jobs.create_job(body.month, source="api")
    return as_job(row, created)


@router.get("/{job_id}", response_model=Job)
def read(job_id: str = Path(pattern=r"^note-\d{4}-\d{2}$")) -> Job:
    row = jobs.get_job(job_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"no job {job_id}")
    return as_job(row)
