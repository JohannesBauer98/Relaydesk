from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

Label = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)
]
Platform = Literal["macos", "windows", "linux"]


class Enable(BaseModel):
    enabled: bool
