"""Lease protocol. Never keep a database transaction open during inference."""

from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from server.agents.schemas import AppSelection
from server.core.schemas import Platform
from server.integrations.openai import policy

Readiness = Literal["ready", "locked", "app_missing", "unavailable"]


class VersionedAgent(BaseModel):
    agent_version: str | None = Field(default=None, pattern=r"^[0-9]{1,6}\.[0-9]{1,6}\.[0-9]{1,6}$")


class Poll(VersionedAgent):
    approval_pause: StrictBool = False
    path_filter: bool = Field(default=False, strict=True)
    readiness: Readiness | None = None
    desktop_readiness: Readiness | None = None
    allowed_apps: AppSelection | None = None
    platform: Platform
    mode: Literal["desktop", "managed", "full"] = "desktop"


class Lease(BaseModel):
    id: int
    lease: str = Field(max_length=100)


class Pause(Lease):
    result: str = Field(min_length=1, max_length=12000)
    image: str = Field(max_length=policy.MAX_IMAGE_CHARS)


class Finish(Lease):
    result: str = Field(max_length=12000)
    error: str = Field(max_length=1000)


class Step(Lease):
    full_desktop: StrictBool = False
    multi_app: bool = False
    shortcut_modifier: Literal["cmd", "ctrl"] | None = None
    window_owned: StrictBool | None = None
    can_close_window: StrictBool = False
    # Accept legacy workers during rolling upgrades.
    can_close_browser: StrictBool = False
    browser_modifier: Literal["cmd", "ctrl"] | None = None
    image: str = Field(max_length=policy.MAX_IMAGE_CHARS)
    feedback: str = Field(max_length=1000)


class Verify(VersionedAgent):
    platform: Platform


class ActionReport(Lease):
    step: int = Field(ge=1, le=policy.MAX_STEPS)
    index: int = Field(ge=1, le=policy.MAX_ACTIONS)
    phase: Literal["started", "completed", "failed"]
