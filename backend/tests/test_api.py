from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import QuranAyah, QuranTextSource
from app.services.asr import Transcript, WhisperTranscriber
from app.api import get_transcriber


class FakeTranscriber:
    def transcribe(self, audio: bytes, suffix: str) -> Transcript:
        assert audio == b"test audio"
        assert suffix == ".wav"
        return Transcript("اختبار تقني أول", -0.2, 0.01)


def test_upload_returns_conservative_ayah_match() -> None:
    test_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(test_engine)
    test_session_factory = sessionmaker(bind=test_engine, expire_on_commit=False)

    def override_db() -> Generator[Session, None, None]:
        with test_session_factory() as session:
            yield session

    with test_session_factory.begin() as session:
        source = QuranTextSource(
            source_name="synthetic test source",
            version="test",
            license="test",
            attribution="test",
        )
        session.add(source)
        session.flush()
        session.add(
            QuranAyah(
                source_id=source.id,
                surah_number=1,
                ayah_number=1,
                text="اختبار تقني أول",
            )
        )

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_transcriber] = FakeTranscriber
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/recognitions",
                files={"audio": ("sample.wav", b"test audio", "audio/wav")},
            )
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()

    assert response.status_code == 200
    assert response.json()["status"] == "matched"
    assert response.json()["candidate"]["text"] == "اختبار تقني أول"


def test_upload_rejects_unsupported_file_extension() -> None:
    with TestClient(app) as client:
        response = client.post(
            "/api/v1/recognitions",
            files={"audio": ("sample.txt", b"not audio", "text/plain")},
        )

    assert response.status_code == 415


def test_upload_rejects_corrupt_audio_before_loading_model() -> None:
    app.dependency_overrides[get_transcriber] = lambda: WhisperTranscriber(
        model_size="unused",
        device="cpu",
        compute_type="int8",
    )
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/recognitions",
                files={"audio": ("sample.wav", b"not a real audio container", "audio/wav")},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 422
    assert response.json()["detail"] == "The uploaded file is not valid audio."


def test_database_failure_returns_actionable_error_with_cors(monkeypatch) -> None:
    def override_db() -> Generator[Session, None, None]:
        with Session() as session:
            yield session

    def fail_list_ayahs(_session: Session) -> list[QuranAyah]:
        raise OperationalError("SELECT", {}, Exception("database unavailable"))

    monkeypatch.setattr("app.api.list_ayahs", fail_list_ayahs)
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_transcriber] = FakeTranscriber
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/recognitions",
                headers={"Origin": "http://localhost:5173"},
                files={"audio": ("sample.wav", b"test audio", "audio/wav")},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 503
    assert "import the verified Quran text corpus" in response.json()["detail"]
    assert response.headers["access-control-allow-origin"] == "http://localhost:5173"
