import { forwardRef, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from 'react'
import { AlertTriangle, CheckCircle2, CircleDot, Inbox, Loader2, OctagonX, UserRound, Bot } from 'lucide-react'
import { cn, label, STATE_LABEL, OUTCOME_LABEL } from '@/lib/format'

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger'
const variants: Record<Variant, string> = {
  primary: 'bg-brand-700 text-white hover:bg-brand-900 disabled:bg-brand-700/50',
  secondary: 'bg-white text-ink border border-line hover:bg-canvas disabled:text-ink-3',
  ghost: 'text-ink-2 hover:bg-canvas hover:text-ink',
  danger: 'bg-white text-[#9b1c1d] border border-critical/30 hover:bg-critical/5',
}

export const Button = forwardRef<HTMLButtonElement, ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; loading?: boolean; size?: 'sm' | 'md' }>(
  ({ className, variant = 'secondary', loading, size = 'md', children, disabled, ...p }, ref) => (
    <button
      ref={ref}
      disabled={disabled || loading}
      className={cn(
        'inline-flex items-center justify-center gap-1.5 rounded-lg font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:cursor-not-allowed',
        size === 'sm' ? 'h-8 px-2.5 text-xs' : 'h-9 px-3.5 text-sm',
        variants[variant],
        className,
      )}
      {...p}
    >
      {loading && <Loader2 className="size-3.5 animate-spin" />}
      {children}
    </button>
  ),
)

export const Input = forwardRef<HTMLInputElement, InputHTMLAttributes<HTMLInputElement>>(({ className, ...p }, ref) => (
  <input
    ref={ref}
    className={cn('h-9 w-full rounded-lg border border-line bg-white px-3 text-sm placeholder:text-ink-3 focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100', className)}
    {...p}
  />
))

export function Select({ className, children, ...p }: SelectHTMLAttributes<HTMLSelectElement>) {
  return (
    <select
      className={cn('h-9 rounded-lg border border-line bg-white px-2.5 pr-8 text-sm text-ink focus:border-brand-500 focus:outline-none focus:ring-2 focus:ring-brand-100', className)}
      {...p}
    >
      {children}
    </select>
  )
}

export function Card({ className, children, title, action, subtitle }: { className?: string; children: ReactNode; title?: ReactNode; subtitle?: ReactNode; action?: ReactNode }) {
  return (
    <section className={cn('rounded-xl border border-line bg-white shadow-[0_1px_2px_rgba(16,24,40,.04)]', className)}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <h3 className="text-sm font-semibold text-ink">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-ink-3">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      {children}
    </section>
  )
}

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold tracking-tight text-ink">{title}</h1>
        {subtitle && <p className="mt-1 text-sm text-ink-2">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  )
}

export function Pill({ children, className }: { children: ReactNode; className?: string }) {
  return <span className={cn('inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[11px] font-medium whitespace-nowrap', className)}>{children}</span>
}

const STATE_TONE: Record<string, { cls: string; icon: ReactNode }> = {
  RESOLVED: { cls: 'border-good/30 bg-good/10 text-[#006c10]', icon: <CheckCircle2 className="size-3" /> },
  RTO_CONFIRMED: { cls: 'border-serious/40 bg-serious/10 text-[#9a3f12]', icon: <OctagonX className="size-3" /> },
  OPTED_OUT: { cls: 'border-line bg-canvas text-ink-2', icon: <OctagonX className="size-3" /> },
  CLOSED: { cls: 'border-line bg-canvas text-ink-2', icon: <OctagonX className="size-3" /> },
  HUMAN_HANDOFF: { cls: 'border-warning/50 bg-warning/15 text-[#7a5200]', icon: <AlertTriangle className="size-3" /> },
  NOT_CONTACTED: { cls: 'border-line bg-white text-ink-3', icon: <CircleDot className="size-3" /> },
}

export function StateBadge({ state }: { state: string }) {
  const tone = STATE_TONE[state] ?? { cls: 'border-brand-100 bg-brand-50 text-brand-700', icon: <CircleDot className="size-3" /> }
  return <Pill className={tone.cls}>{tone.icon}{label(STATE_LABEL, state)}</Pill>
}

export function OutcomeBadge({ outcome }: { outcome: string | null }) {
  if (!outcome) return <span className="text-xs text-ink-3">—</span>
  const good = ['reattempt', 'address_update', 'prepaid'].includes(outcome)
  return (
    <Pill className={good ? 'border-good/30 bg-good/10 text-[#006c10]' : 'border-line bg-canvas text-ink-2'}>
      {good && <CheckCircle2 className="size-3" />}
      {label(OUTCOME_LABEL, outcome)}
    </Pill>
  )
}

export function ModeBadge({ mode }: { mode: string | null }) {
  if (!mode) return null
  return mode === 'human' ? (
    <Pill className="border-warning/50 bg-warning/15 text-[#7a5200]"><UserRound className="size-3" />Desk</Pill>
  ) : (
    <Pill className="border-brand-100 bg-brand-50 text-brand-700"><Bot className="size-3" />AI</Pill>
  )
}

export function Spinner({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex items-center justify-center gap-2 py-12 text-sm text-ink-3" role="status">
      <Loader2 className="size-4 animate-spin" /> {label}
    </div>
  )
}

export function Empty({ title, hint, icon }: { title: string; hint?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-12 text-center">
      <div className="rounded-full bg-canvas p-3 text-ink-3">{icon ?? <Inbox className="size-5" />}</div>
      <p className="text-sm font-medium text-ink">{title}</p>
      {hint && <p className="max-w-md text-xs text-ink-3">{hint}</p>}
    </div>
  )
}

export function ErrorBox({ error }: { error: unknown }) {
  const msg = error instanceof Error ? error.message : 'Something went wrong'
  return (
    <div className="m-4 flex items-start gap-2 rounded-lg border border-critical/30 bg-critical/5 px-3 py-2.5 text-sm text-[#9b1c1d]" role="alert">
      <AlertTriangle className="mt-0.5 size-4 shrink-0" />
      {msg}
    </div>
  )
}

export function Kpi({ label: l, value, hint, icon, tone }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: 'good' | 'warn' }) {
  return (
    <div className="rounded-xl border border-line bg-white p-4 shadow-[0_1px_2px_rgba(16,24,40,.04)]">
      <div className="flex items-center justify-between text-xs font-medium text-ink-2">
        {l}
        <span className={cn('rounded-md p-1.5', tone === 'good' ? 'bg-good/10 text-[#006c10]' : tone === 'warn' ? 'bg-warning/15 text-[#7a5200]' : 'bg-brand-50 text-brand-700')}>{icon}</span>
      </div>
      <div className="mt-2 text-2xl font-semibold tracking-tight text-ink tabular-nums">{value}</div>
      {hint && <div className="mt-1 text-xs text-ink-3">{hint}</div>}
    </div>
  )
}
