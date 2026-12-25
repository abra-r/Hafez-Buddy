import pytest

from app.config import Settings
from app.models import QuranAyah
from app.schemas import RecognitionStatus
from app.services.asr import Transcript
from app.services.matching import identify_ayah, normalize_for_comparison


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
