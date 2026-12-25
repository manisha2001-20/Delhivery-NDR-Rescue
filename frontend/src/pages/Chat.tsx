import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, CheckCheck, FlaskConical, MessageSquareText, Search, Send } from 'lucide-react'
import { toast } from 'sonner'
import { api, can } from '@/lib/api'
import type { ConversationDetail, Paged, ShipmentRow, WorkflowPlan } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, PageHeader, Pill, Select, Spinner } from '@/components/ui'
import { OriginPill } from '@/components/data'
import { WorkflowBadge, WritebackBadge } from '@/components/workflow'
import { cn, dateTime, label, LANG_LABEL, NEXT_LABEL, OUTCOME_LABEL, REASON_LABEL } from '@/lib/format'

type Lang = 'en' | 'hinglish' | 'hi' | 'ta'
type Shipment = {
  awb: string; brand: string; status: string; workflow: WorkflowPlan | null
  ndr_events: { ndr_id: string; reason_code: string; courier_remark: string; attempt_no: number; attempted_at: string; origin?: string }[]
}

/** Things customers say. The agent reads them like any other text: a button only types for you. */
const SAY: Record<Lang, { open: string[]; slot: string[]; yes: string; no: string; address: string }> = {
  en: { open: ['I am available tomorrow', 'Please deliver to another address', 'I will pay online', 'I did not place this order', 'Please return the shipment', 'Hmm, maybe', 'STOP'],
    slot: ['morning', 'afternoon', 'evening'], yes: 'Yes, correct', no: 'No', address: 'Flat 12, Lake View Road, near City Park, 560038' },
  hinglish: { open: ['Main kal available hoon', 'Dusre address pe deliver karo', 'Main online pay karunga', 'Maine ye order nahi kiya', 'Shipment wapas kar do', 'Pata nahi', 'Message mat bhejo'],
    slot: ['subah', 'dopahar', 'shaam'], yes: 'Haan, sahi hai', no: 'Nahi', address: 'Flat 12, Lake View Road, near City Park, 560038' },
  hi: { open: ['मैं कल उपलब्ध हूँ', 'कृपया दूसरे पते पर डिलीवर करें', 'मैं ऑनलाइन पेमेंट करूँगा', 'मैंने यह ऑर्डर नहीं किया', 'शिपमेंट वापस कर दीजिए', 'शायद', 'बंद करो'],
    slot: ['सुबह', 'दोपहर', 'शाम'], yes: 'हाँ, सही है', no: 'नहीं', address: 'Flat 12, Lake View Road, near City Park, 560038' },
  ta: { open: ['நான் நாளை இருப்பேன்', 'வேறு முகவரிக்கு டெலிவரி செய்யுங்கள்', 'நான் ஆன்லைனில் பணம் செலுத்துகிறேன்', 'நான் இந்த ஆர்டர் செய்யவில்லை', 'ஷிப்மெண்ட்டை திருப்பி அனுப்புங்கள்', 'தெரியவில்லை', 'நிறுத்துங்கள்'],
    slot: ['காலை', 'மதியம்', 'மாலை'], yes: 'ஆமாம்', no: 'இல்லை', address: 'Flat 12, Lake View Road, near City Park, 560038' },
}
const LANGS = Object.keys(SAY) as Lang[]
const ENDED = ['OPTED_OUT', 'CLOSED']

export default function Chat() {
  const [params, setParams] = useSearchParams()
  const awb = params.get('awb') || ''
  const canAct = can('desk')
  return (
    <>
      <PageHeader title="Customer chat" subtitle="Pick a failed delivery and answer as its customer. The real agent replies and writes to the TMS sandbox." />
      <div role="note" className="mb-4 flex items-start gap-2 rounded-xl border border-warning/40 bg-warning/10 px-4 py-3 text-sm text-[#5c3d00]">
        <FlaskConical className="mt-0.5 size-4 shrink-0" aria-hidden />
        <p><b>Simulation.</b> You play the customer. Nobody is messaged or called, and these chats are counted apart from customer conversations.{!canAct && <> To chat, sign in under <Link to="/settings" className="font-medium underline">Settings</Link>.</>}</p>
      </div>
      <div className="grid items-start gap-4 lg:grid-cols-[260px_minmax(0,1fr)] xl:grid-cols-[270px_minmax(0,1fr)_330px]">
        <Picker awb={awb} onPick={(a) => setParams({ awb: a })} hidden={!!awb} />
        {awb ? <Session key={awb} awb={awb} canAct={canAct} onBack={() => setParams({})} /> : (
          <Card className="xl:col-span-2"><Empty title="Choose a shipment" hint="Every NDR the agent may contact is in the list. Search for an AWB, or filter by reason and language." /></Card>
        )}
      </div>
    </>
  )
}

function Picker({ awb, onPick, hidden }: { awb: string; onPick: (awb: string) => void; hidden: boolean }) {
  const [f, setF] = useState({ search: '', reason: '', language: '' })
  const [page, setPage] = useState(1)
  const q = useQuery({
    queryKey: ['chat-picker', f, page], placeholderData: keepPreviousData,
    queryFn: () => api.get<Paged<ShipmentRow>>('/api/shipments', { ...f, workflow: 'AWAITING_CONTACT', scope: 'operational', sort: 'priority', page, page_size: 8 }),
  })
  const set = (k: keyof typeof f, v: string) => { setF({ ...f, [k]: v }); setPage(1) }
  const pages = q.data ? Math.max(1, Math.ceil(q.data.total / q.data.page_size)) : 1
  return (
    <Card title="1. Choose an NDR" className={cn(hidden && 'hidden lg:block')}>
      <form className="space-y-2 border-b border-line p-3" onSubmit={(e) => { e.preventDefault(); if (f.search.trim() && q.data?.total !== 1) onPick(f.search.trim()); else if (q.data?.items[0]) onPick(q.data.items[0].awb) }}>
        <div className="relative">
          <Search className="pointer-events-none absolute top-2.5 left-3 size-4 text-ink-3" aria-hidden />
          <Input className="pl-9" placeholder="AWB" aria-label="AWB" value={f.search} onChange={(e) => set('search', e.target.value)} />
        </div>
        <div className="space-y-2">
          <Select className="w-full" aria-label="NDR reason" value={f.reason} onChange={(e) => set('reason', e.target.value)}>
            <option value="">Any reason</option>
            {Object.entries(REASON_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </Select>
          <Select className="w-full" aria-label="Preferred language" value={f.language} onChange={(e) => set('language', e.target.value)}>
            <option value="">Any language</option>
            {['en', 'hi', 'ta', 'unknown'].map((k) => <option key={k} value={k}>{label(LANG_LABEL, k)}</option>)}
          </Select>
        </div>
      </form>
      {q.isError ? <ErrorBox error={q.error} /> : !q.data ? <Spinner /> : !q.data.items.length ? <Empty title="No eligible NDR matches" /> : (
        <ul>
          {q.data.items.map((s) => (
            <li key={s.ndr_id} className="border-b border-line">
              <button className={cn('w-full px-3 py-2 text-left hover:bg-canvas', s.awb === awb && 'bg-brand-50')} aria-pressed={s.awb === awb} onClick={() => onPick(s.awb)}>
                <span className="block text-sm font-medium text-brand-700">{s.awb}</span>
                <span className="block text-xs text-ink-2">{s.brand} · {label(REASON_LABEL, s.reason_code)} · {label(LANG_LABEL, s.language)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {q.data && (
        <div className="flex items-center justify-between px-3 py-2 text-xs text-ink-2">
          <span>{q.data.total.toLocaleString('en-IN')} eligible · {page}/{pages}</span>
          <span className="flex gap-1">
            <Button size="sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Previous</Button>
            <Button size="sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Next</Button>
          </span>
        </div>
      )}
    </Card>
  )
}

function Session({ awb, canAct, onBack }: { awb: string; canAct: boolean; onBack: () => void }) {
  const qc = useQueryClient()
  const ship = useQuery({ queryKey: ['chat-shipment', awb], queryFn: () => api.get<Shipment>(`/api/shipments/${encodeURIComponent(awb)}`), retry: false })
  const plan = ship.data?.workflow
  const id = plan?.conversation?.id
  const conv = useQuery({ queryKey: ['chat-conversation', id], enabled: !!id, queryFn: () => api.get<ConversationDetail>(`/api/conversations/${id}`), refetchInterval: 10_000 })
  const refresh = () => Promise.all(['chat-shipment', 'chat-conversation', 'chat-picker', 'workflow-summary'].map((k) => qc.invalidateQueries({ queryKey: [k] })))
  const failed = (e: Error) => { toast.error(e.message); void refresh() }
  const open = useMutation({ mutationFn: () => api.post(`/api/shipments/${encodeURIComponent(awb)}/simulation`), onSuccess: refresh, onError: failed })

  if (ship.isError) return <Card className="xl:col-span-2"><ErrorBox error={ship.error} /></Card>
  if (!ship.data) return <Card className="xl:col-span-2"><Spinner /></Card>
  const ndr = ship.data.ndr_events.at(-1)
  const c = conv.data
  const simulated = plan?.conversation?.scope === 'simulation'
  return (
    <>
      <div className="mx-auto w-full max-w-[520px]">
        <button className="mb-2 text-xs font-medium text-brand-700 underline lg:hidden" onClick={onBack}>Choose another shipment</button>
        <section className="flex h-[calc(100dvh-15rem)] min-h-[540px] flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-md" aria-label="Customer chat">
          <header className="bg-[#075e54] px-4 py-3 text-white">
            <p className="text-sm font-semibold">{ship.data.brand} delivery support</p>
            <p className="text-xs">{awb} · {label(REASON_LABEL, ndr?.reason_code)} · simulation</p>
          </header>
          {id && !simulated ? (
            <div className="grid flex-1 place-items-center p-6"><Empty title="This shipment has a conversation that is not a simulation" hint="It can be read in the inbox. Choose another shipment to simulate." /></div>
          ) : !id ? (
            <div className="chat-bg grid flex-1 place-items-center p-6 text-center">
              <div className="max-w-xs space-y-3 rounded-xl bg-white p-4 text-sm">
                <p>{plan?.simulation?.allowed === false ? plan.simulation.reason : `The courier could not deliver: ${label(REASON_LABEL, ndr?.reason_code).toLowerCase()}. The agent writes first.`}</p>
                <Button variant="primary" disabled={!canAct || !plan?.simulation?.allowed} loading={open.isPending} onClick={() => open.mutate()}><MessageSquareText className="size-3.5" />Open the chat</Button>
              </div>
            </div>
          ) : !c ? <Spinner /> : <Thread c={c} canAct={canAct} onDone={refresh} onError={failed} />}
        </section>
      </div>
      <Pipeline ship={ship.data} c={simulated ? c : undefined} />
    </>
  )
}

function Thread({ c, canAct, onDone, onError }: { c: ConversationDetail; canAct: boolean; onDone: () => Promise<unknown>; onError: (e: Error) => void }) {
  const [text, setText] = useState('')
  const [lang, setLang] = useState<Lang>(LANGS.includes(c.language as Lang) ? (c.language as Lang) : 'en')
  const end = useRef<HTMLDivElement>(null)
  const send = useMutation({ mutationFn: (t: string) => api.post(`/api/conversations/${c.id}/simulate/customer`, { text: t }), onSuccess: async () => { setText(''); await onDone() }, onError })
  const silent = useMutation({ mutationFn: () => api.post(`/api/conversations/${c.id}/simulate/silence`), onSuccess: onDone, onError })
  useEffect(() => { end.current?.scrollIntoView?.({ block: 'nearest' }) }, [c.messages.length, send.isPending])

  const over = ENDED.includes(c.state) || c.shipment.opted_out
  const s = SAY[lang]
  const chips = c.state === 'AWAITING_CONFIRMATION' ? [s.yes, s.no] : c.state === 'COLLECTING_SLOT' ? s.slot : c.state === 'COLLECTING_ADDRESS' ? [s.address] : s.open
  const busy = send.isPending || silent.isPending
  return (
    <>
      <div className="chat-bg min-h-0 flex-1 space-y-2 overflow-y-auto p-3 scroll-thin" role="log" aria-label="Messages" tabIndex={0}>
        {c.messages.map((m) => {
          const mine = m.direction === 'inbound'
          return (
            <div key={m.id} className={cn('flex', mine ? 'justify-end' : 'justify-start')}>
              <div className={cn('max-w-[82%] rounded-lg px-3 py-2 text-sm shadow-sm', mine ? 'bg-[#d9fdd3]' : 'bg-white')}>
                {m.sender === 'human' && <p className="text-xs font-semibold text-[#7a5200]">NDR desk</p>}
                <p className="break-words whitespace-pre-wrap">{m.text}</p>
                <p className="mt-0.5 flex items-center justify-end gap-1 text-[11px] text-ink-2">{dateTime(m.created_at)}{mine && <CheckCheck className="size-3" aria-hidden />}</p>
              </div>
            </div>
          )
        })}
        {send.isPending && <p className="w-fit rounded-lg bg-white px-3 py-2 text-xs text-ink-2" role="status">The agent is answering…</p>}
        <div ref={end} />
      </div>
      <footer className="space-y-2 border-t border-line bg-canvas p-3">
        {over ? <p className="text-sm text-ink-2">{c.state === 'CLOSED' ? 'The chat is closed.' : 'The customer opted out. Nothing more is sent.'}</p> : (
          <>
            {c.mode === 'human' && <p className="text-xs text-ink-2">The desk has taken over. The agent stays silent.</p>}
            <div className="flex gap-1" role="group" aria-label="Language of the examples">
              {LANGS.map((l) => <button key={l} aria-pressed={lang === l} onClick={() => setLang(l)} className={cn('rounded-full px-2.5 py-1 text-xs font-medium', lang === l ? 'bg-[#075e54] text-white' : 'text-ink-2 hover:bg-white')}>{label(LANG_LABEL, l)}</button>)}
            </div>
            <div className="flex flex-wrap gap-1.5" role="group" aria-label="Example answers">
              {chips.map((t) => <button key={t} disabled={!canAct || busy} onClick={() => send.mutate(t)} className="rounded-full border border-line bg-white px-2.5 py-1 text-left text-xs hover:border-brand-500 disabled:text-ink-3">{t}</button>)}
            </div>
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim() && !busy) send.mutate(text.trim()) }}>
              <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Type as the customer" aria-label="Message as the customer" disabled={!canAct} maxLength={2000} />
              <Button type="submit" variant="primary" disabled={!canAct || busy || !text.trim()} aria-label="Send"><Send className="size-4" /></Button>
            </form>
            {c.mode === 'ai' && !['RESOLVED', 'RTO_CONFIRMED'].includes(c.state) && <button disabled={!canAct || busy} onClick={() => silent.mutate()} className="text-xs font-medium text-brand-700 underline disabled:text-ink-3">The customer stays silent (skip the waiting time)</button>}
          </>
        )}
      </footer>
    </>
  )
}

function Step({ n, title, done, children }: { n: number; title: string; done: boolean; children: ReactNode }) {
  return (
    <li className="flex gap-3 px-4 py-3">
      <span className={cn('mt-0.5 grid size-5 shrink-0 place-items-center rounded-full text-[11px] font-semibold', done ? 'bg-brand-700 text-white' : 'border border-line bg-white text-ink-2')}>{done ? <Check className="size-3" aria-label="done" /> : n}</span>
      <div className="min-w-0 flex-1 text-sm"><p className="font-medium">{title}</p><div className="mt-0.5 space-y-1 text-xs text-ink-2">{children}</div></div>
    </li>
  )
}

/** The same path as in production, step by step, from what is stored. */
function Pipeline({ ship, c }: { ship: Shipment; c?: ConversationDetail }) {
  const ndr = ship.ndr_events.at(-1)
  const asked = c?.messages.filter((m) => m.direction === 'inbound').at(-1)
  const d = asked?.decision
  const pending = c?.pending_action
  const write = c?.actions?.at(-1)
  return (
    <Card title="2. What happens behind it" className="lg:col-start-2 xl:col-start-auto">
      <ol className="divide-y divide-line" aria-label="Workflow steps">
        <Step n={1} title="NDR event from the TMS" done>
          <p>{ndr?.ndr_id} · {label(REASON_LABEL, ndr?.reason_code)} · attempt {ndr?.attempt_no}</p>
          <p>{dateTime(ndr?.attempted_at)} · “{ndr?.courier_remark}”</p>
          <OriginPill origin={ndr?.origin} />
        </Step>
        <Step n={2} title="Agent" done={!!c}>
          {!c ? <p>Not started. {ship.workflow?.eligible ? 'Eligible.' : ship.workflow?.blocked_reason}</p> : !d ? <p>{c.messages.length ? `Sent the first message in ${label(LANG_LABEL, c.language)}.` : 'Sent nothing.'}</p> : (
            <><p>Understood “{label({}, d.intent)}” in {label(LANG_LABEL, d.language)}.</p><p>{d.reason}</p></>
          )}
        </Step>
        <Step n={3} title="Customer's decision" done={!!write || ENDED.includes(c?.state ?? '')}>
          <p>{pending ? `Proposed: ${label(OUTCOME_LABEL, pending.type)}${pending.date ? `, ${pending.date} ${pending.slot}` : ''}. Waits for a clear yes; nothing is written yet.`
            : write ? `${write.type === 'opt_out' ? 'Said stop' : 'Agreed'}: ${label(OUTCOME_LABEL, write.type)}.` : c?.state === 'HUMAN_HANDOFF' ? 'None. The desk takes over.' : 'None yet.'}</p>
        </Step>
        <Step n={4} title="TMS write-back" done={write?.status === 'succeeded'}>
          {!write ? <p>None. Nothing is written before the customer agrees.</p> : (
            <><p><WritebackBadge write={write} /></p><p>HTTP {write.http_status ?? '—'} · {write.attempts} {write.attempts === 1 ? 'try' : 'tries'}. {write.status === 'succeeded' ? `The TMS shows the change${ship.status === 'NDR' ? '' : `: ${label({}, ship.status).toLowerCase()}`}.` : write.error}</p></>
          )}
        </Step>
        <Step n={5} title="Operations console" done={!!c}>
          <p className="flex flex-wrap gap-1"><WorkflowBadge status={ship.workflow?.status} /></p>
          <p>Next: {label(NEXT_LABEL, ship.workflow?.next_action)}</p>
          <p className="flex flex-wrap gap-x-3">
            <Link className="inline-flex items-center gap-1 text-brand-700 underline" to={`/shipments/${ship.awb}`}>Shipment<ArrowRight className="size-3" aria-hidden /></Link>
            {c && <Link className="inline-flex items-center gap-1 text-brand-700 underline" to={`/conversations/${c.id}?scope=simulation`}>Desk view<ArrowRight className="size-3" aria-hidden /></Link>}
          </p>
        </Step>
      </ol>
      <p className="border-t border-line px-4 py-2.5 text-xs text-ink-2"><Pill className="mr-1 border-line bg-canvas text-ink-2">Off</Pill>WhatsApp and phone calls</p>
    </Card>
  )
}
