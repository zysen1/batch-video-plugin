import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'

const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 830 } })
  const errors = [],
    requests = []
  page.on('pageerror', (e) => errors.push(e.message))
  await page.route(/^https?:/, (route) => {
    requests.push(route.request().url())
    return route.abort()
  })
  await page.addInitScript(() =>
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (text) => {
          window.testCopy = text
        },
      },
    }),
  )
  page.setDefaultTimeout(9000)
  page.setDefaultNavigationTimeout(45000)
  const click = (name) => page.getByRole('button', { name, exact: true }).first().click()
  const field = (name) => page.getByLabel(name, { exact: true })
  await page.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, {
    waitUntil: 'domcontentloaded',
  })
  await click('全部工具')
  await click('商品素材')
  const toggle = page.locator('.voc-trigger')
  assert.equal(await toggle.getAttribute('aria-expanded'), 'false')
  await toggle.click()
  const before = requests.length
  const input = field('买家评论原文')
  const refine = page.locator('.voc-actions .primary')
  const question = page.locator('.voc-idea p').first()
  const brief = page.locator('.voc-quotes')
  const evidence = brief.locator('input')
  const note = 'The lid leaks when tipped. jane@example.com Order #AB-48231 +1 202 555 0100'
  await input.fill(
    [
      note,
      note,
      'Small leak when it falls. Do not copy this line.',
      'Too heavy to carry.',
      'It fits my bag.',
    ].join('\n'),
  )
  assert.match(await page.locator('.voc-panel').innerText(), /去重后 4 条/)
  assert.equal(await evidence.count(), 2)
  assert.equal(await refine.isDisabled(), true)
  assert.doesNotMatch(await brief.innerText(), /jane|example\.com|48231|555/)
  assert.match(await question.innerText(), /tips over/)
  await click('复制问句')
  assert.equal(await page.evaluate(() => window.testCopy), await question.innerText())
  await evidence.first().check()
  await refine.click()
  await page.locator('dialog .original summary').click()
  assert.equal(await page.locator('dialog').getByRole('button', { name: '存草稿' }).count(), 0)
  assert.match(await page.locator('dialog .hint').innerText(), /不另存项目/)
  const prompt = await field('豆包任务').inputValue()
  assert.match(prompt, /lid leaks/)
  assert.match(prompt, /对客广告草稿/)
  assert.doesNotMatch(prompt, /jane|example\.com|48231|555|Do not copy|heavy to carry|fits my bag/)
  await click('关闭')
  await click('尺寸与适配 · 1')
  assert.ok(await refine.isDisabled())
  assert.match(await page.locator('.voc-body').innerText(), /仅有一条/)
  await field('广告问句语言').selectOption('DE')
  assert.match(await question.innerText(), /Passt/)
  await field('广告问句语言').selectOption('JP')
  assert.match(await question.innerText(), /収まりますか/)
  await input.fill('Die Größe passt nicht.\nサイズが大きすぎます。')
  assert.equal(await evidence.count(), 2)
  await input.fill(Array.from({ length: 6 }, (_, i) => 'It leaks ' + i).join('\n'))
  for (let i = 0; i < 5; i++) await evidence.nth(i).check()
  assert.ok(await evidence.last().isDisabled())
  await input.fill('Leaked while hiking.\nThis looks nice.')
  assert.ok(await refine.isDisabled())
  await click('待人工归类 · 1')
  assert.match(await brief.innerText(), /looks nice/)
  for (const width of [960, 420, 355]) {
    await page.setViewportSize({ width, height: 790 })
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth - innerWidth), 0)
  }
  await click('清空')
  assert.equal(await input.inputValue(), '')
  await input.fill('Do not persist this review text.')
  await toggle.click()
  await toggle.click()
  assert.equal(await input.inputValue(), '')
  assert.equal(requests.length, before)
  assert.deepEqual(errors, [])
  console.log(
    'Buyer reviews passed local clustering, excerpt consent, masking, languages, copy, resets and narrow layouts.',
  )
} finally {
  await browser.close()
}
