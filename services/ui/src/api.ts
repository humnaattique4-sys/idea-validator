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
