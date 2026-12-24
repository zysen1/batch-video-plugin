import { markets, platforms, safeUrl } from './domain.js'
import { compose } from './offers.js'
import { getStoreCopy } from './store.js'

export const locations = {
  US: ['America/New_York', '纽约'],
  GB: ['Europe/London', '伦敦'],
  DE: ['Europe/Berlin', '柏林'],
  JP: ['Asia/Tokyo', '东京'],
}

export const channels = { ...platforms, shopify: 'Shopify', amazon: 'Amazon' }

const cycle = ['tiktok', 'shopify', 'x', 'reddit', 'amazon', 'facebook', 'youtube']
const tasks = {
  youtube: {
    title: '发布一条 YouTube Shorts',
    time: '19:30',
    checks: [
      '预览画幅、字幕和封面，核实画面与音乐授权',
      '核对标题、简介和频道主页入口，确认受众及商业披露设置',
    ],
    next: '在 YouTube Studio 看观众从哪里划走。下一条只改开头，再对比新增订阅。',
    tool: ['cut', '做短片'],
  },
  tiktok: {
    title: '发一条产品演示短片',
    time: '19:30',
    checks: ['检查成片画幅、字幕和音乐授权', '核对商品入口与商业内容披露'],
    next: '记下观众在哪个镜头离开，下次只换开头两秒。',
    tool: ['cut', '做短片'],
  },
  secondVideo: {
    title: '换一个开头，再试一条',
    time: '19:30',
    checks: ['只替换前两秒，沿用上一条的主体画面', '使用相同商品入口，核对发布设置'],
    next: '两条各发布满 24 小时后，再对照平台的前两秒留存和商品点击。',
    tool: ['cut', '做短片'],
  },
  shopify: {
    title: '更新独立站商品首屏',
    time: '10:00',
    checks: ['核对首图、售价与变体库存', '在手机预览，测试从商品页加入购物车'],
    next: '从社媒链接进入商品页，核对落地款式和默认选项。',
    tool: ['store', '整理商品页'],
  },
  x: {
    title: '用一张特写讲清一个卖点',
    time: '12:30',
    checks: ['选一张能看清细节的实拍图', '核对链接预览，检查最终字数'],
    next: '把评论里的具体问题整理成一条后续回复。',
    tool: ['measure', '做追踪链接'],
  },
  reddit: {
    title: '向社区请教一个购买问题',
    time: '18:00',
    checks: ['先读版规，不允许商家调研时只做观察', '注明商家身份，不附购买链接'],
    next: '摘出两条顾客的原话，补进商品页常见问题。',
    tool: ['social', '管理社媒'],
  },
  amazon: {
    title: '核对商品标题和要点',
    time: '10:00',
    checks: ['核对站点、ASIN、变体和尺寸单位', '在卖家后台检查类目要求和前台预览'],
    next: '检查搜索词与标题是否对应，记录更新后的访客和下单情况。',
    tool: ['store', '整理商品页'],
  },
  facebook: {
    title: '发一条购买答疑帖',
    time: '17:30',
    checks: ['配一张使用场景图，检查移动端裁切', '确认主页身份与评论通知已开启'],
    next: '在评论区解答一个高频问题，个人订单转私信。',
    tool: ['social', '管理社媒'],
  },
}

const prompts = {
  EN: [
    (name, film) =>
      film
        ? `I sell ${name}. What detail would you like to see more clearly in this short video before buying?`
        : `I sell ${name} and want to improve the product page. What’s one thing you wish sellers would show in a photo before you buy?`,
    'What else would you like to see up close? Tell us in the comments.',
    '[product name]',
  ],
  DE: [
    (name, film) =>
      film
        ? `Ich verkaufe ${name}. Welches Detail würdet ihr vor dem Kauf in diesem kurzen Video gern genauer sehen?`
        : `Ich verkaufe ${name} und möchte die Produktseite verbessern. Welches Detail würdet ihr vor dem Kauf gern auf einem Foto sehen?`,
    'Welches Detail möchtet ihr aus der Nähe sehen? Schreibt es uns in die Kommentare.',
    '[Produktname]',
  ],
  JP: [
    (name, film) =>
      film
        ? `「${name}」の販売担当です。購入前に、この短い動画でもっと詳しく見たい部分はありますか？`
        : `「${name}」の販売担当です。商品ページを改善したいと考えています。購入前に写真で確認しておきたい点を教えていただけますか？`,
    'もっと近くで見たいところはありますか？ コメントで教えてください。',
    '[商品名]',
  ],
}

const text = (value) => (typeof value === 'string' ? value : '')
const dayMs = 86400000
const validDate = (value) =>
  /^\d{4}-\d\d-\d\d$/.test(text(value)) && Number.isFinite(Date.parse(value)) && shiftDay(value, 0) === value
export const shiftDay = (day, n) => new Date(Date.parse(day) + n * dayMs).toISOString().slice(0, 10)

const clocks = {}
function localParts(market, now) {
  const clock = (clocks[market] ??= new Intl.DateTimeFormat('en-CA', {
    timeZone: locations[market][0],
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }))
  const { year, month, day, hour, minute } = Object.fromEntries(
    clock.formatToParts(now).map((p) => [p.type, p.value]),
  )
  return `${year}-${month}-${day}T${hour}:${minute}`
}
export const marketDay = (market, now = new Date()) => localParts(market, now).slice(0, 10)

// Try both UTC offsets around the requested day. Daylight-saving gaps have
// no valid instant. A repeated wall time refers to its first occurrence.
export function instant(market, date, time) {
  if (!validDate(date) || !/^(?:[01]\d|2[0-3]):[0-5]\d$/.test(time)) return null
  const target = date + 'T' + time
  const guess = Date.parse(target + 'Z')
  for (const sample of [guess - dayMs, guess + dayMs]) {
    const offset = Date.parse(localParts(market, sample) + 'Z') - sample
    const result = guess - offset
    if (localParts(market, result) === target) return result
  }
  return null
}

export function publicLink(value) {
  const url = text(value).trim()
  if (!url || !safeUrl(url) || /[\s<>\\]/u.test(url)) return ''
  const parsed = new URL(url)
  for (const key of parsed.searchParams.keys()) {
    if (/token|pass(word)?|credential|secret|key|signature|session|auth/i.test(key)) return ''
  }
  if (/(?:token|password|secret|key|session|signature|auth)=/iu.test(parsed.hash)) return ''
  return parsed.href
}

// Keep internal notes and cost fields out of public copy. Imported product
// facts still require the seller's review before use in a listing.
function publicProduct(product, market) {
  const name = [product.enName, product.name].find((v) => localName(v, market))
  const brand = localName(product.brand, market) ? product.brand : ''
  const facts = text(product.facts)
    .split(/\r?\n/)
    .filter(
      (f) =>
        localName(f, market) &&
        !/(?:成本|利润|原価|仕入|cost|profit|margin|COGS|lieferant|kosten|gewinn|https?:|@|[$£€¥￥])/iu.test(
          f,
        ),
    )
    .join('\n')
  return {
    ...product,
    enName: name || (prompts[market] || prompts.EN)[2],
    brand,
    facts,
    url: publicLink(product.url),
  }
}
function localName(value, market) {
  const s = text(value).trim()
  return (
    !!s && !/[<>]/.test(s) && (!/[\p{Script=Han}ぁ-ヺ]/u.test(s) || (market === 'JP' && /[ぁ-ヺ]/u.test(s)))
  )
}

// The editable copy stays one string for older projects, the clipboard,
// and the calendar. Its first line is the Shorts title.
export function splitShortsCopy(copy) {
  const [title, ...body] = text(copy).split(/\r\n?|\n/)
  return { title: title.trim(), description: body.join('\n').trim() }
}

const shortsLine = (value) => {
  const line = text(value).replace(/\s+/gu, ' ').trim()
  return /https?:|www\.|@|[<>]|\b[\w-]+\.[a-z]{2,}\b/iu.test(line) ? '' : line
}
function shortsDraft(p, market, film) {
  const [angle, question, cta] = {
    DE: ['im Detail', 'Welches Detail möchtest du als Nächstes sehen?', 'Besuche unser Kanalprofil.'],
    JP: ['をクローズアップ', '次はどの部分を見たいですか？', 'チャンネルのプロフィールをご覧ください。'],
  }[market] || ['up close', 'What would you like to see up close next?', 'Visit our channel profile.']
  const name = [shortsLine(p.brand), shortsLine(p.enName) || (prompts[market] || prompts.EN)[2]]
    .filter(Boolean).join(' ')
  const title = name + (market === 'JP' ? '' : ' ') + angle
  const facts = p.facts.split('\n').map(shortsLine).filter(Boolean).slice(0, 2)
  const details = [name, ...facts].join(' · ')
  const draft = [Array.from(title).slice(0, 100).join(''), details + '\n' + question, cta].join('\n\n')
  return film ? shortsFilmCopy(film, draft) : draft
}

function shortsFilmCopy(film, draft) {
  const { title, description } = splitShortsCopy(draft)
  const parts = [shortsLine(film.hook), shortsLine(film.label)].filter(Boolean)
  const heading = [...new Set(parts)].join(' | ') || title
  // A caption rendered on screen may say “see link below”. Use the channel
  // profile CTA from the localized draft instead of promising a clickable URL.
  return [Array.from(heading).slice(0, 100).join(''), description].join('\n\n')
}

export function operationDraft(product, market, channel, selectedCopy = '', alternate = false, film = null) {
  const p = publicProduct(product, market)
  const [question, followUp] = prompts[market] || prompts.EN
  if (channel === 'youtube') return shortsDraft(p, market, film)
  if (channel === 'shopify' || channel === 'amazon') {
    const listing = getStoreCopy(p, market, channel)
    const body =
      channel === 'amazon'
        ? listing.bullets.join('\n')
        : listing.description === listing.title
          ? ''
          : listing.description
    return [listing.title, body].filter(Boolean).join('\n\n')
  }
  if (channel === 'reddit') return question(p.enName, film)
  if (channel === 'tiktok' && !alternate && text(selectedCopy).trim()) return selectedCopy.trim()
  const angle = channel === 'x' ? '细节' : channel === 'facebook' || alternate ? '顾虑' : '场景'
  const draft = compose(p, market, 'ads', angle).text
  if (channel === 'facebook') return draft + '\n\n' + followUp
  return draft
}

export function metricNames(channel) {
  if (channel === 'youtube') return ['播放量', '点赞数', '新增订阅']
  if (channel === 'reddit') return ['浏览量', '有效回复']
  if (channel === 'shopify') return ['商品页访问', '加购访问', '下单访问']
  if (channel === 'amazon') return ['商品页访问', '订单数']
  return [channel === 'tiktok' ? '播放量' : '曝光量', '链接点击', '归因订单']
}

export function weekStart(state, day) {
  if (!validDate(state?.start)) return day
  const distance = (Date.parse(day) - Date.parse(state.start)) / dayMs
  return shiftDay(day, -(((distance % 7) + 7) % 7))
}

// Only the file reference travels with a plan. A blob or an absolute path
// would stop working on another machine and must not appear in a calendar.
function filmReference(film) {
  const filename = text(film?.filename)
    .split(/[\\/]/)
    .pop()
    .replace(/[\u0000-\u001f]/g, '')
    .trim()
  return filename ? { filename, madeAt: text(film.madeAt) } : null
}

export function filmSlot(days, film, selected, now = Date.now()) {
  const ref = filmReference(film)
  if (!ref || !Object.hasOwn(platforms, film.channel)) return null
  const slots = days.filter((day) => day.channel === film.channel)
  const bound = slots.find((day) => day.film?.filename === ref.filename && day.film.madeAt === ref.madeAt)
  if (bound) return { day: bound, bound: true }
  const open = slots.filter((day) => !day.film && !day.done && !day.link && day.at > now)
  return { day: open.find((day) => day.date === selected) || open[0], bound: false }
}

export function filmCopy(film, day) {
  if (film.channel === 'youtube')
    return shortsFilmCopy(film, day?.copy || operationDraft({ enName: film.label }, 'US', 'youtube'))
  const parts = [film.hook, film.label, film.cta].map((s) => text(s).trim()).filter(Boolean)
  return [...new Set(parts)].join('\n')
}

export function bindFilm(state, start, day, film, selectedCopy = '', now = Date.now()) {
  const slot = filmSlot([day], film, day.date, now)
  if (!slot?.day || slot.bound) return state
  const edited = typeof state?.entries?.[day.date]?.[day.channel]?.copy === 'string'
  const ad = day.channel === 'tiktok' && !day.alternate && text(selectedCopy).trim()
  // Reddit uses the localized video question unless the merchant has already edited it.
  const fields = { film: filmReference(film), filmChecks: [] }
  if (day.channel !== 'reddit') fields.copy = edited || ad ? day.copy : filmCopy(film, day) || day.copy
  return editDay(state, start, day, fields)
}

export function planWeek(
  product,
  market,
  state = {},
  selectedCopy = '',
  start = marketDay(market),
  { drafts = true } = {},
) {
  return cycle.map((fallback, i) => {
    const date = shiftDay(start, i)
    const record = state?.entries?.[date]
    // Older weeks ended with a second TikTok. Keep its saved edits if the
    // record predates explicit channel selections. Only untouched slots change.
    const prior = i === 6 && record?.tiktok && !record.youtube ? 'tiktok' : fallback
    const channel = Object.hasOwn(channels, text(record?.channel)) ? record.channel : prior
    const saved = record?.[channel]
    const film = drafts && Object.hasOwn(platforms, channel) ? filmReference(saved?.film) : null
    const alternate = i === 6 && channel === 'tiktok'
    const task = tasks[alternate ? 'secondVideo' : channel]
    const time = typeof saved?.time === 'string' ? saved.time : task.time
    const metrics = metricNames(channel).map((_, idx) => text(saved?.metrics?.[idx]))
    const copy = !drafts
      ? ''
      : typeof saved?.copy === 'string'
        ? saved.copy
        : operationDraft(product, market, channel, selectedCopy, alternate, film)
    return {
      ...task,
      film,
      ...(film && channel !== 'youtube' && { title: channel === 'reddit' ? '用短片征求社区反馈' : '发布商品短片' }),
      date,
      channel,
      time,
      copy,
      metrics,
      alternate,
      at: instant(market, date, time),
      done: saved?.done === true,
      link: drafts ? publicLink(saved?.link) : '',
      checks: (film && !['reddit','youtube'].includes(channel) ? tasks.tiktok : task).checks.map((label, n) => ({
        label,
        checked: (film ? saved?.filmChecks : saved?.checks)?.[n] === true,
      })),
    }
  })
}

// Each day remembers independent edits per channel, including when a merchant
// changes their mind and switches back. Untouched drafts follow product edits.
export function editDay(previous, start, day, patch) {
  const entries = previous?.entries || {}
  const old = entries[day.date] || {}
  const channel = patch.channel || day.channel
  // The photo checklist may already be ticked. It cannot certify video rights.
  const fields =
    day.film && channel === day.channel && Array.isArray(patch.checks)
      ? { ...patch, filmChecks: patch.checks, checks: old[channel]?.checks }
      : patch
  const saved = { ...old[channel], ...fields }
  delete saved.channel
  if (
    channel === day.channel &&
    saved.copy === undefined &&
    (saved.done || saved.link || (Array.isArray(saved.metrics) && saved.metrics.some(Boolean)))
  )
    saved.copy = day.copy
  return {
    start: validDate(previous?.start) ? previous.start : start,
    entries: { ...entries, [day.date]: { ...old, channel, [channel]: saved } },
  }
}

export function freezeWeek(previous, days) {
  return days.reduce((state, day) => editDay(state, days[0].date, day, { copy: day.copy }), previous)
}

const pct = (n, d) => ((n / d) * 100).toLocaleString('zh-CN', { maximumFractionDigits: 2 }) + '%'
export function review(day) {
  const { channel, metrics, next } = day
  const result = { summary: '', next, invalid: false }
  if (!metrics.some((v) => v !== '')) return result
  if (metrics.some((v) => v !== '' && !/^\d{1,12}$/.test(v)))
    return { ...result, invalid: true, next: '请填写非负整数，未知的指标可以留空。' }
  const [views, actions, orders] = metrics.map((v) => (v === '' ? null : Number(v)))
  const store = channel === 'shopify'
  const social = !store && channel !== 'reddit' && channel !== 'amazon'
  if (
    (views === 0 && (actions > 0 || orders > 0)) ||
    (store && ((actions > views && views != null) || (orders > views && views != null)))
  ) {
    return { ...result, invalid: true, next: '这组数据的统计口径可能不同，请核对渠道和统计时段。' }
  }
  if (views == null) return { ...result, next: '补上' + metricNames(channel)[0] + '，再看这次表现。' }
  if (!views) return { ...result, next: '先检查页面或帖子是否公开，再核对平台数据是否已更新。' }
  const rates = []
  if (channel === 'youtube') {
    if (actions != null) rates.push('点赞率 ' + pct(actions, views))
    if (orders != null) rates.push('订阅转化率 ' + pct(orders, views))
    result.summary = rates.join(' · ')
    if (orders == null) result.next = '在 YouTube Studio 核对这条短片带来的新增订阅。'
    else if (!orders) result.next = '检查频道主页能否看清商品信息，片尾给出关注频道的具体理由。'
    return result
  }
  if (actions != null) {
    if (social) rates.push('点击率 ' + pct(actions, views))
    if (store) rates.push('加购率 ' + pct(actions, views))
    if (channel === 'reddit') rates.push('有效回复 ' + actions + ' 条')
    if (channel === 'amazon') rates.push('每百次访问 ' + Number(((actions * 100) / views).toFixed(2)) + ' 单')
  }
  if (store && orders != null) rates.push('下单率 ' + pct(orders, views))
  if (social && actions > 0 && orders != null) rates.push('点击下单率 ' + pct(orders, actions))
  result.summary = rates.join(' · ')
  if (actions == null) result.next = '补上' + metricNames(channel)[1] + '，区分没有数据和实际为零。'
  else if (actions === 0 && !orders) {
    result.next =
      {
        shopify: '用手机检查首屏能否选到有货的款式、看到到手价并成功加购。',
        amazon: '查看主图和价格，再核实库存、配送范围和可购买状态。',
        reddit: '检查版规和帖子状态。下次只问一个具体的使用问题。',
      }[channel] || '先从手机点一次链接。入口可用时，再试更具体的行动提示。'
  } else if (social && actions === 0 && orders > 0) {
    result.next = '有归因订单但未记录点击，请确认是否包含浏览归因。'
  } else if ((store || social) && orders === 0) {
    result.next = store
      ? '检查配送费显示、可送区域和支付步骤，试一次移动端结账。'
      : '确认归因窗口，再从该帖子进入商品页，核对承诺、库存和付款流程。'
  }
  return result
}

const csvField = (value) => {
  const raw = String(value ?? '').replace(/\u0000/gu, '')
  const clean = /^[\s\u0000-\u001f]*[=+\-@＝＋－＠]/u.test(raw) ? "'" + raw : raw
  return '"' + clean.replaceAll('"', '""') + '"'
}

export function operationsCSV(product, market, days) {
  const withFilm = days.some((day) => day.film)
  const header = [
    '商品',
    'SKU',
    '市场',
    '日期',
    '当地时间',
    '时区',
    '平台',
    '任务',
    '核对项',
    '文案',
    '完成状态',
    '公开链接',
    '指标一',
    '数值一',
    '指标二',
    '数值二',
    '指标三',
    '数值三',
    '复盘',
    '下一步',
    ...(withFilm ? ['成片文件名'] : []),
  ]
  const rows = days.map((day) => {
    const result = review(day)
    const fields = metricNames(day.channel)
    return [
      product.name,
      product.sku,
      markets[market],
      day.date,
      day.time,
      locations[market][0],
      channels[day.channel],
      day.title,
      day.checks.map((item) => (item.checked ? '✓ ' : '☐ ') + item.label).join('\n'),
      day.copy,
      day.done ? '已完成' : '待办',
      day.link,
      ...[0, 1, 2].flatMap((i) => [fields[i], day.metrics[i]]),
      result.summary,
      result.next,
      ...(withFilm ? [day.film?.filename] : []),
    ]
  })
  return '\ufeff' + [header, ...rows].map((row) => row.map(csvField).join(',')).join('\r\n') + '\r\n'
}

const calendarText = (value) =>
  String(value)
    .replaceAll('\\', '\\\\')
    .replace(/\r\n?|\n/g, '\\n')
    .replace(/[,;]/g, '\\$&')
    .replace(/[\u0000-\u001f]/g, ' ')
const utc = (ms) =>
  new Date(ms)
    .toISOString()
    .replace(/[-:]/g, '')
    .replace(/\.\d{3}/, '')
const encoder = new TextEncoder()
function folded(line) {
  let out = '',
    size = 0
  for (const char of line) {
    const n = encoder.encode(char).length
    if (size + n > 75) {
      out += '\r\n '
      size = 1
    }
    out += char
    size += n
  }
  return out
}

export function operationsICS(product, market, days, now = Date.now()) {
  const lines = [
    'BEGIN:VCALENDAR',
    'VERSION:2.0',
    'PRODID:-//Merchant Workbench//Operations//ZH-CN',
    'CALSCALE:GREGORIAN',
  ]
  for (const day of days) {
    if (day.done) continue
    if (day.at == null) throw new RangeError(day.date + ' 当地时间无效，请换一个时间')
    const notes = [
      ...(day.film ? ['成片文件名  ' + day.film.filename] : []),
      ...day.checks.map((c) => (c.checked ? '✓ ' : '☐ ') + c.label),
      '',
      '文案草稿',
      day.copy,
      '',
      review(day).next,
    ].join('\n')
    lines.push(
      'BEGIN:VEVENT',
      'UID:' + calendarText([product.id, market, day.date].join('-')) + '@operations.local',
      'DTSTAMP:' + utc(now),
      'DTSTART:' + utc(day.at),
      'DTEND:' + utc(day.at + 30 * 60000),
      'SUMMARY:' + calendarText([channels[day.channel], day.title, product.name].join(' · ')),
      'DESCRIPTION:' + calendarText(notes),
      'END:VEVENT',
    )
  }
  return [...lines, 'END:VCALENDAR'].map(folded).join('\r\n') + '\r\n'
}
