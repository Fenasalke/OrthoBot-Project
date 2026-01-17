from pydantic import BaseModel
from typing import List, Optional


class SourceChunk(BaseModel):
    """Kaynak metin parçası ve metadata"""
    content: str
    page_number: Optional[int] = None
    chunk_index: Optional[int] = None


class AskRequest(BaseModel):
    """Kullanıcı sorusu"""
    question: str


class AskResponse(BaseModel):
    """RAG sisteminin yanıtı"""
    answer: str
    sources: List[SourceChunk]





