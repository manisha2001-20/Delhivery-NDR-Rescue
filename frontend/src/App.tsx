import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import AppLayout from './layouts/AppLayout'
import { Spinner } from './components/ui'

const Overview = lazy(() => import('./pages/Overview'))
const Shipments = lazy(() => import('./pages/Shipments'))
const ShipmentDetail = lazy(() => import('./pages/ShipmentDetail'))
const Conversations = lazy(() => import('./pages/Conversations'))
const Chat = lazy(() => import('./pages/Chat'))
const AgentPage = lazy(() => import('./pages/Agent'))
const Analytics = lazy(() => import('./pages/Analytics'))
const Brands = lazy(() => import('./pages/Brands'))
const Logs = lazy(() => import('./pages/Logs'))
const Team = lazy(() => import('./pages/Team'))
const SettingsPage = lazy(() => import('./pages/Settings'))


export default function App() {
  return (
    <Suspense fallback={<Spinner />}>
    <Routes>
      <Route element={<AppLayout />}>
        <Route index element={<Overview />} />
        <Route path="shipments" element={<Shipments />} />
        <Route path="shipments/:awb" element={<ShipmentDetail />} />
        <Route path="conversations" element={<Conversations />} />
        <Route path="conversations/:id" element={<Conversations />} />
        <Route path="chat" element={<Chat />} />
        <Route path="agent" element={<AgentPage />} />
        <Route path="analytics" element={<Analytics />} />
        <Route path="brands" element={<Brands />} />
        <Route path="logs" element={<Logs />} />
        <Route path="team" element={<Team />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<div className="py-20 text-center text-sm text-ink-3">Page not found</div>} />
      </Route>
    </Routes>
    </Suspense>
  )
}
