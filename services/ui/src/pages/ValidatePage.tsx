import { FormEvent, useEffect, useState } from "react";
import { useLocation } from "react-router-dom";
import { apiFetch, getGatewayUrl, getStudentProfile, getToken } from "../api";

interface DimensionScore {
  dimension: string;
  score: number;
  confidence: number;
  evidence_ids: string[];
  reason: string;
}

interface Verdict {
  idea_id: string;
  version: number;
  verdict: string;
  overall_score: number;
  confidence: number;
  stability: string;
  scores: DimensionScore[];
  next_step?: string;
}

interface RunSnapshot {
  run_id: string;
  status: string;
  current_step?: string;
  spend?: { cost_usd: number; steps: number; tokens: number; pages: number };
  pending_question?: { question_id: string; prompt: string; impact_reason: string } | null;
  pending_approval?: {
    step: string;
    projected_cost_usd: number;
    cap_cost_usd: number;
    reason: string;
  } | null;
  verdict?: Verdict | null;
  insufficient_evidence?: {
    verdict: string;
    reason: string;
    missing_dimensions?: string[];
    missing_fields?: string[];
    evidence_gate?: { decision: string; n_sources: number; n_platforms: number };
  } | null;
  error?: string | null;
}

export function ValidatePage() {
  const location = useLocation();
  const prefill = (location.state as { title?: string; text?: string } | null) || {};
  const [title, setTitle] = useState(prefill.title || "FastTable Export");
  const [ideaText, setIdeaText] = useState(
    prefill.text || "One-click CSV and Parquet export for large university portal tables."
  );
  const [skipQuestions, setSkipQuestions] = useState(true);
  const [run, setRun] = useState<RunSnapshot | null>(null);
  const [events, setEvents] = useState<string[]>([]);
  const [answerText, setAnswerText] = useState("");
  const [challengeDim, setChallengeDim] = useState("competition");
  const [challengeClaim, setChallengeClaim] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!run?.run_id) return;
    const token = getToken() || "";
    const es = new EventSource(
      `${getGatewayUrl()}/runs/${run.run_id}/events?follow=false&token=${encodeURIComponent(token)}`
    );
    const onMsg = (ev: MessageEvent) => {
      setEvents((prev) => [...prev.slice(-30), `${ev.type}: ${ev.data}`]);
    };
    ["state", "agent", "tool_call", "spend", "clarify", "approval_required", "card", "done"].forEach(
      (t) => es.addEventListener(t, onMsg)
    );
    es.onerror = () => es.close();
    return () => es.close();
  }, [run?.run_id]);

  async function handleValidate(e: FormEvent) {
    e.preventDefault();
    setError("");
    setEvents([]);
    setLoading(true);
    try {
      const profile = await getStudentProfile();
      const snap = await apiFetch<RunSnapshot>("/validate", {
        method: "POST",
        body: JSON.stringify({
          idea_title: title,
          idea_text: ideaText,
          user_id: profile.user_id,
          profile,
          skip_clarifying_questions: skipQuestions,
        }),
      });
      setRun(snap);
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  }

  async function handleApproval(approved: boolean) {
    if (!run) return;
    setError("");
    try {
      const updated = await apiFetch<RunSnapshot>(`/runs/${run.run_id}/approve`, {
        method: "POST",
        body: JSON.stringify({ approved, reason: approved ? "User approved" : "User declined" }),
      });
      setRun(updated);
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleAnswer(e: FormEvent) {
    e.preventDefault();
    if (!run?.pending_question) return;
    setError("");
    try {
      const updated = await apiFetch<RunSnapshot>(`/runs/${run.run_id}/answer`, {
        method: "POST",
        body: JSON.stringify({
          question_id: run.pending_question.question_id,
          answer: answerText,
        }),
      });
      setAnswerText("");
      setRun(updated);
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleChallenge(e: FormEvent) {
    e.preventDefault();
    if (!run || !challengeClaim.trim()) return;
    setError("");
    try {
      const updated = await apiFetch<RunSnapshot>(`/runs/${run.run_id}/challenge`, {
        method: "POST",
        body: JSON.stringify({
          objections: [{ dimension: challengeDim, claim: challengeClaim, evidence_ids: [] }],
        }),
      });
      setChallengeClaim("");
      setRun(updated);
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleWhatIf() {
    if (!run) return;
    setError("");
    try {
      const updated = await apiFetch<RunSnapshot>(`/runs/${run.run_id}/whatif`, {
        method: "POST",
        body: JSON.stringify({ apply_best_change: true }),
      });
      setRun(updated);
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <div>
      <div className="card">
        <h2>Validate Idea</h2>
        {error && <p className="error">{error}</p>}
        <form onSubmit={handleValidate}>
          <label>Idea Title</label>
          <input value={title} onChange={(e) => setTitle(e.target.value)} />
          <label>Idea Description</label>
          <textarea rows={3} value={ideaText} onChange={(e) => setIdeaText(e.target.value)} />
          <label style={{ display: "flex", alignItems: "center", gap: 8, marginTop: 8 }}>
            <input
              type="checkbox"
              checked={skipQuestions}
              onChange={(e) => setSkipQuestions(e.target.checked)}
              style={{ width: "auto" }}
            />
            Skip clarifying questions
          </label>
          <button type="submit" disabled={loading} style={{ marginTop: 12 }}>
            {loading ? "Running..." : "Run Validation"}
          </button>
        </form>
      </div>

      {run && (
        <div className="card">
          <h3>
            Run <code>{run.run_id}</code> — Status: <strong>{run.status}</strong>
          </h3>
          {run.spend && (
            <p>
              Spend: ${run.spend.cost_usd.toFixed(4)} | Steps: {run.spend.steps} | Tokens:{" "}
              {run.spend.tokens} | Pages: {run.spend.pages}
            </p>
          )}
          {events.length > 0 && (
            <details open>
              <summary>Live SSE Events ({events.length})</summary>
              <pre>{events.join("\n")}</pre>
            </details>
          )}
        </div>
      )}

      {run?.pending_question && (
        <div className="card">
          <h3>Clarifying Question (U5)</h3>
          <p>{run.pending_question.prompt}</p>
          <p>
            <small>{run.pending_question.impact_reason}</small>
          </p>
          <form onSubmit={handleAnswer} className="row">
            <div className="col">
              <input
                placeholder="Your answer..."
                value={answerText}
                onChange={(e) => setAnswerText(e.target.value)}
              />
            </div>
            <button type="submit">Submit Answer</button>
          </form>
        </div>
      )}

      {run?.pending_approval && (
        <div className="modal-backdrop">
          <div className="modal">
            <h3>Budget Approval Required (U4)</h3>
            <p>
              Step: <strong>{run.pending_approval.step}</strong>
            </p>
            <p>{run.pending_approval.reason}</p>
            <p>
              Projected: ${run.pending_approval.projected_cost_usd.toFixed(4)} / Cap: $
              {run.pending_approval.cap_cost_usd.toFixed(4)}
            </p>
            <div className="row">
              <button type="button" onClick={() => handleApproval(true)}>
                Approve Step
              </button>
              <button type="button" className="danger" onClick={() => handleApproval(false)}>
                Decline
              </button>
            </div>
          </div>
        </div>
      )}

      {run?.insufficient_evidence && !run?.verdict && (
        <div className="card">
          <div className="row" style={{ alignItems: "center" }}>
            <h2 style={{ margin: 0 }}>Result</h2>
            <span className="badge badge-INSUFFICIENT_EVIDENCE">INSUFFICIENT_EVIDENCE</span>
          </div>
          <p>{run.insufficient_evidence.reason}</p>
          {run.insufficient_evidence.evidence_gate && (
            <p>
              Evidence Gate: <strong>{run.insufficient_evidence.evidence_gate.decision}</strong>{" "}
              ({run.insufficient_evidence.evidence_gate.n_sources} sources,{" "}
              {run.insufficient_evidence.evidence_gate.n_platforms} platforms)
            </p>
          )}
        </div>
      )}

      {run?.verdict && (
        <div className="card">
          <div className="row" style={{ alignItems: "center" }}>
            <h2 style={{ margin: 0 }}>Verdict Card (v{run.verdict.version})</h2>
            <span className={`badge badge-${run.verdict.verdict}`}>{run.verdict.verdict}</span>
          </div>
          <p>
            Score: <strong>{run.verdict.overall_score.toFixed(1)}</strong> | Confidence:{" "}
            <strong>{(run.verdict.confidence * 100).toFixed(0)}%</strong> | Stability:{" "}
            <strong>{run.verdict.stability}</strong>
          </p>
          {run.verdict.next_step && <p>Next step: {run.verdict.next_step}</p>}
          <table>
            <thead>
              <tr>
                <th>Dimension</th>
                <th>Score</th>
                <th>Confidence</th>
                <th>Evidence</th>
                <th>Reason</th>
              </tr>
            </thead>
            <tbody>
              {run.verdict.scores.map((s) => (
                <tr key={s.dimension}>
                  <td>{s.dimension}</td>
                  <td>{s.score.toFixed(2)}</td>
                  <td>{(s.confidence * 100).toFixed(0)}%</td>
                  <td>{s.evidence_ids.join(", ") || "—"}</td>
                  <td>{s.reason}</td>
                </tr>
              ))}
            </tbody>
          </table>

          <div className="row" style={{ marginTop: 12 }}>
            <form onSubmit={handleChallenge} className="row" style={{ flex: 1 }}>
              <select
                value={challengeDim}
                onChange={(e) => setChallengeDim(e.target.value)}
                style={{ width: "auto" }}
              >
                <option value="competition">competition</option>
                <option value="demand_pain">demand_pain</option>
                <option value="differentiation">differentiation</option>
                <option value="feasibility">feasibility</option>
                <option value="learning">learning</option>
                <option value="risk">risk</option>
              </select>
              <input
                placeholder="Challenge a claim (U8)..."
                value={challengeClaim}
                onChange={(e) => setChallengeClaim(e.target.value)}
              />
              <button type="submit" className="secondary">Challenge</button>
            </form>
            <button type="button" onClick={handleWhatIf}>
              Re-run What-If (v{run.verdict.version + 1})
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
