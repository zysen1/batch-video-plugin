// Offline regression for packaged YouTube Shorts, using a local MCP host double.
// node tests/youtube-film.mjs [package.zip]   OUTPUT and LABEL (PNG) are optional.
// The host records messages and links locally. No sign-in, network, or publishing.
import { execFileSync } from 'node:child_process'
import { tmpdir } from 'node:os'
import sharp from 'sharp'
import { build } from 'esbuild'
import { chromium } from '@playwright/test'
import { strict as assert } from 'node:assert'
import fs from 'node:fs'
import { dirname, join, resolve, extname, sep } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const archive = process.argv[2] ? resolve(process.argv[2]) : resolve(here, '../doubao/merchant-workbench.zip')
const dir = process.env.OUTPUT ? resolve(process.env.OUTPUT) : fs.mkdtempSync(join(tmpdir(), 'shorts-'))
fs.mkdirSync(dir, { recursive: true })
const web = fs.mkdtempSync(join(dir, 'web-'))
console.log('Output', dir)
const python = process.env.PYTHON || 'python3'
execFileSync(
  python,
  [
    '-B',
    '-c',
    String.raw`
from pathlib import Path
import json, sys, zipfile
with zipfile.ZipFile(sys.argv[1]) as z:
    plugin = json.loads(z.read('plugin.json'))
    print('Testing ZIP',plugin['name'],plugin['version'])
    for name in z.namelist():
        if not name.startswith('com.doubao/workbench/web/') or name.endswith('/'): continue
        assert name.count('/') == 3 and chr(92) not in name
        assert name.endswith(('.html','.js','.css','.png','.jpg','.webp','.mp4','.svg'))
        assert z.getinfo(name).file_size <= 6*1024*1024
        (Path(sys.argv[2])/Path(name).name).write_bytes(z.read(name))
`,
    archive,
    web,
  ],
  { stdio: 'inherit' },
)
const hostOrigin = 'https://host.test'
const appOrigin = 'https://marketing.test'
const hostSource = `
import { AppBridge, PostMessageTransport } from '@modelcontextprotocol/ext-apps/app-bridge'
import { EmptyResultSchema } from '@modelcontextprotocol/sdk/types.js'
const view = document.querySelector('iframe')
window.events = []
const caps = {openLinks:{}, downloadFile:{}, message:{text:{},image:{}}}
const bridge = new AppBridge(null, {name:'Merchant-Offline-Host',version:'1.0.0'}, caps,
  {hostContext:{theme:'light',platform:'web',displayMode:'fullscreen'}})
bridge.oninitialized = () => {window.ready=true}
bridge.onmessage = async m => {
  events.push(['message',m])
  return {_meta:{'doubao/message':{status:'submitted'}}}
}
bridge.onopenlink = async arg => { events.push(['open',arg.url]); return {} }
bridge.ondownloadfile = async arg => { events.push(['save',arg.contents[0].resource]); return {} }
window.ping = () => bridge.request({method:'ping'},EmptyResultSchema,{timeout:4000})
bridge.connect(new PostMessageTransport(view.contentWindow,view.contentWindow))
  .then(()=>{view.src='https://marketing.test/index.html'})
`
async function compile(source) {
  const res = await build({
    stdin: { contents: source, resolveDir: here },
    format: 'iife',
    platform: 'browser',
    bundle: true,
    write: false,
    minify: true,
    logLevel: 'silent',
  })
  return res.outputFiles[0].contents
}
const host = await compile(hostSource)
const browser = await chromium.launch({
  headless: true,
  ...(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : { channel: 'chrome' }),
})
const page = await browser.newPage({ viewport: { width: 920, height: 580 } })
await page.addInitScript(() => {
  Object.defineProperty(navigator, 'clipboard', {
    value: {
      writeText: async (value) => {
        window.testClipboard = value
      },
    },
  })
})
const errors = []
page.on('pageerror', (e) => {
  errors.push(e.message)
  console.error(e.message)
})
page.on('console', (m) => {
  if (m.type() === 'error' && m.text().includes('Content Security Policy')) errors.push(m.text())
})
const types = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css',
  '.js': 'text/javascript',
  '.png': 'image/png',
  '.jpg': 'image/jpeg',
  '.webp': 'image/webp',
  '.mp4': 'video/mp4',
  '.svg': 'image/svg+xml',
}
await page.route('**/*', async (route) => {
  const u = new URL(route.request().url())
  const reply = (contentType, body, headers = {}) =>
    route.fulfill({ status: 200, contentType, body, headers })
  if (u.origin === hostOrigin) {
    if (u.pathname === '/host.js') return reply('text/javascript', Buffer.from(host))
    return reply(
      'text/html',
      '<!doctype html><style>body{margin:0}iframe{display:block;border:none;width:100%;height:100vh}</style><iframe sandbox="allow-scripts allow-forms" allow="clipboard-write"></iframe><script src="/host.js"></script>',
    )
  }
  if (u.origin !== appOrigin) return route.abort('blockedbyclient')
  const headers = {
    'Access-Control-Allow-Origin': '*',
    'Content-Security-Policy': [
      "default-src 'none'",
      "form-action 'none'",
      "base-uri 'none'",
      'connect-src https://api.dailymotion.com https://public.api.bsky.app',
      "style-src 'unsafe-inline' " + appOrigin,
      "script-src 'unsafe-inline' " + appOrigin,
      'img-src blob: data: ' + appOrigin,
      'media-src blob: data: ' + appOrigin,
      'font-src data: ' + appOrigin,
    ].join('; '),
  }
  const f = resolve(web, decodeURIComponent(u.pathname).slice(1))
  if (!f.startsWith(web + sep) || !fs.existsSync(f)) return route.abort('failed')
  return reply(types[extname(f)] || 'application/octet-stream', fs.readFileSync(f), headers)
})
async function start() {
  await page.goto(hostOrigin + '/')
  await page.waitForFunction(() => window.ready, null, { timeout: 12000 })
  await page.evaluate(() => window.ping())
  return page.frames().find((f) => f.url().startsWith(appOrigin))
}
let p
page.setDefaultTimeout(24000)
const label = (name) => p.getByLabel(name, { exact: true }).first()
const btn = (name) => p.getByRole('button', { name, exact: true }).first()
const click = (name) => btn(name).click()
const screen = (name) => page.screenshot({ path: join(dir, name + '.png') })
const count = (kind) => page.evaluate((k) => window.events.filter((e) => e[0] === k).length, kind)
async function event(kind, name) {
  const n = await count(kind)
  await click(name)
  await page.waitForFunction(([k, i]) => window.events.filter((e) => e[0] === k).length > i, [kind, n], {
    timeout: 12000,
  })
  const val = await page.evaluate((k) => window.events.filter((e) => e[0] === k).at(-1)[1], kind)
  if (kind === 'save') {
    const fn = decodeURIComponent(val.uri.slice('file:///'.length))
    assert(!fn.includes('/') && !fn.includes('\\') && !fn.includes('..'))
    const data = Buffer.from(val.blob, 'base64')
    assert(data.length > 0)
    console.log('SAVE', fn, val.mimeType, data.length)
    return { fn, data, mime: val.mimeType }
  }
  return val
}
const hook = 'Touchdown in 3, 2, 1.'
const topic = '火箭回收，着陆瞬间切到饮料罐'
const chan = 'youtube'
const labelPNG = process.env.LABEL
  ? fs.readFileSync(resolve(process.env.LABEL))
  : await sharp(
      Buffer.from(
        '<svg xmlns="http://www.w3.org/2000/svg" width="960" height="660"><rect width="960" height="660" fill="#fff2da"/><path d="M0 0H960V35H0ZM0 625H960V660H0Z" fill="#12335b"/><circle cx="480" cy="320" r="112" fill="#ff5421"/><ellipse cx="480" cy="320" rx="165" ry="36" transform="rotate(-34 480 320)" fill="none" stroke="#12335b" stroke-width="18"/></svg>',
      ),
    )
      .png()
      .toBuffer()
const expected = 'ORBIT-YouTube Shorts-6s.mp4'
const expectedRatio = '9:16'
const out = join(dir, chan)
fs.mkdirSync(out, { recursive: true })
try {
  p = await start()
  console.log('Local sandbox handshake on packaged workbench', chan)
  await click('全部工具')
  await click('热点雷达')
  await label('搜索公开视频').fill('rocket landing & reveal')
  await click('搜 YouTube ↗')
  await page.waitForFunction(() => window.events.filter((e) => e[0] === 'open').length === 1)
  const url = new URL(await page.evaluate(() => window.events.find((e) => e[0] === 'open')[1]))
  assert.equal(url.origin, 'https://www.youtube.com')
  assert.equal(url.searchParams.get('search_query'), 'rocket landing & reveal #shorts')
  assert.equal(url.searchParams.get('gl'), 'US')
  await click('豆包查 Shorts')
  await p.locator('dialog .original summary').click()
  const query = await label('豆包任务').inputValue()
  assert.match(query, /site:youtube.com\/shorts\//)
  assert.match(query, /rocket landing & reveal/)
  assert.match(query, /原片链接/)
  await click('关闭')
  await label('搜索公开视频').fill('火箭回收')
  await screen('shorts-topic')
  await click('用这条做 Shorts')
  assert.equal(await label('发布渠道').inputValue(), 'youtube')
  assert((await label('可编辑分镜').inputValue()).includes('#Shorts'))
  console.log(
    'PASS YouTube external-search URL captured locally, full research brief and direct Shorts route',
  )
  await click('返回首页')
  await click('自动剪片')
  await label('成片渠道').selectOption('youtube')
  assert.equal(await label('成片画幅').inputValue(), '9:16')
  await click('交给豆包精剪')
  await p.locator('dialog .original summary').click()
  const plainYT = await label('豆包任务').inputValue()
  assert.match(plainYT, /YouTube Shorts/)
  assert.match(plainYT, /--ratio 9:16/)
  assert.doesNotMatch(plainYT, /火箭回收|TikTok/)
  await click('关闭')
  console.log('PASS plain YouTube Shorts handoff')
  await click('返回首页')
  await label('商品名或链接').fill('ORBIT Beverage Can')
  await label('关注领域').selectOption('space')
  await p.locator('.live-strip[aria-busy=false]').waitFor()
  await click('粘贴热点')
  await label('热点标题或画面描述').fill(topic)
  await p.locator('.live-strip').getByRole('button', { name: '做同款', exact: true }).click()
  await label('发布渠道').selectOption(chan)
  await label('前两秒字幕').fill(hook)
  assert((await label('可编辑分镜').inputValue()).split('\n')[0].endsWith(expectedRatio))
  await screen(chan + '-board')
  await click('调整 3D 包装')
  await p.locator('input[placeholder="留空则不印字"]').fill('ORBIT')
  await p.getByLabel(/直径.*mm/).fill('58')
  await p.getByLabel(/总高.*mm/).fill('148')
  await label('自定义主体颜色').fill('#fff2da')
  await label('上传包装标签').setInputFiles({ name: 'sample.png', mimeType: 'image/png', buffer: labelPNG })
  await p.locator('button[aria-pressed=true]').filter({ hasText: '整圈贴图' }).waitFor()
  await click('正面标签')
  assert.equal(await btn('正面标签').getAttribute('aria-pressed'), 'true')
  await click('整圈贴图')
  await screen(chan + '-model')
  await click('生成同款短片')
  await label('成片预览').waitFor({ timeout: 180000 })
  assert.equal(await label('开头字幕').inputValue(), hook)
  assert.equal(await label('画面标题').inputValue(), 'ORBIT')
  const cta = await label('结尾引导').inputValue()
  const dims = await label('成片预览').evaluate(async (v) => {
    v.muted = true
    await v.play()
    return [v.videoWidth, v.videoHeight, v.duration]
  })
  assert.deepEqual(dims.slice(0, 2), [720, 1280])
  assert.equal(await label('成片画幅').inputValue(), expectedRatio)
  assert((await p.locator('.film-order').innerText()).includes('竖屏'))
  assert(Math.abs(dims[2] - 6) < 0.15)
  await p.waitForFunction(() => document.querySelector('video[controls]').currentTime > 4.9, null, {
    timeout: 12000,
  })
  await label('成片预览').evaluate((v) => v.pause())
  await screen(chan + '-movie')
  console.log('Playback', dims, hook, cta)
  for (const name of ['保存 MP4', '安排发布', '交给豆包精剪']) {
    const box = await btn(name).boundingBox()
    console.log('BUTTON', name, box)
    assert(box.y >= 0 && box.y + box.height <= 580)
  }
  const movie = await event('save', '保存 MP4')
  assert.equal(movie.fn, expected)
  assert.equal(movie.mime, 'video/mp4')
  assert.equal(movie.data.toString('ascii', 4, 8), 'ftyp')
  assert(movie.data.includes(Buffer.from('avc1')))
  fs.writeFileSync(join(out, movie.fn), movie.data)
  await click('交给豆包精剪')
  await p.locator('dialog .original summary').click()
  const text = await label('豆包任务').inputValue()
  fs.writeFileSync(join(out, 'brief.txt'), text)
  for (const s of [
    'spotdesk-product-studio-441',
    'spotdesk-shot-lab',
    'merchant.py',
    'landing.py --product',
    '--wrap',
    '--label',
    hook,
    topic.normalize('NFKC'),
    '商家提供',
    '"width":58',
    '"height":148',
    'ORBIT',
    '#fff2da',
    'WebP',
    '先征得我授权',
    cta,
  ])
    assert(text.toLowerCase().includes(s.toLowerCase()), s + ' missing')
  assert.doesNotMatch(text, /data:image|base64|VELA|scripts\/cut.py/)
  assert(text.includes(expected))
  assert(text.includes(expectedRatio))
  assert(text.includes('--width 720 --height 1280'))
  const preview = await p.locator('img[alt="包装贴图预览"]').getAttribute('src')
  assert(preview.startsWith('data:image/webp;base64,'))
  assert.equal(await count('message'), 0)
  await screen(chan + '-brief')
  const attach = await event('message', '发送给豆包')
  assert.equal(attach.content.length, 2)
  assert.equal(attach.content[0].text, text)
  const img = attach.content[1]
  assert.equal(img.type, 'image')
  assert.equal(img.mimeType, 'image/webp')
  assert.equal('data:' + img.mimeType + ';base64,' + img.data, preview)
  fs.writeFileSync(join(out, 'attached.webp'), Buffer.from(img.data, 'base64'))
  console.log(
    'PASS sandbox message: packaging fields, scene, manual topic, authorization clause, separate WebP bytes',
    img.data.length,
  )
  await click('豆包找素材')
  await p.locator('dialog .refImage input').uncheck()
  await page.waitForTimeout(2150)
  const plain = await event('message', '发送给豆包')
  assert.equal(plain.content.length, 1)
  assert.match(plain.content[0].text, /未附包装图/)
  assert.match(plain.content[0].text, /商用许可/)
  assert.doesNotMatch(plain.content[0].text, /data:image|base64/)
  fs.writeFileSync(join(out, 'no-attachment.txt'), plain.content[0].text)
  console.log('PASS search without attachment, licensing')
  await click('安排发布')
  await p.locator('.op-film-info').waitFor()
  const info = await p.locator('.op-film-info').innerText()
  console.log('PLAN', info)
  assert(
    info.includes(movie.fn) &&
      info.includes('火箭回收') &&
      info.includes('待排期') &&
      info.toLowerCase().includes(chan),
  )
  await screen(chan + '-before')
  await p.locator('.op-film button').filter({ hasText: /^加入/ }).click()
  assert.equal(await label('运营平台').inputValue(), chan)
  assert((await p.locator('.op-bound').innerText()).includes(movie.fn))
  const copy = await label('运营文案').inputValue()
  const title = hook + ' | ORBIT'
  const description = copy.slice(title.length).trim()
  assert.equal(copy.split('\n')[0], title)
  assert(description.includes('ORBIT Beverage Can'))
  assert(description.includes('Visit our channel profile.'))
  assert.doesNotMatch(description, /https?:|www\./)
  for (const [button, expectedValue] of [
    ['复制标题', title],
    ['复制简介', description],
    ['复制文案', copy],
  ]) {
    await click(button)
    assert.equal(await p.evaluate(() => window.testClipboard), expectedValue)
  }
  console.log('PASS YouTube title, channel profile CTA and clipboard split')
  for (const [field, value] of [
    ['播放量', '1000'],
    ['点赞数', '40'],
    ['新增订阅', '12'],
  ]) {
    await label(field).fill(value)
  }
  const review = await p.locator('.op-advice').innerText()
  assert.match(review, /点赞率 4%/)
  assert.match(review, /订阅转化率 1\.2%/)
  await click('标记完成')
  await click('撤销完成')
  await label('计划时间').fill('16:45')
  await label('计划时间').blur()
  await p.locator('.op-film button').filter({ hasText: /16:45/ }).waitFor()
  await screen(chan + '-after')
  const day = await p.locator('.op-days [aria-pressed=true]').getAttribute('aria-label')
  console.log('DAY', day)
  const reports = []
  for (const name of ['运营表 CSV', '待办日历 ICS']) {
    const asset = await event('save', name)
    fs.writeFileSync(join(out, asset.fn), asset.data)
    reports.push(join(out, asset.fn))
    const decoded = asset.data.toString('utf8').replaceAll('\r\n ', '').replaceAll('\\,', ',')
    for (const s of [movie.fn, hook, 'Visit our channel profile.', 'ORBIT Beverage Can', 'YouTube Shorts'])
      assert(decoded.includes(s), 'Missing ' + s + ' in ' + name)
    assert.equal(decoded.split(movie.fn).length, 2)
    if (name.includes('CSV')) assert(decoded.includes('16:45') && decoded.includes('成片文件名'))
    else assert.equal(decoded.split('BEGIN:VEVENT').length, 8)
  }
  execFileSync(
    python,
    [
      '-B',
      '-c',
      String.raw`
import csv, re, sys
from datetime import datetime, timezone, timedelta
from zoneinfo import ZoneInfo
from pathlib import Path
sheet, ical = map(Path, sys.argv[1:3])
filename, copy, day = sys.argv[3:]
with sheet.open('r', encoding='utf-8-sig', newline='') as stream:
    rows = list(csv.DictReader(stream))
assert len(rows)==7
row, = [r for r in rows if r['成片文件名']==filename]
assert row['平台']=='YouTube Shorts' and row['日期']==day
assert row['当地时间']=='16:45' and row['时区']=='America/New_York' and row['完成状态']=='待办'
assert row['商品']=='ORBIT Beverage Can' and row['文案']==copy
assert [row['数值一'], row['数值二'], row['数值三']]==['1000','40','12']
stamp = datetime.fromisoformat(row['日期']+'T'+row['当地时间']).replace(tzinfo=ZoneInfo(row['时区'])).astimezone(timezone.utc)
data = ical.read_bytes()
assert all(len(line)<=75 for line in data.split(b'\r\n'))
unfolded = data.decode('utf8').replace('\r\n ','')
events = re.findall(r'BEGIN:VEVENT\r\n(.*?)END:VEVENT',unfolded,re.S)
assert len(events)==7
event, = [e for e in events if filename in e]
assert 'DTSTART:'+stamp.strftime('%Y%m%dT%H%M%SZ') in event
assert 'DTEND:'+(stamp+timedelta(minutes=30)).strftime('%Y%m%dT%H%M%SZ') in event
assert copy in event.replace('\\n','\n').replace('\\,',',').replace('\\;',';')
assert row['平台']+' · '+row['任务']+' · '+row['商品'] in event
assert not re.search(r'blob:|data:image|base64',unfolded+sheet.read_text(encoding='utf8'))
print('PASS 7 CSV records and 7 ICS events, one bound file, same title, copy, metrics and UTC time',stamp)
`,
      ...reports,
      movie.fn,
      copy,
      day.slice(0, 10),
    ],
    { stdio: 'inherit' },
  )
  await click('回看或保存成片')
  await label('成片预览').waitFor()
  const same = await event('save', '保存 MP4')
  assert.equal(same.fn, movie.fn)
  const saved = fs.readFileSync(join(out, movie.fn))
  assert(saved.equals(same.data))
  const playback = await page.evaluate(async (data) => {
    const video = document.createElement('video')
    video.muted = true
    video.src = 'data:video/mp4;base64,' + data
    await new Promise((resolve, reject) => {
      const timer = setTimeout(() => reject(Error('file playback timed out')), 30000)
      video.onended = () => {
        clearTimeout(timer)
        resolve()
      }
      video.onerror = () => reject(Error(video.error?.message || 'decode failed'))
      video.play().catch(reject)
    })
    const stats = video.getVideoPlaybackQuality()
    return {
      width: video.videoWidth,
      height: video.videoHeight,
      seconds: video.duration,
      frames: stats.totalVideoFrames,
      bad: stats.corruptedVideoFrames,
    }
  }, saved.toString('base64'))
  assert.deepEqual([playback.width, playback.height, playback.seconds], dims)
  assert(playback.frames >= 140 && !playback.bad)
  console.log('PASS saved file read and replayed in full', playback)
  await click('安排发布')
  assert((await p.locator('.op-film-info').innerText()).includes('已排期'))
  assert((await p.locator('.op-bound').innerText()).includes(movie.fn))
  assert.equal(await label('计划时间').inputValue(), '16:45')
  console.log('PASS identical MP4 after schedule, bound slot and edited time retained')
  await click('回看或保存成片')
  await label('成片画幅').selectOption('16:9')
  assert.match(await p.locator('.film-order').innerText(), /横屏/)
  await click('交给豆包精剪')
  await p.locator('dialog .original summary').click()
  assert.match(await label('豆包任务').inputValue(), /FFmpeg.*16:9/)
  await click('关闭')
  await click('回到分镜')
  assert((await label('可编辑分镜').inputValue()).split('\n')[0].endsWith('16:9'))
  await label('发布渠道').selectOption('tiktok')
  assert((await label('可编辑分镜').inputValue()).split('\n')[0].endsWith('9:16'))
  await label('发布渠道').selectOption(chan)
  assert((await label('可编辑分镜').inputValue()).split('\n')[0].endsWith('16:9'))
  console.log('PASS manual ratio round trip, channel isolation')
  await click('自己选素材')
  assert.equal(await label('成片画幅').inputValue(), '16:9')
  await click('去掉场景')
  assert.equal(await btn('回到分镜').isVisible(), false)
  await click('交给豆包精剪')
  await p.locator('dialog .original summary').click()
  const ordinary = await label('豆包任务').inputValue()
  assert.match(ordinary, /scripts\/cut.py/)
  assert.doesNotMatch(ordinary, /landing.py|火箭回收|Touchdown/)
  await click('关闭')
  await p
    .locator('.ws-path button')
    .filter({ hasText: /只用火箭回收与商品/ })
    .click()
  assert(await btn('去掉场景').isVisible())
  assert(await btn('回到分镜').isVisible())
  await click('回到分镜')
  assert.equal(await label('发布渠道').inputValue(), chan)
  assert.equal(await label('前两秒字幕').inputValue(), hook)
  assert((await label('可编辑分镜').inputValue()).includes(topic.normalize('NFKC')))
  console.log('PASS storyboard guide hides and returns with scene, original source and title intact')
  assert.deepEqual(errors, [])
  assert.equal(await count('open'), 1)
  console.log('PASS no stale rocket prompt when scene removed. No errors or external actions.')
} catch (e) {
  console.log(p ? (await p.locator('body').innerText()).slice(-700) : '')
  await screen(chan + '-error')
  throw e
} finally {
  await browser.close()
  fs.rmSync(web, { recursive: true, force: true })
}
