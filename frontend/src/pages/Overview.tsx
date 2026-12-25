import { useQuery } from '@tanstack/react-query'
import { Link, useSearchParams } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, Download, Hourglass, IndianRupee, MessageSquareText, PackageX, PhoneCall, RotateCcw, Users, X } from 'lucide-react'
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
    queryKey: ['attention', scope],
    queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { attention: true, scope, page_size: 6 }),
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
  const langs = b ? Object.entries(b.by_language).map(([k, v]) => ({ key: k, name: label(LANG_LABEL, k), value: v.rescue_rate ?? 0, n: v.total || 0, rescued: v.rescued || 0, rto: v.rto || 0, med: v.median_minutes })) : []
  const brands = b ? Object.entries(b.by_brand).map(([k, v]) => ({ name: k, n: v.total || 0, rescued: v.rescued || 0, rto: v.rto || 0, pending: v.pending || 0, rate: v.rescue_rate ?? 0, med: v.median_minutes })).sort((a, z) => z.n - a.n) : []
  const outcomes = b ? Object.entries(b.outcomes).map(([k, v]) => ({ name: label(OUTCOME_LABEL, k), value: v })).sort((a, z) => z.value - a.value) : []
  const daily = (b?.daily || []).map((d) => ({ day: d.day.slice(5), contacted: d.contacted || 0, rescued: d.rescued || 0, rto: d.rto || 0 }))
  const escal = b ? Object.entries(b.escalation_reasons).map(([k, v]) => ({ name: label({}, k), value: v })).sort((a, z) => z.value - a.value) : []
  const groups = m?.status_groups || {}
  const scripted = scope !== 'operational'
  const inbox = (group: string) => `/conversations?${new URLSearchParams([['group', group], ...Object.entries(filters).filter(([, v]) => v)])}`

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Every NDR, conversation and write-back, counted in the database on each load."
        actions={
          <a href={apiUrl('/api/reports/conversations.csv', view)} onClick={saveCsv} download className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-white px-3 text-sm font-medium text-ink hover:bg-canvas">
            <Download className="size-4" aria-hidden />Export CSV
          </a>
        }
      />

      {data.data && <div className="mb-4"><DataCard data={data.data} /></div>}
      {flow?.coverage && <div className="mb-4"><CoverageCard data={flow} /></div>}
      {flow && <div className="mb-4"><WorkflowTable data={flow} /></div>}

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
        <Select value={filters.scope} onChange={(e) => setFilter('scope', e.target.value)} aria-label="Conversations counted">
          <option value="">Operational</option>
          <option value="simulation">Demo (simulated)</option>
          <option value="evaluation">Evaluation</option>
          <option value="demo">Prepared demo set</option>
        </Select>
        {active && <Button size="sm" variant="ghost" onClick={() => setParams(new URLSearchParams(), { replace: true })}><X className="size-3.5" />Clear</Button>}
      </div>

      {m && (scripted || !!m.not_contacted) && (
        <div className="mb-4 space-y-1 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm text-[#5c3d00]" role="note" aria-label="About these figures">
          {scripted && <p><span className="font-semibold">{label(SCOPE_LABEL, scope)} conversations, not customers.</span> The figures below show how the agent handled tests. They are no business results.</p>}
          {!scripted && !!m.not_contacted && <p><span className="font-semibold">{m.not_contacted.toLocaleString('en-IN')} NDRs have no conversation.</span> {m.auto_contact === false ? 'Automatic contact is switched off, so the sync imports NDRs and messages nobody.' : 'The next sync contacts the open ones.'}</p>}
          {!scripted && !m.conversations && !!data.data?.conversations.evaluation && <p>{data.data.conversations.evaluation.toLocaleString('en-IN')} test conversations are kept apart: <Link to="/?scope=evaluation" className="font-medium underline">show their figures</Link>.</p>}
        </div>
      )}

      <div className="mb-4 grid gap-3 sm:grid-cols-3">
        {GROUPS.map((g) => (
          <Link key={g.key} to={inbox(g.key)} className={cn('flex items-center gap-3 rounded-xl border px-4 py-3 transition-shadow hover:shadow-md', g.cls)}>
            <g.icon className="size-5 shrink-0" aria-hidden />
            <div className="min-w-0">
              <div className="flex items-baseline gap-2"><span className="text-2xl font-semibold tabular-nums">{m ? (groups[g.key] || 0) : '…'}</span><span className="text-sm font-medium">{g.label}</span></div>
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
          <Kpi label="Shipments rescued" tone="good" value={m.rescued} icon={<CheckCircle2 className="size-4" />}
            hint={m.rescue_rate !== null ? `${m.rescue_rate}% of contacted · ${m.rescue_rate_of_decided ?? '—'}% of decided` : 'No contacts yet'} />
          <Kpi label="RTO confirmed" value={m.rto_confirmed} icon={<RotateCcw className="size-4" />} hint={`${m.opted_out} opted out`} />
          <Kpi label="Human hand-offs" tone="warn" value={m.human_handoffs} icon={<Users className="size-4" />} hint="no reply, desk takeover or TMS issue" />
          <Kpi label="Conversations resolved" value={m.resolved} icon={<MessageSquareText className="size-4" />} hint="resolved, RTO, opted out or closed" />
          <Kpi label="Median time to resolve" value={scripted ? '—' : minutes(m.median_minutes_to_resolve)} icon={<Clock className="size-4" />} hint={scripted ? 'scripted conversations: no customer times' : `avg ${minutes(m.avg_minutes_to_resolve)} · target < 2 h`} />
          <Kpi label="RTO cost avoided" tone="good" value={`${inr(m.rto_cost_avoided_inr[0])}–${inr(m.rto_cost_avoided_inr[1]).slice(1)}`} icon={<IndianRupee className="size-4" />} hint={scripted ? 'scripted conversations: an example, no real saving' : 'estimate: ₹150–200 per rescued shipment'} />
          <Kpi label="AI cost per rescue" value={m.ai_cost_inr_per_rescue === null ? '—' : inr(m.ai_cost_inr_per_rescue)} icon={<IndianRupee className="size-4" />} hint={`total ${inr(m.ai_cost_inr)} · ${m.llm_handled_messages} LLM-read messages · limit ₹10`} />
          <Kpi label="Rescue rate" tone="good" value={m.rescue_rate === null ? '—' : `${m.rescue_rate}%`} icon={<CheckCircle2 className="size-4" />} hint="rescued ÷ contacted" />
        </div>
      )}

      {biz.data && <div className="mt-4"><TargetsCard data={biz.data} /></div>}

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChartCard title="Daily activity" subtitle="Conversations opened, shipments rescued and returns confirmed per day" empty={!daily.length}
            table={{ columns: ['Day', 'Contacted', 'Rescued', 'RTO'], rows: daily.map((d) => [d.day, d.contacted, d.rescued, d.rto]) }}>
            <TrendChart data={daily} />
          </ChartCard>
        </div>
        <ChartCard title="Conversion funnel" subtitle="From first message to a rescued shipment" empty={!b?.funnel[0]?.value}
          table={{ columns: ['Step', 'Conversations'], rows: (b?.funnel || []).map((f) => [f.step, f.value]) }}>
          <Funnel data={b?.funnel || []} />
        </ChartCard>
        <ChartCard title="Rescue rate by language" subtitle="Rescued ÷ conversations (grey: fewer than 3)" empty={!langs.length}
          table={{ columns: ['Language', 'Rescue %', 'Conversations', 'Rescued', 'RTO', 'Median time'], rows: langs.map((l) => [l.name, l.value, l.n, l.rescued, l.rto, minutes(l.med)]) }}>
          <RateBars data={langs} />
        </ChartCard>
        <ChartCard title="Time to resolution" subtitle="Rescues and RTOs, first message to TMS write" empty={!b?.resolution_time.some((r) => r.value)}
          table={{ columns: ['Time', 'Conversations'], rows: (b?.resolution_time || []).map((r) => [r.bucket, r.value]) }}>
          <BarList data={(b?.resolution_time || []).map((r) => ({ name: r.bucket, value: r.value }))} />
        </ChartCard>
        <ChartCard title="Why conversations escalate" subtitle="Hand-off reasons for conversations with the desk" empty={!escal.length}
          table={{ columns: ['Reason', 'Conversations'], rows: escal.map((r) => [r.name, r.value]) }}>
          <BarList data={escal} />
        </ChartCard>
      </div>

      <Card className="mt-4" title="Brand performance" subtitle="Conversations, rescues and speed per brand. Click a brand to filter."
        action={<a href={apiUrl('/api/reports/brands.csv', view)} onClick={saveCsv} download className="inline-flex items-center gap-1 text-xs font-medium text-brand-700 hover:underline"><Download className="size-3.5" aria-hidden />CSV</a>}>
        {!b ? <Spinner /> : !brands.length ? <Empty title="No conversations in this view" /> : (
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
                        <div className="h-1.5 w-20 rounded-full bg-canvas" aria-hidden><div className="h-1.5 rounded-full bg-series-1" style={{ width: `${r.rate}%` }} /></div>
                        <span className="tabular-nums">{r.rate}%</span>
                      </div>
                    </td>
                    <td className="px-4 py-2 tabular-nums text-ink-2">{minutes(r.med)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <ChartCard title="Failure reasons" subtitle="All NDRs in this view, contacted or not" empty={!reasons.length}
          table={{ columns: ['Reason', 'NDRs'], rows: reasons.map((r) => [r.name, r.value]) }}>
          <BarList data={reasons} />
        </ChartCard>
        <ChartCard title="Conversation outcomes" empty={!outcomes.length}
          table={{ columns: ['Outcome', 'Conversations'], rows: outcomes.map((r) => [r.name, r.value]) }}>
          <BarList data={outcomes} />
        </ChartCard>
        <Card title="Needs the desk" subtitle="Hand-offs and taken-over conversations"
          action={<Link to={`/conversations?group=escalated&scope=${scope}`} className="text-xs font-medium text-brand-700 hover:underline">View all</Link>}>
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

      <Card className="mt-4" title="Recent conversations" action={<Link to={`/conversations?scope=${scope}`} className="text-xs font-medium text-brand-700 hover:underline">Open inbox</Link>}>
        {recent.isLoading ? <Spinner /> : !recent.data?.items.length ? (
          <Empty title="No conversations in this view" hint="Change the filters, run a sync from Settings, or create a sandbox NDR." />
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
