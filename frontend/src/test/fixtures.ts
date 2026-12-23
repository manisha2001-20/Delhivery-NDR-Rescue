// Response shapes as the backend sends them (masked, as an anonymous read returns them). Synthetic values only.
import type { Brand, ConversationDetail, ConversationSummary, HealthCheck, ShipmentRow, TimelineItem } from '@/types'

export const row = (over: Partial<ShipmentRow> = {}): ShipmentRow => ({
  awb: 'AWB1001', ndr_id: 'NDR-1', brand: 'Wakefit', reason_code: 'CUSTOMER_NOT_REACHABLE', courier_remark: 'Phone switched off',
  attempt_no: 1, attempted_at: '2026-12-22T05:00:00Z', customer: 'A*** V***', city: 'Pune', language: 'hi',
  shipment_status: 'NDR', payment_mode: 'COD', cod_amount: 1499, conversation_id: 'c1', state: 'WAITING_FOR_CUSTOMER',
  mode: 'ai', outcome: null, source: 'poll', opted_out: false, updated_at: '2026-12-22T05:10:00Z', ...over,
})

export const tl = (over: Partial<TimelineItem> = {}): TimelineItem => ({
  id: 1, at: '2026-12-22T05:10:00Z', kind: 'AI_MESSAGE', conversation_id: 'c1', customer_text: null,
  ai_decision: 'opener for CUSTOMER_NOT_REACHABLE', api_action: null, api_result: null, shipment_status: 'NDR', human: false, ...over,
})

export const brand = (over: Partial<Brand> = {}): Brand => ({
  id: 1, name: 'Wakefit', tone: 'friendly', supported_languages: ['en', 'hi', 'hinglish', 'ta'],
  allowed_actions: ['reattempt', 'address_update', 'prepaid', 'rto'], greeting: 'Hi!', signoff: 'Team Wakefit',
  voice_calls_enabled: true, updated_at: '2026-12-22T05:00:00Z', ...over,
})

export const summary = (over: Partial<ConversationSummary> = {}): ConversationSummary => ({
  id: 'c1', awb: 'AWB1001', brand: 'Wakefit', reason_code: 'CUSTOMER_NOT_REACHABLE', customer: 'A*** V***',
  state: 'WAITING_FOR_CUSTOMER', mode: 'ai', outcome: null, language: 'hi', source: 'live', channel: 'web',
  status_group: 'pending', handoff_reason: null, reminders_sent: 0, created_at: '2026-12-22T05:10:00Z',
  updated_at: '2026-12-22T05:12:00Z', last_message: 'Kal shaam ko bhej do', last_message_from: 'customer', message_count: 2, ...over,
})

export const conversation = (over: Partial<ConversationDetail> = {}): ConversationDetail => ({
  id: 'c1', state: 'WAITING_FOR_CUSTOMER', mode: 'ai', outcome: null, language: 'en', source: 'live', channel: 'web',
  status_group: 'pending', handoff_reason: null, reminders_sent: 0, created_at: '2026-12-22T05:10:00Z', resolved_at: null,
  pending_action: null,
  shipment: {
    awb: 'AWB1001', brand: 'Wakefit', status: 'NDR', payment_mode: 'COD', cod_amount: 1499, next_attempt: null,
    items: [{ name: 'Mattress', qty: 1, sku: 'M1' }], city: 'Pune', opted_out: false, customer: 'A*** V***',
    reason_code: 'CUSTOMER_NOT_REACHABLE', courier_remark: 'Phone switched off', attempted_at: '2026-12-22T05:00:00Z',
  },
  messages: [
    { id: 1, direction: 'outbound', sender: 'ai', text: 'Hi, we could not deliver your Wakefit order.', language: 'en', intent: null, nlu: null, created_at: '2026-12-22T05:10:00Z' },
  ],
  voice_calls: [],
  timeline: [tl()],
  pii_revealed: false,
  ...over,
})

export const health = (over: Partial<HealthCheck['checks']> = {}): HealthCheck => ({
  status: 'ok', version: '1.1.0',
  checks: {
    database: { ok: true, dialect: 'postgresql', revision: '0002', latency_ms: 3 },
    tms: { configured: true, base_url: 'https://tms.example', rate_limit_per_minute: 30 },
    llm: { enabled: false, model: null, circuit: 'closed', disabled_reason: null, last_error: null, config_problems: [] },
    whatsapp: { configured: false, allowlist_size: 0, config_problems: [] },
    voice: { provider: 'simulated', live: false, config_problems: [] },
    jobs: { enabled: true, running: false, last_finished: '2026-12-22T05:00:00Z', last_error: null },
    ...over,
  },
  requests: { uptime_s: 7260, requests: 1234, errors_5xx: 0, p50_ms: 8, p95_ms: 40 },
})
