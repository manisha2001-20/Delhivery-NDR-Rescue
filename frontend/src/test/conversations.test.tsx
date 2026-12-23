import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Conversations from '@/pages/Conversations'
import { mockApi, renderAt, resetToasts, respond, type Reply, type Req } from './harness'
import { conversation, summary, tl } from './fixtures'
import type { ConversationDetail } from '@/types'

beforeAll(() => { Element.prototype.scrollIntoView = vi.fn() })
beforeEach(() => localStorage.clear())
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })

const paged = (items: unknown[]) => ({ total: items.length, page: 1, page_size: 100, items })
const cfg = (voice = 'simulated') => ({ voice_provider: voice })
const open = (path: string) => renderAt(path, [
  { path: '/conversations', element: <Conversations /> },
  { path: '/conversations/:id', element: <Conversations /> },
  { path: '/shipments/:awb', element: <div>shipment page</div> },
])
const loc = () => screen.getByTestId('location').textContent
const desk = () => localStorage.setItem('ndr-ops-token', 'desk-token')
const routes = (c: ConversationDetail, extra: Record<string, Reply> = {}) => ({
  'GET /api/conversations': paged([summary()]), 'GET /api/conversations/c1': c, 'GET /api/config': cfg(), ...extra,
})

describe('conversation list', () => {
  it('shows who said the last word, the WhatsApp channel and why a conversation was escalated', async () => {
    mockApi({ 'GET /api/conversations': paged([
      summary(),
      summary({ id: 'c2', awb: 'AWB2', last_message: 'Checking for you', last_message_from: 'human', mode: 'human', channel: 'whatsapp', status_group: 'escalated', handoff_reason: 'NO_REPLY', state: 'HUMAN_HANDOFF' }),
      summary({ id: 'c3', awb: 'AWB3', last_message: 'Hello', last_message_from: 'ai', customer: '' }),
    ]) })
    open('/conversations')
    expect(await screen.findByText('Kal shaam ko bhej do')).toBeTruthy()
    expect(screen.getByText('Desk: Checking for you')).toBeTruthy()
    expect(screen.getByText('AI: Hello')).toBeTruthy()
    const escalated = screen.getByText('Desk: Checking for you').closest('button')!
    expect(within(escalated).getByText('WhatsApp')).toBeTruthy()
    expect(within(escalated).getByText('No reply')).toBeTruthy()
    expect(screen.getByText('AWB3')).toBeTruthy() // no customer name: the AWB is shown instead
    expect(screen.getByText('Select a conversation')).toBeTruthy()
  })

  it('status tabs, channel and state filters reach the API; the old attention flag is dropped', async () => {
    const api = mockApi({ 'GET /api/conversations': paged([summary()]) })
    open('/conversations?attention=1')
    await screen.findByText('Kal shaam ko bhej do')
    expect(screen.getByRole('tab', { name: 'Escalated' }).getAttribute('aria-selected')).toBe('true')
    expect(api.find('GET', '/api/conversations')[0].params.get('group')).toBe('escalated')
    fireEvent.click(screen.getByRole('tab', { name: 'Resolved' }))
    await waitFor(() => expect(loc()).toBe('/conversations?group=resolved'))
    fireEvent.change(screen.getByLabelText('Channel'), { target: { value: 'whatsapp' } })
    fireEvent.change(screen.getByLabelText('State'), { target: { value: 'OPTED_OUT' } })
    fireEvent.change(screen.getByLabelText('Search by AWB'), { target: { value: 'AWB9' } })
    await waitFor(() => {
      const p = api.find('GET', '/api/conversations').at(-1)!.params
      expect([p.get('group'), p.get('channel'), p.get('state'), p.get('search')]).toEqual(['resolved', 'whatsapp', 'OPTED_OUT', 'AWB9'])
    })
  })

  it('opening a conversation keeps the filters in the URL', async () => {
    mockApi(routes(conversation()))
    open('/conversations?group=pending')
    fireEvent.click(await screen.findByText('Kal shaam ko bhej do'))
    await waitFor(() => expect(loc()).toBe('/conversations/c1?group=pending'))
  })

  it('empty and failing lists', async () => {
    mockApi({ 'GET /api/conversations': paged([]) })
    open('/conversations')
    expect(await screen.findByText('No conversations')).toBeTruthy()
    cleanup()
    mockApi({ 'GET /api/conversations': respond(500, { detail: 'boom' }) })
    open('/conversations')
    expect(await screen.findByText('boom')).toBeTruthy()
  })
})

describe('thread, read-only', () => {
  it('masked, AI messages labelled, no desk controls, and says how to get access', async () => {
    mockApi(routes(conversation()))
    open('/conversations/c1')
    expect(await screen.findByText('Hi, we could not deliver your Wakefit order.')).toBeTruthy()
    expect(screen.getByText('masked')).toBeTruthy()
    expect(screen.getByText('AI agent')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Take over/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText(/Read-only. Enter the ops token/)).toBeTruthy()
    expect(screen.queryByText(/Simulator: reply as the customer/)).toBeNull()
    expect(screen.queryByRole('button', { name: /Call now/ })).toBeNull()
    expect(screen.getByRole('link', { name: 'AWB1001' }).getAttribute('href')).toBe('/shipments/AWB1001')
  })

  it('a missing conversation shows the error', async () => {
    mockApi({ ...routes(conversation()), 'GET /api/conversations/c1': respond(404, { detail: 'Conversation not found' }) })
    open('/conversations/c1')
    expect(await screen.findByText('Conversation not found')).toBeTruthy()
  })
})

describe('desk workflow (takeover → reply → hand back)', () => {
  it('take over sends the token and confirms', async () => {
    desk()
    const api = mockApi(routes(conversation(), { 'POST /api/conversations/c1/takeover': { id: 'c1', mode: 'human' } }))
    open('/conversations/c1')
    fireEvent.click(await screen.findByRole('button', { name: /Take over/ }))
    expect(await screen.findByText('You now own this conversation; the AI is paused')).toBeTruthy()
    expect(api.find('POST', '/api/conversations/c1/takeover')[0].headers['X-Ops-Token']).toBe('desk-token')
  })

  it('permission denied (token no longer accepted): the server reason is shown and nothing is claimed', async () => {
    desk()
    mockApi(routes(conversation(), { 'POST /api/conversations/c1/takeover': respond(401, { detail: 'Invalid ops token' }) }))
    open('/conversations/c1')
    fireEvent.click(await screen.findByRole('button', { name: /Take over/ }))
    expect(await screen.findByText('Invalid ops token')).toBeTruthy()
    expect(screen.queryByText('You now own this conversation; the AI is paused')).toBeNull()
    expect(screen.queryByRole('button', { name: /Hand back/ })).toBeNull()  // still the AI's conversation
  })

  it('a desk reply is sent and the box cleared; a blocked promise shows the reason and keeps the text', async () => {
    desk()
    const human = conversation({ mode: 'human', state: 'HUMAN_HANDOFF', status_group: 'escalated', handoff_reason: 'DESK_TAKEOVER' })
    const api = mockApi(routes(human, {
      'POST /api/conversations/c1/operator-message': (r: Req) => (r.body as { text: string }).text.includes('refund')
        ? respond(422, { detail: 'Messages may not promise refunds, discounts or free delivery' })
        : { id: 9, text: (r.body as { text: string }).text, delivery_status: null },
    }))
    open('/conversations/c1')
    expect(await screen.findByText(/Escalated to the NDR desk:/)).toBeTruthy()
    expect(screen.getByText(/The AI is paused until you hand it back/)).toBeTruthy()
    const box = screen.getByLabelText('Desk reply') as HTMLInputElement
    const sendBtn = within(box.closest('form')!).getByRole('button', { name: 'Send' }) as HTMLButtonElement
    expect(sendBtn.disabled).toBe(true) // nothing to send
    fireEvent.change(box, { target: { value: 'We will refund you 100%' } })
    fireEvent.click(sendBtn)
    expect(await screen.findByText('Messages may not promise refunds, discounts or free delivery')).toBeTruthy()
    expect(box.value).toBe('We will refund you 100%')
    fireEvent.change(box, { target: { value: 'Your parcel will come tomorrow evening.' } })
    fireEvent.click(sendBtn)
    await waitFor(() => expect(box.value).toBe(''))
    expect(api.find('POST', '/api/conversations/c1/operator-message').map((c) => (c.body as { text: string }).text))
      .toEqual(['We will refund you 100%', 'Your parcel will come tomorrow evening.'])
  })

  it('hand back to the AI', async () => {
    desk()
    mockApi(routes(conversation({ mode: 'human' }), { 'POST /api/conversations/c1/resume': { id: 'c1', mode: 'ai' } }))
    open('/conversations/c1')
    fireEvent.click(await screen.findByRole('button', { name: /Hand back to AI/ }))
    expect(await screen.findByText('Handed back to the AI')).toBeTruthy()
  })

  it('an opted-out customer: no takeover, no simulator, no call, and the thread says so', async () => {
    desk()
    const out = conversation({ state: 'OPTED_OUT', shipment: { ...conversation().shipment, opted_out: true } })
    mockApi(routes(out))
    open('/conversations/c1')
    expect(await screen.findByText('Customer opted out. No further messages will be sent.')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Take over/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByText(/Simulator: reply as the customer/)).toBeNull()
    await waitFor(() => expect(screen.queryByRole('button', { name: /Call now/ })).toBeNull())
  })
})

describe('simulator', () => {
  it('sends the customer text, clears it, and runs a silence tick', async () => {
    desk()
    const api = mockApi(routes(conversation(), {
      'POST /api/conversations/c1/simulate/customer': { replies: ['Shall I book tomorrow evening?'], state: 'AWAITING_CONFIRMATION' },
      'POST /api/conversations/c1/simulate/silence': { replies: [], state: 'WAITING_FOR_CUSTOMER' },
    }))
    open('/conversations/c1')
    const box = await screen.findByLabelText('Customer message') as HTMLInputElement
    fireEvent.change(box, { target: { value: 'kal shaam ko bhej do' } })
    fireEvent.submit(box.closest('form')!)
    await waitFor(() => expect(box.value).toBe(''))
    expect(api.find('POST', '/api/conversations/c1/simulate/customer')[0].body).toEqual({ text: 'kal shaam ko bhej do' })
    fireEvent.click(screen.getByRole('button', { name: /No reply/ }))
    expect(await screen.findByText('Silence tick processed')).toBeTruthy()
  })

  it('blank text is not sent', async () => {
    desk()
    const api = mockApi(routes(conversation()))
    open('/conversations/c1')
    const box = await screen.findByLabelText('Customer message')
    fireEvent.change(box, { target: { value: '   ' } })
    fireEvent.submit(box.closest('form')!)
    await new Promise((r) => setTimeout(r, 30))
    expect(api.find('POST', '/api/conversations/c1/simulate/customer')).toHaveLength(0)
  })
})

describe('call now', () => {
  const call = async (reply: Reply, voice = 'simulated') => {
    desk()
    mockApi(routes(conversation(), { 'GET /api/config': cfg(voice), 'POST /api/conversations/c1/voice-call': reply }))
    open('/conversations/c1')
    fireEvent.click(await screen.findByRole('button', { name: voice === 'simulated' ? 'Call now (simulated)' : 'Call now' }))
  }
  it('a simulated call is never shown as placed', async () => {
    await call({ status: 'simulated', error: null, placed: false })
    expect(await screen.findByText('Simulated: call recorded, nothing was dialled')).toBeTruthy()
    expect(screen.queryByText(/^Call (queued|ringing|in.progress|completed)/)).toBeNull()
  })
  it('a real placed call', async () => {
    await call({ status: 'queued', error: null, placed: true }, 'twilio')
    expect(await screen.findByText('Call queued')).toBeTruthy()
  })
  it('a blocked call gives the reason', async () => {
    await call({ status: 'blocked', error: 'quiet hours', placed: false })
    expect(await screen.findByText('Not called: quiet hours')).toBeTruthy()
  })
  it('the third attempt is refused with the server message', async () => {
    await call(respond(409, { detail: 'Attempt limit reached (2 per NDR)' }))
    expect(await screen.findByText('Attempt limit reached (2 per NDR)')).toBeTruthy()
  })
  it('no call button when voice is off', async () => {
    desk()
    mockApi(routes(conversation(), { 'GET /api/config': cfg('none') }))
    open('/conversations/c1')
    await screen.findByText('Web chat / simulator')
    expect(screen.queryByRole('button', { name: /Call now/ })).toBeNull()
  })
  it('call history says a simulated attempt was not placed, and shows a keypress', async () => {
    mockApi(routes(conversation({ voice_calls: [
      { id: 1, provider: 'simulated', attempt: 1, status: 'simulated', language: 'hi', script: 'Namaste', error: null, digits: null, created_at: '2026-12-22T05:00:00Z' },
      { id: 2, provider: 'twilio', attempt: 2, status: 'completed', language: 'hi', script: 'Namaste', error: null, digits: '1', created_at: '2026-12-22T06:00:00Z' },
    ] })))
    open('/conversations/c1')
    expect(await screen.findByText('not placed (simulation)')).toBeTruthy()
    expect(screen.getByText('Attempt 1 · Simulated')).toBeTruthy()
    expect(screen.getByText('Customer pressed 1')).toBeTruthy()
  })
})

describe('desk actions (write to the TMS)', () => {
  const human = () => conversation({ mode: 'human', state: 'HUMAN_HANDOFF' })
  it('re-attempt sends date and slot', async () => {
    desk()
    const api = mockApi(routes(human(), { 'POST /api/conversations/c1/actions': { ok: true } }))
    open('/conversations/c1')
    fireEvent.change(await screen.findByLabelText('Date'), { target: { value: '2026-12-24' } })
    fireEvent.change(screen.getByLabelText('Slot'), { target: { value: 'evening' } })
    fireEvent.click(screen.getByRole('button', { name: 'Write to TMS' }))
    expect(await screen.findByText('Written to the TMS')).toBeTruthy()
    expect(api.find('POST', '/api/conversations/c1/actions')[0].body).toEqual({ action: 'reattempt', payload: { date: '2026-12-24', slot: 'evening' } })
  })
  it('address update sends the address with the city prefilled', async () => {
    desk()
    const api = mockApi(routes(human(), { 'POST /api/conversations/c1/actions': { ok: true } }))
    open('/conversations/c1')
    fireEvent.change(await screen.findByLabelText('Action'), { target: { value: 'address_update' } })
    expect((screen.getByLabelText('City') as HTMLInputElement).value).toBe('Pune')
    fireEvent.change(screen.getByLabelText('Address line'), { target: { value: '12 MG Road' } })
    fireEvent.change(screen.getByLabelText('Pincode'), { target: { value: '411001' } })
    fireEvent.submit(screen.getByRole('button', { name: 'Write to TMS' }).closest('form')!)
    expect(await screen.findByText('Written to the TMS')).toBeTruthy()
    expect(api.find('POST', '/api/conversations/c1/actions')).toHaveLength(1)
    expect(api.find('POST', '/api/conversations/c1/actions')[0].body).toEqual({ action: 'address_update', payload: { line1: '12 MG Road', landmark: '', city: 'Pune', pincode: '411001' } })
  })
  it('a TMS refusal is shown, never "written"', async () => {
    desk()
    mockApi(routes(human(), { 'POST /api/conversations/c1/actions': respond(503, { detail: 'TMS did not accept the action: unavailable' }) }))
    open('/conversations/c1')
    fireEvent.change(await screen.findByLabelText('Action'), { target: { value: 'rto' } })
    expect(screen.getByText(/Only after the customer has confirmed/)).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Write to TMS' }))
    expect(await screen.findByText('TMS did not accept the action: unavailable')).toBeTruthy()
    expect(screen.queryByText('Written to the TMS')).toBeNull()
  })
  it('the form is only offered to the desk on a conversation it owns', async () => {
    desk()
    mockApi(routes(conversation()))
    open('/conversations/c1')
    await screen.findByText('Web chat / simulator')
    expect(screen.queryByRole('button', { name: 'Write to TMS' })).toBeNull()
  })
})

describe('message details', () => {
  it('the pending confirmation is described in words for each action type', async () => {
    for (const [p, text] of [
      [{ type: 'reattempt', date: '2026-12-24', slot: 'evening' }, 'Re-attempt on 2026-12-24, evening'],
      [{ type: 'address_update', line1: '12 MG Road', landmark: 'temple', city: 'Pune', pincode: '411001' }, 'New address: 12 MG Road, near temple, Pune, 411001'],
      [{ type: 'prepaid' }, 'Switch to online payment'],
      [{ type: 'rto' }, 'Return to origin'],
    ] as const) {
      mockApi(routes(conversation({ pending_action: p as unknown as Record<string, string>, state: 'AWAITING_CONFIRMATION' })))
      open('/conversations/c1')
      expect(await screen.findByText(text)).toBeTruthy()
      cleanup()
    }
  })

  it('WhatsApp delivery ticks come from receipts; a failure carries its error', async () => {
    const msg = (id: number, delivery_status: string | null, delivery_error: string | null = null) => ({
      id, direction: 'outbound' as const, sender: 'ai' as const, text: `m${id}`, language: 'en', intent: null, nlu: null, delivery_status, delivery_error, created_at: '2026-12-22T05:10:00Z',
    })
    mockApi(routes(conversation({ channel: 'whatsapp', messages: [msg(1, 'read'), msg(2, 'delivered'), msg(3, 'failed', '401 invalid token'), msg(4, 'not_sent', 'not on allowlist'), msg(5, null)] })))
    open('/conversations/c1')
    expect(await screen.findByLabelText('read')).toBeTruthy()
    expect(screen.getByLabelText('delivered')).toBeTruthy()
    expect(screen.getByLabelText('failed: 401 invalid token')).toBeTruthy()
    expect(screen.getByLabelText('not sent: not on allowlist')).toBeTruthy()
    expect(screen.getByLabelText('stored')).toBeTruthy()
    expect(screen.getByText('WhatsApp Business')).toBeTruthy()
  })

  it('the AI decision panel shows intent, confidence, who read it and the extracted values', async () => {
    mockApi(routes(conversation({ messages: [{
      id: 2, direction: 'inbound', sender: 'customer', text: 'kal shaam', language: 'hinglish', intent: 'reattempt', nlu: null, created_at: '2026-12-22T05:11:00Z',
      decision: { intent: 'reattempt', language: 'hinglish', confidence: 0.86, understood_by: 'llm', action: 'ask_confirmation', action_status: 'awaiting_customer', requires_confirmation: true,
        extracted_information: { day_offset: '1', slot: 'evening' }, next_state: 'AWAITING_CONFIRMATION', reason: 'customer named a day and a slot', customer_reply: null },
    }] })))
    open('/conversations/c1')
    expect(await screen.findByText('reattempt (86%)')).toBeTruthy()
    expect(screen.getByText('LLM fallback (redacted text)')).toBeTruthy()
    expect(screen.getByText('day offset: 1 · slot: evening')).toBeTruthy()
    expect(screen.getByText('customer named a day and a slot')).toBeTruthy()
    expect(screen.getByText(/ask confirmation · awaiting customer/)).toBeTruthy()
  })

  it('the timeline tab shows the API calls and decisions', async () => {
    mockApi(routes(conversation({ timeline: [tl(), tl({ id: 2, kind: 'TMS_WRITE', api_action: 'reattempt', api_result: '200 OK', ai_decision: null })] })))
    open('/conversations/c1')
    fireEvent.click(await screen.findByRole('tab', { name: 'timeline' }))
    const panel = screen.getByRole('tabpanel', { name: 'Timeline' })
    expect(within(panel).getByText(/200 OK/)).toBeTruthy()
  })
})
