from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from server.core.schemas import Label
from server.integrations.openai.policy import MAX_STEPS
from server.runs.approvals import Approval

Instructions = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
]


class WorkflowStep(BaseModel):
    name: Label
    instructions: Instructions


class Plan(BaseModel):
    steps: list[WorkflowStep] = Field(min_length=1, max_length=100)
    result: str = Field(default="", max_length=4000)

    def instructions(self):
        parts = [step.instructions for step in self.steps]
        if self.result.strip():
            parts.append(self.result.strip())
        return "\n\n".join(parts)

    @model_validator(mode="after")
    def check_length(self):
        if len(self.instructions()) > 4000:
            raise ValueError("Combined instructions cannot exceed 4000 characters")
        return self


class Workflow(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Label
    comment: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=500)
    ] = ""
    expected_version: int | None = Field(default=None, strict=True, ge=1, le=2147483647)
    skill_id: int | None = None
    plan: Plan | None = None
    agent_ids: list[int] = Field(min_length=1, max_length=1000)
    approval: Approval | None = None
    require_approval: bool
    timeout: int = Field(ge=30, le=1800)
    max_steps: int = Field(default=30, ge=1, le=MAX_STEPS, strict=True)
    loop_detection: int = Field(default=3, ge=0, le=MAX_STEPS, strict=True)

    @model_validator(mode="after")
    def check_source(self):
        if (self.skill_id is None) == (self.plan is None):
            raise ValueError("Specify either a plan or a skill_id")
        return self


class Restore(BaseModel, extra="forbid", str_strip_whitespace=True):
    expected_version: int = Field(strict=True, ge=1, le=2147483647)
    reason: str = Field(min_length=1, max_length=500)
