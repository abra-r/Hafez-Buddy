import React, { useEffect, useRef, useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export default function App() {
  const [audio, setAudio] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [recording, setRecording] = useState(false);
  const [startingRecording, setStartingRecording] = useState(false);
  const [recordingMode, setRecordingMode] = useState("ayah");
  const [recordingElapsed, setRecordingElapsed] = useState(0);
  const recorderRef = useRef(null);
  const recordingStreamRef = useRef(null);
  const recordingChunksRef = useRef([]);
  const recordingFailedRef = useRef(false);
  const mountedRef = useRef(true);
  const recordingTimerRef = useRef(null);

  function releaseRecordingStream() {
    recordingStreamRef.current?.getTracks().forEach((track) => track.stop());
    recordingStreamRef.current = null;
    recorderRef.current = null;
    if (recordingTimerRef.current) {
      window.clearInterval(recordingTimerRef.current);
      recordingTimerRef.current = null;
    }
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      const recorder = recorderRef.current;
      if (recorder?.state === "recording") recorder.stop();
      recordingStreamRef.current?.getTracks().forEach((track) => track.stop());
      if (recordingTimerRef.current) window.clearInterval(recordingTimerRef.current);
    };
  }, []);

  async function startRecording(mode) {
    setError("");
    setResult(null);
    setRecordingMode(mode);
    setRecordingElapsed(0);

    if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
      setError("Audio recording is not supported in this browser. Choose an audio file instead.");
      return;
    }

    setStartingRecording(true);
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mountedRef.current) {
        stream.getTracks().forEach((track) => track.stop());
        return;
      }

      const mimeType =
        typeof MediaRecorder.isTypeSupported === "function"
          ? [
              "audio/webm;codecs=opus",
              "audio/mp4",
              "audio/ogg;codecs=opus",
            ].find((type) => MediaRecorder.isTypeSupported(type))
          : undefined;
      const recorder = new MediaRecorder(
        stream,
        mimeType ? { mimeType } : undefined,
      );
      recordingStreamRef.current = stream;
      recorderRef.current = recorder;
      recordingChunksRef.current = [];
      recordingFailedRef.current = false;

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) recordingChunksRef.current.push(event.data);
      };
      recorder.onerror = () => {
        recordingFailedRef.current = true;
        if (mountedRef.current) {
          setError("The browser could not record audio. Please try again or choose a file.");
        }
        if (recorder.state === "recording") recorder.stop();
      };
      recorder.onstop = () => {
        const chunks = recordingChunksRef.current;
        const recordedType = recorder.mimeType || chunks[0]?.type || "";
        const extension = recordedType.startsWith("audio/webm")
          ? "webm"
          : recordedType.startsWith("audio/mp4")
            ? "m4a"
            : recordedType.startsWith("audio/ogg")
              ? "ogg"
              : null;

        releaseRecordingStream();
        if (!mountedRef.current) return;
        setRecording(false);
        setRecordingElapsed(0);

        if (recordingFailedRef.current) return;
        if (!extension || chunks.length === 0) {
          setError("No compatible audio was recorded. Try again or choose an audio file.");
          return;
        }

        const recordedAudio = new File(
          chunks,
          `recitation.${extension}`,
          { type: recordedType },
        );
        setAudio(recordedAudio);
        setError("");
        void recognizeAudio(recordedAudio, mode === "continuous");
      };

      recorder.start();
      setAudio(null);
      setRecording(true);
      setStartingRecording(false);
      const startedAt = Date.now();
      recordingTimerRef.current = window.setInterval(() => {
        const elapsedSeconds = Math.floor((Date.now() - startedAt) / 1000);
        setRecordingElapsed(elapsedSeconds);
        if (elapsedSeconds >= 10 * 60) {
          stopRecording();
        }
      }, 1000);
    } catch (recordingError) {
      stream?.getTracks().forEach((track) => track.stop());
      releaseRecordingStream();
      const message =
        recordingError.name === "NotAllowedError" ||
        recordingError.name === "SecurityError"
          ? "Microphone access was denied. Allow microphone access in your browser and try again."
          : recordingError.name === "NotFoundError"
            ? "No microphone was found on this device."
            : recordingError.message || "Could not start recording.";
      setError(message);
      setRecording(false);
      setStartingRecording(false);
    }
  }

  function stopRecording() {
    if (recorderRef.current?.state === "recording") {
      recorderRef.current.stop();
    }
  }

  function renderCanonicalWords(result) {
    if (result.status !== "matched" || !result.candidate) return null;
    const substitutions = new Map(
      (result.possible_substitutions ?? []).map((item) => [
        item.canonical_word_index,
        { type: "substitution", ...item },
      ]),
    );
    const omissions = new Map(
      (result.possible_omissions ?? []).map((item) => [
        item.canonical_word_index,
        { type: "omission", ...item },
      ]),
    );
    const words = result.candidate.text.trim().split(/\s+/);

    return (
      <p className="arabic word-review" lang="ar" dir="rtl">
        {words.map((word, index) => {
          const issue = omissions.get(index) ?? substitutions.get(index);
          return issue ? (
            <mark
              className={`possible-${issue.type}`}
              title={
                issue.type === "omission"
                  ? "Possible omitted word"
                  : `Possible substitution: “${issue.transcript_word}”`
              }
              key={`${word}-${index}`}
            >
              {word}
            </mark>
          ) : (
            <span key={`${word}-${index}`}>{word} </span>
          );
        })}
      </p>
    );
  }

  function renderTranscript(result) {
    const additions = new Map(
      (result.possible_additions ?? []).map((item) => [
        item.transcript_word_index,
        item,
      ]),
    );
    const words = result.transcript.trim().split(/\s+/);
    if (!result.transcript.trim()) return "No transcript";

    return (
      <span lang="ar" dir="auto">
        {words.map((word, index) => {
          const addition = additions.get(index);
          return addition ? (
            <mark
              className="possible-addition"
              title="Possible extra word in the ASR transcript"
              key={`${word}-${index}`}
            >
              {word}{" "}
            </mark>
          ) : (
            <span key={`${word}-${index}`}>{word} </span>
          );
        })}
      </span>
    );
  }

  async function recognizeAudio(audioFile, continuous = false) {
    if (!audioFile) return;
    setBusy(true);
    setResult(null);
    setError("");

    const body = new FormData();
    body.append("audio", audioFile);
    body.append("continuous", String(continuous));

    const controller = new AbortController();
    const timeoutMs = continuous ? 15 * 60 * 1000 : 5 * 60 * 1000;
    const timeoutId = window.setTimeout(() => controller.abort(), timeoutMs);

    try {
      const response = await fetch(`${API_URL}/api/v1/recognitions`, {
        method: "POST",
        body,
        signal: controller.signal,
      });
      const payload = await response.json().catch(() => ({}));
      if (!response.ok) {
        throw new Error(payload.detail ?? "Recognition request failed.");
      }
      setResult(payload);
    } catch (requestError) {
      if (requestError.name === "AbortError") {
        setError(
          continuous
            ? "Continuous recognition took longer than fifteen minutes. Try a shorter recording."
            : "Recognition took longer than five minutes. Check that the backend is running and try again.",
        );
      } else {
        setError(requestError.message);
      }
    } finally {
      window.clearTimeout(timeoutId);
      setBusy(false);
    }
  }

  async function submitAudio(event) {
    event.preventDefault();
    await recognizeAudio(audio);
  }

  function formatTime(seconds) {
    const minutes = Math.floor(seconds / 60);
    const remainder = Math.floor(seconds % 60);
    return `${minutes}:${String(remainder).padStart(2, "0")}`;
  }

  function renderRecognition(feedback) {
    return (
      <>
        <h3>
          Result:{" "}
          <span className={`status ${feedback.status}`}>{feedback.status}</span>
        </h3>
        <p>{feedback.reason.replaceAll("_", " ")}</p>
        {feedback.candidate && (
          <p>
            Candidate: surah {feedback.candidate.surah_number}, ayah{" "}
            {feedback.candidate.ayah_number}
          </p>
        )}
        {feedback.candidate && renderCanonicalWords(feedback)}
        {feedback.status === "matched" &&
          ((feedback.possible_substitutions?.length ?? 0) > 0 ||
            (feedback.possible_omissions?.length ?? 0) > 0 ||
            (feedback.possible_additions?.length ?? 0) > 0) && (
            <div className="possible-substitutions">
              <strong>Possible word differences</strong>
              <p>
                These are tentative ASR comparisons, not confirmed recitation
                mistakes.
              </p>
              <ul>
                {(feedback.possible_substitutions ?? []).map((item) => (
                  <li key={`${item.canonical_word_index}-${item.canonical_word}`}>
                    {item.canonical_word} → {item.transcript_word}
                  </li>
                ))}
                {(feedback.possible_omissions ?? []).map((item) => (
                  <li key={`omission-${item.canonical_word_index}`}>
                    Possible omission: {item.canonical_word}
                  </li>
                ))}
                {(feedback.possible_additions ?? []).map((item) => (
                  <li key={`addition-${item.transcript_word_index}`}>
                    Possible extra word: {item.transcript_word}
                  </li>
                ))}
              </ul>
            </div>
          )}
        <p className="transcript">
          <strong>Transcript:</strong> {renderTranscript(feedback)}
        </p>
      </>
    );
  }

  return (
    <main className="shell">
      <section className="panel" aria-labelledby="page-title">
        <p className="eyebrow">Sprint 3 · Browser recording</p>
        <h1 id="page-title">Quran Recitation Checker</h1>
        <p className="intro">
          Record one ayah or a continuous recitation, then stop to see
          recognition results. Continuous clips are grouped by pauses, which
          are not assumed to be ayah boundaries. Possible word differences are
          tentative ASR comparisons, not confirmed recitation mistakes.
        </p>

        <form onSubmit={submitAudio}>
          <div className="recording-controls">
            {!recording ? (
              <>
                <button
                  type="button"
                  onClick={() => startRecording("ayah")}
                  disabled={busy || startingRecording}
                >
                  {startingRecording ? "Waiting for microphone…" : "Record ayah"}
                </button>
                <button
                  type="button"
                  onClick={() => startRecording("continuous")}
                  disabled={busy || startingRecording}
                >
                  {startingRecording ? "Waiting for microphone…" : "Record continuous recitation"}
                </button>
              </>
            ) : (
              <button
                className="stop-recording"
                type="button"
                onClick={stopRecording}
              >
                Stop and analyze
              </button>
            )}
            {recording && (
              <span className="recording-status" role="status">
                {recordingMode === "continuous"
                  ? "Continuous recitation"
                  : "Single ayah"}{" "}
                recording · {recordingElapsed}s
              </span>
            )}
            {recording && recordingMode === "continuous" && (
              <span className="recording-status">
                After stopping, speech is grouped at pauses; a group is not
                guaranteed to be one ayah.
              </span>
            )}
            {startingRecording && (
              <span className="recording-status" role="status">
                Allow microphone access if your browser asks.
              </span>
            )}
          </div>
          <label htmlFor="audio">Audio recording</label>
          <input
            id="audio"
            type="file"
            accept=".wav,.mp3,.m4a,.flac,.ogg,.webm,audio/*"
            disabled={recording || busy}
            onChange={(event) => {
              setAudio(event.target.files?.[0] ?? null);
              setResult(null);
              setError("");
            }}
          />
          <button type="submit" disabled={!audio || busy || recording}>
            {busy ? "Checking… This may take several minutes" : "Identify uploaded audio"}
          </button>
          {audio && <span className="selected-audio">{audio.name}</span>}
        </form>

        {error && <p className="notice error" role="alert">{error}</p>}
        {result && (
          <section className="result" aria-live="polite">
            {Array.isArray(result.segments) ? (
              <>
                <h2>Continuous recitation results</h2>
                <p>
                  Speech groups are separated by pauses, not confirmed ayah
                  boundaries. A group may contain part of an ayah or multiple
                  ayahs.
                </p>
                {result.segments.length === 0 ? (
                  <p>No speech groups were detected.</p>
                ) : (
                  result.segments.map((segment, index) => (
                    <section className="speech-group" key={`${segment.start_seconds}-${index}`}>
                      <h3>
                        Speech group {index + 1} ·{" "}
                        {formatTime(segment.start_seconds)}–{formatTime(segment.end_seconds)}
                      </h3>
                      {renderRecognition(segment.recognition)}
                    </section>
                  ))
                )}
                <p className="transcript">
                  <strong>Full transcript:</strong> {renderTranscript(result)}
                </p>
              </>
            ) : (
              renderRecognition(result)
            )}
          </section>
        )}
      </section>
    </main>
  );
}
