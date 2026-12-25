from collections.abc import Generator

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models import QuranAyah, QuranTextSource
from app.services.asr import (
    AudioTooLongError,
    Transcript,
    TranscriptSegment,
    WhisperTranscriber,
    validate_audio_container,
)
from app.api import get_transcriber


class FakeTranscriber:
    def transcribe(self, audio: bytes, suffix: str) -> Transcript:
        assert audio == b"test audio"
        assert suffix == ".wav"
        return Transcript("اختبار تقني أول", -0.2, 0.01)


class FakeContinuousTranscriber:
    def transcribe(self, audio: bytes, suffix: str) -> Transcript:
        assert audio == b"test audio"
        assert suffix == ".wav"
        first_text = "اختبار تقني أول متين"
        second_text = "عبارة تجريبية مختلفة تماما"
        return Transcript(
            f"{first_text} {second_text}",
            -0.2,
            0.01,
            segments=(
                TranscriptSegment(0.2, 1.1, first_text, -0.2, 0.01),
                TranscriptSegment(3.0, 4.2, second_text, -0.3, 0.02),
            ),
        )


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


def test_continuous_upload_returns_pause_group_recognition(monkeypatch) -> None:
    def override_db() -> Generator[Session, None, None]:
        with Session() as session:
            yield session

    monkeypatch.setattr(
        "app.api.list_ayahs",
        lambda _session: [
            QuranAyah(
                source_id=1,
                surah_number=1,
                ayah_number=1,
                text="اختبار تقني أول متين",
            ),
            QuranAyah(
                source_id=1,
                surah_number=2,
                ayah_number=1,
                text="عبارة تجريبية مختلفة تماما",
            ),
        ],
    )
    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_transcriber] = FakeContinuousTranscriber
    try:
        with TestClient(app) as client:
            response = client.post(
                "/api/v1/recognitions",
                data={"continuous": "true"},
                files={"audio": ("sample.wav", b"test audio", "audio/wav")},
            )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    payload = response.json()
    assert payload["reason"] == "speech_grouped_by_pause_not_confirmed_ayah_boundaries"
    assert len(payload["segments"]) == 2
    assert payload["segments"][0]["recognition"]["candidate"]["surah_number"] == 1
    assert payload["segments"][1]["recognition"]["candidate"]["surah_number"] == 2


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


def test_health_reports_loaded_corpus() -> None:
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
                text="عبارة اختبار",
            )
        )

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get("/health")
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "quran_ayah_count": 1}
    assert response.headers["x-request-id"]
    assert float(response.headers["x-process-time-ms"]) >= 0


def test_health_preserves_supplied_request_id() -> None:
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

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get(
                "/health",
                headers={"X-Request-ID": "test-request-123"},
            )
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()

    assert response.status_code == 503
    assert response.headers["x-request-id"] == "test-request-123"


def test_health_fails_when_corpus_is_empty() -> None:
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

    app.dependency_overrides[get_db] = override_db
    try:
        with TestClient(app) as client:
            response = client.get("/health")
    finally:
        app.dependency_overrides.clear()
        Base.metadata.drop_all(test_engine)
        test_engine.dispose()

    assert response.status_code == 503
    assert response.json()["detail"] == "Quran text corpus is empty."


def test_audio_duration_limit_is_enforced(monkeypatch) -> None:
    class FakeContainer:
        duration = 2_000_000
        streams = type("Streams", (), {"audio": [object()]})()

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return False

    monkeypatch.setattr("app.services.asr.av.open", lambda _source: FakeContainer())

    try:
        validate_audio_container(b"two-second-audio", max_audio_seconds=1.0)
    except AudioTooLongError as error:
        assert "exceeds the 1 second limit" in str(error)
    else:
        raise AssertionError("The duration limit did not reject the audio.")
