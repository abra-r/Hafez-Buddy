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


class PossibleSubstitution(BaseModel):
    canonical_word: str
    transcript_word: str
    canonical_word_index: int = Field(ge=0)


class PossibleOmission(BaseModel):
    canonical_word: str
    canonical_word_index: int = Field(ge=0)


class PossibleAddition(BaseModel):
    transcript_word: str
    transcript_word_index: int = Field(ge=0)


class RecognitionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    status: RecognitionStatus
    transcript: str
    candidate: AyahCandidate | None = None
    reason: str
    possible_substitutions: list[PossibleSubstitution] = Field(default_factory=list)
    possible_omissions: list[PossibleOmission] = Field(default_factory=list)
    possible_additions: list[PossibleAddition] = Field(default_factory=list)


class ContinuousRecognitionSegment(BaseModel):
    start_seconds: float = Field(ge=0)
    end_seconds: float = Field(ge=0)
    recognition: RecognitionResponse


class ContinuousRecognitionResponse(BaseModel):
    transcript: str
    reason: str
    segments: list[ContinuousRecognitionSegment] = Field(default_factory=list)
