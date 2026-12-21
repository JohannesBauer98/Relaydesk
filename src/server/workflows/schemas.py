from pydantic import BaseModel, ConfigDict, Field

from server.core.schemas import Label


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Label
    skill_id: int
    agent_ids: list[int] = Field(min_length=1, max_length=1000)
    require_approval: bool
    timeout: int = Field(ge=30, le=1800)
