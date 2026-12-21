from fastapi import APIRouter, Depends

from server.auth import admin

from . import service
from .schemas import Skill

router = APIRouter()


@router.post("/skills")
def skill(data: Skill, u=Depends(admin)):
    return service.save_skill(data, u["username"])


@router.put("/skills/{sid}")
def edit_skill(sid: int, data: Skill, u=Depends(admin)):
    return service.save_skill(data, u["username"], sid)


@router.delete("/skills/{sid}")
def delete_skill(sid: int, u=Depends(admin)):
    return service.delete_skill(sid, u)
