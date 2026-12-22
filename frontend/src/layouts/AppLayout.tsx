import { NavLink, Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { Activity, BarChart3, Bot, Building2, LayoutDashboard, MessagesSquare, Package, ScrollText, Settings, ShieldCheck } from 'lucide-react'
import { api, opsToken } from '@/lib/api'
import { cn } from '@/lib/format'

const NAV = [
  { to: '/', label: 'Overview', icon: LayoutDashboard, end: true },
  { to: '/shipments', label: 'NDR Shipments', icon: Package },
  { to: '/conversations', label: 'Conversations', icon: MessagesSquare },
  { to: '/agent', label: 'AI Agent', icon: Bot },
  { to: '/analytics', label: 'Analytics', icon: BarChart3 },
  { to: '/brands', label: 'Brand Settings', icon: Building2 },
  { to: '/logs', label: 'System Logs', icon: ScrollText },
  { to: '/settings', label: 'Settings', icon: Settings },
]

export default function AppLayout() {
  const health = useQuery({ queryKey: ['health'], queryFn: () => api.get<{ status: string; tms_configured: boolean; llm_enabled: boolean }>('/api/health'), refetchInterval: 30_000 })
  const hasToken = !!opsToken.get()
  return (
    <div className="flex h-full">
      <aside className="hidden w-60 shrink-0 flex-col border-r border-line bg-white md:flex">
        <div className="flex items-center gap-2.5 px-5 py-5">
          <div className="grid size-8 place-items-center rounded-lg bg-brand-700 text-white"><Activity className="size-4" /></div>
          <div>
            <div className="text-sm font-semibold leading-tight">NDR Rescue</div>
            <div className="text-[11px] text-ink-3">Dellivery operations</div>
          </div>
        </div>
        <nav className="flex-1 space-y-0.5 px-3">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn('flex items-center gap-2.5 rounded-lg px-3 py-2 text-sm transition-colors',
                  isActive ? 'bg-brand-50 font-medium text-brand-700' : 'text-ink-2 hover:bg-canvas hover:text-ink')
              }
            >
              <Icon className="size-4" />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="space-y-1.5 border-t border-line px-5 py-4 text-[11px] text-ink-3">
          <Status ok={health.data?.status === 'ok'} label={health.isError ? 'API unreachable' : 'API'} />
          <Status ok={!!health.data?.tms_configured} label="TMS sandbox" />
          <Status ok={!!health.data?.llm_enabled} label={health.data?.llm_enabled ? 'LLM assist on' : 'Rules-only NLU'} neutral={!health.data?.llm_enabled} />
          <div className="flex items-center gap-1.5 pt-1">
            <ShieldCheck className="size-3.5" />
            {hasToken ? 'Desk actions enabled' : 'Read-only (PII masked)'}
          </div>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="flex items-center gap-2 overflow-x-auto border-b border-line bg-white px-3 py-2 md:hidden">
          {NAV.map(({ to, label, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => cn('whitespace-nowrap rounded-md px-2.5 py-1.5 text-xs', isActive ? 'bg-brand-50 text-brand-700' : 'text-ink-2')}>{label}</NavLink>
          ))}
        </header>
        <main className="min-h-0 flex-1 overflow-auto scroll-thin">
          <div className="mx-auto max-w-[1400px] px-4 py-6 md:px-8 animate-in">
            <Outlet />
          </div>
        </main>
      </div>
    </div>
  )
}

function Status({ ok, label, neutral }: { ok: boolean; label: string; neutral?: boolean }) {
  return (
    <div className="flex items-center gap-1.5">
      <span className={cn('size-1.5 rounded-full', ok ? 'bg-good' : neutral ? 'bg-ink-3' : 'bg-critical')} />
      {label}
    </div>
  )
}
