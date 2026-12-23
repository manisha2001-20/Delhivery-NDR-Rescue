import { cleanup, render, screen, within } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { TargetsCard } from '@/components/targets'
import type { BusinessTargets } from '@/types'

afterEach(cleanup)

const base: BusinessTargets = {
  scope: 'real', data_source: 'sandbox', real_world: false, conversations: 9,
  note: 'Connected to the TMS sandbox: these figures describe sandbox traffic, not real-world performance.',
  metrics: [
    { key: 'contact_within_30_min', label: 'Customers contacted within 30 min', value: 40, unit: '%', n: 10, target: '100 % (every NDR)', status: 'NOT_MET', data_required: 'x', note: 'median 38 min' },
    { key: 'reattempt_success_rate', label: 'Re-attempts delivered', value: null, unit: '%', n: 0, target: '> 70 %', status: 'NOT_YET_MEASURABLE', data_required: 'the TMS status after each booked re-attempt', note: '4 booked, 4 awaiting the delivery result' },
    { key: 'median_minutes_to_resolve', label: 'Median time to resolve', value: 90, unit: 'min', n: 3, target: '< 120 min', status: 'MET', data_required: 'y', note: '' },
    { key: 'response_rate', label: 'Customers who replied', value: 1.7, unit: '%', n: 120, target: null, status: 'INFO', data_required: 'z', note: '' },
  ],
}

describe('TargetsCard', () => {
  it('says the figures are sandbox traffic, not real-world results', () => {
    render(<TargetsCard data={base} />)
    expect(screen.getByText(/sandbox traffic, not real-world/)).toBeTruthy()
  })

  it('shows no number for a metric that cannot be measured yet, and names the data it needs', () => {
    render(<TargetsCard data={base} />)
    const row = screen.getByRole('row', { name: /Re-attempts delivered/ })
    expect(within(row).getByText('—')).toBeTruthy()
    expect(within(row).getByText('Not yet measurable')).toBeTruthy()
    expect(within(row).getByText(/Needs the TMS status after each booked re-attempt/)).toBeTruthy()
  })

  it('states every status in words, not by colour alone, with units', () => {
    render(<TargetsCard data={base} />)
    expect(within(screen.getByRole('row', { name: /within 30 min/ })).getByText('Not met')).toBeTruthy()
    expect(within(screen.getByRole('row', { name: /Median time/ })).getByText('Met')).toBeTruthy()
    expect(within(screen.getByRole('row', { name: /Median time/ })).getByText('90 min')).toBeTruthy()
    expect(within(screen.getByRole('row', { name: /replied/ })).getByText('Info')).toBeTruthy()
    expect(within(screen.getByRole('row', { name: /within 30 min/ })).getByText('40%')).toBeTruthy()
  })

  it('uses the live-conversation subtitle when the data is real', () => {
    render(<TargetsCard data={{ ...base, real_world: true, data_source: 'tms' }} />)
    expect(screen.getByText('From 9 live conversations')).toBeTruthy()
  })
})
