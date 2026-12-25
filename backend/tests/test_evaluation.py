from pathlib import Path

import pytest

from scripts.evaluate_recognition import read_manifest, summarize
from scripts.evaluate_recognition import EvaluationResult


def test_manifest_requires_quranic_labels(tmp_path: Path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"test")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "recording_id,path,category,surah_number,ayah_number\n"
        "clip-1,clip.wav,quranic,,\n",
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="require surah_number and ayah_number"):
        read_manifest(manifest)


def test_manifest_resolves_relative_paths(tmp_path: Path) -> None:
    audio = tmp_path / "clip.wav"
    audio.write_bytes(b"test")
    manifest = tmp_path / "manifest.csv"
    manifest.write_text(
        "recording_id,path,category,surah_number,ayah_number\n"
        "clip-1,clip.wav,quranic,1,1\n",
        encoding="utf-8",
    )

    rows = read_manifest(manifest)

    assert rows[0].path == audio
    assert rows[0].surah_number == 1
    assert rows[0].ayah_number == 1


def test_summary_tracks_exact_and_false_confident_matches() -> None:
    summary = summarize(
        [
            EvaluationResult(
                "q1",
                "quranic",
                (1, 1),
                "matched",
                (1, 1),
            ),
            EvaluationResult(
                "q2",
                "quranic",
                (1, 2),
                "matched",
                (1, 1),
            ),
            EvaluationResult(
                "negative",
                "negative",
                None,
                "matched",
                (1, 1),
            ),
        ]
    )

    assert summary["exact_match_count"] == 1
    assert summary["false_confident_match_count"] == 2
    assert summary["status_counts"]["matched"] == 3
