from uuid import UUID

from fastapi import APIRouter, Depends, Request

from server.auth import admin, identity, organization, workspace_path
from server.runs.queueing import Run

from . import service
from .schemas import (
    Account,
    Block,
    Budget,
    Computers,
    Grant,
    Group,
    Named,
    Rename,
    Role,
)

router = APIRouter()
scoped = APIRouter(dependencies=[Depends(workspace_path)])
ROOT = "/workspaces/{workspace_id}"


@router.get("/workspaces")
def list_workspaces(u=Depends(identity)):
    return service.list_workspaces(u)


@router.post("/workspaces", status_code=201)
def create(data: Named, u=Depends(organization)):
    return service.create(data, u)


@scoped.put(ROOT + "/name")
def rename(data: Rename, u=Depends(admin)):
    return service.rename(data, u)


@scoped.get(ROOT + "/members")
def members(u=Depends(admin)):
    return service.members(u)


@scoped.put(ROOT + "/members/{username}")
def assign(username: str, data: Grant, u=Depends(admin)):
    return service.assign(username, data, u)


@scoped.delete(ROOT + "/members/{uid}")
def remove(uid: int, version: int, u=Depends(admin)):
    return service.remove(uid, version, u)


@scoped.post(ROOT + "/members/{uid}/suspend")
def suspend(uid: int, data: Block, u=Depends(admin)):
    return service.suspend(uid, data, u)


@scoped.delete(ROOT + "/members/{uid}/suspension")
def restore(uid: int, version: int, u=Depends(admin)):
    return service.restore(uid, version, u)


@scoped.put(ROOT + "/group-bindings/{gid}")
def bind(gid: UUID, data: Group, u=Depends(admin)):
    return service.bind(gid, data, u)


@scoped.delete(ROOT + "/group-bindings/{gid}")
def unbind(gid: UUID, version: int, u=Depends(admin)):
    return service.unbind(gid, version, u)


@scoped.post(ROOT + "/roles")
def role(data: Role, u=Depends(admin)):
    return service.role(data, u)


@scoped.put(ROOT + "/budget")
def budget(data: Budget, u=Depends(admin)):
    return service.budget(data, u)


@scoped.post(ROOT + "/pools")
def create_pool(data: Computers, u=Depends(admin)):
    return service.create_pool(data, u)


@scoped.post(ROOT + "/skills/{sid}/copy/{target}")
def copy_skill(sid: int, target: int, data: Named, u=Depends(admin)):
    return service.copy_skill(sid, target, data, u)


@scoped.post(ROOT + "/service-accounts")
def account(data: Account, u=Depends(admin)):
    return service.account(data, u)


@scoped.post(ROOT + "/service-accounts/{sid}/rotate")
def rotate(sid: int, u=Depends(admin)):
    return service.rotate(sid, u)


@scoped.delete(ROOT + "/service-accounts/{sid}")
def revoke(sid: int, u=Depends(admin)):
    return service.revoke(sid, u)


@scoped.post(ROOT + "/workflows/{wid}/invoke", status_code=202)
def invoke(workspace_id: int, wid: int, data: Run, request: Request):
    return service.invoke(workspace_id, wid, data, request)


@scoped.delete(ROOT + "/pools/{pid}")
def delete_pool(pid: int, u=Depends(admin)):
    return service.delete_pool(pid, u)


router.include_router(scoped)
