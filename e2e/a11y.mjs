// Accessibility audit: axe-core (WCAG 2.0/2.1 A and AA rules) on every page, desktop and phone.
import { chromium } from 'playwright-core'
import { readFileSync } from 'fs'
const BASE = process.env.BASE || 'http://localhost:5173'
const API = process.env.API || 'http://localhost:8000'
const axe = readFileSync('node_modules/axe-core/axe.min.js', 'utf8')
const api = async (p) => (await (await fetch(API + p)).json())
const conv = (await api('/api/conversations?page_size=1')).items[0].id
const awb = (await api('/api/shipments?page_size=1')).items[0].awb
const ROUTES = ['/', '/shipments', `/shipments/${awb}`, '/chat', `/chat?awb=${awb}`, '/conversations', `/conversations/${conv}`, '/agent', '/analytics', '/brands', '/logs', '/settings']
const browser = await chromium.launch({ channel: process.env.BROWSER || 'msedge', headless: true })  // msedge | chrome
const found = new Map()
for (const [vpName, vp] of [['desktop', { width: 1440, height: 900 }], ['phone', { width: 390, height: 844 }]]) {
  const ctx = await browser.newContext({ viewport: vp })
  const p = await ctx.newPage()
  for (const r of ROUTES) {
    await p.goto(BASE + r, { waitUntil: 'networkidle' }); await p.waitForTimeout(500)
    await p.evaluate(axe)  // not a script tag: the console's content security policy refuses those
    const res = await p.evaluate(async () => await window.axe.run(document, { runOnly: { type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'] } }))
    for (const v of res.violations) {
      const k = `${v.impact} | ${v.id} | ${v.help}`
      const e = found.get(k) || { pages: new Set(), nodes: [] }
      e.pages.add(`${vpName} ${r.replace(/[0-9a-f]{20,}|DLVS\w+/, ':id')}`)
      for (const n of v.nodes.slice(0, 2)) if (e.nodes.length < 4) e.nodes.push(n.target.join(' ') + '  ' + (n.failureSummary || '').split('\n')[1]?.trim())
      found.set(k, e)
    }
  }
  await ctx.close()
}
await browser.close()
if (!found.size) console.log('NO VIOLATIONS on', ROUTES.length * 2, 'page views')
for (const [k, e] of found) { console.log(k); console.log('   pages:', [...e.pages].join(', ')); for (const n of e.nodes) console.log('   -', n.slice(0, 220)) }
process.exit(found.size ? 1 : 0)
