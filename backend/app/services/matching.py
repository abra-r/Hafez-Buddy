from dataclasses import dataclass
import unicodedata
from typing import Sequence

from rapidfuzz.fuzz import partial_ratio, ratio

from app.config import Settings
from app.models import QuranAyah
from app.schemas import AyahCandidate, RecognitionResponse, RecognitionStatus
from app.services.asr import Transcript


@dataclass(frozen=True)
class _ScoredAyah:
    ayah: QuranAyah
    score: float


def normalize_for_comparison(text: str) -> str:
    """Normalize common Arabic spelling marks for comparison, never for display."""
    normalized: list[str] = []
    alef_variants = {"أ", "إ", "آ", "ٱ"}

    for character in text:
        codepoint = ord(character)
        if character == "ـ":
            continue
        if 0x064B <= codepoint <= 0x065F or codepoint == 0x0670:
            continue
        if 0x06D6 <= codepoint <= 0x06ED:
            continue
        if character in alef_variants:
            normalized.append("ا")
        elif character == "ى":
            normalized.append("ي")
        elif unicodedata.category(character).startswith("P"):
            normalized.append(" ")
        else:
            normalized.append(character)

    return " ".join("".join(normalized).split())


def identify_ayah(
    transcript: Transcript,
    ayahs: Sequence[QuranAyah],
    settings: Settings,
) -> RecognitionResponse:
    """Match transcript text conservatively; weak or ambiguous evidence stays uncertain."""
    if transcript.no_speech_probability >= settings.no_speech_max_probability:
        return RecognitionResponse(
            status=RecognitionStatus.REJECTED,
            transcript=transcript.text,
            reason="no_speech_detected",
        )

    normalized_transcript = normalize_for_comparison(transcript.text)
    if not normalized_transcript:
        return RecognitionResponse(
            status=RecognitionStatus.UNCERTAIN,
            transcript=transcript.text,
            reason="empty_transcript",
        )
    if transcript.average_log_probability < settings.asr_min_log_probability:
        return RecognitionResponse(
            status=RecognitionStatus.UNCERTAIN,
            transcript=transcript.text,
            reason="low_asr_confidence",
        )
    if not ayahs:
        raise ValueError("The Quran text corpus is empty; import a verified corpus first.")

    scored: list[_ScoredAyah] = []
    transcript_word_count = len(normalized_transcript.split())
    for ayah in ayahs:
        normalized_ayah = normalize_for_comparison(ayah.text)
        if normalized_ayah:
            score = ratio(normalized_transcript, normalized_ayah) / 100
            if (
                transcript_word_count >= 4
                and len(normalized_transcript) < len(normalized_ayah)
            ):
                score = max(
                    score,
                    partial_ratio(normalized_transcript, normalized_ayah) / 100,
                )
            scored.append(_ScoredAyah(ayah=ayah, score=score))

    if not scored:
        raise ValueError("The Quran text corpus contains no matchable ayah text.")

    scored.sort(key=lambda result: result.score, reverse=True)
    best = scored[0]
    second_score = scored[1].score if len(scored) > 1 else 0.0
    margin = best.score - second_score
    candidate = AyahCandidate(
        surah_number=best.ayah.surah_number,
        ayah_number=best.ayah.ayah_number,
        text=best.ayah.text,
        similarity_score=best.score,
    )

    if best.score >= settings.match_min_score and margin >= settings.match_min_margin:
        return RecognitionResponse(
            status=RecognitionStatus.MATCHED,
            transcript=transcript.text,
            candidate=candidate,
            reason="strong_unique_text_match",
        )
    if best.score < settings.reject_max_score:
        if transcript_word_count < 4:
            return RecognitionResponse(
                status=RecognitionStatus.UNCERTAIN,
                transcript=transcript.text,
                reason="insufficient_recitation_context",
            )
        return RecognitionResponse(
            status=RecognitionStatus.REJECTED,
            transcript=transcript.text,
            reason="no_plausible_ayah_match",
        )
    return RecognitionResponse(
        status=RecognitionStatus.UNCERTAIN,
        transcript=transcript.text,
        candidate=candidate,
        reason="weak_or_ambiguous_match",
    )
