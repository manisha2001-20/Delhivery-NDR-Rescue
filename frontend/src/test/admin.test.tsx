import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Brands from '@/pages/Brands'
import Logs from '@/pages/Logs'
import SettingsPage from '@/pages/Settings'
import { healthRows } from '@/lib/health'
import { mockApi, renderAt, resetToasts, respond } from './harness'
import { brand, health } from './fixtures'
import type { ApiLogRow } from '@/types'

beforeEach(() => localStorage.clear())
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })

const config = {
  llm_enabled: false, llm_model: null, tms_base_url: 'https://tms.example', tms_configured: true, rate_limit_per_minute: 30, max_retries: 3,
  reminder_after_minutes: 120, handoff_after_reminder_minutes: 120, auto_contact_new_ndrs: false, sync_interval_seconds: 600,
  opt_out_scope: 'phone', ops_contact: 'ndr-desk@example.in', languages: ['en', 'hi', 'hinglish', 'ta'], states: [],
  supported_actions: ['reattempt', 'address_update', 'prepaid', 'rto'], voice_provider: 'simulated', whatsapp_configured: false, pilot_phone_set: false,
}
const desk = () => localStorage.setItem('ndr-ops-token', 'desk-token')
const page = (el: React.ReactNode, path = '/x') => renderAt(path, [{ path: '/x', element: el }, { path: '/conversations/:id', element: <div>conversation page</div> }])

describe('Brand settings', () => {
  const routes = (extra = {}) => ({ 'GET /api/brands': [brand(), brand({ id: 2, name: 'Bewakoof', tone: 'formal', supported_languages: ['en'] })], 'GET /api/config': config, ...extra })

  it('read-only without the token: save disabled and the reason given', async () => {
    mockApi(routes())
    page(<Brands />)
    expect(await screen.findByText('Read-only: enter the ops token in Settings to edit')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Save/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('edits are sent exactly as chosen', async () => {
    desk()
    const api = mockApi(routes({ 'PUT /api/brands/2': (r: { body: unknown }) => ({ ...brand({ id: 2, name: 'Bewakoof' }), ...(r.body as object) }) }))
    page(<Brands />)
    fireEvent.click(await screen.findByRole('button', { name: /Bewakoof/ }))
    const card = screen.getByRole('heading', { name: 'Bewakoof' }).closest('section')!
    fireEvent.click(within(card).getByLabelText('friendly'))
    fireEvent.click(within(card).getByLabelText('Tamil'))
    fireEvent.click(within(card).getByLabelText('Switched to prepaid'))
    fireEvent.click(within(card).getByLabelText(/Call customers who stay silent/))
    fireEvent.change(within(card).getByPlaceholderText('Hi from the team!'), { target: { value: 'Namaste!' } })
    fireEvent.click(within(card).getByRole('button', { name: /Save/ }))
    expect(await screen.findByText('Bewakoof saved')).toBeTruthy()
    expect(api.find('PUT', '/api/brands/2')[0].body).toEqual({
      tone: 'friendly', supported_languages: ['en', 'ta'], allowed_actions: ['reattempt', 'address_update', 'rto'],
      greeting: 'Namaste!', signoff: 'Team Wakefit', voice_calls_enabled: false,
    })
  })

  it('a brand must keep at least one language', async () => {
    desk()
    mockApi(routes())
    page(<Brands />)
    fireEvent.click(await screen.findByRole('button', { name: /Bewakoof/ }))
    fireEvent.click(screen.getByLabelText('English'))
    expect((screen.getByRole('button', { name: /Save/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('a refused promise in the greeting is reported, not saved', async () => {
    desk()
    mockApi(routes({ 'PUT /api/brands/1': respond(422, { detail: 'Brand text may not promise refunds, discounts or free delivery' }) }))
    page(<Brands />)
    fireEvent.change(await screen.findByPlaceholderText('Hi from the team!'), { target: { value: 'Free delivery next time!' } })
    fireEvent.submit(screen.getByPlaceholderText('Hi from the team!').closest('form')!)
    expect(await screen.findByText('Brand text may not promise refunds, discounts or free delivery')).toBeTruthy()
    expect(screen.queryByText('Wakefit saved')).toBeNull()
  })

  it('no brands and API errors', async () => {
    mockApi({ 'GET /api/brands': [], 'GET /api/config': config })
    page(<Brands />)
    expect(await screen.findByText('No brands yet')).toBeTruthy()
    cleanup()
    mockApi({ 'GET /api/brands': respond(500, { detail: 'db down' }), 'GET /api/config': config })
    page(<Brands />)
    expect(await screen.findByText('db down')).toBeTruthy()
  })
})

describe('System logs', () => {
  const log = (over: Partial<ApiLogRow>): ApiLogRow => ({ id: 1, at: '2026-12-22T05:00:00Z', tenant: 'ab12', method: 'GET', path: '/v1/ndr', status: 200, attempt: 1, ms: 40, idempotency_key: null, replayed: false, error: null, ...over })

  it('counts failures (4xx, 5xx, network), retries, replays and the median latency', async () => {
    mockApi({ 'GET /api/logs': [
      log({ id: 1, ms: 10 }), log({ id: 2, status: 500, attempt: 1, ms: 300, error: 'server error' }), log({ id: 3, status: 200, attempt: 2, ms: 50, method: 'POST', idempotency_key: 'k-1', replayed: true }),
      log({ id: 4, status: 429, ms: 5 }), log({ id: 5, status: null, ms: 9000, error: 'timeout' }),
    ], 'GET /api/config': config })
    page(<Logs />)
    await screen.findByText('ERR') // rows loaded
    const kpi = async (l: string) => (await screen.findByText(l)).closest('.rounded-xl') as HTMLElement
    expect(within(await kpi('Calls shown')).getByText('5')).toBeTruthy()
    expect(within(await kpi('Failed or rejected')).getByText('3')).toBeTruthy()
    expect(within(await kpi('Retries')).getByText('1')).toBeTruthy()
    expect(screen.getByText('1 idempotent replays')).toBeTruthy()
    expect(within(await kpi('Median latency')).getByText('50 ms')).toBeTruthy()
    expect(screen.getByText('ERR')).toBeTruthy()
    expect(screen.getByText('k-1')).toBeTruthy()
    expect(screen.getByText('limit 30 req/min per key')).toBeTruthy()
  })

  it('"errors only" asks the server for errors', async () => {
    const api = mockApi({ 'GET /api/logs': [], 'GET /api/config': config })
    page(<Logs />)
    expect(await screen.findByText('No API calls yet')).toBeTruthy()
    fireEvent.click(screen.getByLabelText('Errors only'))
    await waitFor(() => expect(api.find('GET', '/api/logs').at(-1)!.params.get('errors_only')).toBe('true'))
  })
})

describe('Settings: desk access', () => {
  const routes = (extra = {}) => ({ 'GET /api/config': config, 'GET /api/health': health(), 'GET /api/sync/status': { running: false, last_started: null, last_finished: null, last_result: { seen: 120, new_ndrs: 3 }, last_error: null }, ...extra })

  it('a wrong token is refused, not stored, and desk actions stay off', async () => {
    mockApi(routes({ 'POST /api/auth/check': respond(401, { detail: 'Invalid ops token' }) }))
    page(<SettingsPage />)
    fireEvent.change(screen.getByLabelText('Ops token'), { target: { value: 'wrong' } })
    fireEvent.click(screen.getByRole('button', { name: 'Unlock' }))
    expect(await screen.findByText('Invalid ops token')).toBeTruthy()
    expect(localStorage.getItem('ndr-ops-token')).toBeNull()
    expect((screen.getByRole('button', { name: /Sync now/ }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: /Create NDR/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('after too many wrong tokens the lockout (429) is shown and nothing is stored', async () => {
    mockApi(routes({ 'POST /api/auth/check': respond(429, { detail: 'Too many wrong ops tokens; try again in a few minutes' }) }))
    page(<SettingsPage />)
    fireEvent.change(screen.getByLabelText('Ops token'), { target: { value: 'maybe-right' } })
    fireEvent.click(screen.getByRole('button', { name: 'Unlock' }))
    expect(await screen.findByText('Too many wrong ops tokens; try again in a few minutes')).toBeTruthy()
    expect(localStorage.getItem('ndr-ops-token')).toBeNull()
  })

  it('a valid token (trimmed) unlocks; Lock clears it', async () => {
    const api = mockApi(routes({ 'POST /api/auth/check': { ok: true } }))
    page(<SettingsPage />)
    fireEvent.change(screen.getByLabelText('Ops token'), { target: { value: '  good-token ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Unlock' }))
    expect(await screen.findByText('Desk actions enabled in this browser')).toBeTruthy()
    expect(api.find('POST', '/api/auth/check')[0].headers['X-Ops-Token']).toBe('good-token')
    expect(localStorage.getItem('ndr-ops-token')).toBe('good-token')
    fireEvent.click(screen.getByRole('button', { name: 'Lock' }))
    expect(localStorage.getItem('ndr-ops-token')).toBeNull()
    expect(screen.queryByText('Desk actions enabled in this browser')).toBeNull()
  })

  it('sync now: started, or the server says why not', async () => {
    desk()
    let started = true
    mockApi(routes({ 'POST /api/sync': () => (started ? { started: true } : { started: false, reason: 'sync already running' }) }))
    page(<SettingsPage />)
    expect(await screen.findByText('seen: 120 · new_ndrs: 3')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Sync now/ }))
    expect(await screen.findByText('Sync started')).toBeTruthy()
    started = false
    fireEvent.click(screen.getByRole('button', { name: /Sync now/ }))
    expect(await screen.findByText('sync already running')).toBeTruthy()
  })

  it('sync now says before and after the click whether customers are contacted, and asks for nothing itself', async () => {
    desk()
    const api = mockApi(routes({ 'POST /api/sync': { started: true } }))
    const { unmount } = page(<SettingsPage />)
    expect(await screen.findByText(/Automatic contact is off: nobody is contacted\./)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: /Sync now/ }))
    expect(await screen.findByText('It imports only: nobody is contacted.')).toBeTruthy()
    expect(api.find('POST', '/api/sync')[0].params.has('contact_new')).toBe(false)
    unmount()
    mockApi(routes({ 'GET /api/config': { ...config, auto_contact_new_ndrs: true } }))
    page(<SettingsPage />)
    expect(await screen.findByText(/Automatic contact is on: every NDR without a conversation is contacted once\./)).toBeTruthy()
  })

  it('the sandbox simulator creates an NDR with the chosen reason and language and opens it', async () => {
    desk()
    const api = mockApi(routes({ 'POST /api/sandbox/ndr': { awb: 'SBX1', conversation_id: 'c7' } }))
    page(<SettingsPage />)
    const form = (await screen.findByRole('button', { name: /Create NDR/ })).closest('form')!
    fireEvent.change(within(form).getByLabelText('Reason'), { target: { value: 'COD_NOT_READY' } })
    fireEvent.change(within(form).getByLabelText('Language'), { target: { value: 'ta' } })
    fireEvent.submit(form)
    expect(await screen.findByText('conversation page')).toBeTruthy()
    expect(api.find('POST', '/api/sandbox/ndr')[0].body).toEqual({ reason_code: 'COD_NOT_READY', language: 'ta', customer_name: 'Demo Customer', channel: 'web' })
  })

  it('WhatsApp to the pilot phone is only offered when WhatsApp and the pilot phone are configured', async () => {
    mockApi(routes())
    page(<SettingsPage />)
    const opt = await screen.findByRole('option', { name: 'WhatsApp to my pilot phone' }) as HTMLOptionElement
    await waitFor(() => expect(opt.disabled).toBe(true))
    expect(screen.getByText(/Customers' numbers are never used for tests/)).toBeTruthy()
    cleanup()
    mockApi(routes({ 'GET /api/config': { ...config, whatsapp_configured: true, pilot_phone_set: true } }))
    page(<SettingsPage />)
    await waitFor(() => expect((screen.getByRole('option', { name: 'WhatsApp to my pilot phone' }) as HTMLOptionElement).disabled).toBe(false))
  })

  it('runtime configuration never calls simulated voice real, and the health panel renders', async () => {
    mockApi(routes())
    page(<SettingsPage />)
    expect(await screen.findByText('Simulated: call requests recorded, nothing dialled')).toBeTruthy()
    expect(screen.getByText('Off (ANTHROPIC_API_KEY not set)')).toBeTruthy()
    expect(await screen.findByText('simulated (nothing dialled)')).toBeTruthy()
    expect(screen.getByText('2 h 1 min')).toBeTruthy()
  })
})

describe('health rows (what the System health panel claims)', () => {
  const by = (h: ReturnType<typeof health>) => Object.fromEntries(healthRows(h).map((r) => [r.name, r]))

  it('nothing configured: integrations off, never "ok"', () => {
    const r = by(health())
    expect(r['Claude fallback'].state).toBe('off')
    expect(r.WhatsApp.state).toBe('off')
    expect(r.Voice).toEqual({ name: 'Voice', state: 'ok', text: 'simulated (nothing dialled)' })
    expect(r.Database.text).toBe('postgresql · migration 0002 · 3 ms')
  })

  it('a rejected Claude key or missing credits is a problem with the reason', () => {
    const r = by(health({ llm: { enabled: false, model: null, circuit: 'closed', disabled_reason: 'insufficient_credits', last_error: 'BadRequestError', config_problems: [] } }))
    expect(r['Claude fallback']).toMatchObject({ state: 'bad', text: 'off: no Anthropic credits: retried hourly' })
    const k = by(health({ llm: { enabled: false, model: null, circuit: 'closed', disabled_reason: 'api_key_rejected' } }))
    expect(k['Claude fallback'].text).toContain('API key rejected')
    const p = by(health({ llm: { enabled: false, model: null, circuit: 'closed', config_problems: ['ANTHROPIC_API_KEY is a placeholder'] } }))
    expect(p['Claude fallback']).toMatchObject({ state: 'bad', text: 'off: ANTHROPIC_API_KEY is a placeholder' })
  })

  it('Claude on: model and circuit; an open circuit is a problem', () => {
    expect(by(health({ llm: { enabled: true, model: 'claude-opus-5-6', circuit: 'closed' } }))['Claude fallback']).toMatchObject({ state: 'ok', text: 'claude-opus-5-6 · circuit closed' })
    expect(by(health({ llm: { enabled: true, model: 'claude-opus-5-6', circuit: 'open', last_error: 'APITimeoutError' } }))['Claude fallback'])
      .toMatchObject({ state: 'bad', text: 'claude-opus-5-6 · circuit open · last error APITimeoutError' })
  })

  it('Twilio is only "ok" when real calls can be placed', () => {
    expect(by(health({ voice: { provider: 'twilio', live: false, config_problems: ['TWILIO_AUTH_TOKEN is not set'] } })).Voice)
      .toEqual({ name: 'Voice', state: 'bad', text: 'Twilio not usable: TWILIO_AUTH_TOKEN is not set' })
    expect(by(health({ voice: { provider: 'twilio', live: false } })).Voice.state).toBe('bad') // an older API without config_problems
    expect(by(health({ voice: { provider: 'twilio', live: true, config_problems: [] } })).Voice).toMatchObject({ state: 'ok', text: 'Twilio: real calls can be placed' })
    expect(by(health({ voice: { provider: 'none', live: false } })).Voice.state).toBe('off')
  })

  it('WhatsApp problems and an unreachable database or failing sync are problems', () => {
    expect(by(health({ whatsapp: { configured: false, allowlist_size: 0, config_problems: ['WHATSAPP_APP_SECRET is not set'] } })).WhatsApp)
      .toMatchObject({ state: 'bad', text: 'not usable: WHATSAPP_APP_SECRET is not set' })
    expect(by(health({ whatsapp: { configured: true, allowlist_size: 2 } })).WhatsApp).toMatchObject({ state: 'ok', text: 'configured · 2 allowlisted numbers' })
    expect(by(health({ database: { ok: false, error: 'OperationalError' } })).Database).toMatchObject({ state: 'bad', text: 'unreachable (OperationalError)' })
    expect(by(health({ jobs: { enabled: true, running: false, last_finished: null, last_error: 'TMS 500' } }))['Background jobs']).toMatchObject({ state: 'bad', text: 'last sync failed: TMS 500' })
    expect(by(health({ jobs: { enabled: false, running: false, last_finished: null, last_error: null } }))['Background jobs'].state).toBe('off')
    expect(by(health({ tms: { configured: false, base_url: '', rate_limit_per_minute: 30 } }))['TMS sandbox']).toMatchObject({ state: 'bad', text: 'TMS_API_KEY missing' })
  })
})
