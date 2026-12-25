
# Project: Quran Recitation Checker

## Project Objective
Build a web application that allows users to
recite Quran without manually selecting an ayah.
The application identifies the recited ayah and
highlights possible mistakes.

## Technology Stack
- Frontend: React.js
- Backend: Python FastAPI
- Speech recognition: Whisper (initial baseline)
- Database: PostgreSQL
- Text comparison: Arabic-aware sequence alignment

## Development Rules
1. Follow the sprint backlog.
2. Implement one user story at a time.
3. Do not implement future sprint features prematurely.
4. Write unit tests for important functions.
5. Use type hints in Python.
6. Keep API routes and business logic separate.
7. Document important functions.
8. Do not hardcode Quranic text.
9. Preserve Quranic text and its original source.
10. Never treat uncertain speech recognition
    output as a confirmed recitation mistake.

## AI Safety and Accuracy
- Do not invent Quranic verses.
- Use a verified Quran text dataset.
- Do not use an LLM as the final authority
  for Quranic correctness.
- Distinguish ASR errors from actual recitation errors.
- Return an uncertain result when confidence is low.

## Workflow
- Explain the implementation plan first.
- Ask before destructive changes.
- Run relevant tests after implementation.
- Report modified files and test results.
