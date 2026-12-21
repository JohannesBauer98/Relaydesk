"""Lease protocol. Never keep a database transaction open during inference."""

from typing import Literal

from pydantic import BaseModel, Field, StrictBool

from server.integrations.openai import policy
from server.agents.schemas import AppSelection
from server.core.schemas import Platform

Readiness = Literal["ready", "locked", "app_missing", "unavailable"]


class Poll(BaseModel):
    path_filter: bool = Field(default=False, strict=True)
    readiness: Readiness | None = None
    desktop_readiness: Readiness | None = None
    desktop_apps: AppSelection | None = None
    checked_apps: dict[str, StrictBool] | None = Field(default=None, max_length=32)
    platform: Platform
    mode: Literal["desktop", "managed"] = "desktop"


class Lease(BaseModel):
    id: int
    lease: str = Field(max_length=100)


class Finish(Lease):
    result: str = Field(max_length=12000)
    error: str = Field(max_length=1000)


class Step(Lease):
    full_desktop: StrictBool = False
    multi_app: bool = False
    shortcut_modifier: Literal["cmd", "ctrl"] | None = None
    can_close_window: StrictBool = False
    # Accept legacy workers during rolling upgrades.
    can_close_browser: StrictBool = False
    browser_modifier: Literal["cmd", "ctrl"] | None = None
    image: str = Field(max_length=policy.MAX_IMAGE_CHARS)
    feedback: str = Field(max_length=1000)


class Verify(BaseModel):
    platform: Platform


class ActionReport(Lease):
    step: int = Field(ge=1, le=policy.MAX_STEPS)
    index: int = Field(ge=1, le=policy.MAX_ACTIONS)
    phase: Literal["started", "completed", "failed"]
