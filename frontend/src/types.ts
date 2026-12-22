export type Overview = {
  total_ndr: number
  conversations: number
  contacted: number
  resolved: number
  rescued: number
  rto_confirmed: number
  rescue_rate: number | null
  rescue_rate_of_decided: number | null
  avg_minutes_to_resolve: number | null
  median_minutes_to_resolve: number | null
  pending: number
  human_handoffs: number
  opted_out: number
  rto_cost_avoided_inr: [number, number]
  ai_cost_inr: number
  ai_cost_inr_per_rescue: number | null
}

export type Breakdowns = {
  reasons_all_ndrs: Record<string, number>
  by_language: Record<string, Record<string, number>>
  by_reason: Record<string, Record<string, number>>
  by_brand: Record<string, Record<string, number>>
  daily: { day: string; contacted?: number; rescued?: number; rto?: number }[]
  outcomes: Record<string, number>
  states: Record<string, number>
  actions: Record<string, number>
}

export type ShipmentRow = {
  awb: string
  ndr_id: string
  brand: string
  reason_code: string
  courier_remark: string
  attempt_no: number
  attempted_at: string | null
  customer: string
  city: string | null
  language: string
  shipment_status: string
  payment_mode: string
  cod_amount: number
  conversation_id: string | null
  state: string
  mode: string | null
  outcome: string | null
  source: string
  opted_out: boolean
  updated_at: string | null
}

export type Paged<T> = { total: number; page: number; page_size: number; items: T[] }

export type TimelineItem = {
  id: number
  at: string
  kind: string
  conversation_id: string | null
  customer_text: string | null
  ai_decision: string | null
  api_action: string | null
  api_result: string | null
  shipment_status: string | null
  human: boolean
}

export type ChatMessage = {
  id: number
  direction: 'inbound' | 'outbound'
  sender: 'customer' | 'ai' | 'human' | 'system'
  text: string
  language: string | null
  intent: string | null
  nlu: Record<string, unknown> | null
  decision?: {
    intent: string | null
    language: string
    confidence: number | null
    understood_by: string
    action: string
    action_status: string
    requires_confirmation: boolean
    extracted_information: Record<string, string | boolean>
    next_state: string
    reason: string
    customer_reply: string | null
  } | null
  created_at: string
}

export type ConversationDetail = {
  id: string
  state: string
  mode: 'ai' | 'human'
  outcome: string | null
  language: string
  source: string
  handoff_reason: string | null
  reminders_sent: number
  created_at: string
  resolved_at: string | null
  pending_action: Record<string, string> | null
  shipment: {
    awb: string
    brand: string
    status: string
    payment_mode: string
    cod_amount: number
    next_attempt: { date: string; slot: string } | null
    items: { name: string; qty: number; sku: string }[]
    city: string
    opted_out: boolean
    customer: string
    reason_code: string
    courier_remark: string
    attempted_at: string
  }
  messages: ChatMessage[]
  timeline: TimelineItem[]
  pii_revealed: boolean
}

export type ConversationSummary = {
  id: string
  awb: string
  brand: string
  reason_code: string | null
  customer: string
  state: string
  mode: string
  outcome: string | null
  language: string
  source: string
  handoff_reason: string | null
  reminders_sent: number
  created_at: string
  updated_at: string
  last_message: string | null
  last_message_from: string | null
  message_count: number
}

export type Brand = {
  id: number
  name: string
  tone: 'friendly' | 'formal'
  supported_languages: string[]
  allowed_actions: string[]
  greeting: string
  signoff: string
  updated_at: string
}

export type ApiLogRow = {
  id: number
  at: string
  tenant: string
  method: string
  path: string
  status: number | null
  attempt: number
  ms: number
  idempotency_key: string | null
  replayed: boolean
  error: string | null
}

export type AppConfig = {
  llm_enabled: boolean
  llm_model: string | null
  tms_base_url: string
  tms_configured: boolean
  rate_limit_per_minute: number
  max_retries: number
  reminder_after_minutes: number
  handoff_after_reminder_minutes: number
  auto_contact_new_ndrs: boolean
  sync_interval_seconds: number
  opt_out_scope: string
  ops_contact: string
  languages: string[]
  states: string[]
  supported_actions: string[]
  voice_provider?: string
}

export type EvalRunSummary = {
  id: number
  mode: string
  nlu: string
  status: string
  total: number
  passed: number
  started_at: string
  finished_at: string | null
  overall_accuracy: number | null
}

export type EvalSummary = {
  total: number
  passed: number
  overall_accuracy: number
  outcome_accuracy: number
  per_language: Record<string, { n: number; accuracy: number }>
  per_action: Record<string, { n: number; accuracy: number }>
  checks: Record<string, { passed: number; total: number; rate: number }>
  confusion: Record<string, Record<string, number>>
  failures: { id: string; language: string; gold: string; predicted: string; failed_checks: string[]; transcript: { from: string; text: string }[] }[]
  rescued: number
  llm_cost_usd: number
  llm_cost_inr_per_rescue: number | null
  llm_calls?: number
  today: string
  nlu: string
}
