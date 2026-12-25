// Sign-in, roles, the audit log and the public demo view, in a real browser. For an ISOLATED server with an empty staff table and
//   PUBLIC_DASHBOARD=demo OPS_TOKEN=<token>     (it opens accounts and takes a conversation over)
//   BASE=http://localhost:5175 API=http://localhost:8001 OPS_TOKEN=<token> node security.mjs
import { chromium } from 'playwright-core'
import { readFileSync } from 'fs'
const { BASE = 'http://localhost:5173', API = 'http://localhost:8000', OPS_TOKEN: TOKEN = 'demo-ops-token' } = process.env
const axe = readFileSync('node_modules/axe-core/axe.min.js', 'utf8')
const browser = await chromium.launch({ channel: process.env.BROWSER || 'msedge', headless: true })
let failed = 0
const step = async (name, fn) => { try { await fn(); console.log('OK  ', name) } catch (e) { failed++; console.log('FAIL', name, '-', e.message.split('\n')[0]) } }
const must = (ok, what) => { if (!ok) throw new Error(what) }
const open = async (width = 1440) => { const c = await browser.newContext({ viewport: { width, height: 900 } }); const p = await c.newPage(); p.errors = []; p.on('pageerror', (e) => p.errors.push(e.message)); return p }
const go = (p, path) => p.goto(BASE + path, { waitUntil: 'networkidle' })
const status = async (path, headers = {}, method = 'GET') => (await fetch(API + path, { method, headers })).status
const signIn = async (p, user, password) => {
  await go(p, '/settings'); await p.getByLabel('Username').fill(user); await p.getByLabel('Password', { exact: true }).fill(password)
  await p.getByRole('button', { name: 'Sign in' }).click()
}
const choose = async (p, old, next) => {
  await p.getByText('Choose your own password').waitFor()
  await p.getByLabel('Current password').fill(old); await p.getByLabel('New password', { exact: true }).fill(next); await p.getByLabel('New password again').fill(next)
  await p.getByRole('button', { name: 'Save password' }).click(); await p.getByText(/Signed in as/).first().waitFor()
}
const sessionOf = (p) => p.evaluate(() => JSON.parse(localStorage.getItem('ndr-session') || 'null')?.token)
const secret = () => 'E2e-' + crypto.randomUUID()
const ADMIN = secret(), AGENT = secret()
const OPS = { 'X-Ops-Token': TOKEN, 'Content-Type': 'application/json' }
let agentTemporary = ''

const visitor = await open()
await step('a visitor sees the labelled demo view', async () => {
  await go(visitor, '/'); await visitor.getByText('Public demo view.').waitFor()
  must(!(await visitor.getByRole('link', { name: 'Team & Audit' }).count()), 'team page offered')
})
await step('a visitor gets no logs, audit log, accounts or sync status from the API', async () => {
  for (const p of ['/api/logs', '/api/audit', '/api/staff', '/api/sync/status']) must(await status(p) === 401, p)
  await go(visitor, '/logs'); await visitor.getByText('Sign in to see this').first().waitFor({ timeout: 15000 })
})
const admin = await open()
await step('the shared token opens the first administrator, whose password must be replaced', async () => {
  await go(admin, '/settings'); await admin.getByLabel('Ops token').fill(TOKEN); await admin.getByRole('button', { name: 'Unlock' }).click()
  await admin.getByText('Desk actions enabled in this browser').waitFor()
  await go(admin, '/team'); await admin.getByLabel('New username').fill('asha'); await admin.getByRole('button', { name: /Add account/ }).click()
  const temporary = await admin.getByRole('status').locator('code').innerText()
  await signIn(admin, 'asha', temporary); await choose(admin, temporary, ADMIN)
  must(await admin.evaluate(() => localStorage.getItem('ndr-ops-token')) === null, 'shared token kept')
})
await step('from then on the shared token cannot open accounts', async () => {
  const r = await fetch(API + '/api/staff', { method: 'POST', headers: OPS, body: JSON.stringify({ username: 'mallory', role: 'admin' }) })
  must(r.status === 403, `HTTP ${r.status}`)
})
await step('an administrator opens an account for an agent', async () => {
  await go(admin, '/team'); await admin.getByLabel('New username').fill('ravi'); await admin.getByLabel('Role', { exact: true }).selectOption('agent')
  await admin.getByRole('button', { name: /Add account/ }).click(); agentTemporary = await admin.getByRole('status').locator('code').innerText()
})
const agent = await open()
let cid
await step('the agent takes a conversation over under their own name', async () => {
  await signIn(agent, 'ravi', agentTemporary); await choose(agent, agentTemporary, AGENT)
  const made = await (await fetch(API + '/api/sandbox/ndr', { method: 'POST', headers: OPS, body: JSON.stringify({ reason_code: 'CUSTOMER_REFUSED', language: 'en' }) })).json()
  cid = made.conversation_id
  await go(agent, `/conversations/${cid}`); await agent.getByRole('button', { name: 'Take over' }).click()
  await agent.getByRole('button', { name: 'Hand back to AI' }).waitFor()
})
await step('a return needs a supervisor: not offered, and refused by the server', async () => {
  await agent.getByRole('button', { name: /Details/i }).first().click().catch(() => {})
  const option = agent.locator('option[value="rto"]'); if (await option.count()) must(await option.first().isDisabled(), 'return offered to an agent')
  const headers = { Authorization: `Bearer ${await sessionOf(agent)}`, 'Content-Type': 'application/json' }
  const r = await fetch(API + `/api/conversations/${cid}/actions`, { method: 'POST', headers, body: JSON.stringify({ action: 'rto', payload: {} }) })
  must(r.status === 403, `HTTP ${r.status}`)
  must(await status('/api/audit', headers) === 403, 'agent reads the audit log')
})
await step('a CSV report downloads with the session', async () => {
  await go(agent, '/shipments')
  const [d] = await Promise.all([agent.waitForEvent('download'), agent.getByRole('link', { name: 'Export CSV' }).click()])
  must(d.suggestedFilename() === 'shipments.csv', d.suggestedFilename())
})
await step('the audit log names the agent, for the action and for the refusal', async () => {
  await go(admin, '/team'); await admin.getByLabel('Only this username').fill('ravi')
  await admin.getByText('POST /conversations/{cid}/takeover').first().waitFor(); await admin.getByText('denied').first().waitFor()
})
const shot = (p, name) => process.argv[2] ? p.screenshot({ path: `${process.argv[2]}/${name}.png` }) : null
const simulate = (text) => fetch(API + `/api/conversations/${cid}/simulate/customer`, { method: 'POST', headers: OPS, body: JSON.stringify({ text }) }).then((r) => r.json())
await step('the AI is silent while the agent has the conversation', async () => must((await simulate('please send it back, yes')).replies.length === 0, 'the AI answered'))
const supervisor = await open()
await step('a supervisor sees who has the conversation, takes it over and hands it back', async () => {
  await go(admin, '/team'); await admin.getByLabel('New username').fill('leena'); await admin.getByLabel('Role', { exact: true }).selectOption('supervisor')
  await admin.getByRole('button', { name: /Add account/ }).click(); const temporary = await admin.getByRole('status').locator('code').innerText(), own = secret()
  await signIn(supervisor, 'leena', temporary); await choose(supervisor, temporary, own)
  await go(supervisor, `/conversations/${cid}`); await supervisor.getByText(/ravi answers this customer/).waitFor(); await shot(supervisor, 'supervisor_colleague')
  await supervisor.getByRole('button', { name: 'Take over from ravi' }).click(); await supervisor.getByText(/The AI is paused until you hand it back/).waitFor()
  await go(agent, `/conversations/${cid}`); await agent.getByText(/leena answers this customer.*A supervisor can change that/).waitFor(); await shot(agent, 'agent_locked_out')
  must(await agent.getByLabel('Desk reply').isDisabled(), 'the agent can still write')
  await supervisor.getByRole('button', { name: 'Hand back to AI' }).click(); await supervisor.getByRole('button', { name: 'Take over', exact: true }).waitFor()
  await supervisor.getByRole('tab', { name: 'timeline' }).click(); await supervisor.getByText(/leena took over from a colleague/).first().waitFor(); await supervisor.getByText(/leena returned control to the AI/).first().waitFor()
  await shot(supervisor, 'timeline_takeover_handback')
})
await step('system logs: for the supervisor, not for the agent', async () => {
  await go(supervisor, '/logs'); await supervisor.getByText('Calls shown').waitFor(); must(!(await supervisor.getByText(/does not allow this|Sign in to see/).count()), 'refused'); await shot(supervisor, 'logs_supervisor')
  await go(agent, '/logs'); await agent.getByText(/Your role \(agent\) does not allow this/).first().waitFor({ timeout: 15000 })
})
await step('a STOP and what the AI wrote are in the audit log', async () => {
  must((await simulate('STOP')).state === 'OPTED_OUT', 'not opted out')
  await go(admin, '/team'); await admin.getByText('STOP request').first().waitFor(); await admin.getByText('TMS opt_out').first().waitFor(); await shot(admin, 'audit_log')
})
await step('simulated conversations are not counted as customers', async () => {
  const get = async (q) => (await fetch(API + '/api/metrics/overview' + q, { headers: OPS })).json()
  const none = await get(''), sim = await get('?scope=simulation')
  must(!none.conversation_sources.simulator && !none.conversation_sources.eval && sim.conversations > 0, JSON.stringify(none.conversation_sources))
  await go(admin, '/'); await admin.getByText('Customers contacted', { exact: true }).waitFor(); await shot(admin, 'overview_customers')
  await go(admin, '/?scope=simulation'); await admin.getByText('Conversations opened', { exact: true }).waitFor(); must(!(await admin.getByText('Customers contacted', { exact: true }).count()), 'called customers')
})
await step('no accessibility violations and no overflow, on desktop and phone', async () => {
  for (const width of [1440, 390]) {
    await admin.setViewportSize({ width, height: 900 })
    for (const [p, path] of [[admin, '/team'], [admin, '/logs'], [admin, '/settings'], [visitor, '/settings'], [visitor, '/']]) {
      await p.setViewportSize({ width, height: 900 }); await go(p, path); await p.waitForTimeout(400); await p.evaluate(axe)
      const found = await p.evaluate(async () => (await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } })).violations.map((v) => v.id + ' ' + v.nodes[0].target))
      must(!found.length, `${path} ${width}: ${found.join(', ')}`)
      must(await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth) <= 2, `${path} overflows at ${width}`)
      if (process.argv[2]) await p.screenshot({ path: `${process.argv[2]}/${p === admin ? 'admin' : 'visitor'}${path.replace('/', '_')}_${width}.png` })
    }
  }
  await admin.setViewportSize({ width: 1440, height: 900 })
})
await step('closing the account ends the session of the agent at once', async () => {
  const token = await sessionOf(agent)
  await go(admin, '/team'); await admin.getByRole('listitem').filter({ hasText: 'ravi' }).getByRole('button', { name: 'Close account' }).click()
  await admin.getByRole('listitem').filter({ hasText: 'closed' }).waitFor()
  must(await status('/api/auth/me', { Authorization: `Bearer ${token}` }) === 401, 'session still works')
  await go(agent, '/'); await agent.getByText('Public demo view.').waitFor()
})
await step('signing out ends the session on the server too', async () => {
  const token = await sessionOf(admin)
  await go(admin, '/settings'); await admin.getByRole('button', { name: 'Sign out', exact: true }).click(); await admin.getByLabel('Username').waitFor()
  must(await status('/api/auth/me', { Authorization: `Bearer ${token}` }) === 401, 'session still works')
})
await step('no script errors', async () => { const e = [visitor, admin, agent].flatMap((p) => p.errors); must(!e.length, e.join(' | ')) })
await browser.close()
console.log(failed ? `${failed} FAILED` : 'ALL OK'); process.exit(failed ? 1 : 0)
