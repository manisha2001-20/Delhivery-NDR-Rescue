import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { MemoryRouter } from 'react-router-dom'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import Shipments from '@/pages/Shipments'
import ShipmentDetail from '@/pages/ShipmentDetail'
import AppLayout from '@/layouts/AppLayout'
import { mockApi, renderAt, resetToasts, respond, type Req } from './harness'
import { row, tl } from './fixtures'
import AgentPage from '@/pages/Agent'
import { CoverageCard, WorkflowTable } from '@/components/workflow'
import type { WorkflowPlan, WorkflowSummary } from '@/types'

const zero = { NDR_DETECTED: 0, AWAITING_CONTACT: 0, AWAITING_RESPONSE: 0, CONVERSATION_STARTED: 0, RESOLVED: 0, RTO_CONFIRMED: 0, ESCALATED: 0, OPTED_OUT: 0 }
const none = { succeeded: 0, failed: 0, pending: 0 }
const flow = (over: Partial<WorkflowSummary> = {}): WorkflowSummary => ({
  shipments: 2033, matched_to_ndr: 2033, connected: { operational: 0, simulation: 0, evaluation: 9 }, conversations: { operational: 0, simulation: 0, evaluation: 9 },
  writebacks: { operational: none, simulation: none, evaluation: { succeeded: 6, failed: 1, pending: 0 } }, without_conversation: 2024, eligible: 2022, eligible_by_reason: {},
  blocked: { has_conversation: 9, closed: 2 }, statuses: { operational: { ...zero, AWAITING_CONTACT: 2022, RESOLVED: 2 }, simulation: zero, evaluation: { ...zero, RESOLVED: 3 } },
  links: { duplicate_awbs: 0, shipments_without_ndr: 0 }, ...over,
})
const plan = (over: Partial<WorkflowPlan> = {}): WorkflowPlan => ({
  status: 'AWAITING_CONTACT', eligible: true, blocked_by: null, blocked_reason: null, next_action: 'contact_customer', due_at: null,
  message_preview: 'Hello A***, your Wakefit order could not be delivered.', language: 'en', offers: ['address_update'], starts: 'desk',
  channels: { web_chat: true, whatsapp: false, voice: false }, limits: { reminders: 1, unclear_answers: 3, voice_calls: 2 }, ...over,
})

beforeEach(() => localStorage.clear())

describe('workflow table', () => {
  it('NDRs the TMS closed itself are not passed off as results of this app', () => {
    render(<MemoryRouter><WorkflowTable data={flow()} /></MemoryRouter>)
    expect(screen.getByText(/2 NDRs under Operational were closed in the TMS without any conversation; they are no result of this app/)).toBeTruthy()
    cleanup(); render(<MemoryRouter><WorkflowTable data={flow({ blocked: {} })} /></MemoryRouter>)
    expect(screen.queryByText(/no result of this app/)).toBeNull()
  })
})
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })

const paged = (items: unknown[], total = items.length, page = 1) => ({ total, page, page_size: 25, items })
const list = (path = '/shipments') => renderAt(path, [{ path: '/shipments', element: <Shipments /> }, { path: '/shipments/:awb', element: <ShipmentDetail /> }])
const loc = () => screen.getByTestId('location').textContent

describe('Shipments list', () => {
  it('shows each NDR with masked customer, reason, COD amount and links to the shipment and its conversation', async () => {
    mockApi({ 'GET /api/shipments': paged([row(), row({ awb: 'AWB1002', ndr_id: 'NDR-2', payment_mode: 'PREPAID', conversation_id: null, state: 'NOT_CONTACTED', mode: null })]), 'GET /api/brands': [] })
    list()
    const first = (await screen.findByRole('link', { name: 'AWB1001' })).closest('tr')!
    expect(within(first).getByText('A*** V***')).toBeTruthy()
    expect(within(first).getByText('₹1499')).toBeTruthy()
    expect(within(first).getByRole('link', { name: /Waiting/ }).getAttribute('href')).toBe('/conversations/c1')
    const second = screen.getByRole('link', { name: 'AWB1002' }).closest('tr')!
    expect(within(second).getByText('Prepaid')).toBeTruthy()
    expect(within(second).queryAllByRole('link')).toHaveLength(1) // no conversation to link to yet
    expect(screen.getByText(/2 shipments · page 1 of 1/)).toBeTruthy()
  })

  it('a filter goes to the URL and the request, and resets the page', async () => {
    const api = mockApi({ 'GET /api/shipments': paged([row()], 60, 2), 'GET /api/brands': [{ name: 'Wakefit' }] })
    list('/shipments?page=2')
    await screen.findByRole('link', { name: 'AWB1001' })
    fireEvent.change(screen.getByLabelText('Reason'), { target: { value: 'ADDRESS_ISSUE' } })
    await waitFor(() => expect(loc()).toBe('/shipments?reason=ADDRESS_ISSUE'))
    await waitFor(() => expect(api.find('GET', '/api/shipments').at(-1)!.params.get('reason')).toBe('ADDRESS_ISSUE'))
    expect(api.find('GET', '/api/shipments').at(-1)!.params.get('page')).toBe('1')
  })

  it('counts every workflow status over all records, each count a link to its records', async () => {
    const api = mockApi({ 'GET /api/shipments': paged([row({ conversation_id: null, state: 'NOT_CONTACTED', mode: null, workflow: 'AWAITING_CONTACT', next_action: 'contact_customer', latest_action: { kind: 'IMPORTED', at: null } })], 2022), 'GET /api/brands': [], 'GET /api/workflow/summary': flow() })
    list()
    const counts = await screen.findByRole('region', { name: 'Workflow counts' })
    expect(counts.textContent).toContain('2,033 of 2,033 shipments are matched to their NDR by AWB. Connected to a customer conversation: 0.')
    expect(counts.textContent).toContain('Connected to a test: 9. Without a conversation: 2,024. No duplicate or unmatched records.')
    const line = screen.getByRole('link', { name: 'AWB1001' }).closest('tr')!
    for (const t of ['Awaiting contact', 'Next: Contact the customer', 'Not contacted']) expect(within(line).getByText(t)).toBeTruthy()
    fireEvent.click(within(counts).getByRole('link', { name: /2,022\s*Awaiting contact/ }))
    await waitFor(() => expect(loc()).toBe('/shipments?workflow=AWAITING_CONTACT&scope=operational'))
    await waitFor(() => { const p = api.find('GET', '/api/shipments').at(-1)!.params; expect([p.get('workflow'), p.get('scope')]).toEqual(['AWAITING_CONTACT', 'operational']) })
  })

  it('shows eligibility, the last words of both sides and the real write-back result', async () => {
    const said = (text: string, sender: string) => ({ text, at: null, sender })
    mockApi({ 'GET /api/brands': [], 'GET /api/shipments': paged([
      row({ awb: 'A1', eligible: false, customer_message: said('yes, evening', 'customer'), agent_message: said('Done, booked', 'ai'), writeback: { type: 'reattempt', status: 'succeeded', http_status: 200, attempts: 2, error: null } }),
      row({ awb: 'A2', ndr_id: 'N2', eligible: false, writeback: { type: 'address_update', status: 'failed', http_status: 422, attempts: 1, error: 'NOT_SERVICEABLE' } }),
      row({ awb: 'A3', ndr_id: 'N3', eligible: true, conversation_id: null, state: 'NOT_CONTACTED', writeback: null })]) })
    list()
    const line = async (awb: string) => (await screen.findByRole('link', { name: awb })).closest('tr')!.textContent!
    expect(await line('A1')).toMatch(/No.*Customer: yes, evening.*Agent: Done, booked.*Re-attempt booked: confirmed/)
    expect(await line('A2')).toContain('Address fixed: refused')
    expect(await line('A3')).toMatch(/Yes.*Not contacted.*None/)
  })

  it('a wrong link between records is shown, not hidden', async () => {
    mockApi({ 'GET /api/shipments': paged([row()]), 'GET /api/brands': [], 'GET /api/workflow/summary': flow({ links: { duplicate_awbs: 2 } }) })
    list()
    expect(await screen.findByText(/Link problems: Duplicate awbs 2/)).toBeTruthy()
  })

  it('shows and filters the record source, and exports the same view', async () => {
    const api = mockApi({ 'GET /api/shipments': paged([row({ origin: 'dataset' }), row({ awb: 'AWB1002', ndr_id: 'NDR-2', origin: 'sandbox' })]), 'GET /api/brands': [] })
    list()
    expect(within((await screen.findByRole('link', { name: 'AWB1001' })).closest('tr')!).getByText('Dataset')).toBeTruthy()
    expect(within(screen.getByRole('link', { name: 'AWB1002' }).closest('tr')!).getByText('Sandbox')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Record source'), { target: { value: 'dataset' } })
    await waitFor(() => expect(api.find('GET', '/api/shipments').at(-1)!.params.get('origin')).toBe('dataset'))
    const csv = new URL(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')!)
    expect([csv.pathname, csv.searchParams.get('origin')]).toEqual(['/api/reports/shipments.csv', 'dataset'])
  })

  it('search is sent on Enter, trimmed', async () => {
    const api = mockApi({ 'GET /api/shipments': paged([row()]), 'GET /api/brands': [] })
    list()
    await screen.findByRole('link', { name: 'AWB1001' })
    const box = screen.getByLabelText('Search')
    fireEvent.change(box, { target: { value: '  AWB1001 ' } })
    fireEvent.submit(box.closest('form')!)
    await waitFor(() => expect(api.find('GET', '/api/shipments').at(-1)!.params.get('search')).toBe('AWB1001'))
  })

  it('pages forward and back, with the buttons disabled at the ends', async () => {
    const api = mockApi({ 'GET /api/shipments': (r: Req) => paged([row()], 30, Number(r.params.get('page'))), 'GET /api/brands': [] })
    list()
    await screen.findByText(/page 1 of 2/)
    expect((screen.getByLabelText('Previous page') as HTMLButtonElement).disabled).toBe(true)
    fireEvent.click(screen.getByLabelText('Next page'))
    await screen.findByText(/page 2 of 2/)
    expect((screen.getByLabelText('Next page') as HTMLButtonElement).disabled).toBe(true)
    expect(api.find('GET', '/api/shipments').at(-1)!.params.get('page')).toBe('2')
  })

  it('clear filters empties the URL', async () => {
    mockApi({ 'GET /api/shipments': paged([row()]), 'GET /api/brands': [] })
    list('/shipments?language=ta&search=x')
    fireEvent.click(await screen.findByRole('button', { name: /Clear filters/ }))
    await waitFor(() => expect(loc()).toBe('/shipments'))
  })

  it('empty and error states say what to do', async () => {
    mockApi({ 'GET /api/shipments': paged([]), 'GET /api/brands': [] })
    list()
    expect(await screen.findByText('No shipments match')).toBeTruthy()
    cleanup()
    mockApi({ 'GET /api/shipments': respond(500, { detail: 'database unavailable' }), 'GET /api/brands': [] })
    list()
    expect(await screen.findByText('database unavailable')).toBeTruthy()
  })

  it('a refused read (429, too many requests) shows the server message, not an empty list', async () => {
    mockApi({ 'GET /api/shipments': respond(429, { detail: 'Too many requests; try again in 12 s' }), 'GET /api/brands': [] })
    list()
    expect(await screen.findByText('Too many requests; try again in 12 s')).toBeTruthy()
    expect(screen.queryByText('No shipments match')).toBeNull()
  })
})

const detail = (over: Record<string, unknown> = {}) => ({
  awb: 'AWB1001', brand: 'Wakefit', status: 'NDR', payment_mode: 'COD', cod_amount: 1499, next_attempt: null, opted_out: false,
  payment_link: null, items: [{ name: 'Mattress', qty: 1, sku: 'M1' }], last_synced_at: null,
  customer: { name: 'A*** V***', phone: null }, address: { line1: '[masked]', city: 'Pune', pincode: '411***' },
  ndr_events: [{ ndr_id: 'NDR-1', reason_code: 'ADDRESS_ISSUE', courier_remark: 'House not found', attempt_no: 2, attempted_at: '2026-12-22T05:00:00Z', tms_status: 'NDR', source: 'poll' }],
  conversations: [], actions: [], timeline: [tl()], tms_timeline: [], pii_revealed: false, ...over,
})
const one = () => renderAt('/shipments/AWB1001', [{ path: '/shipments/:awb', element: <ShipmentDetail /> }, { path: '/conversations/:id', element: <div>conversation page</div> }])

describe('Shipment detail', () => {
  it('read-only: PII masked, desk buttons disabled', async () => {
    mockApi({ 'GET /api/shipments/AWB1001': detail() })
    one()
    expect(await screen.findByText('PII masked')).toBeTruthy()
    expect(screen.getByText('Wakefit · Address issue · attempt 2')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Refresh from TMS/ }) as HTMLButtonElement).disabled).toBe(true)
    expect((screen.getByRole('button', { name: /Contact customer/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.getByText('Customer not contacted yet.')).toBeTruthy()
  })

  it('with the desk token: contact customer opens the new conversation', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    const api = mockApi({ 'GET /api/shipments/AWB1001': detail(), 'POST /api/shipments/AWB1001/conversation': { conversation_id: 'c9', created: true } })
    one()
    fireEvent.click(await screen.findByRole('button', { name: /Contact customer/ }))
    expect(await screen.findByText('conversation page')).toBeTruthy()
    expect(screen.getByTestId('location').textContent).toBe('/conversations/c9')
    expect(api.find('POST', '/api/shipments/AWB1001/conversation')[0].headers['X-Ops-Token']).toBe('t')
    expect(await screen.findByText('Customer contacted')).toBeTruthy()
  })

  it('shows the prepared next step, and that nothing was sent', async () => {
    mockApi({ 'GET /api/shipments/AWB1001': detail({ workflow: plan(), timeline: [] }) })
    one()
    expect(await screen.findByText('Contact the customer')).toBeTruthy()
    expect(screen.getByText('Prepared first message (English), not sent')).toBeTruthy()
    expect(screen.getByText('Address fixed, only after a clear yes')).toBeTruthy()
    expect(screen.getByText(/Switched off: WhatsApp and phone calls/)).toBeTruthy()
    expect(screen.getByText('The desk (automatic contact is off)')).toBeTruthy()
  })

  it('a blocked NDR cannot be contacted, and says why', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments/AWB1001': detail({ workflow: plan({ status: 'RESOLVED', eligible: false, blocked_by: 'closed', blocked_reason: 'The TMS has closed this NDR', next_action: 'none', message_preview: null, offers: [], starts: null }) }) })
    one()
    expect(await screen.findByText('The TMS has closed this NDR')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Contact customer/ }) as HTMLButtonElement).disabled).toBe(true)
    expect(screen.queryByText(/Prepared first message/)).toBeNull()
  })

  it('an opted-out customer cannot be contacted, even with the token', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments/AWB1001': detail({ opted_out: true }) })
    one()
    expect(await screen.findByText('Yes, never message again')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Contact customer/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('refresh reports a TMS failure instead of pretending it worked', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/shipments/AWB1001': detail(), 'POST /api/shipments/AWB1001/refresh': respond(502, { detail: 'TMS error: 500' }) })
    one()
    fireEvent.click(await screen.findByRole('button', { name: /Refresh from TMS/ }))
    expect(await screen.findByText('TMS error: 500')).toBeTruthy()
    expect(screen.queryByText('Refreshed from the TMS')).toBeNull()
  })

  it('lists every TMS write with status, attempts, idempotency key and error', async () => {
    mockApi({ 'GET /api/shipments/AWB1001': detail({
      conversations: [{ id: 'c1', state: 'RESOLVED', mode: 'ai', outcome: 'reattempt', language: 'hi', source: 'live', created_at: '2026-12-22T05:00:00Z' }],
      actions: [
        { id: 1, type: 'reattempt', status: 'succeeded', attempts: 2, http_status: 200, actor: 'ai', error: null, idempotency_key: 'key-abc', payload: {}, created_at: '2026-12-22T05:00:00Z' },
        { id: 2, type: 'address_update', status: 'failed', attempts: 1, http_status: 422, actor: 'desk', error: 'pincode not serviceable', idempotency_key: 'key-def', payload: {}, created_at: '2026-12-22T05:00:00Z' },
      ],
      tms_timeline: [{ at: '2026-12-22T05:00:00Z', event: 'REATTEMPT_SCHEDULED', detail: 'evening' }],
      next_attempt: { date: '2026-12-23', slot: 'evening' },
    }) })
    one()
    expect(await screen.findByText('key-abc')).toBeTruthy()
    expect(screen.getByText('ai · 2 attempts · HTTP 200')).toBeTruthy()
    expect(screen.getByText('pincode not serviceable')).toBeTruthy()
    expect(screen.getByText('2026-12-23 · evening')).toBeTruthy()
    expect(screen.queryByRole('button', { name: /Contact customer/ })).toBeNull() // already has a conversation
    expect(screen.getByText('evening')).toBeTruthy()
  })

  it('an unknown AWB shows the API error', async () => {
    mockApi({ 'GET /api/shipments/AWB1001': respond(404, { detail: 'Shipment not found' }) })
    one()
    expect(await screen.findByText('Shipment not found')).toBeTruthy()
  })
})

describe('App layout', () => {
  const shell = (path = '/') => renderAt(path, [{ path: '/*', element: <AppLayout /> }])

  it('read-only by default, with system status from /api/health', async () => {
    mockApi({ 'GET /api/health': { status: 'ok', tms_configured: true, llm_enabled: false } })
    shell()
    expect(await screen.findByText('TMS sandbox connected')).toBeTruthy()
    expect(screen.getByText('Rules-only understanding')).toBeTruthy()
    expect(screen.getAllByText(/Read-only/).length).toBeGreaterThan(0)
    expect(document.title).toBe('Overview · NDR Rescue')
  })

  it('shows desk access when a token is stored, and API unreachable when health fails', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    mockApi({ 'GET /api/health': respond(503, { detail: 'down' }) })
    shell('/shipments')
    expect(await screen.findByText('API unreachable')).toBeTruthy()
    expect(screen.getByText('Desk actions enabled')).toBeTruthy()
    expect(document.title).toBe('NDR Shipments · NDR Rescue')
  })

  it('the AWB box jumps to the shipment, trimmed and encoded; empty input does nothing', async () => {
    mockApi({ 'GET /api/health': { status: 'ok', tms_configured: true, llm_enabled: false } })
    shell()
    const box = screen.getByLabelText('Jump to AWB')
    fireEvent.submit(box.closest('form')!)
    expect(loc()).toBe('/')
    fireEvent.change(box, { target: { value: ' AWB 7 ' } })
    fireEvent.submit(box.closest('form')!)
    await waitFor(() => expect(loc()).toBe('/shipments/AWB%207'))
    expect((box as HTMLInputElement).value).toBe('')
  })

  it('the phone menu opens, navigates and closes', async () => {
    mockApi({ 'GET /api/health': { status: 'ok', tms_configured: true, llm_enabled: true } })
    shell()
    fireEvent.click(screen.getByLabelText('Open menu'))
    const dialog = screen.getByRole('dialog', { name: 'Navigation' })
    fireEvent.click(within(dialog).getByRole('link', { name: 'Brand Settings' }))
    await waitFor(() => expect(loc()).toBe('/brands'))
    expect(screen.queryByRole('dialog')).toBeNull()
    expect((await screen.findAllByText('LLM fallback on')).length).toBeGreaterThan(0)
  })
})

describe('Agent queue', () => {
  it('lists the eligible NDRs in order of urgency, with pages and what is not allowed', async () => {
    const item = row({ workflow: 'AWAITING_CONTACT', next_action: 'contact_customer', attempt_no: 2 })
    const api = mockApi({ 'GET /api/config': {}, 'GET /api/workflow/summary': flow(), 'GET /api/shipments': { total: 2022, page: 1, page_size: 8, items: [item] } })
    renderAt('/agent', [{ path: '/agent', element: <AgentPage /> }])
    expect(await screen.findByText(/2,022 ready · page 1 of 253/)).toBeTruthy()
    await waitFor(() => expect(screen.getByText(/not allowed: 2 closed/)).toBeTruthy())
    const p = api.find('GET', '/api/shipments')[0].params
    expect([p.get('workflow'), p.get('scope'), p.get('sort')]).toEqual(['AWAITING_CONTACT', 'operational', 'priority'])
    fireEvent.click(screen.getByRole('button', { name: 'Next in queue' }))
    await waitFor(() => expect(api.find('GET', '/api/shipments').at(-1)!.params.get('page')).toBe('2'))
    expect(api.calls.every((c) => c.method === 'GET')).toBe(true) // looking at the queue sends nothing
  })
})

describe('Demo coverage', () => {
  const coverage = { shipments: 2031, eligible: 2022, ineligible: 9, ineligible_by_reason: { other_account: 9 }, conversations: 2000, completed: 1600, pending: 170, escalated: 230, covered: 2000, percent: 98.91, eligible_without_demo: 22, invalid: 0, duplicates: 0 }
  const card = (d: WorkflowSummary) => renderAt('/', [{ path: '/', element: <CoverageCard data={d} /> }])
  it('says that the customers are simulated, and shows the counts with links to the records', () => {
    card(flow({ coverage }))
    expect(screen.getByText(/Demo conversations are simulated.*Nobody was messaged/)).toBeTruthy()
    expect(screen.getByText('98.91%')).toBeTruthy()
    expect(screen.getByText('2,000 of 2,022 eligible shipments have a demo conversation')).toBeTruthy()
    const value = (name: string) => screen.getByText(name).nextElementSibling!
    for (const [k, v] of [['Total NDR shipments', '2,031'], ['Eligible', '2,022'], ['Not eligible', '9'], ['Demo completed', '1,600'], ['Demo pending', '170'], ['Demo escalated', '230'], ['Customer conversations', '0'], ['Evaluation conversations', '9'], ['Without a conversation', '2,024'], ['Duplicate or invalid', '0']]) expect([k, value(k).textContent]).toEqual([k, v])
    expect(value('Demo pending').querySelector('a')!.getAttribute('href')).toBe('/conversations?scope=simulation&group=pending')
    expect(screen.getByText(/9 belongs to an evaluator/)).toBeTruthy()
  })
  it('shows no share when nothing is eligible, and nothing for an older API', () => {
    card(flow({ coverage: { ...coverage, eligible: 0, covered: 0, percent: null } }))
    expect(screen.getByText('—')).toBeTruthy()
    cleanup()
    card(flow())
    expect(screen.queryByText('Demo coverage')).toBeNull()
  })
  it('sends the date range to the list and the export', async () => {
    const api = mockApi({ 'GET /api/shipments': paged([row()]) })
    list()
    fireEvent.change(await screen.findByLabelText('Failed from'), { target: { value: '2026-12-15' } })
    await waitFor(() => expect(api.find('GET', '/api/shipments').at(-1)!.params.get('from')).toBe('2026-12-15'))
    expect(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')).toContain('from=2026-12-15')
  })
})
