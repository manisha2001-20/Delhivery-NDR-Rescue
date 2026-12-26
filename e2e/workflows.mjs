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

const ROUTES = ['/', '/shipments', '/chat', '/conversations', '/agent', '/analytics', '/brands', '/logs', '/settings']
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

const bizRes = await fetch(API + '/api/metrics/business')
const tstep = bizRes.status === 404 ? async (label) => log('SKIP', label, '(this API predates /api/metrics/business)') : step
await tstep('overview: pilot targets card is honest about its data', async () => {
  for (const vp of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const q = await page(vp, null)
    await q.goto(BASE + '/', { waitUntil: 'networkidle' })
    await q.getByText('Pilot targets', { exact: true }).waitFor()
    const biz = await (await fetch(API + '/api/metrics/business')).json()
    if (!biz.real_world && !(await q.getByText('not real-world performance').count())) throw new Error('sandbox data not labelled as such')
    for (const m of biz.metrics) {
      const row = q.getByRole('row', { name: new RegExp(m.label.replace(/[()]/g, '.')) })
      const want = { MET: 'Met', NOT_MET: 'Not met', INFO: 'Info', NOT_YET_MEASURABLE: 'Not yet measurable' }[m.status]
      if (!(await row.getByText(want, { exact: true }).count())) throw new Error(`${m.key}: status "${want}" not shown`)
    }
    await q.context().close()
  }
})
await step('shipments: filter by reason + search', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.getByLabel('Reason').selectOption('ADDRESS_ISSUE'); await p.waitForTimeout(600)
  const n = await p.locator('tbody tr').count(); if (!n) throw new Error('no rows after filter')
  const awb = await p.locator('tbody tr td a').first().textContent()
  await p.getByLabel('Search').fill(awb); await p.getByLabel('Search').press('Enter'); await p.waitForTimeout(600)
  if ((await p.locator('tbody tr').count()) !== 1) throw new Error('search did not narrow to 1')
})
await step('shipments: record source column and filter', async () => {
  if (!(await fetch(API + '/api/data/summary')).ok) return  // an API older than this console
  await p.goto(BASE + '/shipments?origin=dataset', { waitUntil: 'networkidle' })
  const pills = await p.locator('tbody tr td:nth-child(2)').allTextContents()
  if (!pills.length || pills.some((t) => t !== 'Dataset')) throw new Error('wrong sources: ' + pills.slice(0, 3))
})
await step('counts on the page equal the API: events, shipments, conversations, scenarios', async () => {
  const r = await fetch(API + '/api/data/summary'); if (!r.ok) return
  const d = await r.json(); const f = (n) => n.toLocaleString('en-IN')
  await p.goto(BASE + '/', { waitUntil: 'networkidle' })
  for (const [name, n] of [['NDR events', d.ndr_events], ['Shipments', d.shipments], ['Evaluation scenarios', d.scenarios.total]]) {
    const got = await p.locator('dl div', { has: p.getByRole('link', { name, exact: true }) }).locator('dd > span').first().textContent()
    if (got !== f(n)) throw new Error(name + ': ' + got + ' shown, ' + f(n) + ' counted')
  }
  const c = d.conversations, shown = await p.getByTestId('conversation-counts').textContent()
  const total = c.operational + (c.simulation || 0) + c.evaluation + c.demo
  for (const t of [`Total conversations${f(total)}`, `Operational conversations${f(c.operational)}`, `Simulated demo conversations${f(c.simulation || 0)}`, `Evaluation conversations${f(c.evaluation)}`]) if (!shown.includes(t)) throw new Error(`${t} not in ${shown}`)
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.getByText('of ' + f(d.ndr_events) + ' shipments · page 1').waitFor()
  await p.goto(BASE + '/analytics', { waitUntil: 'networkidle' })
  await p.getByText(f(d.scenarios.total) + ' scenarios').waitFor()
})
await step('shipments: every workflow count equals the records behind it, on all pages', async () => {
  const r = await fetch(API + '/api/workflow/summary'); if (!r.ok) return
  const d = await r.json()
  if (Object.values(d.links).some(Boolean)) throw new Error('wrong links: ' + JSON.stringify(d.links))
  for (const [status, n] of Object.entries(d.statuses.operational)) {
    if (!n) continue
    const last = Math.ceil(n / 25)
    await p.goto(BASE + `/shipments?workflow=${status}&scope=operational&page=${last}`, { waitUntil: 'networkidle' })
    await p.getByText(`of ${n.toLocaleString('en-IN')} shipments · page ${last} of ${last}`).waitFor()
    const rows = await p.locator('tbody tr').count()
    if (rows !== n - (last - 1) * 25) throw new Error(`${status}: ${rows} rows on the last page of ${n}`)
  }
})
await step('shipment without a conversation: next step prepared, nothing sent', async () => {
  const q = API + '/api/shipments?workflow=AWAITING_CONTACT&scope=operational&page_size=1'
  const before = await (await fetch(q)).json(); if (!before.items?.[0]?.workflow) return
  await p.goto(BASE + '/shipments/' + before.items[0].awb, { waitUntil: 'networkidle' })
  await p.getByText(/^Prepared first message/).waitFor(); await p.getByText('Customer not contacted yet.').waitFor()
  await p.goto(BASE + '/agent', { waitUntil: 'networkidle' })
  await p.getByText(before.total.toLocaleString('en-IN') + ' ready').waitFor()
  if ((await (await fetch(q)).json()).total !== before.total) throw new Error('looking changed the queue')
})
await step('overview: workflow figures equal the API, one column per kind of conversation', async () => {
  const r = await fetch(API + '/api/workflow/summary'); const d = r.ok ? await r.json() : {}; if (!d.writebacks) return
  await p.goto(BASE + '/', { waitUntil: 'networkidle' })
  const t = p.getByRole('region', { name: 'Workflow figures' }); await t.waitFor()
  const f = (n) => n.toLocaleString('en-IN'), parts = ['operational', 'simulation', 'evaluation']
  for (const [name, get] of [['Conversations started', (x) => d.conversations[x]], ['Resolved', (x) => d.statuses[x].RESOLVED], ['Escalated', (x) => d.statuses[x].ESCALATED],
    ['Opted out', (x) => d.statuses[x].OPTED_OUT], ['TMS write-backs confirmed', (x) => d.writebacks[x].succeeded], ['TMS write-backs refused', (x) => d.writebacks[x].failed]]) {
    const cells = await t.getByRole('row', { name: new RegExp('^' + name) }).getByRole('cell').allTextContents()
    if (cells.join() !== parts.map((x) => f(get(x))).join()) throw new Error(`${name}: ${cells.join()}`)
  }
})
await step('overview: demo coverage equals the API and says that it is simulated', async () => {
  const r = await fetch(API + '/api/workflow/summary'); const c = (r.ok ? await r.json() : {}).coverage; if (!c) return
  await p.goto(BASE + '/', { waitUntil: 'networkidle' })
  await p.getByText(/Demo conversations are simulated.*Nobody was messaged/).waitFor()
  const f = (n) => n.toLocaleString('en-IN')
  await p.getByText(`${f(c.covered)} of ${f(c.eligible)} eligible shipments have a demo conversation`).waitFor()
  for (const [name, n] of [['Eligible', c.eligible], ['Not eligible', c.ineligible], ['Demo conversations', c.conversations], ['Demo completed', c.completed], ['Demo pending', c.pending], ['Demo escalated', c.escalated], ['Duplicate or invalid', c.duplicates + c.invalid]]) {
    const v = await p.locator('dt', { hasText: new RegExp(`^${name}$`) }).locator('xpath=following-sibling::dd').textContent()
    if (v !== f(n)) throw new Error(`${name}: ${v}, API ${n}`)
  }
  for (const [group, n] of [['resolved', c.completed], ['pending', c.pending], ['escalated', c.escalated]]) {
    const total = (await (await fetch(API + `/api/conversations?scope=simulation&group=${group}&page_size=1`)).json()).total
    if (total !== n) throw new Error(`${group}: list ${total}, card ${n}`)
  }
})
await step('conversations: the demo tab holds every simulated one, and each opens on its own shipment', async () => {
  const get = async (q) => (await fetch(API + q)).json()
  const { total } = await get('/api/conversations?scope=simulation&page_size=1'); if (!total) return
  const last = Math.ceil(total / 50), f = total.toLocaleString('en-IN')
  await p.goto(BASE + '/conversations', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: 'Demo ' + f, exact: true }).click(); await p.waitForURL(/scope=simulation/); await p.getByText('Simulated customers. Nobody was messaged.').waitFor()
  if (last > 1) await p.getByText('Page 1 of ' + last).waitFor()
  for (const group of ['Resolved', 'Pending', 'Escalated']) {
    await p.getByRole('tab', { name: group }).click(); await p.waitForLoadState('networkidle'); await p.waitForTimeout(400)
    const item = p.locator('ul li button').first(); if (!await item.count()) continue
    await item.click(); await p.waitForURL(/conversations\/\w+/); const id = p.url().match(/conversations\/(\w+)/)[1]
    const c = await get('/api/conversations/' + id), s = c.shipment; if (!s.ndr_id) return // an older API
    const row = (await get('/api/shipments?search=' + s.awb)).items[0]
    if (row.ndr_id !== s.ndr_id || row.conversation_id !== id) throw new Error('not the conversation of ' + s.awb)
    await p.getByRole('tabpanel', { name: 'Details' }).getByText(s.ndr_id).waitFor()
    if (await p.getByRole('region', { name: 'Messages' }).locator('p.break-words').count() !== c.messages.length) throw new Error('messages of ' + s.awb)
    if (await p.getByRole('region', { name: 'TMS write-back' }).locator('li').count() !== c.actions.length) throw new Error('writes of ' + s.awb)
    await p.screenshot({ path: `${OUT}/demo_${group}.png` })
  }
})
await step('shipments: date range filters the list, its last page and the CSV export alike', async () => {
  const india = (t) => new Date(new Date(t).getTime() + 5.5 * 3600e3).toISOString().slice(0, 10)
  // a day that is over: today still gets new NDRs
  const all = await (await fetch(API + `/api/shipments?page_size=1&to=${india(Date.now() - 864e5)}`)).json(); if (!all.items[0]?.workflow) return
  const day = india(all.items[0].attempted_at), q = `from=${day}&to=${day}`
  const { total } = await (await fetch(API + `/api/shipments?page_size=1&${q}`)).json()
  if (!total || total >= (await (await fetch(API + '/api/shipments?page_size=1')).json()).total) return // an older API ignores the dates
  const last = Math.ceil(total / 25)
  await p.goto(BASE + `/shipments?${q}&page=${last}`, { waitUntil: 'networkidle' })
  await p.getByText(`of ${total.toLocaleString('en-IN')} shipments · page ${last} of ${last}`).waitFor()
  if (await p.getByLabel('Failed from').inputValue() !== day) throw new Error('date field')
  const csv = await (await fetch(await p.getByRole('link', { name: 'Export CSV' }).getAttribute('href'))).text()
  if (csv.trim().split('\n').length !== total + 1) throw new Error('CSV rows ' + (csv.trim().split('\n').length - 1) + ' of ' + total)
})
const chats = [
  ['English', 'I am available tomorrow', ['evening', 'Yes, correct'], 'Re-attempt booked: confirmed'],
  ['Hinglish', 'Main online pay karunga', ['Haan, sahi hai'], 'Switched to prepaid: confirmed'],
  ['Hindi', 'शिपमेंट वापस कर दीजिए', ['हाँ, सही है'], 'RTO confirmed: confirmed'],
  ['Tamil', 'வேறு முகவரிக்கு டெலிவரி செய்யுங்கள்', ['Flat 12, Lake View Road, near City Park, 560038', 'ஆமாம்'], 'Address fixed: confirmed'],
  ['English', 'STOP', [], 'Opted out: confirmed'],
]
const nextDay = new Date(Date.now() + 864e5 + 5.5 * 3600e3).toISOString().slice(0, 10), sundayNext = new Date(nextDay + 'T00:00:00Z').getUTCDay() === 0
const noSunday = (text) => {  // run on a Saturday, "tomorrow" is a Sunday: no delivery, and the agent has to offer other days
  if (!sundayNext) throw new Error('Sunday refused, but tomorrow is ' + nextDay)
  if (!/We can come Mon \d+ \w+ or Tue \d+ \w+/.test(text)) throw new Error('no other day offered: ' + text)
}
const stopped = []  // parcels whose customer said STOP in an earlier run on this sandbox account
const openChat = async (tries = 25) => {
  await p.goto(BASE + '/chat', { waitUntil: 'networkidle' })
  await p.getByRole('main').getByRole('combobox', { name: 'NDR reason' }).selectOption('COD_NOT_READY'); await p.waitForLoadState('networkidle'); await p.waitForTimeout(500)
  await p.getByRole('button', { name: /^DLV/ }).first().click()
  const awb = new URL(p.url()).searchParams.get('awb')
  await p.getByRole('button', { name: 'Open the chat' }).click()
  const silent = p.getByText('The customer opted out. Nothing more is sent.')
  await p.getByRole('group', { name: 'Example answers' }).or(silent).waitFor({ timeout: 60000 })
  if (!(await silent.count())) return awb
  // STOP is final, in the TMS too: nothing may be sent or written, and this parcel is no longer offered. Then the next one
  const s = await (await fetch(API + '/api/shipments/' + awb)).json()
  if (!s.opted_out || !s.tms_timeline.some((e) => e.event === 'CUSTOMER_OPTED_OUT')) throw new Error(awb + ' is silent without a STOP in the TMS')
  if (s.actions.length || s.workflow.agent_message || await p.getByRole('log').locator('p.break-words').count()) throw new Error(awb + ' was contacted after a STOP')
  if (stopped.includes(awb)) throw new Error(awb + ' is offered again after a STOP')
  stopped.push(awb)
  if (tries <= 1) throw new Error('every parcel tried has a STOP')
  return openChat(tries - 1)
}
const answer = async (t) => {
  const log = p.getByRole('log').locator('p.break-words'), before = await log.count()
  await p.getByRole('button', { name: t, exact: true }).click()
  await p.waitForFunction((n) => document.querySelectorAll('[role=log] p.break-words').length > n && !document.querySelector('[role=log] [role=status]'), before + 1, { timeout: 90000 })
}
const type = async (t) => {
  const log = p.getByRole('log').locator('p.break-words'), before = await log.count()
  await p.getByLabel('Message as the customer').fill(t); await p.getByRole('button', { name: 'Send', exact: true }).click()
  await p.waitForFunction((n) => document.querySelectorAll('[role=log] p.break-words').length > n && !document.querySelector('[role=log] [role=status]'), before + 1, { timeout: 90000 })
}
if (!READ_ONLY && ![404, 405].includes((await fetch(API + '/api/shipments/x/simulation', { method: 'POST' })).status)) {
  for (const [lang, first, rest, result] of chats) await step(`customer chat, ${lang}: "${first}" -> ${result}`, async () => {
    for (let i = 0; ; i++) {
      const awb = await openChat()
      await p.getByRole('group', { name: 'Language of the examples' }).getByRole('button', { name: lang, exact: true }).click()
      await answer(first)
      const s = await (await fetch(API + '/api/shipments/' + awb)).json()
      if (!result.startsWith('Switched to prepaid') || s.payment_mode !== 'PREPAID_PENDING') break
      // an earlier run on this sandbox account switched it: the agent says so and sends no second link. Then the next parcel
      if (s.actions.length || s.tms_timeline.filter((e) => e.event === 'PAYMENT_LINK_SENT').length !== 1) throw new Error(awb + ': a second payment link')
      await p.getByRole('log').getByText('Aapka request ho chuka hai').waitFor()
      if (i > 25) throw new Error('every parcel tried is prepaid already')
    }
    if (rest.length && await p.getByText(/: confirmed$/).count()) throw new Error('written before the customer agreed')
    for (const t of rest) {
      const refused = p.getByRole('log').getByText("we don't deliver on Sundays")
      if (t === 'Yes, correct' && await refused.count()) {
        noSunday(await refused.first().innerText())
        if (await p.getByText(/: confirmed$/).count()) throw new Error('written for a Sunday')
        await type('Monday')
      }
      await answer(t)
    }
    await p.getByText(result, { exact: true }).waitFor({ timeout: 20000 })
    await p.screenshot({ path: `${OUT}/chat_${lang}_${chats.findIndex((c) => c[1] === first)}.png` })
  })
  await step('customer chat: unclear answers are asked again, then the desk gets it', async () => {
    await openChat()
    await p.getByRole('group', { name: 'Language of the examples' }).getByRole('button', { name: 'English', exact: true }).click()
    for (let i = 0; i < 3; i++) await answer('Hmm, maybe')
    await p.getByText('None. The desk takes over.').waitFor()
    await p.getByText('None. Nothing is written before the customer agrees.').waitFor()
  })
}
await step('conversations: tests are kept apart from customers', async () => {
  const r = await fetch(API + '/api/data/summary'); if (!r.ok) return
  const d = (await r.json()).conversations
  await p.goto(BASE + '/conversations', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: 'Operational ' + d.operational }).waitFor()
  await p.getByRole('button', { name: 'Evaluation ' + d.evaluation }).click(); await p.waitForURL(/scope=evaluation/); await p.waitForTimeout(600)
  const rows = await p.getByRole('region', { name: 'Conversation list' }).locator('li').count()
  if (rows !== Math.min(50, d.evaluation)) throw new Error(rows + ' rows for ' + d.evaluation)
})
await step('shipments: next page', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.getByLabel('Next page').click(); await p.waitForURL(/page=2/)
})
await step('shipment detail opens', async () => {
  await p.goto(BASE + '/shipments', { waitUntil: 'networkidle' })
  await p.locator('tbody tr td a').first().click(); await p.getByText('TMS write-backs').waitFor()
})
let convUrl, planCid
if (READ_ONLY) {  // an existing conversation that went through confirmation, chosen without writing
  const d = await (await fetch(API + '/api/conversations?page_size=50')).json()
  const c = d.items.find((i) => i.state === 'RESOLVED') || d.items[0]
  convUrl = BASE + '/conversations/' + c.id
}
// Write mode follows docs/PRODUCTION_PLAN.md step by step, all on ONE sandbox NDR this run creates (step 0).
// It never opens an existing conversation, so on production the evaluator's conversations stay untouched.
const wstep = READ_ONLY ? async (label) => log('SKIP', label, '(writes data; READ_ONLY=1)') : step
await wstep('plan step 0: create one sandbox NDR (web chat, nothing reaches a person)', async () => {
  const r = await fetch(API + '/api/sandbox/ndr', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Ops-Token': TOKEN },
    body: JSON.stringify({ reason_code: 'CUSTOMER_NOT_REACHABLE', language: 'en', customer_name: 'Pilot Check', channel: 'web' }) })
  if (!r.ok) throw new Error('sandbox NDR not created: ' + r.status)
  planCid = (await r.json()).conversation_id
  convUrl = BASE + '/conversations/' + planCid
})
await wstep('conversation: take over, desk reply, blocked promise, hand back', async () => {
  if (!planCid) throw new Error('no plan conversation (step 0 failed)')
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: 'Take over' }).click()
  await p.getByLabel('Desk reply').waitFor()
  await p.getByLabel('Desk reply').fill('We will give you a 10% discount'); await p.getByRole('button', { name: 'Send', exact: true }).click()
  await p.waitForTimeout(800)
  await p.getByLabel('Desk reply').fill('Hello, this is the NDR desk checking the console.'); await p.getByRole('button', { name: 'Send', exact: true }).click()
  await p.getByText('Hello, this is the NDR desk checking the console.').first().waitFor()
  await p.getByRole('button', { name: 'Hand back to AI' }).click(); await p.getByRole('button', { name: 'Take over' }).waitFor()
})
await wstep('conversation: simulator customer reply', async () => {
  if (!planCid) throw new Error('no plan conversation (step 0 failed)')
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.locator('summary', { hasText: 'Simulator' }).click()
  const say = async (t) => { await p.getByLabel('Customer message').fill(t); await p.getByRole('button', { name: 'Send', exact: true }).last().click() }
  await say('tomorrow evening')
  const refused = p.getByText("we don't deliver on Sundays").first()
  await refused.or(p.getByText('Just to confirm').first()).first().waitFor({ timeout: 15000 })
  if (await refused.count()) { noSunday(await refused.innerText()); await say('Monday evening') }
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
await wstep('brand save (greeting changed, then restored exactly)', async () => {
  const before = (await (await fetch(API + '/api/brands')).json()).find((x) => x.name === 'Bewakoof')
  if (!before) throw new Error('brand Bewakoof not found')
  await p.goto(BASE + '/brands', { waitUntil: 'networkidle' })
  await p.getByRole('button', { name: /Bewakoof/ }).first().click()
  const greeting = p.getByLabel('Greeting line (optional)')
  await greeting.fill('Pilot check'); await p.getByRole('button', { name: 'Save' }).click(); await p.getByText('Bewakoof saved').first().waitFor()
  await p.waitForTimeout(500)
  await greeting.fill(before.greeting || ''); await p.getByRole('button', { name: 'Save' }).click()
  await p.waitForTimeout(1000)
  const after = (await (await fetch(API + '/api/brands')).json()).find((x) => x.name === 'Bewakoof')
  const keys = ['tone', 'supported_languages', 'allowed_actions', 'greeting', 'signoff', 'voice_calls_enabled']
  const diff = keys.filter((k) => JSON.stringify(before[k]) !== JSON.stringify(after[k]))
  if (diff.length) throw new Error('brand not restored: ' + diff.join(', '))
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
  // the link re-renders just after the URL changes: wait up to 5 s for it, then fail if it still lacks the filter
  const exportLink = p.getByRole('link', { name: 'Export CSV' })
  let href = ''
  for (const until = Date.now() + 5000; Date.now() < until; await p.waitForTimeout(100)) {
    href = await exportLink.getAttribute('href')
    if (href.includes('language=ta')) break
  }
  if (!href.includes('language=ta')) throw new Error('export ignores filters: ' + href)
  const csv = await (await fetch(href)).text()
  if (!csv.startsWith('conversation_id,awb')) throw new Error('bad csv')
  await p.getByRole('button', { name: 'Clear' }).click()
  await p.getByRole('link', { name: /Escalated/ }).first().click(); await p.waitForURL(/group=escalated/)
  await p.getByRole('tab', { name: 'Escalated', selected: true }).waitFor()
})

await wstep('desk call now (simulated) is labelled as not dialled, and the attempt limit holds', async () => {
  if (!planCid) throw new Error('no plan conversation (step 0 failed)')
  await p.goto(convUrl, { waitUntil: 'networkidle' })
  await p.getByRole('tab', { name: 'details' }).click()
  const call = p.getByRole('button', { name: 'Call now (simulated)' })
  for (let i = 0; i < 2; i++) {  // VOICE_MAX_ATTEMPTS = 2 per NDR
    await call.click()
    await p.getByText('Simulated: call recorded, nothing was dialled').first().waitFor()
    await p.waitForTimeout(500)
  }
  await p.getByText('not placed (simulation)').first().waitFor()
  await call.click()
  await p.getByText(/Attempt limit reached \(2 per NDR\)/).first().waitFor()
})
await wstep('plan step 5: leave the test conversation with the desk', async () => {
  if (!planCid) throw new Error('no plan conversation (step 0 failed)')
  const r = await fetch(API + '/api/conversations/' + planCid + '/takeover', { method: 'POST', headers: { 'X-Ops-Token': TOKEN } })
  if (!r.ok || (await r.json()).mode !== 'human') throw new Error('takeover failed: ' + r.status)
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
  const tests = q.getByRole('button', { name: /^(Demo|Evaluation) [1-9]/ })  // the customer list may be empty
  if (await tests.count()) await tests.first().click()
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
  await p.getByRole('heading', { name: awb }).waitFor(); await p.getByRole('heading', { name: 'TMS write-backs' }).waitFor()
})
await p.screenshot({ path: `${OUT}/final.png` })
await browser.close()
log('\nISSUES (' + issues.length + ')'); for (const i of [...new Set(issues)]) log(' -', i)
process.exit(issues.some((i) => i.startsWith('[workflow]') || i.startsWith('[pageerror]')) ? 1 : 0)
