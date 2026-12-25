import { Link, useNavigate, useParams } from 'react-router-dom'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FlaskConical, ArrowLeft, Lock, MessageSquarePlus, RefreshCw } from 'lucide-react'
import { toast } from 'sonner'
import { api, can } from '@/lib/api'
import type { TimelineItem, WorkflowPlan } from '@/types'
import { Button, Card, ErrorBox, ModeBadge, OutcomeBadge, PageHeader, Pill, Spinner, StateBadge } from '@/components/ui'
import { Timeline } from '@/components/Timeline'
import { PlanCard } from '@/components/workflow'
import { ACTION_LABEL, dateTime, label, LANG_LABEL, ORIGIN_LABEL, REASON_LABEL, SOURCE_LABEL } from '@/lib/format'

type Detail = {
  awb: string
  brand: string
  status: string
  payment_mode: string
  cod_amount: number
  next_attempt: { date: string; slot: string } | null
  opted_out: boolean
  payment_link: string | null
  items: { name: string; qty: number; sku: string }[]
  last_synced_at: string | null
  customer: { name: string; phone: string | null }
  address: { line1?: string; landmark?: string; city?: string; pincode?: string }
  ndr_events: { ndr_id: string; reason_code: string; courier_remark: string; attempt_no: number; attempted_at: string; tms_status: string; source: string; origin?: string }[]
  conversations: { id: string; state: string; mode: string; outcome: string | null; language: string; source: string; created_at: string }[]
  actions: { id: number; type: string; status: string; attempts: number; http_status: number | null; actor: string; error: string | null; idempotency_key: string; payload: Record<string, unknown>; created_at: string }[]
  timeline: TimelineItem[]
  tms_timeline: { at: string; event: string; detail?: string }[]
  workflow?: WorkflowPlan | null
  pii_revealed: boolean
}

export default function ShipmentDetail() {
  const { awb = '' } = useParams()
  const nav = useNavigate()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['shipment', awb], queryFn: () => api.get<Detail>(`/api/shipments/${awb}`) })
  const canAct = can('desk')
  const refresh = useMutation({
    mutationFn: () => api.post(`/api/shipments/${awb}/refresh`),
    onSuccess: () => { toast.success('Refreshed from the TMS'); qc.invalidateQueries({ queryKey: ['shipment', awb] }) },
    onError: (e) => toast.error(e.message),
  })
  const start = useMutation({
    mutationFn: () => api.post<{ conversation_id: string; created: boolean }>(`/api/shipments/${awb}/conversation`),
    onSuccess: (r) => { toast.success(r.created ? 'Customer contacted' : 'Conversation already exists'); nav(`/conversations/${r.conversation_id}`) },
    onError: (e) => toast.error(e.message),
  })

  if (q.isError) return <ErrorBox error={q.error} />
  if (!q.data) return <Spinner />
  const d = q.data
  const ndr = d.ndr_events[d.ndr_events.length - 1]
  const last = d.timeline[d.timeline.length - 1]
  const blocked = !!d.workflow?.blocked_by && d.workflow.blocked_by !== 'has_conversation'

  return (
    <>
      <Link to="/shipments" className="mb-3 inline-flex items-center gap-1 text-xs text-ink-2 hover:text-ink"><ArrowLeft className="size-3.5" />All shipments</Link>
      <PageHeader
        title={d.awb}
        subtitle={`${d.brand} · ${label(REASON_LABEL, ndr?.reason_code)} · attempt ${ndr?.attempt_no ?? '—'}${ndr?.origin ? ` · record source: ${label(ORIGIN_LABEL, ndr.origin)}` : ''}`}
        actions={
          <>
            <Button onClick={() => refresh.mutate()} loading={refresh.isPending} disabled={!canAct} title={canAct ? '' : 'Sign in under Settings'}><RefreshCw className="size-3.5" />Refresh from TMS</Button>
            {(d.workflow?.simulation?.allowed || d.workflow?.conversation?.scope === 'simulation') && <Link to={`/chat?awb=${d.awb}`} className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-line bg-white px-3.5 text-sm font-medium hover:bg-canvas"><FlaskConical className="size-3.5" aria-hidden />Simulate as customer</Link>}
            {!d.conversations.length && <Button variant="primary" onClick={() => start.mutate()} loading={start.isPending} disabled={!canAct || d.opted_out || blocked} title={blocked ? d.workflow?.blocked_reason ?? '' : ''}><MessageSquarePlus className="size-3.5" />Contact customer</Button>}
          </>
        }
      />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-1">
          {d.workflow && <PlanCard plan={d.workflow} latest={last && { what: label(ACTION_LABEL, last.kind), at: last.at }} />}
          <Card title="Shipment" action={!d.pii_revealed && <Pill className="border-line bg-canvas text-ink-2"><Lock className="size-3" />PII masked</Pill>}>
            <dl className="grid grid-cols-[110px_1fr] gap-x-3 gap-y-2 px-4 py-3 text-sm">
              <dt className="text-ink-3">NDR</dt><dd>{ndr?.ndr_id}{ndr && <span className="text-ink-2"> · failed {dateTime(ndr.attempted_at)}</span>}</dd>
              <dt className="text-ink-3">TMS status</dt><dd className="font-medium">{label({}, d.status)}</dd>
              <dt className="text-ink-3">Payment</dt><dd>{d.payment_mode}{d.payment_mode === 'COD' && ` · ₹${d.cod_amount}`}</dd>
              {d.payment_link && <><dt className="text-ink-3">Pay link</dt><dd className="truncate font-mono text-xs">{d.payment_link}</dd></>}
              <dt className="text-ink-3">Next attempt</dt><dd>{d.next_attempt ? `${d.next_attempt.date} · ${d.next_attempt.slot}` : '—'}</dd>
              <dt className="text-ink-3">Customer</dt><dd>{d.customer.name}{d.customer.phone && <span className="text-ink-3"> · {d.customer.phone}</span>}</dd>
              <dt className="text-ink-3">Address</dt><dd>{[d.address.line1, d.address.landmark, d.address.city, d.address.pincode].filter(Boolean).join(', ')}</dd>
              <dt className="text-ink-3">Opted out</dt><dd>{d.opted_out ? 'Yes, never message again' : 'No'}</dd>
              <dt className="text-ink-3">Items</dt><dd>{d.items?.map((i) => `${i.qty} × ${i.name}`).join(', ') || '—'}</dd>
              <dt className="text-ink-3">Courier remark</dt><dd className="text-ink-2">{ndr?.courier_remark}</dd>
              <dt className="text-ink-3">Last sync</dt><dd className="text-ink-2">{dateTime(d.last_synced_at)}</dd>
            </dl>
          </Card>
          <Card title="Conversations">
            {!d.conversations.length ? <p className="px-4 py-4 text-sm text-ink-3">Customer not contacted yet.</p> : (
              <ul className="divide-y divide-line">
                {d.conversations.map((c) => (
                  <li key={c.id}>
                    <Link to={`/conversations/${c.id}`} className="flex items-center justify-between gap-2 px-4 py-2.5 hover:bg-canvas">
                      <div className="flex flex-wrap items-center gap-1.5"><StateBadge state={c.state} /><ModeBadge mode={c.mode} /><OutcomeBadge outcome={c.outcome} /></div>
                      <span className="text-xs text-ink-3">{label(LANG_LABEL, c.language)} · {label(SOURCE_LABEL, c.source)}</span>
                    </Link>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card title="TMS write-backs" subtitle="Every write carries an idempotency key, so retries never double-apply">
            {!d.actions.length ? <p className="px-4 py-4 text-sm text-ink-3">No writes yet.</p> : (
              <ul className="divide-y divide-line text-sm">
                {d.actions.map((a) => (
                  <li key={a.id} className="px-4 py-2.5">
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{a.type}</span>
                      <Pill className={a.status === 'succeeded' ? 'border-good/30 bg-good/10 text-[#006c10]' : a.status === 'pending' ? 'border-warning/50 bg-warning/15 text-[#7a5200]' : 'border-critical/30 bg-critical/5 text-[#9b1c1d]'}>{a.status}</Pill>
                    </div>
                    <div className="mt-0.5 text-xs text-ink-3">{a.actor} · {a.attempts} attempt{a.attempts === 1 ? '' : 's'} · HTTP {a.http_status ?? '—'}</div>
                    <div className="truncate font-mono text-[11px] text-ink-3" title={a.idempotency_key}>{a.idempotency_key}</div>
                    {a.error && <div className="mt-0.5 text-xs text-[#9b1c1d]">{a.error}</div>}
                  </li>
                ))}
              </ul>
            )}
          </Card>
        </div>
        <div className="space-y-4 lg:col-span-2">
          <Card title="Timeline" subtitle="Customer messages, AI decisions, API calls and shipment status, in order">
            <Timeline items={d.timeline} />
          </Card>
          <Card title="TMS shipment timeline" subtitle="As reported by the TMS on the last refresh">
            {!d.tms_timeline.length ? <p className="px-4 py-4 text-sm text-ink-3">Not fetched yet.</p> : (
              <table className="w-full text-sm">
                <tbody>
                  {d.tms_timeline.map((t, i) => (
                    <tr key={i} className="border-t border-line first:border-0">
                      <td className="px-4 py-2 whitespace-nowrap text-ink-3">{dateTime(t.at)}</td>
                      <td className="px-4 py-2 font-medium">{label({}, t.event)}</td>
                      <td className="px-4 py-2 text-ink-2">{t.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        </div>
      </div>
    </>
  )
}
