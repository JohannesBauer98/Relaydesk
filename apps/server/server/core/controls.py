"""Deployment controls shared by admission, claims and inference."""

import os

from pydantic import BaseModel, ConfigDict, Field, PositiveInt


class Controls(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sso_only: bool = False
    session_minutes: int = Field(default=480, ge=1, le=480)
    idle_minutes: int = Field(default=30, ge=0, le=480)
    review_days: int = Field(default=90, ge=1, le=365)
    emergency_admins: list[str] = Field(default_factory=list)
    power_enabled: bool = True
    exact_version: bool = False
    managed_only: bool = False
    workflows: list[PositiveInt] | None = None
    simulation_only: bool = False
    queue_limit: int = Field(default=0, ge=0)
    queue_seconds: int = Field(default=0, ge=0, le=31536000)
    parallel: int = Field(default=0, ge=0)
    decision_cents: int = Field(default=0, ge=0, le=100000000)
    signing_key: str | None = Field(default=None, pattern=r"^[a-fA-F0-9]{64}$")


controls = Controls.model_validate_json(os.getenv("RELAYDESK_CONTROLS", "{}"))
