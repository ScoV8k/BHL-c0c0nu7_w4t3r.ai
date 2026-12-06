// Klient API backendu (FastAPI). Przez proxy Vite: /api/... -> http://localhost:8000/...
// Tryb deweloperski backendu (bez tokenów) nie wymaga nagłówków. Z tokenami: VITE_OPERATOR_TOKEN.
const BASE = "/api"
const TOKEN = import.meta.env.VITE_OPERATOR_TOKEN as string | undefined

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json" }
  if (TOKEN) Object.assign(headers, { "X-Role": "operator", "X-Token": TOKEN, "X-Operator": "dyzurny" })
  const res = await fetch(BASE + path, { method, headers, body: body === undefined ? undefined : JSON.stringify(body) })
  if (!res.ok) {
    let detail = res.statusText
    try {
      detail = (await res.json()).detail ?? detail
    } catch {
      /* odpowiedź bez JSON */
    }
    throw new ApiError(res.status, String(detail))
  }
  return res.json() as Promise<T>
}

export const api = {
  get: <T,>(path: string) => call<T>("GET", path),
  post: <T,>(path: string, body?: unknown) => call<T>("POST", path, body ?? {}),
  patch: <T,>(path: string, body: unknown) => call<T>("PATCH", path, body),
}

export function wsUrl() {
  const proto = location.protocol === "https:" ? "wss" : "ws"
  const q = TOKEN ? `?role=operator&token=${encodeURIComponent(TOKEN)}` : ""
  return `${proto}://${location.host}${BASE}/ws${q}`
}
