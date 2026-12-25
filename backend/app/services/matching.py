from dataclasses import dataclass
from difflib import SequenceMatcher
import unicodedata
from typing import Sequence

from rapidfuzz.fuzz import partial_ratio, ratio

from app.config import Settings
from app.models import QuranAyah
from app.schemas import (
    AyahCandidate,
    PossibleSubstitution,
    RecognitionResponse,
    RecognitionStatus,
)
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


def find_possible_substitutions(
    canonical_text: str,
    transcript_text: str,
) -> list[PossibleSubstitution]:
    """Identify replace operations between normalized words as substitutions.

    Unequal-length replacement blocks are left for future missing/extra-word
    analysis rather than being reported as confirmed substitutions.
    """
    canonical_display_words = canonical_text.strip().split()
    transcript_display_words = transcript_text.strip().split()
    canonical_words = [
        normalize_for_comparison(word) for word in canonical_display_words
    ]
    transcript_words = [
        normalize_for_comparison(word) for word in transcript_display_words
    ]
    matcher = SequenceMatcher(
        a=canonical_words,
        b=transcript_words,
        autojunk=False,
    )

    substitutions: list[PossibleSubstitution] = []
    for (
        tag,
        canonical_start,
        canonical_end,
        transcript_start,
        transcript_end,
    ) in matcher.get_opcodes():
        if tag != "replace":
            continue
        if canonical_end - canonical_start != transcript_end - transcript_start:
            continue
        for offset, (canonical_word, transcript_word) in enumerate(
            zip(
                canonical_words[canonical_start:canonical_end],
                transcript_words[transcript_start:transcript_end],
            )
        ):
            if canonical_word != transcript_word:
                substitutions.append(
                    PossibleSubstitution(
                        canonical_word=canonical_display_words[canonical_start + offset],
                        transcript_word=transcript_display_words[
                            transcript_start + offset
                        ],
                        canonical_word_index=canonical_start + offset,
                    )
                )
    return substitutions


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
        possible_substitutions = find_possible_substitutions(
            best.ayah.text,
            transcript.text,
        )
        return RecognitionResponse(
            status=RecognitionStatus.MATCHED,
            transcript=transcript.text,
            candidate=candidate,
            reason="strong_unique_text_match",
            possible_substitutions=possible_substitutions,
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
