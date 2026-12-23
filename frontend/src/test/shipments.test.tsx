import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Shipments from '@/pages/Shipments'
import ShipmentDetail from '@/pages/ShipmentDetail'
import AppLayout from '@/layouts/AppLayout'
import { mockApi, renderAt, resetToasts, respond, type Req } from './harness'
import { row, tl } from './fixtures'

beforeEach(() => localStorage.clear())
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
