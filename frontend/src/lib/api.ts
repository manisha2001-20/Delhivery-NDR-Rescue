// Thin API client. The backend URL comes from VITE_API_URL at build time (no localhost in production).
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || 'http://localhost:8000'
const TOKEN_KEY = 'ndr-ops-token'

export const opsToken = {
  get: () => localStorage.getItem(TOKEN_KEY) || '',
  set: (t: string) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

async function request<T>(method: string, path: string, body?: unknown, params?: Record<string, unknown>): Promise<T> {
  const url = new URL(BASE + path)
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
  })
  const headers: Record<string, string> = {}
  if (body !== undefined) headers['Content-Type'] = 'application/json'
  const token = opsToken.get()
  if (token) headers['X-Ops-Token'] = token
  let res: Response
  try {
    res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined })
  } catch {
    throw new ApiError(0, 'Cannot reach the backend. Is it running?')
  }
  const text = await res.text()
  const data = text ? JSON.parse(text) : null
  if (!res.ok) {
    const detail = data?.detail
    throw new ApiError(res.status, typeof detail === 'string' ? detail : `Request failed (${res.status})`)
  }
  return data as T
}

/** Absolute URL with query params, for downloads (CSV reports). */
export function apiUrl(path: string, params?: Record<string, unknown>) {
  const url = new URL(BASE + path)
  Object.entries(params || {}).forEach(([k, v]) => {
    if (v !== undefined && v !== null && v !== '') url.searchParams.set(k, String(v))
  })
  return url.toString()
}

export const api = {
  base: BASE,
  get: <T>(path: string, params?: Record<string, unknown>) => request<T>('GET', path, undefined, params),
  post: <T>(path: string, body?: unknown, params?: Record<string, unknown>) => request<T>('POST', path, body ?? {}, params),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
}
