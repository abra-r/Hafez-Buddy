# Quran Recitation Checker

The current app records or accepts an audio clip, transcribes Arabic speech
with Whisper, and returns a conservative ayah candidate, an uncertain result,
or a rejection.
For a matched ayah it can show possible substituted words, internal omissions,
and internal extra words; these are tentative ASR comparisons, not confirmed
recitation mistakes. Edge differences are not flagged because the recording
may be partial. Users can record a single ayah or one continuous recitation
clip in a supported browser, or upload an audio file. Stopping a recording
submits it and shows the result; uploaded files are submitted with the button.
Continuous audio is grouped at pauses of 1.5 seconds by default
(`CONTINUOUS_PAUSE_SECONDS` changes this threshold), and each group gets an
independent candidate. A pause is not assumed to be an ayah boundary; a group
may contain part of an ayah or multiple ayahs. Groups shorter than four
recognized words remain uncertain. Continuous recordings are capped at ten
minutes.

## Backend

Use Python 3.11 or newer and PostgreSQL. From `backend`:

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[test]"
$env:DATABASE_URL = "postgresql+psycopg://postgres:YOUR_PASSWORD@localhost:5432/quran_checker"
uvicorn app.main:app --reload
```

Replace `YOUR_PASSWORD` with the password for your local PostgreSQL user and
ensure the `quran_checker` database exists. The health endpoint can respond
even when the database is unreachable; recognition needs both a working
database connection and the Quran text corpus imported below.

Use `GET /health` for readiness checks. It returns HTTP 503 when PostgreSQL is
unavailable or the Quran corpus is empty, and includes the loaded ayah count
when ready. Recognition rejects uploads beyond `MAX_AUDIO_SECONDS` (600 seconds
by default) and `MAX_AUDIO_BYTES` (25 MiB by default).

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
Browser recording requires microphone permission and a secure context
(`localhost` or HTTPS). If recording is unavailable, choose an audio file.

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

### Recognition evaluation

Create a CSV manifest outside the repository or in a protected local location:

```csv
recording_id,path,category,surah_number,ayah_number
clip-1,recordings/clip-1.wav,quranic,1,1
negative-1,recordings/noise.wav,negative,
```

Run the evaluator from `backend`:

```powershell
& ".\.venv\Scripts\python.exe" scripts\evaluate_recognition.py .\manifest.csv `
  --json-output .\evaluation-results.json
```

Set `DATABASE_URL` and Whisper settings in the same terminal. The evaluator
reports exact matched ayahs, false confident matches, and status counts. It
does not tune thresholds or claim accuracy without a consented, labeled,
representative evaluation set.
