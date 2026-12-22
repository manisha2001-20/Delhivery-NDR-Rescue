// Browser workflow audit. Usage: see e2e/README.md
// UI audit: every page at desktop + mobile, console errors, failed requests, and core workflows.
import { chromium } from 'playwright-core'
const BASE = process.env.BASE || 'http://localhost:5173'
const API = process.env.API || 'http://localhost:8000'
const OUT = process.argv[2] || '.'
// READ_ONLY=1 skips the workflows that write (takeover/reply, simulator, brand save, simulated call)
// and runs without a token (PII stays masked), so it is safe against production data.
const READ_ONLY = process.env.READ_ONLY === '1'
const TOKEN = READ_ONLY ? null : (process.env.OPS_TOKEN || 'demo-ops-token')  // the server's OPS_TOKEN
const browser = await chromium.launch({ channel: process.env.BROWSER || 'msedge', headless: true })  // msedge | chrome
const issues = []
const log = (...a) => console.log(...a)

async function page(viewport, token) {
  const ctx = await browser.newContext({ viewport })
  const p = await ctx.newPage()
  if (token) await p.addInitScript((t) => localStorage.setItem('ndr-ops-token', t), token)
  p.on('console', (m) => { if (m.type() === 'error') issues.push(`[console] ${p.url()} ${m.text().slice(0, 200)}`) })
  p.on('pageerror', (e) => issues.push(`[pageerror] ${p.url()} ${e.message.slice(0, 200)}`))
  p.on('response', (r) => { if (r.status() >= 400 && !r.url().includes('favicon')) issues.push(`[http ${r.status()}] ${r.request().method()} ${r.url().replace(/https?:\/\/[^/]+/, '')}`) })
  return p
}

const ROUTES = ['/', '/shipments', '/conversations', '/agent', '/analytics', '/brands', '/logs', '/settings']
for (const [name, vp] of [['desk', { width: 1440, height: 900 }], ['mob', { width: 390, height: 844 }]]) {
  const p = await page(vp, null)
  for (const r of ROUTES) {
    await p.goto(BASE + r, { waitUntil: 'networkidle' })
    await p.waitForTimeout(400)
    const overflow = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (overflow > 2) issues.push(`[layout] ${name} ${r} horizontal overflow ${overflow}px`)
    await p.screenshot({ path: `${OUT}/${name}${r.replace(/\//g, '_') || '_home'}.png`, fullPage: name === 'desk' })
  }
  await p.context().close()
}

// workflows with the ops token
const p = await page({ width: 1440, height: 900 }, TOKEN)
const step = async (label, fn) => { try { await fn(); log('OK  ', label) } catch (e) { issues.push(`[workflow] ${label}: ${e.message.split('\n')[0]}`); log('FAIL', label) } }

await step('shipments: filter by reason + search', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.getByLabel('Reason').selectOption('ADDRESS_ISSUE'); await p.waitForTimeout(600)
  const n = await p.locator('tbody tr').count(); if (!n) throw new Error('no rows after filter')
  const awb = await p.locator('tbody tr td a').first().textContent()
  await p.getByLabel('Search').fill(awb); await p.getByLabel('Search').press('Enter'); await p.waitForTimeout(600)
  if ((await p.locator('tbody tr').count()) !== 1) throw new Error('search did not narrow to 1')
})
await step('shipments: next page', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.getByLabel('Next page').click(); await p.waitForURL(/page=2/)
})
await step('shipment detail opens', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.locator('tbody tr td a').first().click(); await p.getByText('TMS write-backs').waitFor()
})
let convUrl
if (READ_ONLY) {  // an existing conversation that went through confirmation, chosen without writing
  const d = await (await fetch(API + '/api/conversations?page_size=50')).json()
  const c = d.items.find((i) => i.state === 'RESOLVED') || d.items[0]
  convUrl = BASE + '/conversations/' + c.id
}
const wstep = READ_ONLY ? async (label) => log('SKIP', label, '(writes data; READ_ONLY=1)') : step
await wstep('conversation: take over, desk reply, blocked promise, hand back', async () => {
  await p.goto(BASE + '/conversations', { waitUntil: 'networkidle' })
  await p.locator('ul li button').filter({ hasText: 'Waiting for customer' }).first().click()
  convUrl = p.url()
  await p.getByRole('button', { name: 'Take over' }).click()
  await p.getByLabel('Desk reply').waitFor()
  await p.getByLabel('Desk reply').fill('We will give you a 10% discount'); await p.getByRole('button', { name: 'Send', exact: true }).click()
  await p.waitForTimeout(800)
  await p.getByLabel('Desk reply').fill('Hi, this is the NDR desk. When should we deliver?'); await p.getByRole('button', { name: 'Send', exact: true }).click()
  await p.getByText('Hi, this is the NDR desk').first().waitFor()
  await p.getByRole('button', { name: 'Hand back to AI' }).click(); await p.getByRole('button', { name: 'Take over' }).waitFor()
})
await wstep('conversation: simulator customer reply', async () => {
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.locator('summary', { hasText: 'Simulator' }).click()
  await p.getByLabel('Customer message').fill('tomorrow evening please'); await p.getByRole('button', { name: 'Send', exact: true }).last().click()
  await p.getByText('Just to confirm').first().waitFor({ timeout: 15000 })
})
await step('conversation: timeline tab', async () => {
  if (READ_ONLY) await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.getByRole('tab', { name: 'timeline' }).click(); await p.getByText('Customer message').first().waitFor()
})
await step('agent playground', async () => {
  await p.goto(BASE + '/agent', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: 'Understand' }).click(); await p.getByText('Intent').first().waitFor()
})
await wstep('brand save', async () => {
  await p.goto(BASE + '/brands', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: 'Save' }).click(); await p.getByText(/saved/).waitFor()
})
await step('settings unlock with wrong token shows error', async () => {
  const q = await page({ width: 1440, height: 900 }, null)
  await q.goto(BASE + '/settings', { waitUntil: 'networkidle' })
  await q.getByLabel('Ops token').fill('wrong'); await q.getByRole('button', { name: 'Unlock' }).click()
  await q.getByText(/invalid|token|Unauthorized/i).first().waitFor()
  await q.context().close()
})
await step('overview filters, status tiles and CSV export', async () => {
  await p.goto(BASE + '/', { waitUntil: 'networkidle' })
  await p.getByLabel('Language').selectOption('ta'); await p.waitForURL(/language=ta/)
  await p.getByText('Conversion funnel').waitFor()
  const href = await p.getByRole('link', { name: 'Export CSV' }).getAttribute('href')
  if (!href.includes('language=ta')) throw new Error('export ignores filters: ' + href)
  const csv = await (await fetch(href)).text()
  if (!csv.startsWith('conversation_id,awb')) throw new Error('bad csv')
  await p.getByRole('button', { name: 'Clear' }).click()
  await p.getByRole('link', { name: /Escalated/ }).first().click(); await p.waitForURL(/group=escalated/)
  await p.getByRole('tab', { name: 'Escalated', selected: true }).waitFor()
})

await wstep('desk call now (simulated) is labelled as not dialled', async () => {
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.getByRole('tab', { name: 'details' }).click()
  await p.getByRole('button', { name: 'Call now (simulated)' }).click()
  await p.getByText('Simulated: call recorded, nothing was dialled').waitFor()
  await p.getByText('not placed (simulation)').first().waitFor()
})

await step('decision panel shows structured AI decision', async () => {
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.getByText('AI decision').first().click()
  await p.getByText('Confirm first').first().waitFor()
})
await step('mobile: drawer menu opens and navigates', async () => {
  const q = await page({ width: 390, height: 844 }, TOKEN)
  await q.goto(BASE + '/', { waitUntil: 'networkidle' })
  await q.getByRole('button', { name: 'Open menu' }).click()
  await q.getByRole('dialog').getByRole('link', { name: 'Analytics' }).click(); await q.waitForURL(/analytics/)
  if (await q.getByRole('dialog').count()) throw new Error('drawer did not close')
  await q.goto(BASE + '/conversations', { waitUntil: 'networkidle' })
  await q.locator('ul li button').first().click()
  await q.getByRole('link', { name: 'Back to conversations' }).waitFor()
  const w = await q.evaluate(() => document.documentElement.scrollWidth - innerWidth); if (w > 2) throw new Error('overflow ' + w)
  await q.screenshot({ path: `${OUT}/mob_thread.png` })
  await q.getByRole('link', { name: 'Back to conversations' }).click(); await q.locator('ul li button').first().waitFor()
  await q.screenshot({ path: `${OUT}/mob_list.png` })
  await q.context().close()
})
await step('AWB jump box opens shipment', async () => {
  await p.goto(BASE + '/', { waitUntil: 'networkidle' })
  const awb = await (await fetch(API + '/api/shipments?page_size=1')).json().then((d) => d.items[0].awb)
  await p.getByLabel('Jump to AWB').fill(awb); await p.getByLabel('Jump to AWB').press('Enter')
  await p.getByText('TMS write-backs').waitFor()
})
await p.screenshot({ path: `${OUT}/final.png` })
await browser.close()
log('\nISSUES (' + issues.length + ')'); for (const i of [...new Set(issues)]) log(' -', i)
process.exit(issues.some((i) => i.startsWith('[workflow]') || i.startsWith('[pageerror]')) ? 1 : 0)
