import type { MouseEvent } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, Download, Hourglass, IndianRupee, MessageSquareText, PackageX, PhoneCall, RotateCcw, Users, X } from 'lucide-react'
import { toast } from 'sonner'
import { api, apiUrl, saveCsv } from '@/lib/api'
import type { Breakdowns, BusinessTargets, ConversationSummary, Overview as O, Paged, StatusGroup } from '@/types'
import { DataCard } from '@/components/data'
import { useDataSummary, useWorkflowSummary } from '@/lib/data'
import { CoverageCard, WorkflowTable } from '@/components/workflow'
import { TargetsCard } from '@/components/targets'
import { Button, Card, Empty, ErrorBox, Kpi, ModeBadge, PageHeader, Select, Spinner, StateBadge } from '@/components/ui'
import { BarList, ChartCard, Funnel, RateBars, TrendChart } from '@/components/charts'
import { cn, inr, label, LANG_LABEL, minutes, OUTCOME_LABEL, REASON_LABEL, SCOPE_LABEL, timeAgo } from '@/lib/format'

const FILTER_KEYS = ['days', 'brand', 'language', 'channel', 'scope'] as const

const KINDS = [['operational', 'Operational', 'Conversations with customers'], ['simulation', 'Demo (simulated)', 'Somebody of ours played the customer. Nobody was messaged'],
  ['evaluation', 'Evaluation', 'Automatic tests of the agent. No customers'], ['demo', 'Prepared demo set', 'Demo records, never customers']] as const
const day = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' })

const GROUPS: { key: StatusGroup; label: string; hint: string; icon: typeof Clock; cls: string }[] = [
  { key: 'pending', label: 'Pending', hint: 'AI is waiting for or working with the customer', icon: Hourglass, cls: 'border-brand-100 bg-brand-50 text-brand-700' },
  { key: 'escalated', label: 'Escalated', hint: 'With the NDR desk: no reply, takeover or TMS issue', icon: AlertTriangle, cls: 'border-warning/40 bg-warning/10 text-[#7a5200]' },
  { key: 'resolved', label: 'Resolved', hint: 'Rescued, RTO confirmed, opted out or closed', icon: CheckCircle2, cls: 'border-good/30 bg-good/10 text-[#006c10]' },
]

export default function Overview() {
  const [params, setParams] = useSearchParams()
  const filters = Object.fromEntries(FILTER_KEYS.map((k) => [k, params.get(k) || ''])) as Record<(typeof FILTER_KEYS)[number], string>
  const scope = filters.scope || 'operational'  // tests and demo records are never mixed into the customer figures
  const view = { ...filters, scope }
  const setFilter = (k: string, v: string) => {
    const next = new URLSearchParams(params)
    if (v) next.set(k, v)
    else next.delete(k)
    setParams(next, { replace: true })
  }
  const active = FILTER_KEYS.some((k) => filters[k])

  const ov = useQuery({ queryKey: ['overview', filters], queryFn: () => api.get<O>('/api/metrics/overview', view), refetchInterval: 15_000 })
  const biz = useQuery({ queryKey: ['business', filters], queryFn: () => api.get<BusinessTargets>('/api/metrics/business', { ...filters, scope: '' }), refetchInterval: 60_000 })
  const br = useQuery({ queryKey: ['breakdowns', filters], queryFn: () => api.get<Breakdowns>('/api/metrics/breakdowns', view), refetchInterval: 15_000 })
  const attention = useQuery({
    queryKey: ['attention', filters],
    queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { attention: true, ...view, page_size: 6 }),
    refetchInterval: 15_000,
  })
  const recent = useQuery({
    queryKey: ['recent-convs', filters],
    queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { page_size: 8, scope, language: filters.language, brand: filters.brand, channel: filters.channel, days: filters.days }),
    refetchInterval: 15_000,
  })

  const data = useDataSummary()
  const flow = useWorkflowSummary().data

  if (ov.isError) return <ErrorBox error={ov.error} />
  const m = ov.data
  const b = br.data
  const reasons = b ? Object.entries(b.reasons_all_ndrs).map(([k, v]) => ({ name: label(REASON_LABEL, k), value: v })).sort((a, z) => z.value - a.value) : []
  const langs = b ? Object.entries(b.by_language).map(([k, v]) => ({ key: k, name: label(LANG_LABEL, k), value: v.rescue_rate ?? 0, n: v.contacted ?? v.total ?? 0, rescued: v.rescued || 0, rto: v.rto || 0, med: v.median_minutes })).filter((l) => l.n) : []
  const brands = b ? Object.entries(b.by_brand).map(([k, v]) => ({ name: k, n: v.total || 0, rescued: v.rescued || 0, rto: v.rto || 0, pending: v.pending || 0, rate: v.rescue_rate, med: v.median_minutes })).sort((a, z) => z.n - a.n) : []
  const outcomes = b ? Object.entries(b.outcomes).map(([k, v]) => ({ name: label(OUTCOME_LABEL, k), value: v })).sort((a, z) => z.value - a.value) : []
  const daily = (b?.daily || []).map((d) => ({ day: day(d.day), contacted: d.contacted || 0, rescued: d.rescued || 0, rto: d.rto || 0 }))
  const escal = b ? Object.entries(b.escalation_reasons).map(([k, v]) => ({ name: label({}, k), value: v })).sort((a, z) => z.value - a.value) : []
  const groups = m?.status_groups || {}
  const scripted = scope !== 'operational'
  const kinds = data.data?.conversations
  const kind = scripted ? { simulation: 'Simulated', evaluation: 'Evaluation' }[scope] || 'Demo' : undefined
  const first = scripted ? 'Opened' : 'Contacted'
  const time = (v: number | null | undefined) => (scripted ? '—' : minutes(v))  // scripted answers come in milliseconds
  const narrowed = FILTER_KEYS.some((k) => k !== 'scope' && filters[k])
  const others = KINDS.filter(([k]) => k !== scope && kinds?.[k])
  const chart = {
    loading: br.isLoading, failed: br.isError && !b,
    title: narrowed ? 'Nothing matches these filters' : scripted ? 'No conversations of this kind yet' : 'No customer conversations yet',
    hint: narrowed ? 'Clear the filters to see everything of this kind.' : scripted ? 'Nothing is estimated or filled in.' : 'This fills in when customers are contacted. Nothing is estimated or filled in.',
  }
  const card = { kind, state: chart }
  const rows = recent.data?.total
  const exportCsv = (e: MouseEvent<HTMLAnchorElement>) => {
    if (rows !== 0) return saveCsv(e)
    e.preventDefault()  // a file with a header and nothing else looks like a fault
    if (m?.conversations) toast.info('Sign in to export conversations with customers.')
    else toast.info(`${chart.title}: there is nothing to export.${others.length ? ' Choose another kind of conversation above the figures.' : ''}`)
  }
  const inbox = (group: string) => `/conversations?${new URLSearchParams([['group', group], ...Object.entries(filters).filter(([, v]) => v)])}`

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Every NDR, conversation and write-back, counted in the database on each load."
        actions={
          <a href={apiUrl('/api/reports/conversations.csv', view)} onClick={exportCsv} download className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-white px-3 text-sm font-medium text-ink hover:bg-canvas">
            <Download className="size-4" aria-hidden />Export CSV{' '}{rows !== undefined && <span className="text-ink-3">· {rows === 1 ? '1 row' : `${rows.toLocaleString('en-IN')} rows`}</span>}
          </a>
        }
      />

      {data.data && <div className="mb-4"><DataCard data={data.data} /></div>}

      <div className="mb-3 flex flex-wrap gap-1 rounded-lg border border-line bg-white p-1 text-sm" role="group" aria-label="Conversations counted">
        {KINDS.filter(([k]) => k !== 'demo' || kinds?.demo || scope === 'demo').map(([k, name, hint]) => (
          <button key={k} title={hint} aria-pressed={scope === k} onClick={() => setFilter('scope', k === 'operational' ? '' : k)}
            className={cn('flex-auto rounded-md px-3 py-1.5 font-medium', scope === k ? 'bg-brand-700 text-white' : 'text-ink-2 hover:bg-canvas hover:text-ink')}>
            {name}{kinds && <span className="ml-1.5 tabular-nums">{(kinds[k] || 0).toLocaleString('en-IN')}</span>}
          </button>
        ))}
      </div>

      <div className="mb-4 flex flex-wrap items-center gap-2" role="group" aria-label="Filters">
        <Select value={filters.days} onChange={(e) => setFilter('days', e.target.value)} aria-label="Date range">
          <option value="">All time</option>
          <option value="1">Last 24 hours</option>
          <option value="7">Last 7 days</option>
          <option value="30">Last 30 days</option>
        </Select>
        <Select value={filters.brand} onChange={(e) => setFilter('brand', e.target.value)} aria-label="Brand">
          <option value="">All brands</option>
          {(b?.filters.brands || []).map((x) => <option key={x} value={x}>{x}</option>)}
        </Select>
        <Select value={filters.language} onChange={(e) => setFilter('language', e.target.value)} aria-label="Language">
          <option value="">All languages</option>
          {(b?.filters.languages || ['en', 'hi', 'hinglish', 'ta']).map((x) => <option key={x} value={x}>{label(LANG_LABEL, x)}</option>)}
        </Select>
        <Select value={filters.channel} onChange={(e) => setFilter('channel', e.target.value)} aria-label="Channel">
          <option value="">All channels</option>
          <option value="web">Web chat</option>
          <option value="whatsapp">WhatsApp</option>
        </Select>
        {active && <Button size="sm" variant="ghost" onClick={() => setParams(new URLSearchParams(), { replace: true })}><X className="size-3.5" />Clear</Button>}
      </div>

      {m && (scripted || !!m.not_contacted || (!m.conversations && !narrowed && others.length > 0)) && (
        <div className="mb-4 space-y-1 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm text-[#5c3d00]" role="note" aria-label="About these figures">
          {scripted && <p><span className="font-semibold">{label(SCOPE_LABEL, scope)} conversations, not customers.</span> The figures below show how the agent handled tests. They are no business results.</p>}
          {!scripted && !m.conversations && !narrowed && <p><span className="font-semibold">No conversation with a customer yet,</span> so the customer figures below are zero.</p>}
          {!scripted && !!m.not_contacted && <p><span className="font-semibold">{m.not_contacted.toLocaleString('en-IN')} NDRs have no conversation.</span> {m.auto_contact === false ? 'Automatic contact is switched off, so the sync imports NDRs and messages nobody.' : 'The next sync contacts the open ones.'}</p>}
          {!scripted && !m.conversations && !narrowed && !!kinds?.evaluation && <p>{kinds.evaluation.toLocaleString('en-IN')} test conversations are kept apart: <Link to="/?scope=evaluation" className="font-medium underline">show their figures</Link>.</p>}
          {!scripted && !m.conversations && !narrowed && !!kinds?.simulation && <p>{kinds.simulation.toLocaleString('en-IN')} simulated demo conversations are kept apart: <Link to="/?scope=simulation" className="font-medium underline">show their figures</Link>.</p>}
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        {GROUPS.map((g) => (
          <Link key={g.key} to={inbox(g.key)} className={cn('flex items-center gap-3 rounded-xl border px-4 py-3 transition-shadow hover:shadow-md', g.cls)}>
            <g.icon className="size-5 shrink-0" aria-hidden />
            <div className="min-w-0">
              <div className="flex items-baseline gap-2"><span className="text-2xl font-semibold tabular-nums">{m ? (groups[g.key] || 0).toLocaleString('en-IN') : '…'}</span><span className="text-sm font-medium">{g.label}</span></div>
              <div className="truncate text-xs">{g.hint}</div>
            </div>
          </Link>
        ))}
      </div>

      {!m ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5" aria-busy="true" aria-label="Loading metrics">
          {Array.from({ length: 10 }).map((_, i) => <div key={i} className="h-[118px] animate-pulse rounded-xl border border-line bg-white" />)}
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Kpi label="NDRs in this view" value={m.total_ndr.toLocaleString('en-IN')} icon={<PackageX className="size-4" />} hint={`${m.conversations.toLocaleString('en-IN')} conversations in view${m.not_contacted ? ` · ${m.not_contacted.toLocaleString('en-IN')} not contacted` : ''}`} />
          <Kpi label={scripted ? 'Conversations opened' : 'Customers contacted'} value={m.contacted.toLocaleString('en-IN')} icon={<PhoneCall className="size-4" />} hint={`${m.pending} awaiting a reply${scripted ? ' · no customers' : ''}`} />
          <Kpi label="Shipments rescued" tone="good" value={m.rescued.toLocaleString('en-IN')} icon={<CheckCircle2 className="size-4" />}
            hint={m.rescue_rate !== null ? `${m.rescue_rate}% of ${first.toLowerCase()} · ${m.rescue_rate_of_decided ?? '—'}% of decided` : 'No contacts yet'} />
          <Kpi label="RTO confirmed" value={m.rto_confirmed.toLocaleString('en-IN')} icon={<RotateCcw className="size-4" />} hint={`${m.opted_out} opted out`} />
          <Kpi label="Human hand-offs" tone="warn" value={m.human_handoffs.toLocaleString('en-IN')} icon={<Users className="size-4" />} hint="no reply, desk takeover or TMS issue" />
          <Kpi label="Conversations resolved" value={m.resolved.toLocaleString('en-IN')} icon={<MessageSquareText className="size-4" />} hint="resolved, RTO, opted out or closed" />
          <Kpi label="Median time to resolve" value={scripted ? '—' : minutes(m.median_minutes_to_resolve)} icon={<Clock className="size-4" />} hint={scripted ? 'scripted conversations: no customer times' : `avg ${minutes(m.avg_minutes_to_resolve)} · target < 2 h`} />
          <Kpi label="RTO cost avoided" tone="good" value={`${inr(m.rto_cost_avoided_inr[0])}–${inr(m.rto_cost_avoided_inr[1]).slice(1)}`} icon={<IndianRupee className="size-4" />} hint={scripted ? 'scripted conversations: an example, no real saving' : 'estimate: ₹150–200 per rescued shipment'} />
          <Kpi label="AI cost per rescue" value={m.ai_cost_inr_per_rescue === null ? '—' : inr(m.ai_cost_inr_per_rescue)} icon={<IndianRupee className="size-4" />} hint={`total ${inr(m.ai_cost_inr)} · ${m.llm_handled_messages} LLM-read messages · limit ₹10`} />
          <Kpi label="Rescue rate" tone="good" value={m.rescue_rate === null ? '—' : `${m.rescue_rate}%`} icon={<CheckCircle2 className="size-4" />} hint={`rescued ÷ ${first.toLowerCase()}`} />
        </div>
      )}

      {biz.data && <div className="mt-4"><TargetsCard data={biz.data} /></div>}

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChartCard {...card} title="Daily activity" subtitle="Conversations by the day they were opened (India time), and how they ended" empty={!daily.length}
            table={{ columns: ['Day', first, 'Rescued', 'RTO'], rows: daily.map((d) => [d.day, d.contacted, d.rescued, d.rto]) }}>
            <TrendChart data={daily} first={first} />
          </ChartCard>
        </div>
        <ChartCard {...card} title="Conversion funnel" subtitle="From first message to a rescued shipment" empty={!b?.funnel[0]?.value}
          table={{ columns: ['Step', 'Conversations'], rows: (b?.funnel || []).map((f, i) => [i ? f.step : first, f.value]) }}>
          <Funnel data={b?.funnel || []} first={first} />
        </ChartCard>
        <ChartCard {...card} title="Rescue rate by language" subtitle={`Rescued ÷ ${first.toLowerCase()} (grey: fewer than 3)`} empty={!langs.length}
          table={{ columns: ['Language', 'Rescue %', first, 'Rescued', 'RTO', 'Median time'], rows: langs.map((l) => [l.name, l.value, l.n, l.rescued, l.rto, time(l.med)]) }}>
          <RateBars data={langs.map((l) => ({ ...l, note: `${l.rescued} rescued of ${l.n} ${first.toLowerCase()}` }))} />
        </ChartCard>
        <ChartCard {...card} title="Time to resolution" subtitle={scripted ? 'Scripted answers: the speed of the system, not of customers' : 'Rescues and RTOs, first message to TMS write'} empty={!b?.resolution_time.some((r) => r.value)}
          table={{ columns: ['Time', 'Conversations'], rows: (b?.resolution_time || []).map((r) => [r.bucket, r.value]) }}>
          <BarList data={(b?.resolution_time || []).map((r) => ({ name: r.bucket, value: r.value }))} />
        </ChartCard>
        <ChartCard {...card} title="Why conversations escalate" subtitle="Hand-off reasons for conversations with the desk" empty={!escal.length} state={b && m?.conversations ? { title: 'None are with the desk', hint: 'No conversation in this view was handed over.' } : chart}
          table={{ columns: ['Reason', 'Conversations'], rows: escal.map((r) => [r.name, r.value]) }}>
          <BarList data={escal} />
        </ChartCard>
      </div>

      <Card className="mt-4" title="Brand performance" subtitle={`${kind ? `${kind} conversations, not customers. ` : ''}Conversations, rescues and speed per brand. Click a brand to filter.`}
        action={<a href={apiUrl('/api/reports/brands.csv', view)} onClick={saveCsv} download className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline"><Download className="size-3.5" aria-hidden />CSV</a>}>
        {chart.failed ? <Empty title="Could not be loaded" hint="The server did not answer. This is not a zero: the page tries again by itself." /> : !b ? <Spinner /> : !brands.length ? <Empty title={chart.title} hint={chart.hint} /> : (
          <div className="max-h-80 overflow-auto scroll-thin">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-white text-left text-xs text-ink-3">
                <tr>{['Brand', 'Conversations', 'Rescued', 'RTO', 'Pending', 'Rescue rate', 'Median time'].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {brands.map((r) => (
                  <tr key={r.name} className="border-t border-line">
                    <td className="px-4 py-2 font-medium"><button className="text-left hover:underline" onClick={() => setFilter('brand', r.name)}>{r.name}</button></td>
                    <td className="px-4 py-2 tabular-nums">{r.n}</td>
                    <td className="px-4 py-2 tabular-nums">{r.rescued}</td>
                    <td className="px-4 py-2 tabular-nums">{r.rto}</td>
                    <td className="px-4 py-2 tabular-nums">{r.pending}</td>
                    <td className="px-4 py-2">
                      <div className="flex items-center gap-2">
                        <div className="h-1.5 w-20 rounded-full bg-canvas" aria-hidden><div className="h-1.5 rounded-full bg-series-1" style={{ width: `${r.rate ?? 0}%` }} /></div>
                        <span className="tabular-nums">{r.rate == null ? '—' : `${r.rate}%`}</span>
                      </div>
                    </td>
                    <td className="px-4 py-2 tabular-nums text-ink-2">{time(r.med)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <ChartCard kind={kind} state={{ ...chart, title: 'No NDRs in this view', hint: undefined }} title="Failure reasons" subtitle="All NDRs in this view, contacted or not" empty={!reasons.length}
          table={{ columns: ['Reason', 'NDRs'], rows: reasons.map((r) => [r.name, r.value]) }}>
          <BarList data={reasons} unit="NDRs" />
        </ChartCard>
        <ChartCard {...card} title="Conversation outcomes" subtitle="How each conversation stands now" empty={!outcomes.length}
          table={{ columns: ['Outcome', 'Conversations'], rows: outcomes.map((r) => [r.name, r.value]) }}>
          <BarList data={outcomes} />
        </ChartCard>
        <Card title="Needs the desk" subtitle="Hand-offs and taken-over conversations"
          action={<Link to={inbox('escalated')} className="text-xs font-medium text-brand-700 hover:underline">View all</Link>}>
          {attention.isLoading ? <Spinner /> : !attention.data?.items.length ? (
            <Empty title="Nothing waiting" hint="Silent customers are handed over after one reminder." icon={<CheckCircle2 className="size-5" />} />
          ) : (
            <ul className="divide-y divide-line">
              {attention.data.items.map((c) => (
                <li key={c.id}>
                  <Link to={`/conversations/${c.id}`} className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-canvas">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 text-sm font-medium"><AlertTriangle className="size-3.5 text-[#b07800]" aria-hidden />{c.awb}</div>
                      <div className="truncate text-xs text-ink-3">{c.handoff_reason ? label({}, c.handoff_reason) : 'Desk takeover'} · {c.brand}</div>
                    </div>
                    <span className="text-xs text-ink-3">{timeAgo(c.updated_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      {flow?.coverage && <div className="mt-4"><CoverageCard data={flow} /></div>}
      {flow && <div className="mt-4"><WorkflowTable data={flow} /></div>}

      <Card className="mt-4" title="Recent conversations" action={<Link to={`/conversations?scope=${scope}`} className="text-xs font-medium text-brand-700 hover:underline">Open inbox</Link>}>
        {recent.isLoading ? <Spinner /> : !recent.data?.items.length ? (
          <Empty title={m?.conversations ? 'Sign in to see conversations with customers' : chart.title} hint={m?.conversations ? undefined : chart.hint} />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-3">
                <tr>{['AWB', 'Brand', 'Reason', 'Language', 'State', 'Handled by', 'Last message', 'Updated'].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody>
                {recent.data.items.map((c) => (
                  <tr key={c.id} className="border-t border-line hover:bg-canvas">
                    <td className="px-4 py-2 font-medium"><Link className="text-brand-700 hover:underline" to={`/conversations/${c.id}`}>{c.awb}</Link></td>
                    <td className="px-4 py-2">{c.brand}</td>
                    <td className="px-4 py-2">{label(REASON_LABEL, c.reason_code)}</td>
                    <td className="px-4 py-2">{label(LANG_LABEL, c.language)}</td>
                    <td className="px-4 py-2"><StateBadge state={c.state} /></td>
                    <td className="px-4 py-2"><ModeBadge mode={c.state === 'HUMAN_HANDOFF' ? 'human' : c.mode} /></td>
                    <td className="max-w-xs truncate px-4 py-2 text-ink-2">{c.last_message}</td>
                    <td className="px-4 py-2 text-ink-3">{timeAgo(c.updated_at)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
