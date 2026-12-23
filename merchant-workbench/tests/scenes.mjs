import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { readFile, mkdir, mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import assert from 'node:assert/strict'
import { scenes } from '../src/domain.js'

const b = await chromium.launch({ channel: 'chrome', headless: true })
const root = process.env.OUTPUT || (await mkdtemp(tmpdir() + '/merchant-'))
await mkdir(root, { recursive: true })
const p = await b.newPage({ viewport: { width: 920, height: 680 } })
p.setDefaultTimeout(35000)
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
try {
  await p.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, { waitUntil: 'domcontentloaded' })
  await label('商品名或链接').fill('NOVA Beverage Can')
  await btn('豆包联网查证')
  await p.locator('dialog .original summary').click()
  const msg = await label('豆包任务').inputValue()
  assert.doesNotMatch(msg, /NOVA|VE-01|VELA/)
  await btn('关闭')
  for (const s of [...scenes].reverse()) {
    await p.locator('.sceneOpen').filter({ hasText: s.title }).click()
    assert.match(await label('可编辑分镜').inputValue(), /NOVA/)
    if (s.id === 'rocket') {
      await p.locator('.ws-native summary').click()
      for (const [action, expected] of [
        ['剪映 · 分轨精剪', /剪映插件/],
        ['即梦 · 动态场景', /即梦插件/],
      ]) {
        await btn(action)
        await p.locator('dialog .original summary').click()
        assert.match(await label('豆包任务').inputValue(), expected)
        await btn('关闭')
      }
      await screen('creative')
      await btn('调整 3D 包装')
      await p.locator('input[placeholder="留空则不印字"]').fill('NOVA')
      await btn('生成同款短片')
    } else await btn('生成同款 · 6 秒')
    await p.locator('.ws-view video[controls],.ws-form [role=alert]').first().waitFor({ timeout: 80000 })
    await label('成片预览').evaluate((v) => v.play())
    await p.waitForFunction(() => document.querySelector('video[controls]').currentTime > 0.16)
    const props = await label('成片预览').evaluate((v) => {
      v.pause()
      return [v.videoWidth, v.videoHeight, v.duration]
    })
    assert.equal(props[0], 720)
    assert.equal(props[1], 1280)
    assert.ok(Math.abs(props[2] - 6) < 0.2)
    assert.equal(await label('画面标题').inputValue(), 'NOVA')
    assert.equal(await label('开头字幕').inputValue(), s.en)
    await screen('ready-' + s.id)
    const [dl] = await Promise.all([p.waitForEvent('download'), btn('保存 MP4')])
    const path = root + '/' + s.id + '.mp4'
    await dl.saveAs(path)
    const data = await readFile(path)
    assert.equal(data.toString('ascii', 4, 8), 'ftyp')
    assert.ok(data.includes(Buffer.from('avc1')) && data.includes(Buffer.from('mp4a')) && data.length > 48000)
    console.log(s.id, props, data.length)
    await btn('返回首页')
  }
  assert.deepEqual(errors, [])
  console.log('PASS all five scenes, 3D roundtrip, native tools, playback and export')
} catch (e) {
  console.log((await p.locator('body').innerText()).slice(-570))
  throw e
} finally {
  await b.close()
}
