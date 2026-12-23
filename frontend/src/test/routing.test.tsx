import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, screen } from '@testing-library/react'
import App from '@/App'
import { mockApi, renderAt, resetToasts } from './harness'
import { brand } from './fixtures'

afterEach(() => { resetToasts(); cleanup(); vi.unstubAllGlobals() })
const health = { status: 'ok', tms_configured: true, llm_enabled: false }
const config = { languages: ['en'], supported_actions: ['reattempt'], rate_limit_per_minute: 30 }

describe('routing', () => {
  it('a deep link loads its page inside the layout', async () => {
    mockApi({ 'GET /api/health': health, 'GET /api/brands': [brand()], 'GET /api/config': config })
    renderAt('/brands', [{ path: '/*', element: <App /> }])
    expect(await screen.findByRole('heading', { name: 'Brand Settings' })).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeTruthy()
  })

  it('an unknown path says so, inside the layout', async () => {
    mockApi({ 'GET /api/health': health })
    renderAt('/no-such-page', [{ path: '/*', element: <App /> }])
    expect(await screen.findByText('Page not found')).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeTruthy()
  })

  it('a page that crashes is contained; navigation still works', async () => {
    vi.spyOn(console, 'error').mockImplementation(() => {})
    // a malformed response (brands is not a list) makes the page throw while rendering
    mockApi({ 'GET /api/health': health, 'GET /api/brands': { not: 'a list' }, 'GET /api/config': config })
    renderAt('/brands', [{ path: '/*', element: <App /> }])
    expect(await screen.findByRole('alert')).toBeTruthy()
    expect(screen.getByRole('navigation', { name: 'Main' })).toBeTruthy()
  })
})
