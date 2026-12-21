from typing import Annotated

from pydantic import BaseModel, Field

from server.core.schemas import Label, Platform


class Agent(BaseModel):
    name: Label
    platform: Platform


AppPaths = Annotated[
    list[Annotated[str, Field(min_length=1, max_length=1024)]],
    Field(min_length=1, max_length=6),
]


class AppSelection(BaseModel):
    paths: list[Annotated[str, Field(min_length=1, max_length=1024)]] = Field(
        max_length=64
    )


class AppGrants(AppSelection):
    manual: list[Annotated[str, Field(min_length=1, max_length=1024)]] = Field(
        default_factory=list, max_length=32
    )
