from typing import Literal

from fastapi import APIRouter, Depends, Query
from pydantic import AwareDatetime

from server.auth import member, operator, require, reviewer
from server.runs.queueing import Run

from . import approvals, lifecycle, previews, service
from .schemas import Review

router = APIRouter()


@router.post("/workflows/{wid}/run", status_code=202)
def manual(wid: int, data: Run, u=Depends(operator)):
    return service.manual(wid, data, u)


@router.get("/runs")
def run_history(
    page: int = Query(1, ge=1, le=2147483647),
    size: int = Query(10, ge=1, le=250),
    q: str = Query("", max_length=200),
    status: Literal[
        "queued",
        "awaiting_approval",
        "approval_expired",
        "action_rejected",
        "running",
        "pending",
        "approved",
        "rejected",
        "succeeded",
        "failed",
        "cancelled",
        "uncertain",
    ]
    | None = None,
    source: Literal["manual", "schedule", "webhook", "email", "service"] | None = None,
    since: AwareDatetime | None = None,
    until: AwareDatetime | None = None,
    sort: Literal[
        "id", "workflow", "status", "source", "computer", "started"
    ] = "started",
    direction: Literal["asc", "desc"] = "desc",
    u=Depends(member),
):
    return service.run_history(
        page, size, q, status, source, since, until, sort, direction, u
    )


@router.get("/runs/{rid}")
def get_run(rid: int, u=Depends(member)):
    return service.get_run(rid, u)


@router.post("/runs/{rid}/retry", status_code=202, dependencies=[Depends(require("content"))])
def retry(rid: int, u=Depends(operator)):
    return service.retry(rid, u)


@router.post("/runs/{rid}/cancel")
def cancel(rid: int, u=Depends(operator)):
    return lifecycle.cancel(rid, u)


@router.get("/runs/{rid}/approval/preview")
def preview(rid: int, u=Depends(require("content"))):
    return previews.read(rid, u, approvals.identities, approvals.rights)


@router.post("/runs/{rid}/approval")
def decision(rid: int, data: approvals.Decision, u=Depends(reviewer)):
    return approvals.decide(rid, data, u)


@router.post("/runs/{rid}/review")
def review(rid: int, data: Review, u=Depends(reviewer)):
    return lifecycle.review(rid, data, u)
