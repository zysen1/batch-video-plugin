// This browser path uses only public CORS-enabled JSON. Vite bundles the rules
// locally so an embedded workbench needs neither a Python process nor storage.
import ideas from '../radar/ideas.json' with { type: 'json' }

const TIMEOUT = 5500
const oneLine = (value) => (typeof value === 'string' ? value.replace(/\s+/gu, ' ').trim() : '')
const url = (base, params) => base + '?' + new URLSearchParams(params)
const date = (ms) =>
  Number.isFinite(ms) && Number.isFinite(new Date(ms).getTime())
    ? new Date(ms).toISOString().replace(/\.\d+Z$/, 'Z')
    : null
const metric = (count, unit) =>
  Number.isSafeInteger(count) && count >= 0 ? count.toLocaleString('en-US') + ' ' + unit : ''

function normalize(market, query) {
  market = oneLine(market).toUpperCase()
  if (!['US', 'GB', 'DE', 'JP'].includes(market)) throw new RangeError('市场须为 US、GB、DE 或 JP')
  if (typeof query !== 'string') throw new TypeError('请输入文本关键词')
  query = oneLine(query)
  if (Array.from(query).length > 120) throw new RangeError('搜索词最多 120 个字符')
  return { market, query }
}

function localize(market, query) {
  if (!Object.hasOwn(ideas.searchTerms, query)) return query
  return ideas.searchTerms[query][market === 'DE' ? 1 : market === 'JP' ? 2 : 0]
}

function pattern(words) {
  const alternatives = words.split('|').map((word) => {
    const escaped = word.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
    return /[\u3040-\u9fff]/u.test(word) ? escaped : '(?<![\\p{L}\\p{N}_])' + escaped + '(?![\\p{L}\\p{N}_])'
  })
  return new RegExp(alternatives.join('|'), 'giu')
}

const sensitive = pattern(ideas.sensitive)
const rules = ideas.scenes.map((scene) => ({ ...scene, test: pattern(scene.words) }))

export function suggestVisual(title) {
  title = oneLine(title)
  if (!title.match(sensitive)) {
    for (const rule of rules) {
      if (rule.visual === '背包视角' && /トレーニングキャンプ|春季キャンプ/.test(title)) continue
      const matched = title.match(rule.test)
      if (matched)
        return {
          visual: rule.visual,
          idea: rule.idea,
          products: [...rule.products],
          matched: [...new Set(matched)].slice(0, 4),
        }
    }
  }
  return { visual: '', idea: '', products: [], matched: [] }
}

export function searchLinks(market = 'US', query = '') {
  const args = normalize(market, query)
  const term = localize(args.market, args.query)
  const sample = term || 'product reveal'
  return [
    [
      'TikTok 热门标签',
      url('https://ads.tiktok.com/creative/creativeCenter/trends/hashtag', {
        region: args.market,
        period: 7,
      }),
    ],
    ['TikTok 视频', url('https://www.tiktok.com/search/video', { q: sample })],
    [
      'YouTube Shorts',
      url('https://www.youtube.com/results', { search_query: sample + ' #shorts', gl: args.market }),
    ],
    ['X', url('https://x.com/search', { q: sample, f: 'live' })],
    ['Reddit', url('https://www.reddit.com/search/', { q: sample, sort: 'hot' })],
    [
      'Facebook 广告库',
      url('https://www.facebook.com/ads/library/', {
        active_status: 'active',
        ad_type: 'all',
        country: args.market,
        q: sample,
        search_type: 'keyword_unordered',
      }),
    ],
    [
      'Google Trends',
      term
        ? url('https://trends.google.com/trends/explore', { geo: args.market, q: term, date: 'now 7-d' })
        : url('https://trends.google.com/trending', { geo: args.market }),
    ],
  ].map(([name, url]) => ({ name, url }))
}

function providers(market, query, term) {
  function videos(search = '', topic = '', name = 'Dailymotion') {
    const params = {
      fields: 'created_time,explicit,id,title,views_total',
      limit: topic ? 60 : 35,
      family_filter: true,
    }
    if (search) Object.assign(params, { search, sort: 'relevance', timeframe: 90 * 86400 })
    else Object.assign(params, { country: market.toLowerCase(), sort: 'trending' })
    return {
      name: topic ? 'Dailymotion · ' + topic : name,
      url: url('https://api.dailymotion.com/videos', params),
      kind: 'video',
      market: search ? 'GLOBAL' : market,
      search_term: search,
      topic,
      limit: topic ? 2 : search ? 12 : 8,
    }
  }
  if (term) {
    const english = localize('US', query)
    return english.toLowerCase() === term.toLowerCase()
      ? [videos(term)]
      : [videos(term), videos(english, '', 'Dailymotion · 英文补充')]
  }
  return [
    videos(),
    {
      name: 'Bluesky',
      url: 'https://public.api.bsky.app/xrpc/app.bsky.unspecced.getTrends?limit=10',
      kind: 'social',
      market: 'GLOBAL',
      search_term: '',
      limit: 8,
    },
    ...['蹦极', '飞车', '转场'].map((topic) => videos(localize('US', topic), topic)),
  ]
}

function matches(title, term) {
  if (!term) return true
  const lower = title.toLowerCase()
  const phrase = term.toLowerCase()
  if (phrase === 'bungee jumping') return /bung(?:ee|y)[\s-]*jump/.test(lower)
  if (phrase === 'video transition') {
    return (
      lower.includes('transition') &&
      !lower.includes('transition to') &&
      /video|fashion|smooth|clean|clip|edit|style|outfit|makeup|cosplay|product|camera|vfx|challenge|tutorial|trend|reveal|reel|shorts|#transition|^transitions?$/.test(
        lower,
      )
    )
  }
  if (phrase === 'car stunt' && /\blevel\s*\d+/.test(lower)) return false
  return (phrase.match(/[\p{L}\p{N}_]+/gu) || [phrase]).every((word) => lower.includes(word))
}

function parseRows(data, source) {
  const video = source.kind === 'video'
  const rows = video ? data?.list : data?.trends
  if (!Array.isArray(rows)) throw new Error('来源格式异常或需要登录')
  const items = []
  for (const row of rows.slice(0, 100)) {
    const title = oneLine(video ? row?.title : row?.displayName).slice(0, 320)
    if (!title || !matches(title, source.search_term)) continue
    const visual = suggestVisual(title)
    if (source.topic && !visual.visual.includes(source.topic)) continue
    const item = {
      title,
      source: source.name,
      publisher: source.name,
      kind: source.kind,
      market: source.market,
      ...visual,
    }
    if (video) {
      if (row.explicit || typeof row.id !== 'string' || !/^[a-zA-Z0-9]+$/.test(row.id)) continue
      item.id = 'dm-' + row.id
      item.url = 'https://www.dailymotion.com/video/' + row.id
      item.metric = metric(row.views_total, '播放')
      item.published_at = row.created_time > 0 ? date(row.created_time * 1000) : null
    } else {
      const path = oneLine(row.link)
      item.id = 'bsky-' + (oneLine(row.topic) || encodeURIComponent(title))
      item.url = /^\/profile\/[a-zA-Z0-9:._-]+\/feed\/[a-zA-Z0-9_-]+$/.test(path)
        ? 'https://bsky.app' + path
        : url('https://bsky.app/search', { q: title })
      item.metric = metric(row.postCount, '帖')
      item.published_at = /(?:[+-]\d\d:\d\d|Z)$/.test(row.startedAt) ? date(Date.parse(row.startedAt)) : null
    }
    items.push(item)
  }
  if (source.search_term) {
    const views = (item) => Number(item.metric.replace(/\D/g, '')) || 0
    items.sort(
      (a, b) =>
        (source.topic && views(b) - views(a)) || (b.published_at || '').localeCompare(a.published_at || ''),
    )
  }
  items.sort((a, b) => Number(Boolean(b.visual)) - Number(Boolean(a.visual)))
  return items
}

async function read(source) {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), TIMEOUT)
  const { topic, limit, ...status } = source
  try {
    const response = await fetch(source.url, {
      signal: controller.signal,
      mode: 'cors',
      credentials: 'omit',
      referrerPolicy: 'no-referrer',
    })
    if (!response.ok) {
      const reason = [401, 403, 429].includes(response.status) ? '访问受限' : '来源请求失败'
      throw new Error(`${reason}（HTTP ${response.status}）`)
    }
    const items = parseRows(await response.json(), source)
    return { status: { ...status, count: 0, ok: true, error: '' }, items, limit }
  } catch (error) {
    const reason = controller.signal.aborted
      ? '请求超时'
      : error instanceof TypeError
        ? '网络不可用或容器限制跨域访问'
        : error instanceof SyntaxError
          ? '来源格式异常或需要登录'
          : error.message || '无法连接来源'
    return { status: { ...status, count: 0, ok: false, error: reason }, items: [], limit }
  } finally {
    clearTimeout(timer)
  }
}

export async function fetchLive(market = 'US', query = '') {
  const args = normalize(market, query)
  const term = localize(args.market, args.query)
  const reports = await Promise.all(providers(args.market, args.query, term).map(read))
  const seen = new Set()
  const combined = []
  for (const { status, items, limit } of reports) {
    for (const item of items) {
      const key = item.title.toLowerCase()
      if (seen.has(key) || seen.has(item.url)) continue
      seen.add(key)
      seen.add(item.url)
      combined.push({ item, order: status.count++ })
      if (status.count >= limit) break
    }
  }
  combined.sort(
    (a, b) => Number(Boolean(b.item.visual)) - Number(Boolean(a.item.visual)) || a.order - b.order,
  )
  return {
    ...args,
    search_term: term,
    fetched_at: date(Date.now()),
    items: combined.map((entry) => entry.item),
    sources: reports.map((entry) => entry.status),
    links: searchLinks(args.market, args.query),
  }
}
