import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { readFile, mkdir, mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'

const b = await chromium.launch({ channel: 'chrome', headless: true })
const root = process.env.OUTPUT || (await mkdtemp(tmpdir() + '/merchant-'))
await mkdir(root, { recursive: true })
const p = await b.newPage({ viewport: { width: 920, height: 635 } })
p.setDefaultTimeout(20000)
const errors = []
p.on('pageerror', (e) => errors.push(e.message))
await p.route('https://**', (r) => r.abort())
const btn = (name) => p.getByRole('button', { name, exact: true }).first().click()
const label = (name) => p.getByLabel(name, { exact: true })
const screen = async (name) => {
  if (process.env.OUTPUT) await p.screenshot({ path: root + '/' + name + '.png' })
  const extra = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  assert.ok(extra <= 0, name + ' overflow ' + extra)
}
const goto = async () =>
  p.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, { waitUntil: 'domcontentloaded' })
const render = async (name, seconds, width, height) => {
  await btn('自动剪片 · ' + seconds + ' 秒')
  await p.locator('.ws-view video[controls],.ws-form [role=alert]').first().waitFor({ timeout: 80000 })
  assert.equal(
    await p
      .locator('.ws-form [role=alert]')
      .textContent({ timeout: 100 })
      .catch(() => ''),
    '',
  )
  const video = label('成片预览')
  await video.evaluate((v) => v.play())
  await p.waitForFunction(() => document.querySelector('video[controls]').currentTime > 0.15)
  const props = await video.evaluate((v) => {
    v.pause()
    return [v.videoWidth, v.videoHeight, v.duration, v.webkitDecodedFrameCount]
  })
  assert.equal(props[0], width)
  assert.equal(props[1], height)
  assert.ok(Math.abs(props[2] - seconds) < 0.2)
  await screen(name)
  const [dl] = await Promise.all([p.waitForEvent('download'), btn('保存 MP4')])
  const path = root + '/' + name + '.mp4'
  await dl.saveAs(path)
  const data = await readFile(path)
  assert.equal(data.toString('ascii', 4, 8), 'ftyp')
  assert.ok(data.includes(Buffer.from('avc1')) && data.length > 18000)
  assert.equal(data.includes(Buffer.from('mp4a')), await label('原创节拍').isChecked())
  console.log(name, props.slice(0, 3), data.length)
  return path
}
try {
  await goto()
  await btn('3D 建模')
  await btn('易拉罐')
  await screen('studio')
  await btn('Blender 建模')
  await p.locator('dialog summary').first().click()
  assert.match(await label('豆包任务').inputValue(), /merchant.py.*can/)
  await btn('关闭')
  await btn('生成旋转短片')
  await p.locator('.ws-form').waitFor({ timeout: 40000 })
  assert.equal(await p.locator('.ws-strip img').count(), 1)
  assert.equal(await label('画面标题').inputValue(), 'VELA')
  for (const field of ['成片画幅', '成片时长', '画面标题', '构图', '结尾引导']) {
    assert.ok(
      await label(field).evaluate(
        (el) => el.getBoundingClientRect().right <= el.parentElement.getBoundingClientRect().right + 1,
      ),
    )
  }
  await screen('cut')
  await p.setViewportSize({ width: 355, height: 744 })
  await screen('narrow')
  await p.setViewportSize({ width: 920, height: 640 })
  const video = await render('spin', 6, 720, 1280)
  await btn('安排发布')
  await label('运营平台').waitFor()
  await btn('返回首页')
  await btn('自动剪片')
  await label('成片预览').waitFor()
  await btn('移除镜头 1')
  await label('选择剪辑素材').setInputFiles(['public/art/camp.jpg', video])
  await btn('前移镜头 2')
  await label('成片画幅').selectOption('1:1')
  await label('画面标题').fill('Studio')
  await label('结尾引导').fill('See the collection')
  await label('构图').selectOption('dark')
  await label('原创节拍').uncheck()
  await render('mixed', 6, 900, 900)
  await btn('移除镜头 1')
  await label('成片时长').selectOption('10')
  await label('成片画幅').selectOption('16:9')
  await label('构图').selectOption('fill')
  await render('wide', 10, 1280, 720)
  await btn('移除镜头 1')
  await label('选择剪辑素材').setInputFiles({
    name: 'wrong.jpg',
    mimeType: 'image/jpeg',
    buffer: Buffer.from('test'),
  })
  await btn('自动剪片 · 10 秒')
  await p.locator('.ws-form [role=alert]').waitFor()
  await btn('重载示例')
  await btn('自动剪片 · 10 秒')
  await btn('取消')
  await btn('豆包找素材')
  await p.locator('dialog summary').first().click()
  assert.match(await label('豆包任务').inputValue(), /exportdesk-shot-lab.*商用许可/)
  await btn('关闭')
  await btn('返回首页')
  await label('商品名或链接').fill('ELIO 玻璃罐')
  await p.locator('.starter input[type=file]').setInputFiles('public/art/camp.jpg')
  await p.locator('.tinyShot').waitFor()
  await btn('自动剪片')
  assert.equal(await p.locator('.ws-strip img').count(), 1)
  assert.equal(await label('画面标题').inputValue(), 'ELIO 玻璃罐')
  await btn('交给豆包精剪')
  await p.locator('dialog summary').first().click()
  const msg = await label('豆包任务').inputValue()
  assert.match(msg, /ELIO/)
  assert.doesNotMatch(msg, /VELA/)
  assert.deepEqual(errors, [])
  console.log(
    'PASS 3D rotation, 3 aspect ratios, actual MP4 playback and export, audio, video import, reorder, errors, cancel, handoff and custom product',
  )
} catch (e) {
  console.log((await p.locator('body').innerText()).slice(-480))
  throw e
} finally {
  await b.close()
}
