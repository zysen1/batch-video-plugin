// Standalone, offline desktop-host integration check. Run after building desk-build.
// All traffic ends in Playwright route handlers. No real URLs or credentials are used.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { dirname, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'
import { chromium } from '@playwright/test'
import { buildTask, flows } from '../src/deskFlows.js'

const dir = dirname(fileURLToPath(import.meta.url))
const desk = resolve(dir, '../desk-build')
const parent = 'https://host.test'
const app = 'https://merchant.test'
const testProduct = 'https://shop.example.org/products/linen-bag?color=blue'
const policy = [
  "default-src 'none'",
  "connect-src 'none'",
  "base-uri 'none'",
  "form-action 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  'img-src data: blob:',
  'media-src data: blob:',
].join('; ')

const hostCode = `
import { AppBridge, PostMessageTransport } from '@modelcontextprotocol/ext-apps/app-bridge'
import { EmptyResultSchema } from '@modelcontextprotocol/sdk/types.js'
import {
  DoubaoListWorkbenchConversationsRequestSchema, DoubaoListWorkbenchArtifactsRequestSchema,
  DoubaoDeepLinkRequestSchema, DoubaoSchemeRoute, toSchemeUrl,
} from '@doubao-dev/doubao-mcp-extensions'
const iframe = document.querySelector('iframe')
const toolbar = {listConversations:{}, listArtifacts:{}}
const capabilities = {message:{text:{},image:{}}}
if (!location.search) capabilities.experimental = {'doubao/workbench':toolbar}
const bridge = new AppBridge(null, {name:'OfflineDesktop', version:'1.0.0'}, capabilities, {
  hostContext:{platform:'desktop',displayMode:'fullscreen',theme:'light'}
})
const source = {conversationId:'901', openLink:toSchemeUrl(DoubaoSchemeRoute.ChatPage, {conversation_id:'901'})}
const events = window.events = []
const span = performance.now.bind(performance)
bridge.setRequestHandler(DoubaoListWorkbenchConversationsRequestSchema, ({params}) => {
  events.push(['conversations',params])
  return {items:[{...source,title:'咖啡器具测试项目',updatedAt:Date.now(),status:'in_progress'}]}
})
bridge.setRequestHandler(DoubaoListWorkbenchArtifactsRequestSchema, ({params}) => {
  events.push(['artifacts',params])
  const common={sourceConversation:source,type:'file',updatedAt:Date.now()}
  return {items:[
    {...common,artifactId:'1',name:'成片甲.mp4',file:{url:'https://forbidden.invalid/private.mp4'}},
    {...common,artifactId:'2',state:'deleted',name:'已删除的附件.mp4'},
    {...common,artifactId:'3',sourceConversation:null,name:'无来源附件.mp4'},
  ]}
})
bridge.setRequestHandler(DoubaoDeepLinkRequestSchema, ({params}) => {
  if(params.url !== source.openLink) throw Error('unexpected deep link')
  events.push(['open',params.url])
  return {}
})
bridge.onmessage = async message => {
  events.push(['message',message])
  return {_meta:{'doubao/message':{status:window.outcome}}}
}
bridge.oninitialized = () => {window.elapsed = span() - window.started}
window.ping = () => bridge.request({method:'ping'}, EmptyResultSchema, {timeout:3000})
bridge.connect(new PostMessageTransport(iframe.contentWindow,iframe.contentWindow)).then(()=>{
  window.started = span()
  iframe.src = '${app}/index.html'
})
`
const host = await build({
  stdin: { contents: hostCode, resolveDir: dir },
  bundle: true,
  write: false,
  minify: true,
  format: 'iife',
  platform: 'browser',
  logLevel: 'silent',
})
const assets = new Map([
  [
    parent + '/',
    [
      'text/html',
      '<!doctype html><style>body{margin:0}iframe{display:block;border:0;width:100%;height:100vh}</style><iframe sandbox="allow-scripts allow-forms" allow="clipboard-write"></iframe><script src="/host.js"></script>',
    ],
  ],
  [parent + '/host.js', ['text/javascript', host.outputFiles[0].contents]],
  [app + '/index.html', ['text/html; charset=utf-8', readFileSync(resolve(desk, 'index.html'))]],
])
const executable = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const browser = await chromium.launch({
  headless: true,
  ...(existsSync(executable) ? { executablePath: executable } : {}),
})
const page = await browser.newPage({ viewport: { width: 1220, height: 810 }, serviceWorkers: 'block' })
page.setDefaultTimeout(4500)
const errors = []
page.on('pageerror', (e) => errors.push(e.message))
page.on('console', (m) => {
  if (m.type() === 'error' && /Content Security Policy/i.test(m.text())) errors.push(m.text())
})
page.on('popup', () => errors.push('unexpected popup'))
page.on('download', () => errors.push('unexpected download'))
await page.route('**/*', async (route) => {
  const url = new URL(route.request().url())
  const key = url.origin + url.pathname
  if (!assets.has(key) || route.request().method() !== 'GET') {
    errors.push('unexpected network request: ' + key)
    return route.abort('blockedbyclient')
  }
  const [contentType, body] = assets.get(key)
  await route.fulfill({
    contentType,
    body: typeof body === 'string' ? body : Buffer.from(body),
    headers:
      url.origin === app ? { 'Content-Security-Policy': policy, 'Access-Control-Allow-Origin': '*' } : {},
  })
})
const events = (kind) =>
  page.evaluate((k) => window.events.filter(([name]) => name === k).map(([, data]) => data), kind)
const button = (scope, name) => scope.getByRole('button', { name, exact: true })
async function start(outcome) {
  // Independent cold starts: do not bypass the page's live two-second send limit.
  await page.goto(parent + '/' + (['submitted', 'explore'].includes(outcome) ? '' : '?no-lists'), {
    waitUntil: 'domcontentloaded',
  })
  await page.waitForFunction(() => window.elapsed !== undefined, null, { timeout: 5000 })
  const ms = await page.evaluate(() => window.elapsed)
  assert.ok(ms < 5000, 'MCP initialization exceeded five seconds: ' + Math.round(ms))
  await page.evaluate((status) => {
    window.outcome = status
    return window.ping()
  }, outcome)
  const frame = page.frames().find((f) => f.url() === app + '/index.html')
  assert.ok(frame)
  assert.equal(await frame.evaluate(() => window.origin), 'null', 'sandbox must have opaque origin')
  await frame.getByLabel('商品链接', { exact: true }).waitFor()
  assert.deepEqual(await events('message'), [])
  assert.deepEqual(await events('open'), [])
  console.log('MCP handshake', outcome, Math.round(ms) + 'ms')
  return frame
}
async function sendLink(frame, outcome) {
  const input = frame.getByLabel('商品链接', { exact: true })
  await input.fill(testProduct)
  await button(frame, '开始制作').click()
  const dialog = frame.getByRole('dialog')
  const send = button(dialog, '发给豆包')
  await send.waitFor()
  assert.deepEqual(await events('message'), [], 'opening the form must never send a task')
  await send.click()
  const done = frame.getByText(/任务已交给豆包/)
  if (outcome === 'submitted') {
    await done.first().waitFor()
    assert.equal(await dialog.count(), 0)
  } else {
    const message = dialog.getByRole('alert')
    await message.waitFor()
    assert.match(await message.innerText(), outcome === 'drafted' ? /草稿/ : /取消或拒绝/)
    assert.equal(await done.count(), 0, 'a draft or cancellation was shown as successful')
    assert.ok(await send.isEnabled())
    await button(dialog, '关闭').click()
  }
  await button(frame.getByRole('navigation'), '我的项目').click()
  assert.equal(
    await frame.getByText('本次已提交的任务', { exact: true }).count(),
    outcome === 'submitted' ? 1 : 0,
    'the project log must reflect only actual submission',
  )
  const messages = await events('message')
  assert.equal(messages.length, 1)
  assert.equal(messages[0].role, 'user')
  assert.deepEqual(messages[0].content, [{ type: 'text', text: buildTask('film', { product: testProduct }) }])
  assert.match(messages[0].content[0].text, /Blender/)
  assert.match(messages[0].content[0].text, /TikTok 与 YouTube Shorts/)
}
async function explore(frame) {
  await frame.evaluate(() => Promise.all(Array.from(document.images, (image) => image.decode())))
  for (const width of [1280, 930, 620, 390]) {
    await page.setViewportSize({ width, height: 810 })
    await frame.evaluate(
      () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
    )
    const overflow = await frame.evaluate(() => document.documentElement.scrollWidth - innerWidth)
    assert.ok(overflow <= 1, '页面横向溢出 ' + width + 'px')
  }
  await page.setViewportSize({ width: 1220, height: 810 })
  const dialog = frame.getByRole('dialog')
  const close = () => button(dialog, '关闭').click()
  const navigate = (name) => button(frame.getByRole('navigation'), name).click()
  const input = frame.getByLabel('商品链接', { exact: true })
  await button(frame, '开始制作').click()
  await frame.getByRole('alert').waitFor()
  await input.fill('https://shop.example.org/private?token=test')
  await button(frame, '开始制作').click()
  await button(dialog, '发给豆包').click()
  await dialog.getByRole('alert').waitFor()
  assert.equal(await dialog.locator('textarea[readonly]').count(), 0)
  await close()
  await input.fill(testProduct)
  for (const flow of flows.slice(1)) {
    await button(frame, flow.title).click()
    assert.equal(await dialog.getAttribute('aria-label'), flow.title)
    assert.equal(await dialog.getByLabel('本次商品').inputValue(), testProduct)
    await button(dialog, '发给豆包').waitFor()
    await close()
  }
  await frame.getByRole('button', { name: /看样片/ }).click()
  const sample = dialog.getByLabel('水壶样片')
  await frame.waitForFunction(() => document.querySelector('video')?.currentTime > 0)
  assert.ok(
    await sample.evaluate(
      (v) =>
        v.muted &&
        v.videoWidth > 0 &&
        v.videoHeight > v.videoWidth &&
        v.currentSrc.startsWith('data:video/mp4'),
    ),
  )
  await close()
  await button(frame, '预览高空俯冲').click()
  await button(dialog, '用这个创意').click()
  await dialog.getByLabel('创意方向').waitFor()
  assert.ok(await dialog.getByLabel('创意方向').inputValue())
  assert.equal(await button(dialog, '开场选用高空俯冲').getAttribute('aria-pressed'), 'true')
  for (const width of [320, 390, 540, 1220]) {
    await page.setViewportSize({ width, height: 740 })
    assert.equal(await dialog.evaluate((el) => el.scrollWidth <= el.clientWidth + 1), true)
  }
  await button(dialog, '开场选用飞车破空').click()
  assert.match(await dialog.getByLabel('创意方向').inputValue(), /飞车/)
  await button(dialog, '开场选用自动').click()
  assert.equal(await dialog.getByLabel('创意方向').inputValue(), '')
  await close()
  await navigate('灵感库')
  await page.setViewportSize({ width: 320, height: 600 })
  assert.ok(await frame.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1))
  await page.setViewportSize({ width: 1220, height: 810 })
  await button(frame, '数码配件').click()
  await button(frame, '预览精准着陆').click()
  await button(dialog, '用这个创意').waitFor()
  await close()
  await navigate('运营日历')
  await button(frame, '下一周').click()
  const detail = frame.locator('.dayDetail')
  let selected
  for (let i = 0; i < 7; i++) {
    await frame.locator('.weekList .line').nth(i).click()
    selected = (await detail.locator('.minor').innerText()).slice(0, 10)
    const action = await detail.locator('h2').innerText()
    await detail.locator('.solid').click()
    await button(dialog, '复制任务').click()
    const task = await dialog.locator('.copyReady textarea').first().inputValue()
    assert.ok(task.includes(selected) && task.includes(action), action + ' 未带入日期或任务')
    await close()
  }
  await button(frame, '生成商品排期').click()
  assert.equal(await dialog.locator('input[type=date]').inputValue(), selected)
  await close()
  await button(frame, '沿用成片排期').click()
  await button(dialog, '接着排七天').click()
  assert.equal(await dialog.getByLabel('七天排期首日').inputValue(), selected)
  await close()
  await navigate('创作台')
  await button(frame, '广告创意').click()
  await button(dialog, '复制任务').click()
  assert.doesNotMatch(await dialog.locator('.copyReady textarea').first().inputValue(), /运营日历 · 当地/)
  await close()
  await navigate('我的项目')
  await button(frame, '改片与排期 咖啡器具测试项目').click()
  const hook = dialog.getByLabel('开场字幕', { exact: true })
  await hook.fill('只改这个')
  await dialog.getByRole('alert').waitFor()
  assert.ok(await button(dialog, '复制修改要求').isDisabled())
  await hook.fill('Ready to brew?')
  await button(dialog, 'YouTube Shorts').click()
  assert.equal(await hook.inputValue(), '')
  await button(dialog, 'TikTok').click()
  assert.equal(await hook.inputValue(), 'Ready to brew?')
  await button(dialog, '仅改期').click()
  await dialog.getByLabel('七天排期首日').fill('2027-01-04')
  await dialog.getByText('预览修改要求').click()
  assert.doesNotMatch(await dialog.innerText(), /Ready to brew/)
  assert.match(await dialog.innerText(), /2027-01-04/)
  await button(dialog, '复制修改要求').click()
  await button(dialog, '打开原会话').click()
  await close()
  await frame.getByText('咖啡器具测试项目', { exact: true }).click()
  await button(frame, '素材与成片').click()
  await frame.getByText('成片甲.mp4', { exact: true }).waitFor()
  assert.equal(await frame.getByText(/已删除的附件|无来源附件/).count(), 0)
  await frame.getByLabel('搜索当前列表').fill('不存在的文件')
  await button(frame, '清除搜索').click()
  await frame.getByText('成片甲.mp4', { exact: true }).click()
  await page.waitForFunction(() => window.events.filter(([k]) => k === 'open').length === 3)
  assert.deepEqual(await events('open'), Array(3).fill('sslocal://flow/chat/chat_page?conversation_id=901'))
  assert.ok((await events('artifacts')).length)
  assert.ok((await events('conversations')).length)
  assert.deepEqual(await events('message'), [])
}
async function switchProduct(frame) {
  const input = frame.getByLabel('商品链接', { exact: true })
  const dialog = frame.getByRole('dialog')
  await input.fill(testProduct)
  await button(frame, '数据复盘').click()
  await dialog.getByLabel('汇总数据').fill('访问 7986 次')
  await button(dialog, '关闭').click()
  await button(frame, '开始制作').click()
  await dialog.getByLabel('目标平台').selectOption('YouTube Shorts')
  await dialog.locator('input[type=file]').setInputFiles(resolve(dir, '../data/thumbnails/hero.png'))
  await dialog.locator('.pic').waitFor()
  assert.equal(await dialog.getByLabel('目标平台').inputValue(), 'YouTube Shorts')
  await button(dialog, '关闭').click()
  await button(frame, '清空商品链接').click()
  const other = 'https://shop.example.org/products/other?variant=8'
  await input.fill(other)
  await button(frame, '数据复盘').click()
  assert.equal(await dialog.getByLabel('汇总数据').inputValue(), '')
  await button(dialog, '关闭').click()
  await button(frame, '开始制作').click()
  assert.equal(await dialog.locator('.pic').count(), 0)
  await button(dialog, '发给豆包').click()
  await frame
    .getByText(/任务已交给豆包/)
    .first()
    .waitFor()
  assert.deepEqual((await events('message'))[0].content, [
    { type: 'text', text: buildTask('film', { product: other }) },
  ])
}
async function sendPhoto(frame) {
  const dialog = frame.getByRole('dialog')
  await frame.locator('.hero input[type=file]').setInputFiles(resolve(dir, '../data/thumbnails/hero.png'))
  await dialog.locator('.pic').waitFor()
  await dialog.getByLabel('目标平台').selectOption('YouTube Shorts')
  const scene = dialog.getByLabel('创意方向')
  await scene.fill('x'.repeat(241))
  await button(dialog, '发给豆包').click()
  assert.match(await dialog.getByRole('alert').innerText(), /240/)
  assert.deepEqual(await events('message'), [])
  await scene.fill('缓慢推进')
  const link = dialog.getByLabel('本次商品')
  await link.pressSequentially(testProduct)
  assert.equal(await dialog.locator('.pic').count(), 1)
  assert.equal(await scene.inputValue(), '缓慢推进')
  await link.fill('https://shop.example.org/products/another')
  assert.equal(await dialog.locator('.pic').count(), 0)
  assert.equal(await scene.inputValue(), '')
  await link.fill('')
  await dialog.locator('input[type=file]').setInputFiles(resolve(dir, '../data/thumbnails/hero.png'))
  await dialog.locator('.pic').waitFor()
  await button(dialog, '发给豆包').click()
  await frame
    .getByText(/任务已交给豆包/)
    .first()
    .waitFor()
  const [text, image] = (await events('message'))[0].content
  assert.match(text.text, /优先预览 YouTube Shorts/)
  assert.equal(image.type, 'image')
}
try {
  await explore(await start('explore'))
  await switchProduct(await start('submitted'))
  await sendPhoto(await start('submitted'))
  const styled = await start('submitted')
  await styled.getByLabel('商品链接', { exact: true }).fill(testProduct)
  await button(styled, '预览飞车破空').click()
  await button(styled, '用这个创意').click()
  await button(styled, '发给豆包').click()
  await styled
    .getByText(/任务已交给豆包/)
    .first()
    .waitFor()
  assert.match((await events('message'))[0].content[0].text, /--style drift/)
  await sendLink(await start('submitted'), 'submitted')
  for (const outcome of ['cancelled', 'drafted']) {
    await sendLink(await start(outcome), outcome)
    assert.deepEqual(await events('conversations'), [])
    assert.deepEqual(await events('artifacts'), [])
  }
  assert.deepEqual(errors, [])
  console.log(
    'PASS desk host / sandbox / responsive / tools / storyboard / movie / calendar / projects / confirmed task / cancellation / draft',
  )
} catch (e) {
  if (errors.length) console.error(errors.slice(0, 5))
  throw e
} finally {
  await browser.close()
}
