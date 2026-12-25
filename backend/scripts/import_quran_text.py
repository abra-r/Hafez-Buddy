import argparse
from pathlib import Path
import sys

from sqlalchemy import func, select

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.models import QuranAyah, QuranTextSource  # noqa: E402


def parse_tsv(path: Path) -> list[tuple[int, int, str]]:
    """Parse source rows while preserving each ayah's text verbatim."""
    rows: list[tuple[int, int, str]] = []
    seen: set[tuple[int, int]] = set()

    with path.open(encoding="utf-8-sig", newline="") as source_file:
        for line_number, raw_line in enumerate(source_file, start=1):
            line = raw_line.rstrip("\r\n")
            parts = line.split("|", 2)
            if len(parts) != 3:
                raise ValueError(f"Line {line_number} must contain surah|ayah|text.")
            try:
                surah_number, ayah_number = int(parts[0]), int(parts[1])
            except ValueError as error:
                raise ValueError(f"Line {line_number} has invalid surah/ayah numbers.") from error
            text = parts[2]
            key = (surah_number, ayah_number)
            if not 1 <= surah_number <= 114 or ayah_number < 1 or not text.strip():
                raise ValueError(f"Line {line_number} contains invalid ayah data.")
            if key in seen:
                raise ValueError(f"Line {line_number} duplicates ayah {key}.")
            seen.add(key)
            rows.append((surah_number, ayah_number, text))

    return rows


def validate_complete_corpus(
    rows: list[tuple[int, int, str]], expected_ayah_count: int
) -> None:
    """Validate source counts and numbering before any database writes."""
    if len(rows) != expected_ayah_count:
        raise ValueError(
            f"Expected {expected_ayah_count} ayahs from the selected source; found {len(rows)}."
        )

    by_surah: dict[int, list[int]] = {}
    for surah_number, ayah_number, _ in rows:
        by_surah.setdefault(surah_number, []).append(ayah_number)

    if set(by_surah) != set(range(1, 115)):
        raise ValueError("The import must include all 114 surahs.")
    for surah_number, ayah_numbers in by_surah.items():
        if ayah_numbers != list(range(1, max(ayah_numbers) + 1)):
            raise ValueError(f"Surah {surah_number} has missing or unordered ayah numbers.")


def main() -> None:
    parser = argparse.ArgumentParser(description="Import a verified Quran text TSV.")
    parser.add_argument("path", type=Path)
    parser.add_argument("--source", required=True)
    parser.add_argument("--version", required=True)
    parser.add_argument("--license", required=True)
    parser.add_argument("--attribution", required=True)
    parser.add_argument("--expected-ayah-count", required=True, type=int)
    args = parser.parse_args()

    rows = parse_tsv(args.path)
    validate_complete_corpus(rows, args.expected_ayah_count)
    Base.metadata.create_all(engine)

    with SessionLocal.begin() as session:
        if session.scalar(select(func.count()).select_from(QuranAyah)):
            raise RuntimeError("Quran text is already imported; refusing to overwrite it.")
        source = QuranTextSource(
            source_name=args.source,
            version=args.version,
            license=args.license,
            attribution=args.attribution,
        )
        session.add(source)
        session.flush()
        session.add_all(
            [
                QuranAyah(
                    source_id=source.id,
                    surah_number=surah_number,
                    ayah_number=ayah_number,
                    text=text,
                )
                for surah_number, ayah_number, text in rows
            ]
        )


if __name__ == "__main__":
    main()
