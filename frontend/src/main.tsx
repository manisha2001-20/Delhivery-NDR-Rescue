import { lazy, StrictMode, Suspense } from 'react'
import { createRoot } from 'react-dom/client'
import { BrowserRouter, Route, Routes } from 'react-router-dom'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { Toaster } from 'sonner'
import './index.css'
import AppLayout from './layouts/AppLayout'
import { Spinner } from './components/ui'
const Overview = lazy(() => import('./pages/Overview'))
const Shipments = lazy(() => import('./pages/Shipments'))
const ShipmentDetail = lazy(() => import('./pages/ShipmentDetail'))
const Conversations = lazy(() => import('./pages/Conversations'))
const AgentPage = lazy(() => import('./pages/Agent'))
const Analytics = lazy(() => import('./pages/Analytics'))
const Brands = lazy(() => import('./pages/Brands'))
const Logs = lazy(() => import('./pages/Logs'))
const SettingsPage = lazy(() => import('./pages/Settings'))

const qc = new QueryClient({ defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false, staleTime: 5_000 } } })

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={qc}>
      <BrowserRouter>
        <Suspense fallback={<Spinner />}>
        <Routes>
          <Route element={<AppLayout />}>
            <Route index element={<Overview />} />
            <Route path="shipments" element={<Shipments />} />
            <Route path="shipments/:awb" element={<ShipmentDetail />} />
            <Route path="conversations" element={<Conversations />} />
            <Route path="conversations/:id" element={<Conversations />} />
            <Route path="agent" element={<AgentPage />} />
            <Route path="analytics" element={<Analytics />} />
            <Route path="brands" element={<Brands />} />
            <Route path="logs" element={<Logs />} />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<div className="py-20 text-center text-sm text-ink-3">Page not found</div>} />
          </Route>
        </Routes>
        </Suspense>
      </BrowserRouter>
      <Toaster richColors position="top-right" />
    </QueryClientProvider>
  </StrictMode>,
)
