import { useState } from 'react'
import { Link } from 'react-router-dom'
import { keepPreviousData, useQuery } from '@tanstack/react-query'
import { AlertTriangle, CheckCircle2, ChevronLeft, ChevronRight, CircleDot, Hourglass, MessageSquareText, OctagonX } from 'lucide-react'
import { api } from '@/lib/api'
import { useWorkflowSummary } from '@/lib/data'
import type { Paged, ShipmentRow, WorkflowPlan, WorkflowSummary, Writeback } from '@/types'
import { Button, Card, Empty, ErrorBox, Pill, Spinner } from '@/components/ui'
import { cn, dateTime, label, LANG_LABEL, NEXT_LABEL, OUTCOME_LABEL, REASON_LABEL, SCOPE_LABEL, WORKFLOW_LABEL, WRITE_LABEL } from '@/lib/format'

const TONE: Record<string, [string, typeof CircleDot]> = {
  NDR_DETECTED: ['border-line bg-canvas text-ink-2', CircleDot],
  AWAITING_CONTACT: ['border-line bg-white text-ink-2', Hourglass],
  AWAITING_RESPONSE: ['border-brand-100 bg-brand-50 text-brand-700', Hourglass],
  CONVERSATION_STARTED: ['border-brand-100 bg-brand-50 text-brand-700', MessageSquareText],
  RESOLVED: ['border-good/30 bg-good/10 text-[#006c10]', CheckCircle2],
  RTO_CONFIRMED: ['border-serious/40 bg-serious/10 text-[#9a3f12]', OctagonX],
  ESCALATED: ['border-warning/50 bg-warning/15 text-[#7a5200]', AlertTriangle],
  OPTED_OUT: ['border-line bg-canvas text-ink-2', OctagonX],
}
const n = (v: number) => v.toLocaleString('en-IN')

export function WorkflowBadge({ status }: { status?: string }) {
  if (!status) return <span className="text-ink-3">—</span>
  const [cls, Icon] = TONE[status] ?? TONE.NDR_DETECTED
  return <Pill className={cls}><Icon className="size-3" aria-hidden />{label(WORKFLOW_LABEL, status)}</Pill>
}

export function WritebackBadge({ write: w }: { write?: Writeback | null }) {
  if (!w) return <span className="text-ink-2">None</span>
  const [cls, Icon] = w.status === 'succeeded' ? ['border-good/30 bg-good/10 text-[#006c10]', CheckCircle2] as const
    : w.status === 'pending' ? ['border-warning/50 bg-warning/15 text-[#7a5200]', Hourglass] as const : ['border-critical/30 bg-critical/5 text-[#9b1c1d]', OctagonX] as const
  return <Pill className={cls}><Icon className="size-3" aria-hidden />{label(OUTCOME_LABEL, w.type)}: {label(WRITE_LABEL, w.status)}</Pill>
}

const PARTS = ['operational', 'simulation', 'evaluation'] as const

/** The rescue workflow in numbers. Customers, simulations and tests never share a column. */
export function WorkflowTable({ data: d }: { data: WorkflowSummary }) {
  if (!d.writebacks) return null // an API older than this console
  const rows: [string, (p: (typeof PARTS)[number]) => number, string?][] = [
    ['Conversations started', (p) => d.conversations[p]],
    ...(['AWAITING_RESPONSE', 'CONVERSATION_STARTED', 'RESOLVED', 'RTO_CONFIRMED', 'ESCALATED', 'OPTED_OUT'] as const)
      .map((s): [string, (p: (typeof PARTS)[number]) => number, string] => [s === 'CONVERSATION_STARTED' ? 'In conversation' : WORKFLOW_LABEL[s], (p) => d.statuses[p][s], s]),
    ['TMS write-backs confirmed', (p) => d.writebacks[p].succeeded],
    ['TMS write-backs refused', (p) => d.writebacks[p].failed],
    ['TMS write-backs not confirmed yet', (p) => d.writebacks[p].pending],
  ]
  return (
    <Card title="Rescue workflow" subtitle="From the NDR to the write-back, over all records. The filters below do not change this card."
      action={<Link to="/chat" className="text-xs font-medium text-brand-700 hover:underline">Open the customer chat</Link>}>
      <div className="grid gap-x-6 lg:grid-cols-[220px_minmax(0,1fr)]">
        <dl className="grid grid-cols-2 gap-3 px-4 py-3 lg:grid-cols-1 lg:content-start">
          <div><dt className="text-xs text-ink-2">Total NDR shipments</dt><dd className="text-2xl font-semibold tabular-nums"><Link to="/shipments" className="hover:underline">{n(d.shipments)}</Link></dd></div>
          <div><dt className="text-xs text-ink-2">Eligible, not contacted yet</dt><dd className="text-2xl font-semibold tabular-nums"><Link to="/shipments?workflow=AWAITING_CONTACT&scope=operational" className="hover:underline">{n(d.eligible)}</Link></dd></div>
        </dl>
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Workflow figures">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-2"><tr><th scope="col" className="px-4 py-2 font-medium">Step</th>{PARTS.map((p) => <th key={p} scope="col" className="px-4 py-2 text-right font-medium">{SCOPE_LABEL[p]}</th>)}</tr></thead>
            <tbody>
              {rows.map(([name, get, status]) => (
                <tr key={name} className="border-t border-line">
                  <th scope="row" className="px-4 py-1.5 text-left font-normal">{name}</th>
                  {PARTS.map((p) => <td key={p} className="px-4 py-1.5 text-right tabular-nums">{status && get(p) ? <Link className="text-brand-700 underline" to={`/shipments?workflow=${status}&scope=${p}`}>{n(get(p))}</Link> : n(get(p))}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="border-t border-line px-4 py-2 text-xs text-ink-2">{!!d.blocked.closed && <span className="font-semibold">{n(d.blocked.closed)} NDRs under Operational were closed in the TMS without any conversation; they are no result of this app. </span>}Operational: customers, and NDRs the TMS closed itself. Demo: a simulated customer answered, by script or typed by us. Evaluation: test runs.</p>
    </Card>
  )
}

const BLOCK_LABEL: Record<string, string> = {
  other_account: 'belongs to an evaluator', opted_out: 'customer opted out', closed: 'NDR closed in the TMS', no_customer: 'no contact details',
  unknown_reason: 'unknown NDR reason, for manual review', newer_ndr: 'replaced by a newer NDR', has_conversation: 'has a customer conversation',
}

/** Demo coverage: which share of the NDRs that may be contacted has a simulated conversation. */
export function CoverageCard({ data: d }: { data: WorkflowSummary }) {
  const c = d.coverage
  if (!c) return null
  const why = Object.entries(c.ineligible_by_reason).map(([k, v]) => `${n(v)} ${BLOCK_LABEL[k] ?? label({}, k).toLowerCase()}`).join(', ')
  const items: [string, number, string?][] = [
    ['Total NDR shipments', c.shipments, '/shipments'], ['Eligible', c.eligible], ['Not eligible', c.ineligible],
    ['Demo conversations', c.conversations, '/shipments?scope=simulation'], ['Demo completed', c.completed, '/conversations?scope=simulation&group=resolved'],
    ['Demo pending', c.pending, '/conversations?scope=simulation&group=pending'], ['Demo escalated', c.escalated, '/conversations?scope=simulation&group=escalated'],
    ['Customer conversations', d.conversations.operational, '/conversations'], ['Evaluation conversations', d.conversations.evaluation, '/conversations?scope=evaluation'],
    ['Without a conversation', d.without_conversation, '/shipments?state=NOT_CONTACTED'], ['Duplicate or invalid', c.duplicates + c.invalid], ['Demo writes refused', d.writebacks.simulation.failed],
  ]
  return (
    <Card title="Demo coverage" subtitle="Demo conversations are simulated: a script or one of us answers as the customer. The agent and the TMS sandbox writes are real. Nobody was messaged.">
      <div className="px-4 pt-3">
        <p className="text-sm"><span className="text-2xl font-semibold tabular-nums">{c.percent === null ? '—' : `${c.percent}%`}</span> <span className="text-ink-2">{n(c.covered)} of {n(c.eligible)} eligible shipments have a demo conversation</span></p>
        <div className="mt-2 h-2 overflow-hidden rounded-full bg-canvas" role="img" aria-label={`Coverage ${c.percent ?? 0} percent`}><div className="h-full bg-brand-700" style={{ width: `${c.percent ?? 0}%` }} /></div>
      </div>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-3 px-4 py-3 sm:grid-cols-3 lg:grid-cols-6">
        {items.map(([name, value, to]) => (
          <div key={name}><dt className="text-xs text-ink-2">{name}</dt><dd className="text-lg font-semibold tabular-nums">{to ? <Link to={to} className="text-brand-700 underline">{n(value)}</Link> : n(value)}</dd></div>
        ))}
      </dl>
      {why && <p className="border-t border-line px-4 py-2 text-xs text-ink-2">Not eligible: {why}. These get no demo conversation and stay visible in the list.</p>}
    </Card>
  )
}

/** Counts over all records, each a link to exactly the records it counts. */
export function WorkflowCounts({ data: d, active }: { data: WorkflowSummary; active: string }) {
  const op = d.statuses.operational
  const tile = (name: string, value: number, q: string, hint?: string) => (
    <Link key={name} to={`/shipments?${q}`} aria-current={active === q ? 'true' : undefined}
      className={cn('rounded-lg border px-3 py-2 hover:border-brand-500', active === q ? 'border-brand-500 bg-brand-50' : 'border-line bg-white')}>
      <span className="block text-lg font-semibold tabular-nums">{n(value)}</span>
      <span className="block text-xs text-ink-2">{name}</span>
      {hint && <span className="block text-[11px] text-ink-3">{hint}</span>}
    </Link>
  )
  const wrong = Object.entries(d.links).filter(([, v]) => v)
  return (
    <section className="mb-4" aria-label="Workflow counts">
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 xl:grid-cols-8">
        {(['NDR_DETECTED', 'AWAITING_CONTACT', 'AWAITING_RESPONSE', 'CONVERSATION_STARTED', 'ESCALATED', 'RESOLVED', 'RTO_CONFIRMED', 'OPTED_OUT'] as const)
          .map((s) => tile(WORKFLOW_LABEL[s], op[s], `workflow=${s}&scope=operational`))}
      </div>
      <p className="mt-2 text-xs text-ink-2">
        The tiles count operational NDRs, not demos or tests. {n(d.matched_to_ndr)} of {n(d.shipments)} shipments are matched to their NDR by AWB. Connected to a customer conversation: {n(d.connected.operational)}.
        {!!d.connected.simulation && <>{' '}<Link className="text-brand-700 underline" to="/shipments?scope=simulation">Connected to a demo conversation: {n(d.connected.simulation)}</Link>.</>}
        {' '}<Link className="text-brand-700 underline" to="/shipments?scope=evaluation">Connected to a test: {n(d.connected.evaluation)}</Link>.
        {' '}<Link className="text-brand-700 underline" to="/shipments?state=NOT_CONTACTED">Without a conversation: {n(d.without_conversation)}</Link>.
        {' '}{wrong.length ? <b className="text-[#9b1c1d]">Link problems: {wrong.map(([k, v]) => `${label({}, k)} ${n(v)}`).join(', ')}.</b> : 'No duplicate or unmatched records.'}
      </p>
    </section>
  )
}

export function PlanCard({ plan: p, latest }: { plan: WorkflowPlan; latest?: { what: string; at: string | null } }) {
  const off = [!p.channels.whatsapp && 'WhatsApp', !p.channels.voice && 'phone calls'].filter(Boolean)
  return (
    <Card title="Workflow" subtitle="Where this NDR stands and what comes next. Looking at it sends nothing." action={<WorkflowBadge status={p.status} />}>
      <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-2 px-4 py-3 text-sm">
        <dt className="text-ink-2">Latest action</dt><dd>{latest ? `${latest.what} · ${dateTime(latest.at)}` : 'Imported from the TMS'}</dd>
        <dt className="text-ink-2">Next action</dt><dd className="font-medium">{label(NEXT_LABEL, p.next_action)}{p.due_at && <span className="font-normal text-ink-2"> · {dateTime(p.due_at)}</span>}</dd>
        <dt className="text-ink-2">Eligible</dt><dd>{p.eligible ? 'Yes' : 'No'}</dd>
        {p.customer_message && <><dt className="text-ink-2">Customer said</dt><dd>“{p.customer_message.text}”</dd></>}
        {p.agent_message && <><dt className="text-ink-2">{p.agent_message.sender === 'human' ? 'Desk said' : 'Agent said'}</dt><dd>“{p.agent_message.text}”</dd></>}
        {p.writeback !== undefined && <><dt className="text-ink-2">TMS write-back</dt><dd><WritebackBadge write={p.writeback} /></dd></>}
        {p.starts && <><dt className="text-ink-2">Started by</dt><dd>{p.starts === 'automatic' ? 'The next sync' : 'The desk (automatic contact is off)'}</dd></>}
        {p.offers.length > 0 && <><dt className="text-ink-2">Aim</dt><dd>{p.offers.map((o) => label(OUTCOME_LABEL, o)).join(' or ')}, only after a clear yes</dd></>}
        {!p.eligible && p.blocked_by !== 'has_conversation' && <><dt className="text-ink-2">Not contacted</dt><dd>{p.blocked_reason}</dd></>}
        <dt className="text-ink-2">Limits</dt><dd className="text-ink-2">{p.limits.reminders} reminder, then the desk. Desk after {p.limits.unclear_answers} unclear answers.{off.length > 0 && ` Switched off: ${off.join(' and ')}.`}</dd>
      </dl>
      {p.message_preview && (
        <div className="border-t border-line px-4 py-3">
          <p className="text-xs font-medium text-ink-2">Prepared first message ({label(LANG_LABEL, p.language)}), not sent</p>
          <p className="mt-1 rounded-lg bg-canvas px-3 py-2 text-sm">{p.message_preview}</p>
        </div>
      )}
    </Card>
  )
}

/** The NDRs the agent may start with, most urgent first. A list to look at: contacting stays with the sync or the desk. */
export function ContactQueue() {
  const [page, setPage] = useState(1)
  const sum = useWorkflowSummary().data
  const q = useQuery({
    queryKey: ['contact-queue', page], placeholderData: keepPreviousData, refetchInterval: 30_000,
    queryFn: () => api.get<Paged<ShipmentRow>>('/api/shipments', { workflow: 'AWAITING_CONTACT', scope: 'operational', sort: 'priority', page, page_size: 8 }),
  })
  if (q.data && q.data.items.some((i) => !i.workflow)) return null // an API older than this console ignores the filter
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1
  const blocked = Object.entries(sum?.blocked || {}).filter(([k]) => k !== 'has_conversation' && k !== 'demo')
  return (
    <Card className="mb-4" title="Ready for the agent" subtitle="NDRs the agent may start with: open, not opted out, no conversation yet. Later attempts first. This list sends nothing."
      action={<Link to="/shipments?workflow=AWAITING_CONTACT&scope=operational" className="text-xs font-medium text-brand-700 hover:underline">Open in Shipments</Link>}>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <Spinner /> : !q.data.items.length ? <Empty title="Nobody is waiting for a first contact" /> : (
        <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Contact queue">
          <table className="w-full text-sm">
            <thead className="text-left text-xs text-ink-2"><tr>{['AWB', 'Brand', 'Reason', 'Failed on', 'Language', 'Next action'].map((h) => <th key={h} scope="col" className="px-4 py-2 font-medium">{h}</th>)}</tr></thead>
            <tbody>
              {q.data.items.map((s) => (
                <tr key={s.ndr_id} className="border-t border-line">
                  <td className="px-4 py-2 font-medium"><Link className="text-brand-700 hover:underline" to={`/shipments/${s.awb}`}>{s.awb}</Link></td>
                  <td className="px-4 py-2">{s.brand}</td>
                  <td className="px-4 py-2 whitespace-nowrap">{label(REASON_LABEL, s.reason_code)} <span className="text-ink-2">#{s.attempt_no}</span></td>
                  <td className="px-4 py-2 whitespace-nowrap text-ink-2">{dateTime(s.attempted_at)}</td>
                  <td className="px-4 py-2">{label(LANG_LABEL, s.language)}</td>
                  <td className="px-4 py-2">{label(NEXT_LABEL, s.next_action)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {q.data && (
        <div className="flex items-center justify-between gap-3 border-t border-line px-4 py-2.5 text-xs text-ink-2">
          <span>{n(q.data.total)} ready · page {page} of {pages}{blocked.length > 0 && ` · not allowed: ${blocked.map(([k, v]) => `${n(v)} ${label({}, k).toLowerCase()}`).join(', ')}`}</span>
          <div className="flex gap-1">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)} aria-label="Previous in queue"><ChevronLeft className="size-3.5" /></Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)} aria-label="Next in queue"><ChevronRight className="size-3.5" /></Button>
          </div>
        </div>
      )}
    </Card>
  )
}
