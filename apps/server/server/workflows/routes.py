from fastapi import APIRouter, Depends, Query

from server.auth import admin
from server.core.schemas import Enable

from . import service, versions
from .schemas import Restore, Workflow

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


@router.get("/workflows/{wid}/versions")
def history(
    wid: int, before: int = Query(2147483647, ge=1, le=2147483647), u=Depends(admin)
):
    return versions.history(wid, before, u)


@router.get("/workflows/{wid}/versions/{version}")
def read_version(wid: int, version: int, u=Depends(admin)):
    return versions.read(wid, version, u)


@router.post("/workflows/{wid}/versions/{version}/restore")
def restore(wid: int, version: int, data: Restore, u=Depends(admin)):
    return service.save_workflow(data, u, wid, restore=version)
