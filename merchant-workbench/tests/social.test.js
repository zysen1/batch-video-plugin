import test from 'node:test'
import assert from 'node:assert/strict'
import React from 'react'
import { renderToStaticMarkup } from 'react-dom/server'
import { createServer } from 'vite'
import catalog from '../data/channels.json' with { type: 'json' }
import { demo } from '../src/domain.js'
import { operationDraft } from '../src/operations.js'

const server = await createServer({
  configFile: false,
  appType: 'custom',
  server: { middlewareMode: true, watch: null, hmr: false, ws: false },
  optimizeDeps: { noDiscovery: true },
})
const { default: Social } = await server.ssrLoadModule('/src/Social.jsx')
await server.close()

function render(market, state, product = demo) {
  return renderToStaticMarkup(React.createElement(Social, { product, market, state }))
}

test('Shorts uses official channel setup, permission and upload links', () => {
  const channels = catalog.channels.filter((c) => c.id === 'youtube')
  assert.equal(channels.length, 1)
  const [channel] = channels
  assert.equal(channel.name, 'YouTube Shorts')
  assert.equal(channel.signup, 'https://www.youtube.com/channel_switcher')
  assert.equal(channel.console, 'https://studio.youtube.com/')
  for (const key of ['docs', 'policy', 'createGuide', 'uploadGuide', 'linksGuide']) {
    assert.equal(new URL(channel[key]).origin, 'https://support.google.com')
  }
  assert.match(channel.docs, /9481328/)
  assert.match(channel.policy, /11585688/)
  assert.match(channel.rules.join(''), /编辑者（受限）/)
  assert.equal(channel.steps.length, 3)
})

test('Shorts restores the chosen market, checkmarks, local copy and SKU calendar without exposing other channels', () => {
  const state = {
    channel_vela_US: 'youtube',
    account_US_youtube: { handle: '@brand-shorts', owner: 'Test Team', checks: [true, false, true] },
    draft_vela_US_youtube: { title: 'Custom heading', description: 'Custom body' },
    schedule_vela_US_youtube: { '2026-04-18': { title: 'Shorts video one', phase: '待制作' } },
    schedule_vela_US_tiktok: { '2026-04-18': { title: 'TikTok private draft' } },
  }
  const html = render('US', state)
  assert.match(html, /@brand-shorts/)
  assert.match(html, /2 \/ 3/)
  assert.match(html, /Custom heading/)
  assert.match(html, /Custom body/)
  assert.match(html, /Shorts video one/)
  assert.match(html, /频道追踪与复盘/)
  assert.match(html, /网址不可点击/)
  assert.doesNotMatch(html, /TikTok private draft/)
  assert.doesNotMatch(render('DE', { ...state, channel_vela_DE: 'youtube' }), /@brand-shorts|Custom heading|Shorts video one/)
  const other = render('US', { ...state, channel_other_US: 'youtube' }, { ...demo, id: 'other' })
  assert.match(other, /@brand-shorts/)
  assert.doesNotMatch(other, /Custom heading|Shorts video one/)
  assert.match(render('US', { ...state, channel_vela_US: '__proto__' }), /TikTok private draft/)
})

test('Shorts reuses local operating drafts for all four markets', () => {
  for (const market of ['US', 'GB', 'DE', 'JP']) {
    const html = render(market, { ['channel_vela_' + market]: 'youtube' })
    const [title, ...body] = operationDraft(demo, market, 'youtube').split('\n')
    assert.ok(title && Array.from(title).length <= 100)
    assert.ok(body.join('').trim())
    assert.ok(html.includes(title.replaceAll('&', '&amp;').replaceAll("'", '&#x27;')), market)
    assert.match(html, /Shorts 说明/)
  }
})
