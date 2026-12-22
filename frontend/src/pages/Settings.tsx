import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, KeyRound, PackagePlus, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api, opsToken } from '@/lib/api'
import type { AppConfig } from '@/types'
import { Button, Card, ErrorBox, Input, PageHeader, Select, Spinner } from '@/components/ui'
import { dateTime, LANG_LABEL, REASON_LABEL } from '@/lib/format'

type SyncStatus = { running: boolean; last_started: string | null; last_finished: string | null; last_result: Record<string, number> | null; last_error: string | null }

export default function SettingsPage() {
  const qc = useQueryClient()
  const nav = useNavigate()
  const [token, setToken] = useState(opsToken.get())
  const [hasToken, setHasToken] = useState(!!opsToken.get())
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const sync = useQuery({ queryKey: ['sync'], queryFn: () => api.get<SyncStatus>('/api/sync/status'), refetchInterval: (q) => (q.state.data?.running ? 2000 : 15000) })
  const [reason, setReason] = useState('CUSTOMER_NOT_REACHABLE')
  const [lang, setLang] = useState('hi')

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
    mutationFn: () => api.post<{ awb: string; conversation_id: string }>('/api/sandbox/ndr', { reason_code: reason, language: lang, customer_name: 'Demo Customer' }),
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
            <Button variant="primary" type="submit" loading={sandbox.isPending} disabled={!hasToken}><PackagePlus className="size-3.5" />Create NDR</Button>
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
              <dt className="text-ink-3">Voice call (bonus)</dt><dd>{c.voice_provider === 'simulated' ? 'Simulated: call requests recorded, no telephony vendor' : 'Off (VOICE_PROVIDER=none)'}</dd>
              <dt className="text-ink-3">Escalation contact</dt><dd>{c.ops_contact}</dd>
            </dl>
          )}
        </Card>
      </div>
    </>
  )
}
