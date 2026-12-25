from fastapi import APIRouter, Depends

from server.auth import admin
from server.core.schemas import Enable

from . import service
from .schemas import Workflow

router = APIRouter()


@router.post("/workflows")
def workflow(data: Workflow, u=Depends(admin)):
    return service.save_workflow(data, u)


@router.delete("/workflows/{wid}")
def delete_workflow(wid: int, u=Depends(admin)):
    return service.delete_workflow(wid, u)


@router.put("/workflows/{wid}")
def update_workflow(wid: int, data: Workflow, u=Depends(admin)):
    return service.save_workflow(data, u, wid)


@router.patch("/workflows/{wid}")
def toggle_flow(wid: int, data: Enable, u=Depends(admin)):
    return service.toggle_flow(wid, data, u)
