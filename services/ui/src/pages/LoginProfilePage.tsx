import { FormEvent, useEffect, useState } from "react";
import { apiFetch, clearAuth, getToken, setAuth } from "../api";

interface ProfileData {
  user_id?: string;
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: "laptop" | "free_gpu" | "paid";
  goal: "startup" | "portfolio" | "course_project";
  interests: string[];
}

export function LoginProfilePage({ onAuthChange }: { onAuthChange: () => void }) {
  const [email, setEmail] = useState(localStorage.getItem("iv_email") || "student@nu.edu.pk");
  const [password, setPassword] = useState("password123");
  const [authStatus, setAuthStatus] = useState<string>("");
  const [error, setError] = useState<string>("");

  const [skills, setSkills] = useState("python, fastapi, react");
  const [hoursPerWeek, setHoursPerWeek] = useState(12);
  const [weeksAvailable, setWeeksAvailable] = useState(10);
  const [teamSize, setTeamSize] = useState(2);
  const [compute, setCompute] = useState<ProfileData["compute"]>("laptop");
  const [goal, setGoal] = useState<ProfileData["goal"]>("portfolio");
  const [interests, setInterests] = useState("devtools, ai-agents");
  const [profileMsg, setProfileMsg] = useState("");

  useEffect(() => {
    if (!getToken()) return;
    apiFetch<ProfileData>("/profile")
      .then((p) => {
        setSkills((p.skills || []).join(", "));
        setHoursPerWeek(p.hours_per_week || 12);
        setWeeksAvailable(p.weeks_available || 10);
        setTeamSize(p.team_size || 2);
        setCompute(p.compute || "laptop");
        setGoal(p.goal || "portfolio");
        setInterests((p.interests || []).join(", "));
      })
      .catch(() => {});
  }, []);

  async function handleAuth(mode: "login" | "register") {
    setError("");
    setAuthStatus("");
    try {
      const res = await apiFetch<{ user_id: string; email: string; access_token: string }>(
        `/auth/${mode}`,
        { method: "POST", body: JSON.stringify({ email, password }) }
      );
      setAuth(res.access_token, res.email, res.user_id);
      setAuthStatus(`Signed in as ${res.email} (${res.user_id})`);
      onAuthChange();
    } catch (err) {
      setError(String(err));
    }
  }

  async function handleSaveProfile(e: FormEvent) {
    e.preventDefault();
    setProfileMsg("");
    setError("");
    try {
      const payload: ProfileData = {
        skills: skills.split(",").map((s) => s.trim()).filter(Boolean),
        hours_per_week: Number(hoursPerWeek),
        weeks_available: Number(weeksAvailable),
        team_size: Number(teamSize),
        compute,
        goal,
        interests: interests.split(",").map((s) => s.trim()).filter(Boolean),
      };
      await apiFetch("/profile", { method: "PUT", body: JSON.stringify(payload) });
      setProfileMsg("Profile saved.");
    } catch (err) {
      setError(String(err));
    }
  }

  return (
    <div>
      <div className="card">
        <h2>Login / Register</h2>
        {error && <p className="error">{error}</p>}
        {authStatus && <p>{authStatus}</p>}
        <div className="row">
          <div className="col">
            <label>Email</label>
            <input value={email} onChange={(e) => setEmail(e.target.value)} />
          </div>
          <div className="col">
            <label>Password</label>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} />
          </div>
        </div>
        <div className="row" style={{ marginTop: 12 }}>
          <button type="button" onClick={() => handleAuth("login")}>Login</button>
          <button type="button" className="secondary" onClick={() => handleAuth("register")}>
            Register
          </button>
          {getToken() && (
            <button
              type="button"
              className="danger"
              onClick={() => {
                clearAuth();
                setAuthStatus("Signed out.");
                onAuthChange();
              }}
            >
              Sign Out
            </button>
          )}
        </div>
      </div>

      <div className="card">
        <h2>Student Profile</h2>
        {profileMsg && <p>{profileMsg}</p>}
        <form onSubmit={handleSaveProfile}>
          <label>Skills (comma-separated)</label>
          <input value={skills} onChange={(e) => setSkills(e.target.value)} />
          <div className="row">
            <div className="col">
              <label>Hours / Week (per person)</label>
              <input
                type="number"
                value={hoursPerWeek}
                onChange={(e) => setHoursPerWeek(Number(e.target.value))}
              />
            </div>
            <div className="col">
              <label>Weeks Available</label>
              <input
                type="number"
                value={weeksAvailable}
                onChange={(e) => setWeeksAvailable(Number(e.target.value))}
              />
            </div>
            <div className="col">
              <label>Team Size</label>
              <input
                type="number"
                value={teamSize}
                onChange={(e) => setTeamSize(Number(e.target.value))}
              />
            </div>
          </div>
          <div className="row">
            <div className="col">
              <label>Compute</label>
              <select
                value={compute}
                onChange={(e) => setCompute(e.target.value as ProfileData["compute"])}
              >
                <option value="laptop">laptop</option>
                <option value="free_gpu">free_gpu</option>
                <option value="paid">paid</option>
              </select>
            </div>
            <div className="col">
              <label>Goal</label>
              <select
                value={goal}
                onChange={(e) => setGoal(e.target.value as ProfileData["goal"])}
              >
                <option value="portfolio">portfolio</option>
                <option value="startup">startup</option>
                <option value="course_project">course_project</option>
              </select>
            </div>
          </div>
          <label>Interests (comma-separated)</label>
          <input value={interests} onChange={(e) => setInterests(e.target.value)} />
          <button type="submit" style={{ marginTop: 12 }}>Save Profile</button>
        </form>
      </div>
    </div>
  );
}
