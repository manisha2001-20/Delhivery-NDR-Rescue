// Charts follow the dataviz method: one axis, thin marks, fixed categorical order,
// single-hue bars for magnitudes, hover tooltips, and a table view on every chart.
import { useState, type ReactNode } from 'react'
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { BarChart3, Table2 } from 'lucide-react'
import { Card, Empty, Pill, Spinner } from './ui'
import { cn } from '@/lib/format'

const S1 = 'var(--color-series-1)'
const S2 = 'var(--color-series-2)'
const S3 = 'var(--color-series-3)'
const INK2 = '#555b66'
const GRID = '#eef0f3'

/** Why a chart has nothing to draw. Loading and a failed request are not the same as no data. */
export type ChartState = { loading?: boolean; failed?: boolean; title?: string; hint?: ReactNode }

/** `kind` names test data on the chart itself, so a screenshot of one chart cannot pass for customer results. */
export function ChartCard({ title, subtitle, table, children, empty, state, kind }: {
  title: string; subtitle?: string; table: { columns: string[]; rows: (string | number)[][] }; children: ReactNode; empty?: boolean; state?: ChartState; kind?: string
}) {
  const [asTable, setAsTable] = useState(false)
  return (
    <Card
      title={title}
      subtitle={subtitle}
      action={<div className="flex shrink-0 items-center gap-1">
        {kind && <Pill className="border-warning/40 bg-warning/10 text-[#5c3d00]">{kind}</Pill>}
        <button
          onClick={() => setAsTable((v) => !v)}
          className="inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs text-ink-2 hover:bg-canvas"
          aria-pressed={asTable}
        >
          {asTable ? <BarChart3 className="size-3.5" /> : <Table2 className="size-3.5" />}
          {asTable ? 'Chart' : 'Table'}
        </button>
      </div>}
    >
      {state?.failed ? (
        <Empty title="Could not be loaded" hint="The server did not answer. This is not a zero: the page tries again by itself." />
      ) : state?.loading ? <Spinner /> : empty ? (
        <Empty title={state?.title || 'No data yet'} hint={state?.hint || 'This fills in as conversations run.'} />
      ) : asTable ? (
        <div className="max-h-72 overflow-auto px-4 py-3 scroll-thin">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs text-ink-3">{table.columns.map((c) => <th key={c} scope="col" className="pb-2 font-medium">{c}</th>)}</tr>
            </thead>
            <tbody>
              {table.rows.map((r, i) => (
                <tr key={i} className="border-t border-line">
                  {r.map((v, j) => <td key={j} className={cn('py-1.5', j > 0 && 'tabular-nums')}>{v}</td>)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <div className="px-2 py-3">{children}</div>
      )}
    </Card>
  )
}

function TooltipBox({ active, payload, label, suffix = '' }: { active?: boolean; payload?: { name: string; value: number; color: string; payload?: { note?: string } }[]; label?: string; suffix?: string }) {
  if (!active || !payload?.length) return null
  return (
    <div className="rounded-lg border border-line bg-white px-3 py-2 text-xs shadow-lg">
      <div className="mb-1 font-medium text-ink">{label}</div>
      {payload.map((p) => (
        <div key={p.name} className="flex items-center gap-2 text-ink-2">
          <span className="inline-block h-2 w-2 rounded-full" style={{ background: p.color }} />
          {p.name}: <span className="font-medium text-ink tabular-nums">{p.value}{suffix}</span>
        </div>
      ))}
      {payload[0].payload?.note && <div className="mt-1 text-ink-3">{payload[0].payload.note}</div>}
    </div>
  )
}

/** Horizontal bars, one hue (magnitude). Values are direct-labelled; hover shows the exact figure. */
export function BarList({ data, suffix = '', height, unit = 'Conversations' }: { data: { name: string; value: number }[]; suffix?: string; height?: number; unit?: string }) {
  const h = height ?? Math.max(140, data.length * 34 + 20)
  return (
    <ResponsiveContainer width="100%" height={h}>
      <BarChart data={data} layout="vertical" margin={{ left: 8, right: 44, top: 4, bottom: 4 }} barCategoryGap={8}>
        <CartesianGrid horizontal={false} stroke={GRID} />
        <XAxis type="number" hide domain={[0, 'dataMax']} />
        <YAxis type="category" dataKey="name" width={150} tick={{ fontSize: 12, fill: INK2 }} axisLine={false} tickLine={false} />
        <Tooltip cursor={{ fill: 'rgba(37,125,224,.06)' }} content={<TooltipBox suffix={suffix} />} />
        <Bar isAnimationActive={false} dataKey="value" name={unit} fill={S1} radius={[0, 4, 4, 0]} maxBarSize={18}>
          <LabelList dataKey="value" position="right" formatter={(v: unknown) => `${v}${suffix}`} style={{ fontSize: 11, fill: INK2 }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

/** Vertical bars for a rate per category (single series), with a neutral fill for n < 3. */
export function RateBars({ data, height = 220 }: { data: { name: string; value: number; n: number; note?: string }[]; height?: number }) {
  return (
    <ResponsiveContainer width="100%" height={height}>
      <BarChart data={data} margin={{ left: 0, right: 8, top: 18, bottom: 0 }} barCategoryGap="28%">
        <CartesianGrid vertical={false} stroke={GRID} />
        <XAxis dataKey="name" tick={{ fontSize: 12, fill: INK2 }} axisLine={false} tickLine={false} />
        <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: INK2 }} axisLine={false} tickLine={false} width={34} unit="%" />
        <Tooltip cursor={{ fill: 'rgba(37,125,224,.06)' }} content={<TooltipBox suffix="%" />} />
        <Bar isAnimationActive={false} dataKey="value" name="Rate" radius={[4, 4, 0, 0]} maxBarSize={44}>
          {data.map((d) => <Cell key={d.name} fill={d.n < 3 ? '#b6c2d1' : S1} />)}
          <LabelList dataKey="value" position="top" formatter={(v: unknown) => `${v}%`} style={{ fontSize: 11, fill: INK2 }} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  )
}

/** Up to three series over time on one axis (counts). Legend + crosshair tooltip. */
export function TrendChart({ data, first = 'Contacted' }: { data: { day: string; contacted: number; rescued: number; rto?: number }[]; first?: string }) {
  const hasRto = data.some((d) => d.rto !== undefined)
  return (
    <div>
      <div className="flex gap-4 px-3 pb-1 text-xs text-ink-2">
        <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: S1 }} />{first}</span>
        <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: S2 }} />Rescued</span>
        {hasRto && <span className="inline-flex items-center gap-1.5"><span className="h-0.5 w-4 rounded" style={{ background: S3 }} />RTO</span>}
      </div>
      <ResponsiveContainer width="100%" height={220}>
        <LineChart data={data} margin={{ left: 0, right: 16, top: 8, bottom: 0 }}>
          <CartesianGrid vertical={false} stroke={GRID} />
          <XAxis dataKey="day" padding={{ left: 24, right: 24 }} tick={{ fontSize: 11, fill: INK2 }} axisLine={false} tickLine={false} />
          <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: INK2 }} axisLine={false} tickLine={false} width={34} />
          <Tooltip cursor={{ stroke: '#c7ccd4', strokeWidth: 1 }} content={<TooltipBox />} />
          <Line isAnimationActive={false} type="linear" dataKey="contacted" name={first} stroke={S1} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: '#fff', fill: S1 }} activeDot={{ r: 5 }} />
          <Line isAnimationActive={false} type="linear" dataKey="rescued" name="Rescued" stroke={S2} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: '#fff', fill: S2 }} activeDot={{ r: 5 }} />
          {hasRto && <Line isAnimationActive={false} type="linear" dataKey="rto" name="RTO" stroke={S3} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: '#fff', fill: S3 }} activeDot={{ r: 5 }} />}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

/** Conversion funnel: one hue, each step labelled with its count and its share of the first step. */
export function Funnel({ data, first = 'Contacted' }: { data: { step: string; value: number }[]; first?: string }) {
  const top = data[0]?.value || 0
  return (
    <ol className="space-y-2.5 px-3 py-1">
      {data.map((d, i) => {
        const pct = top ? Math.round((100 * d.value) / top) : 0
        const prev = i > 0 && data[i - 1].value ? Math.round((100 * d.value) / data[i - 1].value) : null
        return (
          <li key={d.step}>
            <div className="mb-1 flex items-baseline justify-between text-xs">
              <span className="font-medium text-ink">{i ? d.step : first}</span>
              <span className="text-ink-2 tabular-nums">
                <span className="font-semibold text-ink">{d.value.toLocaleString('en-IN')}</span>
                {i > 0 && <> · {pct}% of {first.toLowerCase()}{prev !== null && ` · ${prev}% of previous`}</>}
              </span>
            </div>
            <div className="h-2.5 rounded-full bg-canvas" role="img" aria-label={`${i ? d.step : first}: ${d.value}`}>
              <div className="h-2.5 rounded-full" style={{ width: `${Math.max(pct, d.value ? 2 : 0)}%`, background: S1 }} />
            </div>
          </li>
        )
      })}
    </ol>
  )
}
