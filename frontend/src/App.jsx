import { useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export default function App() {
  const [audio, setAudio] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submitAudio(event) {
    event.preventDefault();
    if (!audio) return;

    setBusy(true);
    setResult(null);
    setError("");

    const body = new FormData();
    body.append("audio", audio);

    try {
      const response = await fetch(`${API_URL}/api/v1/recognitions`, {
        method: "POST",
        body,
      });
      const payload = await response.json();
      if (!response.ok) {
        throw new Error(payload.detail ?? "Recognition request failed.");
      }
      setResult(payload);
    } catch (requestError) {
      setError(requestError.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="shell">
      <section className="panel" aria-labelledby="page-title">
        <p className="eyebrow">Sprint 1 · Ayah identification</p>
        <h1 id="page-title">Quran Recitation Checker</h1>
        <p className="intro">
          Upload one recitation clip to identify a likely ayah. Unclear audio
          may be marked uncertain; this version does not assess recitation
          mistakes.
        </p>

        <form onSubmit={submitAudio}>
          <label htmlFor="audio">Audio recording</label>
          <input
            id="audio"
            type="file"
            accept=".wav,.mp3,.m4a,.flac,.ogg,.webm,audio/*"
            onChange={(event) => {
              setAudio(event.target.files?.[0] ?? null);
              setResult(null);
              setError("");
            }}
          />
          <button type="submit" disabled={!audio || busy}>
            {busy ? "Checking…" : "Identify ayah"}
          </button>
        </form>

        {error && <p className="notice error" role="alert">{error}</p>}
        {result && (
          <section className="result" aria-live="polite">
            <h2>
              Result: <span className={`status ${result.status}`}>{result.status}</span>
            </h2>
            <p>{result.reason.replaceAll("_", " ")}</p>
            {result.candidate && (
              <p>
                Candidate: surah {result.candidate.surah_number}, ayah{" "}
                {result.candidate.ayah_number}
              </p>
            )}
            {result.candidate && (
              <p className="arabic" lang="ar" dir="rtl">{result.candidate.text}</p>
            )}
            <p className="transcript">
              <strong>Transcript:</strong> {result.transcript || "No transcript"}
            </p>
          </section>
        )}
      </section>
    </main>
  );
}
