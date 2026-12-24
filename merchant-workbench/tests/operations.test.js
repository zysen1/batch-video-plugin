import test from 'node:test'
import assert from 'node:assert/strict'
import { demo, markets } from '../src/domain.js'
import {
  channels,
  editDay,
  freezeWeek,
  instant,
  marketDay,
  metricNames,
  operationDraft,
  operationsCSV,
  operationsICS,
  planWeek,
  publicLink,
  review,
  shiftDay,
  splitShortsCopy,
  weekStart,
} from '../src/operations.js'

const first = '2026-12-28'
const week = (state = {}, selected = '') => planWeek(demo, 'US', state, selected, first)
const fresh = week()
const iso = (...args) => new Date(instant(...args)).toISOString()

test('Four markets get a complete seven-day calendar, with no invented results or publication', () => {
  for (const market of Object.keys(markets)) {
    const days = planWeek(demo, market, {}, 'MY DRAFT', first)
    assert.equal(days.length, 7)
    assert.equal(days[6].date, '2027-01-03')
    assert.deepEqual(new Set(days.map((d) => d.channel)), new Set(Object.keys(channels)))
    assert.equal(days[0].copy, 'MY DRAFT')
    assert.notEqual(days[6].copy, days[0].copy)
    for (const day of days) {
      assert.ok(day.copy && day.at && day.next && day.title)
      assert.ok(day.checks.length > 0 && day.checks.every((c) => c.label && !c.checked))
      assert.equal(day.done, false)
      assert.equal(day.link, '')
      assert.deepEqual(
        day.metrics,
        metricNames(day.channel).map(() => ''),
      )
      assert.equal(review(day).summary, '')
    }
    assert.match(days[1].copy, /VELA/)
    assert.match(days[4].copy, /VELA/)
    assert.doesNotMatch(days[3].copy, /https?:\/\//)
  }
})

test('Only the operator’s public details can appear in automatic drafts', () => {
  const product = {
    ...demo,
    id: 'gift',
    name: '内部代号',
    enName: 'Lamp',
    brand: 'KIRI',
    facts: '14 cm\n成本 888\ncost $77\nhttps://x.test/private',
    url: 'https://x.test/lamp?access_token=private',
    audience: 'SECRET',
  }
  for (const market of Object.keys(markets)) {
    for (const day of planWeek(product, market, {}, '', first)) {
      assert.doesNotMatch(day.copy, /成本|888|77|SECRET|private|VELA|内部代号/)
      assert.match(day.copy, /Lamp/)
    }
  }
  assert.match(operationDraft({ ...product, enName: '' }, 'DE', 'amazon'), /\[Produktname\]/)
  assert.match(operationDraft(product, 'US', 'reddit'), /I sell Lamp/)
})

test('Shorts separates title and description and omits unverified links from the channel CTA', () => {
  const product = {
    ...demo,
    id: 'shorts',
    enName: 'Desk Lamp',
    facts: '16 cm\nwww.example.org/lamp\ncost $18\ncontact@example.org\nshop.example.org/buy',
    url: 'https://example.org/lamp',
  }
  const copy = operationDraft(product, 'US', 'youtube', 'Unrelated TikTok post')
  const { title, description } = splitShortsCopy(copy)
  assert.match(title, /Desk Lamp/)
  assert.match(description, /16 cm/)
  assert.match(description, /channel profile/)
  assert.doesNotMatch(copy, /example|http|cost|TikTok/)
  assert.equal(copy, [title, description].join('\n\n'))
  assert.deepEqual(splitShortsCopy(' Title\r\n\r\n Line 1\r\nLine 2 '), {
    title: 'Title',
    description: 'Line 1\nLine 2',
  })
  assert.deepEqual(splitShortsCopy('\nOnly description'), { title: '', description: 'Only description' })
  const long = operationDraft({ ...product, enName: '🔆'.repeat(150) }, 'US', 'youtube')
  assert.equal(Array.from(splitShortsCopy(long).title).length, 100)
})

test('Saved day seven TikTok work and new Shorts drafts stay independent after a reload', () => {
  const old = {
    copy: 'Second take',
    time: '15:12',
    checks: [true, false],
    metrics: ['5', '0', ''],
    done: true,
  }
  const date = fresh[6].date
  for (const channel of [undefined, 'tiktok']) {
    const state = { start: first, entries: { [date]: { channel, tiktok: old } } }
    const legacy = week(state)[6]
    assert.equal(legacy.alternate, true)
    assert.equal(legacy.copy, old.copy)
    assert.equal(legacy.channel, 'tiktok')
    const migrated = editDay(state, first, legacy, { channel: 'youtube' })
    const shorts = week(migrated)[6]
    assert.equal(shorts.channel, 'youtube')
    assert.equal(shorts.done, false)
    assert.notEqual(shorts.copy, legacy.copy)
    assert.deepEqual(shorts.metrics, ['', '', ''])
    const draft = editDay(migrated, first, shorts, { copy: 'My Shorts title\n\nMy description' })
    const restored = editDay(draft, first, shorts, { channel: 'tiktok' })
    assert.deepEqual(week(JSON.parse(JSON.stringify(restored)))[6], legacy)
    assert.equal(planWeek(demo, 'US', state, '', '2027-01-04')[6].channel, 'youtube')
  }
})

test('Publishing slots use market dates and reject missing local times while choosing the first repeated time', () => {
  const newYear = Date.parse('2026-12-31T20:00Z')
  assert.equal(marketDay('US', newYear), '2026-12-31')
  assert.equal(marketDay('JP', newYear), '2027-01-01')
  assert.equal(iso('US', '2026-03-07', '19:30'), '2026-03-08T00:30:00.000Z')
  assert.equal(iso('US', '2026-03-08', '19:30'), '2026-03-08T23:30:00.000Z')
  assert.equal(instant('US', '2026-03-08', '02:10'), null)
  assert.equal(instant('GB', '2026-03-29', '01:15'), null)
  assert.equal(instant('DE', '2026-03-29', '02:30'), null)
  assert.equal(iso('DE', '2026-10-25', '02:30'), '2026-10-25T00:30:00.000Z')
  assert.equal(iso('JP', '2026-01-01', '00:00'), '2025-12-31T15:00:00.000Z')
  assert.equal(instant('US', '2026-01-01', '24:00'), null)
  assert.equal(instant('US', '2026-02-29', '00:00'), null)
  assert.equal(shiftDay('2028-02-28', 1), '2028-02-29')
})

test('Daily edits survive serialization, switching channels, changing products and moving between weeks', () => {
  const edited = {
    time: '11:15',
    link: 'https://example.com/live',
    copy: 'Seller changes',
    checks: [true, false],
    metrics: ['5', '1', '0'],
    done: true,
  }
  let state = editDay({}, first, fresh[0], edited)
  const before = JSON.stringify(state)
  state = editDay(state, first, week(state)[0], { channel: 'shopify' })
  const shop = week(state)[0]
  assert.equal(shop.channel, 'shopify')
  assert.equal(shop.done, false)
  assert.equal(shop.link, '')
  assert.doesNotMatch(shop.copy, /Seller changes/)
  state = editDay(state, first, shop, { copy: 'Shop own draft' })
  state = editDay(state, first, week(state)[0], { channel: 'tiktok' })
  const restored = week(JSON.parse(JSON.stringify(state)), 'a later draft')
  assert.deepEqual(restored, week(JSON.parse(before)))
  assert.equal(restored[0].copy, edited.copy)
  assert.equal(restored[0].checks[0].checked, true)
  assert.equal(restored[0].done, true)
  assert.equal(weekStart(state, '2027-01-03'), first)
  assert.equal(weekStart(state, '2027-01-04'), '2027-01-04')
  assert.equal(weekStart(state, '2026-12-27'), '2026-12-21')
  assert.equal(weekStart({ start: 'not-a-date' }, first), first)
  const next = planWeek(demo, 'US', state, 'Next launch', '2027-01-04')
  assert.equal(next[0].copy, 'Next launch')
  assert.equal(next[0].done, false)
})

test('A user-edited empty draft stays empty. An export, link or completion locks the selected copy.', () => {
  const days = week({}, 'Approved by seller')
  assert.equal(week(editDay({}, first, days[0], { copy: '' }), 'Another')[0].copy, '')
  for (const patch of [{ done: true }, { metrics: ['1', '', ''] }, { link: 'https://example.com/p' }]) {
    assert.equal(week(editDay({}, first, days[0], patch), 'Another')[0].copy, 'Approved by seller')
  }
  assert.deepEqual(week(freezeWeek({}, days), 'Another'), days)
})

test('Public links are HTTPS and exclude embedded credentials and login parameters', () => {
  for (const value of [
    '',
    'not a URL',
    'javascript:alert(1)',
    'http://example.org',
    'https://x:y@example.org',
    'https://example.org?%74oken=test',
    'https://example.org#access_token=abc',
  ]) {
    assert.equal(publicLink(value), '')
  }
  assert.equal(
    publicLink(' https://shop.example/item?utm_campaign=release '),
    'https://shop.example/item?utm_campaign=release',
  )
})

test('Individual reviews distinguish zero and missing fields and use each channel’s actual funnel', () => {
  const stats = (channel, ...metrics) => review({ channel, metrics, next: 'next' })
  assert.match(stats('tiktok', '0', '', '').next, /公开/)
  assert.equal(stats('tiktok', '100', '', '').summary, '')
  assert.equal(stats('tiktok', '100', '0', '').summary, '点击率 0%')
  assert.match(stats('x', '100', '3', '0').next, /归因/)
  assert.equal(stats('facebook', '200', '20', '5').summary, '点击率 10% · 点击下单率 25%')
  assert.equal(stats('shopify', '200', '20', '5').summary, '加购率 10% · 下单率 2.5%')
  assert.match(stats('shopify', '120', '5', '0').next, /结账/)
  assert.equal(stats('amazon', '50', '5').summary, '每百次访问 10 单')
  assert.equal(stats('reddit', '50', '0').summary, '有效回复 0 条')
  assert.deepEqual(metricNames('youtube'), ['播放量', '点赞数', '新增订阅'])
  assert.equal(stats('youtube', '100', '10', '2').summary, '点赞率 10% · 订阅转化率 2%')
  assert.equal(stats('youtube', '100', '', '2').summary, '订阅转化率 2%')
  assert.match(stats('youtube', '100', '0', '0').next, /频道主页/)
  assert.equal(stats('youtube', '0', '3', '1').invalid, true)
  assert.equal(stats('reddit', '0', '2').invalid, true)
  assert.equal(stats('x', '1.2', '1', '').invalid, true)
  assert.equal(stats('shopify', '100', '120', '5').invalid, true)
})

test('CSV preserves line breaks, escaping, manual statuses and empty vs zero metrics', () => {
  const product = { ...demo, sku: '-4+5' }
  const days = week(
    editDay({}, first, fresh[0], { copy: '  =1+1\n"Draft"', metrics: ['50', '0', ''], done: true }),
  )
  const csv = operationsCSV(product, 'US', days)
  assert.ok(csv.startsWith('\ufeff'))
  assert.ok(csv.includes('"\u0027-4+5"'))
  assert.ok(csv.includes('"\u0027  =1+1\n""Draft"""'))
  assert.ok(csv.includes('"已完成","","播放量","50","链接点击","0","归因订单","","点击率 0%"'))
  assert.equal(csv.match(/America\/New_York/g).length, 7)
})

test('ICS encodes only pending events, folds UTF-8 at 75 bytes and safely escapes field text', () => {
  const testCopy = '文案🫧'.repeat(23) + '\r\nBEGIN:VEVENT\nx;y,z\\'
  let state = editDay({}, first, fresh[0], { copy: testCopy })
  state = editDay(state, first, fresh[1], { done: true })
  const days = week(state)
  const ics = operationsICS(demo, 'US', days, Date.UTC(2026, 0, 1))
  assert.ok(ics.endsWith('END:VCALENDAR\r\n'))
  for (const line of ics.split('\r\n')) assert.ok(Buffer.byteLength(line) <= 75)
  const unfolded = ics.replaceAll('\r\n ', '')
  assert.equal(unfolded.match(/^BEGIN:VEVENT$/gm).length, 6)
  assert.equal(new Set(unfolded.match(/^UID:.+$/gm)).size, 6)
  assert.ok(unfolded.includes('DTSTART:20261229T003000Z'))
  assert.ok(unfolded.includes('DTEND:20261229T010000Z'))
  assert.ok(unfolded.includes('文案🫧'.repeat(23) + '\\nBEGIN:VEVENT\\nx\\;y\\,z\\\\'))
  assert.throws(() => operationsICS(demo, 'US', [{ ...days[0], at: null }]), /当地时间/)
})
