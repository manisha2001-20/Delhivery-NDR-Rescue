import { useEffect, useRef, useState, type ReactNode } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { keepPreviousData, useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { AlertCircle, AlertTriangle, ArrowLeft, Bot, BrainCircuit, Check, CheckCheck, ChevronLeft, ChevronRight, Clock, Hand, Lock, MessageCircle, PhoneCall, Play, Search, Send, UserRound, Wrench } from 'lucide-react'
import { toast } from 'sonner'
import { api, can } from '@/lib/api'
import type { AppConfig, ChatMessage, ConversationDetail, ConversationSummary, Paged, VoiceCallRow, Scope } from '@/types'
import { Button, Card, Empty, ErrorBox, Input, ModeBadge, OutcomeBadge, Pill, Select, Spinner, StateBadge } from '@/components/ui'
import { Timeline } from '@/components/Timeline'
import { WritebackBadge } from '@/components/workflow'
import { useDataSummary } from '@/lib/data'
import { cn, dateTime, label, LANG_LABEL, REASON_LABEL, SCOPE_LABEL, SOURCE_LABEL, STATE_LABEL, timeAgo } from '@/lib/format'

export default function Conversations() {
  const { id } = useParams()
  const [params, setParams] = useSearchParams()
  const nav = useNavigate()
  const [search, setSearch] = useState('')
  const group = params.get('group') || (params.get('attention') === '1' ? 'escalated' : '')
  const state = params.get('state') || ''
  const channel = params.get('channel') || ''
  const scope = (params.get('scope') || 'operational') as Scope
  const kinds = useDataSummary().data?.conversations
  // set by the Overview tiles, so the inbox shows the conversations that were counted there
  const passed = { brand: params.get('brand') || '', language: params.get('language') || '', days: params.get('days') || '' }
  const view = JSON.stringify([group, state, channel, scope, passed, search])
  const [paging, setPaging] = useState({ view, page: 1 })
  const page = paging.view === view ? paging.page : 1  // another filter starts at the first page
  const list = useQuery({
    queryKey: ['conversations', view, page],
    queryFn: () => api.get<Paged<ConversationSummary>>('/api/conversations', { group, state, channel, scope, ...passed, search, page, page_size: 50 }),
    refetchInterval: 10_000,
    placeholderData: keepPreviousData,
  })
  const pages = list.data ? Math.max(1, Math.ceil(list.data.total / list.data.page_size)) : 1
  const setParam = (k: string, v: string) => {
    const p = new URLSearchParams(params)
    p.delete('attention')
    if (v) p.set(k, v)
    else p.delete(k)
    setParams(p)
  }

  return (
    <div className="grid h-[calc(100dvh-6.5rem)] min-h-[520px] gap-4 lg:grid-cols-[320px_minmax(0,1fr)] md:h-[calc(100dvh-7rem)]">
      <Card className={cn('min-h-0 min-w-0 flex-col', id ? 'hidden lg:flex' : 'flex')}>
        <div className="space-y-2 border-b border-line p-3">
          <div className="flex items-center justify-between">
            <h1 className="text-sm font-semibold">Conversations</h1>
            <span className="text-xs text-ink-3">{list.data?.total ?? '…'}</span>
          </div>
          <div className="relative">
            <Search className="absolute top-2.5 left-3 size-4 text-ink-3" />
            <Input className="pl-9" placeholder="AWB" value={search} onChange={(e) => setSearch(e.target.value)} aria-label="Search by AWB" />
          </div>
          <div className="flex rounded-lg border border-line p-0.5 text-xs" role="group" aria-label="Kind of conversation">
            {(['operational', 'simulation', 'evaluation', 'demo'] as const).filter((k) => k !== 'demo' || kinds?.demo || scope === 'demo').map((k) => (
              <button key={k} aria-pressed={scope === k} onClick={() => setParam('scope', k === 'operational' ? '' : k)}
                className={cn('min-w-0 flex-auto rounded-md px-1.5 py-1.5 font-medium whitespace-nowrap', scope === k ? 'bg-brand-700 text-white' : 'text-ink-2 hover:bg-canvas hover:text-ink')}>{k === 'simulation' ? 'Demo' : k === 'demo' ? 'Prepared' : SCOPE_LABEL[k]}{kinds && ` ${(kinds[k] ?? 0).toLocaleString('en-IN')}`}</button>
            ))}
          </div>
          {scope === 'simulation' && <p className="text-xs text-ink-2" role="note">Simulated customers. Nobody was messaged.</p>}
          <div className="grid grid-cols-4 rounded-lg bg-canvas p-0.5 text-xs" role="tablist" aria-label="Status">
            {[['', 'All'], ['pending', 'Pending'], ['escalated', 'Escalated'], ['resolved', 'Resolved']].map(([k, l]) => (
              <button key={k} role="tab" aria-selected={group === k} onClick={() => setParam('group', k)}
                className={cn('rounded-md px-1 py-1.5 font-medium', group === k ? 'bg-white text-ink shadow-sm' : 'text-ink-2 hover:text-ink')}>{l}</button>
            ))}
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Select className="h-8 w-full text-xs" value={channel} onChange={(e) => setParam('channel', e.target.value)} aria-label="Channel">
              <option value="">Any channel</option>
              <option value="web">Web chat</option>
              <option value="whatsapp">WhatsApp</option>
            </Select>
            <Select className="h-8 w-full text-xs" value={state} onChange={(e) => setParam('state', e.target.value)} aria-label="State">
              <option value="">Any state</option>
              {['WAITING_FOR_CUSTOMER', 'COLLECTING_SLOT', 'COLLECTING_ADDRESS', 'VALIDATING_PINCODE', 'AWAITING_CONFIRMATION', 'RESOLVED', 'RTO_CONFIRMED', 'HUMAN_HANDOFF', 'OPTED_OUT', 'CLOSED'].map((s) => <option key={s} value={s}>{label({}, s)}</option>)}
            </Select>
          </div>
          {Object.values(passed).some(Boolean) && (
            <button className="text-xs font-medium text-brand-700 hover:underline" onClick={() => { const p = new URLSearchParams(params); for (const k of ['brand', 'language', 'days']) p.delete(k); setParams(p) }}>
              Also filtered by {[passed.brand, passed.language && label(LANG_LABEL, passed.language), passed.days && `last ${passed.days} days`].filter(Boolean).join(', ')}: clear
            </button>
          )}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto scroll-thin" tabIndex={0} role="region" aria-label="Conversation list">
          {list.isError ? <ErrorBox error={list.error} /> : !list.data ? <Spinner /> : !list.data.items.length ? (
            scope === 'operational' && !!kinds && !kinds.operational ? (
              <>
              <Empty title="No customer has been contacted yet" hint={`NDRs are imported without messaging anyone.${kinds.evaluation ? ` The ${kinds.evaluation.toLocaleString('en-IN')} test conversations are under Evaluation.` : kinds.simulation ? '' : ' Start a conversation from a shipment.'}`} />
              {!!kinds.simulation && <div className="px-4 pb-6 text-center"><Button size="sm" variant="primary" onClick={() => setParam('scope', 'simulation')}>Show the {kinds.simulation.toLocaleString('en-IN')} simulated demo conversations</Button></div>}
              </>
            ) : <Empty title="No conversations" hint="Start one from a shipment, or create a sandbox NDR in Settings." />
          ) : (
            <ul>
              {list.data.items.map((c) => (
                <li key={c.id}>
                  <button onClick={() => nav(`/conversations/${c.id}${params.toString() ? '?' + params : ''}`)}
                    className={cn('w-full border-b border-line px-3 py-2.5 text-left hover:bg-canvas', c.id === id && 'bg-brand-50 hover:bg-brand-50')}>
                    <div className="flex items-center justify-between gap-2">
                      <span className="truncate text-sm font-medium">{c.customer || c.awb}</span>
                      <span className="shrink-0 text-[11px] text-ink-3">{timeAgo(c.updated_at)}</span>
                    </div>
                    <div className="truncate text-xs text-ink-3">{c.awb} · {c.brand} · {label(LANG_LABEL, c.language)}</div>
                    <div className="mt-1 truncate text-xs text-ink-2">{c.last_message_from === 'customer' ? '' : c.last_message_from === 'human' ? 'Desk: ' : 'AI: '}{c.last_message}</div>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      <StateBadge state={c.state} />
                      {c.mode === 'human' && <ModeBadge mode="human" />}
                      {c.channel === 'whatsapp' && <Pill className="border-[#25d366]/40 bg-[#25d366]/10 text-[#0b6b35]"><MessageCircle className="size-3" />WhatsApp</Pill>}
                      {!['live', 'whatsapp'].includes(c.source) && <Pill className="border-line bg-canvas text-ink-2">{label(SOURCE_LABEL, c.source)}</Pill>}
                    </div>
                    {c.status_group === 'escalated' && <div className="mt-1 flex items-center gap-1 text-[11px] text-[#7a5200]"><AlertTriangle className="size-3" aria-hidden />{c.handoff_reason ? label({}, c.handoff_reason) : 'Desk takeover'}</div>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {pages > 1 && (
          <div className="flex items-center justify-between border-t border-line px-3 py-2 text-xs text-ink-2">
            <span>Page {page} of {pages}</span>
            <div className="flex gap-1">
              <Button size="sm" disabled={page <= 1} onClick={() => setPaging({ view, page: page - 1 })} aria-label="Previous page"><ChevronLeft className="size-3.5" /></Button>
              <Button size="sm" disabled={page >= pages} onClick={() => setPaging({ view, page: page + 1 })} aria-label="Next page"><ChevronRight className="size-3.5" /></Button>
            </div>
          </div>
        )}
      </Card>
      {id ? <Thread id={id} params={params} /> : (
        <Card className="hidden place-items-center lg:grid"><Empty title="Select a conversation" hint="The AI handles conversations on its own; take over any time to reply as the NDR desk." /></Card>
      )}
    </div>
  )
}

function Thread({ id, params }: { id: string; params: URLSearchParams }) {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['conversation', id], queryFn: () => api.get<ConversationDetail>(`/api/conversations/${id}`), refetchInterval: 6_000 })
  const [text, setText] = useState('')
  const [asCustomer, setAsCustomer] = useState('')
  const [tab, setTab] = useState<'details' | 'timeline'>('details')
  const end = useRef<HTMLDivElement>(null)
  useEffect(() => { end.current?.scrollIntoView({ block: 'end' }) }, [q.data?.messages.length])

  const refresh = () => { qc.invalidateQueries({ queryKey: ['conversation', id] }); qc.invalidateQueries({ queryKey: ['conversations'] }) }
  const m = (fn: () => Promise<unknown>, ok?: string) => ({
    mutationFn: fn,
    onSuccess: () => { if (ok) toast.success(ok); refresh() },
    onError: (e: Error) => toast.error(e.message),
  })
  const takeover = useMutation(m(() => api.post(`/api/conversations/${id}/takeover`), 'You now own this conversation; the AI is paused'))
  const resume = useMutation(m(() => api.post(`/api/conversations/${id}/resume`), 'Handed back to the AI'))
  const send = useMutation({ ...m(() => api.post(`/api/conversations/${id}/operator-message`, { text })), onSuccess: () => { setText(''); refresh() } })
  const simulate = useMutation({ ...m(() => api.post(`/api/conversations/${id}/simulate/customer`, { text: asCustomer })), onSuccess: () => { setAsCustomer(''); refresh() } })
  const silence = useMutation(m(() => api.post(`/api/conversations/${id}/simulate/silence`), 'Silence tick processed'))

  if (q.isError) return <Card><ErrorBox error={q.error} /></Card>
  if (!q.data) return <Card><Spinner /></Card>
  const c = q.data
  const human = c.mode === 'human'
  const colleague = human && c.owner && !c.owner_is_you ? c.owner : null  // the server checks the same
  const canAct = can('desk') && c.source !== 'demo' && (!colleague || can('supervise'))  // demo records are recordings
  // back to the list this conversation is in, with the filters it was opened with
  const list = new URLSearchParams(params)
  const own = ['live', 'whatsapp'].includes(c.source) ? '' : c.source === 'demo' ? 'demo' : c.source === 'simulator' ? 'simulation' : 'evaluation'
  if (own && !list.has('scope')) list.set('scope', own)
  const back = `/conversations${list.size ? `?${list}` : ''}`
  const silenced = c.shipment.opted_out || c.state === 'OPTED_OUT'

  return (
    <div className="grid min-h-0 min-w-0 gap-4 overflow-y-auto xl:grid-cols-[minmax(0,1fr)_340px] xl:overflow-visible">
      <Card className="flex min-h-[70dvh] min-w-0 flex-col overflow-hidden xl:min-h-0">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <div className="flex min-w-0 items-center gap-2">
            <Link to={back} className="rounded-md p-1 text-ink-2 hover:bg-canvas lg:hidden" aria-label="Back to conversations"><ArrowLeft className="size-4" /></Link>
            <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="font-semibold">{c.shipment.customer}</span>
              {!c.pii_revealed && <Pill className="border-line bg-canvas text-ink-3"><Lock className="size-3" />masked</Pill>}
              {c.channel === 'whatsapp' && <Pill className="border-[#25d366]/40 bg-[#25d366]/10 text-[#0b6b35]"><MessageCircle className="size-3" />WhatsApp</Pill>}
            </div>
            <div className="text-xs text-ink-3"><Link className="hover:underline" to={`/shipments/${c.shipment.awb}`}>{c.shipment.awb}</Link> · {c.shipment.brand} · {label(REASON_LABEL, c.shipment.reason_code)}</div>
          </div>
          </div>
          <div className="flex items-center gap-2">
            <StateBadge state={c.state} />
            {c.state !== 'HUMAN_HANDOFF' && <ModeBadge mode={c.mode} />}
            {colleague && can('supervise') && <Button size="sm" onClick={() => takeover.mutate()} loading={takeover.isPending} disabled={!canAct || silenced}><Hand className="size-3.5" />Take over from {colleague}</Button>}
            {human ? (
              <Button size="sm" onClick={() => resume.mutate()} loading={resume.isPending} disabled={!canAct || silenced}><Bot className="size-3.5" />Hand back to AI</Button>
            ) : (
              <Button size="sm" variant="primary" onClick={() => takeover.mutate()} loading={takeover.isPending} disabled={!canAct || silenced}><Hand className="size-3.5" />Take over</Button>
            )}
          </div>
        </header>
        {c.source === 'simulator' && <p className="border-b border-line bg-canvas px-4 py-2 text-xs text-ink-2" role="note"><span className="font-semibold">Demo, simulated:</span> a script or one of us answered as the customer. No customer was contacted. <Link className="text-brand-700 underline" to={`/chat?awb=${c.shipment.awb}`}>Open the customer chat</Link></p>}
        {c.source === 'demo' && <p className="border-b border-line bg-canvas px-4 py-2 text-xs text-ink-2" role="note"><span className="font-semibold">Demo record:</span> a prepared conversation, answered by the real agent against a simulated TMS. No customer was contacted.</p>}
        {c.status_group === 'escalated' && (
          <div className="flex items-start gap-2 border-b border-warning/40 bg-warning/10 px-4 py-2 text-xs text-[#7a5200]" role="status">
            <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            <span><span className="font-semibold">Escalated to the NDR desk:</span> {c.handoff_reason ? label({}, c.handoff_reason) : 'taken over by the desk'}. {colleague ? `${colleague} answers this customer; the AI is paused. ${can('supervise') ? 'You can take it over or hand it back.' : 'A supervisor can change that.'}` : human ? 'The AI is paused until you hand it back.' : 'Take over to reply and act.'}</span>
          </div>
        )}
        <div className="chat-bg min-h-0 flex-1 overflow-y-auto px-4 py-4 scroll-thin" tabIndex={0} role="region" aria-label="Messages">
          <div className="mx-auto max-w-2xl space-y-2">
            {c.messages.map((msg) => <Bubble key={msg.id} m={msg} />)}
            {silenced && <p className="py-2 text-center text-xs text-ink-2"><span className="rounded-md bg-white/80 px-2 py-1">Customer opted out. No further messages will be sent.</span></p>}
            <div ref={end} />
          </div>
        </div>
        <footer className="space-y-2 border-t border-line bg-white p-3">
          {human ? (
            <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); if (text.trim()) send.mutate() }}>
              <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Reply as the NDR desk. Promises of refunds or discounts are blocked." disabled={!canAct} aria-label="Desk reply" />
              <Button variant="primary" type="submit" loading={send.isPending} disabled={!canAct || !text.trim()}><Send className="size-3.5" />Send</Button>
            </form>
          ) : (
            <p className="text-xs text-ink-3">{canAct ? 'The AI is handling this conversation. Take over to reply yourself.' : 'Read-only. Enter the ops token or your account in Settings to take over or act.'}</p>
          )}
          {canAct && !silenced && (
            <details className="rounded-lg border border-dashed border-line px-3 py-2 text-xs text-ink-2">
              <summary className="cursor-pointer select-none font-medium">Simulator: reply as the customer</summary>
              <p className="mt-1 text-ink-3">There is no WhatsApp number connected in this demo. Messages typed here go through the same agent and TMS write-back path as the evaluation API.</p>
              <form className="mt-2 flex gap-2" onSubmit={(e) => { e.preventDefault(); if (asCustomer.trim()) simulate.mutate() }}>
                <Input value={asCustomer} onChange={(e) => setAsCustomer(e.target.value)} placeholder="e.g. kal shaam ko bhej do" aria-label="Customer message" />
                <Button type="submit" loading={simulate.isPending} disabled={!asCustomer.trim()}><Play className="size-3.5" />Send</Button>
                <Button type="button" onClick={() => silence.mutate()} loading={silence.isPending} title="Simulate the customer staying silent"><Clock className="size-3.5" />No reply</Button>
              </form>
            </details>
          )}
        </footer>
      </Card>
      <Card className="flex min-h-0 flex-col">
        <div className="flex border-b border-line text-sm" role="tablist">
          {(['details', 'timeline'] as const).map((t) => (
            <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={cn('flex-1 py-2.5 capitalize', tab === t ? 'border-b-2 border-brand-700 font-medium text-brand-700' : 'text-ink-2')}>{t}</button>
          ))}
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto scroll-thin" tabIndex={0} role="tabpanel" aria-label={tab === 'details' ? 'Details' : 'Timeline'}>
          {tab === 'timeline' ? <Timeline items={c.timeline} /> : <Details c={c} canAct={canAct} onDone={refresh} />}
        </div>
      </Card>
    </div>
  )
}

function Bubble({ m }: { m: ChatMessage }) {
  const out = m.direction === 'outbound'
  return (
    <div className={cn('flex', out ? 'justify-end' : 'justify-start')}>
      <div className={cn('max-w-[78%] rounded-lg px-3 py-1.5 text-sm shadow-[0_1px_0.5px_rgba(0,0,0,.13)]', out ? (m.sender === 'human' ? 'bg-[#fff4d6]' : 'bg-[#d9fdd3]') : 'bg-white')}>
        {out && <div className="mb-0.5 flex items-center gap-1 text-[10px] font-medium text-ink-3">{m.sender === 'human' ? <><UserRound className="size-3" />NDR desk</> : m.sender === 'system' ? <><Wrench className="size-3" />System</> : <><Bot className="size-3" />AI agent</>}</div>}
        <p className="whitespace-pre-wrap break-words">{m.text}</p>
        <div className="mt-0.5 flex items-center justify-end gap-1.5 text-[10px] text-ink-3">
          {!out && m.intent && <span className="rounded bg-canvas px-1 font-mono">{m.intent}</span>}
          {dateTime(m.created_at)}
          {out && <Ticks status={m.delivery_status} error={m.delivery_error} />}
        </div>
        {!out && m.decision && <Decision d={m.decision} />}
      </div>
    </div>
  )
}

function Details({ c, canAct, onDone }: { c: ConversationDetail; canAct: boolean; onDone: () => void }) {
  const [action, setAction] = useState('reattempt')
  const [date, setDate] = useState('')
  const [slot, setSlot] = useState('morning')
  const [addr, setAddr] = useState({ line1: '', landmark: '', city: c.shipment.city || '', pincode: '' })
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const callNow = useMutation({
    mutationFn: () => api.post<{ status: string; error: string | null; placed: boolean }>(`/api/conversations/${c.id}/voice-call`),
    onSuccess: (r) => {
      if (r.placed) toast.success(`Call ${r.status}`)
      else if (r.status === 'simulated') toast.info('Simulated: call recorded, nothing was dialled')
      else toast.error(`Not called: ${r.error ?? r.status}`)
      onDone()
    },
    onError: (e) => toast.error(e.message),
  })
  const voiceOn = !!cfg.data?.voice_provider && cfg.data.voice_provider !== 'none'
  const act = useMutation({
    mutationFn: () => {
      const payload = action === 'reattempt' ? { date, slot } : action === 'address_update' ? addr : {}
      return api.post(`/api/conversations/${c.id}/actions`, { action, payload })
    },
    onSuccess: () => { toast.success('Written to the TMS'); onDone() },
    onError: (e) => toast.error(e.message),
  })
  const s = c.shipment
  return (
    <div className="space-y-4 p-4 text-sm">
      <dl className="grid grid-cols-[100px_minmax(0,1fr)] gap-x-3 gap-y-1.5 [&_dd]:break-words">
        <dt className="text-ink-3">AWB</dt><dd>{s.awb}</dd>
        {s.ndr_id && <><dt className="text-ink-3">NDR event</dt><dd>{s.ndr_id}{s.attempt_no ? ` · attempt ${s.attempt_no}` : ''}</dd></>}
        <dt className="text-ink-3">NDR reason</dt><dd>{label(REASON_LABEL, s.reason_code)} · {dateTime(s.attempted_at)}</dd>
        <dt className="text-ink-3">Status</dt><dd>{label(STATE_LABEL, c.state)}</dd>
        <dt className="text-ink-3">Outcome</dt><dd><OutcomeBadge outcome={c.outcome} /></dd>
        <dt className="text-ink-3">Language</dt><dd>{label(LANG_LABEL, c.language)}</dd>
        <dt className="text-ink-3">TMS status</dt><dd>{label({}, s.status)}</dd>
        <dt className="text-ink-3">Next attempt</dt><dd>{s.next_attempt ? `${s.next_attempt.date} · ${s.next_attempt.slot}` : '—'}</dd>
        <dt className="text-ink-3">Payment</dt><dd>{s.payment_mode}{s.payment_mode === 'COD' && ` · ₹${s.cod_amount}`}</dd>
        <dt className="text-ink-3">Items</dt><dd>{s.items?.map((i) => i.name).join(', ') || '—'}</dd>
        <dt className="text-ink-3">Courier said</dt><dd className="text-ink-2">{s.courier_remark}</dd>
        <dt className="text-ink-3">Reminders</dt><dd>{c.reminders_sent}</dd>
        {c.handoff_reason && <><dt className="text-ink-3">Last hand-off</dt><dd>{label({}, c.handoff_reason)}</dd></>}
        {c.pending_action && <><dt className="text-ink-3">Awaiting yes</dt><dd>{describePending(c.pending_action)}</dd></>}
        <dt className="text-ink-3">Channel</dt><dd>{c.channel === 'whatsapp' ? 'WhatsApp Business' : 'Web chat / simulator'}</dd>
        <dt className="text-ink-3">Source</dt><dd>{label(SOURCE_LABEL, c.source)}</dd>
        <dt className="text-ink-3">Started</dt><dd>{dateTime(c.created_at)}</dd>
      </dl>
      {c.actions && (
        <section className="rounded-lg border border-line p-3" aria-label="TMS write-back">
          <h4 className="mb-2 text-xs font-semibold">TMS write-back</h4>
          {!c.actions.length ? <p className="text-xs text-ink-2">None. This conversation wrote nothing to the TMS.</p> : (
            <ul className="space-y-2 text-xs">
              {c.actions.map((a) => (
                <li key={a.id}><WritebackBadge write={a} />
                  <div className="mt-1 text-ink-2">{[a.http_status && `HTTP ${a.http_status}`, `${a.attempts} ${a.attempts === 1 ? 'try' : 'tries'}`, dateTime(a.completed_at ?? a.created_at)].filter(Boolean).join(' · ')}</div>
                  {a.error && <div className="mt-0.5 text-[#9b1c1d]">{a.error}</div>}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {canAct && voiceOn && !c.shipment.opted_out && (
        <Button size="sm" className="w-full" onClick={() => callNow.mutate()} loading={callNow.isPending}>
          <PhoneCall className="size-3.5" />{cfg.data?.voice_provider === 'simulated' ? 'Call now (simulated)' : 'Call now'}
        </Button>
      )}
      {!!c.voice_calls?.length && <VoiceCalls calls={c.voice_calls} />}
      {canAct && c.mode === 'human' && !s.opted_out && (
        <form className="space-y-2 rounded-lg border border-line p-3" onSubmit={(e) => { e.preventDefault(); act.mutate() }}>
          <div className="text-xs font-semibold">Desk action (validated, idempotent)</div>
          <Select className="w-full" value={action} onChange={(e) => setAction(e.target.value)} aria-label="Action">
            <option value="reattempt">Schedule re-attempt</option>
            <option value="address_update">Update address</option>
            <option value="prepaid">Convert to prepaid</option>
            <option value="rto" disabled={!can('supervise')}>Confirm RTO{can('supervise') ? '' : ' (supervisor)'}</option>
          </Select>
          {action === 'reattempt' && (
            <div className="flex gap-2">
              <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} required aria-label="Date" />
              <Select value={slot} onChange={(e) => setSlot(e.target.value)} aria-label="Slot">
                {['morning', 'afternoon', 'evening'].map((x) => <option key={x}>{x}</option>)}
              </Select>
            </div>
          )}
          {action === 'address_update' && (
            <div className="space-y-2">
              <Input placeholder="House / flat, street" value={addr.line1} onChange={(e) => setAddr({ ...addr, line1: e.target.value })} required aria-label="Address line" />
              <Input placeholder="Landmark" value={addr.landmark} onChange={(e) => setAddr({ ...addr, landmark: e.target.value })} aria-label="Landmark" />
              <div className="flex gap-2">
                <Input placeholder="City" value={addr.city} onChange={(e) => setAddr({ ...addr, city: e.target.value })} required aria-label="City" />
                <Input placeholder="Pincode" inputMode="numeric" pattern="\d{6}" value={addr.pincode} onChange={(e) => setAddr({ ...addr, pincode: e.target.value })} required aria-label="Pincode" />
              </div>
            </div>
          )}
          {action === 'rto' && <p className="text-xs text-ink-3">Only after the customer has confirmed they do not want the order.</p>}
          <Button variant="primary" className="w-full" type="submit" loading={act.isPending}>Write to TMS</Button>
        </form>
      )}
    </div>
  )
}

function Decision({ d }: { d: NonNullable<ChatMessage['decision']> }) {
  const ex = Object.entries(d.extracted_information || {})
  return (
    <details className="mt-1.5 border-t border-line pt-1 text-[11px] text-ink-2">
      <summary className="flex min-w-0 cursor-pointer list-none items-center gap-1 select-none">
        <BrainCircuit className="size-3 text-brand-700" aria-hidden />
        <span className="font-medium whitespace-nowrap text-brand-700">AI decision</span>
        <span className="truncate">· {d.action.replace(/_/g, ' ')} · {d.action_status.replace(/_/g, ' ')}</span>
      </summary>
      <dl className="mt-1 grid grid-cols-[auto_1fr] gap-x-2 gap-y-0.5">
        <dt className="text-ink-3">Intent</dt><dd className="font-mono">{d.intent ?? '—'}{d.confidence != null && ` (${Math.round(d.confidence * 100)}%)`}</dd>
        <dt className="text-ink-3">Read by</dt><dd>{d.understood_by === 'llm' ? 'LLM fallback (redacted text)' : 'rule parser'}</dd>
        <dt className="text-ink-3">Confirm first</dt><dd>{d.requires_confirmation ? 'yes' : 'no'}</dd>
        <dt className="text-ink-3">Next state</dt><dd>{label(STATE_LABEL, d.next_state)}</dd>
        {ex.length > 0 && <><dt className="text-ink-3">Extracted</dt><dd className="break-words">{ex.map(([k, v]) => `${k.replace(/_/g, ' ')}: ${v}`).join(' · ')}</dd></>}
        {d.reason && <><dt className="text-ink-3">Why</dt><dd className="break-words">{d.reason}</dd></>}
      </dl>
    </details>
  )
}

function describePending(p: Record<string, string>) {
  switch (p.type) {
    case 'reattempt': return `Re-attempt on ${p.date}, ${p.slot}`
    case 'address_update': return `New address: ${[p.line1, p.landmark && `near ${p.landmark}`, p.city, p.pincode].filter(Boolean).join(', ')}`
    case 'prepaid': return 'Switch to online payment'
    case 'rto': return 'Return to origin'
    default: return label({}, p.type)
  }
}

/** WhatsApp-style delivery ticks, from real delivery receipts only. Web chat shows a single "stored" tick. */
function Ticks({ status, error }: { status?: string | null; error?: string | null }) {
  if (!status) return <Check className="size-3" aria-label="stored" />
  const map: Record<string, { el: ReactNode; text: string }> = {
    queued: { el: <Clock className="size-3" />, text: 'queued for WhatsApp' },
    accepted: { el: <Check className="size-3" />, text: 'accepted by WhatsApp' },
    sent: { el: <Check className="size-3" />, text: 'sent' },
    delivered: { el: <CheckCheck className="size-3" />, text: 'delivered' },
    read: { el: <CheckCheck className="size-3 text-[#53bdeb]" />, text: 'read' },
    failed: { el: <AlertCircle className="size-3 text-critical" />, text: 'failed' },
    not_sent: { el: <AlertCircle className="size-3 text-[#b07800]" />, text: 'not sent' },
  }
  const t = map[status] || map.sent
  return <span className="inline-flex" title={error ? `${t.text}: ${error}` : t.text} aria-label={error ? `${t.text}: ${error}` : t.text}>{t.el}</span>
}

function VoiceCalls({ calls }: { calls: VoiceCallRow[] }) {
  return (
    <section className="rounded-lg border border-line p-3">
      <h4 className="mb-2 flex items-center gap-1.5 text-xs font-semibold"><PhoneCall className="size-3.5" aria-hidden />Voice calls</h4>
      <ul className="space-y-2 text-xs">
        {calls.map((v) => (
          <li key={v.id} className="rounded-md bg-canvas p-2">
            <div className="flex items-center justify-between gap-2">
              <span className="font-medium">Attempt {v.attempt} · {v.provider === 'simulated' ? 'Simulated' : v.provider}</span>
              <Pill className={cn(v.status === 'simulated' ? 'border-line bg-white text-ink-2' : v.status === 'completed' ? 'border-good/30 bg-good/10 text-[#006c10]' : v.status === 'blocked' || v.status === 'failed' ? 'border-warning/40 bg-warning/10 text-[#7a5200]' : 'border-brand-100 bg-brand-50 text-brand-700')}>
                {v.status === 'simulated' ? 'not placed (simulation)' : label({}, v.status)}
              </Pill>
            </div>
            {v.error && <div className="mt-1 text-ink-2">{v.error}</div>}
            {v.digits && <div className="mt-1 text-ink-2">Customer pressed {v.digits}</div>}
            <details className="mt-1 text-ink-3"><summary className="cursor-pointer">Script ({label(LANG_LABEL, v.language)})</summary><p className="mt-1 text-ink-2">{v.script}</p></details>
            <div className="mt-1 text-ink-3">{dateTime(v.created_at)}</div>
          </li>
        ))}
      </ul>
    </section>
  )
}
