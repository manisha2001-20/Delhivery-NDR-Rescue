import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor } from '@testing-library/react'
import App from '@/App'
import { api, can, session, type Permission } from '@/lib/api'
import { mockApi, renderAt, resetToasts, respond, type Req } from './harness'
import { brand } from './fixtures'

const RIGHTS: Record<string, Permission[]> = { viewer: ['read'], agent: ['read', 'pii', 'desk'], supervisor: ['read', 'pii', 'desk', 'supervise'], admin: ['read', 'pii', 'desk', 'supervise', 'admin'] }
const soon = (min: number) => new Date(Date.now() + min * 60_000).toISOString()
const reply = (role = 'agent', extra = {}, token = 'tok-1') => ({ token, expires_at: soon(60), ends_at: soon(720), staff: { username: 'asha', name: 'Asha V', role, permissions: RIGHTS[role], must_change_password: false, ...extra } })
const health = { status: 'ok', tms_configured: true, llm_enabled: false, version: '1', checks: { database: { ok: true, dialect: 'sqlite', latency_ms: 1 } } }
const config = (extra = {}) => ({ languages: ['en'], supported_actions: ['reattempt'], rate_limit_per_minute: 30, public_view: 'demo', shared_token: true, ...extra })
const routes = (extra = {}) => ({ 'GET /api/health': health, 'GET /api/config': config(), 'GET /api/brands': [brand()], 'GET /api/sync/status': (r: Req) => (r.headers.Authorization ? { running: false, last_finished: null, last_result: null, last_error: null } : respond(401, { detail: 'Sign in to see this' })), 'POST /api/auth/logout': { closed: 1 }, ...extra })
const open = (path: string) => renderAt(path, [{ path: '/*', element: <App /> }])
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } })

beforeEach(() => localStorage.clear())
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals(); localStorage.clear() })

describe('signing in', () => {
  it('uses the session for later requests, and forgets the shared token', async () => {
    localStorage.setItem('ndr-ops-token', 'shared')
    const m = mockApi(routes({ 'POST /api/auth/login': reply('supervisor') }))
    open('/settings')
    await screen.findByLabelText('Username')
    type('Username', ' asha '); type('Password', 'a-long-password')
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText(/Signed in as/, { selector: 'span' })).toBeTruthy()
    expect(m.find('POST', '/api/auth/login')[0].body).toEqual({ username: 'asha', password: 'a-long-password' })
    expect(localStorage.getItem('ndr-ops-token')).toBeNull()
    await api.get('/api/brands')
    const sent = m.find('GET', '/api/brands').at(-1)!.headers
    expect(sent.Authorization).toBe('Bearer tok-1'); expect(sent).not.toHaveProperty('X-Ops-Token')
  })

  it('a refusal stores nothing and clears the password', async () => {
    mockApi(routes({ 'POST /api/auth/login': respond(401, { detail: 'Wrong username or password, or the account is locked for a while' }) }))
    open('/settings')
    await screen.findByLabelText('Username')
    type('Username', 'asha'); type('Password', 'nope')
    fireEvent.click(screen.getByRole('button', { name: 'Sign in' }))
    expect(await screen.findByText(/Wrong username or password/)).toBeTruthy()
    expect(session.get()).toBeNull(); expect((screen.getByLabelText('Password') as HTMLInputElement).value).toBe('')
  })

  it('a temporary password must be replaced before anything else is shown', async () => {
    session.set(reply('agent', { must_change_password: true }))
    const m = mockApi(routes({ 'POST /api/auth/password': { ok: true } }))
    open('/brands')
    expect(await screen.findByText('Choose your own password')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Brand Settings' })).toBeNull(); expect(can('desk')).toBe(false)
    type('Current password', 'temp'); type('New password', 'blue-Kettle-93'); type('New password again', 'other')
    expect(screen.getByRole('alert').textContent).toMatch(/differ/)
    type('New password again', 'blue-Kettle-93')
    fireEvent.click(screen.getByRole('button', { name: 'Save password' }))
    expect(await screen.findByRole('heading', { name: 'Brand Settings' })).toBeTruthy()
    expect(m.find('POST', '/api/auth/password')[0].body).toEqual({ current: 'temp', new: 'blue-Kettle-93' })
  })

  it('signing out tells the server and removes the session', async () => {
    session.set(reply())
    const m = mockApi(routes())
    open('/settings')
    fireEvent.click(await screen.findByRole('button', { name: 'Sign out' }))
    await waitFor(() => expect(session.get()).toBeNull())
    expect(m.find('POST', '/api/auth/logout')[0].headers.Authorization).toBe('Bearer tok-1')
    expect(await screen.findByLabelText('Username')).toBeTruthy()
  })
})

describe('sessions', () => {
  it('a session the server has ended is dropped', async () => {
    session.set(reply()); mockApi({ 'GET /api/x': respond(401, { detail: 'Session ended: sign in again' }) })
    await expect(api.get('/api/x')).rejects.toMatchObject({ status: 401 })
    expect(session.get()).toBeNull()
  })
  it('an expired one is not used', () => {
    session.set({ ...reply(), expires_at: soon(-1) })
    expect(session.get()).toBeNull(); expect(can('read')).toBe(false)
  })
  it('is renewed half-way, once', async () => {
    session.set(reply()); const s = JSON.parse(localStorage.getItem('ndr-session')!)
    localStorage.setItem('ndr-session', JSON.stringify({ ...s, since: Date.now() - 40 * 60_000, expires_at: soon(20) }))
    const m = mockApi({ 'GET /api/x': {}, 'POST /api/auth/refresh': reply('agent', {}, 'tok-2') })
    await Promise.all([api.get('/api/x'), api.get('/api/x')])
    await waitFor(() => expect(session.get()?.token).toBe('tok-2'))
    expect(m.find('POST', '/api/auth/refresh')).toHaveLength(1)
  })
  it('a fresh one is left alone', async () => {
    session.set(reply()); const m = mockApi({ 'GET /api/x': {} })
    await api.get('/api/x')
    expect(m.find('POST', '/api/auth/refresh')).toHaveLength(0)
  })
})

describe('what is offered', () => {
  it('rights follow the role; the shared token has a supervisor\'s', () => {
    for (const [role, rights] of Object.entries(RIGHTS)) { session.set(reply(role)); for (const p of RIGHTS.admin) expect(can(p), `${role} ${p}`).toBe(rights.includes(p)) }
    session.set(null); expect(can('read')).toBe(false)
    localStorage.setItem('ndr-ops-token', 't'); expect(can('supervise')).toBe(true); expect(can('admin')).toBe(false)
  })
  it('a visitor is told that this is the public demo view', async () => {
    mockApi(routes()); open('/brands')
    expect(await screen.findByText('Public demo view.')).toBeTruthy()
    expect(screen.queryByRole('link', { name: 'Team & Audit' })).toBeNull()
  })
  it('system logs and the audit log are offered to a supervisor, not to an agent or a visitor', async () => {
    for (const [role, shown] of [['', false], ['viewer', false], ['agent', false], ['supervisor', true], ['admin', true]] as const) {
      session.set(role ? reply(role) : null); mockApi(routes()); open('/brands')
      await screen.findAllByRole('link', { name: 'Brand Settings' })
      for (const name of ['System Logs', 'Team & Audit']) expect(!!screen.queryByRole('link', { name }), `${role} ${name}`).toBe(shown)
      cleanup()
    }
  })
  it('a closed console shows only the sign-in', async () => {
    mockApi(routes({ 'GET /api/config': config({ public_view: 'off', shared_token: false }), 'GET /api/brands': respond(401, { detail: 'Sign in to see this' }) })); open('/brands')
    expect(await screen.findByLabelText('Username')).toBeTruthy()
    expect(screen.queryByRole('heading', { name: 'Brand Settings' })).toBeNull()
  })
  it('the shared token field is gone once it is switched off', async () => {
    mockApi(routes({ 'GET /api/config': config({ shared_token: false }) })); open('/settings')
    await screen.findByText('Public demo view.')
    await waitFor(() => expect(screen.queryByLabelText('Ops token')).toBeNull())
  })
})

describe('team page', () => {
  const staff = { items: [{ id: 4, username: 'ravi', name: 'Ravi K', role: 'agent', active: true, locked: false, must_change_password: false }], shared_token_active: true }
  const audit = { items: [{ id: 1, at: soon(-5), actor: 'ravi', role: 'agent', action: 'desk write', target: 'c1', result: 'denied', detail: 'rto' }], more: false }
  it('an administrator adds an account and sees its temporary password once', async () => {
    session.set(reply('admin'))
    const m = mockApi(routes({ 'GET /api/staff': staff, 'GET /api/audit': audit, 'POST /api/staff': { id: 5, username: 'meena', temporary_password: 'ab12cd-ef34ab-cd56ef' }, 'PUT /api/staff/4': {} }))
    open('/team')
    expect(await screen.findByText('Ravi K')).toBeTruthy(); expect(await screen.findByText('denied')).toBeTruthy()
    type('New username', 'meena'); type('Role', 'supervisor')
    fireEvent.click(screen.getByRole('button', { name: /Add account/ }))
    expect(await screen.findByText('ab12cd-ef34ab-cd56ef')).toBeTruthy()
    expect(m.find('POST', '/api/staff')[0].body).toMatchObject({ username: 'meena', role: 'supervisor' })
    fireEvent.click(screen.getByRole('button', { name: 'Hide' })); expect(screen.queryByText('ab12cd-ef34ab-cd56ef')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Close account' }))
    await waitFor(() => expect(m.find('PUT', '/api/staff/4')[0].body).toEqual({ active: false }))
  })
  it('the first administrator\'s temporary password stays visible after the shared token has lost the list', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    let made = false
    mockApi(routes({ 'GET /api/staff': () => (made ? respond(403, { detail: 'no' }) : { items: [], shared_token_active: true }), 'GET /api/audit': audit, 'POST /api/staff': () => { made = true; return { id: 1, username: 'asha', temporary_password: 'ab12cd-ef34ab-cd56ef' } } }))
    open('/team')
    await screen.findByText('No accounts yet'); type('New username', 'asha')
    fireEvent.click(screen.getByRole('button', { name: /Add account/ }))
    await screen.findByText('ab12cd-ef34ab-cd56ef')
    await new Promise((r) => setTimeout(r, 50))
    expect(screen.getByText('ab12cd-ef34ab-cd56ef')).toBeTruthy()
  })
  it('a supervisor sees the log without the accounts; an agent sees neither', async () => {
    session.set(reply('supervisor')); const m = mockApi(routes({ 'GET /api/audit': audit })); open('/team')
    expect(await screen.findByText('desk write')).toBeTruthy(); expect(screen.queryByText('Accounts')).toBeNull(); expect(m.find('GET', '/api/staff')).toHaveLength(0)
    cleanup(); session.set(reply('agent')); open('/team')
    expect(await screen.findByText('For supervisors and administrators')).toBeTruthy()
  })
})
