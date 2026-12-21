from fastapi import APIRouter, Depends

from server.auth import admin
from server.core.schemas import Enable

from . import service
from .schemas import Agent, AppGrants

router = APIRouter()


@router.put("/agents/{aid}/apps")
def approve_apps(aid: int, data: AppGrants, u=Depends(admin)):
    return service.approve_apps(aid, data, u)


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
