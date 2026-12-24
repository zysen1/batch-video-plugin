import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { strict as assert } from 'node:assert'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const p = await browser.newPage({ viewport: { width: 964, height: 825 } })
  p.setDefaultTimeout(20000)
  const errs = []
  p.on('pageerror', (e) => {
    console.error(e)
    errs.push(e)
  })
  await p.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, {
    waitUntil: 'domcontentloaded',
  })
  const btn = (name) => p.getByRole('button', { name, exact: true }).first().click()
  async function shot(key, width = 964) {
    await p.setViewportSize({ width, height: 860 })
    await p.evaluate(() => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))))
    await p.screenshot(process.env.PREVIEW_SHOTS ? { path: '.scratch/' + key + '.png' } : {})
    const extra = await p.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
    if (extra > 0) errs.push(key + ' overflows by ' + extra + 'px')
  }
  await p.getByLabel('商品名或链接').waitFor()
  for (const name of ['自动剪片', '热点雷达', '今日运营', '店铺上新']) {
    assert.ok(await p.getByRole('button', { name, exact: true }).isVisible(), name)
  }
  await shot('live', 1110)
  await p.screenshot({ ...(process.env.PREVIEW_SHOTS && { path: 'docs/工作台首页.png' }), fullPage: true })
  await shot('mobile', 377)
  await shot('wide', 1320)
  await p.setViewportSize({ width: 964, height: 860 })
  await p.locator('button.sceneOpen').first().click()
  await shot('creative')
  await btn('交给豆包制作')
  await shot('send')
  await btn('关闭')
  await btn('返回首页')
  for (let k of ['3D 建模', '商品素材', '社媒运营', '店铺上新', '获客复盘', '热点雷达']) {
    await btn('全部工具')
    assert.equal(await p.locator('.mk-task').count(), 24)
    await btn(k)
    if (k === '3D 建模') await p.locator('canvas').first().waitFor({ state: 'attached' })
    await shot(k)
    await shot(k + '-small', 355)
    await btn('返回首页')
    await p.setViewportSize({ width: 964, height: 860 })
  }
  await btn('全部工具')
  await shot('tools')
  await shot('tools-small', 355)
  await btn('返回首页')
  const product = p.getByLabel('商品名或链接')
  await product.fill('http://shop.example/products/box')
  await btn('做短片')
  await p.getByText('请用不含登录凭证的公开 HTTPS 商品链接').waitFor()
  const link = 'https://shop.example/products/gift-box?variant=blue'
  await product.fill(link)
  await btn('做短片')
  await p.locator('dialog .original summary').click()
  const request = await p.getByLabel('豆包任务').inputValue()
  assert.ok(request.includes(link))
  assert.doesNotMatch(request, /VELA|VE-01|600 mL/)
  await btn('关闭')
  await shot('starter-url-small', 355)
  assert.deepEqual(errs, [])
  console.log(
    'PASS  First product URL, four shortcuts, 24 tools, six workspaces, storyboard and send dialog, 355–1320px preview layouts',
  )
} finally {
  await browser.close()
}
