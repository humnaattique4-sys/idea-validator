import { FormEvent, useEffect, useState } from "react";
import { apiFetch } from "../api";

export function DashboardPage() {
  const [kbStats, setKbStats] = useState<unknown>(null);
  const [registry, setRegistry] = useState<unknown>(null);
  const [metricsText, setMetricsText] = useState<string>("");
  const [runId, setRunId] = useState("");
  const [trace, setTrace] = useState<unknown>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch("/kb/stats").then(setKbStats).catch(() => {});
    apiFetch("/agentops/registry").then(setRegistry).catch(() => {});
    apiFetch<string>("/agentops/metrics").then(setMetricsText).catch(() => {});
  }, []);

  async function handleTraceLookup(e: FormEvent) {
    e.preventDefault();
    if (!runId.trim()) return;
    setError("");
    try {
      const res = await apiFetch(`/agentops/runs/${encodeURIComponent(runId.trim())}/trace`);
      setTrace(res);
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <div>
      <div className="row">
        <div className="col card">
          <h2>Knowledge Base Stats (M6)</h2>
          <pre>{kbStats ? JSON.stringify(kbStats, null, 2) : "Loading or unavailable..."}</pre>
        </div>
        <div className="col card">
          <h2>Prompt &amp; Rubric Registry (M13)</h2>
          <pre>{registry ? JSON.stringify(registry, null, 2) : "Loading or unavailable..."}</pre>
        </div>
      </div>

      <div className="card">
        <h2>AgenticOps Prometheus Metrics (M13)</h2>
        <pre>{metricsText || "No metrics loaded yet."}</pre>
      </div>

      <div className="card">
        <h2>Run Trace Inspector</h2>
        {error && <p className="error">{error}</p>}
        <form onSubmit={handleTraceLookup} className="row">
          <div className="col">
            <input
              placeholder="Enter run_id (e.g. run_90)"
              value={runId}
              onChange={(e) => setRunId(e.target.value)}
            />
          </div>
          <button type="submit">Load Trace</button>
        </form>
        {trace !== null && <pre style={{ marginTop: 12 }}>{JSON.stringify(trace, null, 2)}</pre>}
      </div>
    </div>
  );
}
