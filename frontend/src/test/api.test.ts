import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { api, ApiError, apiUrl, opsToken } from '@/lib/api'

const ok = (body: unknown, status = 200) => new Response(body === undefined ? '' : JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
let fetchMock: ReturnType<typeof vi.fn>
// Resolves to the ApiError, and fails the test if the request unexpectedly succeeds.
const rejection = (p: Promise<unknown>) => p.then(() => { throw new Error('expected the request to fail') }, (x: unknown) => x as ApiError)

beforeEach(() => {
  localStorage.clear()
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => vi.unstubAllGlobals())

describe('backend URL', () => {
  it('comes from VITE_API_URL without a trailing slash', () => expect(api.base).toBe('https://api.test.example'))
  it('apiUrl drops empty, null and undefined params and encodes the rest', () => {
    const u = new URL(apiUrl('/api/reports/conversations.csv', { language: 'ta', brand: '', state: null, source: undefined, q: 'a b' }))
    expect(u.origin + u.pathname).toBe('https://api.test.example/api/reports/conversations.csv')
    expect([...u.searchParams.keys()].sort()).toEqual(['language', 'q'])
    expect(u.searchParams.get('q')).toBe('a b')
  })
})

describe('ops token', () => {
  it('is stored, read and cleared', () => {
    opsToken.set('t-123'); expect(opsToken.get()).toBe('t-123')
    opsToken.set(''); expect(opsToken.get()).toBe(''); expect(localStorage.length).toBe(0)
  })
  it('is sent as X-Ops-Token only when set', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ items: [] })))
    await api.get('/api/conversations')
    expect((fetchMock.mock.calls[0][1] as RequestInit).headers).not.toHaveProperty('X-Ops-Token')
    opsToken.set('desk-secret')
    await api.get('/api/conversations')
    expect((fetchMock.mock.calls[1][1] as RequestInit).headers).toMatchObject({ 'X-Ops-Token': 'desk-secret' })
  })
})

describe('requests', () => {
  it('GET puts params in the query string and sends no body', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ total: 1 })))
    const data = await api.get<{ total: number }>('/api/shipments', { page: 2, reason: '' })
    expect(data.total).toBe(1)
    const [url, init] = fetchMock.mock.calls[0] as [URL, RequestInit]
    expect(String(url)).toBe('https://api.test.example/api/shipments?page=2')
    expect(init.method).toBe('GET'); expect(init.body).toBeUndefined()
  })
  it('POST sends JSON (an empty object when no body is given)', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ ok: true })))
    await api.post('/api/conversations/x/takeover')
    await api.post('/api/conversations/x/operator-message', { text: 'hi' })
    const [, a] = fetchMock.mock.calls[0] as [URL, RequestInit]; const [, b] = fetchMock.mock.calls[1] as [URL, RequestInit]
    expect(a.body).toBe('{}'); expect(b.body).toBe('{"text":"hi"}')
    expect(b.headers).toMatchObject({ 'Content-Type': 'application/json' })
  })
  it('PUT sends the body', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ id: 1 })))
    await api.put('/api/brands/1', { tone: 'formal' })
    const [, init] = fetchMock.mock.calls[0] as [URL, RequestInit]
    expect(init.method).toBe('PUT'); expect(init.body).toBe('{"tone":"formal"}')
  })
  it('an empty 2xx body resolves to null', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(new Response(null, { status: 204 })))
    await expect(api.post('/api/x')).resolves.toBeNull()
  })
})

describe('errors', () => {
  it('uses the server detail message and keeps the status', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ detail: 'Message blocked: it promises a refund, discount or free delivery' }, 422)))
    const e = await rejection(api.post('/api/conversations/x/operator-message', { text: 'refund' }))
    expect(e).toBeInstanceOf(ApiError)
    expect(e.status).toBe(422)
    expect(e.message).toMatch(/promises a refund/)
  })
  it('falls back to a generic message for validation-error lists', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ detail: [{ loc: ['body', 'text'], msg: 'Field required' }] }, 422)))
    const e = await rejection(api.post('/api/x', {}))
    expect(e.message).toBe('Request failed (422)')
  })
  it('401 is surfaced as an ApiError (desk must unlock)', async () => {
    fetchMock.mockImplementation(() => Promise.resolve(ok({ detail: 'Ops token required' }, 401)))
    await expect(api.post('/api/sync')).rejects.toMatchObject({ status: 401, message: 'Ops token required' })
  })
  it('a network failure becomes status 0 with a clear message', async () => {
    fetchMock.mockRejectedValue(new TypeError('Failed to fetch'))
    await expect(api.get('/api/health')).rejects.toMatchObject({ status: 0, message: 'Cannot reach the backend. Is it running?' })
  })
})
