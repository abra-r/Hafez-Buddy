# Quran Recitation Checker

Sprint 1 provides an audio upload flow that transcribes Arabic speech with
Whisper and returns a conservative ayah candidate, an uncertain result, or a
rejection. Longer partial phrases can be considered, but short fragments do
not provide enough context for a confident match. It does not identify
recitation mistakes, record from the browser, or support continuous recitation.

## Backend

Use Python 3.11 or newer and PostgreSQL. From `backend`:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[test]"
$env:DATABASE_URL = "postgresql+psycopg://postgres:postgres@localhost:5432/quran_checker"
uvicorn app.main:app --reload
```

The first recognition request downloads the configured Whisper model. Set
`WHISPER_MODEL`, `WHISPER_DEVICE`, and `WHISPER_COMPUTE_TYPE` to adjust the
baseline for the available hardware. The current similarity and ASR-quality
thresholds in `app/config.py` are uncalibrated pilot defaults, not accuracy
claims.

### Quran text

No Quran text is bundled. Obtain a verified edition from a source whose terms
permit your intended use, retain its attribution and version, and export it as
UTF-8 pipe-delimited rows in `surah|ayah|text` format. Do not edit the source
text. Set `DATABASE_URL`, then run from `backend`:

```powershell
python scripts\import_quran_text.py path\to\verified-text.txt `
  --source "source name" `
  --version "source version" `
  --license "license terms" `
  --attribution "required attribution" `
  --expected-ayah-count <count-from-source>
```

The importer checks row structure, duplicate references, all 114 surahs,
contiguous numbering, and the expected total count. It refuses to overwrite an
existing corpus. The source metadata is stored with the imported text.

## Frontend

From `frontend`:

```powershell
npm install
npm run dev
```

Set `VITE_API_URL` if the backend is not at `http://localhost:8000`.

## Tests

From the project root in PowerShell, run:

```powershell
.\backend\.venv\Scripts\python.exe -m pytest -q .\backend\tests
```

Or, after changing directory to `backend`:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

The matching tests use synthetic text and do not embed Quranic verses.
Recognition confidence must be evaluated using consented, independently
labeled recordings before adjusting thresholds or presenting matches as
reliable.
