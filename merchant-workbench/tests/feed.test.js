import test from 'node:test'
import assert from 'node:assert/strict'
import {fetchLive, searchLinks, suggestVisual} from '../src/feed.js'

function videos(...titles) {
  return Response.json({list: titles.map((title, index) => ({
    title, id: 'demo' + index + title.length, created_time: 1735689600, views_total: 1200, explicit: false
  }))})
}

test('Browser feeds preserve source, scope, original time, metric and visual evidence', async t => {
  const mock = t.mock.method(globalThis, 'fetch', async (url, opts) => {
    assert.equal(opts.credentials, 'omit')
    const {hostname, searchParams} = new URL(url)
    if (hostname === 'public.api.bsky.app') {
      return Response.json({trends: [{topic: 'a', displayName: 'Hiking in Europe', link: '//bad.example/',
        postCount: 0, startedAt: '2026-01-01T03:00:00+03:00'}]})
    }
    assert.equal(hostname, 'api.dailymotion.com')
    switch (searchParams.get('search')) {
      case 'bungee jumping': return videos('Bungee jump in May', 'Bungee Jump goes wrong', 'Bungee Cord Battery')
      case 'car stunt': return videos('Car stunt over the river', 'Car stunt level 50')
      case 'video transition': return videos('Smooth transition', 'Transition to clean energy')
      default:
        assert.equal(searchParams.get('country'), 'gb')
        return videos('Hiking with friends', 'Hiking with friends')
    }
  })
  const report = await fetchLive('gb')
  assert.equal(mock.mock.callCount(), 5)
  assert.equal(report.items.length, 5)
  assert.ok(report.sources.every(s => s.ok && s.count === 1))
  const sample = report.items.find(i => i.visual === '蹦极回弹')
  assert.equal(sample.market, 'GLOBAL')
  assert.deepEqual(sample.matched, ['Bungee'])
  assert.equal(sample.metric, '1,200 播放')
  assert.equal(sample.published_at, '2025-01-01T00:00:00Z')
  const social = report.items.find(i => i.kind === 'social')
  assert.equal(social.metric, '0 帖')
  assert.equal(new URL(social.url).hostname, 'bsky.app')
  assert.equal(social.published_at, '2026-01-01T00:00:00Z')
  assert.equal(report.items.find(i => i.source === 'Dailymotion').market, 'GB')
})

test('Browser localized searches keep direct links usable during partial failure', async t => {
  t.mock.method(globalThis, 'fetch', async url => {
    const term = new URL(url).searchParams.get('search')
    if (term === 'バンジージャンプ') return new Response('', {status: 429})
    return videos('Bungee jumping downtown', 'Wrong result')
  })
  const report = await fetchLive('JP', ' 蹦极 ')
  assert.equal(report.search_term, 'バンジージャンプ')
  assert.equal(report.sources.length, 2)
  assert.match(report.sources[0].error, /429/)
  assert.equal(report.items.length, 1)
  assert.ok(report.links.some(link => link.name === 'Reddit'))
  const direct = searchLinks('DE', '转场').find(r => r.name === 'X')
  assert.equal(new URL(direct.url).searchParams.get('q'), 'Video Übergang')
  assert.throws(() => searchLinks('INVALID'))
  assert.equal(suggestVisual('スキー事故').visual, '')
  assert.equal(suggestVisual('New ski resort').visual, '雪线切换')
  assert.equal(suggestVisual('Trickier').visual, '')
  assert.equal(suggestVisual('What I Think About When I Think About Christmas | Movie clip').visual, '')
  assert.equal(suggestVisual('A holiday gift for the whole family').visual, '')
  assert.equal(suggestVisual('Holiday gift unboxing').visual, '一镜开箱')
})

test('Browser timeout and unavailable data never produce simulated records', async t => {
  t.mock.method(globalThis, 'setTimeout', (cb, ms) => {
    assert.equal(ms, 5500)
    queueMicrotask(cb)
  })
  t.mock.method(globalThis, 'fetch', async (_, {signal}) =>
    new Promise((resolve, reject) => signal.addEventListener('abort', () => reject(signal.reason))))
  const report = await fetchLive('US', '蹦极')
  assert.equal(report.items.length, 0)
  assert.equal(report.sources[0].error, '请求超时')
  assert.equal(report.sources[0].ok, false)
})
