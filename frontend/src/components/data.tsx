import type { ReactNode } from 'react'
import { Link } from 'react-router-dom'
import type { DataSummary } from '@/types'
import { Card, Pill } from '@/components/ui'
import { label, ORIGIN_HINT, ORIGIN_LABEL } from '@/lib/format'

const n = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('en-IN'))

export function OriginPill({ origin }: { origin?: string }) {
  if (!origin) return <span className="text-ink-3">—</span>
  return <Pill className="border-line bg-canvas text-ink-2"><span title={ORIGIN_HINT[origin]}>{label(ORIGIN_LABEL, origin)}</span></Pill>
}

function Fact({ name, value, to, children }: { name: string; value: string; to: string; children: ReactNode }) {
  return (
    <div className="px-4 py-3">
      <dt className="text-xs font-medium text-ink-2"><Link to={to} className="text-brand-700 hover:underline">{name}</Link></dt>
      <dd><span className="text-xl font-semibold tabular-nums">{value}</span><span className="mt-0.5 block text-xs text-ink-2">{children}</span></dd>
    </div>
  )
}

/** The total holds every kind, so each kind stands below it under its own name: only the first one is with customers. */
function Conversations({ counts: c }: { counts: DataSummary['conversations'] }) {
  const kinds = ([['Operational conversations', c.operational, ''], ['Simulated demo conversations', c.simulation, '?scope=simulation'], ['Evaluation conversations', c.evaluation, '?scope=evaluation'],
    ['Prepared demo set', c.demo, '?scope=demo']] as const).filter(([, v, q]) => v || q !== '?scope=demo')
  return (
    <div className="px-4 py-3" data-testid="conversation-counts">
      <dt className="text-xs font-medium text-ink-2">Total conversations</dt>
      <dd>
        <span className="text-xl font-semibold tabular-nums">{n(kinds.reduce((s, [, v]) => s + (v || 0), 0))}</span>
        {(c.operational || 0) === 0 && <span className="ml-1.5 text-xs text-ink-2">none with a customer</span>}
        <ul className="mt-1 space-y-0.5 text-xs">
          {kinds.map(([name, v, q]) => (
            <li key={name} className="flex justify-between gap-3"><Link to={`/conversations${q}`} className="text-brand-700 hover:underline">{name}</Link><span className="font-semibold tabular-nums">{n(v || 0)}</span></li>
          ))}
        </ul>
      </dd>
    </div>
  )
}

/** Four things that are easily mixed up, each with its own count from the database. */
export function DataCard({ data: d }: { data: DataSummary }) {
  const parts = Object.entries(d.ndrs_by_origin).filter(([k, v]) => v && k !== 'demo')
  const missing = d.dataset.events_in_file == null ? 0 : d.dataset.events_in_file - d.dataset.imported
  const run = d.scenarios.last_run
  return (
    <Card title="What is in this console" subtitle="Counted in the database. The filters below do not change this card.">
      <dl className="grid sm:grid-cols-2 xl:grid-cols-4">
        <Fact name="NDR events" value={n(d.ndr_events)} to="/shipments">
          Failed delivery attempts: {parts.map(([k, v]) => `${n(v)} ${label(ORIGIN_LABEL, k).toLowerCase()}`).join(', ') || 'none yet'}.
          {d.ndrs_by_origin.dataset > 0 && ` Dataset: ${n(d.dataset.imported)} of ${n(d.dataset.events_in_file)} events imported${missing > 0 ? `, ${n(missing)} missing` : ''}.`}
        </Fact>
        <Fact name="Shipments" value={n(d.shipments)} to="/shipments">Parcels behind these events: {n(d.unique_awbs)} different AWBs.</Fact>
        <Conversations counts={d.conversations} />
        <Fact name="Evaluation scenarios" value={n(d.scenarios.total)} to="/analytics">
          Labelled test cases, not customers. {run ? `Last run: ${n(run.passed)} of ${n(run.total)} passed.` : 'Not run on this server yet.'}
        </Fact>
      </dl>
    </Card>
  )
}
