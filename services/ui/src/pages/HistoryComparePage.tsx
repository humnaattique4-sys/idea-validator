import { useEffect, useState } from "react";
import { apiFetch } from "../api";

interface IdeaSummary {
  idea_id: string;
  title: string;
  source: string;
  latest_version: number;
  latest_verdict?: string;
  score?: number;
}

interface CompareResult {
  left: Record<string, unknown>;
  right: Record<string, unknown>;
}

export function HistoryComparePage() {
  const [ideas, setIdeas] = useState<IdeaSummary[]>([]);
  const [leftId, setLeftId] = useState("");
  const [rightId, setRightId] = useState("");
  const [versions, setVersions] = useState<unknown>(null);
  const [compare, setCompare] = useState<CompareResult | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    apiFetch<{ ideas: IdeaSummary[] }>("/ideas")
      .then((res) => {
        const list = res.ideas || [];
        setIdeas(list);
        if (list[0]) setLeftId(list[0].idea_id);
        if (list[1]) setRightId(list[1].idea_id);
      })
      .catch((err) => setError(String(err)));
  }, []);

  async function handleViewVersions(ideaId: string) {
    setError("");
    try {
      const res = await apiFetch(`/ideas/${ideaId}/versions`);
      setVersions(res);
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleCompare() {
    if (!leftId || !rightId) return;
    setError("");
    try {
      const res = await apiFetch<CompareResult>(
        `/compare?left=${encodeURIComponent(leftId)}&right=${encodeURIComponent(rightId)}`
      );
      setCompare(res);
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <div>
      <div className="card">
        <h2>Idea History &amp; Versions (U9)</h2>
        {error && <p className="error">{error}</p>}
        <table>
          <thead>
            <tr>
              <th>Idea ID</th>
              <th>Title</th>
              <th>Source</th>
              <th>Version</th>
              <th>Verdict</th>
              <th>Score</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {ideas.map((item) => (
              <tr key={item.idea_id}>
                <td><code>{item.idea_id}</code></td>
                <td>{item.title}</td>
                <td>{item.source}</td>
                <td>v{item.latest_version}</td>
                <td>{item.latest_verdict || "—"}</td>
                <td>{item.score ?? "—"}</td>
                <td>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() => handleViewVersions(item.idea_id)}
                  >
                    Versions
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {versions !== null && (
          <pre style={{ marginTop: 12 }}>{JSON.stringify(versions, null, 2)}</pre>
        )}
      </div>

      <div className="card">
        <h2>Compare Two Ideas</h2>
        <div className="row">
          <div className="col">
            <label>Left Idea ID</label>
            <input value={leftId} onChange={(e) => setLeftId(e.target.value)} />
          </div>
          <div className="col">
            <label>Right Idea ID</label>
            <input value={rightId} onChange={(e) => setRightId(e.target.value)} />
          </div>
        </div>
        <button type="button" style={{ marginTop: 12 }} onClick={handleCompare}>
          Compare
        </button>
        {compare && (
          <div className="row" style={{ marginTop: 12 }}>
            <div className="col">
              <pre>{JSON.stringify(compare.left, null, 2)}</pre>
            </div>
            <div className="col">
              <pre>{JSON.stringify(compare.right, null, 2)}</pre>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
