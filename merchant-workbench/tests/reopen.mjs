import { chromium } from '@playwright/test'
import assert from 'node:assert/strict'
import { resolve, join } from 'node:path'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
const root = await mkdtemp(join(tmpdir(), 'mkt-test-'))
const profile = join(root, 'browser')
const preview = resolve('交付/跨境营销工作台预览.html')
const portable = join(root, 'full.html')
const issues = []
let ctx, p
const load = async (file) => {
  ctx = await chromium.launchPersistentContext(profile, {
    channel: 'chrome',
    headless: true,
    viewport: { width: 920, height: 752 },
  })
  p = ctx.pages()[0] || (await ctx.newPage())
  await p.route('https://**', (r) => r.abort())
  p.on('pageerror', (err) => issues.push(err.message))
  p.setDefaultTimeout(16000)
  await p.goto(pathToFileURL(file).href, { timeout: 45000, waitUntil: 'domcontentloaded' })
  await p.locator('.brand').waitFor()
}
const click = (name) => p.getByRole('button', { name, exact: true }).first().click()
const edit = () => p.getByLabel('营销文案', { exact: true })
const saved = () => p.waitForFunction(() => document.querySelector('.saveFlag')?.textContent === '本机已保存')
try {
  await load(preview)
  await p.getByLabel('商品名或链接').fill('Alpine Trail Desk Organizer')
  await p.locator('.starter input[type=file]').setInputFiles('public/renders/box.png')
  await p.locator('.tinyShot img').waitFor()
  await click('写广告')
  assert.match(await edit().inputValue(), /Alpine Trail/)
  await click('细节')
  const origin = 'Alpine Trail organizer. Pack a cable, a pen and a spare key. </script> <b>test</b>'
  await edit().fill(origin)
  await saved()
  await ctx.close()
  await load(preview)
  assert.equal(await edit().inputValue(), origin)
  assert.ok(await p.locator('.mk-item img').evaluate((el) => el.naturalWidth > 0))
  await click('我的项目')
  const download = p.waitForEvent('download')
  await click('另存副本')
  const file = await download
  assert.match(file.suggestedFilename(), /\.html$/)
  await file.saveAs(portable)
  await ctx.close()
  await load(portable)
  assert.equal(await edit().inputValue(), origin)
  await click('用这版做口播')
  const intro = await edit().inputValue()
  assert.match(intro, /Alpine Trail/)
  await edit().fill('One tray for your desk. Which item would you add?')
  await saved()
  await ctx.close()
  await load(portable)
  assert.equal(await edit().inputValue(), 'One tray for your desk. Which item would you add?')
  await click('返回首页')
  assert.ok(await p.locator('.productPreview img').evaluate((el) => el.naturalWidth > 0))
  await p.getByRole('button', { name: /^飞车破幕/ }).click()
  assert.match(await p.getByLabel('可编辑分镜').inputValue(), /Alpine Trail/)
  await ctx.close()
  await load(preview)
  await click('返回首页')
  await click('继续写广告文案')
  assert.equal(await edit().inputValue(), origin)
  await click('我的项目')
  await p.locator('input[accept=".html,.htm"]').setInputFiles(portable)
  await click('接着做')
  assert.equal(await edit().inputValue(),origin)
  assert.deepEqual(issues, [])
  console.log(
    'PASS real browser profile exit & restart, image / ad / scene, independent self-contained HTML, edited voiceover and original version isolated',
  )
} finally {
  await ctx?.close()
  await rm(root, { recursive: true, force: true })
}
