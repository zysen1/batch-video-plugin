import assert from 'node:assert/strict'
import { chromium } from '@playwright/test'
import { pathToFileURL } from 'node:url'
import { readFile } from 'node:fs/promises'
import { resolve } from 'node:path'
const preview = process.argv[2] || '交付/跨境营销工作台预览.html'
const browser = await chromium.launch({ channel: 'chrome', headless: true })
try {
  let page
  const issues = []
  async function fresh() {
    if (page) await page.close()
    page = await browser.newPage({ viewport: { width: 960, height: 800 } })
    page.on('pageerror', (e) => issues.push(e.message))
    page.on('popup', (p) => {
      issues.push('unexpected popup')
      void p.close()
    })
    await page.route(/^https?:/, (r) => r.abort())
    await page.addInitScript(() => {
      Object.defineProperty(navigator, 'clipboard', {
        value: {
          writeText: async (value) => {
            window.testClipboard = value
          },
        },
      })
      window.open = (url) => {
        window.testLink = url
        return null
      }
    })
    page.setDefaultTimeout(9000)
    page.setDefaultNavigationTimeout(35000)
    await page.goto(pathToFileURL(resolve(preview)).href, { waitUntil: 'domcontentloaded' })
    await page.getByLabel('商品名或链接').waitFor()
  }
  const $ = (s) => page.locator(s),
    btn = (name) => page.getByRole('button', { name, exact: true }).first()
  const click = (name) => btn(name).click()
  const field = (name) => page.getByLabel(name).first()
  const fill = (name, v) => page.getByLabel(name).and($('input,textarea')).first().fill(v)
  const input = (name) => field(name).inputValue()
  const option = (name, val) => field(name).selectOption(val)
  const tool = async (name) => {
    if (!(await btn('全部工具').isVisible()) && (await btn('返回首页').isVisible()))
      await click('返回首页')
    await click('全部工具')
    await click(name)
  }
  const brief = async (name) => {
    if (name) await click(name)
    await $('dialog .original summary').click()
    const v = await input('豆包任务')
    await click('关闭')
    return v
  }
  const download = async (name) => {
    const [asset] = await Promise.all([page.waitForEvent('download'), click(name)])
    return readFile(await asset.path(), 'utf8')
  }
  const copied = async () => page.evaluate(() => window.testClipboard)
  const mocked = async (name) => {
    await page.evaluate(() => (window.testLink = ''))
    await click(name)
    const url = await page.evaluate(() => window.testLink)
    assert.match(url, /^https:\/\//)
    return url
  }
  const restored = async () => {
    const here = await $('.subhead h1').innerText()
    await $('.saveFlag').filter({ hasText: '本机已保存' }).waitFor()
    await page.reload({ waitUntil: 'domcontentloaded' })
    await page.getByTitle('已恢复上次保存在本机的项目。').waitFor()
    assert.equal(await $('.subhead h1').innerText(), here)
  }
  const jump = async (w = 960) => {
    await page.setViewportSize({ width: w, height: 830 })
    await page.evaluate(
      () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
    )
  }

  // Standalone preview only. Nothing is posted, provisioned, scheduled or paid.
  // Input data and local project files live in Playwright's temporary profile.
  const widths = [420, 355]
  const narrow = async (name) => {
    for (const w of widths) {
      await jump(w)
      const bad = await page.evaluate(() => {
        const nodes = [
          ...document.querySelectorAll('button,label,select,textarea,h1,h2,h3,.ms-card,summary'),
        ]
        const clipped = nodes
          .filter(
            (n) =>
              n.clientWidth > 0 &&
              n.getBoundingClientRect().width > 0 &&
              n.scrollWidth > n.clientWidth + 2 &&
              !n.matches('textarea,select') &&
              getComputedStyle(n).overflowX !== 'auto',
          )
          .map((n) => n.getAttribute('aria-label') || n.innerText.trim().slice(0, 30))
        if (document.documentElement.scrollWidth > innerWidth + 1)
          clipped.push('shell ' + document.documentElement.scrollWidth + 'px')
        return clipped
      })
      if (bad.length) issues.push(name + ' ' + w + 'px ' + JSON.stringify(bad))
    }
    await jump()
  }
  const has = async (pattern, selector = 'body') =>
    assert.match(await $(selector).innerText(), pattern)
  const notice = async (pattern) => {
    await $('.toast').filter({ hasText: pattern }).waitFor()
  }
  const market = (v) => option('切换市场', v)

  async function localProduct() {
    await jump(355)
    await market('GB')
    await fill('商品名或链接', '便携台灯')
    await click('写广告')
    const prompt = await brief()
    assert.match(prompt, /便携台灯/)
    assert.doesNotMatch(prompt, /VELA|600 mL/)
    await tool('店铺上新')
    await has(/商品名还需核对当地写法/)
    await click('Amazon')
    assert.match(await download('导出审核表'), /Amazon.co.uk/)
    await narrow('首次上新')
    await tool('回复买家')
    for (const topic of ['询价', '查物流', '退换货']) {
      await click(topic)
      assert.doesNotMatch(await input('营销文案'), /VELA|VE-01/)
      assert.match(await brief('让豆包精修'), /便携台灯/)
    }
    console.log(
      'PASS UK onboarding with an untranslated product, listing reminder and buyer reply variants',
    )
  }

  async function firstRetail() {
    const product = 'Quiet Desk Lamp'
    await fill('商品名或链接', product)
    await click('写广告')
    assert.ok((await input('营销文案')).includes(product))
    await tool('店铺上新')
    assert.equal(await input('商品标题'), product)
    assert.match(await brief('让豆包起草'), /不编造参数/)
    const draft = await download('导出 Shopify CSV')
    assert.ok(draft.includes(product) && draft.includes('draft'))
    assert.doesNotMatch(draft, /VELA|VE-01|water bottle/i)
    await tool('算广告费上限')
    assert.equal(await input('每单实收'), '')
    assert.ok(await btn('复制结果').isDisabled())
    await fill('每单实收', '33')
    await fill('每单非广告成本', '19')
    await fill('目标每单利润', '4')
    await click('存草稿')
    await tool('规划广告投放')
    assert.match(await brief('预览豆包任务'), /非广告成本 \$19\.00/)
    await tool('处理退款争议')
    assert.doesNotMatch(await brief('预览豆包任务'), /非广告成本|\$19\.00/)
    await click('我的项目')
    await $('.oldBackup > summary').click()
    const stored = JSON.parse(await download('导出项目'))
    assert.ok(stored.drafts.some((d) => d.text.includes('非广告成本 $19.00')))
    console.log(
      'PASS first-time product, SKU draft, empty budget, private cost scoping, project backup',
    )
  }

  async function social() {
    await tool('社媒运营')
    const steps = $('.so-account input[type=checkbox]')
    await fill('公开账号标识', 'https://invalid.example')
    await fill('归属企业或团队', 'Brand OPS')
    await click('登记账号')
    await notice(/公开账号标识/)
    await fill('公开账号标识', '@first-team')
    await click('登记账号')
    await steps.first().check()
    await click('编辑')
    await fill('公开账号标识', '@new-team')
    await click('取消')
    await has(/@first-team/, '.so-account')
    await click('编辑')
    await fill('公开账号标识', '@new-team')
    await click('保存登记')
    assert.equal(await steps.first().isChecked(), false)
    await narrow('社媒账号')
    for (const name of ['TikTok', 'YouTube Shorts', 'X', 'Reddit', 'Facebook']) {
      await click(name)
      if (name !== 'TikTok') {
        assert.equal(await input('公开账号标识'), '')
        await fill('公开账号标识', name === 'YouTube Shorts' ? '@brand-shorts' : 'test-' + name)
        await fill('归属企业或团队', 'Brand OPS')
        await click('登记账号')
      }
      for (const step of await steps.all()) await step.check()
      await mocked('官方开通')
      await mocked('授权说明')
      await mocked('进入 ' + name + ' 后台')
      if (name === 'YouTube Shorts') {
        assert.equal(await mocked('官方开通'), 'https://www.youtube.com/channel_switcher')
        assert.equal(await mocked('核对公开频道'), 'https://www.youtube.com/@brand-shorts')
        assert.equal(await mocked('进入 YouTube Shorts 后台'), 'https://studio.youtube.com/')
        assert.match(await mocked('授权说明'), /youtube\/answer\/9481328/)
        assert.match(await mocked('Shorts 上传要求'), /youtube\/answer\/12779649/)
        assert.match(await mocked('链接规则'), /youtube\/answer\/13748639/)
        await $('.so-shorts summary').click()
        assert.ok(await input('Shorts 标题'))
        assert.ok(await input('Shorts 说明'))
        await fill('Shorts 标题', 'A closer look at our bottle')
        await fill('Shorts 说明', 'See our channel profile for more.')
        await click('复制草稿')
        assert.equal(await copied(), 'A closer look at our bottle\n\nSee our channel profile for more.')
        await click('存入我的项目')
        await narrow('Shorts 草稿')
      }
      const account = await brief('请豆包核对开户条件')
      assert.ok(account.includes(name) && account.includes('不代注册'))
      await fill('当地时间', '')
      await click('加入日历')
      await notice(/有效的当地时间/)
      await fill('当地时间', '14:20')
      await fill('内容主题', 'password: EXAMPLE_ONLY')
      assert.ok(await btn('写美式英语文案').isDisabled())
      await click('加入日历')
      await notice(/移除凭据/)
      await fill('内容主题', 'Launch ' + name)
      await field('形式').selectOption({ index: 1 })
      await option('人工状态', '待审核')
      await click('加入日历')
      await fill('内容主题', 'Detail ' + name)
      await click('保存修改')
      const copy = await brief('写美式英语文案')
      assert.ok(copy.includes('Detail ' + name) && copy.includes('14:20'))
      const week = await brief('策划一周内容')
      assert.ok(week.includes('Detail ' + name))
      await click('下一周')
      assert.equal(await input('内容主题'), '')
      await click('加入日历')
      await click('上一周')
      assert.equal(await input('内容主题'), 'Detail ' + name)
      await click('今天')
      const csv = await download('导出日历')
      assert.ok(csv.includes('待审核') && csv.includes('Detail ' + name) && csv.includes('14:20'))
      assert.equal(csv.trim().split('\n').length, 3)
      await $('.so-rows button').last().click()
      await click('移除')
      await click('确认移除')
      assert.equal(await $('.so-rows button').count(), 1)
      await click('今天')
    }
    await click('TikTok')
    await has(/@new-team/, '.so-account')
    await restored()
    assert.equal(await input('内容主题'), 'Detail TikTok')
    await click('采购核验')
    await narrow('采购核验')
    const checks = $('.so-evidence select')
    assert.equal(await checks.count(), 6)
    for (const check of await checks.all()) await check.selectOption('已核验')
    await fill('核验部门', 'QA-TEST')
    await fill('脱敏工单编号', 'token=EXAMPLE_ONLY')
    assert.equal(await input('脱敏工单编号'), '')
    await fill('脱敏工单编号', 'T-452')
    await has(/待企业复审/)
    const csv = await download('导出 CSV')
    assert.match(csv, /QA-TEST/)
    assert.match(csv, /T-452/)
    const prompt = await brief('请豆包复核')
    assert.doesNotMatch(prompt, /QA-TEST|T-452/)
    assert.match(prompt, /不要注册/)
    await checks.first().selectOption('不符合')
    await has(/存在不符合项/)
    for (const i of ['0', '1', '2']) {
      await option('参考供应商', i)
      const actual = await mocked('查阅来源')
      assert.equal(
        new URL(actual).hostname,
        ['hstora.com', 'www.hubapi.store', 'kk.29acc.com'][Number(i)],
      )
      if (i !== '0') assert.equal(await input('脱敏工单编号'), '')
    }
    await option('参考供应商', '0')
    for (const category of ['代运营服务', '广告投放服务']) {
      await option('采购对象', category)
      assert.equal(await input('核验部门'), '')
    }
    await option('采购对象', '账号转让')
    assert.equal(await input('核验部门'), 'QA-TEST')
    await click('X')
    await has(/停止采购/)
    await mocked('查阅 X 规则')
    await click('返回运营')
    await market('DE')
    assert.equal(await input('内容主题'), '')
    assert.equal(await input('公开账号标识'), '')
    await market('US')
    await has(/Detail X/, '.so-rows')
    await click('YouTube Shorts')
    await restored()
    await has(/@brand-shorts/, '.so-account')
    assert.equal(await input('内容主题'), 'Detail YouTube Shorts')
    await $('.so-shorts summary').click()
    assert.equal(await input('Shorts 标题'), 'A closer look at our bottle')
    await click('频道追踪与复盘')
    assert.equal(await input('渠道'), 'youtube')
    await fill('独立站商品页', 'https://shop.example.org/p/bottle')
    const profile = new URL(await input('UTM 链接'))
    assert.equal(profile.searchParams.get('utm_source'), 'youtube')
    assert.equal(profile.searchParams.get('utm_content'), 'channel_profile')
    await click('录入此版本')
    assert.equal(await input('渠道'), 'youtube')
    await has(/观看次数不能代替曝光/)
    await tool('社媒运营')
    await click('做分镜')
    assert.equal(await input('发布渠道'), 'youtube')
    await tool('社媒运营')
    await click('TikTok')
    assert.equal(await input('内容主题'), 'Detail TikTok')
    await click('做分镜')
    assert.equal(await input('发布渠道'), 'tiktok')
    console.log(
      'PASS social accounts, authorization, schedule, draft prompts, vendors, CSV, market separation, resume',
    )
  }

  async function store() {
    await tool('店铺上新')
    const check = $('.checkPanel input[type=checkbox]')
    await fill('商品标题', '')
    await click('导出 Shopify CSV')
    await notice(/请先填写商品标题/)
    await fill('商品标题', 'Bright, Light "Bottle"')
    await fill('核心卖点 · 每行一点', 'Folds flat\n600 mL')
    await fill('商品描述', 'Trail <test> & travel')
    await fill('搜索摘要', 'Shop the blue bottle')
    await fill('商品标签 · 每行一个', 'Camping\nTravel\nCamping')
    for (const tick of await check.all()) await tick.check()
    await click('存草稿')
    await mocked('商家后台')
    await $('.checkPanel summary').click()
    await mocked('去开店')
    await narrow('Shopify')
    const csv = await download('导出 Shopify CSV')
    assert.match(csv, /"Bright, Light ""Bottle"""/)
    assert.match(csv, /Trail &lt;test&gt; &amp; travel/)
    assert.match(csv, /false,draft/)
    assert.match(csv, /camping, travel/i)
    const analysis = await brief('有访问没订单？检查商品页')
    assert.ok(analysis.includes('Folds flat') && analysis.includes('加购'))
    assert.match(await brief('豆包本地化'), /Shopify/)
    await click('Amazon')
    assert.equal(await check.first().isChecked(), false)
    assert.doesNotMatch(await input('商品标题'), /Bright/)
    await fill('商品标题', 'Amazon custom')
    await fill('五点描述 · 每行一点', 'One\nTwo\nThree\nFour\nFive\nSix')
    await fill('商品亮点', 'Verified only')
    await fill('后台搜索词 · 每行一组', 'summer\nhiking')
    await check.first().check()
    await click('存草稿')
    const tsv = await download('导出审核表')
    assert.match(tsv, /Amazon.com/)
    assert.match(tsv, /Bullet point 6\tSix\t超出五点/)
    assert.match(tsv, /summer hiking/)
    assert.match(await brief('豆包本地化'), /Amazon custom/)
    await narrow('Amazon')
    await click('独立站 · Shopify')
    assert.equal(await input('商品标题'), 'Bright, Light "Bottle"')
    assert.ok(await check.last().isChecked())
    await restored()
    await click('Amazon')
    assert.equal(await input('商品标题'), 'Amazon custom')
    assert.ok(await check.first().isChecked())
    await market('JP')
    await click('Amazon')
    assert.doesNotMatch(await input('商品标题'), /Amazon custom/)
    assert.match(await download('导出审核表'), /Amazon.co.jp/)
    await market('US')
    console.log(
      'PASS Shopify and Amazon edits, checklists, escaped CSV, TSV, store links, language separation and resume',
    )
  }

  async function measure() {
    await tool('获客复盘')
    await fill('到站会话', '0')
    await fill('下单数', '0')
    await has(/没有到站会话/)
    await fill('到站会话', '100')
    await $('.ms-more summary').click()
    await fill('加购会话', '12')
    await fill('发起结账会话', '6')
    await has(/6 次会话发起结账，未记录下单/)
    await fill('广告费', '20')
    await fill('净销售额', '120')
    await has(/下单为 0 但有销售额/)
    await fill('下单数', '4')
    await fill('广告前毛利率', '120')
    await has(/0 到 100/)
    await fill('广告前毛利率', '40')
    await has(/6\.00×/)
    await has(/28 USD/)
    assert.match(await brief('交给豆包诊断'), /120/)
    await narrow('快捷诊断')
    await click('查看示例')
    await click('按素材')
    const sort = field('排序指标')
    for (const key of await sort.locator('option').evaluateAll((nodes) => nodes.map((n) => n.value)))
      await sort.selectOption(key)
    await click('按渠道')
    await narrow('示例复盘')
    await click('返回我的数据')
    await click('追踪链接')
    await fill('独立站商品页', 'http://example.org/item')
    assert.ok(await btn('复制链接').isDisabled())
    await fill('独立站商品页', 'https://www.amazon.com/dp/test')
    await has(/Amazon 商品请使用/)
    await fill('独立站商品页', 'https://shop.example.org/item?access_token=EXAMPLE_ONLY')
    assert.equal(await input('独立站商品页'), '')
    assert.ok(await btn('复制链接').isDisabled())
    await fill('独立站商品页', 'https://shop.example.org/case?variant=7&utm_source=x&utm_id=old#item')
    await option('渠道', 'facebook')
    await option('流量媒介', 'paid_social')
    await fill('活动', 'winter_us')
    await fill('素材版本', 'detail_a')
    const url = new URL(await input('UTM 链接'))
    assert.equal(url.searchParams.get('utm_source'), 'facebook')
    assert.equal(url.searchParams.get('utm_medium'), 'paid_social')
    assert.equal(url.searchParams.get('utm_id'), null)
    assert.equal(url.searchParams.get('variant'), '7')
    assert.equal(url.hash, '#item')
    await click('复制链接')
    assert.equal(await copied(), url.href)
    await click('录入此版本')
    assert.equal(await input('素材版本'), 'detail_a')
    await fill('开始日期', '2026-08-20')
    await fill('结束日期', '2026-08-19')
    await click('保存记录')
    await has(/开始日期不能晚于/)
    await fill('结束日期', '2026-08-21')
    await click('保存记录')
    await has(/至少填写一项/)
    await fill('退款单量', '-1')
    await click('保存记录')
    await has(/退款单量请填写非负整数/)
    for (const [key, val] of Object.entries({
      数据来源: 'QA-analytics',
      曝光: '10000',
      点击: '250',
      到站会话: '200',
      订单: '10',
      退款单量: '2',
      广告费: '150',
      净销售额: '440.50',
    }))
      await fill(key, val)
    await narrow('活动数据')
    await click('保存记录')
    const csv = await download('导出本期 CSV')
    assert.match(csv, /"10","2","150","440.5"/)
    assert.match(csv, /"facebook","paid_social","winter_us","detail_a"/)
    await has(/5\.00%/)
    assert.match(await brief('交给豆包复盘'), /winter_us/)
    await click('录入数据')
    await fill('订单', '123')
    await click('保存记录')
    await has(/同周期已有/)
    await click('取消')
    await click('导入 CSV')
    const template = await download('下载模板')
    assert.ok(
      template.includes('sku,market,currency,start,end') &&
        template.includes('orders,refunds,spend,revenue'),
    )
    const upload = async (content) =>
      $('.ms-file input').setInputFiles({
        name: 'analytics.csv',
        mimeType: 'text/csv',
        buffer: Buffer.from(content),
      })
    await upload('x'.repeat(1024 * 1024 + 1))
    await page.getByText(/文件超过 1 MB/).waitFor()
    await upload('sku,market\n"broken')
    await page.getByText(/CSV 含有未闭合的引号/).waitFor()
    await upload(csv.split('\r\n')[0] + '\r\n' + (csv.split('\r\n')[1] + '\r\n').repeat(501))
    await page.getByText(/每次最多导入 500 条/).waitFor()
    await upload(csv.replace('"US"', '"JP"'))
    await page.getByText(/市场与当前商品不匹配/).waitFor()
    await upload(csv.replace('"detail_a"', '"detail_b"'))
    await $('.ms-preview').waitFor()
    await click('取消')
    assert.equal(await $('.ms-preview').count(), 0)
    await upload(csv.replace('"detail_a"', '"detail_b"'))
    await click('确认导入')
    await click('导入 CSV')
    await upload(csv.replace('"detail_a"', '"detail_b"').replace('"440.5"', '"421"'))
    await click('确认覆盖并导入')
    await restored()
    const total = await download('导出本期 CSV')
    assert.equal(total.trim().split('\r\n').length, 3)
    assert.match(total, /"detail_b".*"421"/)
    const rows = $('details').filter({ hasText: '本期原始记录' })
    await rows.locator('summary').click()
    await click('编辑 detail_a')
    await fill('退款单量', '3')
    await click('保存记录')
    assert.match(await download('导出本期 CSV'), /"10","3","150"/)
    if (!(await rows.evaluate((node) => node.open))) await rows.locator('summary').click()
    await click('删除 detail_b')
    await click('取消')
    await click('删除 detail_b')
    await click('确认删除')
    assert.doesNotMatch(await download('导出本期 CSV'), /detail_b/)
    await narrow('复盘报告')
    console.log(
      'PASS diagnostics, ROAS, UTM, refunds, entry, import/export, duplicate protection, edits, deletion, reload',
    )
  }

  async function budget() {
    await tool('算广告费上限')
    for (const [key, val] of [
      ['每单实收', '0'],
      ['每单非广告成本', '-5'],
      ['预计广告订单数', '-1'],
      ['目标每单利润', '5.001'],
    ]) {
      const orig = await input(key)
      await fill(key, val)
      assert.equal(await field(key).getAttribute('aria-invalid'), 'true')
      assert.ok(await btn('复制结果').isDisabled())
      await fill(key, orig)
    }
    await fill('每单实收', '60')
    await fill('每单非广告成本', '40')
    await fill('目标每单利润', '21')
    await has(/目标不可达/)
    await fill('目标每单利润', '10')
    await fill('预计广告订单数', '5')
    await has(/3\.00×/)
    await click('复制结果')
    const report = await copied()
    assert.match(report, /\$10\.00/)
    assert.match(report, /\$50\.00/)
    await click('存草稿')
    await narrow('预算')
    await market('GB')
    await fill('每单实收', '63.50')
    await click('复制结果')
    assert.match(await copied(), /£63.50/)
    await market('JP')
    await fill('每单实收', '4000.25')
    assert.equal(await field('每单实收').getAttribute('aria-invalid'), 'true')
    await market('DE')
    await fill('每单实收', '49,50')
    assert.equal(await field('每单实收').getAttribute('aria-invalid'), 'false')
    await market('US')
    assert.equal(await input('每单实收'), '60')
    const shot = field('广告后台截图')
    await shot.setInputFiles('public/renders/box.png')
    await btn('移除广告截图').waitFor()
    await click('移除广告截图')
    assert.equal(await $('.ad-shot img').count(), 0)
    await shot.setInputFiles('public/renders/box.png')
    await btn('移除广告截图').waitFor()
    await click('让豆包复盘')
    await $('dialog .refImage input').uncheck()
    assert.equal(await $('dialog .refImage input').isChecked(), false)
    await click('关闭')
    await restored()
    assert.equal(await $('.ad-shot img').count(), 0)
    assert.equal(await input('目标每单利润'), '10')
    await click('手动录入数据')
    assert.equal(await $('.subhead h1').innerText(), '获客复盘')
    console.log(
      'PASS budget, four locale formats, invalid inputs, screenshot opt-in and no image retention',
    )
  }

  async function services() {
    for (const name of [
      '找同类商品和达人',
      '规划广告投放',
      '筹备 TikTok Shop',
      '检查搜索曝光',
      '处理退款争议',
      '排查账号异常',
    ]) {
      await tool(name)
      const choices = $('.mk-service .mk-choices button')
      assert.equal(await choices.count(), ['找同类商品和达人', '规划广告投放'].includes(name) ? 4 : 3)
      const note = 'Only internal QA ' + name
      await fill('补充业务信息', note)
      for (const button of await choices.all()) {
        const label = await button.innerText()
        await button.click()
        assert.equal(await button.getAttribute('aria-pressed'), 'true')
        const prompt = await brief('预览豆包任务')
        assert.ok(prompt.includes(label) && prompt.includes(note))
        if (name === '处理退款争议') assert.match(prompt, /不自动提交申诉/)
      }
      await narrow(name)
      const related = $('.mk-service .mk-writebar .btn').first()
      const next = (await related.innerText()).trim()
      await related.click()
      assert.equal(await $('.subhead h1').innerText(), next)
    }
    await tool('回复买家')
    await click('退换货')
    assert.ok(await input('营销文案'))
    assert.match(await brief('让豆包精修'), /不得编造物流、退款状态/)
    console.log('PASS all 20 seller-assistance choices, six destinations and buyer refund drafts')
  }

  async function schedule() {
    await tool('热点雷达')
    await page.getByPlaceholder(/搜索公开视频/).fill('hiking trail')
    await click('每日晨报')
    await fill('北京时间', '')
    assert.ok(await btn('核对任务').isDisabled())
    await fill('北京时间', '08:15')
    await narrow('预约晨报')
    const task = await brief('核对任务')
    assert.match(task, /每天北京时间 08:15/)
    assert.match(task, /hiking trail/)
    assert.match(task, /不得声称已创建/)
    const once = await brief('豆包全网调研')
    assert.doesNotMatch(once, /定时调研/)
    assert.match(once, /7 天/)
    await click('重置')
    console.log('PASS scheduled brief, empty time guard and ad hoc research; no job created')
  }
  for (const job of [firstRetail, localProduct, social, store, measure, budget, services, schedule]) {
    if (!process.env.JOURNEY || process.env.JOURNEY.split(',').includes(job.name)) {
      try {
        await fresh()
        await job()
      } catch (err) {
        console.error(
          job.name,
          err.message.slice(0, 550),
          err.stack
            ?.split('\n')
            .filter((x) => x.includes('merchant-journeys'))
            .slice(0, 2)
            .join('\n'),
        )
        issues.push(job.name + ' failed')
      }
    }
  }
  assert.deepEqual(issues, [])
  console.log('PASS no page errors, popup attempts or clipped controls')
} finally {
  await browser.close()
}
