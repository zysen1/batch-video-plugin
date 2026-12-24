// Run against the built offline preview. All data stays in Chrome's temporary
// context, including the clipboard, project database and downloaded files.
import assert from 'node:assert/strict'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'
import { chromium } from '@playwright/test'

const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  const page = await browser.newPage({ viewport: { width: 960, height: 800 } })
  const failures = []
  page.on('pageerror', (err) => failures.push(err.message))
  await page.route(/^https?:/, (route) => route.abort())
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', {
      value: {
        writeText: async (value) => {
          window.testClipboard = value
        },
      },
    })
    window.open = (url) => {
      window.testURL = url
      return null
    }
  })
  page.setDefaultTimeout(9000)
  page.setDefaultNavigationTimeout(45000)
  const button = (name) => page.getByRole('button', { name, exact: true }).first()
  const click = (name) => button(name).click()
  const field = (name) => page.getByLabel(name, { exact: true })
  const set = (name, v) => field(name).fill(v)
  const value = (name) => field(name).inputValue()
  const daily = async () => {
    await click('今日运营')
    await page.locator('.op-root').waitFor()
  }
  const back = async () => {
    await click('返回首页')
    await daily()
  }
  const slots = page.locator('.op-days button')
  const selectDay = (i) => slots.nth(i).click()
  const checks = page.locator('.op-checks input')
  const text = () => value('运营文案')
  const status = () => page.locator('.op-advice').innerText()
  const download = async (name, ext) => {
    const [asset] = await Promise.all([page.waitForEvent('download'), click(name)])
    assert.ok(asset.suggestedFilename().endsWith(ext))
    return readFile(await asset.path(), 'utf8')
  }
  const reload = async () => {
    await page.locator('.saveFlag').filter({ hasText: '本机已保存' }).waitFor()
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByTitle('已恢复上次保存在本机的项目。').waitFor()
    assert.equal(await page.locator('.subhead h1').innerText(), '今日运营')
    await page.locator('.op-root').waitFor()
  }
  const resize = async (width) => {
    await page.setViewportSize({ width, height: 805 })
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
    const layout = await page.evaluate(() => {
      const nodes = Array.from(
        document.querySelectorAll('.op-root button,.op-root label,.op-root article,.op-days'),
      )
      return {
        overflow: document.documentElement.scrollWidth - window.innerWidth,
        clipped: nodes.filter((n) => n.scrollWidth > n.clientWidth + 1).map((n) => n.innerText),
        channels: Array.from(
          document.querySelectorAll('.op-days button'),
          (n) =>
            Array.from(n.querySelectorAll('b')).filter((el) => el.getBoundingClientRect().width > 0).length,
        ),
      }
    })
    assert.equal(layout.overflow, 0, `${width}px viewport overflows`)
    assert.deepEqual(layout.clipped, [], `${width}px clipped controls ${layout.clipped.join(', ')}`)
    assert.ok(
      layout.channels.every((x) => x === 1),
      `${width}px hidden channel names`,
    )
  }

  await page.goto(pathToFileURL(resolve('交付/跨境营销工作台预览.html')).href, {
    waitUntil: 'domcontentloaded',
  })
  await daily()
  assert.equal(await slots.count(), 7)
  assert.equal(await value('运营平台'), 'tiktok')
  assert.ok(await button('上一个七天').isDisabled())
  assert.match(await text(), /VELA/)
  for (const w of [960, 420, 355, 385, 720]) await resize(w)

  await click('返回首页')
  await click('试写广告')
  await click('细节')
  const approved = 'Look at the folding handle.'
  await set('营销文案', approved)
  await back()
  assert.equal(await text(), approved)
  await resize(355)
  const caption = 'A better grip for the trail.\nSee the handle in action.'
  await set('运营文案', caption)
  await click('复制文案')
  assert.equal(await page.evaluate(() => window.testClipboard), caption)
  await click('豆包改稿')
  await page.locator('dialog .original summary').click()
  const prompt = await value('豆包任务')
  assert.match(prompt, /TikTok/)
  assert.match(prompt, /A better grip/)
  assert.match(prompt, /只交付草稿/)
  await set('补充要求', '保留第一句话')
  await set('豆包任务', prompt + '\n别加标签。')
  await click('复制任务')
  const revised = await page.evaluate(() => window.testClipboard)
  assert.match(revised, /保留第一句话/)
  assert.match(revised, /别加标签/)
  await click('存草稿')
  assert.equal(await text(), caption)

  await checks.first().check()
  await set('计划时间', '16:45')
  await set('帖子链接', 'http://example.org/invalid')
  assert.ok(await button('标记完成').isDisabled())
  assert.match(await page.locator('.op-record [role=alert]').innerText(), /未保存/)
  await set('帖子链接', 'https://example.org?token=fake')
  assert.ok(await button('标记完成').isDisabled())
  const url = 'https://example.org/post/1'
  await set('帖子链接', url)
  await click('打开帖子链接')
  assert.equal(await page.evaluate(() => window.testURL), url)
  await click('标记完成')
  await click('撤销完成')
  await click('标记完成')
  await set('播放量', '1000')
  await set('链接点击', '0')
  assert.match(await status(), /点击率 0%/)
  await set('链接点击', '')
  assert.doesNotMatch(await status(), /点击率/)
  await set('链接点击', '20')
  await set('归因订单', '3')
  assert.match(await status(), /点击率 2% · 点击下单率 15%/)
  await reload()
  assert.equal(await value('计划时间'), '16:45')
  assert.equal(await text(), caption)
  assert.ok(await checks.first().isChecked())
  assert.equal(await value('帖子链接'), url)
  assert.equal(await value('归因订单'), '3')
  assert.ok(await button('撤销完成').isVisible())

  await field('运营平台').selectOption('amazon')
  assert.equal(await value('商品页链接'), '')
  assert.equal(await value('商品页访问'), '')
  assert.doesNotMatch(await text(), /better grip/)
  await set('运营文案', 'Alternate Amazon title')
  await field('运营平台').selectOption('tiktok')
  assert.equal(await text(), caption)
  await field('运营平台').selectOption('amazon')
  assert.equal(await text(), 'Alternate Amazon title')
  await field('运营平台').selectOption('tiktok')
  const expected = [
    ['tiktok', '播放量', '链接点击', '归因订单', /点击率 10%/],
    ['shopify', '商品页访问', '加购访问', '下单访问', /加购率 10% · 下单率 2%/],
    ['x', '曝光量', '链接点击', '归因订单', /点击率 10%/],
    ['reddit', '浏览量', '有效回复', null, /有效回复 10 条/],
    ['amazon', '商品页访问', '订单数', null, /每百次访问 10 单/],
    ['facebook', '曝光量', '链接点击', '归因订单', /点击率 10%/],
    ['youtube', '播放量', '点赞数', '新增订阅', /点赞率 10% · 订阅转化率 2%/],
  ]
  for (const [i, [channel, first, second, third, match]] of expected.entries()) {
    await selectDay(i)
    assert.equal(await value('运营平台'), channel)
    assert.ok((await text()).trim().length > 0)
    if (i === 6) {
      const copy = await text()
      assert.notEqual(copy, caption)
      assert.match(copy, /channel profile/)
      assert.doesNotMatch(copy, /https?:/)
      const [title, ...body] = copy.split('\n')
      await click('复制标题')
      assert.equal(await page.evaluate(() => window.testClipboard), title)
      await click('复制简介')
      assert.equal(await page.evaluate(() => window.testClipboard), body.join('\n').trim())
      await click('复制文案')
      assert.equal(await page.evaluate(() => window.testClipboard), copy)
      await set('运营文案', 'A longer custom title\n\nSee our channel profile.')
      await click('复制标题')
      assert.equal(await page.evaluate(() => window.testClipboard), 'A longer custom title')
      await set('运营文案', copy)
    }
    if (i === 3) assert.doesNotMatch(await text(), /https?:/)
    if (i === 1 || i === 4) {
      const itemURL = 'https://example.org/shop/' + channel
      await set('商品页链接', itemURL)
      await click('打开商品页链接')
      assert.equal(await page.evaluate(() => window.testURL), itemURL)
    }
    if (i === 2) {
      const original = await text()
      await set('运营文案', '')
      assert.ok(await button('复制文案').isDisabled())
      await set('运营文案', 'x'.repeat(310))
      assert.match(await page.locator('.op-task .op-warn').innerText(), /偏长/)
      await set('运营文案', original)
    }
    await set(first, '100')
    await set(second, '10')
    if (third) await set(third, '2')
    assert.match(await status(), match)
    await checks.last().check()
    await resize(i % 2 ? 420 : 355)
  }
  await click('回今天')
  assert.equal(await text(), caption)
  await click('下一个七天')
  assert.equal(await text(), approved)
  assert.equal(await value('归因订单'), '')
  await click('上一个七天')
  assert.equal(await text(), caption)
  await resize(960)
  const csv = await download('运营表 CSV', '.csv')
  assert.ok(csv.includes(caption) && csv.includes(url))
  assert.equal(csv.match(/America\/New_York/g).length, 7)
  assert.ok(csv.includes('已完成') && csv.includes('待办') && csv.includes('16:45'))
  assert.match(csv, /加购率 10% · 下单率 2%/)
  assert.match(csv, /YouTube Shorts/)
  assert.match(csv, /点赞率 10% · 订阅转化率 2%/)
  const ics = await download('待办日历 ICS', '.ics')
  assert.equal(ics.match(/^BEGIN:VEVENT$/gm)?.length, 6)
  assert.ok(!ics.includes('better grip'))
  assert.match(ics.replaceAll('\r\n ', ''), /YouTube Shorts/)
  assert.match(ics, /DTSTART:\d{8}T\d{6}Z/)
  for (const line of ics.split('\r\n')) assert.ok(Buffer.byteLength(line) <= 75)
  await click('撤销完成')
  assert.equal((await download('待办日历 ICS', '.ics')).match(/^BEGIN:VEVENT$/gm)?.length, 7)
  await click('标记完成')
  for (let i = 1; i < 7; i++) {
    await selectDay(i)
    await click('标记完成')
  }
  assert.ok(await button('待办日历 ICS').isDisabled())
  await click('撤销完成')
  await click('回今天')
  console.log('Passed weekly calendar, 7 channels, records, editing, handoff, clipboard, download and reload')

  for (const [market, city] of [
    ['DE', '柏林'],
    ['GB', '伦敦'],
    ['JP', '东京'],
  ]) {
    await field('切换市场').selectOption(market)
    assert.match(await page.locator('.op-options').innerText(), new RegExp(city))
    assert.doesNotMatch(await text(), /better grip|Alternate Amazon/)
    assert.equal(await value('帖子链接'), '')
    assert.equal(await value('播放量'), '')
    await set('运营文案', 'Draft ' + market)
  }
  await field('切换市场').selectOption('DE')
  assert.equal(await text(), 'Draft DE')
  await field('切换市场').selectOption('US')
  assert.equal(await text(), caption)

  await page.locator('.subhead .pick').click()
  await click('添加商品')
  await page.getByPlaceholder('有图或链接时可以稍后补充').fill('测试台灯')
  await page.locator('dialog details summary').click()
  await page.getByPlaceholder('用于当地店铺').fill('Desk Lamp')
  await page.getByPlaceholder('品牌名称').fill('Nook')
  await page.getByPlaceholder('留空自动生成').fill('LAMP-12')
  await click('添加到素材库')
  await back()
  assert.match(await text(), /Nook Desk Lamp/)
  assert.equal(await value('播放量'), '')
  const other = await download('运营表 CSV', '.csv')
  assert.doesNotMatch(other, /VELA|better grip|handle|example.org/)
  await set('运营文案', 'Independent lamp draft')
  await page.locator('.subhead .pick').click()
  await page.locator('dialog button').filter({ hasText: '户外保温壶' }).click()
  assert.equal(await text(), caption)
  assert.equal(await value('帖子链接'), url)
  await selectDay(3)
  await reload()
  assert.equal(await value('运营平台'), 'reddit')
  assert.equal(await value('有效回复'), '10')
  await resize(420)
  console.log('Passed four market scopes, two products and selected-day recovery')

  for (const [i, label, destination] of [
    [0, '做短片', '自动剪片'],
    [1, '整理商品页', '店铺上新'],
    [2, '做追踪链接', '获客复盘'],
    [3, '管理社媒', '社媒运营'],
    [4, '整理商品页', '店铺上新'],
    [5, '管理社媒', '社媒运营'],
    [6, '获客复盘', '获客复盘'],
  ]) {
    await selectDay(i)
    await click(label)
    assert.equal(await page.locator('.subhead h1').innerText(), destination)
    await back()
    assert.equal(await slots.nth(i).getAttribute('aria-pressed'), 'true')
  }
  assert.deepEqual(failures, [])
  console.log('Passed connected tools and narrow layouts with no browser errors')
} finally {
  await browser.close()
}
