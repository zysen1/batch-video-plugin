import assert from 'node:assert/strict'
import test from 'node:test'
import { filmBrief, filmPlan } from '../src/filmBrief.js'
import { board, demo, filmRatio, platforms, radarBrief, scenes, youtubeResearch } from '../src/domain.js'
import { searchLinks } from '../src/feed.js'

const options = {
  ratio: '9:16',
  seconds: 6,
  label: 'ORBIT: Ice/Blue',
  hook: 'Ready for touchdown?',
  signature: 'ORBIT',
  cta: 'Meet ORBIT',
  energy: true,
  sound: true,
}
const output = { ext: 'mp4', madeAt: '2026-12-24T04:06:00.000Z' }
const recipe = {
  kind: 'can',
  dimensions: { h: 148, w: 58 },
  brand: 'ORBIT',
  print: 'label',
  wrap: true,
  label: 'data:image/webp;base64,QUJD',
  color: '#FFF2DA',
}
const source = {
  channel: 'facebook',
  topic: {
    kind: 'video',
    source: 'Dailymotion',
    title: 'Orbital booster',
    published_at: '2026-12-22T00:02:00Z',
    fetched_at: '2026-12-24T03:04:00Z',
    url: 'https://example.invalid/private?secret=123',
  },
}
const theme = scenes.find((sc) => sc.id === 'rocket')
const brief = (patch = {}) =>
  filmBrief({ options, source, recipe, theme, market: 'US', hasModel: true, ...patch })

test('Scheduling takes the filename, channel, creative and generation timestamp from the exported take', () => {
  assert.deepEqual(filmPlan(options, output, theme, source), {
    filename: 'ORBIT- Ice-Blue-Facebook-6s.mp4',
    label: options.label,
    hook: options.hook,
    cta: options.cta,
    scene: '火箭回收',
    channel: 'facebook',
    seconds: 6,
    madeAt: output.madeAt,
  })
  for (const channel of ['x', 'reddit', 'tiktok', 'facebook', 'youtube']) {
    const plan = filmPlan(options, output, theme, { channel })
    assert.equal(plan.channel, channel)
    assert.equal(plan.filename, 'ORBIT- Ice-Blue-' + platforms[channel] + '-6s.mp4')
  }
  const plain = filmPlan({ ...options, label: '', seconds: 15 }, { ...output, ext: 'webm' }, null, source)
  assert.equal(plain.filename, '商品短片-TikTok-15s.webm')
  assert.equal(plain.scene, '')
  assert.equal(plain.hook, '')
  assert.equal(plain.channel, 'tiktok')
})

test('Storyboard, cut and handoff use the channel format without leaking manual choices', () => {
  const choices = { x: '16:9', tiktok: '1:1', facebook: 'invalid' }
  const defaults = { tiktok: '9:16', facebook: '9:16', x: '1:1', reddit: '1:1', youtube: '9:16' }
  for (const [channel, ratio] of Object.entries(defaults)) {
    assert.equal(filmRatio(channel), ratio)
    assert.ok(board(demo, theme, 'US', channel, 15).split('\n')[0].endsWith(ratio))
    const result = brief({ source: { channel }, options: { ...options, ratio } })
    assert.ok(result.text.includes('"画幅":"' + ratio + '"'))
    assert.ok(result.text.includes('"发布渠道":"' + platforms[channel] + '"'))
    assert.ok(result.text.includes(filmPlan(options, output, theme, { channel }).filename))
    assert.ok(result.text.includes(ratio === '1:1' ? '--width 900 --height 900' : '--width 720 --height 1280'))
  }
  assert.equal(filmRatio('x', choices), '16:9')
  assert.equal(filmRatio('reddit', choices), '1:1')
  assert.equal(filmRatio('tiktok', choices), '1:1')
  assert.equal(filmRatio('facebook', choices), '9:16')
  assert.ok(board(demo, theme, 'US', 'x', 15, '', null, choices).split('\n')[0].endsWith('16:9'))
  const wide = brief({ source: { channel: 'x' }, options: { ...options, ratio: '16:9' } })
  assert.match(wide.text, /FFmpeg.*16:9/)
  assert.doesNotMatch(wide.text, /--width 1280|--ratio 16:9/)
  const photo = brief({ hasModel: false, options: { ...options, ratio: '1:1' } })
  assert.match(photo.text, /cut\.py.*--ratio 1:1/)
})

test('YouTube search, research and Shorts handoff keep region, evidence, title and channel', () => {
  const keyword = 'rocket landing & reveal'
  for (const market of ['US', 'GB', 'DE', 'JP']) {
    const result = searchLinks(market, keyword).find((link) => link.name === platforms.youtube)
    const url = new URL(result.url)
    assert.equal(url.origin, 'https://www.youtube.com')
    assert.equal(url.searchParams.get('gl'), market)
    assert.equal(url.searchParams.get('search_query'), keyword + ' #shorts')
    const prompt = youtubeResearch(market, keyword)
    for (const term of [keyword, 'site:youtube.com/shorts/', '原片链接', '事件日期', '无法访问', '9:16']) {
      assert.ok(prompt.includes(term), term)
    }
    assert.match(radarBrief(demo, market, keyword, true, '08:15'), /YouTube Shorts.*原片链接/)
    const script = board(demo, theme, market, 'youtube', 15, options.hook)
    assert.match(script, /YouTube Shorts.*9:16/)
    assert.match(script, /标题 .*Ready for touchdown/)
    assert.match(script, /简介 .*VELA/)
    assert.match(script, /#Shorts/)
    assert.doesNotMatch(script, /undefined|TikTok/)
  }
  for (const patch of [
    { source: { channel: 'youtube' } },
    { theme: null, hasModel: false, options: { ...options, plainChannel: 'youtube' } },
  ]) {
    const { text } = brief(patch)
    assert.match(text, /ORBIT- Ice-Blue-YouTube Shorts-6s.mp4/)
    assert.match(text, /YouTube Shorts.*标题、简介和封面选帧时间/)
    assert.doesNotMatch(text, /TikTok|Facebook/)
  }
})

test('Rocket uses the labelled model, the actual scene script and independently dated evidence', () => {
  const { text, labelImage } = brief()
  assert.equal(labelImage, recipe.label)
  for (const value of [
    'spotdesk-product-studio-432',
    'merchant.py',
    'spotdesk-shot-lab',
    'landing.py',
    'product.glb',
    '--seconds 6',
    '--wrap',
    'WebP',
    'PNG',
    '"width":58',
    '"height":148',
    recipe.color,
    source.topic.title,
    source.topic.published_at,
    source.topic.fetched_at,
    options.hook,
    options.cta,
    '炫彩',
    'burst.mp3',
  ])
    assert.ok(text.includes(value), value)
  assert.doesNotMatch(text, /data:image|QUJD|secret|scenes\.py|cut\.py/)
})

test('All four art themes route to their correct packaged assets and transparent frame directory', () => {
  for (const id of ['drift', 'dive', 'camp', 'splash']) {
    const { text } = brief({
      theme: scenes.find((item) => item.id === id),
      options: { ...options, ratio: '1:1', energy: false, seconds: 10, sound: false },
      recipe: { ...recipe, kind: 'box', dimensions: { w: 66, h: 87, d: 32 } },
    })
    assert.ok(text.includes('scenes.py --scene ' + id))
    assert.match(text, /--frames 48/)
    assert.match(text, /"depth":32/)
    assert.match(text, /"时长秒":10/)
    assert.match(text, /--ratio 9:16.*FFmpeg.*1:1/)
    assert.doesNotMatch(text, /--ratio 1:1/)
    assert.match(text, /简约/)
    assert.match(text, /--no-music/)
    assert.doesNotMatch(text, /--wrap|landing\.py|burst\.mp3/)
  }
})

test('Photo and mixed footage avoid stale model settings and old creative details', () => {
  const photo = brief({ hasModel: false })
  assert.equal(photo.labelImage, null)
  assert.match(photo.text, /cut\.py/)
  assert.match(photo.text, /火箭回收/)
  assert.doesNotMatch(photo.text, /landing\.py|merchant\.py|--wrap|#FFF2DA/)
  const mixed = brief({ hasModel: false, theme: null, search: true, customMusic: true })
  assert.equal(mixed.labelImage, null)
  assert.match(mixed.text, /spotdesk-shot-lab.*商用许可/)
  assert.match(mixed.text, /--music/)
  assert.doesNotMatch(mixed.text, /burst\.mp3|Ready for touchdown|火箭回收|Orbital booster/)
})

test('Manual source has no old publisher, timestamp, URL or image payload in the text', () => {
  const manual = brief({
    source: { topic: { ...source.topic, kind: 'manual', title: '火箭回收' } },
    market: 'JP',
    recipe: { ...recipe, kind: 'vela', print: 'plain' },
  })
  assert.equal(manual.labelImage, null)
  assert.match(manual.text, /商家提供/)
  assert.match(manual.text, /日语/)
  assert.match(manual.text, /"template":"bottle"/)
  assert.doesNotMatch(manual.text, /Dailymotion|2026-|example\.invalid|QUJD|--wrap/)
  assert.equal(brief({ recipe: { ...recipe, label: 'data:text/html;base64,QUJD' } }).labelImage, null)
})

test('飞车预设在 Shorts 和晨报中明确为汽车特技，保留自由检索', () => {
  for (const f of [term => youtubeResearch('US', term), term => radarBrief(demo, 'US', term, false)]) {
    assert.match(f('飞车'), /car stunt jump.*drift transition.*汽车腾空.*排除飞行汽车/)
    assert.doesNotMatch(f('飞行汽车'), /排除飞行汽车/)
  }
})
