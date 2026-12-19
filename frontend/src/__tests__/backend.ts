import { vi } from "vitest";

type Handler = (url: string, init: RequestInit) => Response | Promise<Response>;

export const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "Content-Type": "application/json" } });

/** Remplace fetch par un faux Backend : route "METHODE /chemin" (sans /api/v1) → réponse. */
export function mockBackend(routes: Record<string, Handler>) {
  const calls: { key: string; body?: string; url: string }[] = [];
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const url = String(input);
    const path = url.replace(/^.*\/api\/v1/, "").split("?")[0];
    const key = `${(init.method ?? "GET").toUpperCase()} ${path}`;
    calls.push({ key, url, body: typeof init.body === "string" ? init.body : undefined });
    const handler = routes[key];
    if (!handler) return json({ detail: `Route non simulée : ${key}` }, 404);
    return handler(url, init);
  });
  vi.stubGlobal("fetch", fetchMock);
  return { calls };
}
