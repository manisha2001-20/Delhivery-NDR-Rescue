import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { AlertTriangle, CheckCircle2, Clock, IndianRupee, MessageSquareText, PackageX, PhoneCall, RotateCcw, Users } from 'lucide-react'
import { api } from '@/lib/api'
import type { Breakdowns, ConversationSummary, Overview as O, Paged } from '@/types'
import { Card, Empty, ErrorBox, Kpi, ModeBadge, PageHeader, Select, Spinner, StateBadge } from '@/components/ui'
import { BarList, ChartCard, RateBars, TrendChart } from '@/components/charts'
import { inr, label, LANG_LABEL, minutes, OUTCOME_LABEL, REASON_LABEL, timeAgo } from '@/lib/format'
import { useState } from 'react'

const RESCUE = ['rescued']

export default function Overview() {
  const [source, setSource] = useState('')
  const ov = useQuery({ queryKey: ['overview', source], queryFn: () => api.get<O>('/api/metrics/overview', { source }), refetchInterval: 15_000 })
  const br = useQuery({ queryKey: ['breakdowns', source], queryFn: () => api.get<Breakdowns>('/api/metrics/breakdowns', { source }), refetchInterval: 15_000 })
  const attention = useQuery({
    queryKey: ['attention'],
    queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { attention: true, page_size: 6 }),
    refetchInterval: 15_000,
  })
  const recent = useQuery({ queryKey: ['recent-convs', source], queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { page_size: 8, source }), refetchInterval: 15_000 })

  if (ov.isError) return <ErrorBox error={ov.error} />
  const m = ov.data
  const b = br.data
  const reasons = b ? Object.entries(b.reasons_all_ndrs).map(([k, v]) => ({ name: label(REASON_LABEL, k), value: v })).sort((a, z) => z.value - a.value) : []
  const langs = b
    ? Object.entries(b.by_language).map(([k, v]) => ({ name: label(LANG_LABEL, k), value: v.total ? Math.round((100 * RESCUE.reduce((s, r) => s + (v[r] || 0), 0)) / v.total) : 0, n: v.total || 0 }))
    : []
  const outcomes = b ? Object.entries(b.outcomes).map(([k, v]) => ({ name: label(OUTCOME_LABEL, k), value: v })).sort((a, z) => z.value - a.value) : []
  const daily = (b?.daily || []).map((d) => ({ day: d.day.slice(5), contacted: d.contacted || 0, rescued: d.rescued || 0 }))

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Every NDR, every conversation and every write-back, live from the database."
        actions={
          <Select value={source} onChange={(e) => setSource(e.target.value)} aria-label="Conversation source">
            <option value="">All conversations</option>
            <option value="live">Live (synced NDRs)</option>
            <option value="simulator">Simulator</option>
            <option value="eval">Evaluator API</option>
          </Select>
        }
      />
      {!m ? (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5" aria-busy="true" aria-label="Loading metrics">
          {Array.from({ length: 10 }).map((_, i) => <div key={i} className="h-[118px] animate-pulse rounded-xl border border-line bg-white" />)}
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-3 lg:grid-cols-5">
          <Kpi label="NDR shipments" value={m.total_ndr.toLocaleString('en-IN')} icon={<PackageX className="size-4" />} hint={`${m.conversations.toLocaleString('en-IN')} conversations`} />
          <Kpi label="Customers contacted" value={m.contacted.toLocaleString('en-IN')} icon={<PhoneCall className="size-4" />} hint={`${m.pending} pending replies`} />
          <Kpi label="Shipments rescued" tone="good" value={m.rescued} icon={<CheckCircle2 className="size-4" />}
            hint={m.rescue_rate !== null ? `${m.rescue_rate}% of contacted · ${m.rescue_rate_of_decided ?? '—'}% of decided` : 'No contacts yet'} />
          <Kpi label="RTO confirmed" value={m.rto_confirmed} icon={<RotateCcw className="size-4" />} hint={`${m.opted_out} opted out`} />
          <Kpi label="Human hand-offs" tone="warn" value={m.human_handoffs} icon={<Users className="size-4" />} hint="no reply, desk takeover or TMS issue" />
          <Kpi label="Conversations resolved" value={m.resolved} icon={<MessageSquareText className="size-4" />} hint="resolved, RTO, opted out or closed" />
          <Kpi label="Median time to resolve" value={minutes(m.median_minutes_to_resolve)} icon={<Clock className="size-4" />} hint={`avg ${minutes(m.avg_minutes_to_resolve)} · target < 2 h`} />
          <Kpi label="RTO cost avoided" tone="good" value={`${inr(m.rto_cost_avoided_inr[0])}–${inr(m.rto_cost_avoided_inr[1]).slice(1)}`} icon={<IndianRupee className="size-4" />} hint="₹150–200 per rescued shipment" />
          <Kpi label="AI cost per rescue" value={m.ai_cost_inr_per_rescue === null ? '—' : inr(m.ai_cost_inr_per_rescue)} icon={<IndianRupee className="size-4" />} hint={`total ${inr(m.ai_cost_inr)} · finance limit ₹10`} />
          <Kpi label="Rescue rate" tone="good" value={m.rescue_rate === null ? '—' : `${m.rescue_rate}%`} icon={<CheckCircle2 className="size-4" />} hint="pilot target: re-attempt success > 70%" />
        </div>
      )}

      <div className="mt-4 grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2">
          <ChartCard title="Daily activity" subtitle="Conversations opened and shipments rescued per day" empty={!daily.length}
            table={{ columns: ['Day', 'Contacted', 'Rescued'], rows: daily.map((d) => [d.day, d.contacted, d.rescued]) }}>
            <TrendChart data={daily} />
          </ChartCard>
        </div>
        <ChartCard title="Rescue rate by language" subtitle="Share of conversations ending in a rescue (grey: fewer than 3)" empty={!langs.length}
          table={{ columns: ['Language', 'Rescue %', 'Conversations'], rows: langs.map((l) => [l.name, l.value, l.n]) }}>
          <RateBars data={langs} />
        </ChartCard>
        <ChartCard title="Failure reasons" subtitle="All NDR events in the TMS feed" empty={!reasons.length}
          table={{ columns: ['Reason', 'NDRs'], rows: reasons.map((r) => [r.name, r.value]) }}>
          <BarList data={reasons} />
        </ChartCard>
        <ChartCard title="Conversation outcomes" empty={!outcomes.length}
          table={{ columns: ['Outcome', 'Conversations'], rows: outcomes.map((r) => [r.name, r.value]) }}>
          <BarList data={outcomes} />
        </ChartCard>
        <Card title="Needs the desk" subtitle="Hand-offs and taken-over conversations"
          action={<Link to="/conversations?attention=1" className="text-xs font-medium text-brand-700 hover:underline">View all</Link>}>
          {attention.isLoading ? <Spinner /> : !attention.data?.items.length ? (
            <Empty title="Nothing waiting" hint="Silent customers are handed over after one reminder." icon={<CheckCircle2 className="size-5" />} />
          ) : (
            <ul className="divide-y divide-line">
              {attention.data.items.map((c) => (
                <li key={c.id}>
                  <Link to={`/conversations/${c.id}`} className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-canvas">
                    <div className="min-w-0">
                      <div className="flex items-center gap-2 text-sm font-medium"><AlertTriangle className="size-3.5 text-[#b07800]" />{c.awb}</div>
                      <div className="truncate text-xs text-ink-3">{label({}, c.handoff_reason)} · {c.brand}</div>
                    </div>
                    <span className="text-xs text-ink-3">{timeAgo(c.updated_at)}</span>
                  </Link>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card className="mt-4" title="Recent conversations" action={<Link to="/conversations" className="text-xs font-medium text-brand-700 hover:underline">Open inbox</Link>}>
        {recent.isLoading ? <Spinner /> : !recent.data?.items.length ? (
          <Empty title="No conversations yet" hint="Run a sync from Settings, or create a sandbox NDR to start one." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs text-ink-3">
                <tr>{['AWB', 'Brand', 'Reason', 'Language', 'State', 'Handled by', 'Last message', 'Updated'].map((h) => <th key={h} className="px-4 py-2 font-medium">{h}</th>)}</tr>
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
