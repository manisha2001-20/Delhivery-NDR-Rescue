import { CheckCircle2, CircleDashed, Info, XCircle } from 'lucide-react'
import type { BusinessTargets, TargetStatus } from '@/types'
import { Card, Pill } from '@/components/ui'

const STATUS: Record<TargetStatus, { text: string; cls: string; icon: typeof Info }> = {
  MET: { text: 'Met', cls: 'border-good/30 bg-good/10 text-[#006c10]', icon: CheckCircle2 },
  NOT_MET: { text: 'Not met', cls: 'border-serious/40 bg-serious/10 text-[#9a3f12]', icon: XCircle },
  INFO: { text: 'Info', cls: 'border-line bg-canvas text-ink-2', icon: Info },
  NOT_YET_MEASURABLE: { text: 'Not yet measurable', cls: 'border-line bg-white text-ink-3', icon: CircleDashed },
}

export function StatusPill({ status }: { status: TargetStatus }) {
  const s = STATUS[status]
  return <Pill className={s.cls}><s.icon className="size-3" aria-hidden />{s.text}</Pill>
}

/** The brief's pilot targets. Figures come only from live and WhatsApp conversations; on the TMS sandbox
 *  they describe sandbox traffic and the card says so. A metric without data shows no number. */
export function TargetsCard({ data }: { data: BusinessTargets }) {
  return (
    <Card title="Pilot targets" subtitle={data.real_world ? `From ${data.conversations} live conversations` : `Customer conversations only (${data.conversations.toLocaleString('en-IN')} so far), whichever kind is chosen above. ${data.note}`}>
      {/* scrolls sideways on a phone: focusable so keyboard users can scroll it too */}
      <div className="overflow-x-auto rounded-md focus-visible:outline-2 focus-visible:outline-brand-600" tabIndex={0} role="region" aria-label="Pilot targets table">
        <table className="w-full text-sm">
          <caption className="sr-only">Pilot targets: value, target, status and the data each one needs</caption>
          <thead>
            <tr className="text-left text-xs text-ink-3">
              <th scope="col" className="py-1.5 pl-4 pr-3 font-medium">Metric</th>
              <th scope="col" className="py-1.5 pr-3 text-right font-medium">Value</th>
              <th scope="col" className="py-1.5 pr-3 font-medium">Target</th>
              <th scope="col" className="py-1.5 pr-3 font-medium">Status</th>
              <th scope="col" className="py-1.5 pr-4 font-medium">Based on</th>
            </tr>
          </thead>
          <tbody>
            {data.metrics.map((m) => (
              <tr key={m.key} className="border-t border-line align-top">
                <th scope="row" className="py-2 pl-4 pr-3 text-left font-medium text-ink">{m.label}</th>
                <td className="py-2 pr-3 text-right tabular-nums text-ink">{m.value === null ? '—' : `${m.value}${m.unit === '%' ? '%' : ` ${m.unit}`}`}</td>
                <td className="py-2 pr-3 text-ink-2">{m.target ?? '—'}</td>
                <td className="py-2 pr-3"><StatusPill status={m.status} /></td>
                <td className="py-2 pr-4 text-xs text-ink-3">
                  {m.status === 'NOT_YET_MEASURABLE' ? <>Needs {m.data_required}</> : <>{m.n.toLocaleString('en-IN')} {m.n === 1 ? 'record' : 'records'}</>}
                  {m.note && <div>{m.note}</div>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  )
}
