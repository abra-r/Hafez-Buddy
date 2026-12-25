import React, { useState } from "react";

const API_URL = import.meta.env.VITE_API_URL ?? "http://localhost:8000";

export default function App() {
  const [audio, setAudio] = useState(null);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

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

  async function submitAudio(event) {
    event.preventDefault();
    if (!audio) return;

    setBusy(true);
    setResult(null);
    setError("");

    const body = new FormData();
    body.append("audio", audio);

    const controller = new AbortController();
    const timeoutId = window.setTimeout(() => controller.abort(), 5 * 60 * 1000);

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
        setError("Recognition took longer than five minutes. Check that the backend is running and try again.");
      } else {
        setError(requestError.message);
      }
    } finally {
      window.clearTimeout(timeoutId);
      setBusy(false);
    }
  }

  return (
    <main className="shell">
      <section className="panel" aria-labelledby="page-title">
        <p className="eyebrow">Sprint 2 · Word review</p>
        <h1 id="page-title">Quran Recitation Checker</h1>
        <p className="intro">
          Upload one recitation clip to identify a likely ayah and review
          possible substituted or omitted words. These are tentative ASR
          comparisons, not confirmed recitation mistakes.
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
            {busy ? "Checking… This may take several minutes" : "Identify ayah"}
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
              renderCanonicalWords(result)
            )}
            {result.status === "matched" &&
              ((result.possible_substitutions?.length ?? 0) > 0 ||
                (result.possible_omissions?.length ?? 0) > 0 ||
                (result.possible_additions?.length ?? 0) > 0) && (
              <div className="possible-substitutions">
                <strong>Possible word differences</strong>
                <p>These are tentative ASR comparisons, not confirmed recitation mistakes.</p>
                <ul>
                  {(result.possible_substitutions ?? []).map((item) => (
                    <li key={`${item.canonical_word_index}-${item.canonical_word}`}>
                      {item.canonical_word} → {item.transcript_word}
                    </li>
                  ))}
                  {(result.possible_omissions ?? []).map((item) => (
                    <li key={`omission-${item.canonical_word_index}`}>
                      Possible omission: {item.canonical_word}
                    </li>
                  ))}
                  {(result.possible_additions ?? []).map((item) => (
                    <li key={`addition-${item.transcript_word_index}`}>
                      Possible extra word: {item.transcript_word}
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p className="transcript">
              <strong>Transcript:</strong> {renderTranscript(result)}
            </p>
          </section>
        )}
      </section>
    </main>
  );
}
