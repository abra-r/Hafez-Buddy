from pathlib import Path
import logging

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.concurrency import run_in_threadpool
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import Settings, get_settings
from app.database import get_db
from app.repositories import list_ayahs
from app.schemas import ContinuousRecognitionResponse, RecognitionResponse
from app.services.asr import (
    AudioTooLongError,
    InvalidAudioError,
    Transcriber,
    WhisperTranscriber,
)
from app.services.matching import identify_ayah, identify_continuous_recitation

router = APIRouter()
logger = logging.getLogger(__name__)
SUPPORTED_AUDIO_SUFFIXES = {".wav", ".mp3", ".m4a", ".flac", ".ogg", ".webm"}


def get_transcriber(settings: Settings = Depends(get_settings)) -> Transcriber:
    return WhisperTranscriber(
        model_size=settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        max_audio_seconds=settings.max_audio_seconds,
    )


@router.post(
    "/api/v1/recognitions",
    response_model=RecognitionResponse | ContinuousRecognitionResponse,
)
async def recognize_audio(
    audio: UploadFile = File(...),
    continuous: bool = Form(False),
    session: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    transcriber: Transcriber = Depends(get_transcriber),
) -> RecognitionResponse | ContinuousRecognitionResponse:
    suffix = Path(audio.filename or "").suffix.lower()
    if suffix not in SUPPORTED_AUDIO_SUFFIXES:
        raise HTTPException(status_code=415, detail="Unsupported audio file format.")

    audio_bytes = await audio.read(settings.max_audio_bytes + 1)
    if not audio_bytes:
        raise HTTPException(status_code=400, detail="The uploaded audio file is empty.")
    if len(audio_bytes) > settings.max_audio_bytes:
        raise HTTPException(status_code=413, detail="The uploaded audio file is too large.")

    try:
        transcript = await run_in_threadpool(
            transcriber.transcribe, audio_bytes, suffix
        )
    except InvalidAudioError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    except AudioTooLongError as error:
        raise HTTPException(status_code=413, detail=str(error)) from error
    try:
        ayahs = list_ayahs(session)
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
    except SQLAlchemyError as error:
        logger.exception("Could not load Quran text for recognition.")
        raise HTTPException(
            status_code=503,
            detail=(
                "The Quran text database is unavailable. Check DATABASE_URL "
                "and import the verified Quran text corpus."
            ),
        ) from error
    try:
        if continuous:
            return identify_continuous_recitation(transcript, ayahs, settings)
        return identify_ayah(transcript, ayahs, settings)
    except ValueError as error:
        raise HTTPException(status_code=503, detail=str(error)) from error
