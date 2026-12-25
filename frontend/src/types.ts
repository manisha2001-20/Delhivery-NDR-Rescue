export type Overview = {
  total_ndr: number
  not_contacted?: number  // absent on an API older than this console
  auto_contact?: boolean
  conversation_sources?: Record<string, number>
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
  llm_handled_messages: number
  status_groups: Partial<Record<StatusGroup, number>>
}

export type Origin = 'dataset' | 'evaluation' | 'sandbox' | 'live' | 'demo'
export type Scope = 'operational' | 'simulation' | 'evaluation' | 'demo'
export type Part = Exclude<Scope, 'demo'>

/** The latest TMS write of a conversation, with what the TMS really answered. */
export type Writeback = { type: string; status: string; http_status: number | null; attempts: number; error: string | null; at?: string | null }
export type LastMessage = { text: string; at: string | null; sender: string } | null

export type DataSummary = {
  dataset: { events_in_file: number | null; imported: number }
  ndr_events: number
  shipments: number
  unique_awbs: number
  ndrs_by_origin: Record<Origin, number>
  conversations: Record<Scope, number>
  scenarios: { total: number | null; last_run: { id: number; passed: number; total: number } | null }
}

export type WorkflowStatus =
  | 'NDR_DETECTED' | 'AWAITING_CONTACT' | 'AWAITING_RESPONSE' | 'CONVERSATION_STARTED'
  | 'RESOLVED' | 'RTO_CONFIRMED' | 'ESCALATED' | 'OPTED_OUT'

/** How many eligible NDRs have a simulated demo conversation. */
export type Coverage = {
  shipments: number; eligible: number; ineligible: number; ineligible_by_reason: Record<string, number>
  conversations: number; completed: number; pending: number; escalated: number
  covered: number; percent: number | null; eligible_without_demo: number; invalid: number; duplicates: number
}

export type WorkflowSummary = {
  coverage?: Coverage  // absent on an API older than this console
  shipments: number
  matched_to_ndr: number
  connected: Record<Part, number>
  conversations: Record<Part, number>
  writebacks: Record<Part, { succeeded: number; failed: number; pending: number }>
  without_conversation: number
  eligible: number
  eligible_by_reason: Record<string, number>
  blocked: Record<string, number>
  statuses: Record<Part, Record<WorkflowStatus, number>>
  links: Record<string, number>  // problems: each should be 0
}

/** What the agent would do next. Reading it sends nothing. */
export type WorkflowPlan = {
  status: WorkflowStatus
  eligible: boolean
  blocked_by: string | null
  blocked_reason: string | null
  next_action: string
  due_at: string | null
  message_preview: string | null
  language: string
  offers: string[]
  starts: 'automatic' | 'desk' | null
  channels: { web_chat: boolean; whatsapp: boolean; voice: boolean }
  limits: { reminders: number; unclear_answers: number; voice_calls: number }
  simulation?: { allowed: boolean; reason: string | null }
  conversation?: { id: string; scope: Scope } | null
  customer_message?: LastMessage
  agent_message?: LastMessage
  writeback?: Writeback | null
}

export type Scenario = {
  id: string
  language: string
  reason_code: string
  brand: string | null
  customer_turns: string[]
  expected_action: string
  expected_behaviour: string | null
}

export type StatusGroup = 'pending' | 'escalated' | 'resolved'

export type Breakdowns = {
  funnel: { step: string; value: number }[]
  status_groups: Partial<Record<StatusGroup, number>>
  resolution_time: { bucket: string; value: number }[]
  escalation_reasons: Record<string, number>
  delivery_status: Record<string, number>
  voice_calls: Record<string, number>
  filters: { brands: string[]; languages: string[] }
  reasons_all_ndrs: Record<string, number>
  by_language: Record<string, Record<string, number>>
  by_reason: Record<string, Record<string, number>>
  by_brand: Record<string, Record<string, number>>
  daily: { day: string; contacted?: number; rescued?: number; rto?: number; escalated?: number }[]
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
  origin?: Origin  // absent on an API older than this console, like those below
  eligible?: boolean
  scope?: Scope | null
  customer_message?: LastMessage
  agent_message?: LastMessage
  writeback?: Writeback | null
  workflow?: WorkflowStatus
  blocked_by?: string | null
  next_action?: string
  latest_action?: { kind: string; at: string | null }
  tms_status?: string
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
  delivery_status?: string | null
  delivery_error?: string | null
  created_at: string
}

export type ConversationDetail = {
  id: string
  state: string
  mode: 'ai' | 'human'
  owner?: string | null  // who took it over; only for the desk
  owner_is_you?: boolean
  outcome: string | null
  language: string
  source: string
  channel?: string
  status_group?: StatusGroup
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
    ndr_id?: string | null  // absent on an API older than this console
    attempt_no?: number | null
    reason_code: string
    courier_remark: string
    attempted_at: string
  }
  messages: ChatMessage[]
  voice_calls?: VoiceCallRow[]
  scope?: Scope
  actions?: (Writeback & { id: number; created_at?: string | null; completed_at?: string | null })[]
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
  channel?: string
  status_group?: StatusGroup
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
  voice_calls_enabled: boolean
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
  public_view?: 'masked' | 'demo' | 'off'
  shared_token?: boolean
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
  whatsapp_configured?: boolean
  pilot_phone_set?: boolean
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

export type VoiceCallRow = {
  id: number
  provider: string
  attempt: number
  status: string
  language: string
  script: string
  error: string | null
  digits: string | null
  created_at: string
}

export type HealthCheck = {
  status: 'ok' | 'degraded'
  version: string
  checks: {
    database: { ok: boolean; dialect?: string; revision?: string | null; latency_ms?: number; error?: string }
    // what follows, and `requests`, only for people who signed in; see Settings
    tms: { configured: boolean; base_url: string; rate_limit_per_minute: number }
    llm: { enabled: boolean; model: string | null; circuit: 'open' | 'closed'; disabled_reason?: string | null; last_error?: string | null; config_problems?: string[] }
    whatsapp: { configured: boolean; allowlist_size: number; config_problems?: string[] }
    voice: { provider: string; live: boolean; config_problems?: string[] }
    jobs: { enabled: boolean; running: boolean; last_finished: string | null; last_error: string | null }
  }
  requests: { uptime_s: number; requests: number; errors_5xx: number; p50_ms: number | null; p95_ms: number | null }
}

export type TargetStatus = 'MET' | 'NOT_MET' | 'INFO' | 'NOT_YET_MEASURABLE'
export type BusinessMetric = {
  key: string
  label: string
  value: number | null
  unit: string
  n: number
  target: string | null
  status: TargetStatus
  data_required: string
  note: string
  median_minutes?: number | null
}
export type BusinessTargets = {
  scope: 'real' | 'all'
  data_source: 'sandbox' | 'tms'
  real_world: boolean
  conversations: number
  metrics: BusinessMetric[]
  note: string
}
