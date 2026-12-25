from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class RecognitionStatus(StrEnum):
    MATCHED = "matched"
    UNCERTAIN = "uncertain"
    REJECTED = "rejected"


class AyahCandidate(BaseModel):
    surah_number: int
    ayah_number: int
    text: str
    similarity_score: float = Field(ge=0, le=1)


class RecognitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: RecognitionStatus
    transcript: str
    candidate: AyahCandidate | None = None
    reason: str
