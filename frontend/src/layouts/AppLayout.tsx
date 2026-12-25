import { useEffect, useState } from 'react'
import { NavLink, Outlet, useLocation, useNavigate } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Activity, BarChart3, Bot, Building2, LayoutDashboard, Lock, Menu, MessageCircle, MessagesSquare, Package, ScrollText, Search, Settings, ShieldCheck, Users, X } from 'lucide-react'
import { api, can, opsToken, session } from '@/lib/api'
import { useSession } from '@/lib/session'
import type { AppConfig } from '@/types'
import { SignIn } from '@/components/signin'
import { Card } from '@/components/ui'
import { cn } from '@/lib/format'
import { ErrorBoundary } from '@/components/ErrorBoundary'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/shipments', label: 'NDR Shipments', icon: Package },
  { to: '/conversations', label: 'Conversations', icon: MessagesSquare },
  { to: '/chat', label: 'Customer Chat', icon: MessageCircle },
  { to: '/agent', label: 'AI Agent', icon: Bot },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/brands', label: 'Brand Settings', icon: Building2 },
  { to: '/logs', label: 'System Logs', icon: ScrollText },
  { to: '/team', label: 'Team & Audit', icon: Users },
  { to: '/settings', label: 'Settings', icon: Settings },
]

type Health = { status: string; tms_configured: boolean; llm_enabled: boolean }

export default function AppLayout() {
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<Health>('/api/health'), refetchInterval: 30_000 })
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  const me = useSession()
  const qc = useQueryClient()
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const hasToken = !!me || !!opsToken.get()
  const visitor = !can('read')
  const view = cfg.data?.public_view

  // signed out, here, in another tab or by the server: what was loaded for this person must not stay on the screen
  useEffect(() => { if (!me) void qc.resetQueries({ predicate: (q) => q.queryKey[0] !== 'config' && q.state.data !== undefined }) }, [me, qc])
  useEffect(() => {
    const t = setInterval(() => { if (me && !session.get()) session.set(null) }, 15_000)
    return () => clearInterval(t)
  }, [me])
  const current = NAV.find((n) => (n.end ? loc.pathname === n.to : loc.pathname.startsWith(n.to)))

  useEffect(() => { document.title = `${current?.label ?? 'NDR Rescue'} · NDR Rescue` }, [current])

  return (
    <div className="flex h-full">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:top-2 focus:left-2 focus:z-50 focus:rounded-md focus:bg-white focus:px-3 focus:py-2 focus:shadow">Skip to content</a>
      <aside className="hidden w-60 shrink-0 border-r border-line bg-white md:flex md:flex-col">
        <Sidebar health={health.data} error={health.isError} hasToken={hasToken} />
      </aside>
      {open && (
        <div className="fixed inset-0 z-40 md:hidden" role="dialog" aria-modal="true" aria-label="Navigation">
          <button className="absolute inset-0 bg-ink/40" aria-label="Close menu" onClick={() => setOpen(false)} />
          <aside className="animate-in relative flex h-full w-64 flex-col bg-white shadow-xl">
            <button className="absolute top-4 right-3 rounded-md p-1.5 text-ink-2 hover:bg-canvas" onClick={() => setOpen(false)} aria-label="Close menu"><X className="size-4" /></button>
            <Sidebar health={health.data} error={health.isError} hasToken={hasToken} onNavigate={() => setOpen(false)} />
          </aside>
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex h-14 shrink-0 items-center gap-3 border-b border-line bg-white px-3 md:px-6">
          <button className="rounded-md p-2 text-ink-2 hover:bg-canvas md:hidden" onClick={() => setOpen(true)} aria-label="Open menu"><Menu className="size-5" /></button>
          <span className="text-sm font-semibold md:hidden">{current?.label ?? 'NDR Rescue'}</span>
          <AwbJump />
          <div className="ml-auto flex items-center gap-2">
            <NavLink to="/settings" className={cn('hidden items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs sm:inline-flex',
              hasToken ? 'border-good/30 bg-good/10 text-[#006c10]' : 'border-line bg-canvas text-ink-2')}>
              {hasToken ? <ShieldCheck className="size-3.5" /> : <Lock className="size-3.5" />}
              {me ? `${me.staff.name} · ${me.staff.role}` : hasToken ? 'Desk access' : 'Read-only · PII masked'}
            </NavLink>
          </div>
        </header>
        <main id="main" className="min-h-0 flex-1 overflow-auto scroll-thin" tabIndex={-1}>
          <div className="mx-auto max-w-[1400px] px-4 py-5 md:px-8 md:py-6 animate-in">
            {visitor && view === 'demo' && (
              <p role="note" className="mb-4 rounded-xl border border-warning/40 bg-warning/10 px-4 py-2.5 text-sm text-[#5c3d00]">
                <b>Public demo view.</b> Records of the TMS test sandbox, customer details masked. Conversations with customers, system logs and every action need a <NavLink to="/settings" className="font-medium underline">sign-in</NavLink>.
              </p>
            )}
            <ErrorBoundary key={loc.pathname}>
              {(visitor && view === 'off') || me?.staff.must_change_password
                ? <Card className="mx-auto mt-10 max-w-md" title={me ? 'Choose your own password' : 'Sign in'} subtitle={me ? undefined : 'This console is for the NDR desk.'}><SignIn /></Card>
                : <Outlet />}
            </ErrorBoundary>
          </div>
        </main>
      </div>
    </div>
  )
}

function Sidebar({ health, error, hasToken, onNavigate }: { health?: Health; error: boolean; hasToken: boolean; onNavigate?: () => void }) {
  return (
    <>
      <div className="flex items-center gap-2.5 px-5 py-4">
        <div className="grid size-8 place-items-center rounded-lg bg-brand-700 text-white"><Activity className="size-4" /></div>
        <div>
          <div className="text-sm font-semibold leading-tight">NDR Rescue</div>
          <div className="text-[11px] text-ink-3">Dellivery operations</div>
        </div>
      </div>
      <nav className="flex-1 space-y-0.5 overflow-y-auto px-3 py-2" aria-label="Main">
        {NAV.filter((n) => !['/team', '/logs'].includes(n.to) || can('supervise')).map(({ to, label, icon: Icon, end }) => (
          <NavLink key={to} to={to} end={end} onClick={onNavigate}
            className={({ isActive }) => cn('flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors',
              isActive ? 'bg-brand-50 font-medium text-brand-700' : 'text-ink-2 hover:bg-canvas hover:text-ink')}>
            <Icon className="size-4" aria-hidden />
            {label}
          </NavLink>
        ))}
      </nav>
      <div className="space-y-1.5 border-t border-line px-5 py-4 text-[11px] text-ink-3" aria-label="System status">
        <Status ok={health?.status === 'ok'} label={error ? 'API unreachable' : 'API online'} />
        <Status ok={!!health?.tms_configured} label={health?.tms_configured ? 'TMS sandbox connected' : 'TMS key missing'} />
        <Status ok={!!health?.llm_enabled} neutral={!health?.llm_enabled} label={health?.llm_enabled ? 'LLM fallback on' : 'Rules-only understanding'} />
        <div className="flex items-center gap-1.5 pt-1">
          {hasToken ? <ShieldCheck className="size-3.5" /> : <Lock className="size-3.5" />}
          {hasToken ? 'Desk actions enabled' : 'Read-only (PII masked)'}
        </div>
      </div>
    </>
  )
}

function Status({ ok, label, neutral }: { ok: boolean; label: string; neutral?: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className={cn('size-1.5 rounded-full', ok ? 'bg-good' : neutral ? 'bg-ink-3' : 'bg-critical')} aria-hidden />
      {label}
    </div>
  )
}

function AwbJump() {
  const [awb, setAwb] = useState('')
  const nav = useNavigate()
  return (
    <form role="search" className="relative hidden w-72 sm:block" onSubmit={(e) => { e.preventDefault(); const v = awb.trim(); if (v) { nav(`/shipments/${encodeURIComponent(v)}`); setAwb('') } }}>
      <Search className="pointer-events-none absolute top-2 left-3 size-4 text-ink-3" aria-hidden />
      <input value={awb} onChange={(e) => setAwb(e.target.value)} placeholder="Jump to AWB…" aria-label="Jump to AWB"
        className="h-8 w-full rounded-lg border border-line bg-canvas pr-3 pl-9 text-sm placeholder:text-ink-3 focus:border-brand-500 focus:bg-white focus:ring-2 focus:ring-brand-100 focus:outline-none" />
    </form>
  )
}
