from typing import Literal
from pydantic import BaseModel, Field


class EmbedRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=256)
    input_type: Literal["document", "query"] = "document"


class EmbedResponse(BaseModel):
    embeddings: list[list[float]]
    provider: str
    model: str
    dimension: int
