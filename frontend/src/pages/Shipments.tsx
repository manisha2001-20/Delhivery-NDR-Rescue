import { useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Download, Search, X } from 'lucide-react'
import { api, apiUrl, saveCsv } from '@/lib/api'
import type { Paged, ShipmentRow } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, ModeBadge, OutcomeBadge, PageHeader, Select, Spinner, StateBadge } from '@/components/ui'
import { OriginPill } from '@/components/data'
import { WorkflowBadge, WorkflowCounts, WritebackBadge } from '@/components/workflow'
import { useWorkflowSummary } from '@/lib/data'
import { ACTION_LABEL, cn, dateTime, label, LANG_LABEL, NEXT_LABEL, ORIGIN_LABEL, REASON_LABEL, STATE_LABEL, timeAgo, WORKFLOW_LABEL } from '@/lib/format'

const FILTERS = ['reason', 'language', 'state', 'status', 'brand', 'origin', 'workflow', 'scope', 'from', 'to'] as const

export default function Shipments() {
  const [params, setParams] = useSearchParams()
  const [search, setSearch] = useState(params.get('search') || '')
  const page = Number(params.get('page') || 1)
  const filters = Object.fromEntries(FILTERS.map((f) => [f, params.get(f) || '']))
  const q = useQuery({
    queryKey: ['shipments', params.toString()],
    queryFn: () => api.get<Paged<ShipmentRow>>('/api/shipments', { ...filters, search: params.get('search') || '', page, page_size: 25 }),
    placeholderData: keepPreviousData,
  })
  const brands = useQuery({ queryKey: ['brands'], queryFn: () => api.get<{ name: string }[]>('/api/brands') })

  const counts = useWorkflowSummary().data

  const set = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    if (v) p.set(k, v)
    else p.delete(k)
    if (k !== 'page') p.delete('page')
    setParams(p)
  }
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1

  return (
    <>
      <PageHeader title="NDR Shipments" subtitle="Failed deliveries from the TMS, one row per NDR event. A conversation starts only when the agent makes contact; demo conversations are simulated. Customer details are masked."
        actions={<a href={apiUrl('/api/reports/shipments.csv', { ...filters, search: params.get('search') || '' })} onClick={saveCsv} download className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-white px-3 text-sm font-medium text-ink hover:bg-canvas"><Download className="size-4" aria-hidden />Export CSV</a>} />
      {counts && <WorkflowCounts data={counts} active={params.toString()} />}
      <Card>
        <div className="flex flex-wrap items-center gap-2 border-b border-line p-3">
          <form className="relative min-w-56 flex-1" onSubmit={(e) => { e.preventDefault(); set('search', search.trim()) }}>
            <Search className="absolute top-2.5 left-3 size-4 text-ink-3" />
            <Input className="pl-9" placeholder="Search AWB or NDR id, press Enter" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search" />
          </form>
          <Select value={filters.reason} onChange={(e) => set('reason', e.target.value)} aria-label="Reason">
            <option value="">All reasons</option>
            {Object.entries(REASON_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select value={filters.language} onChange={(e) => set('language', e.target.value)} aria-label="Language">
            <option value="">All languages</option>
            {Object.entries(LANG_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select value={filters.state} onChange={(e) => set('state', e.target.value)} aria-label="Conversation state">
            <option value="">All states</option>
            {Object.entries(STATE_LABEL).filter(([k]) => !['NEW', 'CONTACTED', 'PROCESSING_ACTION'].includes(k)).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select value={filters.workflow} onChange={(e) => set('workflow', e.target.value)} aria-label="Workflow status">
            <option value="">Any workflow status</option>
            {Object.entries(WORKFLOW_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select value={filters.scope} onChange={(e) => set('scope', e.target.value)} aria-label="Conversation source">
            <option value="">All: demo, evaluation, operational</option>
            <option value="operational">Operational only</option>
            <option value="simulation">Demo (simulated) only</option>
            <option value="evaluation">Evaluation only</option>
          </Select>
          <Select value={filters.brand} onChange={(e) => set('brand', e.target.value)} aria-label="Brand">
            <option value="">All brands</option>
            {brands.data?.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
          </Select>
          <Select value={filters.status} onChange={(e) => set('status', e.target.value)} aria-label="Shipment status">
            <option value="">Any TMS status</option>
            {['NDR', 'REATTEMPT_SCHEDULED', 'RTO_CONFIRMED'].map((s) => <option key={s} value={s}>{label({}, s)}</option>)}
          </Select>
          <Select value={filters.origin} onChange={(e) => set('origin', e.target.value)} aria-label="Record source">
            <option value="">All record sources</option>
            {Object.entries(ORIGIN_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          {(['from', 'to'] as const).map((k) => (
            <label key={k} className="flex items-center gap-1.5 text-xs text-ink-2">Failed {k}
              <Input type="date" className="w-36" value={filters[k]} onChange={(e) => set(k, e.target.value)} />
            </label>
          ))}
          {params.toString() && params.toString() !== `page=${page}` && (
            <Button size="sm" variant="ghost" onClick={() => { setSearch(''); setParams(new URLSearchParams()) }}><X className="size-3.5" />Clear filters</Button>
          )}
        </div>
        {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <Spinner /> : !q.data.items.length ? (
          <Empty title="No shipments match" hint="Clear filters, or run a sync from Settings to pull open NDRs from the TMS." />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="sticky top-0 z-10 bg-white text-left text-xs text-ink-3">
                <tr>{['AWB', 'Source', 'Customer', 'NDR reason', 'Eligible', 'Workflow', 'Conversation', 'TMS write-back'].map((h, i) => <th key={h} scope="col" className={cn('px-3 py-2.5 font-medium whitespace-nowrap', [1, 2, 4].includes(i) && 'hidden lg:table-cell')}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {q.data.items.map((s) => (
                  <tr key={s.awb + s.ndr_id} className="border-t border-line align-top hover:bg-canvas">
                    <td className="px-3 py-2.5 font-medium whitespace-nowrap"><Link to={`/shipments/${s.awb}`} className="text-brand-700 hover:underline">{s.awb}</Link><Sub><span className="font-normal">{s.brand}</span></Sub></td>
                    <td className="hidden px-3 py-2.5 lg:table-cell"><OriginPill origin={s.origin} /></td>
                    <td className="hidden px-3 py-2.5 lg:table-cell"><span className="whitespace-nowrap">{s.customer}</span><Sub>{[s.city, label(LANG_LABEL, s.language)].filter(Boolean).join(' · ')}</Sub></td>
                    <td className="px-3 py-2.5" title={s.courier_remark}><span className="whitespace-nowrap">{label(REASON_LABEL, s.reason_code)}<span className="text-ink-3"> #{s.attempt_no}</span></span><Sub>{dateTime(s.attempted_at)}</Sub></td>
                    <td className="hidden px-3 py-2.5 tabular-nums lg:table-cell"><span>{s.eligible === undefined ? '—' : s.eligible ? 'Yes' : 'No'}</span><Sub>{s.payment_mode === 'COD' ? <>COD <span>{`₹${s.cod_amount}`}</span></> : 'Prepaid'}</Sub></td>
                    <td className="px-3 py-2.5"><WorkflowBadge status={s.workflow} />{s.next_action && s.next_action !== 'none' && <Sub>Next: {label(NEXT_LABEL, s.next_action)}</Sub>}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex flex-wrap items-center gap-1.5">
                        {s.conversation_id ? <Link to={`/conversations/${s.conversation_id}`}><StateBadge state={s.state} /></Link> : <StateBadge state={s.state} />}
                        <ModeBadge mode={s.state === 'HUMAN_HANDOFF' ? 'human' : s.mode} />
                        {s.outcome && <OutcomeBadge outcome={s.outcome} />}
                      </div>
                      {s.customer_message && <Quote who="Customer" text={s.customer_message.text} />}
                      {s.agent_message && <Quote who={s.agent_message.sender === 'human' ? 'Desk' : 'Agent'} text={s.agent_message.text} />}
                      {s.latest_action && <Sub>{label(ACTION_LABEL, s.latest_action.kind)} · {timeAgo(s.latest_action.at)}</Sub>}
                    </td>
                    <td className="px-3 py-2.5"><WritebackBadge write={s.writeback} /><Sub>TMS: {label({}, s.shipment_status)}</Sub></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {q.data && q.data.total > 0 && (
          <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-xs text-ink-2">
            <span>{((page - 1) * q.data.page_size + 1).toLocaleString('en-IN')}–{Math.min(page * q.data.page_size, q.data.total).toLocaleString('en-IN')} of {q.data.total.toLocaleString('en-IN')} shipments · page {page} of {pages}</span>
            <div className="flex gap-1">
              <Button size="sm" disabled={page <= 1} onClick={() => set('page', String(page - 1))} aria-label="Previous page"><ChevronLeft className="size-3.5" /></Button>
              <Button size="sm" disabled={page >= pages} onClick={() => set('page', String(page + 1))} aria-label="Next page"><ChevronRight className="size-3.5" /></Button>
            </div>
          </div>
        )}
      </Card>
    </>
  )
}

function Quote({ who, text }: { who: string; text: string }) {
  return <div className="mt-0.5 max-w-[210px] truncate text-xs text-ink-2" title={text}><span className="font-medium">{who}:</span> {text}</div>
}

function Sub({ children }: { children: ReactNode }) {
  return <div className="mt-0.5 text-xs text-ink-2">{children}</div>
}
