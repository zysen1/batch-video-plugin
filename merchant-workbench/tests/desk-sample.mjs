// Run after node scripts/desk.mjs. Deny media in a local opaque iframe and
// test the alternate preview with the same image policy as the desktop host.
import assert from 'node:assert/strict'
import { existsSync, readFileSync } from 'node:fs'
import { chromium } from '@playwright/test'

const html = readFileSync(new URL('../desk-build/index.html', import.meta.url))
const path = process.env.CHROME_PATH || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const browser = await chromium.launch({ ...(existsSync(path) ? { executablePath: path } : {}) })
try {
  const page = await browser.newPage({
    viewport: { width: 1220, height: 810 },
    reducedMotion: 'no-preference',
  })
  const errors = []
  page.setDefaultTimeout(6000)
  page.on('pageerror', (error) => errors.push(error.message))
  await page.route('**/*', (route) => {
    const url = route.request().url()
    if (url === 'https://host.test/')
      return route.fulfill({
        contentType: 'text/html',
        body: '<body style="margin:0"><iframe sandbox="allow-scripts allow-forms" style="border:0;width:100vw;height:100vh" src="https://desk.test/"></iframe>',
      })
    if (url === 'https://desk.test/')
      return route.fulfill({
        contentType: 'text/html; charset=utf-8',
        body: html,
        headers: {
          'Content-Security-Policy':
            "default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline';img-src data:;media-src 'none'",
        },
      })
    errors.push(url)
    return route.abort()
  })
  await page.goto('https://host.test/')
  const frame = page.frameLocator('iframe')
  const button = (name) => frame.getByRole('button', { name })
  await button('更多工具').click()
  await button(/看样片/).click()
  const slider = frame.getByRole('slider', { name: '样片进度' })
  await slider.waitFor()
  assert.equal(await frame.locator('video').count(), 0)
  const picture = frame.getByAltText('水壶样片')
  await picture.evaluate((image) => image.decode())
  assert.deepEqual(await picture.evaluate((image) => [image.naturalWidth, image.naturalHeight]), [864, 2048])
  const start = await slider.inputValue()
  await slider.evaluate(
    (el, v) =>
      new Promise((resolve, reject) => {
        const t = setTimeout(() => reject(Error('frame playback stalled')), 2000)
        const tick = () => {
          if (el.value !== v) {
            clearTimeout(t)
            resolve()
          } else requestAnimationFrame(tick)
        }
        tick()
      }),
    start,
  )
  await button('暂停样片').click()
  const frozen = await slider.inputValue()
  await page.waitForTimeout(320)
  assert.equal(await slider.inputValue(), frozen)
  await slider.press('Home')
  assert.equal(await slider.inputValue(), '0')
  await slider.press('ArrowRight')
  assert.equal(await slider.inputValue(), '1')
  assert.equal(await picture.evaluate((el) => el.style.left), '-100%')
  const box = await slider.boundingBox()
  await page.mouse.move(box.x + 10, box.y + box.height / 2)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width - 2, box.y + box.height / 2, { steps: 8 })
  await page.mouse.up()
  assert.equal(await slider.inputValue(), '47')
  assert.equal(await picture.evaluate((el) => el.style.top), '-700%')
  await button('播放样片').click()
  await button('暂停样片').waitFor()
  await page.waitForTimeout(280)
  assert.notEqual(await slider.inputValue(), '47')
  await button('暂停样片').click()
  await slider.fill('23')
  for (const width of [1220, 620, 320]) {
    await page.setViewportSize({ width, height: width > 1000 ? 810 : 630 })
    const metrics = await picture.evaluate((img) => {
      const clip = img.closest('.sampleFrame')
      const player = clip.parentElement
      const dialog = player.closest('dialog')
      return {
        ratio: clip.offsetWidth / clip.offsetHeight,
        fits: player.scrollWidth <= player.clientWidth + 1 && dialog.scrollWidth <= dialog.clientWidth + 1,
      }
    })
    assert.ok(Math.abs(metrics.ratio - 9 / 16) < 0.01, JSON.stringify(metrics))
    assert.ok(metrics.fits, JSON.stringify(metrics))
    if (process.env.SAMPLE_SHOTS)
      await page.screenshot({ path: process.env.SAMPLE_SHOTS + '-' + width + '.png' })
  }
  await button('制作我的短片').click()
  await frame.getByLabel('创意方向').waitFor()
  assert.equal(await slider.count(), 0)
  assert.deepEqual(errors, [])
  console.log(
    'PASS MP4 denied / actual 48 frames / play, pause, pointer seek, keyboard, loop / layouts / make film',
    html.length,
    'bytes',
  )
} finally {
  await browser.close()
}
