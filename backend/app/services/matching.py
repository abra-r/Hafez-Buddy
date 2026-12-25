from dataclasses import dataclass
from difflib import SequenceMatcher
import unicodedata
from typing import Sequence

from rapidfuzz.fuzz import partial_ratio, ratio

from app.config import Settings
from app.models import QuranAyah
from app.schemas import (
    AyahCandidate,
    ContinuousRecognitionResponse,
    ContinuousRecognitionSegment,
    PossibleAddition,
    PossibleOmission,
    PossibleSubstitution,
    RecognitionResponse,
    RecognitionStatus,
)
from app.services.asr import Transcript, TranscriptSegment

_AlignmentOpcode = tuple[str, int, int, int, int]
_TimedTranscriptGroup = tuple[float, float, list[str], float, float]
_MIN_CONTINUOUS_GROUP_WORDS = 4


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


def _align_words(
    canonical_text: str,
    transcript_text: str,
) -> tuple[list[str], list[str], list[_AlignmentOpcode]]:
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
    return canonical_display_words, transcript_display_words, matcher.get_opcodes()


def find_possible_substitutions(
    canonical_text: str,
    transcript_text: str,
) -> list[PossibleSubstitution]:
    """Identify equal-length replacement blocks as possible substitutions."""
    canonical_display_words, transcript_display_words, opcodes = _align_words(
        canonical_text,
        transcript_text,
    )
    canonical_words = [
        normalize_for_comparison(word) for word in canonical_display_words
    ]
    transcript_words = [
        normalize_for_comparison(word) for word in transcript_display_words
    ]

    substitutions: list[PossibleSubstitution] = []
    for (
        tag,
        canonical_start,
        canonical_end,
        transcript_start,
        transcript_end,
    ) in opcodes:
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


def find_possible_omissions(
    canonical_text: str,
    transcript_text: str,
) -> list[PossibleOmission]:
    """Flag canonical words omitted between matching words, not partial-clip edges."""
    canonical_display_words, _, opcodes = _align_words(
        canonical_text,
        transcript_text,
    )
    canonical_words = [
        normalize_for_comparison(word) for word in canonical_display_words
    ]
    transcript_words = normalize_for_comparison(transcript_text).split()
    omissions: list[PossibleOmission] = []

    for opcode_index, (
        tag,
        canonical_start,
        canonical_end,
        _,
        _,
    ) in enumerate(opcodes):
        if tag != "delete" or opcode_index == 0 or opcode_index == len(opcodes) - 1:
            continue
        if opcodes[opcode_index - 1][0] != "equal":
            continue
        if opcodes[opcode_index + 1][0] != "equal":
            continue
        omitted_words = canonical_words[canonical_start:canonical_end]
        if any(
            canonical_words.count(word) != 1 or transcript_words.count(word) != 0
            for word in omitted_words
        ):
            continue
        omissions.extend(
            PossibleOmission(
                canonical_word=canonical_display_words[word_index],
                canonical_word_index=word_index,
            )
            for word_index in range(canonical_start, canonical_end)
        )
    return omissions


def find_possible_additions(
    canonical_text: str,
    transcript_text: str,
) -> list[PossibleAddition]:
    """Flag unique transcript words inserted between matching canonical words."""
    canonical_words, transcript_display_words, opcodes = _align_words(
        canonical_text,
        transcript_text,
    )
    normalized_canonical = [
        normalize_for_comparison(word) for word in canonical_words
    ]
    normalized_transcript = [
        normalize_for_comparison(word) for word in transcript_display_words
    ]
    additions: list[PossibleAddition] = []

    for opcode_index, (
        tag,
        _,
        _,
        transcript_start,
        transcript_end,
    ) in enumerate(opcodes):
        if tag != "insert" or opcode_index == 0 or opcode_index == len(opcodes) - 1:
            continue
        if opcodes[opcode_index - 1][0] != "equal":
            continue
        if opcodes[opcode_index + 1][0] != "equal":
            continue
        inserted_words = normalized_transcript[transcript_start:transcript_end]
        if any(
            normalized_transcript.count(word) != 1
            or normalized_canonical.count(word) != 0
            for word in inserted_words
        ):
            continue
        additions.extend(
            PossibleAddition(
                transcript_word=transcript_display_words[word_index],
                transcript_word_index=word_index,
            )
            for word_index in range(transcript_start, transcript_end)
        )
    return additions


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
        possible_omissions = find_possible_omissions(
            best.ayah.text,
            transcript.text,
        )
        possible_additions = find_possible_additions(
            best.ayah.text,
            transcript.text,
        )
        return RecognitionResponse(
            status=RecognitionStatus.MATCHED,
            transcript=transcript.text,
            candidate=candidate,
            reason="strong_unique_text_match",
            possible_substitutions=possible_substitutions,
            possible_omissions=possible_omissions,
            possible_additions=possible_additions,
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


def identify_continuous_recitation(
    transcript: Transcript,
    ayahs: Sequence[QuranAyah],
    settings: Settings,
) -> ContinuousRecognitionResponse:
    """Group Whisper speech segments across pauses and match each group independently."""
    if not transcript.segments:
        return ContinuousRecognitionResponse(
            transcript=transcript.text,
            reason="no_speech_detected",
        )

    groups: list[_TimedTranscriptGroup] = []
    current_segments: list[TranscriptSegment] = []
    group_start = 0.0
    group_end = 0.0

    for segment in transcript.segments:
        if not segment.text.strip():
            continue
        if segment.start_seconds < 0 or segment.end_seconds < segment.start_seconds:
            raise ValueError("Whisper returned invalid segment timing.")
        if (
            current_segments
            and segment.start_seconds - group_end >= settings.continuous_pause_seconds
        ):
            groups.append(
                (
                    group_start,
                    group_end,
                    [item.text for item in current_segments],
                    sum(item.average_log_probability for item in current_segments)
                    / len(current_segments),
                    max(item.no_speech_probability for item in current_segments),
                )
            )
            current_segments = []

        if not current_segments:
            group_start = segment.start_seconds
        current_segments.append(segment)
        group_end = segment.end_seconds

    if current_segments:
        groups.append(
            (
                group_start,
                group_end,
                [item.text for item in current_segments],
                sum(item.average_log_probability for item in current_segments)
                / len(current_segments),
                max(item.no_speech_probability for item in current_segments),
            )
        )

    if not groups:
        return ContinuousRecognitionResponse(
            transcript=transcript.text,
            reason="no_speech_detected",
        )

    recognition_segments: list[ContinuousRecognitionSegment] = []
    for (
        start,
        end,
        text_parts,
        average_log_probability,
        no_speech_probability,
    ) in groups:
        group_text = " ".join(text_parts)
        if len(normalize_for_comparison(group_text).split()) < _MIN_CONTINUOUS_GROUP_WORDS:
            recognition = RecognitionResponse(
                status=RecognitionStatus.UNCERTAIN,
                transcript=group_text,
                reason="insufficient_recitation_context",
            )
        else:
            recognition = identify_ayah(
                Transcript(
                    text=group_text,
                    average_log_probability=average_log_probability,
                    no_speech_probability=no_speech_probability,
                ),
                ayahs,
                settings,
            )
        recognition_segments.append(
            ContinuousRecognitionSegment(
                start_seconds=start,
                end_seconds=end,
                recognition=recognition,
            )
        )

    return ContinuousRecognitionResponse(
        transcript=transcript.text,
        reason="speech_grouped_by_pause_not_confirmed_ayah_boundaries",
        segments=recognition_segments,
    )
