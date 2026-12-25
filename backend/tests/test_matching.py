import pytest

from app.config import Settings
from app.models import QuranAyah
from app.schemas import RecognitionStatus
from app.services.asr import Transcript, TranscriptSegment
from app.services.matching import (
    find_possible_additions,
    find_possible_omissions,
    find_possible_substitutions,
    identify_continuous_recitation,
    identify_ayah,
    normalize_for_comparison,
)


def make_ayah(surah: int, ayah: int, text: str) -> QuranAyah:
    return QuranAyah(
        source_id=1,
        surah_number=surah,
        ayah_number=ayah,
        text=text,
    )


def test_normalization_removes_marks_and_preserves_original_text() -> None:
    original = "إِخْتِبَارٌ تَقْنِيّ"

    assert normalize_for_comparison(original) == "اختبار تقني"
    assert original == "إِخْتِبَارٌ تَقْنِيّ"


def test_exact_unique_match_returns_canonical_candidate() -> None:
    canonical = "اختبار تقني أول"
    result = identify_ayah(
        Transcript("إختبار تقني أول", -0.2, 0.01),
        [
            make_ayah(1, 1, canonical),
            make_ayah(1, 2, "عبارة تجريبية مختلفة"),
        ],
        Settings(),
    )

    assert result.status is RecognitionStatus.MATCHED
    assert result.candidate is not None
    assert result.candidate.text == canonical


def test_duplicate_text_is_uncertain_not_a_confident_match() -> None:
    result = identify_ayah(
        Transcript("عبارة اختبار متطابقة", -0.2, 0.01),
        [
            make_ayah(2, 1, "عبارة اختبار متطابقة"),
            make_ayah(3, 1, "عبارة اختبار متطابقة"),
        ],
        Settings(),
    )

    assert result.status is RecognitionStatus.UNCERTAIN
    assert result.reason == "weak_or_ambiguous_match"


def test_clear_partial_phrase_can_identify_a_unique_ayah() -> None:
    result = identify_ayah(
        Transcript(
            "اللفظ الثاني اللفظ الثالث اللفظ الرابع اللفظ الخامس",
            -0.2,
            0.01,
        ),
        [
            make_ayah(
                4,
                1,
                "اللفظ الأول اللفظ الثاني اللفظ الثالث اللفظ الرابع اللفظ الخامس",
            ),
            make_ayah(4, 2, "عبارة تجريبية مختلفة تماما"),
        ],
        Settings(),
    )

    assert result.status is RecognitionStatus.MATCHED
    assert result.candidate is not None
    assert result.candidate.ayah_number == 1


def test_short_unmatched_fragment_is_uncertain_not_rejected() -> None:
    result = identify_ayah(
        Transcript("لفظ واحد", -0.2, 0.01),
        [make_ayah(4, 1, "اللفظ الأول اللفظ الثاني اللفظ الثالث")],
        Settings(),
    )

    assert result.status is RecognitionStatus.UNCERTAIN
    assert result.reason == "insufficient_recitation_context"
    assert result.candidate is None


def test_unrelated_long_transcript_is_rejected_without_a_candidate() -> None:
    result = identify_ayah(
        Transcript("foobar bazqux lorem ipsum", -0.2, 0.01),
        [make_ayah(4, 1, "اللفظ الأول اللفظ الثاني اللفظ الثالث")],
        Settings(),
    )

    assert result.status is RecognitionStatus.REJECTED
    assert result.reason == "no_plausible_ayah_match"
    assert result.candidate is None


def test_no_speech_is_rejected() -> None:
    result = identify_ayah(
        Transcript("", -10.0, 0.9),
        [make_ayah(1, 1, "عبارة تجريبية")],
        Settings(),
    )

    assert result.status is RecognitionStatus.REJECTED
    assert result.reason == "no_speech_detected"


def test_empty_corpus_fails_explicitly() -> None:
    with pytest.raises(ValueError, match="corpus is empty"):
        identify_ayah(Transcript("كلام تجريبي", -0.2, 0.01), [], Settings())


def test_possible_substitution_is_found_for_equal_length_replace_block() -> None:
    substitutions = find_possible_substitutions(
        "اللفظ الأول اللفظ الثاني",
        "اللفظ الجديد اللفظ الثاني",
    )

    assert len(substitutions) == 1
    assert substitutions[0].canonical_word == "الأول"
    assert substitutions[0].transcript_word == "الجديد"
    assert substitutions[0].canonical_word_index == 1


def test_matched_ayah_returns_possible_substitutions() -> None:
    result = identify_ayah(
        Transcript("اختبار تقني بديل", -0.2, 0.01),
        [make_ayah(1, 1, "اختبار تقني أول")],
        Settings(match_min_score=0.7, match_min_margin=0.05),
    )

    assert result.status is RecognitionStatus.MATCHED
    assert len(result.possible_substitutions) == 1
    assert result.possible_substitutions[0].canonical_word == "أول"
    assert result.possible_substitutions[0].transcript_word == "بديل"


def test_unequal_replace_block_is_not_reported_as_substitution() -> None:
    substitutions = find_possible_substitutions(
        "كلمات أصلية ثلاثة",
        "كلمات بديلة",
    )

    assert substitutions == []


def test_internal_omitted_word_is_reported_with_canonical_index() -> None:
    omissions = find_possible_omissions(
        "واحد اثنان ثلاثة أربعة",
        "واحد ثلاثة أربعة",
    )

    assert len(omissions) == 1
    assert omissions[0].canonical_word == "اثنان"
    assert omissions[0].canonical_word_index == 1


def test_partial_recitation_edge_is_not_reported_as_an_omission() -> None:
    omissions = find_possible_omissions(
        "اللفظ الأول اللفظ الثاني اللفظ الثالث",
        "اللفظ الثاني اللفظ الثالث",
    )

    assert omissions == []


def test_matched_ayah_returns_possible_internal_omissions() -> None:
    result = identify_ayah(
        Transcript("واحد ثلاثة أربعة", -0.2, 0.01),
        [make_ayah(1, 1, "واحد اثنان ثلاثة أربعة")],
        Settings(match_min_score=0.7, match_min_margin=0.05),
    )

    assert result.status is RecognitionStatus.MATCHED
    assert len(result.possible_omissions) == 1
    assert result.possible_omissions[0].canonical_word == "اثنان"


def test_ambiguous_repeated_word_alignment_does_not_flag_omissions() -> None:
    omissions = find_possible_omissions(
        "اللفظ الأول اللفظ الثاني اللفظ الثالث",
        "اللفظ الأول اللفظ الثالث",
    )

    assert omissions == []


def test_internal_extra_word_is_reported_with_transcript_index() -> None:
    additions = find_possible_additions(
        "واحد اثنان أربعة",
        "واحد ثلاثة اثنان أربعة",
    )

    assert len(additions) == 1
    assert additions[0].transcript_word == "ثلاثة"
    assert additions[0].transcript_word_index == 1


def test_extra_word_at_clip_edge_is_not_reported() -> None:
    additions = find_possible_additions(
        "واحد اثنان",
        "تمهيد واحد اثنان",
    )

    assert additions == []


def test_ambiguous_repeated_word_alignment_does_not_flag_extra_word() -> None:
    additions = find_possible_additions(
        "واحد اثنان ثلاثة",
        "واحد اثنان واحد ثلاثة",
    )

    assert additions == []


def test_continuous_recitation_groups_timed_speech_by_long_pauses() -> None:
    result = identify_continuous_recitation(
        Transcript(
            "اختبار تقني أول متين عبارة تجريبية مختلفة تماما",
            -0.2,
            0.01,
            segments=(
                TranscriptSegment(0.2, 1.1, "اختبار تقني أول متين", -0.2, 0.01),
                TranscriptSegment(
                    3.0,
                    4.2,
                    "عبارة تجريبية مختلفة تماما",
                    -0.3,
                    0.02,
                ),
            ),
        ),
        [
            make_ayah(1, 1, "اختبار تقني أول متين"),
            make_ayah(2, 1, "عبارة تجريبية مختلفة تماما"),
        ],
        Settings(),
    )

    assert result.reason == "speech_grouped_by_pause_not_confirmed_ayah_boundaries"
    assert len(result.segments) == 2
    assert [segment.recognition.status for segment in result.segments] == [
        RecognitionStatus.MATCHED,
        RecognitionStatus.MATCHED,
    ]
    assert result.segments[0].recognition.candidate is not None
    assert result.segments[0].recognition.candidate.surah_number == 1
    assert result.segments[1].recognition.candidate is not None
    assert result.segments[1].recognition.candidate.surah_number == 2


def test_continuous_recitation_does_not_split_on_short_pause() -> None:
    result = identify_continuous_recitation(
        Transcript(
            "اختبار تقني أول متين",
            -0.2,
            0.01,
            segments=(
                TranscriptSegment(0.0, 0.7, "اختبار تقني", -0.2, 0.01),
                TranscriptSegment(1.0, 1.5, "أول متين", -0.2, 0.01),
            ),
        ),
        [make_ayah(1, 1, "اختبار تقني أول متين")],
        Settings(),
    )

    assert len(result.segments) == 1
    assert result.segments[0].recognition.status is RecognitionStatus.MATCHED


def test_short_continuous_group_is_uncertain_even_if_text_matches() -> None:
    result = identify_continuous_recitation(
        Transcript(
            "اختبار تقني أول",
            -0.2,
            0.01,
            segments=(TranscriptSegment(0.0, 0.8, "اختبار تقني أول", -0.2, 0.01),),
        ),
        [make_ayah(1, 1, "اختبار تقني أول")],
        Settings(),
    )

    assert len(result.segments) == 1
    assert result.segments[0].recognition.status is RecognitionStatus.UNCERTAIN
    assert result.segments[0].recognition.reason == "insufficient_recitation_context"


def test_continuous_recitation_without_speech_returns_no_groups() -> None:
    result = identify_continuous_recitation(
        Transcript("", -10.0, 1.0),
        [make_ayah(1, 1, "اختبار تقني أول")],
        Settings(),
    )

    assert result.segments == []
    assert result.reason == "no_speech_detected"


def test_matched_ayah_returns_possible_internal_additions() -> None:
    result = identify_ayah(
        Transcript("واحد ثلاثة اثنان أربعة", -0.2, 0.01),
        [make_ayah(1, 1, "واحد اثنان أربعة")],
        Settings(match_min_score=0.7, match_min_margin=0.05),
    )

    assert result.status is RecognitionStatus.MATCHED
    assert len(result.possible_additions) == 1
    assert result.possible_additions[0].transcript_word == "ثلاثة"
