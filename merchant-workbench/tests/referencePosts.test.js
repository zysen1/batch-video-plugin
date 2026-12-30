import test from 'node:test'
import assert from 'node:assert/strict'
import { referencePosts } from '../src/referencePosts.js'

const clip = 'Zc13_wxYW01'
const watch = 'https://www.youtube.com/watch?v=' + clip
const short = 'https://www.youtube.com/shorts/' + clip
const tiktok = 'https://www.tiktok.com/@team/video/7130000123456789012'

test('accepts empty input and normalizes public links across the six supported channels', () => {
  assert.deepEqual(referencePosts(), [])
  assert.deepEqual(referencePosts('  \r\n\n'), [])
  const text = [
    '  HTTPS://M.TIKTOK.COM/@team/video/7130000123456789012/?lang=en  ',
    'https://youtu.be/' + clip + '?si=tracking#t=3',
    'https://instagram.com/reels/Mat8_wo3/?igsh=tracking',
    'https://m.facebook.com/Acme.Trade/posts/pfbidABCdef123456?fbclid=track',
    'https://www.pinterest.co.uk/pin/acme-tools--1234567890/?source=track',
    'https://old.reddit.com/r/tools/comments/1abc123/useful_tips/?ref=track',
  ].join('\r\n')
  const posts = [
    { platform: 'TikTok', url: tiktok },
    { platform: 'YouTube', url: watch },
    { platform: 'Instagram', url: 'https://www.instagram.com/reel/Mat8_wo3/' },
    { platform: 'Facebook', url: 'https://www.facebook.com/Acme.Trade/posts/pfbidABCdef123456' },
    { platform: 'Pinterest', url: 'https://www.pinterest.com/pin/1234567890/' },
    { platform: 'Reddit', url: 'https://www.reddit.com/r/tools/comments/1abc123/' },
  ]
  assert.deepEqual(referencePosts(text), posts)
  assert.deepEqual(referencePosts(posts.map((p) => p.url).join('\n')), posts)
})

test('resolves Facebook story, watch, reel and video links and retains only necessary fields', () => {
  const paths = [
    'story.php?story_fbid=99887777&id=1234567&fbclid=a',
    'permalink.php?id=1234567&story_fbid=99887777',
    'watch/?v=99887766&from=feed',
    'reel/99887766/',
    'Acme/videos/1234567/',
    'reel/1234567890123456/',
  ]
  const result = referencePosts(paths.map((p) => 'https://facebook.com/' + p).join('\n'), ['Facebook'])
  assert.deepEqual(
    result.map((p) => p.url),
    [
      'https://www.facebook.com/permalink.php?story_fbid=99887777&id=1234567',
      'https://www.facebook.com/watch/?v=99887766',
      'https://www.facebook.com/Acme/videos/1234567',
      'https://www.facebook.com/reel/1234567890123456',
    ],
  )
})

test('deduplicates by platform and post ID without overwriting the first post format', () => {
  const result = referencePosts(
    [
      short,
      watch + '&t=5#comments',
      'https://youtu.be/' + clip,
      'https://instagram.com/p/' + clip,
      'https://www.instagram.com/reel/' + clip,
      tiktok,
      tiktok.replace('@team', '@team2'),
      'https://pinterest.jp/pin/12345/',
      'https://pinterest.de/pin/product--12345',
    ].join('\r'),
  )
  assert.deepEqual(
    result.map((p) => p.url),
    [short, 'https://www.instagram.com/p/' + clip + '/', tiktok, 'https://www.pinterest.com/pin/12345/'],
  )
})

test('does not silently expand the selected networks and reports original line numbers', () => {
  assert.throws(() => referencePosts(watch + '\r\n  \r\n' + tiktok, ['YouTube']), /第 3 行.*TikTok.*选择/)
  assert.throws(() => referencePosts(watch, ['TikTok']), /第 1 行.*YouTube.*选择/)
  for (const networks of [[], null, 'YouTube', ['Bogus'], ['YouTube', 'unknown']])
    assert.throws(() => referencePosts(watch, networks), /热点平台/)
  for (const text of [null, 3, [watch], {}]) assert.throws(() => referencePosts(text), /原帖/)
})

test('applies twelve-post limit after deduplication, with no silent truncation', () => {
  const lines = Array.from({ length: 12 }, (_, i) => 'https://youtu.be/AbcDef' + String(i).padStart(5, '0'))
  lines.push(lines[0] + '?si=share')
  assert.equal(referencePosts(lines.join('\n')).length, 12)
  assert.throws(() => referencePosts([...lines, watch].join('\n')), /第 14 行.*12 条/)
})

test('rejects credentials, private parameters and malformed encodings without echoing values', () => {
  for (const key of [
    'token',
    '%74oken',
    'sessionID',
    'oauth',
    'password',
    'sig',
    'key',
    'api_key',
    'Cookie',
    'client_secret',
    'signature',
    'credential',
    'code',
  ]) {
    const raw = watch + '&' + key + '=privatevalue'
    assert.throws(
      () => referencePosts(raw),
      (e) => /第 1 行.*敏感/.test(e.message) && !/privatevalue|https/.test(e.message),
    )
  }
  for (const suffix of [
    '#access_token=q',
    '&ref=hello%26auth%3Dx',
    '&redirect=https%3A%2F%2Fexample.org',
    '&foo=%0D',
    '&foo=%',
    '&foo=%5C',
    '&%2574oken=x',
    '&ref=x'.repeat(32),
    '&q=' + 'b'.repeat(1500),
  ])
    assert.throws(() => referencePosts(watch + suffix), /第 1 行/)
})

test('rejects unsupported hosts, URL rewrites, ambiguous IDs and non-post destinations', () => {
  for (const invalid of [
    'http://youtu.be/' + clip,
    'https://youtube.com.evil.invalid/shorts/' + clip,
    'https://user@youtube.com/shorts/' + clip,
    'https://youtube.com:443/shorts/' + clip,
    'https://%79outube.com/shorts/' + clip,
    'https://youtube.com/other/../shorts/' + clip,
    'https://youtube.com/%2e%2e/shorts/' + clip,
    'https://youtube.com/shorts/' + clip + '//',
    'https://youtube.com/redirect?q=' + clip,
    'https://youtube.com/watch??v=' + clip,
    watch + '&v=' + clip,
    watch + '&%76=',
    short + ' ' + tiktok,
    short + '\u200b',
    'https://youtu.be/short',
    'https://youtu.be/shorts/' + clip,
    'https://youtube.com/@team',
    'https://tiktok.com/@team',
    'https://vm.tiktok.com/abcd',
    'https://tiktok.com/@team/video/00123456789012345',
    'https://instagram.com/reel/1234',
    'https://instagram.com/stories/user/123456',
    'https://facebook.com/share/r/abc123/',
    'https://facebook.com/groups/posts/123456',
    'https://facebook.com/watch?v=11111&v=22222',
    'https://facebook.com/story.php?story_fbid=123456',
    'https://facebook.com/story.php?id=123456&id=567891&story_fbid=123456',
    'https://pin.it/Abc123',
    'https://pinterest.com/pin/12345/related/',
    'https://redd.it/1abc123',
    'https://reddit.com/r/tools/comments/1abc123/thread/xyz123',
    'https://reddit.com/r/tools/',
    'https://127.0.0.1/',
    'javascript:alert(1)',
    'https://[bad',
  ])
    assert.throws(() => referencePosts(watch + '\n' + invalid), /第 2 行/, invalid)
})
