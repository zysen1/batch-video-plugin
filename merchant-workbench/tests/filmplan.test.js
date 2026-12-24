import test from 'node:test'
import assert from 'node:assert/strict'
import { demo } from '../src/domain.js'
import {
  bindFilm,
  editDay,
  filmCopy,
  filmSlot,
  freezeWeek,
  operationsCSV,
  operationsICS,
  planWeek,
  splitShortsCopy,
} from '../src/operations.js'

const first = '2026-12-28'
const before = Date.parse(first)
const week = (state = {}, ad = '') => planWeek(demo, 'US', state, ad, first)
const film = {
  filename: 'ORBIT-6s.mp4',
  madeAt: '2026-12-24T06:00:00Z',
  channel: 'tiktok',
  hook: 'Ready for touchdown?',
  label: 'ORBIT',
  cta: 'Explore it',
  scene: '火箭回收',
  seconds: 6,
}
const bind = (state, day, f = film, ad = '') => bindFilm(state, first, day, f, ad, before)

test('A clip can be assigned to the intended channel and exported without server paths or bytes', () => {
  for (const channel of ['tiktok', 'x', 'facebook', 'reddit']) {
    const draft = { ...film, channel, filename: '/private/ORBIT-6s.mp4', blob: 'unused' }
    const days = week()
    const { day } = filmSlot(days, draft, first, before)
    assert.equal(day.channel, channel)
    const state = bind({}, day, draft)
    const planned = week(JSON.parse(JSON.stringify(state)))
    const slot = filmSlot(planned, draft, first, before)
    assert.ok(slot.bound)
    assert.equal(slot.day.done, false)
    assert.equal(slot.day.film.filename, film.filename)
    if (channel === 'reddit') assert.match(slot.day.copy, /I sell .*short video/)
    else assert.equal(slot.day.copy, 'Ready for touchdown?\nORBIT\nExplore it')
    assert.doesNotMatch(slot.day.checks[0].label, /竖屏/)
    assert.doesNotMatch(JSON.stringify(state), /private|unused/)
    assert.deepEqual(week(freezeWeek(state, planned)), planned)
    assert.match(operationsCSV(demo, 'US', planned), /"成片文件名"/)
    assert.match(operationsCSV(demo, 'US', planned), /ORBIT-6s.mp4/)
    assert.ok(operationsICS(demo, 'US', planned).replaceAll('\r\n ', '').includes(film.filename))
  }
  assert.doesNotMatch(operationsCSV(demo, 'US', week()), /成片文件名/)
  assert.equal(filmSlot(week(), undefined, first, before), null)
  assert.equal(filmSlot(week(), { ...film, channel: 'amazon' }, first, before), null)
  assert.equal(filmCopy({ ...film, hook: ' ORBIT ', cta: '' }), 'ORBIT')
})
test('Reddit video feedback is localized and preserves prior edits and older filenames', () => {
  const reddit = { ...film, channel: 'reddit' }
  for (const [market, video] of Object.entries({
    US: /short video/,
    GB: /short video/,
    DE: /Video/,
    JP: /動画/,
  })) {
    const day = (state) => planWeek(demo, market, state, '', first)[3]
    const photo = day({})
    assert.match(photo.copy, /photo|Foto|写真/)
    const assigned = bind({}, photo, reddit)
    const planned = day(assigned)
    assert.match(planned.copy, video)
    assert.doesNotMatch(planned.copy, /photo|Foto|写真|https?:/)
    assert.equal(planned.film.filename, film.filename)
    assert.equal(day(editDay(assigned, first, planned, { film: null })).copy, photo.copy)
    for (const copy of ['', 'My existing post']) {
      const edited = editDay({}, first, photo, { copy })
      assert.equal(day(bind(edited, day(edited), reddit)).copy, copy)
    }
  }
})
test('Shorts keeps the film title, a localized profile CTA and the video checklist across exports', () => {
  const clip = { ...film, channel: 'youtube', cta: 'Shop at https://example.com/fake' }
  for (const [market, cta] of Object.entries({
    US: /channel profile/,
    GB: /channel profile/,
    DE: /Kanalprofil/,
    JP: /チャンネル/,
  })) {
    const days = (state) => planWeek(demo, market, state, '', first)
    const { day } = filmSlot(days({}), clip, first, before)
    assert.equal(day.channel, 'youtube')
    assert.equal(day.date, '2027-01-03')
    const checked = editDay({}, first, day, { checks: [true, true] })
    const assigned = bind(checked, days(checked)[6], clip)
    const planned = days(JSON.parse(JSON.stringify(assigned)))
    const slot = filmSlot(planned, clip, day.date, before)
    assert.ok(slot.bound)
    assert.match(slot.day.title, /YouTube Shorts/)
    assert.ok(slot.day.checks.every((c) => !c.checked))
    assert.match(slot.day.checks[1].label, /频道主页/)
    const { title, description } = splitShortsCopy(slot.day.copy)
    assert.equal(title, 'Ready for touchdown? | ORBIT')
    assert.match(description, cta)
    assert.doesNotMatch(slot.day.copy, /https?:|Shop at/)
    assert.equal(slot.day.film.filename, film.filename)
    assert.deepEqual(days(freezeWeek(assigned, planned)), planned)
    for (const output of [
      operationsCSV(demo, market, planned),
      operationsICS(demo, market, planned).replaceAll('\r\n ', ''),
    ]) {
      assert.match(output, /YouTube Shorts/)
      assert.ok(output.includes(film.filename) && output.includes(title))
      assert.match(output, cta)
    }
    for (const copy of ['', 'Approved title\n\nApproved description']) {
      const prior = editDay({}, first, day, { copy })
      assert.equal(days(bind(prior, days(prior)[6], clip))[6].copy, copy)
    }
  }
})
test('Slot choice skips past, completed, linked and occupied dates and keeps the original date on repeat', () => {
  // Existing plans can have two TikTok dates, including the legacy day seven.
  const initial = editDay({}, first, week()[6], { channel: 'tiktok' })
  const days = week(initial)
  assert.equal(filmSlot(days, film, days[6].date, before).day, days[6])
  assert.equal(filmSlot(days, film, first, days[0].at + 1000).day, days[6])
  for (const patch of [
    { done: true },
    { link: 'https://example.com/1' },
    { film: { ...film, madeAt: 'another' } },
  ]) {
    const state = editDay(initial, first, days[0], patch)
    assert.equal(filmSlot(week(state), film, first, before).day.date, days[6].date)
    assert.equal(bind(state, week(state)[0]), state)
  }
  const state = bind(initial, days[0])
  assert.equal(filmSlot(week(state), film, days[6].date, before).day.date, first)
  assert.equal(bind(state, week(state)[0]), state)
  assert.equal(bind(state, week(state)[1]), state)
  assert.equal(filmSlot(days, film, first, days[6].at + 1).day, undefined)
})
test('Manual drafts, intentional blanks and adopted ad copy survive, with assignments scoped by channel', () => {
  for (const copy of ['Approved by merchant', '']) {
    const edited = editDay({}, first, week()[0], { copy })
    const assigned = bind(edited, week(edited)[0])
    assert.equal(week(assigned)[0].copy, copy)
    const shop = editDay(assigned, first, week(assigned)[0], { channel: 'shopify' })
    assert.equal(week(shop)[0].film, null)
    assert.doesNotMatch(operationsCSV(demo, 'US', week(shop)), /ORBIT-6s.mp4/)
    const restored = editDay(shop, first, week(shop)[0], { channel: 'tiktok' })
    assert.equal(week(restored)[0].film.filename, film.filename)
    const unbound = editDay(restored, first, week(restored)[0], { film: null })
    assert.equal(week(unbound)[0].copy, copy)
    assert.equal(week(unbound)[0].film, null)
  }
  const ad = 'Approved ad copy'
  const state = bind({}, week({}, ad)[0], film, ad)
  assert.equal(week(state)[0].copy, ad)
  const unsafeName = bind({}, week()[0], { ...film, filename: '=1+1.mp4' })
  assert.ok(operationsCSV(demo, 'US', week(unsafeName)).includes("'=1+1.mp4"))
})
test('A prior photo approval cannot certify video rights, and removing a clip restores untouched checks', () => {
  const xFilm = { ...film, channel: 'x' }
  const checked = editDay({}, first, week()[2], { checks: [true, false] })
  const assigned = bind(checked, week(checked)[2], xFilm)
  assert.equal(week(assigned)[2].checks[0].checked, false)
  const filmReviewed = editDay(assigned, first, week(assigned)[2], { checks: [false, true] })
  assert.deepEqual(
    week(filmReviewed)[2].checks.map((c) => c.checked),
    [false, true],
  )
  const unbound = editDay(filmReviewed, first, week(filmReviewed)[2], { film: null })
  assert.deepEqual(
    week(unbound)[2].checks.map((c) => c.checked),
    [true, false],
  )
})
