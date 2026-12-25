from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    whisper_model: str = "small"
    whisper_device: str = "cpu"
    whisper_compute_type: str = "int8"
    max_audio_bytes: int = Field(default=25 * 1024 * 1024, gt=0)
    max_audio_seconds: float = Field(default=10 * 60, gt=0)
    match_min_score: float = Field(default=0.92, ge=0, le=1)
    match_min_margin: float = Field(default=0.08, ge=0, le=1)
    reject_max_score: float = Field(default=0.40, ge=0, le=1)
    asr_min_log_probability: float = -1.0
    no_speech_max_probability: float = Field(default=0.6, ge=0, le=1)
    continuous_pause_seconds: float = Field(default=1.5, gt=0)
    cors_origins: list[str] = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ]

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8")


@lru_cache
def get_settings() -> Settings:
    return Settings()
