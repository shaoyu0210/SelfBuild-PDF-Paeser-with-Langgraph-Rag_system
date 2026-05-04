from pydantic import BaseModel
from typing import List,Optional

class AISummary(BaseModel):
    image_index: Optional[int] = None
    summary: str
    gcs_link: Optional[str] = None

class PageData(BaseModel):
    page: int
    text_data: str
    img_data: List[str]
    ai_summary: List[AISummary] = []

class PDFParseResult(BaseModel):
    pages: List[PageData]
    
