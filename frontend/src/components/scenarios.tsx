import { useState } from 'react'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { ChevronLeft, ChevronRight } from 'lucide-react'
import { api } from '@/lib/api'
import type { Paged, Scenario } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, Select, Spinner } from '@/components/ui'
import { label, LANG_LABEL, OUTCOME_LABEL, REASON_LABEL } from '@/lib/format'

const ACTIONS = ['reattempt', 'address_update', 'prepaid', 'rto', 'no_reply', 'close_politely', 'redirect', 'no_promise', 'opt_out']

/** The labelled test cases themselves. They come from a file and are never stored as conversations. */
export function Scenarios() {
  const [f, setF] = useState({ search: '', language: '', action: '', reason: '', page: 1 })
  const q = useQuery({ queryKey: ['scenarios', f], queryFn: () => api.get<Paged<Scenario>>('/api/eval/scenarios', { ...f, page_size: 10 }), placeholderData: keepPreviousData })
  const set = (v: Partial<typeof f>) => setF({ ...f, page: 1, ...v })
  const d = q.data
  const pages = d ? Math.max(1, Math.ceil(d.total / d.page_size)) : 1
  return (
    <Card className="mt-4" title="Evaluation scenarios" subtitle="The labelled gold cases of the challenge pack. Test data: not conversations, not customers, and not counted anywhere else.">
      <div className="flex flex-wrap gap-2 border-b border-line p-3">
        <Input className="min-w-48 flex-1" placeholder="Search id or message" value={f.search} onChange={(e) => set({ search: e.target.value })} aria-label="Search scenarios" />
        <Select value={f.language} onChange={(e) => set({ language: e.target.value })} aria-label="Scenario language">
          <option value="">All languages</option>
          {['en', 'hi', 'hinglish', 'ta'].map((k) => <option key={k} value={k}>{label(LANG_LABEL, k)}</option>)}
        </Select>
        <Select value={f.action} onChange={(e) => set({ action: e.target.value })} aria-label="Expected action">
          <option value="">All expected actions</option>
          {ACTIONS.map((k) => <option key={k} value={k}>{label(OUTCOME_LABEL, k)}</option>)}
        </Select>
        <Select value={f.reason} onChange={(e) => set({ reason: e.target.value })} aria-label="Scenario reason">
          <option value="">All reasons</option>
          {Object.entries(REASON_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </Select>
      </div>
      {q.isError ? <ErrorBox error={q.error} /> : !d ? <Spinner /> : !d.items.length ? <Empty title="No scenario matches" hint="Clear the search or a filter." /> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Scenario list">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-3"><tr>{['Scenario', 'Language', 'Reason', 'What the customer writes', 'Expected action'].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {d.items.map((s) => (
                <tr key={s.id} className="border-t border-line align-top">
                  <td className="px-4 py-2 font-medium whitespace-nowrap">{s.id}</td>
                  <td className="px-4 py-2">{label(LANG_LABEL, s.language)}</td>
                  <td className="px-4 py-2">{label(REASON_LABEL, s.reason_code)}</td>
                  <td className="min-w-56 px-4 py-2 text-ink-2">{s.customer_turns.length ? s.customer_turns.map((t, i) => <div key={i}>{t}</div>) : <span className="text-ink-3">(never replies)</span>}</td>
                  <td className="px-4 py-2" title={s.expected_behaviour || undefined}>{label(OUTCOME_LABEL, s.expected_action)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {d && d.total > 0 && (
        <div className="flex items-center justify-between border-t border-line px-4 py-2.5 text-xs text-ink-2">
          <span>{d.total.toLocaleString('en-IN')} scenarios · page {f.page} of {pages}</span>
          <div className="flex gap-1">
            <Button size="sm" disabled={f.page <= 1} onClick={() => setF({ ...f, page: f.page - 1 })} aria-label="Previous scenarios"><ChevronLeft className="size-3.5" /></Button>
            <Button size="sm" disabled={f.page >= pages} onClick={() => setF({ ...f, page: f.page + 1 })} aria-label="Next scenarios"><ChevronRight className="size-3.5" /></Button>
          </div>
        </div>
      )}
    </Card>
  )
}
