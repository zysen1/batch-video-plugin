// Run after building desk-build. Exercise the published page inside an
// opaque-origin sandbox, with local protocol fixtures and no network access.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const host = 'https://desktop.test/'
const app = 'https://workbench.test/'
const exe = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const browser = await chromium.launch({
  headless: true,
  ...(existsSync(exe) ? { executablePath: exe } : {}),
})
try {
  const page = await browser.newPage({ viewport: { width: 800, height: 720 }, serviceWorkers: 'block' })
  const failures = []
  page.setDefaultTimeout(5000)
  page.on('pageerror', (e) => failures.push(e.message))
  page.on('popup', () => failures.push('unrequested popup'))
  const html = '<iframe sandbox="allow-scripts allow-forms" style="width:98vw;height:94vh"></iframe>'
  await page.route('**/*', async (route) => {
    const url = route.request().url()
    if (url === host) return route.fulfill({ contentType: 'text/html', body: html })
    if (url === app + 'index.html') {
      const name = url.slice(app.length)
      return route.fulfill({
        contentType: 'text/html; charset=utf-8',
        body: readFileSync(new URL('../desk-build/' + name, import.meta.url)),
      })
    }
    failures.push('unexpected request')
    return route.abort()
  })
  await page.goto(host)
  await page.evaluate((url) => {
    const frame = document.querySelector('iframe')
    const source = { conversationId: 'c1', openLink: 'https://unsupported.invalid/legacy' }
    const recent = { ...source, title: '野营装备', updatedAt: 1000 }
    const file = { sourceConversation: source, type: 'file', artifactId: 'a1', name: '营灯.mp4' }
    window.calls = []
    window.opens = []
    window.addEventListener('message', (e) => {
      if (e.source !== frame.contentWindow || e.data?.jsonrpc !== '2.0' || e.data.id == null) return
      const { method, id, params = {} } = e.data
      const cursor = params.cursor
      window.calls.push([method, cursor || ''])
      let result = {}
      if (method === 'ui/initialize') {
        result = {
          protocolVersion: params.protocolVersion,
          hostInfo: { name: 'HistoryFixture', version: '1.0.0' },
          hostContext: { platform: 'desktop', theme: 'light', displayMode: 'fullscreen' },
          hostCapabilities: {
            message: {},
            experimental: window.noHistory
              ? {}
              : { 'doubao/workbench': { listConversations: {}, listArtifacts: {} } },
          },
        }
      }
      if (method === 'doubao/listWorkbenchConversations') {
        result = cursor
          ? {
              items: [recent, { ...source, conversationId: 'c2', title: '随行咖啡杯' }],
              nextCursor: 'same-cursor',
            }
          : { items: [recent], nextCursor: 'same-cursor' }
      }
      if (method === 'doubao/listWorkbenchArtifacts') {
        result = cursor
          ? { items: [file, { ...file, artifactId: 'a2', name: '咖啡杯.mp4' }] }
          : { items: [{ ...file, state: 'deleted' }], nextCursor: 'more-media' }
      }
      let error
      if (method.startsWith('doubao/listWorkbench')) {
        if (window.mode === 'empty') result = { items: [] }
        if (window.mode === 'failure') {
          if (method === 'doubao/listWorkbenchConversations') error = { code: -32001, message: 'unavailable' }
          else result = { items: [{ missing: 'artifactId' }] }
        }
      }
      // A legacy host can return {} without any submission receipt.
      if (method === 'ui/message' && window.receipt) result = { _meta: { 'doubao/message': window.receipt } }
      if (method === 'doubao/deepLink') {
        window.opens.push(params.url)
        if (window.rejectOpen) error = { code: -32601, message: 'unsupported' }
      }
      frame.contentWindow.postMessage({ jsonrpc: '2.0', id, ...(error ? { error } : { result }) }, '*')
    })
    frame.src = url
  }, app + 'index.html')

  const frame = page.frameLocator('iframe')
  const button = (name) => frame.getByRole('button', { name, exact: true })
  await button('更多工具').click()
  await frame.getByLabel('商品链接', { exact: true }).fill('https://shop.example.org/products/travel')
  await button('开始制作').click()
  await button('发给豆包').click()
  const dialog = frame.getByRole('dialog')
  await dialog.getByRole('alert').waitFor()
  assert.match(await dialog.getByRole('alert').innerText(), /请先查看会话和草稿/)
  assert.equal(await frame.getByText(/任务已交给豆包/).count(), 0)
  await button('关闭').click()
  await frame.getByRole('navigation').getByRole('button', { name: '我的项目' }).click()
  assert.equal(await frame.getByText('本次已提交的任务').count(), 0)
  await frame.getByText('野营装备', { exact: true }).click()
  await frame.getByText(/请在豆包左侧.*野营装备/).waitFor()
  const search = frame.getByLabel('搜索当前列表')
  await search.fill('咖啡杯')
  await frame.getByText('已加载的记录中没有匹配项').waitFor()
  await button('加载更多').click()
  await frame.getByText('随行咖啡杯', { exact: true }).waitFor()
  assert.equal(await button('加载更多').count(), 0, 'a repeated cursor should terminate pagination')
  await search.fill('')
  assert.equal(await frame.getByText('野营装备', { exact: true }).count(), 1)
  await button('素材与成片').click()
  assert.equal(await frame.getByText('营灯.mp4', { exact: true }).count(), 0)
  await button('加载更多').click()
  await frame.getByText('咖啡杯.mp4', { exact: true }).waitFor()
  assert.equal(await button('加载更多').count(), 0)
  const calls = await page.evaluate(() => window.calls)
  assert.deepEqual(
    calls.filter(([, cursor]) => cursor),
    [
      ['doubao/listWorkbenchConversations', 'same-cursor'],
      ['doubao/listWorkbenchArtifacts', 'more-media'],
    ],
  )
  assert.equal(calls.filter(([name]) => name === 'ui/message').length, 1)
  assert.equal(calls.filter(([name]) => name === 'doubao/deepLink').length, 0)

  const refresh = async (mode) => {
    await page.evaluate((mode) => {
      window.mode = mode
    }, mode)
    await button('刷新列表').click()
  }
  await refresh('failure')
  await frame.getByText(/刷新失败/).waitFor()
  assert.equal(await frame.getByText('咖啡杯.mp4', { exact: true }).count(), 1)
  await button('商品会话').click()
  await frame.getByText(/刷新失败/).waitFor()
  assert.equal(await frame.getByText('随行咖啡杯', { exact: true }).count(), 1)
  await refresh('empty')
  await frame.getByText('暂无记录', { exact: true }).waitFor()
  assert.equal(await frame.getByText(/刷新失败/).count(), 0)
  await refresh('failure')
  await frame.getByText('会话列表读取失败').waitFor()
  await button('素材与成片').click()
  await frame.getByText('素材列表读取失败').waitFor()
  await refresh('ok')
  await button('加载更多').click()
  await frame.getByText('营灯.mp4', { exact: true }).waitFor()

  // Re-create the iframe to negotiate a host with no history methods.
  const newPage = async () => {
    await page.evaluate(() => {
      window.noHistory = true
      window.calls = []
      window.opens = []
      window.rejectOpen = false
      document.querySelector('iframe').src = 'about:blank'
    })
    await frame.getByRole('navigation').waitFor({ state: 'hidden' })
    await page.evaluate((url) => {
      document.querySelector('iframe').src = url
    }, app + 'index.html')
    await button('更多工具').click()
    await frame.getByLabel('商品链接', { exact: true }).waitFor()
  }
  const send = async (product, id) => {
    await page.evaluate((conversationId) => {
      window.receipt = { status: 'submitted', conversationId }
    }, id)
    await frame.getByLabel('商品链接', { exact: true }).fill(product)
    await button('开始制作').click()
    await button('发给豆包').click()
    await dialog.waitFor({ state: 'hidden' })
    await frame.getByRole('navigation').getByRole('button', { name: '我的项目' }).click()
    await frame.getByText('当前豆包未提供会话列表').waitFor()
  }
  await newPage()
  const first = 'https://shop.example.org/tripod?variant=blue'
  const second = 'https://shop.example.org/tripod?variant=orange'
  const id = '786234567891234567891'
  await send(first, id)
  const receipts = frame.locator('.session .recentRow')
  const firstRow = receipts.filter({ hasText: first })
  const open = firstRow.getByRole('button', { name: '打开原会话' })
  await open.waitFor()
  assert.deepEqual(await page.evaluate(() => window.opens), [])
  await open.click()
  await page.waitForFunction(() => window.opens.length === 1)
  assert.deepEqual(await page.evaluate(() => window.opens), [
    'sslocal://flow/chat/chat_page?conversation_id=' + id,
  ])
  await button('素材与成片').click()
  await frame.getByText('当前豆包未提供素材列表').waitFor()
  assert.equal(
    (await page.evaluate(() => window.calls)).filter(([method]) => method.startsWith('doubao/listWorkbench'))
      .length,
    0,
  )
  await page.evaluate(() => {
    window.rejectOpen = true
  })
  await open.click()
  await frame.getByText(/未能打开会话，请从豆包左侧/).waitFor()
  assert.equal(await page.evaluate(() => window.opens.length), 2)
  await frame.getByRole('navigation').getByRole('button', { name: '创作台' }).click()
  await page.waitForTimeout(2050) // Keep the host submit rate limit intact.
  await frame.getByLabel('商品链接', { exact: true }).fill(second)
  await page.evaluate(() => {
    window.receipt = { status: 'submitted' }
  })
  await button('开始制作').click()
  await button('发给豆包').click()
  await dialog.waitFor({ state: 'hidden' })
  await frame.getByRole('navigation').getByRole('button', { name: '我的项目' }).click()
  await button('商品会话').click()
  const secondRow = receipts.filter({ hasText: second })
  await secondRow.getByText('从左侧「最近」打开').waitFor()
  assert.equal(await secondRow.getByRole('button').count(), 0)
  assert.equal(await open.count(), 1)
  for (const width of [1024, 320]) {
    await page.setViewportSize({ width, height: 780 })
    assert.ok(await frame.locator('html').evaluate((el) => el.scrollWidth <= el.clientWidth + 1))
    if (process.env.HISTORY_SHOTS)
      await page.screenshot({ path: process.env.HISTORY_SHOTS + '-' + width + '.png' })
  }
  for (const bad of [12, {}, '  ', '..', 'x&open_new_conversation=1']) {
    await newPage()
    await send(first, bad)
    await firstRow.getByText('从左侧「最近」打开').waitFor()
    assert.equal(await firstRow.getByRole('button').count(), 0)
    assert.deepEqual(await page.evaluate(() => window.opens), [])
  }
  assert.deepEqual(failures, [])
  console.log(
    'PASS desk history / paging / overlaps / filters / failed refresh / empty / unsupported / receipt deep links / invalid IDs',
  )
} finally {
  await browser.close()
}
