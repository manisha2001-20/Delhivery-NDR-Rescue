import { useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { api } from '@/lib/api'
import type { ApiLogRow, AppConfig } from '@/types'
import { Card, Empty, ErrorBox, Kpi, PageHeader, Pill, Spinner } from '@/components/ui'
import { cn, dateTime } from '@/lib/format'
import { Activity, AlertTriangle, Gauge, Repeat } from 'lucide-react'

export default function Logs() {
  const [errorsOnly, setErrorsOnly] = useState(false)
  const logs = useQuery({ queryKey: ['logs', errorsOnly], queryFn: () => api.get<ApiLogRow[]>('/api/logs', { limit: 300, errors_only: errorsOnly }), refetchInterval: 10_000 })
  const cfg = useQuery({ queryKey: ['config'], queryFn: () => api.get<AppConfig>('/api/config') })
  const rows = logs.data || []
  const failures = rows.filter((r) => r.status === null || r.status >= 400).length
  const retries = rows.filter((r) => r.attempt > 1).length
  const replays = rows.filter((r) => r.replayed).length
  const p50 = rows.length ? [...rows].map((r) => r.ms).sort((a, z) => a - z)[Math.floor(rows.length / 2)] : null

  return (
    <>
      <PageHeader title="System Logs" subtitle="Every TMS API call: method, path, status, retry attempt, latency and idempotency key. Keys and tokens are never logged." />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
        <Kpi label="Calls shown" value={rows.length} icon={<Activity className="size-4" />} hint={cfg.data ? `limit ${cfg.data.rate_limit_per_minute} req/min per key` : undefined} />
        <Kpi label="Failed or rejected" tone={failures ? 'warn' : undefined} value={failures} icon={<AlertTriangle className="size-4" />} hint="4xx, 5xx or network" />
        <Kpi label="Retries" value={retries} icon={<Repeat className="size-4" />} hint={`${replays} idempotent replays`} />
        <Kpi label="Median latency" value={p50 === null ? '—' : `${p50} ms`} icon={<Gauge className="size-4" />} />
      </div>
      <Card title="TMS calls" action={<label className="flex items-center gap-2 text-xs text-ink-2"><input type="checkbox" checked={errorsOnly} onChange={(e) => setErrorsOnly(e.target.checked)} />Errors only</label>}>
        {logs.isError ? <ErrorBox error={logs.error} /> : logs.isLoading ? <Spinner /> : !rows.length ? <Empty title="No API calls yet" /> : (
          <div className="max-h-[65vh] overflow-auto scroll-thin" tabIndex={0} role="region" aria-label="TMS API call log">
            <table className="w-full text-xs">
              <thead className="sticky top-0 bg-white text-left text-ink-3">
                <tr>{['Time', 'Method', 'Path', 'Status', 'Attempt', 'Latency', 'Idempotency key', 'Error'].map((h) => <th key={h} className="px-3 py-2 font-medium">{h}</th>)}</tr>
              </thead>
              <tbody className="font-mono">
                {rows.map((r) => (
                  <tr key={r.id} className="border-t border-line">
                    <td className="px-3 py-1.5 whitespace-nowrap font-sans text-ink-2">{dateTime(r.at)}</td>
                    <td className="px-3 py-1.5">{r.method}</td>
                    <td className="max-w-80 truncate px-3 py-1.5" title={r.path}>{r.path}</td>
                    <td className="px-3 py-1.5">
                      <Pill className={cn(r.status && r.status < 300 ? 'border-good/30 bg-good/10 text-[#006c10]' : r.status && r.status < 500 && r.status !== 429 ? 'border-warning/50 bg-warning/15 text-[#7a5200]' : 'border-critical/30 bg-critical/5 text-[#9b1c1d]')}>
                        {r.status ?? 'ERR'}
                      </Pill>
                      {r.replayed && <Pill className="ml-1 border-line bg-canvas text-ink-2">replay</Pill>}
                    </td>
                    <td className="px-3 py-1.5 text-center">{r.attempt}</td>
                    <td className="px-3 py-1.5 text-right">{r.ms} ms</td>
                    <td className="max-w-56 truncate px-3 py-1.5 text-ink-3" title={r.idempotency_key || ''}>{r.idempotency_key || '—'}</td>
                    <td className="max-w-64 truncate px-3 py-1.5 font-sans text-[#9b1c1d]" title={r.error || ''}>{r.error}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  )
}
