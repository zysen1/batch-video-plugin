import test from 'node:test'
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { buildTask, flows } from '../src/deskFlows.js'

const product = 'https://shop.example.org/products/product-3?color=Dark%20blue&variant=108'

test('eight short forms map to shipped skills and work without extra fields', () => {
  assert.deepEqual(
    flows.map((f) => f.id),
    ['film', 'trend', 'model', 'plan', 'social', 'store', 'ads', 'review'],
  )
  for (const flow of flows) {
    assert(flow.title && flow.desc && flow.skill)
    assert(flow.fields.length <= 3)
    assert.equal(new Set(flow.fields.map((x) => x.key)).size, flow.fields.length)
    const folder = flow.skill.replace(/-500$/, '')
    assert(
      existsSync(new URL('../doubao/merchant-workbench/skills/' + folder + '/SKILL.md', import.meta.url)),
    )
    const task = buildTask(flow.id, { product })
    assert(task.includes(flow.skill))
    assert(task.includes(product))
    assert.match(task, /本地待审草稿/)
    assert.doesNotMatch(task, /undefined|null/)
    for (const field of flow.fields) {
      assert(field.placeholder && field.label)
      for (const choice of field.options || []) {
        assert(buildTask(flow.id, { product, [field.key]: choice }).includes(choice))
      }
    }
    assert.throws(() => buildTask(flow.id, { product: '' }), /请先/)
    if (flow.id !== 'film') assert(buildTask(flow.id, { product: '折叠帐篷' }).includes('折叠帐篷'))
  }
})

test('single link defaults to full local dual video production with the current studio', () => {
  const job = buildTask('film', { product: ' ' + product + ' ' })
  for (const part of [
    'spotdesk-product-studio-500',
    '--url',
    '--market US',
    '--out',
    'start.sh',
    'start.ps1',
    'Blender',
    '72 小时',
    'TikTok',
    'YouTube Shorts',
    'MP4',
    '运营日历.md',
    '打开审片.html',
  ])
    assert(job.includes(part), part)
  assert(!job.includes('--photos-only'))
  assert.equal(job.split(product).length, 2)
  assert.throws(() => buildTask('film', { product: '折叠帐篷' }), /公开/)
})

test('production mode and scene reflect explicit choices, with no unsupported effect promises', () => {
  const task = buildTask('film', {
    product,
    scene: '飞车破幕',
    market: 'JP',
    mode: '仅用实拍图',
    channel: 'YouTube Shorts',
  })
  for (const part of [
    '--market JP',
    '日语',
    '优先预览 YouTube Shorts',
    '--photos-only',
    '飞车破幕',
    '分镜建议',
  ])
    assert(task.includes(part))
  assert(!task.includes('用 Blender'))
  assert(!buildTask('film', { product }).includes('飞车破幕'))
})

test('a standalone photo keeps the language, preview channel and validated options without inventing a URL', () => {
  const args = {
    product: '',
    hasPhoto: true,
    market: 'JP',
    mode: '仅用实拍图',
    channel: 'YouTube Shorts',
    scene: '缓慢推进',
    style: 'dive',
  }
  const task = buildTask('film', args)
  assert.match(task, /优先预览 YouTube Shorts/)
  assert.match(task, /日语/)
  assert.match(task, /缓慢推进/)
  assert.match(task, /仅用实拍图，不建模/)
  assert.doesNotMatch(task, /--url|--style|--photos-only|商品名称 ""/)
  assert.throws(() => buildTask('film', { ...args, scene: 'x'.repeat(241) }), /240/)
  assert.throws(() => buildTask('film', { ...args, scene: '密码：secret' }), /凭证/)
  assert.throws(() => buildTask('film', { ...args, product: 'http://shop.example.org/' }), /公开/)
  assert.throws(() => buildTask('model', args), /请先/)
  assert.match(buildTask('film', { ...args, product }), /--style dive/)
})

test('a selected opening becomes an explicit, bounded command option only on a link film', () => {
  for (const style of ['dive', 'drift', 'splash', 'camp', 'rocket', 'cover']) {
    assert.ok(buildTask('film', { product, style }).includes('--style ' + style + '，'))
    assert.ok(!buildTask('store', { product, style }).includes('--style'))
  }
  assert.ok(!buildTask('film', { product, scene: '飞车' }).includes('--style'))
  assert.throws(() => buildTask('film', { product, style: 'drift --out bad' }), /重新选择/)
  assert.match(buildTask('film', { product, market: 'DE' }), /内嵌英文字幕/)
})

test('invalid product sources never silently become free-text brand names', () => {
  const bad = [
    'http://shop.example.org/p',
    'file:///tmp/item',
    'ftp://shop.example.org/p',
    'javascript:alert(1)',
    'https://localhost/p',
    'https://127.1',
    'https://[::1]/p',
    'https://store.lan/p',
    'https://user:pw@shop.example.org/p',
    'https://shop.example.org:8443/p',
    'https://shop.example.org/login',
    'https://shop.example.org/p?access_token=test',
    'https://shop.example.org/p?%73ession=test',
    'https://shop.example.org/p?foo=%3Fpassword=test',
    'https://shop.example.org/p#secret',
    'https://shop.example.org/p%0Adata',
    'https://shop.example.org/p%xx',
    'https://shop.example.org/p?' + 'a=1&'.repeat(52),
  ]
  for (const badUrl of bad) {
    for (const id of ['film', 'trend', 'plan'])
      assert.throws(() => buildTask(id, { product: badUrl }), /链接|资料|文字/, badUrl)
  }
  assert.doesNotThrow(() =>
    buildTask('film', {
      product: 'https://shop.example.org:443/p/1?color=Black',
    }),
  )
})

test('limited fields and a bounded market and channel prevent draft leakage between workflows', () => {
  const input = {
    product,
    scene: 'dive',
    stats: 'previous draft',
    audience: 'family',
    market: 'de',
    channel: 'TikTok',
  }
  const ad = buildTask('ads', input)
  assert.match(ad, /德语/)
  assert.match(ad, /family/)
  assert.doesNotMatch(ad, /dive|previous draft/)
  assert.doesNotMatch(buildTask('social', { product, format: 'X 短帖' }), /TikTok|YouTube Shorts/)
  assert.throws(() => buildTask('store', { product, site: 'unknown' }), /销售渠道/)
  assert.throws(() => buildTask('social', { product, channel: 'unknown' }), /双平台/)
  assert.throws(() => buildTask('model', { product, market: 'unknown' }), /美国/)
  assert.throws(() => buildTask('bad', { product }), /工作台/)
  assert.throws(() => buildTask('review', { product, stats: 'buyer@example.org' }), /脱敏/)
  assert.throws(() => buildTask('ads', { product, fact: '密码：1234' }), /凭证/)
  assert.throws(() => buildTask('trend', { product, keyword: 'x'.repeat(250) }), /字符/)
})

test('planning, research, store drafts and performance reviews honor their data boundaries', () => {
  assert.throws(() => buildTask('plan', { product, start: '2027-02-29' }), /起始日期/)
  const plan = buildTask('plan', { product, start: '2028-02-29' })
  assert.match(plan, /2028-02-29/)
  assert.match(plan, /--revise/)
  assert.match(plan, /--start-date/)
  assert.match(buildTask('review', { product }), /待填|填写/)
  const stats = buildTask('review', { product, stats: 'US 0 USD\n访问 120' })
  assert.match(stats, /零值与缺失/)
  assert(stats.includes('0 USD\\n访问 120'))
  assert.match(buildTask('trend', { product, keyword: '开箱' }), /原始链接/)
  assert.match(buildTask('store', { product, site: 'Amazon' }), /主副图/)
  assert.match(buildTask('model', { product, output: '包装打样' }), /--packaging/)
  assert.doesNotMatch(buildTask('model', { product, output: '商品素材库' }), /--packaging/)
})
