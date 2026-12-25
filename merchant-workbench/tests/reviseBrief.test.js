import test from 'node:test'
import assert from 'node:assert/strict'
import { buildRevision, calendarEnd } from '../src/reviseBrief.js'

test('one edit preserves the other cut, unused subtitles and existing schedule', () => {
  const text = buildRevision({ channel: 'tiktok', hook: ' What  comes next? ' })
  assert.match(text, /只改 TikTok/)
  assert.match(text, /YouTube Shorts 视频保持原样/)
  assert.match(text, /开场 "What comes next\?"/)
  assert.doesNotMatch(text, /收尾/)
  assert.match(text, /另存新版/)
  assert.match(text, /保留原有排期/)
  assert.match(text, /只做草稿，不发布/)
  const ending = buildRevision({ channel: 'youtube', cta: 'You’ll love the new look…' })
  assert.match(ending, /只改 YouTube Shorts/)
  assert.match(ending, /TikTok 视频保持原样/)
  assert.match(ending, /收尾 "You’ll love the new look…"/)
  assert.doesNotMatch(ending, /开场/)
})

test('schedule-only requests never include drafts hidden by a mode switch', () => {
  const data = { channel: 'calendar', startDate: '2027-01-04' }
  const text = buildRevision(data)
  assert.equal(text, buildRevision({ ...data, hook: 'Do not include', cta: 'Ignore this too' }))
  assert.equal(text, buildRevision({ ...data, channel: 'youtube' }))
  assert.match(text, /不重剪/)
  assert.match(text, /2027-01-04/)
  assert.match(text, /两个平台/)
  assert.doesNotMatch(text, /字幕/)
})

test('a single revision can update both captions and reschedule both channels', () => {
  const text = buildRevision({
    channel: 'youtube',
    startDate: '2027-06-09',
    hook: 'Fresh look?',
    cta: 'Choose "blue".',
  })
  assert.match(text, /开场 "Fresh look\?"/)
  assert.ok(text.includes('收尾 ' + JSON.stringify('Choose "blue".')))
  assert.match(text, /2027-06-09/)
  assert.doesNotMatch(text, /保留原有排期|不重剪/)
})

test('do not copy a blank, unsupported or unsafe revision', () => {
  for (const channel of ['tiktok', 'youtube', 'calendar', 'invalid', null]) {
    assert.throws(() => buildRevision({ channel, hook: '   ' }))
  }
  for (const field of ['cta', 'hook']) {
    for (const line of [
      'hello\nagain',
      '\ttext',
      '🥳Hey',
      'a'.repeat(73),
      '123',
      '去购买',
      'a\\b',
      'http://a',
      'www.example.com',
      '<a>',
      'a{b}',
      '`example`',
      ' +fresh',
      '@me',
      '=a',
      '-line',
      123,
    ]) {
      assert.throws(() => buildRevision({ channel: 'tiktok', [field]: line, startDate: '2027-03-22' }))
    }
    assert.doesNotThrow(() => buildRevision({ channel: 'youtube', [field]: 'a'.repeat(72) }))
  }
})

test('date bounds match the seven-day calendar and do not depend on timezone', () => {
  assert.equal(calendarEnd('2028-02-29'), '2028-03-06')
  assert.equal(calendarEnd('2027-12-31'), '2028-01-06')
  assert.equal(calendarEnd('9999-12-25'), '9999-12-31')
  assert.equal(calendarEnd('0001-01-01'), '0001-01-07')
  for (const startDate of [
    '2027-02-29',
    '2027-3-1',
    '2027-02-00',
    '0000-01-01',
    '9999-12-26',
    '2027-13-01',
    null,
    0,
  ]) {
    assert.equal(calendarEnd(startDate), '')
    assert.throws(() => buildRevision({ channel: 'youtube', hook: 'New here?', startDate }))
  }
})
