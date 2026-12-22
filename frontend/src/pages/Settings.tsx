import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, CircleAlert, CircleMinus, KeyRound, PackagePlus, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api, opsToken } from '@/lib/api'
import type { AppConfig, HealthCheck } from '@/types'
import { Button, Card, ErrorBox, Input, PageHeader, Select, Spinner } from '@/components/ui'
import { dateTime, LANG_LABEL, REASON_LABEL } from '@/lib/format'

type SyncStatus = { running: boolean; last_started: string | null; last_finished: string | null; last_result: Record<string, number> | null; last_error: string | null }

export default function SettingsPage() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const [token, setToken] = useState(opsToken.get())
  const [hasToken, setHasToken] = useState(!!opsToken.get())
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const health = useQuery({ queryKey: ['health-full'], queryFn: () => api.get<HealthCheck>('/api/health'), refetchInterval: 15_000 })
  const sync = useQuery({ queryKey: ['sync'], queryFn: () => api.get<SyncStatus>('/api/sync/status'), refetchInterval: (q) => (q.state.data?.running ? 2000 : 15000) })
  const [reason, setReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [lang, setLang] = useState('hi')
  const [channel, setChannel] = useState('web')

  const check = useMutation({
    mutationFn: async () => { opsToken.set(token.trim()); await api.post('/api/auth/check') },
    onSuccess: () => { setHasToken(true); toast.success('Token accepted. Desk actions enabled and PII visible.'); qc.invalidateQueries() },
    onError: (e) => { opsToken.set(''); setHasToken(false); toast.error(e.message) },
  })
  const runSync = useMutation({
    mutationFn: () => api.post<{ started: boolean; reason?: string }>('/api/sync'),
    onSuccess: (r) => { if (r.started) toast.success('Sync started'); else toast.info(r.reason || 'Not started'); qc.invalidateQueries({ queryKey: ['sync'] }) },
    onError: (e) => toast.error(e.message),
  })
  const sandbox = useMutation({
    mutationFn: () => api.post<{ awb: string; conversation_id: string }>('/api/sandbox/ndr', { reason_code: reason, language: lang, customer_name: 'Demo Customer', channel }),
    onSuccess: (r) => { toast.success(`Sandbox NDR ${r.awb} created and customer contacted`); nav(`/conversations/${r.conversation_id}`) },
    onError: (e) => toast.error(e.message),
  })
  const c = cfg.data

  return (
    <>
      <PageHeader title="Settings" subtitle="Desk access, TMS sync and the sandbox simulator." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Desk access" subtitle="The ops token is checked by the server. Without it the console is read-only and customer details are masked.">
          <form className="flex gap-2 p-4" onSubmit={(e) => { e.preventDefault(); check.mutate() }}>
            <div className="relative flex-1">
              <KeyRound className="absolute top-2.5 left-3 size-4 text-ink-3" />
              <Input type="password" className="pl-9" value={token} onChange={(e) => setToken(e.target.value)} placeholder="OPS_TOKEN" autoComplete="off" aria-label="Ops token" />
            </div>
            <Button variant="primary" type="submit" loading={check.isPending}>Unlock</Button>
            {hasToken && <Button type="button" onClick={() => { opsToken.set(''); setToken(''); setHasToken(false); qc.invalidateQueries(); toast('Locked') }}>Lock</Button>}
          </form>
          {hasToken && <p className="flex items-center gap-1.5 px-4 pb-4 text-xs text-[#006c10]"><CheckCircle2 className="size-3.5" />Desk actions enabled in this browser</p>}
        </Card>
        <Card title="TMS sync" subtitle="Polls every open NDR page (respecting the rate limit), imports new events and contacts each new customer once.">
          <div className="space-y-3 p-4 text-sm">
            {sync.isError ? <ErrorBox error={sync.error} /> : !sync.data ? <Spinner /> : (
              <dl className="grid grid-cols-[120px_1fr] gap-y-1">
                <dt className="text-ink-3">Status</dt><dd>{sync.data.running ? 'Running…' : 'Idle'}</dd>
                <dt className="text-ink-3">Last finished</dt><dd>{dateTime(sync.data.last_finished)}</dd>
                {sync.data.last_result && <><dt className="text-ink-3">Last result</dt><dd className="font-mono text-xs">{Object.entries(sync.data.last_result).map(([k, v]) => `${k}: ${v}`).join(' · ')}</dd></>}
                {sync.data.last_error && <><dt className="text-ink-3">Error</dt><dd className="text-[#9b1c1d]">{sync.data.last_error}</dd></>}
              </dl>
            )}
            <Button onClick={() => runSync.mutate()} loading={runSync.isPending || sync.data?.running} disabled={!hasToken}><RefreshCw className="size-3.5" />Sync now</Button>
          </div>
        </Card>
        <Card title="Sandbox simulator" subtitle="Creates a real NDR in the TMS sandbox and starts the conversation, so you can play the customer.">
          <form className="flex flex-wrap gap-2 p-4" onSubmit={(e) => { e.preventDefault(); sandbox.mutate() }}>
            <Select value={reason} onChange={(e) => setReason(e.target.value)} aria-label="Reason">
              {Object.entries(REASON_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </Select>
            <Select value={lang} onChange={(e) => setLang(e.target.value)} aria-label="Language">
              {['en', 'hi', 'ta'].map((l) => <option key={l} value={l}>{LANG_LABEL[l]}</option>)}
            </Select>
            <Select value={channel} onChange={(e) => setChannel(e.target.value)} aria-label="Channel">
              <option value="web">Web chat (simulator)</option>
              <option value="whatsapp" disabled={!(cfg.data?.whatsapp_configured && cfg.data?.pilot_phone_set)}>WhatsApp to my pilot phone</option>
            </Select>
            <Button variant="primary" type="submit" loading={sandbox.isPending} disabled={!hasToken}><PackagePlus className="size-3.5" />Create NDR</Button>
            {!(cfg.data?.whatsapp_configured && cfg.data?.pilot_phone_set) && (
              <p className="w-full text-xs text-ink-3">WhatsApp option: needs the WHATSAPP_* settings and PILOT_TEST_PHONE (your own number) on the server. Customers' numbers are never used for tests.</p>
            )}
          </form>
        </Card>
        <Card title="Runtime configuration" subtitle="Set through environment variables on the server">
          {!c ? <Spinner /> : (
            <dl className="grid grid-cols-[190px_1fr] gap-y-1.5 px-4 py-3 text-sm">
              <dt className="text-ink-3">TMS</dt><dd className="truncate font-mono text-xs">{c.tms_base_url} {c.tms_configured ? '· key set' : '· TMS_API_KEY missing'}</dd>
              <dt className="text-ink-3">Rate limit / retries</dt><dd>{c.rate_limit_per_minute} req/min · up to {c.max_retries} retries</dd>
              <dt className="text-ink-3">LLM assist</dt><dd>{c.llm_enabled ? c.llm_model : 'Off (ANTHROPIC_API_KEY not set)'}</dd>
              <dt className="text-ink-3">Reminder / hand-off</dt><dd>{c.reminder_after_minutes} min / +{c.handoff_after_reminder_minutes} min</dd>
              <dt className="text-ink-3">Auto-contact new NDRs</dt><dd>{c.auto_contact_new_ndrs ? `Yes, every ${Math.round(c.sync_interval_seconds / 60)} min` : 'No'}</dd>
              <dt className="text-ink-3">Opt-out scope</dt><dd>{c.opt_out_scope}</dd>
              <dt className="text-ink-3">Voice call (bonus)</dt><dd>{c.voice_provider === 'simulated' ? 'Simulated: call requests recorded, nothing dialled' : c.voice_provider === 'twilio' ? 'Twilio (real calls)' : 'Off (VOICE_PROVIDER=none)'}</dd>
              <dt className="text-ink-3">WhatsApp</dt><dd>{c.whatsapp_configured ? 'Cloud API configured' : 'Not connected: web chat and simulator only'}</dd>
              <dt className="text-ink-3">Escalation contact</dt><dd>{c.ops_contact}</dd>
            </dl>
          )}
        </Card>
        <Card title="System health" subtitle="Live from /api/health: database, integrations and request latency" className="lg:col-span-2">
          {health.isError ? <ErrorBox error={health.error} /> : !health.data ? <Spinner /> : <HealthGrid h={health.data} />}
        </Card>
      </div>
    </>
  )
}

function HealthGrid({ h }: { h: HealthCheck }) {
  const k = h.checks
  const rows: { name: string; state: 'ok' | 'off' | 'bad'; text: string }[] = [
    { name: 'Database', state: k.database.ok ? 'ok' : 'bad', text: k.database.ok ? `${k.database.dialect} · migration ${k.database.revision ?? '—'} · ${k.database.latency_ms} ms` : `unreachable (${k.database.error})` },
    { name: 'TMS sandbox', state: k.tms.configured ? 'ok' : 'bad', text: k.tms.configured ? `${k.tms.rate_limit_per_minute} req/min limiter` : 'TMS_API_KEY missing' },
    { name: 'Claude fallback', state: !k.llm.enabled ? 'off' : k.llm.circuit === 'open' ? 'bad' : 'ok', text: !k.llm.enabled ? 'off: rules-only understanding' : `${k.llm.model} · circuit ${k.llm.circuit}` },
    { name: 'WhatsApp', state: k.whatsapp.configured ? 'ok' : 'off', text: k.whatsapp.configured ? `configured · ${k.whatsapp.allowlist_size} allowlisted numbers` : 'not connected' },
    { name: 'Voice', state: k.voice.provider === 'none' ? 'off' : 'ok', text: k.voice.provider === 'simulated' ? 'simulated (nothing dialled)' : k.voice.provider === 'twilio' ? 'Twilio' : 'off' },
    { name: 'Background jobs', state: !k.jobs.enabled ? 'off' : k.jobs.last_error ? 'bad' : 'ok', text: !k.jobs.enabled ? 'disabled' : k.jobs.last_error ? `last sync failed: ${k.jobs.last_error}` : k.jobs.last_finished ? `last sync ${dateTime(k.jobs.last_finished)}` : 'waiting for first sync' },
  ]
  const icon = { ok: <CheckCircle2 className="size-4 text-good" aria-label="healthy" />, off: <CircleMinus className="size-4 text-ink-3" aria-label="off" />, bad: <CircleAlert className="size-4 text-critical" aria-label="problem" /> }
  const r = h.requests
  return (
    <div className="grid gap-x-6 px-4 py-3 text-sm md:grid-cols-2">
      <ul className="space-y-2">
        {rows.map((x) => (
          <li key={x.name} className="flex items-start gap-2">{icon[x.state]}<span className="w-32 shrink-0 font-medium">{x.name}</span><span className="text-ink-2">{x.text}</span></li>
        ))}
      </ul>
      <dl className="mt-3 grid grid-cols-[150px_1fr] gap-y-1.5 md:mt-0">
        <dt className="text-ink-3">Status</dt><dd className={h.status === 'ok' ? 'font-medium text-[#006c10]' : 'font-medium text-critical'}>{h.status} · v{h.version}</dd>
        <dt className="text-ink-3">Uptime</dt><dd>{Math.floor(r.uptime_s / 3600)} h {Math.floor((r.uptime_s % 3600) / 60)} min</dd>
        <dt className="text-ink-3">Requests served</dt><dd>{r.requests.toLocaleString('en-IN')} · {r.errors_5xx} server errors</dd>
        <dt className="text-ink-3">Latency (last 1,000)</dt><dd>p50 {r.p50_ms ?? '—'} ms · p95 {r.p95_ms ?? '—'} ms</dd>
      </dl>
    </div>
  )
}
