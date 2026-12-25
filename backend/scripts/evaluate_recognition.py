import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from app.config import Settings
from app.database import SessionLocal
from app.models import QuranAyah
from app.repositories import list_ayahs
from app.schemas import RecognitionStatus
from app.services.asr import WhisperTranscriber
from app.services.matching import identify_ayah


@dataclass(frozen=True)
class EvaluationRow:
    recording_id: str
    path: Path
    surah_number: int | None
    ayah_number: int | None
    category: str


@dataclass(frozen=True)
class EvaluationResult:
    recording_id: str
    category: str
    expected: tuple[int, int] | None
    status: str
    predicted: tuple[int, int] | None


def read_manifest(path: Path) -> list[EvaluationRow]:
    rows: list[EvaluationRow] = []
    with path.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        required = {"recording_id", "path", "category"}
        if reader.fieldnames is None or not required.issubset(reader.fieldnames):
            raise ValueError(
                "Manifest requires recording_id, path, and category columns."
            )
        for line_number, row in enumerate(reader, start=2):
            category = row["category"].strip().lower()
            surah_text = row.get("surah_number", "").strip()
            ayah_text = row.get("ayah_number", "").strip()
            surah = int(surah_text) if surah_text else None
            ayah = int(ayah_text) if ayah_text else None
            if category == "quranic" and (surah is None or ayah is None):
                raise ValueError(
                    f"Line {line_number}: Quranic recordings require surah_number and ayah_number."
                )
            if category != "quranic" and (surah is not None or ayah is not None):
                raise ValueError(
                    f"Line {line_number}: Negative recordings must omit ayah labels."
                )
            recording_path = Path(row["path"]).expanduser()
            if not recording_path.is_absolute():
                recording_path = path.parent / recording_path
            if not recording_path.is_file():
                raise ValueError(
                    f"Line {line_number}: Recording does not exist: {recording_path}"
                )
            rows.append(
                EvaluationRow(
                    recording_id=row["recording_id"].strip(),
                    path=recording_path,
                    surah_number=surah,
                    ayah_number=ayah,
                    category=category,
                )
            )
    if not rows:
        raise ValueError("Manifest contains no recordings.")
    return rows


def evaluate(
    rows: Iterable[EvaluationRow],
    ayahs: list[QuranAyah],
    settings: Settings,
) -> list[EvaluationResult]:
    transcriber = WhisperTranscriber(
        model_size=settings.whisper_model,
        device=settings.whisper_device,
        compute_type=settings.whisper_compute_type,
        max_audio_seconds=settings.max_audio_seconds,
    )
    results: list[EvaluationResult] = []
    for row in rows:
        suffix = row.path.suffix.lower()
        transcript = transcriber.transcribe(row.path.read_bytes(), suffix)
        response = identify_ayah(transcript, ayahs, settings)
        predicted = (
            (
                response.candidate.surah_number,
                response.candidate.ayah_number,
            )
            if response.candidate is not None
            else None
        )
        expected = (
            (row.surah_number, row.ayah_number)
            if row.category == "quranic"
            and row.surah_number is not None
            and row.ayah_number is not None
            else None
        )
        results.append(
            EvaluationResult(
                recording_id=row.recording_id,
                category=row.category,
                expected=expected,
                status=response.status.value,
                predicted=predicted,
            )
        )
    return results


def summarize(results: Iterable[EvaluationResult]) -> dict[str, object]:
    items = list(results)
    quranic = [item for item in items if item.category == "quranic"]
    negative = [item for item in items if item.category != "quranic"]
    exact_matches = sum(
        item.expected is not None
        and item.status == RecognitionStatus.MATCHED.value
        and item.predicted == item.expected
        for item in quranic
    )
    false_confident_matches = sum(
        item.status == RecognitionStatus.MATCHED.value
        and (
            item.expected is None
            or item.predicted != item.expected
        )
        for item in items
    )
    return {
        "recording_count": len(items),
        "quranic_count": len(quranic),
        "negative_count": len(negative),
        "exact_match_count": exact_matches,
        "exact_match_rate": exact_matches / len(quranic) if quranic else None,
        "false_confident_match_count": false_confident_matches,
        "false_confident_match_rate": (
            false_confident_matches / len(items) if items else None
        ),
        "status_counts": {
            status.value: sum(item.status == status.value for item in items)
            for status in RecognitionStatus
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Evaluate recognition against a consented labeled recording manifest."
    )
    parser.add_argument("manifest", type=Path)
    parser.add_argument("--json-output", type=Path)
    args = parser.parse_args()

    settings = Settings()
    rows = read_manifest(args.manifest)
    with SessionLocal() as session:
        ayahs = list_ayahs(session)
    if not ayahs:
        raise ValueError("The Quran text corpus is empty.")

    results = evaluate(rows, ayahs, settings)
    report = summarize(results)
    report["recordings"] = [
        {
            "recording_id": item.recording_id,
            "category": item.category,
            "expected": list(item.expected) if item.expected else None,
            "status": item.status,
            "predicted": list(item.predicted) if item.predicted else None,
        }
        for item in results
    ]
    rendered = json.dumps(report, ensure_ascii=False, indent=2)
    print(rendered)
    if args.json_output:
        args.json_output.parent.mkdir(parents=True, exist_ok=True)
        args.json_output.write_text(rendered + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
