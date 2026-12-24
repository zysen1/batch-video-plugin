import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { chromium } from '@playwright/test'

// Simulate a side panel with an opaque origin and no authenticated services.
const html = await readFile(process.argv[2] || '交付/跨境营销工作台预览.html', 'utf8')
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 320, height: 760 } })
  const errors = []
  page.setDefaultTimeout(8000)
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route('**/*', (request) =>
    request.request().url() === 'https://panel.test/'
      ? request.fulfill({ contentType: 'text/html; charset=utf-8', body: html })
      : request.abort(),
  )
  await page.setContent(
    '<style>body{margin:0}iframe{display:block;border:0;width:100%;height:100vh}</style><iframe sandbox="allow-scripts allow-forms" src="https://panel.test/"></iframe>',
  )
  const frame = page.frameLocator('iframe')
  const button = (name) => frame.getByRole('button', { name, exact: true })
  const search = frame.getByLabel('搜索营销任务')
  const tasks = frame.locator('.mk-task')
  const click = (name) => button(name).first().click()
  async function grid() {
    await click('全部工具')
    await search.waitFor()
    assert.equal(await search.inputValue(), '')
    assert.equal(await button('全部').getAttribute('aria-pressed'), 'true')
    assert.equal(await tasks.count(), 24)
  }
  async function checkNav(label) {
    const action = button('全部工具')
    await action.waitFor()
    assert.equal(await action.innerText(), '全部工具', label)
    const bounds = await frame.locator('.mast').evaluate((bar) => {
      const controls = [...bar.querySelectorAll('button, .region')].filter((e) => e.offsetWidth)
      const boxes = controls.map((e) => e.getBoundingClientRect())
      return boxes.every(
        (r, i) => r.left >= 0 && r.right <= innerWidth + 0.5 && (!i || r.left >= boxes[i - 1].right - 0.5),
      ) && bar.scrollWidth <= bar.clientWidth + 1
    })
    assert.ok(bounds, 'navigation clipped ' + label)
    assert.ok(await button('返回首页').isVisible())
    assert.ok(await button('我的项目').first().isVisible())
    assert.ok(await frame.getByLabel('切换市场').isVisible())
  }
  await frame.getByLabel('商品名或链接', { exact: true }).fill('ORBIT Beverage Can')
  await grid()
  await click('处理退款争议')
  await click('与描述不符')
  await click('预览豆包任务')
  await frame.getByText('ORBIT Beverage Can', {exact: true}).first().waitFor()
  assert.equal(await frame.getByText('VELA 户外保温壶', {exact: true}).count(), 0)
  await click('关闭')
  await grid()
  const names = await tasks.evaluateAll((elements) => elements.map((e) => e.ariaLabel))
  await click('常用')
  assert.equal(await tasks.count(), 6)
  await search.fill('广告词')
  await click('写广告文案')
  const draft = frame.getByLabel('营销文案', { exact: true })
  await draft.fill('Keep this draft across tool changes.')
  await button('保留进度').waitFor()
  for (const width of [320, 354, 380, 381, 390, 432, 570, 571, 600, 601, 743, 744, 940]) {
    await page.setViewportSize({ width, height: 760 })
    await checkNav(width)
  }
  await page.setViewportSize({ width: 320, height: 760 })
  await grid()
  for (const name of names) {
    await search.fill(name)
    await click(name)
    await checkNav(name)
    if (name === '写广告文案') assert.equal(await draft.inputValue(), 'Keep this draft across tool changes.')
    await grid()
  }
  await click('我的项目')
  await checkNav('我的项目')
  await grid()
  await search.fill('广告词')
  await click('返回首页')
  await grid()
  assert.deepEqual(errors, [])
  console.log('PASS 24 tools and projects at 320px, 13 header widths, filter reset, draft and common navigation')
} finally {
  await browser.close()
}
