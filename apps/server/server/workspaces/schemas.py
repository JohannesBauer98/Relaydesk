from typing import Literal

from pydantic import BaseModel, Field


class Named(BaseModel, extra="forbid", str_strip_whitespace=True):
    name: str = Field(min_length=1, max_length=64)


class Rename(Named):
    revision: int


class Grant(BaseModel, extra="forbid"):
    role: str = Field(min_length=1, max_length=64)
    days: int | None = Field(default=None, ge=1, le=365)
    revision: int


class Block(BaseModel, extra="forbid", str_strip_whitespace=True):
    reason: str = Field(min_length=1, max_length=240)
    revision: int


class Group(Named):
    role: str
    revision: int


class Role(Named):
    permissions: set[Literal["run", "content", "review", "audit"]]


class Account(Named):
    workflow_id: int


class Computers(Named):
    agent_ids: set[int] = Field(min_length=1, max_length=1000)


class Budget(BaseModel, extra="forbid"):
    cost_center: str = Field(max_length=64)
    monthly_budget: int | None = Field(default=None, gt=0, le=999999999)
