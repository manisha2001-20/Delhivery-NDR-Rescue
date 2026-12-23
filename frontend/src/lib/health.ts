import type { HealthCheck } from '@/types'
import { dateTime } from '@/lib/format'

export type HealthRow = { name: string; state: 'ok' | 'off' | 'bad'; text: string }

const LLM_REASON: Record<string, string> = {
  api_key_rejected: 'API key rejected by Anthropic: replace ANTHROPIC_API_KEY, then restart',
  permission_denied: 'key lacks permission for this model',
  model_not_found: 'model not found: check LLM_MODEL',
  insufficient_credits: 'no Anthropic credits: retried hourly',
}

const problems = (p?: string[]) => (p && p.length ? p.join('; ') : '')

/** One line per dependency. An integration is only "ok" when it can really work; a configuration
 *  problem or a provider refusal is shown as a problem with its reason, never as healthy. */
export function healthRows(h: HealthCheck): HealthRow[] {
  const k = h.checks
  const llmBad = k.llm.disabled_reason ? LLM_REASON[k.llm.disabled_reason] ?? k.llm.disabled_reason : problems(k.llm.config_problems)
  const waBad = problems(k.whatsapp.config_problems)
  const vBad = problems(k.voice.config_problems)
  return [
    { name: 'Database', state: k.database.ok ? 'ok' : 'bad', text: k.database.ok ? `${k.database.dialect} · migration ${k.database.revision ?? '—'} · ${k.database.latency_ms} ms` : `unreachable (${k.database.error})` },
    { name: 'TMS sandbox', state: k.tms.configured ? 'ok' : 'bad', text: k.tms.configured ? `${k.tms.rate_limit_per_minute} req/min limiter` : 'TMS_API_KEY missing' },
    {
      name: 'Claude fallback',
      state: llmBad ? 'bad' : !k.llm.enabled ? 'off' : k.llm.circuit === 'open' ? 'bad' : 'ok',
      text: llmBad ? `off: ${llmBad}` : !k.llm.enabled ? 'off: rules-only understanding' : `${k.llm.model} · circuit ${k.llm.circuit}${k.llm.last_error ? ` · last error ${k.llm.last_error}` : ''}`,
    },
    {
      name: 'WhatsApp',
      state: waBad ? 'bad' : k.whatsapp.configured ? 'ok' : 'off',
      text: waBad ? `not usable: ${waBad}` : k.whatsapp.configured ? `configured · ${k.whatsapp.allowlist_size} allowlisted numbers` : 'not connected',
    },
    {
      name: 'Voice',
      state: k.voice.provider === 'none' ? 'off' : vBad || (k.voice.provider === 'twilio' && !k.voice.live) ? 'bad' : 'ok',
      text: k.voice.provider === 'simulated' ? 'simulated (nothing dialled)'
        : k.voice.provider === 'twilio' ? (k.voice.live ? 'Twilio: real calls can be placed' : `Twilio not usable${vBad ? `: ${vBad}` : ''}`)
        : 'off',
    },
    { name: 'Background jobs', state: !k.jobs.enabled ? 'off' : k.jobs.last_error ? 'bad' : 'ok', text: !k.jobs.enabled ? 'disabled' : k.jobs.last_error ? `last sync failed: ${k.jobs.last_error}` : k.jobs.last_finished ? `last sync ${dateTime(k.jobs.last_finished)}` : 'waiting for first sync' },
  ]
}
