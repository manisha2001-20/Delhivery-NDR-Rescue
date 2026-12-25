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

/** How a conversation was started. Only live and whatsapp are customers of the connected TMS. */
export const SOURCE_LABEL: Record<string, string> = {
  live: 'Sync or desk', whatsapp: 'WhatsApp', simulator: 'Demo (simulated)', eval: 'Evaluation API (test)', demo: 'Demo record',
}

/** Where an NDR record came from. */
export const ORIGIN_LABEL: Record<string, string> = {
  dataset: 'Dataset', evaluation: 'Evaluation', sandbox: 'Sandbox', live: 'Live', demo: 'Demo',
}
export const ORIGIN_HINT: Record<string, string> = {
  dataset: 'One of the 2,000 NDR events of the challenge pack, read from the TMS sandbox',
  evaluation: 'Created for a test and opened through the evaluation API',
  sandbox: 'Created on request in the TMS sandbox',
  live: 'From a real TMS',
  demo: 'Prepared demo record',
}
export const SCOPE_LABEL: Record<string, string> = { operational: 'Operational', simulation: 'Demo (simulated)', evaluation: 'Evaluation', demo: 'Prepared demo set' }

/** Where an NDR stands, from its import to its end. */
export const WORKFLOW_LABEL: Record<string, string> = {
  NDR_DETECTED: 'NDR detected', AWAITING_CONTACT: 'Awaiting contact', AWAITING_RESPONSE: 'Awaiting customer response',
  CONVERSATION_STARTED: 'Conversation started', RESOLVED: 'Resolved', RTO_CONFIRMED: 'RTO confirmed', ESCALATED: 'Escalated', OPTED_OUT: 'Opted out',
}
/** The latest entry of a shipment's timeline, in plain words. */
export const ACTION_LABEL: Record<string, string> = {
  IMPORTED: 'Imported from the TMS', CONTACTED: 'First message', CUSTOMER_MESSAGE: 'Customer wrote, agent answered', REMINDER: 'Reminder',
  HANDOFF: 'Handed to the desk', HUMAN_TAKEOVER: 'Desk took over', HUMAN_MESSAGE: 'Desk replied', AI_RESUMED: 'Back to the agent',
  SUPPRESSED: 'Not contacted: opted out',
}
export const WRITE_LABEL: Record<string, string> = { succeeded: 'confirmed', failed: 'refused', pending: 'not confirmed yet' }
export const NEXT_LABEL: Record<string, string> = {
  contact_customer: 'Contact the customer', send_reminder: 'Send the one reminder if silent', hand_to_desk: 'Hand to the desk if silent',
  wait_for_reply: 'Wait for the reply', wait_for_confirmation: 'Wait for a clear yes', answer_customer: 'Answer the customer',
  desk_reply: 'Desk replies', never_contact: 'Never contact again', blocked: 'Nothing: not allowed to start', none: 'Nothing: finished',
}
