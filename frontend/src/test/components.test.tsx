import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { ErrorBoundary } from '@/components/ErrorBoundary'
import { Button, Empty, ErrorBox, ModeBadge, OutcomeBadge, Spinner, StateBadge } from '@/components/ui'
import { STATE_LABEL } from '@/lib/format'

afterEach(cleanup)

function Boom(): never { throw new Error('chunk failed to load') }

describe('ErrorBoundary', () => {
  it('renders children when nothing throws', () => {
    render(<ErrorBoundary><p>page body</p></ErrorBoundary>)
    expect(screen.getByText('page body')).toBeTruthy()
  })
  it('contains a crash to one page and offers a reload', () => {
    const spy = vi.spyOn(console, 'error').mockImplementation(() => {})
    render(<ErrorBoundary><Boom /></ErrorBoundary>)
    expect(screen.getByRole('alert').textContent).toMatch(/This page failed to load.*chunk failed to load/)
    expect(screen.getByRole('button', { name: /Reload/ })).toBeTruthy()
    spy.mockRestore()
  })
})

describe('Button', () => {
  it('is disabled and does not fire while loading', () => {
    const onClick = vi.fn()
    render(<Button loading onClick={onClick}>Save</Button>)
    const b = screen.getByRole('button', { name: 'Save' }) as HTMLButtonElement
    expect(b.disabled).toBe(true); fireEvent.click(b); expect(onClick).not.toHaveBeenCalled()
  })
  it('fires when enabled', () => {
    const onClick = vi.fn()
    render(<Button onClick={onClick}>Save</Button>)
    fireEvent.click(screen.getByRole('button', { name: 'Save' })); expect(onClick).toHaveBeenCalledOnce()
  })
})

describe('badges and states', () => {
  it('StateBadge shows the readable state', () => {
    render(<StateBadge state="AWAITING_CONFIRMATION" />)
    expect(screen.getByText(STATE_LABEL.AWAITING_CONFIRMATION)).toBeTruthy()
  })
  it('ModeBadge distinguishes the desk from the AI and hides when unknown', () => {
    const { container, rerender } = render(<ModeBadge mode="human" />)
    expect(screen.getByText('Desk')).toBeTruthy()
    rerender(<ModeBadge mode="ai" />); expect(screen.getByText('AI')).toBeTruthy()
    rerender(<ModeBadge mode={null} />); expect(container.textContent).toBe('')
  })
  it('OutcomeBadge shows a dash without an outcome', () => {
    const { container } = render(<OutcomeBadge outcome={null} />)
    expect(container.textContent).toBe('—')
  })
  it('Spinner and ErrorBox are announced to assistive technology', () => {
    render(<><Spinner /><ErrorBox error={new Error('Cannot reach the backend. Is it running?')} /><ErrorBox error="weird" /></>)
    expect(screen.getByRole('status').textContent).toMatch(/Loading/)
    const alerts = screen.getAllByRole('alert')
    expect(alerts[0].textContent).toMatch(/Cannot reach the backend/)
    expect(alerts[1].textContent).toMatch(/Something went wrong/)
  })
  it('Empty shows its title and optional hint', () => {
    render(<Empty title="No conversations" hint="Run a sync" />)
    expect(screen.getByText('No conversations')).toBeTruthy(); expect(screen.getByText('Run a sync')).toBeTruthy()
  })
})

describe('Timeline (what the desk reads to see what happened)', () => {
  it('says when there is nothing yet', async () => {
    const { Timeline } = await import('@/components/Timeline')
    render(<Timeline items={[]} />)
    expect(screen.getByText('No events yet.')).toBeTruthy()
  })

  it('a refused write looks different from a TMS-confirmed one; each event shows its text, decision and API result', async () => {
    const { Timeline } = await import('@/components/Timeline')
    const { tl } = await import('./fixtures')
    render(<Timeline items={[
      tl({ id: 1, kind: 'CUSTOMER_MESSAGE', customer_text: 'kal shaam', ai_decision: null, shipment_status: null }),
      tl({ id: 2, kind: 'TMS_REATTEMPT', ai_decision: null, api_action: 'reattempt', api_result: '200 booked', shipment_status: 'REATTEMPT_SCHEDULED' }),
      tl({ id: 3, kind: 'ACTION_REJECTED', ai_decision: 'pincode not served', api_action: null, api_result: '422 pincode', shipment_status: null }),
      tl({ id: 4, kind: 'DESK_MESSAGE', human: true, ai_decision: null, shipment_status: null }),
    ]} />)
    const items = screen.getAllByRole('listitem')
    const badge = (i: number) => items[i].querySelector('span.rounded-full')!.className
    expect(items[0].textContent).toContain('“kal shaam”')
    expect(items[1].textContent).toContain('API: reattempt → 200 booked')
    expect(badge(1)).toContain('text-[#006c10]')  // confirmed by the TMS: green
    expect(items[2].textContent).toContain('API: — → 422 pincode')  // a result with no action still shows
    expect(items[2].textContent).toContain('Decision: pincode not served')
    expect(badge(2)).toContain('text-[#9b1c1d]')  // refused: red, never green
    expect(badge(3)).toContain('text-[#7a5200]')  // a person on the desk did this
  })
})
