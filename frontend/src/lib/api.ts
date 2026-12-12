const RAW_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
).replace(/\/+$/, "");

export const API_V1_BASE = RAW_BASE.endsWith("/api/v1")
  ? RAW_BASE
  : `${RAW_BASE}/api/v1`;

const VISITOR_TOKEN_KEY = "smartcampus_visitor_token";

export function getVisitorToken(): string | null {
  try {
    return window.localStorage.getItem(VISITOR_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setVisitorToken(token: string | null | undefined): void {
  try {
    if (token) {
      window.localStorage.setItem(VISITOR_TOKEN_KEY, token);
    } else {
      window.localStorage.removeItem(VISITOR_TOKEN_KEY);
    }
  } catch {
    /* ignoré */
  }
}

export async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const cleanPath = path.startsWith("/") ? path : `/${path}`;
  const headers = new Headers(options.headers);

  if (!headers.has("Content-Type") && typeof options.body === "string") {
    headers.set("Content-Type", "application/json");
  }

  const visitorToken = getVisitorToken();
  if (visitorToken && !headers.has("x-session-token")) {
    headers.set("x-session-token", visitorToken);
  }

  const response = await fetch(`${API_V1_BASE}${cleanPath}`, {
    ...options,
    credentials: "include",
    headers,
  });

  if (!response.ok) {
    let message = `Erreur HTTP ${response.status}`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") {
        message = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        message = data.detail[0].msg;
      }
    } catch {
      // Réponse non JSON
    }
    throw new Error(message);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  return response.json() as Promise<T>;
}

export function checkBackendHealth(): Promise<{ status?: string }> {
  return apiFetch<{ status?: string }>("/health");
}