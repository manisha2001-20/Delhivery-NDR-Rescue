import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react'
import Overview from '@/pages/Overview'
import Analytics from '@/pages/Analytics'
import AgentPage from '@/pages/Agent'
import { mockApi, renderAt, resetToasts, respond, type Reply } from './harness'
import { summary } from './fixtures'
import type { Breakdowns, Overview as O } from '@/types'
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
