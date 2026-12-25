// Offline preview. No real host, clipboard, downloads, remote services or user profile.
import { strict as assert } from 'node:assert'
import { mkdir } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { chromium } from '@playwright/test'

const preview = pathToFileURL(resolve(process.argv[2] || '交付/跨境营销工作台预览.html')).href
const captures = resolve('.scratch/linkrun')
await mkdir(captures, { recursive: true })
const coat =
  'https://www.patagonia.com/product/mens-better-sweater-fleece-jacket/25528.html?dwvar_25528_color=STH'
const phones = 'https://www.fairphone.com/shop/buy-fairbuds-xl-1968?color=237'
const rejected = [
  'http://shop.example.org/product/coat',
  'ftp://shop.example.org/product/coat',
  'file:///tmp/example.jpg',
  'https://shop.example.org/checkout',
  'https://shop.example.org/account',
  'https://inventory.home/product',
  'https://shop.example.org/product?key=TEST_ONLY',
  'https://localhost/p/1',
  'https://127.0.0.1/p/1',
  'https://192.168.10.1/private',
  'https://[::1]/catalog',
  'https://inventory.internal/product',
  'https://foo:bar@shop.example.org/coat',
  'https://shop.example.org:8443/coat',
  'https://shop.example.org/coat?access_token=TEST_ONLY',
  'https://shop.example.org/coat?session_id=FAKE',
  'https://shop.example.org/coat#auth=MOCK',
]
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  for (const [width, market, language] of [
    [960, 'US', '美式英语'],
    [355, 'JP', '日语'],
  ]) {
    const page = await browser.newPage({ viewport: { width, height: 840 } })
    const errors = []
    page.setDefaultTimeout(6500)
    page.setDefaultNavigationTimeout(35000)
    page.on('pageerror', (e) => errors.push(e.message))
    page.on('popup', (p) => {
      errors.push('unexpected popup')
      void p.close()
    })
    page.on('download', () => errors.push('unexpected download'))
    await page.route(/^https?:/, (r) => {
      const { hostname } = new URL(r.request().url())
      if (!['api.dailymotion.com', 'public.api.bsky.app'].includes(hostname)) errors.push(hostname)
      return r.abort()
    })
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async (s) => {
            window.clip = s
          },
        },
      })
      window.open = () => {
        window.attemptedOpen = true
        return null
      }
    })
    const button = (name, root = page) => root.getByRole('button', { name, exact: true })
    const click = (name, root) => button(name, root).first().click()
    const dialog = page.locator('dialog[open]')
    const starter = page.getByLabel('商品名或链接', { exact: true })
    const region = page.getByLabel('切换市场', { exact: true })
    const shot = async (name) => {
      await page.locator('.toast').waitFor({ state: 'hidden' })
      await page.evaluate(
        () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done))),
      )
      await page.screenshot({
        path: resolve(captures, 'link-' + width + '-' + name + '.png'),
        animations: 'disabled',
      })
      const bad = await page.evaluate(() => {
        const nodes = [...document.querySelectorAll('button,dialog[open],.starter,.returnActions,.brief')]
        const issues = nodes
          .filter((n) => {
            const rect = n.getBoundingClientRect()
            return (
              rect.width &&
              (rect.left < -1 || rect.right > innerWidth + 1 || n.scrollWidth > n.clientWidth + 2)
            )
          })
          .map((n) => n.className || n.innerText.slice(0, 24))
        if (document.documentElement.scrollWidth > innerWidth + 1) issues.push('shell')
        return issues
      })
      if (bad.length) errors.push([width, name, bad])
    }
    async function readJob(url, capture = '', expectedMarket = market, expectedLanguage = language) {
      await dialog.locator('.original summary').waitFor()
      assert.match(await dialog.innerText(), /用商品链接做短片/)
      assert.match(await dialog.innerText(), /Shorts/)
      assert.match(await dialog.innerText(), /TikTok/)
      assert.equal(await dialog.locator('.refImage').count(), 0)
      if (capture) await shot(capture)
      await dialog.locator('.original summary').click()
      const text = await dialog.getByLabel('豆包任务').inputValue()
      assert.deepEqual(text.match(/https?:\/\/[^\s]+/gu), [url])
      for (const term of [
        '--market ' + expectedMarket,
        expectedLanguage,
        '--url',
        '--out',
        'link_campaign.py',
        'spotdesk-product-studio-464',
        'trends.json',
        'Blender',
        '.glb',
        'MP4',
        '仅内部审片',
      ]) {
        assert.ok(text.includes(term), 'missing ' + term)
      }
      assert.doesNotMatch(text, /VELA|VE-01|600 mL|TEST_ONLY|FAKE|MOCK/)
      assert.equal(await button('发送给豆包', dialog).count(), 0)
      const toggle = dialog.getByRole('checkbox', { name: '仅用实拍图快速剪辑' })
      await toggle.check()
      const quick = await dialog.getByLabel('豆包任务').inputValue()
      assert.match(quick, /--photos-only/)
      assert.doesNotMatch(quick, /【完整制作】/)
      await click('复制任务', dialog)
      assert.equal(await page.evaluate(() => window.clip), quick)
      await toggle.uncheck()
      assert.equal(await dialog.getByLabel('豆包任务').inputValue(), text)
      await click('复制任务', dialog)
      assert.equal(await page.evaluate(() => window.clip), text)
      await click('关闭', dialog)
      return text
    }
    try {
      await page.goto(preview, { waitUntil: 'domcontentloaded' })
      await starter.waitFor()
      await region.selectOption(market)
      await starter.fill('Fleece jacket')
      assert.equal(await page.locator('.writeFirst').innerText(), '写广告')
      if (width === 960) {
        for (const invalid of rejected) {
          await starter.fill(invalid)
          await page.locator('.writeFirst').click()
          await page
            .locator('.toast')
            .filter({ hasText: /公开 HTTPS|HTTPS 商品链接/ })
            .waitFor()
          assert.equal(await dialog.count(), 0)
          assert.equal(await starter.inputValue(), invalid)
        }
        console.log('PASS rejection of ' + rejected.length + ' private, credential-bearing or insecure links')
      }
      await starter.fill(coat)
      assert.equal(await page.locator('.writeFirst').innerText(), '做短片')
      await starter.press('Home')
      await shot('entry')
      if (width === 960) await click('做短片', page.locator('.starter'))
      else await starter.press('Enter')
      const original = await readJob(coat, 'brief')
      assert.equal(await page.locator('.subhead h1').innerText(), '商品素材')
      await click('用链接做短片')
      assert.equal(await readJob(coat), original)
      await page.locator('.saveFlag').filter({ hasText: '本机已保存' }).waitFor()
      await page.reload({ waitUntil: 'domcontentloaded' })
      await page.getByTitle('已恢复上次保存在本机的项目。').waitFor()
      assert.equal(await region.inputValue(), market)
      await click('返回首页')
      await shot('resume')
      await click('用链接做短片')
      assert.equal(await readJob(coat), original)
      await click('3D 建模', page.locator('.returnActions'))
      assert.equal(await readJob(coat), original)
      await region.selectOption('DE')
      assert.equal(await button('用链接做短片').count(), 0)
      await region.selectOption(market)
      await click('添加商品', page.locator('.returnActions'))
      const productUrl = dialog.getByPlaceholder(/粘贴公开商品链接/)
      await productUrl.fill('https://inventory.internal/product')
      await dialog.locator('.actions .btn.primary').click()
      await dialog
        .locator('.notice')
        .filter({ hasText: /公开 HTTPS|HTTPS 商品链接/ })
        .waitFor()
      assert.ok(await productUrl.isVisible())
      await productUrl.fill(phones)
      await click('用链接做短片', dialog)
      const second = await readJob(phones, 'second')
      assert.ok(!second.includes(coat))
      await click('返回首页')
      await click('用链接做短片')
      assert.equal(await readJob(phones), second)
      await page.locator('.currentPick').click()
      await dialog.locator('.prod').filter({ hasText: 'www.patagonia.com' }).click()
      await click('用链接做短片')
      assert.equal(await readJob(coat), original)
      await region.selectOption('DE')
      await click('3D 建模', page.locator('.returnActions'))
      await click('贴商品链接，做三维短片')
      await dialog.getByPlaceholder(/有图或链接时/).fill('Fairbuds XL')
      await click('用链接做短片', dialog)
      await dialog.locator('.notice').filter({ hasText: /公开商品链接/ }).waitFor()
      await productUrl.fill(phones)
      await click('用链接做短片', dialog)
      await readJob(phones, 'studio', 'DE', '德语')
      assert.equal(await page.evaluate(() => window.attemptedOpen), undefined)
      assert.deepEqual(errors, [])
      console.log(
        'PASS',
        width,
        market,
        'link CTA, isolated drafts, copied command, restored project, product switch, DE 3D form, no external actions',
      )
    } catch (error) {
      console.error('Current step', width, market, JSON.stringify(errors))
      await page.screenshot({ path: resolve(captures, 'link-' + width + '-failure.png') })
      throw error
    } finally {
      await page.close()
    }
  }
} finally {
  await browser.close()
}
