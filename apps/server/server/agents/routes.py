from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse

from server.auth import admin
from server.core.schemas import Enable

from . import downloads, service
from .schemas import Agent

router = APIRouter()


@router.post("/agents")
def add_agent(data: Agent, u=Depends(admin)):
    return service.add_agent(data, u)


@router.post("/agents/{aid}/rotate")
def rotate(aid: int, u=Depends(admin)):
    return service.rotate(aid, u)


@router.patch("/agents/{aid}")
def update_agent(aid: int, data: Agent | Enable, u=Depends(admin)):
    return service.update_agent(aid, data, u)


@router.delete("/agents/{aid}")
def delete_agent(aid: int, u=Depends(admin)):
    return service.delete_agent(aid, u)


@router.get(
    "/agents/downloads/{target}",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {"schema": {"type": "string", "format": "binary"}}}}},
)
def download_agent(target: downloads.Target, source: bool = False, u=Depends(admin)):
    response = downloads.download(target, source)
    service.record_download(u, target, source)
    return response
