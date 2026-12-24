// Browser-level merchant check. Uses live public feeds, falling back to a merchant-supplied motif.
import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { mkdir, mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { pathToFileURL } from 'node:url'
import assert from 'node:assert/strict'
const dir = process.env.OUTPUT || (await mkdtemp(tmpdir() + '/orbit-'))
await mkdir(dir, { recursive: true })
const browser = await chromium.launch({ channel: 'chrome', headless: true })
const p = await browser.newPage({ viewport: { width: 920, height: 580 } })
p.setDefaultTimeout(90000)
const label = (name) => p.getByLabel(name, { exact: true })
const btn = (name) => p.getByRole('button', { name, exact: true }).first()
const click = (name) => btn(name).click()
const capture = async (name) => p.screenshot({ path: dir + '/' + name + '.png' })
const errors = []
p.on('pageerror', (e) => errors.push(e.message))
try {
  await p.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, { waitUntil: 'domcontentloaded' })
  await label('商品名或链接').fill('ORBIT Beverage Can')
  await label('关注领域').selectOption('space')
  await p.locator('.live-strip[aria-busy=false]').waitFor()
  const live = p.locator('.live-strip')
  console.log((await live.innerText()).slice(0, 330))
  await capture('feed')
  const hasNews = await live.locator('.live-source').count()
  if (!hasNews) {
    await click('粘贴热点')
    await label('热点标题或画面描述').fill('火箭回收，着陆瞬间切换到饮料罐')
  }
  await live.getByRole('button', { name: '做同款', exact: true }).click()
  const hook = 'Ready for touchdown?'
  await label('前两秒字幕').fill(hook)
  await capture('board')
  await click('调整 3D 包装')
  await p.locator('input[placeholder="留空则不印字"]').fill('ORBIT')
  await p.getByLabel(/直径.*mm/).fill('58')
  await p.getByLabel(/总高.*mm/).fill('148')
  await label('自定义主体颜色').fill('#fff2da')
  if (process.env.LABEL) {
    await label('上传包装标签').setInputFiles(process.env.LABEL)
    await p.locator('button[aria-pressed=true]').filter({ hasText: '整圈贴图' }).waitFor()
  }
  if (process.env.LABEL) {
    await click('正面标签')
    assert.equal(await btn('正面标签').getAttribute('aria-pressed'), 'true')
    await click('整圈贴图')
  }
  await capture('pack')
  await click('生成同款短片')
  await label('成片预览').waitFor({ timeout: 180000 })
  await capture('export')
  assert.equal(await label('开头字幕').inputValue(), hook)
  assert.equal(await label('画面标题').inputValue(), 'ORBIT')
  const button = btn('保存 MP4'),
    rect = await button.boundingBox()
  assert(rect.y >= 0 && rect.y + rect.height <= 580, JSON.stringify(rect))
  const [download] = await Promise.all([p.waitForEvent('download'), button.click()])
  await download.saveAs(dir + '/ORBIT.mp4')
  const video = await label('成片预览').evaluate(async (v) => {
    await v.play()
    v.pause()
    return [v.videoWidth, v.videoHeight, v.duration]
  })
  assert.equal(video[0], 720)
  assert(Math.abs(video[2] - 6) < 0.15)
  await click('回到分镜')
  assert.equal(await label('前两秒字幕').inputValue(), hook)
  await click('调整 3D 包装')
  assert.equal(await p.getByLabel(/总高.*mm/).inputValue(), '148')
  assert.equal(await p.getByLabel(/直径.*mm/).inputValue(), '58')
  if (process.env.LABEL)
    await p.locator('button[aria-pressed=true]').filter({ hasText: '整圈贴图' }).waitFor()
  assert.deepEqual(errors, [])
  console.log('PASS', hasNews ? 'public feed' : 'manual source', video, 'export, hook & packaging retained')
} catch (e) {
  console.log((await p.locator('body').innerText()).slice(-430))
  await capture('debug')
  throw e
} finally {
  await browser.close()
}
