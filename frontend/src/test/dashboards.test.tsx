import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Overview from '@/pages/Overview'
import Analytics from '@/pages/Analytics'
import AgentPage from '@/pages/Agent'
import { mockApi, renderAt, resetToasts, respond, type Reply } from './harness'
import { summary } from './fixtures'
import type { Breakdowns, DataSummary, Overview as O } from '@/types'
import { minutes } from '@/lib/format'

beforeAll(() => {
  globalThis.ResizeObserver ??= class { observe() {} unobserve() {} disconnect() {} } as unknown as typeof ResizeObserver
})
beforeEach(() => localStorage.clear())
afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })
const loc = () => screen.getByTestId('location').textContent
const page = (el: React.ReactNode, path = '/') => renderAt(path, [{ path: '/', element: el }])

const ov = (over: Partial<O> = {}): O => ({
  total_ndr: 2031, conversations: 9, contacted: 9, resolved: 6, rescued: 4, rto_confirmed: 1, rescue_rate: 44.4, rescue_rate_of_decided: 80,
  avg_minutes_to_resolve: 12.5, median_minutes_to_resolve: 8, pending: 2, human_handoffs: 1, opted_out: 1, rto_cost_avoided_inr: [600, 800],
  ai_cost_inr: 0, ai_cost_inr_per_rescue: null, llm_handled_messages: 0, status_groups: { pending: 2, escalated: 1, resolved: 6 }, ...over,
})
const br = (over: Partial<Breakdowns> = {}): Breakdowns => ({
  funnel: [{ step: 'Contacted', value: 9 }, { step: 'Replied', value: 7 }, { step: 'Rescued', value: 4 }],
  status_groups: {}, resolution_time: [{ bucket: '< 15 min', value: 5 }], escalation_reasons: { NO_REPLY: 1 }, delivery_status: {}, voice_calls: {},
  filters: { brands: ['Wakefit', 'Bewakoof'], languages: ['en', 'hi'] }, reasons_all_ndrs: { CUSTOMER_NOT_REACHABLE: 700, ADDRESS_ISSUE: 400 },
  by_language: { hi: { total: 5, rescued: 3, rto: 1, rescue_rate: 60, median_minutes: 7 }, en: { total: 4, rescued: 1, rto: 0, rescue_rate: 25, median_minutes: 9 } },
  by_reason: {}, by_brand: { Wakefit: { total: 6, rescued: 3, rto: 1, pending: 1, rescue_rate: 50, median_minutes: 8 } },
  daily: [{ day: '2026-12-22', contacted: 9, rescued: 4, rto: 1 }], outcomes: { reattempt: 3, rto: 1 }, states: {}, actions: {}, ...over,
})
const biz = { scope: 'real', data_source: 'sandbox', real_world: false, conversations: 0, note: 'Connected to the TMS sandbox: these figures describe sandbox traffic, not real-world performance.',
  metrics: [{ key: 'rto_rate', label: 'RTO rate of NDR shipments', value: null, unit: '%', n: 0, target: '< 24 %', status: 'NOT_YET_MEASURABLE', data_required: 'final shipment status', note: '' }] }
const data: DataSummary = {
  dataset: { events_in_file: 2000, imported: 1998 }, ndr_events: 2031, shipments: 2031, unique_awbs: 2031,
  ndrs_by_origin: { dataset: 1998, evaluation: 9, sandbox: 24, live: 0, demo: 0 }, conversations: { operational: 0, simulation: 0, evaluation: 9, demo: 0 },
  scenarios: { total: 300, last_run: null },
}
const overviewRoutes = (extra: Record<string, Reply> = {}) => ({
  'GET /api/metrics/overview': ov(), 'GET /api/metrics/breakdowns': br(), 'GET /api/metrics/business': biz,
  'GET /api/conversations': (r: { params: URLSearchParams }) => ({ total: 1, page: 1, page_size: 8, items: r.params.get('attention') ? [summary({ id: 'c2', awb: 'AWB2', handoff_reason: 'NO_REPLY', state: 'HUMAN_HANDOFF' })] : [summary()] }),
  ...extra,
})

describe('Overview', () => {
  it('KPIs come straight from the metrics, with rates explained', async () => {
    mockApi(overviewRoutes())
    page(<Overview />)
    expect(await screen.findByText('2,031')).toBeTruthy()
    expect(screen.getByText('44.4% of contacted · 80% of decided')).toBeTruthy()
    expect(screen.getByText('₹600–800')).toBeTruthy()
    expect(screen.getByText('9 conversations in view')).toBeTruthy()
    const pending = screen.getByRole('link', { name: /Pending/ })
    expect(pending.getAttribute('href')).toBe('/conversations?group=pending')
    expect(within(pending).getByText('2')).toBeTruthy()
  })

  it('simulated and evaluation conversations are never called customers contacted', async () => {
    for (const scope of ['', 'simulation', 'evaluation', 'demo']) {
      mockApi(overviewRoutes()); page(<Overview />, scope ? `/?scope=${scope}` : '/')
      await screen.findByText('Shipments rescued')
      expect(!!screen.queryByText('Customers contacted'), scope).toBe(!scope); expect(!!screen.queryByText('Conversations opened'), scope).toBe(!!scope)
      cleanup()
    }
  })

  it('customers by default; says why there are none and where the tests are', async () => {
    const api = mockApi(overviewRoutes({ 'GET /api/data/summary': data, 'GET /api/metrics/overview': ov({ total_ndr: 2022, conversations: 0, not_contacted: 2022, auto_contact: false }) }))
    page(<Overview />)
    const note = await screen.findByRole('note', { name: 'About these figures' })
    expect(note.textContent).toContain('2,022 NDRs have no conversation. Automatic contact is switched off')
    await waitFor(() => expect(note.textContent).toContain('9 test conversations are kept apart'))
    for (const p of ['/api/metrics/overview', '/api/metrics/breakdowns']) expect(api.find('GET', p)[0].params.get('scope')).toBe('operational')
    expect(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')).toContain('scope=operational')
  })

  it('test figures are marked as such and show no customer times or savings', async () => {
    mockApi(overviewRoutes({ 'GET /api/metrics/overview': ov({ not_contacted: 0, median_minutes_to_resolve: 0 }) }))
    page(<Overview />, '/?scope=evaluation')
    expect((await screen.findByRole('note', { name: 'About these figures' })).textContent).toContain('Evaluation conversations, not customers.')
    expect(screen.getByText('scripted conversations: no customer times').closest('div.rounded-xl')!.textContent).toContain('—') // not "0s"
    expect(screen.getByText(/no real saving/)).toBeTruthy()
  })

  it('tells NDR events, shipments, conversations and scenarios apart', async () => {
    mockApi(overviewRoutes({ 'GET /api/data/summary': data }))
    page(<Overview />)
    const fact = async (name: string) => (await screen.findByRole('link', { name })).closest('div')!.textContent
    expect(await fact('NDR events')).toContain('2,031Failed delivery attempts: 1,998 dataset, 9 evaluation, 24 sandbox. Dataset: 1,998 of 2,000 events imported, 2 missing.')
    expect(await fact('Shipments')).toContain('2,031 different AWBs')
    const counts = screen.getByTestId('conversation-counts')
    expect(counts.textContent).toBe('Total conversations9none with a customerOperational conversations0Simulated demo conversations0Evaluation conversations9')
    expect(await fact('Evaluation scenarios')).toContain('300Labelled test cases, not customers. Not run on this server yet.')
  })

  it('counts simulated conversations in the total under their own name, never as operational', async () => {
    mockApi(overviewRoutes({ 'GET /api/data/summary': { ...data, conversations: { operational: 0, simulation: 2000, evaluation: 0, demo: 0 } } }))
    page(<Overview />)
    const counts = await screen.findByTestId('conversation-counts')
    expect(counts.textContent).toBe('Total conversations2,000none with a customerOperational conversations0Simulated demo conversations2,000Evaluation conversations0')
    const to = (name: string) => within(counts).getByRole('link', { name }).getAttribute('href')
    expect([to('Operational conversations'), to('Simulated demo conversations'), to('Evaluation conversations')]).toEqual(['/conversations', '/conversations?scope=simulation', '/conversations?scope=evaluation'])
  })

  it('a customer conversation counts as one, next to the demo', async () => {
    mockApi(overviewRoutes({ 'GET /api/data/summary': { ...data, conversations: { operational: 3, simulation: 2000, evaluation: 9, demo: 324 } } }))
    page(<Overview />)
    expect((await screen.findByTestId('conversation-counts')).textContent)
      .toBe('Total conversations2,336Operational conversations3Simulated demo conversations2,000Evaluation conversations9Prepared demo set324')
  })

  it('real conversations only, all contacted: no notice', async () => {
    mockApi(overviewRoutes({ 'GET /api/metrics/overview': ov({ not_contacted: 0, auto_contact: true, conversation_sources: { live: 7, whatsapp: 2 } }) }))
    page(<Overview />)
    await screen.findByText('2,031')
    expect(screen.queryByRole('note', { name: 'About these figures' })).toBeNull()
  })

  it('the tiles open the inbox with the same filters, and the recent list follows the date range', async () => {
    const api = mockApi(overviewRoutes())
    page(<Overview />, '/?scope=demo&language=ta&days=7')
    const pending = await screen.findByRole('link', { name: /Pending/ })
    const q = new URLSearchParams(pending.getAttribute('href')!.split('?')[1])
    expect(Object.fromEntries(q)).toEqual({ group: 'pending', scope: 'demo', language: 'ta', days: '7' })
    await waitFor(() => expect(api.find('GET', '/api/conversations').some((r) => r.params.get('days') === '7' && r.params.get('scope') === 'demo')).toBe(true))
  })

  it('no contacts yet: no invented rate', async () => {
    mockApi(overviewRoutes({ 'GET /api/metrics/overview': ov({ contacted: 0, rescued: 0, rescue_rate: null, rescue_rate_of_decided: null, median_minutes_to_resolve: null }) }))
    page(<Overview />)
    expect(await screen.findByText('No contacts yet')).toBeTruthy()
    expect(screen.getAllByText('—').length).toBeGreaterThan(0)
  })

  it('filters go to the URL, every metrics request and the CSV link', async () => {
    const api = mockApi(overviewRoutes())
    page(<Overview />)
    await screen.findByText('2,031')
    fireEvent.change(screen.getByLabelText('Brand'), { target: { value: 'Wakefit' } })
    fireEvent.change(screen.getByLabelText('Date range'), { target: { value: '7' } })
    await waitFor(() => expect(loc()).toBe('/?brand=Wakefit&days=7'))
    await waitFor(() => {
      for (const path of ['/api/metrics/overview', '/api/metrics/breakdowns', '/api/metrics/business']) {
        const p = api.find('GET', path).at(-1)!.params
        expect([p.get('brand'), p.get('days')]).toEqual(['Wakefit', '7'])
      }
    })
    const csv = new URL(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')!)
    expect([csv.pathname, csv.searchParams.get('brand'), csv.searchParams.get('days')]).toEqual(['/api/reports/conversations.csv', 'Wakefit', '7'])
    fireEvent.click(screen.getByRole('button', { name: /Clear/ }))
    await waitFor(() => expect(loc()).toBe('/'))
  })

  it('clicking a brand in the performance table filters by it', async () => {
    mockApi(overviewRoutes())
    page(<Overview />)
    fireEvent.click(await screen.findByRole('button', { name: 'Wakefit' }))
    await waitFor(() => expect(loc()).toBe('/?brand=Wakefit'))
  })

  it('every chart has a table view with the same numbers', async () => {
    mockApi(overviewRoutes())
    page(<Overview />)
    await screen.findByRole('button', { name: 'Wakefit' }) // breakdowns loaded
    const card = screen.getByText('Rescue rate by language').closest('section')!
    fireEvent.click(within(card).getByRole('button', { name: 'Table' }))
    const rows = within(card).getAllByRole('row').map((r) => r.textContent)
    expect(rows).toContain(`Hindi60531${minutes(7)}`) // language, rescue %, conversations, rescued, RTO, median
    const funnel = screen.getByText('Conversion funnel').closest('section')!
    fireEvent.click(within(funnel).getByRole('button', { name: 'Table' }))
    expect(within(funnel).getAllByRole('row').map((r) => r.textContent)).toEqual(['StepConversations', 'Contacted9', 'Replied7', 'Rescued4'])
    fireEvent.click(within(funnel).getByRole('button', { name: 'Chart' }))
    expect(within(funnel).queryAllByRole('row')).toHaveLength(0)
  })

  it('the desk list shows escalations and why; an empty one says nothing is waiting', async () => {
    mockApi(overviewRoutes())
    page(<Overview />)
    const desk = (await screen.findByText('Needs the desk')).closest('section')!
    expect(await within(desk).findByText('No reply · Wakefit')).toBeTruthy()
    cleanup()
    mockApi(overviewRoutes({ 'GET /api/conversations': { total: 0, page: 1, page_size: 8, items: [] } }))
    page(<Overview />)
    expect(await screen.findByText('Nothing waiting')).toBeTruthy()
  })

  it('shows the pilot targets; an older API without them still renders the rest', async () => {
    mockApi(overviewRoutes())
    page(<Overview />)
    expect(await screen.findByText('Pilot targets', { exact: true })).toBeTruthy()
    cleanup()
    mockApi(overviewRoutes({ 'GET /api/metrics/business': respond(404, { detail: 'Not Found' }) }))
    page(<Overview />)
    expect(await screen.findByText('2,031')).toBeTruthy()
    expect(screen.queryByText('Pilot targets', { exact: true })).toBeNull()
  })

  it('one switch chooses the kind of conversation for every figure, list and export', async () => {
    const api = mockApi(overviewRoutes({ 'GET /api/data/summary': data }))
    page(<Overview />)
    const kinds = await screen.findByRole('group', { name: 'Conversations counted' })
    await waitFor(() => expect(within(kinds).getAllByRole('button').map((x) => x.textContent)).toEqual(['Operational0', 'Demo (simulated)0', 'Evaluation9']))
    expect(within(kinds).getByRole('button', { name: /Operational/ }).getAttribute('aria-pressed')).toBe('true')
    fireEvent.click(within(kinds).getByRole('button', { name: /Evaluation/ }))
    await waitFor(() => expect(loc()).toBe('/?scope=evaluation'))
    await waitFor(() => {
      for (const p of ['/api/metrics/overview', '/api/metrics/breakdowns']) expect(api.find('GET', p).at(-1)!.params.get('scope'), p).toBe('evaluation')
      expect(api.find('GET', '/api/conversations').slice(-2).map((r) => r.params.get('scope'))).toEqual(['evaluation', 'evaluation'])
    })
    expect(new URL(screen.getByRole('link', { name: /Export CSV/ }).getAttribute('href')!).searchParams.get('scope')).toBe('evaluation')
    // every chart says what it shows, also when only the chart is on a screenshot
    for (const title of ['Daily activity', 'Conversion funnel', 'Rescue rate by language', 'Time to resolution', 'Conversation outcomes', 'Failure reasons'])
      expect(within((await screen.findByText(title)).closest('section')!).getByText('Evaluation'), title).toBeTruthy()
  })

  const none = br({ funnel: [{ step: 'Contacted', value: 0 }], by_language: {}, by_brand: {}, daily: [], outcomes: {}, resolution_time: [], escalation_reasons: {} })
  const chart = (title: string) => within(screen.getByText(title).closest('section')!)
  it('no customers yet, a filter without a match, loading and a failed request read differently', async () => {
    mockApi(overviewRoutes({ 'GET /api/metrics/breakdowns': none, 'GET /api/metrics/overview': ov({ conversations: 0 }) }))
    page(<Overview />)
    await screen.findByText('Daily activity')
    for (const t of ['Daily activity', 'Conversion funnel', 'Rescue rate by language', 'Time to resolution', 'Conversation outcomes', 'Why conversations escalate', 'Brand performance'])
      expect(await chart(t).findByText('No customer conversations yet'), t).toBeTruthy()
    cleanup()
    mockApi(overviewRoutes({ 'GET /api/metrics/breakdowns': none }))
    page(<Overview />, '/?language=ta')
    await screen.findByText('Daily activity')
    expect(await chart('Daily activity').findByText('Nothing matches these filters')).toBeTruthy()
    cleanup()
    mockApi(overviewRoutes({ 'GET /api/metrics/breakdowns': respond(503, { detail: 'x' }) }))
    page(<Overview />)
    await screen.findByText('Daily activity')
    expect(await chart('Daily activity').findByText('Could not be loaded')).toBeTruthy()
    expect(await chart('Brand performance').findByText('Could not be loaded')).toBeTruthy()
    expect(screen.queryByText('No customer conversations yet')).toBeNull()
  })

  it('the export says how many rows it has, and explains itself instead of saving an empty file', async () => {
    mockApi(overviewRoutes({ 'GET /api/conversations': { total: 9, page: 1, page_size: 8, items: [] } }))
    page(<Overview />)
    expect(await screen.findByRole('link', { name: /Export CSV · 9 rows/ })).toBeTruthy()
    cleanup()
    const empty = { 'GET /api/conversations': { total: 0, page: 1, page_size: 8, items: [] }, 'GET /api/data/summary': data }
    mockApi(overviewRoutes({ ...empty, 'GET /api/metrics/overview': ov({ conversations: 0 }) }))
    page(<Overview />)
    await screen.findByRole('group', { name: 'Conversations counted' }); await screen.findByText('Total conversations')
    expect(fireEvent.click(await screen.findByRole('link', { name: /Export CSV · 0 rows/ }))).toBe(false) // the download is stopped
    expect(await screen.findByText(/No customer conversations yet: there is nothing to export\. Choose another kind/)).toBeTruthy()
    cleanup(); resetToasts()
    mockApi(overviewRoutes(empty)) // customers exist, but a visitor may not see them
    page(<Overview />)
    fireEvent.click(await screen.findByRole('link', { name: /Export CSV · 0 rows/ }))
    expect(await screen.findByText('Sign in to export conversations with customers.')).toBeTruthy()
  })

  it('the desk list follows the filters like everything else', async () => {
    const api = mockApi(overviewRoutes())
    page(<Overview />, '/?brand=Wakefit&days=7')
    await screen.findByText('2,031')
    await waitFor(() => expect(Object.fromEntries(api.find('GET', '/api/conversations').find((r) => r.params.get('attention'))!.params)).toMatchObject({ brand: 'Wakefit', days: '7', scope: 'operational' }))
  })

  it('a metrics failure is shown, not a blank page', async () => {
    mockApi(overviewRoutes({ 'GET /api/metrics/overview': respond(503, { detail: 'database unreachable' }) }))
    page(<Overview />)
    expect(await screen.findByText('database unreachable')).toBeTruthy()
  })
})

const summaryOf = {
  total: 300, passed: 297, overall_accuracy: 99, outcome_accuracy: 100,
  per_language: { en: { n: 94, accuracy: 100 }, ta: { n: 49, accuracy: 93.9 } },
  per_action: { reattempt: { n: 97, accuracy: 100 }, opt_out: { n: 15, accuracy: 93.3 } },
  checks: { no_false_promises: { passed: 300, total: 300, rate: 100 }, reply_language: { passed: 297, total: 300, rate: 99 } },
  confusion: { reattempt: { reattempt: 97 }, opt_out: { opt_out: 14, no_reply: 1 } },
  failures: [{ id: 'CONV101', language: 'ta', gold: 'opt_out', predicted: 'no_reply', failed_checks: ['outcome'], transcript: [{ from: 'customer', text: 'vendaam' }] }],
  rescued: 183, llm_cost_usd: 0, llm_cost_inr_per_rescue: null, today: '2026-12-22', nlu: 'rules',
}
const runs = [{ id: 7, mode: 'offline', nlu: 'rules', status: 'finished', total: 300, passed: 297, started_at: '2026-12-22T05:00:00Z', finished_at: '2026-12-22T05:01:00Z', overall_accuracy: 99 }]

describe('Analytics (evaluation runs)', () => {
  it('no runs: explains how to start; running needs the token', async () => {
    mockApi({ 'GET /api/config': { llm_enabled: false }, 'GET /api/eval/runs': [] })
    page(<Analytics />)
    expect(await screen.findByText('No evaluation runs yet')).toBeTruthy()
    expect((screen.getByRole('button', { name: /Run evaluation/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('starting a run uses the rules; the LLM option only exists when Claude is configured', async () => {
    localStorage.setItem('ndr-ops-token', 't')
    const api = mockApi({ 'GET /api/config': { llm_enabled: false }, 'GET /api/eval/runs': [], 'POST /api/eval/runs': { id: 8 }, 'GET /api/eval/runs/8': { id: 8, status: 'running', finished_at: null, summary: null } })
    page(<Analytics />)
    fireEvent.click(await screen.findByRole('button', { name: /Run evaluation/ }))
    expect(await screen.findByText('Evaluation started on all 300 sample conversations')).toBeTruthy()
    expect(api.find('POST', '/api/eval/runs')[0].params.get('use_llm')).toBe('false')
    expect(screen.queryByRole('button', { name: 'Run with LLM assist' })).toBeNull()
  })

  it('a finished run: headline figures, weakest checks first, failures with transcripts, confusion matrix and CSV', async () => {
    mockApi({ 'GET /api/config': { llm_enabled: true }, 'GET /api/eval/runs': runs, 'GET /api/eval/runs/7': { id: 7, status: 'finished', finished_at: '2026-12-22T05:01:00Z', summary: summaryOf } })
    page(<Analytics />)
    expect(await screen.findByText('297 of 300, all checks passed')).toBeTruthy()
    expect(screen.getByText('₹0')).toBeTruthy()
    const checks = screen.getByText('Checks').closest('section')!
    expect(within(checks).getAllByRole('row').slice(1).map((r) => r.textContent)).toEqual(['reply_language297/30099%', 'no_false_promises300/300100%'])
    expect(screen.getByText('Failures (1)')).toBeTruthy()
    expect(screen.getByText('vendaam')).toBeTruthy()
    expect(screen.getByTitle('Opted out → No reply: 1')).toBeTruthy()
    expect(screen.getByRole('link', { name: /Results CSV/ }).getAttribute('href')).toBe('https://api.test.example/api/eval/runs/7/results.csv')
    const lang = screen.getByText('Accuracy by language').closest('section')!
    fireEvent.click(within(lang).getByRole('button', { name: 'Table' }))
    expect(within(lang).getAllByRole('row').map((r) => r.textContent)).toContain('Tamil93.949')
    const matrix = screen.getByText('Confusion matrix').closest('section')!
    fireEvent.click(within(matrix).getByRole('button', { name: 'Table' }))
    expect(within(matrix).getByRole('button', { name: 'Heatmap' })).toBeTruthy()
    expect(within(matrix).getByTitle('Re-attempt booked → Re-attempt booked: 97').textContent).toBe('97')
  })

  it('a running run says so; a failed run shows its status', async () => {
    mockApi({ 'GET /api/config': {}, 'GET /api/eval/runs': [{ ...runs[0], status: 'running' }], 'GET /api/eval/runs/7': { id: 7, status: 'running', summary: null } })
    page(<Analytics />)
    expect(await screen.findByText('Replaying 300 conversations…')).toBeTruthy()
    cleanup()
    mockApi({ 'GET /api/config': {}, 'GET /api/eval/runs': [{ ...runs[0], status: 'failed' }], 'GET /api/eval/runs/7': { id: 7, status: 'failed', summary: null } })
    page(<Analytics />)
    expect(await screen.findByText('Run failed')).toBeTruthy()
  })
})

describe('AI agent playground', () => {
  const u = { language: 'hinglish', intent: 'reattempt', flags: ['prompt_injection'], date: '2026-12-24', day_offset: 2, slot: 'morning', night_requested: false,
    address: { line1: null, landmark: null, city: null, pincode: null }, bare_pincode: '411021', confidence: 0.9, source: 'rules' }

  it('sends the text to the local parser and shows what it understood', async () => {
    const api = mockApi({ 'GET /api/config': { llm_enabled: false }, 'POST /api/agent/understand': u })
    page(<AgentPage />)
    fireEvent.click(screen.getByRole('button', { name: /Understand/ }))
    expect(await screen.findByText('2026-12-24 (day +2)')).toBeTruthy()
    expect(screen.getByText('reattempt')).toBeTruthy()
    expect(screen.getByText('411021')).toBeTruthy()
    expect(screen.getByText('prompt_injection')).toBeTruthy()
    expect(api.find('POST', '/api/agent/understand')[0].body).toEqual({ text: 'kal ghar pe nahi tha, parso subah theek hai' })
    expect(screen.getByText(/No LLM key is configured/)).toBeTruthy()
  })

  it('an example runs at once; an empty box cannot be sent; a night request is labelled', async () => {
    const api = mockApi({ 'GET /api/config': { llm_enabled: true, llm_model: 'claude-opus-5-6' }, 'POST /api/agent/understand': { ...u, slot: null, night_requested: true, flags: [] } })
    page(<AgentPage />)
    fireEvent.click(screen.getByRole('button', { name: 'STOP' }))
    expect(await screen.findByText('night (not offered)')).toBeTruthy()
    expect(api.find('POST', '/api/agent/understand')[0].body).toEqual({ text: 'STOP' })
    expect(await screen.findByText('claude-opus-5-6')).toBeTruthy()
    fireEvent.change(screen.getByLabelText('Customer message'), { target: { value: '  ' } })
    expect((screen.getByRole('button', { name: /Understand/ }) as HTMLButtonElement).disabled).toBe(true)
  })

  it('a parser failure is shown', async () => {
    mockApi({ 'GET /api/config': {}, 'POST /api/agent/understand': respond(500, { detail: 'parser crashed' }) })
    page(<AgentPage />)
    fireEvent.click(screen.getByRole('button', { name: /Understand/ }))
    expect(await screen.findByText('parser crashed')).toBeTruthy()
  })
})

describe('Evaluation scenarios', () => {
  it('lists the gold cases apart from conversations, with search, filters and pages', async () => {
    const item = { id: 'CONV001', language: 'hi', reason_code: 'ADDRESS_ISSUE', brand: 'Plum', customer_turns: [], expected_action: 'no_reply', expected_behaviour: null }
    const api = mockApi({ 'GET /api/config': {}, 'GET /api/eval/runs': [], 'GET /api/eval/scenarios': { total: 300, page: 1, page_size: 10, items: [item] } })
    const asked = () => Object.fromEntries(api.find('GET', '/api/eval/scenarios').at(-1)!.params)
    page(<Analytics />)
    expect(await screen.findByText('300 scenarios · page 1 of 30')).toBeTruthy()
    expect(screen.getByText('(never replies)')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Next scenarios' }))
    await waitFor(() => expect(asked().page).toBe('2'))
    fireEvent.change(screen.getByLabelText('Expected action'), { target: { value: 'rto' } })
    await waitFor(() => expect(asked()).toMatchObject({ page: '1', action: 'rto' }))
  })
})
