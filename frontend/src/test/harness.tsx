// Test-only module: the fast-refresh rule (one component per file for the dev server) does not apply.
/* oxlint-disable react/only-export-components */
// Page-level test harness: a fake backend keyed by "METHOD /path" that records every request, and a
// renderer with the same providers as main.tsx (React Query, router, toasts). No real network.
import type { ReactNode } from 'react'
import { configure, render } from '@testing-library/react'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import { toast, Toaster } from 'sonner'
import { vi } from 'vitest'

configure({ asyncUtilTimeout: 5000 })  // a busy computer needs longer than the default second; what is expected stays the same

export type Reply = unknown | { status: number; body?: unknown } | ((req: Req) => unknown)
export type Req = { method: string; path: string; params: URLSearchParams; body: unknown; headers: Record<string, string> }

export const respond = (status: number, body?: unknown) => ({ __status: status, body })

export function mockApi(routes: Record<string, Reply>) {
  const calls: Req[] = []
  const fetchMock = vi.fn(async (input: URL | string, init?: RequestInit) => {
    const url = new URL(String(input))
    const method = (init?.method || 'GET').toUpperCase()
    const headers = (init?.headers || {}) as Record<string, string>
    const req: Req = { method, path: url.pathname, params: url.searchParams, body: init?.body ? JSON.parse(String(init.body)) : undefined, headers }
    calls.push(req)
    const key = `${method} ${url.pathname}`
    // most specific first: exact path, then a prefix ending in '*'
    const hit = key in routes ? routes[key]
      : Object.entries(routes).find(([k]) => k.endsWith('*') && key.startsWith(k.slice(0, -1)))?.[1]
    if (hit === undefined) return new Response(JSON.stringify({ detail: `no mock for ${key}` }), { status: 404 })
    const value = typeof hit === 'function' ? (hit as (r: Req) => unknown)(req) : hit
    if (value && typeof value === 'object' && '__status' in (value as object)) {
      const v = value as { __status: number; body?: unknown }
      return new Response(v.body === undefined ? null : JSON.stringify(v.body), { status: v.__status })
    }
    return new Response(JSON.stringify(value), { status: 200 })
  })
  vi.stubGlobal('fetch', fetchMock)
  return {
    calls,
    find: (method: string, path: string) => calls.filter((c) => c.method === method && c.path === path),
  }
}

function LocationProbe() {
  const loc = useLocation()
  return <div data-testid="location">{loc.pathname + loc.search}</div>
}

export function renderAt(path: string, routes: { path: string; element: ReactNode }[]) {
  const qc = new QueryClient({ defaultOptions: { queries: { retry: false, refetchOnWindowFocus: false }, mutations: { retry: false } } })
  return render(
    <QueryClientProvider client={qc}>
      <MemoryRouter initialEntries={[path]}>
        <Routes>
          {routes.map((r) => <Route key={r.path} path={r.path} element={r.element} />)}
          <Route path="*" element={<div>other page</div>} />
        </Routes>
        <LocationProbe />
      </MemoryRouter>
      <Toaster />
    </QueryClientProvider>,
  )
}

/** Call in afterEach: sonner keeps toasts in a module-level store, so one test's toast could appear in the next. */
export function resetToasts() {
  toast.dismiss()
}
