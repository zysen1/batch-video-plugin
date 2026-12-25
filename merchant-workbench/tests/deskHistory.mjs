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
            experimental: { 'doubao/workbench': { listConversations: {}, listArtifacts: {} } },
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
      // Old hosts sometimes return a successful JSON-RPC envelope for
      // ui/message without a Doubao submission receipt.
      frame.contentWindow.postMessage({ jsonrpc: '2.0', id, result }, '*')
    })
    frame.src = url
  }, app + 'index.html')

  const frame = page.frameLocator('iframe')
  const button = (name) => frame.getByRole('button', { name, exact: true })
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
  assert.deepEqual(calls.filter(([, cursor]) => cursor), [
    ['doubao/listWorkbenchConversations', 'same-cursor'],
    ['doubao/listWorkbenchArtifacts', 'more-media'],
  ])
  assert.equal(calls.filter(([name]) => name === 'ui/message').length, 1)
  assert.equal(calls.filter(([name]) => name === 'doubao/deepLink').length, 0)
  assert.deepEqual(failures, [])
  console.log('PASS desk history / legacy receipt / unavailable navigation / paging / overlaps / filters')
} finally {
  await browser.close()
}
