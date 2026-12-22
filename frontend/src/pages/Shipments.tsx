import { useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight, Search, X } from 'lucide-react'
import { api } from '@/lib/api'
import type { Paged, ShipmentRow } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, ModeBadge, OutcomeBadge, PageHeader, Select, Spinner, StateBadge } from '@/components/ui'
import { cn, dateTime, label, LANG_LABEL, REASON_LABEL, STATE_LABEL } from '@/lib/format'

const FILTERS = ['reason', 'language', 'state', 'status', 'brand', 'source'] as const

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
      <PageHeader title="NDR Shipments" subtitle="Failed deliveries from the TMS, with the conversation state for each. Customer details are masked." />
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
          <Select value={filters.brand} onChange={(e) => set('brand', e.target.value)} aria-label="Brand">
            <option value="">All brands</option>
            {brands.data?.map((b) => <option key={b.name} value={b.name}>{b.name}</option>)}
          </Select>
          <Select value={filters.status} onChange={(e) => set('status', e.target.value)} aria-label="Shipment status">
            <option value="">Any TMS status</option>
            {['NDR', 'REATTEMPT_SCHEDULED', 'RTO_CONFIRMED'].map((s) => <option key={s} value={s}>{label({}, s)}</option>)}
          </Select>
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
                <tr>{['AWB', 'Brand', 'Customer', 'Reason', 'Attempted', 'Lang', 'COD', 'TMS status', 'Conversation', 'Outcome'].map((h, i) => <th key={h} scope="col" className={cn('px-4 py-2.5 font-medium whitespace-nowrap', [1, 2, 4, 5, 6, 7].includes(i) && 'hidden lg:table-cell')}>{h}</th>)}</tr>
              </thead>
              <tbody>
                {q.data.items.map((s) => (
                  <tr key={s.awb + s.ndr_id} className="border-t border-line hover:bg-canvas">
                    <td className="px-4 py-2.5 font-medium whitespace-nowrap"><Link to={`/shipments/${s.awb}`} className="text-brand-700 hover:underline">{s.awb}</Link></td>
                    <td className="hidden lg:table-cell px-4 py-2.5">{s.brand}</td>
                    <td className="hidden lg:table-cell px-4 py-2.5 whitespace-nowrap text-ink-2">{s.customer}{s.city && <span className="text-ink-3"> · {s.city}</span>}</td>
                    <td className="px-4 py-2.5 whitespace-nowrap" title={s.courier_remark}>{label(REASON_LABEL, s.reason_code)}<span className="text-ink-3"> #{s.attempt_no}</span></td>
                    <td className="hidden lg:table-cell px-4 py-2.5 whitespace-nowrap text-ink-2">{dateTime(s.attempted_at)}</td>
                    <td className="hidden lg:table-cell px-4 py-2.5">{label(LANG_LABEL, s.language)}</td>
                    <td className="hidden lg:table-cell px-4 py-2.5 tabular-nums">{s.payment_mode === 'COD' ? `₹${s.cod_amount}` : 'Prepaid'}</td>
                    <td className="hidden lg:table-cell px-4 py-2.5 text-xs whitespace-nowrap text-ink-2">{label({}, s.shipment_status)}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-1.5">
                        {s.conversation_id ? <Link to={`/conversations/${s.conversation_id}`}><StateBadge state={s.state} /></Link> : <StateBadge state={s.state} />}
                        <ModeBadge mode={s.state === 'HUMAN_HANDOFF' ? 'human' : s.mode} />
                      </div>
                    </td>
                    <td className="px-4 py-2.5"><OutcomeBadge outcome={s.outcome} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        {q.data && q.data.total > 0 && (
          <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-xs text-ink-2">
            <span>{q.data.total.toLocaleString('en-IN')} shipments · page {page} of {pages}</span>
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
