from typing import Annotated

from pydantic import BaseModel, Field

from server.core.schemas import Label, Platform


class Agent(BaseModel):
    name: Label
    platform: Platform


class AppSelection(BaseModel):
    paths: list[Annotated[str, Field(min_length=1, max_length=1024)]] = Field(
        max_length=64
    )
