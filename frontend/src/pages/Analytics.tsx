import { useState } from 'react'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FlaskConical, Info } from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUrl, can, saveCsv } from '@/lib/api'
import { Scenarios } from '@/components/scenarios'
import type { AppConfig, EvalRunSummary, EvalSummary } from '@/types'
import { Button, Card, Empty, ErrorBox, Kpi, PageHeader, Select, Spinner } from '@/components/ui'
import { BarList, ChartCard, RateBars } from '@/components/charts'
import { cn, dateTime, label, LANG_LABEL, OUTCOME_LABEL } from '@/lib/format'

type RunDetail = { id: number; status: string; nlu: string; summary: EvalSummary | null; started_at: string; finished_at: string | null }

// Sequential blue ramp (reference palette steps 100→650) for the confusion matrix.
const RAMP = ['#f3f8fe', '#cce3fd', '#9dc8f7', '#6aabf1', '#338ced', '#1b64be', '#0f4a96']

export default function Analytics() {
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const runs = useQuery({ queryKey: ['eval-runs'], queryFn: () => api.get<EvalRunSummary[]>('/api/eval/runs'), refetchInterval: (q) => (q.state.data?.some((r) => r.status === 'running') ? 3000 : false) })
  const [picked, setSel] = useState<number | null>(null)
  const sel = picked ?? runs.data?.[0]?.id ?? null
  const run = useQuery({
    queryKey: ['eval-run', sel],
    queryFn: () => api.get<RunDetail>(`/api/eval/runs/${sel}`),
    enabled: sel !== null,
    refetchInterval: (q) => (q.state.data?.status === 'running' ? 3000 : false),
  })
  const start = useMutation({
    mutationFn: (useLlm: boolean) => api.post<{ id: number }>('/api/eval/runs', undefined, { use_llm: useLlm }),
    onSuccess: (r) => { toast.success('Evaluation started on all 300 sample conversations'); setSel(r.id); qc.invalidateQueries({ queryKey: ['eval-runs'] }) },
    onError: (e) => toast.error(e.message),
  })
  const s = run.data?.summary

  return (
    <>
      <PageHeader
        title="Analytics"
        subtitle="Agent accuracy measured against the 300 labelled sample conversations. Every number below comes from a real run."
        actions={
          <>
            {!!runs.data?.length && (
              <Select value={sel ?? ''} onChange={(e) => setSel(Number(e.target.value))} aria-label="Evaluation run">
                {runs.data.map((r) => <option key={r.id} value={r.id}>Run #{r.id} · {r.nlu} · {r.status}{r.overall_accuracy != null ? ` · ${r.overall_accuracy}%` : ''}</option>)}
              </Select>
            )}
            {sel != null && run.data?.status === 'finished' && (
              <a href={apiUrl(`/api/eval/runs/${sel}/results.csv`)} onClick={saveCsv} download className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-white px-3 text-sm font-medium hover:bg-canvas"><Download className="size-4" aria-hidden />Results CSV</a>
            )}
            <Button variant="primary" onClick={() => start.mutate(false)} loading={start.isPending} disabled={!can('supervise')}><FlaskConical className="size-3.5" />Run evaluation</Button>
            {cfg.data?.llm_enabled && <Button onClick={() => start.mutate(true)} disabled={!can('supervise')}>Run with LLM assist</Button>}
          </>
        }
      />
      <div className="mb-4 flex items-start gap-2 rounded-lg border border-brand-100 bg-brand-50 px-3 py-2.5 text-xs text-brand-900">
        <Info className="mt-0.5 size-4 shrink-0" />
        <span>Each sample is replayed end to end against an in-memory copy of the TMS rules, and scored on the outcome and on what was actually written (date and slot, address and pincode, prepaid, RTO, opt-out, no extra writes, no promises, reply language, no PII sent to the LLM). The rule parser was built while looking at these samples, so treat this as an upper bound. The test suite also holds unseen phrasings.</span>
      </div>
      {runs.isError ? <ErrorBox error={runs.error} /> : runs.isLoading ? <Spinner /> : !runs.data?.length ? (
        <Card><Empty title="No evaluation runs yet" hint="Sign in as a supervisor in Settings, then click Run evaluation. It takes about 30 seconds." icon={<FlaskConical className="size-5" />} /></Card>
      ) : !run.data ? <Spinner /> : run.data.status === 'running' ? <Card><Spinner label="Replaying 300 conversations…" /></Card> : !s ? (
        <Card><ErrorBox error={new Error(`Run ${run.data.status}`)} /></Card>
      ) : (
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Kpi label="Fully correct conversations" tone="good" value={`${s.overall_accuracy}%`} hint={`${s.passed} of ${s.total}, all checks passed`} icon={<FlaskConical className="size-4" />} />
            <Kpi label="Outcome accuracy" value={`${s.outcome_accuracy}%`} hint="right final action" icon={<FlaskConical className="size-4" />} />
            <Kpi label="No false promises" value={`${s.checks.no_false_promises?.rate ?? '—'}%`} hint="refund, discount, free delivery" icon={<FlaskConical className="size-4" />} />
            <Kpi label="LLM cost per rescue" value={s.llm_cost_inr_per_rescue == null ? '₹0' : `₹${s.llm_cost_inr_per_rescue}`} hint={`${s.llm_cost_usd ? s.nlu : "no paid model called"} · ${s.rescued} rescues · ${dateTime(run.data.finished_at)}`} icon={<FlaskConical className="size-4" />} />
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <ChartCard title="Accuracy by language" subtitle="Share of conversations passing every check"
              table={{ columns: ['Language', 'Accuracy %', 'Samples'], rows: Object.entries(s.per_language).map(([k, v]) => [label(LANG_LABEL, k), v.accuracy, v.n]) }}>
              <RateBars data={Object.entries(s.per_language).map(([k, v]) => ({ name: label(LANG_LABEL, k), value: v.accuracy, n: v.n }))} />
            </ChartCard>
            <ChartCard title="Accuracy by expected action"
              table={{ columns: ['Action', 'Accuracy %', 'Samples'], rows: Object.entries(s.per_action).map(([k, v]) => [label(OUTCOME_LABEL, k), v.accuracy, v.n]) }}>
              <BarList suffix="%" data={Object.entries(s.per_action).map(([k, v]) => ({ name: label(OUTCOME_LABEL, k), value: v.accuracy })).sort((a, z) => a.value - z.value)} />
            </ChartCard>
          </div>
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Checks" subtitle="Each conversation is scored on the checks that apply to it">
              <table className="w-full text-sm">
                <thead className="text-left text-xs text-ink-3"><tr><th className="px-4 py-2 font-medium">Check</th><th className="px-4 py-2 text-right font-medium">Passed</th><th className="px-4 py-2 text-right font-medium">Rate</th></tr></thead>
                <tbody>
                  {Object.entries(s.checks).sort((a, z) => a[1].rate - z[1].rate).map(([k, v]) => (
                    <tr key={k} className="border-t border-line">
                      <td className="px-4 py-1.5 font-mono text-xs">{k}</td>
                      <td className="px-4 py-1.5 text-right tabular-nums text-ink-2">{v.passed}/{v.total}</td>
                      <td className={cn('px-4 py-1.5 text-right font-medium tabular-nums', v.rate < 100 && 'text-[#9b1c1d]')}>{v.rate}%</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
            <Confusion m={s.confusion} />
          </div>
          <Card title={`Failures (${s.failures.length})`} subtitle="Conversations that missed at least one check, with the transcript">
            {!s.failures.length ? <Empty title="No failures in this run" /> : (
              <ul className="divide-y divide-line">
                {s.failures.map((f) => (
                  <li key={f.id} className="px-4 py-3 text-sm">
                    <details>
                      <summary className="cursor-pointer">
                        <span className="font-mono text-xs">{f.id}</span> · {label(LANG_LABEL, f.language)} · expected <b>{f.gold}</b>, got <b>{f.predicted}</b>
                        <span className="text-xs text-[#9b1c1d]"> · {f.failed_checks.join(', ')}</span>
                      </summary>
                      <div className="mt-2 space-y-1 rounded-lg bg-canvas p-3 text-xs">
                        {f.transcript.map((t, i) => <div key={i}><b className="text-ink-2">{t.from}:</b> {t.text}</div>)}
                      </div>
                    </details>
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
      )}
      <Scenarios />
    </>
  )
}

function Confusion({ m }: { m: Record<string, Record<string, number>> }) {
  const gold = Object.keys(m)
  const pred = Array.from(new Set([...gold, ...Object.values(m).flatMap((r) => Object.keys(r))]))
  const max = Math.max(1, ...Object.values(m).flatMap((r) => Object.values(r)))
  const [asTable, setAsTable] = useState(false)
  return (
    <Card title="Confusion matrix" subtitle="Rows: expected action · columns: what the agent did. Darker = more conversations."
      action={<button onClick={() => setAsTable(!asTable)} className="rounded-md px-2 py-1 text-xs text-ink-2 hover:bg-canvas">{asTable ? 'Heatmap' : 'Table'}</button>}>
      <div className="overflow-x-auto p-3">
        <table className="text-[11px]">
          <thead>
            <tr><th />{pred.map((p) => <th key={p} className="p-0 align-bottom font-medium text-ink-3"><div className="relative h-28 w-7"><span className="absolute bottom-1 left-3.5 origin-bottom-left -rotate-50 text-left whitespace-nowrap">{label(OUTCOME_LABEL, p)}</span></div></th>)}</tr>
          </thead>
          <tbody>
            {gold.map((g) => (
              <tr key={g}>
                <th className="pr-2 text-right font-medium whitespace-nowrap text-ink-2">{label(OUTCOME_LABEL, g)}</th>
                {pred.map((p) => {
                  const v = m[g]?.[p] || 0
                  const step = v === 0 ? 0 : Math.min(RAMP.length - 1, 1 + Math.floor(((RAMP.length - 2) * v) / max))
                  return (
                    <td key={p} className="p-[1px]">
                      <div title={`${label(OUTCOME_LABEL, g)} → ${label(OUTCOME_LABEL, p)}: ${v}`}
                        className={cn('grid size-7 place-items-center rounded-[3px] tabular-nums', g === p && v > 0 && 'ring-1 ring-ink/40')}
                        style={asTable ? { background: '#fff', border: '1px solid #e6e8ec' } : { background: RAMP[step], color: step >= 4 ? '#fff' : '#191919' }}>
                        {v || ''}
                      </div>
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
