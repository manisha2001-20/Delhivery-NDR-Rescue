import { clsx, type ClassValue } from 'clsx'
import { twMerge } from 'tailwind-merge'

export const cn = (...v: ClassValue[]) => twMerge(clsx(v))

export const REASON_LABEL: Record<string, string> = {
  CUSTOMER_NOT_REACHABLE: 'Not reachable',
  ADDRESS_ISSUE: 'Address issue',
  FUTURE_DELIVERY_REQUESTED: 'Asked for later',
  CUSTOMER_REFUSED: 'Refused',
  COD_NOT_READY: 'COD not ready',
}

export const LANG_LABEL: Record<string, string> = {
  en: 'English',
  hi: 'Hindi',
  hinglish: 'Hinglish',
  ta: 'Tamil',
  unknown: 'Unknown',
}

export const OUTCOME_LABEL: Record<string, string> = {
  reattempt: 'Re-attempt booked',
  address_update: 'Address fixed',
  prepaid: 'Switched to prepaid',
  rto: 'RTO confirmed',
  opt_out: 'Opted out',
  no_reply: 'No reply',
  close_politely: 'Closed (abuse)',
  redirect: 'Redirected',
  no_promise: 'Asked for discount',
  open: 'Open',
}

export const STATE_LABEL: Record<string, string> = {
  NOT_CONTACTED: 'Not contacted',
  NEW: 'New',
  CONTACTED: 'Contacted',
  WAITING_FOR_CUSTOMER: 'Waiting for customer',
  COLLECTING_SLOT: 'Collecting slot',
  COLLECTING_ADDRESS: 'Collecting address',
  VALIDATING_PINCODE: 'Validating pincode',
  AWAITING_CONFIRMATION: 'Awaiting confirmation',
  PROCESSING_ACTION: 'Processing',
  RESOLVED: 'Resolved',
  RTO_CONFIRMED: 'RTO confirmed',
  OPTED_OUT: 'Opted out',
  HUMAN_HANDOFF: 'With NDR desk',
  CLOSED: 'Closed',
}

export function label(map: Record<string, string>, key: string | null | undefined) {
  if (!key) return '—'
  return map[key] ?? key.replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase())
    .replace(/\b(ndr|rto|ai|tms|cod)\b/gi, (w) => w.toUpperCase())
}

export function timeAgo(iso: string | null | undefined) {
  if (!iso) return '—'
  const s = (Date.now() - new Date(iso).getTime()) / 1000
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)}m ago`
  if (s < 86400) return `${Math.floor(s / 3600)}h ago`
  return `${Math.floor(s / 86400)}d ago`
}

export function dateTime(iso: string | null | undefined) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('en-IN', { day: '2-digit', month: 'short', hour: '2-digit', minute: '2-digit' })
}

export function minutes(m: number | null | undefined) {
  if (m === null || m === undefined) return '—'
  if (m < 1) return `${Math.round(m * 60)}s`
  if (m < 120) return `${m.toFixed(m < 10 ? 1 : 0)} min`
  return `${(m / 60).toFixed(1)} h`
}

export const inr = (n: number) => '₹' + n.toLocaleString('en-IN', { maximumFractionDigits: 2 })
