declare global {
  interface Window {
    __APP_CONFIG__?: { GATEWAY_URL?: string };
  }
}

export function getGatewayUrl(): string {
  return (window.__APP_CONFIG__?.GATEWAY_URL || "http://localhost:8001").replace(/\/+$/, "");
}

export function getToken(): string | null {
  return localStorage.getItem("iv_token");
}

export function setAuth(token: string, email: string, userId: string): void {
  localStorage.setItem("iv_token", token);
  localStorage.setItem("iv_email", email);
  localStorage.setItem("iv_user_id", userId);
}

export function clearAuth(): void {
  localStorage.removeItem("iv_token");
  localStorage.removeItem("iv_email");
  localStorage.removeItem("iv_user_id");
}

export async function apiFetch<T = unknown>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const token = getToken();
  const headers = new Headers(options.headers || {});
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  const resp = await fetch(`${getGatewayUrl()}${path}`, { ...options, headers });
  const text = await resp.text();
  if (!resp.ok) {
    throw new Error(`HTTP ${resp.status}: ${text}`);
  }
  try {
    return JSON.parse(text) as T;
  } catch {
    return text as unknown as T;
  }
}

export interface StudentProfile {
  user_id: string;
  skills: string[];
  hours_per_week: number;
  weeks_available: number;
  team_size: number;
  compute: "laptop" | "free_gpu" | "paid";
  goal: "startup" | "portfolio" | "course_project";
  interests: string[];
}

export async function getStudentProfile(): Promise<StudentProfile> {
  const raw = await apiFetch<
    StudentProfile & { profile_version?: number; updated_at?: string }
  >("/profile");
  return {
    user_id: raw.user_id,
    skills: raw.skills || [],
    hours_per_week: raw.hours_per_week,
    weeks_available: raw.weeks_available,
    team_size: raw.team_size,
    compute: raw.compute,
    goal: raw.goal,
    interests: raw.interests || [],
  };
}
