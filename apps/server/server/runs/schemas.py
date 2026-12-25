from pydantic import BaseModel


class Review(BaseModel):
    approve: bool
