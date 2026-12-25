from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Protocol

import av


@dataclass(frozen=True)
class TranscriptSegment:
    start_seconds: float
    end_seconds: float
    text: str
    average_log_probability: float
    no_speech_probability: float


@dataclass(frozen=True)
class Transcript:
    text: str
    average_log_probability: float
    no_speech_probability: float
    segments: tuple[TranscriptSegment, ...] = ()


class Transcriber(Protocol):
    def transcribe(self, audio: bytes, suffix: str) -> Transcript: ...


class InvalidAudioError(ValueError):
    pass


def validate_audio_container(audio: bytes) -> None:
    try:
        with av.open(BytesIO(audio)) as container:
            if not container.streams.audio:
                raise InvalidAudioError("The uploaded file contains no audio stream.")
    except av.error.InvalidDataError as error:
        raise InvalidAudioError("The uploaded file is not valid audio.") from error


class WhisperTranscriber:
    def __init__(self, model_size: str, device: str, compute_type: str) -> None:
        self._model_size = model_size
        self._device = device
        self._compute_type = compute_type
        self._model = None

    def transcribe(self, audio: bytes, suffix: str) -> Transcript:
        from faster_whisper import WhisperModel

        validate_audio_container(audio)
        if self._model is None:
            self._model = WhisperModel(
                self._model_size,
                device=self._device,
                compute_type=self._compute_type,
            )

        path: str | None = None
        try:
            with NamedTemporaryFile(suffix=suffix, delete=False) as audio_file:
                audio_file.write(audio)
                path = audio_file.name

            segments, _ = self._model.transcribe(
                path,
                language="ar",
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
            )
            segment_list = list(segments)
            text = " ".join(segment.text.strip() for segment in segment_list).strip()
            if not segment_list:
                return Transcript(text="", average_log_probability=-10.0, no_speech_probability=1.0)

            average_log_probability = sum(
                segment.avg_logprob for segment in segment_list
            ) / len(segment_list)
            no_speech_probability = max(
                segment.no_speech_prob for segment in segment_list
            )
            return Transcript(
                text=text,
                average_log_probability=average_log_probability,
                no_speech_probability=no_speech_probability,
                segments=tuple(
                    TranscriptSegment(
                        start_seconds=segment.start,
                        end_seconds=segment.end,
                        text=segment.text.strip(),
                        average_log_probability=segment.avg_logprob,
                        no_speech_probability=segment.no_speech_prob,
                    )
                    for segment in segment_list
                ),
            )
        finally:
            if path is not None:
                Path(path).unlink(missing_ok=True)
