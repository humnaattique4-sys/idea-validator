import { FormEvent, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiFetch, getStudentProfile } from "../api";

interface IdeaCard {
  id: string;
  name: string;
  summary: string;
  source: string;
  niche_tags: string[];
  url: string;
}

interface GeneratedIdea {
  title?: string;
  name?: string;
  summary?: string;
  problem?: string;
}

export function DiscoverPage() {
  const navigate = useNavigate();
  const [niche, setNiche] = useState("devtools");
  const [generated, setGenerated] = useState<GeneratedIdea[]>([]);
  const [cards, setCards] = useState<IdeaCard[]>([]);
  const [totalCards, setTotalCards] = useState(0);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    apiFetch<{ cards: IdeaCard[]; total: number }>("/kb/cards?limit=15&offset=0")
      .then((res) => {
        setCards(res.cards || []);
        setTotalCards(res.total || 0);
      })
      .catch(() => {});
  }, []);

  async function handleDiscover(e: FormEvent) {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const profile = await getStudentProfile();
      const res = await apiFetch<{ ideas?: GeneratedIdea[]; candidates?: GeneratedIdea[] }>(
        "/discover",
        { method: "POST", body: JSON.stringify({ niche, profile }) }
      );
      setGenerated(res.ideas || res.candidates || []);
    } catch (err) {
      setError(String(err));
    } finally {
      setLoading(false);
    }
  }

  return (
    <div>
      <div className="card">
        <h2>Discover Ideas (U2)</h2>
        {error && <p className="error">{error}</p>}
        <form onSubmit={handleDiscover} className="row">
          <div className="col">
            <input
              placeholder="Niche (e.g. devtools, ai-agents, saas)"
              value={niche}
              onChange={(e) => setNiche(e.target.value)}
            />
          </div>
          <button type="submit" disabled={loading}>
            {loading ? "Generating..." : "Discover Ideas"}
          </button>
        </form>
        {generated.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <h3>Generated Candidates</h3>
            {generated.map((g, idx) => {
              const title = g.title || g.name || `Idea ${idx + 1}`;
              const text = g.summary || g.problem || title;
              return (
                <div key={idx} className="card">
                  <strong>{title}</strong>
                  <p>{text}</p>
                  <button
                    type="button"
                    onClick={() => navigate("/validate", { state: { title, text } })}
                  >
                    Validate This Idea
                  </button>
                </div>
              );
            })}
          </div>
        )}
      </div>

      <div className="card">
        <h3>Knowledge Base Cards ({totalCards} total)</h3>
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Source</th>
              <th>Niches</th>
              <th>Summary</th>
              <th>Action</th>
            </tr>
          </thead>
          <tbody>
            {cards.map((c) => (
              <tr key={c.id}>
                <td>
                  <a href={c.url} target="_blank" rel="noreferrer">
                    {c.name}
                  </a>
                </td>
                <td>{c.source}</td>
                <td>{c.niche_tags.slice(0, 3).join(", ")}</td>
                <td>{c.summary}</td>
                <td>
                  <button
                    type="button"
                    className="secondary"
                    onClick={() =>
                      navigate("/validate", { state: { title: c.name, text: c.summary } })
                    }
                  >
                    Validate
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
