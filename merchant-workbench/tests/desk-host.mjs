// Run "node tests/desk-host.mjs" after building desk-build/index.html.
// Execute the actual inline app + SDK in jsdom. All host traffic stays in memory.
// Layout, real media playback and native sandbox permissions require separate checks.
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { JSDOM, VirtualConsole } from 'jsdom'
import { setTimeout as delay } from 'node:timers/promises'
import { AppBridge } from '@modelcontextprotocol/ext-apps/app-bridge'
import {
  DoubaoListWorkbenchConversationsRequestSchema,
  DoubaoListWorkbenchArtifactsRequestSchema,
  DoubaoDeepLinkRequestSchema,
  DoubaoSchemeRoute,
  toSchemeUrl,
} from '@doubao-dev/doubao-mcp-extensions'
import sharp from 'sharp'
import { unpackKit } from '../src/productKit.js'

const html = readFileSync(new URL('../desk-build/index.html', import.meta.url), 'utf8')
const source = {
  conversationId: '901',
  openLink: toSchemeUrl(DoubaoSchemeRoute.ChatPage, { conversation_id: '901' }),
}
const fixture = 'first party demo'
const spec = new File([fixture], 'private-brief.txt', { type: 'text/plain' })
const photo = async (name, background) =>
  new File(
    [
      await sharp({ create: { width: 480, height: 360, channels: 3, background } })
        .webp()
        .toBuffer(),
    ],
    name,
    { type: 'image/webp' },
  )
const front = await photo('front.webp', 'teal')
const detail = await photo('detail.webp', 'orange')

// jsdom has no image decoder or canvas. Our WebP fixtures fit the size limit,
// so supply decoded dimensions and pass the original bytes through the canvas.
function media(w) {
  const blobs = new Map()
  let serial = 0
  w.URL.createObjectURL = (blob) => {
    const url = 'blob:local-' + serial++
    blobs.set(url, blob)
    return url
  }
  w.URL.revokeObjectURL = (url) => blobs.delete(url)
  const proto = w.HTMLImageElement.prototype
  const src = Object.getOwnPropertyDescriptor(proto, 'src')
  Object.defineProperty(proto, 'src', {
    ...src,
    set(url) {
      if (!blobs.has(url)) return src.set.call(this, url)
      blobs
        .get(url)
        .arrayBuffer()
        .then(async (buf) => {
          const bytes = Buffer.from(buf)
          const { width, height, format } = await sharp(bytes).metadata()
          Object.defineProperties(this, { naturalWidth: { value: width }, naturalHeight: { value: height } })
          this.encoded = 'data:image/' + format + ';base64,' + bytes.toString('base64')
          this.onload()
        })
        .catch(() => this.onerror?.())
    },
  })
  w.HTMLCanvasElement.prototype.getContext = function () {
    return {
      drawImage: (el) => {
        this.encoded = el.encoded
      },
    }
  }
  w.HTMLCanvasElement.prototype.toDataURL = function () {
    return this.encoded
  }
}

async function run(
  name,
  test,
  { status = 'submitted', message = { text: {}, image: {}, resource: {} }, standalone = false } = {},
) {
  const events = { messages: [], downloads: [], opens: [], copies: [], history: [], errors: [] }
  const host = new JSDOM('', { url: 'https://host.test/' })
  const bridge = new AppBridge(
    null,
    { name: 'OfflineDesktop', version: '1.0.0' },
    {
      message,
      downloadFile: {},
      experimental: { 'doubao/workbench': { listConversations: {}, listArtifacts: {} } },
    },
    { hostContext: { platform: 'desktop', displayMode: 'fullscreen', theme: 'light' } },
  )
  let ready = false,
    w
  bridge.oninitialized = () => {
    ready = true
  }
  bridge.onmessage = async (params) => {
    events.messages.push(params)
    return { _meta: { 'doubao/message': { status, conversationId: source.conversationId } } }
  }
  bridge.ondownloadfile = async ({ contents }) => {
    events.downloads.push(...contents)
    return {}
  }
  bridge.setRequestHandler(DoubaoDeepLinkRequestSchema, ({ params }) => {
    events.opens.push(params.url)
    return {}
  })
  bridge.setRequestHandler(DoubaoListWorkbenchConversationsRequestSchema, ({ params }) => {
    events.history.push(params)
    if (events.failRefresh) throw Error('offline fixture')
    return params.cursor
      ? { items: [] }
      : {
          items: [{ ...source, title: '咖啡器具测试项目', updatedAt: Date.now(), status: 'in_progress' }],
          nextCursor: 'next',
        }
  })
  bridge.setRequestHandler(DoubaoListWorkbenchArtifactsRequestSchema, () => {
    const common = { sourceConversation: source, type: 'file', updatedAt: Date.now() }
    return {
      items: [
        {
          ...common,
          artifactId: '1',
          name: '成片甲.mp4',
          file: { url: 'https://forbidden.invalid/private.mp4' },
        },
        { ...common, artifactId: '2', state: 'deleted', name: '已删除的附件.mp4' },
        { ...common, artifactId: '3', sourceConversation: null, name: '无来源附件.mp4' },
      ],
    }
  })
  // Keep the SDK's source checks intact, replacing only the parent's message transport.
  const transport = {
    async start() {},
    async close() {},
    async send(data) {
      queueMicrotask(() =>
        w.dispatchEvent(
          new w.MessageEvent('message', {
            source: host.window,
            origin: host.window.origin,
            data: structuredClone(data),
          }),
        ),
      )
    },
  }
  await bridge.connect(transport)
  host.window.postMessage = (data) => queueMicrotask(() => transport.onmessage(structuredClone(data)))
  const output = new VirtualConsole()
  output.on('jsdomError', (e) => events.errors.push(e.detail || e))
  const dom = new JSDOM(html, {
    runScripts: 'dangerously',
    pretendToBeVisual: true,
    virtualConsole: output,
    beforeParse(win) {
      w = win
      if (!standalone) Object.defineProperty(w, 'parent', { value: host.window })
      Object.assign(w, { TextEncoder, TextDecoder, structuredClone, File, Blob })
      w.HTMLDialogElement.prototype.showModal = function () {
        this.open = true
      }
      w.HTMLDialogElement.prototype.close = function () {
        this.open = false
      }
      w.navigator.clipboard = {
        async writeText(text) {
          events.copies.push(text)
        },
      }
      const block = () => {
        events.errors.push(Error('unexpected external operation'))
        throw events.errors.at(-1)
      }
      w.fetch = w.open = w.XMLHttpRequest = w.WebSocket = block
      media(w)
    },
  })
  const doc = w.document
  const get = (selector) => doc.querySelector(selector)
  const all = (selector) => Array.from(doc.querySelectorAll(selector))
  const text = () => get('#desk').textContent
  const until = async (fn, description = 'DOM update') => {
    for (let i = 0; i < 200; i++) {
      if (events.errors.length) throw events.errors[0]
      if (fn()) return
      await delay(10)
    }
    throw Error(name + ' / ' + description + ' timed out: ' + text().slice(-500))
  }
  const button = (label) =>
    all('button').find((b) => (b.getAttribute('aria-label') || b.textContent.trim()) === label)
  async function click(label) {
    const b = typeof label === 'string' ? button(label) : label
    assert.ok(b && !b.matches(':disabled'), 'Missing or disabled: ' + label + ' / ' + text().slice(-300))
    b.focus()
    b.click()
    await delay(0)
  }
  const field = (label) => get('[aria-label="' + label + '"]')
  async function fill(label, value) {
    const el = field(label)
    assert.ok(el && !el.matches(':disabled'), 'Missing field: ' + label)
    el.focus()
    Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), 'value').set.call(el, value)
    el.dispatchEvent(new w.Event(el.tagName === 'SELECT' ? 'change' : 'input', { bubbles: true }))
    await delay(0)
  }
  async function upload(files, drop = false) {
    const el = drop ? get('.assets') : field('添加商品素材')
    const event = new w.Event(drop ? 'drop' : 'change', { bubbles: true, cancelable: true })
    if (drop) event.dataTransfer = { files, types: ['Files'] }
    else Object.defineProperty(el, 'files', { value: files, configurable: true })
    el.dispatchEvent(event)
    await delay(0)
    await until(() => !get('fieldset').disabled, 'material processing')
  }
  async function preview() {
    await click('预览任务')
    await until(() => get('dialog[open] .message'), 'preview')
    assert.equal(events.messages.length, 0)
    return field('任务内容').value
  }
  async function receipt(title) {
    await until(() => get('.receipt'), 'receipt')
    assert.ok(get('.receipt').textContent.includes(title))
    assert.equal(events.messages.length, 1)
    assert.equal(events.messages[0].role, 'user')
    assert.deepEqual(events.opens, [])
    return events.messages[0].content
  }
  try {
    await until(() => button('生成推广素材') && (standalone || ready), 'SDK handshake / first render')
    await delay(10)
    assert.equal(events.messages.length, 0)
    await test({ events, get, all, text, until, button, click, field, fill, upload, preview, receipt })
    assert.deepEqual(events.errors, [])
    console.log('PASS', name)
  } finally {
    await bridge.close()
    dom.window.close()
    host.window.close()
  }
}

const product = '商品名称或链接'
const brief = (text) => JSON.parse(text.split('\n').at(-1))

await run(
  'validation, concept, receipt and history',
  async ({ get, click, fill, text, receipt, events, until, button }) => {
    for (const invalid of ['', 'https://shop.example.org/private?token=test']) {
      await fill(product, invalid)
      await click('生成推广素材')
      assert.ok(get('[role=alert]'))
      assert.equal(events.messages.length, 0)
    }
    await fill(product, '暴力风扇')
    await click('生成推广素材')
    const [task] = await receipt('商品全套推广')
    assert.match(task.text, /--concept jetfan/)
    assert.match(task.text, /--bundle/)
    assert.equal(brief(task.text).参考平台.length, 6)
    await click('查看进度')
    await until(() => events.opens.length === 1)
    await click('我的项目')
    await until(() => button('加载更多'))
    await click('加载更多')
    await until(() => !button('加载更多'))
    assert.equal(events.history.at(-1).cursor, 'next')
    events.failRefresh = true
    await click('刷新')
    await until(() => text().includes('读取失败'))
    assert.match(text(), /咖啡器具测试项目/)
    await click('素材与成片')
    await until(() => text().includes('成片甲.mp4'))
    assert.doesNotMatch(text(), /已删除的附件|无来源附件/)
    await fill('搜索项目', '不存在')
    assert.match(text(), /没有匹配/)
    await fill('搜索项目', '成片')
    await click(get('.projectRows button'))
    await until(() => events.opens.length === 2)
    assert.deepEqual(events.opens, [source.openLink, source.openLink])
  },
)

await run(
  'uploads, role order, shared details, combined campaign',
  async ({ get, field, fill, click, upload, preview, receipt, text }) => {
    await fill(product, '暴力风扇')
    await fill('目标市场', 'DE')
    await fill('商品卖点', '短吹嘴')
    await click(get('.toggle'))
    await fill('品牌或公司', 'North')
    await fill('目标买家', '汽车美容店')
    await fill('规格与供货条件', '黑色\n可拆卸')
    await upload([new File(['invalid'], 'bad.pdf')])
    assert.match(text(), /PDF 文件头无效/)
    await upload([front, spec])
    await upload([detail], true)
    await upload([spec])
    assert.match(text(), /已添加相同内容/)
    await click('查看 detail.webp')
    await click('设为主图')
    assert.equal(get('.thumb img').alt, 'detail.webp')
    await click('查看 front.webp')
    await click('细节图')
    await click('客户开发')
    await click('已有官网名单')
    await fill('客户官网名单', 'hidden.example.org')
    await click('热门营销')
    assert.equal(field('商品卖点').value, '短吹嘴')
    await click('Reddit')
    await click('YouTube')
    await fill('时间范围', '7')
    await fill('创意方向', 'problem')
    await fill('营销目标', 'wholesale')
    await click(get('.withLeads input'))
    await click('只查热点')
    const research = await preview()
    assert.match(research, /--playbooks/)
    assert.doesNotMatch(research, /--campaign|--listing|--prospects|hidden\.example/)
    await click('关闭')
    await click('上架文案')
    const listing = await preview()
    assert.match(listing, /--listing/)
    assert.equal(brief(listing).营销目标, '批发询盘')
    assert.doesNotMatch(listing, /--playbooks|--prospects|--campaign|hidden\.example/)
    await click('关闭')
    await click('全套推广')
    const task = await preview()
    const data = brief(task)
    assert.deepEqual(data.参考平台, ['YouTube', 'Reddit'])
    assert.equal(data.近几天, 7)
    assert.equal(data.method, 'problem')
    assert.equal(data.营销目标, '批发询盘')
    assert.equal(data.商品资料, '黑色 可拆卸')
    assert.equal(data.品牌, 'North')
    assert.equal(data.目标买家, '汽车美容店')
    assert.equal(data.同步客户开发, true)
    assert.equal(data.商品卖点, '短吹嘴')
    assert.deepEqual(
      data.附件.map((i) => i.role),
      ['product', 'detail', 'spec'],
    )
    assert.match(task, /--assets/)
    assert.match(task, /--prospects/)
    assert.doesNotMatch(task, /--concept|hidden\.example|private-brief/)
    await click('提交到豆包')
    const [job, a, b, doc] = await receipt('营销素材与客户开发')
    assert.equal(job.text, task)
    assert.equal(a.type, 'image')
    assert.equal(a.data, Buffer.from(await detail.arrayBuffer()).toString('base64'))
    assert.equal(b.data, Buffer.from(await front.arrayBuffer()).toString('base64'))
    assert.equal(doc.resource.uri, 'attachment://workbench/3/spec-3.txt')
    assert.equal(Buffer.from(doc.resource.blob, 'base64').toString(), fixture)
  },
)

await run(
  'sample, removal and new product isolation',
  async ({ get, field, fill, click, all, until, preview, events }) => {
    await click('试用示例')
    await until(() => !get('fieldset').disabled, 'built-in sample')
    assert.equal(all('.thumb').length, 3)
    assert.match(field(product).value, /VELA/)
    await click('移除 detail.webp')
    assert.equal(all('.thumb').length, 2)
    await click(get('.withLeads input'))
    await fill(product, '折叠椅')
    await click('换新商品')
    assert.equal(get('.withLeads input').checked, false)
    assert.equal(all('.thumb').length, 0)
    const task = await preview()
    assert.equal(brief(task).商品, '折叠椅')
    assert.doesNotMatch(task, /VELA|--assets|--prospects|600 mL/)
    assert.equal(events.messages.length, 0)
  },
)

await run('product and market only ignore old lead preferences, sites and attachments', async ({fill,click,field,get,preview,receipt,upload})=>{
  await fill(product,'暴力风扇')
  await upload([front,spec])
  await click('客户开发')
  assert.equal(field('查找数量').value,'25')
  await fill('目标客户','不应出现的旧偏好')
  await click('已有官网名单')
  await fill('客户官网名单','private.example.org')
  await click('按市场找客户')
  get('.taskPane .withLeads input').click()
  await delay(0)
  assert.ok(field('目标客户').disabled)
  const t=await preview()
  assert.deepEqual(brief(t),{市场:'美国（US）',商品:'暴力风扇',目标客户:'按商品品类匹配的当地经销商或专业零售商',目标有效企业数:25})
  assert.doesNotMatch(t,/旧偏好|private[.]example|front.webp|image-1|spec-2/)
  await click('提交到豆包')
  const [job,...files]=await receipt('客户开发')
  assert.equal(files.length,0)
  assert.equal(job.text,t)
})

await run(
  'website list, market mode, switching and submission',
  async ({ fill, field, click, preview, receipt, events, get, text }) => {
    await fill(product, '露营灯')
    await click('客户开发')
    await fill('目标客户', '户外零售商')
    await fill('查找数量', '25')
    assert.ok(get('.leadList'))
    await click('已有官网名单')
    assert.equal(get('.leadList'),null)
    assert.ok(get('.row.single input[aria-label="目标客户"]'))
    assert.match(get('.leadSummary').textContent,/采购入口/)
    for (const invalid of ['', 'http://localhost']) {
      await fill('客户官网名单', invalid)
      await click('找客户并写开发信')
      assert.ok(get('[role=alert]'))
      assert.equal(events.messages.length, 0)
    }
    const sites = 'www.north.example.org\nhttps://north.example.org/contact\ntrail.example.org'
    await fill('客户官网名单', sites)
    assert.match(text(), /去重后 2 家企业/)
    await click('按市场找客户')
    await click('热门营销')
    await click('客户开发')
    assert.equal(field('客户官网名单'), null)
    const market = brief(await preview())
    assert.equal(market.目标有效企业数, 25)
    assert.equal(market.指定官网, undefined)
    await click('关闭')
    await click('已有官网名单')
    assert.equal(field('客户官网名单').value, sites)
    await click('找客户并写开发信')
    const [task] = await receipt('客户开发')
    assert.match(task.text, /--prospects/)
    assert.doesNotMatch(task.text, /--campaign|--listing|--playbooks/)
    const data = brief(task.text)
    assert.equal(data.目标有效企业数, undefined)
    assert.deepEqual(data.指定官网, ['https://www.north.example.org/', 'https://trail.example.org/'])
  },
)

await run(
  'ZIP export and import, rename and reset',
  async ({ events, get, field, click, fill, upload, until, all }) => {
    await fill(product, '台灯')
    await fill('目标市场', 'JP')
    await fill('商品卖点', '折叠支架')
    await upload([front, spec])
    await click('保存资料包')
    await until(() => events.downloads.length === 1 && !get('fieldset').disabled)
    const saved = events.downloads[0].resource
    assert.equal(saved.mimeType, 'application/zip')
    const kit = new File([Buffer.from(saved.blob, 'base64')], 'product.zip', { type: saved.mimeType })
    assert.equal((await unpackKit(kit)).files.length, 2)
    await click('客户开发')
    await click('已有官网名单')
    await fill('客户官网名单', 'old.example.org')
    await fill(product, '新名称')
    await click('保留资料')
    assert.equal(field('商品卖点').value, '折叠支架')
    await upload([kit], true)
    await click('取消')
    assert.equal(field(product).value, '新名称')
    await upload([kit], true)
    await click('载入资料包')
    assert.equal(field(product).value, '台灯')
    assert.equal(all('.thumb').length, 2)
    assert.equal(field('客户官网名单'), null)
    await click('已有官网名单')
    assert.equal(field('客户官网名单').value, '')
    await click('更换商品')
    await click('换新商品')
    assert.equal(field(product).value, '')
    assert.equal(field('目标市场').value, 'JP')
    assert.equal(field('商品卖点').value, '')
    assert.equal(all('.thumb').length, 0)
    assert.equal(events.messages.length, 0)
  },
)

await run(
  'resource-only host packages a photo',
  async ({ upload, click, receipt }) => {
    await upload([front])
    await click('生成推广素材')
    const [task, zip] = await receipt('商品全套推广')
    assert.match(task.text, /--assets/)
    assert.equal(zip.resource.mimeType, 'application/zip')
    const kit = await unpackKit(new Blob([Buffer.from(zip.resource.blob, 'base64')]))
    assert.equal(kit.files[0].role, 'product')
  },
  { message: { text: {}, resource: {} } },
)

await run(
  'attachment draft requires manual confirmation',
  async ({ events, upload, click, button, get, until }) => {
    await upload([front])
    await click('生成推广素材')
    await until(() => get('dialog[open] .warn'))
    assert.match(get('dialog .warn').textContent, /草稿/)
    assert.equal(button('提交到豆包'), undefined)
    assert.equal(get('.receipt'), null)
    await click('关闭')
    assert.equal(events.messages.length, 1)
    assert.equal(events.messages[0].content[1].type, 'image')
    assert.ok(button('查看 front.webp'))
  },
  { status: 'drafted' },
)

for (const status of ['drafted', 'cancelled', 'unknown']) {
  await run(
    status + ' is not submission',
    async ({ events, get, fill, click, until }) => {
      await fill(product, '露营灯')
      await click('上架文案')
      await click('生成上架文案')
      await until(() => get('[role=alert]'))
      assert.match(
        get('[role=alert]').textContent,
        status === 'drafted' ? /草稿/ : status === 'cancelled' ? /取消或拒绝/ : /提交状态/,
      )
      assert.equal(get('.receipt'), null)
      assert.equal(events.messages.length, 1)
      assert.match(events.messages[0].content[0].text, /--listing/)
    },
    { status },
  )
}
for (const standalone of [true, false]) {
  await run(
    standalone ? 'standalone preview' : 'text-only host fallback',
    async ({ events, get, button, upload, click, fill, until }) => {
      await fill(product, '户外水壶')
      await upload([spec])
      await click('只查热点')
      await click('查找海外热点')
      await until(() => get('dialog[open]'))
      assert.ok(get('dialog .warn'))
      assert.equal(button('提交到豆包'), undefined)
      await click('复制任务')
      assert.match(events.copies[0], /--playbooks/)
      assert.equal(events.messages.length, 0)
      assert.equal(get('.receipt'), null)
    },
    { standalone, message: { text: {} } },
  )
}

await run('reference URLs stay in research and campaign, never in leads or listings',async ({fill,click,get,field,preview,events})=>{
  await fill(product,'暴力风扇')
  await click('补充原帖')
  const sample='https://www.youtube.com/watch?v=abcdefghijk'
  await fill('参考原帖链接',sample+'\nhttps://youtu.be/abcdefghijk?utm_source=trial')
  await click('收起链接')
  assert.equal(get('.postLink').textContent,'已选 1 条原帖')
  await click('Reddit')
  assert.match(get('.networks [role=alert]').textContent,/YouTube/)
  await click('预览任务')
  assert.equal(get('dialog[open]'),null)
  await click('YouTube')
  const full=await preview()
  assert.deepEqual(brief(full).参考原帖,[{platform:'YouTube',url:sample}])
  assert.doesNotMatch(full,/utm_source/)
  assert.match(full,/metric 留空/)
  await click('关闭')
  await click('只查热点')
  assert.deepEqual(brief(await preview()).参考原帖,brief(full).参考原帖)
  await click('关闭')
  await click('上架文案')
  assert.doesNotMatch(await preview(),/abcdefghijk/)
  await click('关闭')
  await click('客户开发')
  assert.doesNotMatch(await preview(),/abcdefghijk/)
  await click('关闭')
  await click('更换商品')
  await click('换新商品')
  await click('热门营销')
  await click('只查热点')
  await click('补充原帖')
  assert.equal(field('参考原帖链接').value,'')
  assert.equal(events.messages.length,0)
})
