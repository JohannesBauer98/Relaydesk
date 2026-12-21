from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from server.core.schemas import Label


class Skill(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=1024)
    ] = ""
    name: Label
    kind: Literal["computer"] = "computer"
    instructions: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]
