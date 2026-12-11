from pydantic import BaseModel


class OcrPage(BaseModel):
    page_number: int
    text: str


class OcrExtractResponse(BaseModel):
    pages: list[OcrPage]
    total_pages: int
    engine: str
