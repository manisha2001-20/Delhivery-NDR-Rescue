import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Chat from '@/pages/Chat'
import { mockApi, renderAt, resetToasts, respond } from './harness'
import { row } from './fixtures'

const plan = (over: Record<string, unknown> = {}) => ({
  status: 'AWAITING_CONTACT', eligible: true, blocked_reason: null, next_action: 'contact_customer', simulation: { allowed: true, reason: null }, conversation: null, ...over,
})
const ship = (workflow = plan()) => ({
  awb: 'AWB1001', brand: 'Wakefit', status: 'NDR', workflow,
  ndr_events: [{ ndr_id: 'NDR-1', reason_code: 'COD_NOT_READY', courier_remark: 'No cash at door', attempt_no: 1, attempted_at: '2026-12-22T05:00:00Z', origin: 'dataset' }],
})
const msg = (id: number, direction: string, text: string, decision?: unknown) => ({ id, direction, sender: direction === 'inbound' ? 'customer' : 'ai', text, language: 'en', intent: null, decision, created_at: '2026-12-22T05:10:00Z' })
const conv = (over: Record<string, unknown> = {}) => ({
  id: 'c1', state: 'WAITING_FOR_CUSTOMER', mode: 'ai', language: 'en', source: 'simulator', scope: 'simulation', outcome: null, pending_action: null, actions: [],
  shipment: { awb: 'AWB1001', opted_out: false }, messages: [msg(1, 'outbound', 'When should we try again?')], timeline: [], ...over,
})
const opened = plan({ status: 'AWAITING_RESPONSE', eligible: false, conversation: { id: 'c1', scope: 'simulation' } })
const show = (at = '/chat?awb=AWB1001') => renderAt(at, [{ path: '/chat', element: <Chat /> }])
const picker = { total: 2022, page: 1, page_size: 8, items: [row({ workflow: 'AWAITING_CONTACT' })] }
const examples = () => screen.findByRole('group', { name: 'Example answers' })

beforeEach(() => localStorage.clear())
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })

describe('Customer chat', () => {
  it('says that it is a simulation and offers every eligible NDR', async () => {
    const api = mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship() })
    show('/chat')
    expect(await screen.findByText('2,022 eligible · 1/253')).toBeTruthy()
    expect(screen.getByRole('note').textContent).toContain('Nobody is messaged or called')
    const p = api.find('GET', '/api/shipments')[0].params
    expect([p.get('workflow'), p.get('scope')]).toEqual(['AWAITING_CONTACT', 'operational'])
    fireEvent.click(screen.getByRole('button', { name: /AWB1001/ }))
    expect((await screen.findByRole('button', { name: 'Open the chat' }) as HTMLButtonElement).disabled).toBe(true) // no token
    expect(screen.getByText(/NDR-1 · COD not ready · attempt 1/)).toBeTruthy()
  })

  it('opens the simulation, never the real conversation', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    let started = false
    const api = mockApi({
      'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': () => ship(started ? opened : plan()), 'GET /api/conversations/c1': conv(),
      'POST /api/shipments/AWB1001/simulation': () => { started = true; return { conversation_id: 'c1', created: true } },
    })
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Open the chat' }))
    expect(await screen.findByText('When should we try again?')).toBeTruthy()
    expect(api.calls.some((c) => c.path.endsWith('/conversation'))).toBe(false)
  })

  it('has examples in four languages, and asks for the slot, the address or a yes when it is their turn', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    let state = 'WAITING_FOR_CUSTOMER'
    const api = mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(opened), 'GET /api/conversations/c1': () => conv({ state }),
      'POST /api/conversations/c1/simulate/customer': () => { state = 'COLLECTING_SLOT'; return {} } })
    show()
    const langs = await screen.findByRole('group', { name: 'Language of the examples' })
    for (const [name, text] of [['Hindi', 'मैं कल उपलब्ध हूँ'], ['Tamil', 'நான் நாளை இருப்பேன்'], ['Hinglish', 'Main kal available hoon'], ['English', 'I am available tomorrow']]) {
      fireEvent.click(within(langs).getByRole('button', { name }))
      expect(within(await examples()).getByRole('button', { name: text })).toBeTruthy()
    }
    fireEvent.click(screen.getByRole('button', { name: 'I am available tomorrow' }))
    expect(await screen.findByRole('button', { name: 'evening' })).toBeTruthy()
    expect(api.find('POST', '/api/conversations/c1/simulate/customer')[0].body).toEqual({ text: 'I am available tomorrow' })
  })

  it('shows a proposal as a proposal: nothing is written yet', async () => {
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(opened),
      'GET /api/conversations/c1': conv({ state: 'AWAITING_CONFIRMATION', pending_action: { type: 'reattempt', date: '2026-12-26', slot: 'evening' } }) })
    show()
    expect(await screen.findByText(/Proposed: Re-attempt booked, 2026-12-26 evening. Waits for a clear yes; nothing is written yet/)).toBeTruthy()
    expect(screen.getByText('None. Nothing is written before the customer agrees.')).toBeTruthy()
  })

  it.each([['succeeded', 'confirmed', null], ['pending', 'not confirmed yet', '503: TMS unavailable'], ['failed', 'refused', 'NOT_SERVICEABLE']])('shows the real result of a write: %s', async (status, text, error) => {
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(opened),
      'GET /api/conversations/c1': conv({ state: 'RESOLVED', actions: [{ id: 1, type: 'reattempt', status, http_status: 200, attempts: 2, error }] }) })
    show()
    expect(await screen.findByText(`Re-attempt booked: ${text}`)).toBeTruthy()
    if (error) expect(screen.getByText(new RegExp(error))).toBeTruthy()
    else expect(screen.getByText(/The TMS shows the change/)).toBeTruthy()
  })

  it('after STOP there is nothing left to send', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(opened), 'GET /api/conversations/c1': conv({ state: 'OPTED_OUT' }) })
    show()
    expect(await screen.findByText('The customer opted out. Nothing more is sent.')).toBeTruthy()
    expect(screen.queryByLabelText('Message as the customer')).toBeNull()
  })

  it('does not claim a first message to a customer who had opted out before', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(opened), 'GET /api/conversations/c1': conv({ state: 'OPTED_OUT', messages: [] }) })
    show()
    expect(await screen.findByText('Sent nothing.')).toBeTruthy()
    expect(screen.queryByText(/Sent the first message/)).toBeNull()
  })

  it("a customer's real conversation is not opened here", async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(plan({ conversation: { id: 'c1', scope: 'operational' }, simulation: { allowed: false, reason: 'x' } })), 'GET /api/conversations/c1': conv({ scope: 'operational' }) })
    show()
    expect(await screen.findByText('This shipment has a conversation that is not a simulation')).toBeTruthy()
    expect(screen.queryByLabelText('Message as the customer')).toBeNull()
  })

  it('a refusal by the server is shown', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments': picker, 'GET /api/shipments/AWB1001': ship(), 'POST /api/shipments/AWB1001/simulation': respond(409, { detail: 'The TMS has closed this NDR' }) })
    show()
    fireEvent.click(await screen.findByRole('button', { name: 'Open the chat' }))
    await waitFor(() => expect(screen.getByText('The TMS has closed this NDR')).toBeTruthy())
  })
})
