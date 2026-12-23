import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { strict as assert } from 'node:assert'
import { readFile } from 'node:fs/promises'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 810 } })
  page.setDefaultTimeout(9700)
  const issues = []
  page.on('pageerror', (e) => {
    console.error(e.message)
    issues.push(e)
  })
  await page.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, {
    waitUntil: 'domcontentloaded',
    timeout: 30000,
  })
  const btn = (name) => page.getByRole('button', { name, exact: true }).first().click()
  const home = () => btn('返回首页')
  const select = (name, val) => page.getByLabel(name, { exact: true }).selectOption(val)
  const download = async (name) => {
    let [download] = await Promise.all([page.waitForEvent('download'), btn(name)])
    return await readFile(await download.path())
  }
  const snap = (name) =>
    page.screenshot(process.env.PREVIEW_SHOTS ? { path: '.scratch/' + name + '.png' } : {})
  const restore = async () => {
    await page.locator('.saveFlag').filter({ hasText: '本机已保存' }).waitFor()
    await page.reload({ waitUntil: 'domcontentloaded', timeout: 45000 })
    await page.getByTitle('已恢复上次保存在本机的项目。').waitFor()
  }
  const backup = async () => {
    if (!(await page.locator('.oldBackup').isVisible())) await btn('我的项目')
    await page.locator('.oldBackup:not([open]) > summary').click()
  }
  await page.locator('.ws-gif img').evaluate(im=>im.decode())
  assert.equal(await page.locator('video').count(),0)
  await snap('home')
  await select('切换市场', 'DE')
  await page.getByRole('button', { name: /^飞车破幕/ }).click()
  await btn('换成我的商品')
  await page.locator('dialog input[type=file]').setInputFiles('public/renders/box.png')
  await page.locator('dialog .drop img').waitFor()
  await page.getByPlaceholder('有图或链接时可以稍后补充').fill('便携收纳盒')
  await page.getByPlaceholder('粘贴公开商品链接，可选').fill('https://merchant.example/box?variant=55')
  await page.locator('dialog summary').click()
  await page.getByPlaceholder('品牌名称').fill('RAD')
  await page.getByPlaceholder('用于当地店铺').fill('Reisebox')
  await page.getByPlaceholder('只填写已核实的规格、材质、功能').fill('Eisblau\nRechteckig')
  await page.getByPlaceholder('留空自动生成').fill('RD-55')
  await btn('添加到素材库')
  const board = await page.getByLabel('可编辑分镜').inputValue()
  assert.match(board, /飞车破幕/)
  assert.match(board, /RAD Reisebox/)
  assert.match(board, /德国/)
  assert.doesNotMatch(board, /VELA|水壶|600 mL|VE-01/)
  await page.locator('details>summary').last().click()
  assert.match(await page.locator('.tracking').first().innerText(), /variant=55.+utm_content=drift_a/)
  await btn('存草稿')
  await btn('交给豆包制作')
  await snap('ready')
  await page.locator('dialog summary').click()
  const send = await page.getByLabel('豆包任务').inputValue()
  assert.match(send, /RD-55/)
  assert.doesNotMatch(send, /VELA|水壶|600 mL|VE-01/)
  await btn('关闭')
  await select('发布渠道', 'facebook')
  await select('视频时长', '10')
  const modified = (await page.getByLabel('可编辑分镜').inputValue()) + '\nNur zum Test'
  await page.getByLabel('可编辑分镜').fill(modified)
  const links = await page.locator('.tracking').allTextContents()
  assert.match(links[0], /variant=55.*facebook.*rd-55_de.*drift_a/)
  await btn('看哪个开头更出单')
  await btn('追踪链接')
  assert.equal(await page.getByLabel('UTM 链接').inputValue(), links[0])
  await btn('B 版')
  assert.equal(await page.getByLabel('UTM 链接').inputValue(), links[1])
  await btn('关闭')
  for (const [version, orders] of [
    ['A', '25'],
    ['B', '10'],
  ]) {
    await btn('录入 ' + version + ' 版')
    await page.getByLabel('到站会话', { exact: true }).fill('500')
    await page.getByLabel('订单', { exact: true }).fill(orders)
    await btn('保存记录')
  }
  await page.getByText('编辑 B 版', { exact: true }).waitFor()
  await btn('回到分镜')
  assert.equal(await page.getByLabel('可编辑分镜').inputValue(), modified)
  await restore()
  assert.equal(await page.getByLabel('可编辑分镜').inputValue(), modified)
  assert.equal(await page.getByLabel('切换市场').inputValue(), 'DE')
  assert.equal(await page.getByLabel('发布渠道').inputValue(), 'facebook')
  assert.equal(await page.getByLabel('视频时长').inputValue(), '10')
  await home()
  await btn('全部工具')
  await btn('店铺上新')
  const csv = (await download('导出 Shopify CSV')).toString()
  assert.match(csv, /RAD Reisebox/)
  assert.match(csv, /draft/)
  assert.doesNotMatch(csv, /VELA|VE-01/)
  await btn('Amazon')
  const tsv = (await download('导出审核表')).toString()
  assert.match(tsv, /RD-55/)
  assert.match(tsv, /Amazon.de/)
  assert.doesNotMatch(tsv, /VELA|VE-01/)
  await home()
  await btn('全部工具')
  await btn('3D 建模')
  await btn('包装纸盒')
  await btn('存入素材库')
  await page
    .getByText(/已添加至.*素材库/)
    .first()
    .waitFor({ timeout: 13000 })
  await home()
  await btn('商品素材')
  await snap('library')
  assert.equal(await page.locator('.picture').count(), 2)
  const firstPic = await page.locator('.picture img').first().getAttribute('src')
  assert.deepEqual(Buffer.from(firstPic.split(',')[1], 'base64'), await readFile('public/renders/box.png'))
  await page.getByTitle('从项目移除').last().click()
  await btn('移除图片')
  await backup()
  const archive = await download('导出项目')
  const state = JSON.parse(archive.toString())
  assert.equal(state.products.length, 1)
  assert.equal(state.products[0].images.length, 1)
  assert.equal(state.market, 'DE')
  assert.equal(state.drafts.length, 1)
  const attribution = state.data['measure-' + state.active + '-DE']
  assert.deepEqual(
    attribution.rows.map((r) => r.orders).sort((a, b) => a - b),
    [10, 25],
  )
  assert.deepEqual(attribution.rows.map((r) => r.content).sort(), ['drift_a', 'drift_b'])
  await restore()
  assert.equal(await page.locator('.subhead h1').innerText(), '我的项目')
  await backup()
  await page
    .locator('input[accept=".json"]')
    .setInputFiles({ name: 'backup.json', mimeType: 'application/json', buffer: archive })
  await btn('确认导入')
  assert.equal(await page.locator('.launch h1').textContent(), 'RAD 便携收纳盒')
  await snap('own')
  await btn('全部工具')
  await btn('做广告短片')
  assert.equal(await page.getByLabel('可编辑分镜').inputValue(), modified)
  assert.deepEqual(issues, [])
  console.log(
    'PASS  GIF preview → German market → flying car → new product + image → A/B tracking → draft → Shopify & Amazon → 3D + image → project export / restore',
  )
} finally {
  await browser.close()
}
