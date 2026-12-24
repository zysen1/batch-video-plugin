import assert from 'node:assert/strict'
import { pathToFileURL } from 'node:url'
import { resolve } from 'node:path'
import { chromium } from '@playwright/test'
import { interests, manualTopic, savedInterest, verification, isFresh } from '../src/live.js'

for (const interest of Object.keys(interests)) assert.equal(savedInterest({ interest }), interest)
for (const interest of ['__proto__', [], undefined, null, 'bad'])
  assert.equal(savedInterest({ interest }), 'all')
for (const [title, scene] of [
  ['火箭回收', 'rocket'],
  ['ロケットの回収', 'rocket'],
  ['SpaceX booster landing', 'rocket'],
  ['飞车漂移', 'drift'],
  ['蹦极', 'dive'],
  ['水花定格', 'splash'],
  ['海浪', 'splash'],
  ['帐篷旁野营', 'camp'],
]) {
  const item = manualTopic('  @sample   ' + title + '  https://example.com/camping?id=secret', 'US')
  assert.equal(item.title, title)
  assert.equal(item.kind, 'manual')
  assert.equal(item.scene, scene)
  assert.equal(item.source, '商家提供')
  assert.equal(item.url, '')
  assert.equal(item.published_at, null)
  assert.equal(item.fetched_at, null)
  assert.equal(item.event_at, null)
  assert.equal(isFresh(item), false)
  assert.doesNotMatch(verification('US', 'space', item), /example\.com|secret|@sample/)
}
for (const value of [
  '',
  'https://example.org/rocket',
  '@camping',
  'https://example.org/火箭回收',
  '火箭爆炸',
  '摇滚乐',
  '火箭回收 password=mistake',
  '火箭'.repeat(151),
])
  assert.equal(manualTopic(value, 'US'), null)
assert.equal(manualTopic('火箭回收', '__proto__'), null)
console.log('PASS local matching, source isolation and invalid inputs')
if (process.argv.includes('--unit')) process.exit(0)

const preview = process.argv[2] || '交付/跨境营销工作台预览.html'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 810 } })
  page.setDefaultTimeout(8000)
  page.setDefaultNavigationTimeout(35000)
  const issues = [],
    calls = []
  let mode = 'offline'
  page.on('pageerror', (e) => issues.push(e.message))
  page.on('popup', (p) => {
    issues.push('unexpected popup')
    void p.close()
  })
  await page.addInitScript(() => {
    window.testLink = ''
    window.open = (url) => {
      window.testLink = url
      return null
    }
  })
  await page.route(/^https?:/, (r) => {
    const url = new URL(r.request().url())
    calls.push(decodeURIComponent(url.href))
    if (mode === 'offline') return r.abort()
    let json
    if (url.host === 'api.dailymotion.com') {
      const video = {
        title: 'Rocket booster recovery at sea',
        id: 'demoA',
        created_time: Math.floor(Date.now() / 1000) - 60,
        views_total: 500,
      }
      json = {
        list: mode === 'active' ? [video] : [{ ...video, created_time: video.created_time - 73 * 3600 }],
      }
    } else if (url.host === 'public.api.bsky.app') {
      json = {
        trends:
          mode === 'active'
            ? [
                {
                  displayName: 'Falcon 9 landing',
                  topic: 'space',
                  link: '/profile/test.bsky.social/feed/watch',
                  startedAt: new Date(Date.now() - 120000).toISOString(),
                  postCount: 16,
                },
              ]
            : [],
      }
    } else return r.abort()
    return r.fulfill({ json, headers: { 'access-control-allow-origin': '*' } })
  })
  const strip = page.locator('.live-strip')
  const btn = (name) => strip.getByRole('button', { name, exact: true })
  const click = (name) => btn(name).click()
  const field = page.getByLabel('热点标题或画面描述')
  const interest = page.getByLabel('关注领域', { exact: true })
  const market = page.getByLabel('切换市场', { exact: true })
  const script = page.getByLabel('可编辑分镜')
  const loaded = async () => page.locator('.live-strip[aria-busy=false]').waitFor()
  async function refresh(nextMode, expected) {
    mode = nextMode
    const start = calls.length
    await click('刷新热点')
    // React sets busy in an effect. The previous result can still be idle
    // after the click, and a fast refresh can skip the visible busy state.
    await page.locator('.live-strip[aria-busy=false]').filter({ hasText: expected }).waitFor()
    assert.ok(calls.slice(start).some((url) => new URL(url).hostname === 'api.dailymotion.com'))
  }
  async function home() {
    await page.getByRole('button', { name: '返回首页', exact: true }).click()
    await loaded()
  }
  async function widths() {
    for (const width of [355, 420, 530, 720, 960]) {
      await page.setViewportSize({ width, height: 810 })
      await page.evaluate(
        () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
      )
      const bad = await strip.evaluate((root) => {
        const rect = root.getBoundingClientRect()
        const nodes = [
          root,
          ...root.querySelectorAll('button,label,input,.live-byline,.live-actions,.live-input'),
        ]
        return nodes
          .filter((n) => {
            const box = n.getBoundingClientRect()
            return (
              box.width > 0 &&
              (box.left < rect.left - 1 ||
                box.right > rect.right + 1 ||
                box.right > innerWidth + 1 ||
                box.left < 0 ||
                (n.tagName !== 'INPUT' && n.scrollWidth > n.clientWidth + 1))
            )
          })
          .map((n) => [n.className, n.clientWidth, n.scrollWidth])
      })
      assert.deepEqual(bad, [], 'width ' + width + ' ' + JSON.stringify(bad))
    }
  }
  async function prompt() {
    await click('豆包联网查证')
    await page.locator('dialog .original summary').click()
    const text = await page.getByLabel('豆包任务').inputValue()
    await page.getByRole('button', { name: '关闭', exact: true }).click()
    return text
  }

  await page.goto(pathToFileURL(resolve(preview)).href, { waitUntil: 'domcontentloaded' })
  await loaded()
  assert.match(await strip.innerText(), /暂时连不上来源/)
  await widths()
  await interest.selectOption('space')
  await loaded()
  await page.locator('.saveFlag').filter({ hasText: '本机已保存' }).waitFor()
  await page.reload({ waitUntil: 'domcontentloaded' })
  await loaded()
  assert.equal(await interest.inputValue(), 'space')
  await market.selectOption('JP')
  await loaded()
  assert.equal(await interest.inputValue(), 'all')
  await interest.selectOption('outdoor')
  await loaded()
  await market.selectOption('US')
  await loaded()
  assert.equal(await interest.inputValue(), 'space')
  assert.match(await prompt(), /事件实际发生时间/)
  console.log('PASS offline fallback, prompt, interest persistence and market isolation')

  await click('粘贴热点')
  assert.ok(await btn('做同款').isDisabled())
  await field.fill('https://example.org/rocket')
  assert.ok(await btn('做同款').isDisabled())
  await widths()
  await field.press('Escape')
  await click('粘贴热点')
  assert.equal(await field.inputValue(), '')
  await field.fill('火箭回收 绝密测试A https://example.org/car?token=leak')
  assert.match(await strip.innerText(), /商家提供，事件未核实/)
  await widths()
  await field.press('Enter')
  const first = await script.inputValue()
  assert.match(first, /火箭回收 绝密测试A/)
  assert.match(first, /商家提供/)
  assert.doesNotMatch(first, /example\.org|token=leak|dailymotion\.com|bsky\.app/)
  await script.fill('自带镜头甲')
  await home()
  await click('粘贴热点')
  await field.fill('火箭回收 绝密测试B')
  await click('做同款')
  assert.match(await script.inputValue(), /绝密测试B/)
  assert.doesNotMatch(await script.inputValue(), /自带镜头甲/)
  await home()

  await refresh('empty', /近 72 小时暂无匹配/)
  assert.match(await strip.innerText(), /近 72 小时暂无匹配/)
  await click('粘贴热点')
  await field.fill('飞车漂移')
  assert.ok(await btn('做同款').isEnabled())
  await click('返回公开线索')
  console.log('PASS manual controls, source-free scripts, independent edits and stale-feed fallback')

  await refresh('active', /Dailymotion/)
  await widths()
  assert.match(await strip.innerText(), /Dailymotion/)
  assert.match(await strip.innerText(), /视频发布/)
  assert.match(await strip.innerText(), /事件日期待核实/)
  assert.equal(await strip.locator('time').count(), 2)
  await strip.locator('.live-source').click()
  assert.equal(await page.evaluate(() => window.testLink), 'https://www.dailymotion.com/video/demoA')
  await click('换一条')
  assert.match(await strip.innerText(), /Bluesky/)
  assert.match(await strip.innerText(), /话题起始/)
  await strip.locator('.live-source').click()
  assert.equal(
    await page.evaluate(() => window.testLink),
    'https://bsky.app/profile/test.bsky.social/feed/watch',
  )
  assert.match(await prompt(), /bsky\.app\/profile\/test\.bsky\.social\/feed\/watch/)
  await click('做同款')
  assert.match(await script.inputValue(), /bsky\.app\/profile\/test\.bsky\.social\/feed\/watch/)
  await home()
  await click('粘贴热点')
  await field.fill('火箭回收 绝密测试C')
  await click('做同款')
  assert.match(await script.inputValue(), /商家提供/)
  assert.doesNotMatch(await script.inputValue(), /dailymotion\.com|bsky\.app/)
  assert.doesNotMatch(calls.join('\n'), /绝密测试|example\.org|token=leak/)
  assert.deepEqual(issues, [])
  console.log(
    'PASS mocked source links, times, verification, no stale URL, no manual search and 355–960px layouts',
  )
} finally {
  await browser.close()
}
