from fastapi import APIRouter, Depends, Request

from server.auth import admin
from server.core.schemas import Enable

from . import service

router = APIRouter()


@router.post("/workflows/{wid}/webhook")
def webhook(wid: int, data: Enable, u=Depends(admin)):
    return service.webhook(wid, data, u)


@router.post("/hooks/{wid}", status_code=202)
def inbound(wid: int, request: Request):
    return service.inbound(wid, request)
