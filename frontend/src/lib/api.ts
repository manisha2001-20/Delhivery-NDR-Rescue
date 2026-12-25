import { toast } from 'sonner'

// Thin API client. The backend URL comes from VITE_API_URL at build time (no localhost in production).
const BASE = (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/$/, '') || 'http://localhost:8000'
const TOKEN_KEY = 'ndr-ops-token'

export const opsToken = {
  get: () => localStorage.getItem(TOKEN_KEY) || '',
  set: (t: string) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY)),
}

export type Permission = 'read' | 'pii' | 'desk' | 'supervise' | 'admin'
export type StaffMe = { username: string; name: string; role: string; permissions: Permission[]; must_change_password: boolean }
export type StaffSession = { token: string; expires_at: string; ends_at: string; staff: StaffMe; since: number }
const SESSION_KEY = 'ndr-session'

/** The signed-in member of staff. Kept in localStorage so that every tab has the same session and picks up a renewed token; the
 *  server ends it after a short time without use. What a role may do is decided by the server: here it only disables buttons. */
export const session = {
  get(): StaffSession | null {
    try {
      const s = JSON.parse(localStorage.getItem(SESSION_KEY) || 'null') as StaffSession | null
      if (s && Date.parse(s.expires_at) > Date.now()) return s
    } catch { /* unreadable: signed out */ }
    return null
  },
  set(s: Omit<StaffSession, 'since'> | null) {
    if (s) localStorage.setItem(SESSION_KEY, JSON.stringify({ ...s, since: Date.now() }))
    else localStorage.removeItem(SESSION_KEY)
    window.dispatchEvent(new Event('ndr-session'))
  },
}

/** May this browser try it? The shared ops token has a supervisor's rights. */
export function can(p: Permission): boolean {
  const s = session.get()
  return s ? !s.staff.must_change_password && s.staff.permissions.includes(p) : p !== 'admin' && !!opsToken.get()
}

let lastUse = Date.now()
for (const e of ['pointerdown', 'keydown']) window.addEventListener(e, () => { lastUse = Date.now() }, { passive: true })
let renewing = false

/** Renews the token half-way to its end, but only while somebody works here: pages that reload themselves do not count as use. */
async function renew(s: StaffSession) {
  const half = (Date.parse(s.expires_at) - s.since) / 2
  if (renewing || Date.now() - s.since < half || Date.now() - lastUse > 5 * 60_000 || Date.parse(s.expires_at) >= Date.parse(s.ends_at)) return
  renewing = true
  try {
    const res = await fetch(new URL(BASE + '/api/auth/refresh'), { method: 'POST', headers: { Authorization: `Bearer ${s.token}` } })
    if (res.ok && session.get()?.token === s.token) session.set(await res.json())  // another tab may have been faster
  } catch { /* offline: tried again with the next request */ } finally { renewing = false }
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
  const me = session.get()
  const token = opsToken.get()
  if (me) headers.Authorization = `Bearer ${me.token}`
  else if (token) headers['X-Ops-Token'] = token
  let res: Response
  try {
    res = await fetch(url, { method, headers, body: body !== undefined ? JSON.stringify(body) : undefined })
  } catch {
    throw new ApiError(0, 'Cannot reach the backend. Is it running?')
  }
  const text = await res.text()
  const data = text ? JSON.parse(text) : null
  if (me && res.status === 401 && path !== '/api/auth/login' && session.get()?.token === me.token) session.set(null)
  if (me && res.ok && path !== '/api/auth/logout') void renew(me)
  if (!res.ok) {
    const detail = data?.detail
    throw new ApiError(res.status, typeof detail === 'string' ? detail : `Request failed (${res.status})`)
  }
  return data as T
}

/** onClick of a CSV link. A plain link cannot carry the session, so the report is fetched for whoever is signed in. */
export async function saveCsv(e: { currentTarget: HTMLAnchorElement; preventDefault: () => void }) {
  const me = session.get()
  const token = opsToken.get()
  if (!me && !token) return  // a visitor follows the link
  e.preventDefault()
  const url = e.currentTarget.href
  const res = await fetch(url, { headers: me ? { Authorization: `Bearer ${me.token}` } : { 'X-Ops-Token': token } }).catch(() => null)
  if (!res?.ok) { toast.error('The report could not be downloaded'); return }
  const link = document.createElement('a')
  link.href = URL.createObjectURL(await res.blob())
  const { pathname, searchParams } = new URL(url), scope = searchParams.get('scope')
  link.download = (pathname.split('/').pop() || 'report.csv').replace('.csv', scope ? `_${scope}.csv` : '.csv')  // the kind of record stays with the file
  link.click()
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000)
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
