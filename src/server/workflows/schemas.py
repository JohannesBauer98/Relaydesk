from pydantic import BaseModel, Field

from server.agents.schemas import AppPaths
from server.core.schemas import Label, Platform


class Workflow(BaseModel):
    app_paths: dict[Platform, AppPaths] | None = None
    name: Label
    skill_id: int
    agent_ids: list[int] = Field(min_length=1, max_length=1000)
    require_approval: bool
    timeout: int = Field(ge=30, le=1800)
