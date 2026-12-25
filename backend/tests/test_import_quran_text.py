from pathlib import Path

import pytest

from scripts.import_quran_text import parse_tsv, validate_complete_corpus


def test_parser_preserves_text_and_rejects_duplicate_ayahs(tmp_path: Path) -> None:
    source = tmp_path / "source.txt"
    source.write_text("1|1|  نص محفوظ  \n", encoding="utf-8")

    assert parse_tsv(source) == [(1, 1, "  نص محفوظ  ")]

    source.write_text("1|1|نص\n1|1|نص آخر\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicates ayah"):
        parse_tsv(source)


def test_complete_corpus_check_requires_all_surahs() -> None:
    with pytest.raises(ValueError, match="all 114 surahs"):
        validate_complete_corpus([(1, 1, "نص")], expected_ayah_count=1)
