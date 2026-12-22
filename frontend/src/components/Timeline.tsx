import { Bot, CheckCircle2, Cloud, MessageCircle, PhoneCall, UserRound, XCircle } from 'lucide-react'
import type { TimelineItem } from '@/types'
import { cn, dateTime, label } from '@/lib/format'

function icon(e: TimelineItem) {
  if (e.kind.startsWith('VOICE_')) return <PhoneCall className="size-3.5" />
  if (e.kind.startsWith('TMS_')) return <Cloud className="size-3.5" />
  if (e.kind === 'ACTION_REJECTED' || e.kind === 'ACTION_PENDING') return <XCircle className="size-3.5" />
  if (e.human) return <UserRound className="size-3.5" />
  if (e.kind === 'CUSTOMER_MESSAGE') return <MessageCircle className="size-3.5" />
  if (e.kind === 'RESOLVED') return <CheckCircle2 className="size-3.5" />
  return <Bot className="size-3.5" />
}

function tone(e: TimelineItem) {
  if (e.kind.startsWith('TMS_')) return 'bg-good/15 text-[#006c10]'
  if (e.kind === 'ACTION_REJECTED' || e.kind === 'ACTION_PENDING') return 'bg-critical/10 text-[#9b1c1d]'
  if (e.human) return 'bg-warning/20 text-[#7a5200]'
  return 'bg-brand-50 text-brand-700'
}

export function Timeline({ items }: { items: TimelineItem[] }) {
  if (!items.length) return <p className="px-4 py-6 text-sm text-ink-3">No events yet.</p>
  return (
    <ol className="relative space-y-3 px-4 py-4">
      {items.map((e, i) => (
        <li key={e.id} className="relative flex gap-3">
          {i < items.length - 1 && <span className="absolute top-7 left-[13px] h-[calc(100%-12px)] w-px bg-line" aria-hidden />}
          <span className={cn('z-10 grid size-7 shrink-0 place-items-center rounded-full', tone(e))}>{icon(e)}</span>
          <div className="min-w-0 flex-1 pb-1 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-x-2">
              <span className="font-medium">{label({}, e.kind)}</span>
              <span className="text-[11px] text-ink-3">{dateTime(e.at)}</span>
            </div>
            {e.customer_text && <p className="mt-0.5 truncate text-ink-2">“{e.customer_text}”</p>}
            {e.ai_decision && <p className="mt-0.5 text-xs text-ink-2">Decision: <span className="font-mono">{e.ai_decision}</span></p>}
            {(e.api_action || e.api_result) && (
              <p className="mt-0.5 text-xs text-ink-2">
                API: <span className="font-mono">{e.api_action ?? '—'}</span>{e.api_result && <> → <span className="font-mono">{e.api_result}</span></>}
              </p>
            )}
            {e.shipment_status && <p className="mt-0.5 text-xs text-ink-3">Shipment: {label({}, e.shipment_status)}</p>}
          </div>
        </li>
      ))}
    </ol>
  )
}
