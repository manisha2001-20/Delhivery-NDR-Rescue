// The Overview in a real browser against the API behind it: every card, chart and the downloaded CSV must hold the same numbers,
// for each kind of conversation on its own. Only reads. Usage: BASE=… API=… OPS_TOKEN=… node dashboard.mjs [folder for screenshots]
import fs from 'node:fs'
import { chromium } from 'playwright-core'
const BASE = process.env.BASE || 'http://localhost:5173', API = process.env.API || 'http://localhost:8000', TOKEN = process.env.OPS_TOKEN, OUT = process.argv[2]
const browser = await chromium.launch({ channel: process.env.BROWSER || 'msedge', headless: true })
let failed = 0
const step = async (name, fn) => { try { const x = await fn(); console.log('OK  ', name, x || '') } catch (e) { failed++; console.log('FAIL', name, e.message.split('\n')[0]) } }
const same = (a, b, what) => { if (JSON.stringify(a) !== JSON.stringify(b)) throw new Error(`${what}: page ${JSON.stringify(a)}, API ${JSON.stringify(b)}`) }
const get = async (path) => (await fetch(API + path, { headers: TOKEN ? { 'X-Ops-Token': TOKEN } : {} })).json()
const num = (s) => Number(s.replace(/[^\d.]/g, ''))
const ctx = await browser.newContext({ viewport: { width: 1440, height: 2700 }, acceptDownloads: true })
if (TOKEN) await ctx.addInitScript((t) => localStorage.setItem('ndr-ops-token', t), TOKEN)
const p = await ctx.newPage(), errors = []
p.on('pageerror', (e) => errors.push(e.message)); p.on('response', (r) => { if (r.status() >= 400) errors.push(`${r.status()} ${new URL(r.url()).pathname}`) })
const card = (title) => p.locator('section', { has: p.getByRole('heading', { name: title, exact: true }) })
const table = async (title) => {
  const c = card(title), b = c.getByRole('button', { name: 'Table' })
  if (await b.count()) await b.click()
  return c.locator('tbody tr').evaluateAll((rs) => rs.map((r) => [...r.cells].map((x) => x.textContent.trim())))
}
const KINDS = { operational: 'Operational', simulation: 'Demo (simulated)', evaluation: 'Evaluation' }
for (const [scope, name] of Object.entries(KINDS)) {
  const m = await get(`/api/metrics/overview?scope=${scope}`), b = await get(`/api/metrics/breakdowns?scope=${scope}`)
  await step(`${scope}: chosen with one click, counts on the switch`, async () => {
    await p.goto(BASE + '/', { waitUntil: 'networkidle' })
    const button = p.getByRole('group', { name: 'Conversations counted' }).getByRole('button', { name })
    await button.click(); await p.waitForLoadState('networkidle')
    await p.getByRole('button', { name, pressed: true }).waitFor({ timeout: 4000 })
    await p.waitForTimeout(300); same(num((await button.textContent()).replace(name, '')), m.conversations, 'switch')
    await p.waitForTimeout(500)
    await card('Conversation outcomes').getByRole('status').waitFor({ state: 'detached', timeout: 20000 }).catch(() => {}); await p.waitForTimeout(500)
    if (OUT) await p.screenshot({ path: `${OUT}/overview_${scope}.png` })
    return `${m.conversations} conversations`
  })
  await step(`${scope}: cards`, async () => {
    const kpi = async (label) => num(await p.locator('div.rounded-xl', { has: p.getByText(label, { exact: true }) }).last().locator('.text-2xl').first().textContent())
    for (const [label, key] of [[scope === 'operational' ? 'Customers contacted' : 'Conversations opened', 'contacted'], ['Shipments rescued', 'rescued'],
      ['RTO confirmed', 'rto_confirmed'], ['Human hand-offs', 'human_handoffs'], ['Conversations resolved', 'resolved']]) same(await kpi(label), m[key], label)
  })
  const charts = ['Daily activity', 'Conversion funnel', 'Rescue rate by language', 'Time to resolution', 'Conversation outcomes']
  if (!m.conversations) {
    await step(`${scope}: empty charts say why, the export explains itself`, async () => {
      for (const t of [...charts, 'Brand performance']) await card(t).getByText(scope === 'operational' ? 'No customer conversations yet' : 'No conversations of this kind yet').waitFor({ timeout: 4000 })
      let saved = false; p.once('download', () => { saved = true })
      await p.getByRole('link', { name: /Export CSV/ }).click(); await p.getByText(/there is nothing to export/).waitFor({ timeout: 4000 }); if (saved) throw new Error('an empty file was saved')
    })
    continue
  }
  await step(`${scope}: charts are drawn and named after the kind`, async () => {
    for (const t of ['Daily activity', 'Rescue rate by language', 'Conversation outcomes']) if (!await card(t).locator('svg.recharts-surface').count()) throw new Error(`${t}: nothing drawn`)
    if (scope !== 'operational') for (const t of charts) await card(t).getByText(scope === 'simulation' ? 'Simulated' : 'Evaluation', { exact: true }).waitFor({ timeout: 3000 })
    await card('Conversation outcomes').locator('.recharts-bar-rectangle').first().hover(); await card('Conversation outcomes').getByText(/Conversations:/).waitFor({ timeout: 3000 })
  })
  await step(`${scope}: chart tables equal the API`, async () => {
    same((await table('Daily activity')).map((r) => r.slice(1).map(num)), b.daily.map((d) => [d.contacted, d.rescued, d.rto]), 'daily')
    same((await table('Conversion funnel')).map((r) => num(r[1])), b.funnel.map((f) => f.value), 'funnel')
    same((await table('Time to resolution')).map((r) => num(r[1])), b.resolution_time.map((r) => r.value), 'time')
    same((await table('Rescue rate by language')).map((r) => r.slice(1, 5).map(num)), Object.values(b.by_language).filter((l) => l.contacted).map((l) => [l.rescue_rate, l.contacted, l.rescued || 0, l.rto || 0]), 'language')
    same((await table('Conversation outcomes')).map((r) => num(r[1])).sort((x, y) => y - x), Object.values(b.outcomes).sort((x, y) => y - x), 'outcomes')
    same((await table('Failure reasons')).map((r) => num(r[1])).sort((x, y) => y - x), Object.values(b.reasons_all_ndrs).sort((x, y) => y - x), 'reasons')
    same((await card('Brand performance').locator('tbody tr').evaluateAll((rs) => rs.map((r) => [...r.cells].slice(1, 5).map((x) => +x.textContent)))).map(String).sort(),
      Object.values(b.by_brand).map((v) => String([v.total, v.rescued || 0, v.rto || 0, v.pending || 0])).sort(), 'brands')
    if (OUT) await p.screenshot({ path: `${OUT}/tables_${scope}.png` })
  })
  await step(`${scope}: the downloaded CSV has these conversations and no others`, async () => {
    const [d] = await Promise.all([p.waitForEvent('download'), p.getByRole('link', { name: new RegExp(`Export CSV · ${m.conversations.toLocaleString('en-IN')} rows?`) }).click()])
    const lines = fs.readFileSync(await d.path(), 'utf8').trim().split(/\r?\n/), head = lines[0].split(',')
    if (head.length !== 16) throw new Error(`${head.length} columns`)
    const rows = lines.slice(1).map((l) => l.split(',')), col = (n) => rows.map((r) => r[head.indexOf(n)])
    same(rows.length, m.conversations, 'rows'); same([...new Set(col('scope'))], [scope], 'kind'); same(new Set(col('conversation_id')).size, rows.length, 'different ids')
    same(col('outcome').filter((o) => ['reattempt', 'address_update', 'prepaid'].includes(o)).length, m.rescued, 'rescued'); same(col('outcome').filter((o) => o === 'rto').length, m.rto_confirmed, 'returns')
    if (!d.suggestedFilename().includes(scope)) throw new Error(d.suggestedFilename())
    return `${rows.length} rows, ${d.suggestedFilename()}`
  })
  await step(`${scope}: a filter changes page, charts and export together`, async () => {
    await p.getByLabel('Language').selectOption('ta'); await p.waitForURL(/language=ta/); await p.waitForLoadState('networkidle')
    const one = await get(`/api/metrics/overview?scope=${scope}&language=ta`)
    await p.getByRole('link', { name: new RegExp(`Export CSV · ${one.conversations.toLocaleString('en-IN')} rows?`) }).waitFor({ timeout: 5000 })
    return `${one.conversations} Tamil`
  })
}
await step('phone width: nothing runs off the page', async () => {
  await p.setViewportSize({ width: 390, height: 844 }); await p.goto(BASE + '/?scope=evaluation', { waitUntil: 'networkidle' })
  const over = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth); if (over > 2) throw new Error(`${over}px`)
  if (OUT) await p.screenshot({ path: `${OUT}/phone.png` })
})
await step('no page error and no refused request', async () => { if (errors.length) throw new Error([...new Set(errors)].slice(0, 5).join(' | ')) })
await browser.close()
process.exit(failed ? 1 : 0)
