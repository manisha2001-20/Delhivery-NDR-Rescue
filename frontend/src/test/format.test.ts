import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cn, dateTime, inr, label, LANG_LABEL, minutes, OUTCOME_LABEL, REASON_LABEL, STATE_LABEL, timeAgo } from '@/lib/format'

describe('label', () => {
  it('uses the mapped label when present', () => {
    expect(label(STATE_LABEL, 'HUMAN_HANDOFF')).toBe(STATE_LABEL.HUMAN_HANDOFF)
  })
  it('falls back to a readable form of an unknown key', () => {
    expect(label({}, 'SOME_NEW_STATE')).toBe('Some new state')
  })
  it('keeps the abbreviations of the trade in capitals', () => {
    expect(label({}, 'NDR')).toBe('NDR')
    expect(label({}, 'AI_RESUMED')).toBe('AI resumed')
    expect(label({}, 'CUSTOMER_WAITING')).toBe('Customer waiting') // "ai" inside a word is left alone
  })
  it('shows a dash for empty values', () => {
    expect(label(STATE_LABEL, null)).toBe('—')
    expect(label(STATE_LABEL, undefined)).toBe('—')
    expect(label(STATE_LABEL, '')).toBe('—')
  })
  it('has a label for every state, reason, language and outcome the backend uses', () => {
    for (const s of ['NEW', 'CONTACTED', 'WAITING_FOR_CUSTOMER', 'COLLECTING_SLOT', 'COLLECTING_ADDRESS', 'VALIDATING_PINCODE',
      'AWAITING_CONFIRMATION', 'PROCESSING_ACTION', 'RESOLVED', 'RTO_CONFIRMED', 'OPTED_OUT', 'HUMAN_HANDOFF', 'CLOSED']) expect(STATE_LABEL[s], s).toBeTruthy()
    for (const r of ['CUSTOMER_NOT_REACHABLE', 'ADDRESS_ISSUE', 'COD_NOT_READY', 'CUSTOMER_REFUSED', 'FUTURE_DELIVERY_REQUESTED']) expect(REASON_LABEL[r], r).toBeTruthy()
    for (const l of ['en', 'hi', 'hinglish', 'ta']) expect(LANG_LABEL[l], l).toBeTruthy()
    for (const o of ['reattempt', 'address_update', 'prepaid', 'rto', 'opt_out', 'no_reply', 'close_politely', 'redirect', 'no_promise']) expect(OUTCOME_LABEL[o], o).toBeTruthy()
  })
})

describe('timeAgo', () => {
  beforeEach(() => { vi.useFakeTimers(); vi.setSystemTime(new Date('2026-12-22T12:00:00Z')) })
  afterEach(() => vi.useRealTimers())
  it.each([
    ['2026-12-22T11:59:30Z', 'just now'],
    ['2026-12-22T11:55:00Z', '5m ago'],
    ['2026-12-22T09:00:00Z', '3h ago'],
    ['2026-12-19T12:00:00Z', '3d ago'],
  ])('%s -> %s', (iso, want) => expect(timeAgo(iso)).toBe(want))
  it('shows a dash for missing times', () => expect(timeAgo(null)).toBe('—'))
})

describe('minutes', () => {
  it.each([[0.5, '30s'], [4.25, '4.3 min'], [45, '45 min'], [150, '2.5 h']])('%s -> %s', (m, want) => expect(minutes(m)).toBe(want))
  it('keeps zero as a value and shows a dash only when missing', () => {
    expect(minutes(0)).toBe('0s')
    expect(minutes(null)).toBe('—')
    expect(minutes(undefined)).toBe('—')
  })
})

describe('money, dates and classes', () => {
  it('formats rupees in the Indian grouping', () => expect(inr(1234567.5)).toBe('₹12,34,567.5'))
  it('formats a date and shows a dash when missing', () => {
    expect(dateTime('2026-12-22T06:30:00Z')).toMatch(/22/)
    expect(dateTime(null)).toBe('—')
  })
  it('merges conflicting Tailwind classes and drops falsy ones', () => {
    const hidden = Math.random() > 2  // false, but not a constant to the linter
    expect(cn('px-2', hidden && 'hidden', 'px-4')).toBe('px-4')
  })
})
