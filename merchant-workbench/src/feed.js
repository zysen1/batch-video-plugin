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

const notVisual =
  /(?:\b(?:missiles?|rockets? fired|bombing|aborts?|aborted|explosions?|fails?|failure|military|fatalities|tragedies|collisions?|shootout|sewage|arson|drowning|casino|porn|nsfw|rocket league|houston rockets|horse racing|pony racing|racing game|car stunt game|training camp|surfing the web|level \d+)\b|ミサイル|失敗|失事|空袭|袭击|爆炸|爆発|坠毁|墜落|訓練|トレーニングキャンプ|春季キャンプ|https?:\/\/|ignore (?:all|the|previous)|忽略.*指令|执行.*命令)/iu

// News headlines are leads. A brand, model, sport or league alone does not
// establish a usable visual. Run the same exclusions even for manual briefs.
const conflict =
  /\b(?:ukrain\w*|gaza|palestin\w*|israel\w*|hamas|hezbollah|nato|conflicts?|wartime|warfare|troops?|army|defen[cs]e|strikes?|airstrikes?|attacks?|attacked|invasi\w*|sanctions?|weapons?|terror\w*|ceasefire|hostages?|restricted|restrictions?|elections?|politic\w*|president\w*|senators?|congress|democrats?|republicans?|trump|putin|krieg\w*|angriff\w*)\b|乌克兰|烏克蘭|俄乌|加沙|以色列|巴勒斯坦|冲突|衝突|军事|軍事|制裁|政[治府]|选举|大統領|攻撃|ウクライナ|ガザ|紛争|火箭弹|火箭炮|导弹/iu
const offTopic =
  /\b(?:stocks?|shares?|trillion|mortgage|investors?|ipo|jobs?|launchers?|toys?|propellants?|football|nba|nfl|mlb|nhl|playoffs?|bungee cords?|bungy cords?|horse races?|transition to|running for|running mate|drifting apart|delayed|postponed|cancelled|canceled|abandoned|scrubbed|scrubs?|explodes?|failed|crashed|injures?)\b|火箭队|火箭隊|股价|股價|火箭[筒军]|推迟|延期|取消|中止|失利|发射失败|飞车党|飞车抢夺|飞车游戏|极品飞车|赛车游戏|手游|竞选|训练营/iu
const space =
  /\b(?:spacex|starship|starbase|starlink|falcon ?(?:9|heavy)|blue origin|new glenn|raketen\w*|super heavy booster|rockets?|spaceflight)\b|火箭|星舰|星艦|助推器|猎鹰九号|ロケット|スペースX/iu
const vehicle =
  /\b(?:starship|falcon ?(?:9|heavy)|new glenn|raketen\w*|boosters?|rockets?)\b|火箭|星舰|星艦|助推器|猎鹰九号|ロケット/iu
const uncertainFlight =
  /\b(?:lunar|moon|mars|asteroid|simulat(?:ed|ion)|contracts?|deal|landing page|app|service|website|launch (?:pad|site|window|date|schedule|tower)|plans?|planned|planning|upcoming|attempts?|expected|scheduled|aims?|hopes?|prepares?|preparations?|set to|will|might|residential|suburb|apartment|hospital|district|debris)\b|登月|月面|模拟|合约|网站|服务|发射(?:场|台|架|塔|窗口)|计划|拟于|即将|预计|将于|未能|尝试|居民区|住宅|残骸|予定|準備/iu
const captureSystem =
  /\b(?:booster (?:capture|catch(?:ing)?) (?:system|technology)|recovery (?:system|technology))\b|助推器捕获系统|火箭回收技术/iu
const recovery =
  /\b(?:landing|landed|lands|recover(?:y|ed|s)?|touchdown|raketenlandung|landung|gelandet)\b|回收|着陸|回収|着陆|降落/iu
// “Launch caught on camera” describes filming, not a booster capture.
const boosterCatch =
  /\b(?:(?:catch(?:es)?|caught|capture[sd]?) (?:its |the |a )?(?:super heavy |rocket |starship |falcon 9 )?(?:boosters?|first stage|rocket)|(?:booster|rocket|starship) (?:catch|capture|caught by (?:the )?(?:tower|chopsticks|arms))|chopsticks? catch)\b|(?:夹臂|发射塔)捕获|捕获(?:了)?(?:火箭|助推器)/iu
const launch =
  /\b(?:launch(?:es|ed|ing)?|lift[ -]?off|lifts? off|blast(?:s|ed)? off|raketenstart|startet|gestartet)\b|升空|发射|發射|打ち上げ/iu
const motorsport =
  /\b(?:f1|formula (?:1|one)|nascar|motorsports?|racing|rally cars?|rennwagen)\b|赛车|越野车|レースカー|カーレース/iu
const carAction =
  /\b(?:car stunts?|stunt cars?|car jumps?|auto stunt|(?:cars?|auto|vehicle|truck|f1|rally|wheel|racecar|street|professional|stunt)[ -]+drift(?:s|ing)?|drift cars?|drifting (?:cars?|on (?:a |the )?(?:track|circuit)))\b|特技车|汽车特技|飞车|飛車|赛车漂移|汽车漂移|车辆漂移|漂移过弯|甩尾|ドリフト走行|カー\s*スタント/iu
const dive =
  /\b(?:bung(?:ee|y)[\s-]*jump(?:s|ing)?|skydiving|(?:skydiving|skydive|pov|parachute) free ?fall)\b|^(?:bung(?:ee|y)|free ?fall)$|バンジー|スカイダイビング|蹦极|蹦極|高空跳伞|高空俯冲|自由落体/iu
const splash =
  /\b(?:water splash|ice splash|splashing water|splash reveal)\b|水花|浪花|冰浪|海浪|水滴定格|水珠飞溅|水しぶき/iu
const watersport =
  /\b(?:surfing|surfers?|surf|surfen|wave pool|swimming|watersports?)\b|冲浪|水上运动|サーフィン/iu
const outdoor =
  /\b(?:camping|campsite|campfire|backpacking|hiking|hikers?|trekking|wandern|zeltplatz)\b|徒步|露营|露營|营灯|帐篷|野营|キャンプ|ハイキング/iu

function eligibleTitle(value) {
  const title = oneLine(value).normalize('NFKC')
  if (
    !title ||
    title.length > 320 ||
    title.match(sensitive) ||
    notVisual.test(title) ||
    conflict.test(title) ||
    offTopic.test(title)
  )
    return ''
  return title
}

const production = {
  rocket: '让虚构助推器减速，沿垂直轨迹切到商品落台。标明创意合成，避免暗示合作。',
  drift: '用三维车轮掠过镜头，让商品从轮廓中转出。车辆和场景均用自有素材合成。',
  dive: '用动画模拟俯冲与回弹，在运动方向改变时让商品入画。',
  splash: '用合成浪花做遮挡，切到商品微距。水花只作背景，避免暗示防水。',
  camp: '让自制的户外暖光扫过镜头，切到商品实拍特写。',
}

function sceneFor(title) {
  function match(interest, scene, category, suggestion = production[scene]) {
    return { interest, scene, category, idea: '虚构分镜建议 · ' + suggestion }
  }

  if (space.test(title)) {
    if (uncertainFlight.test(title)) return null
    const craft = vehicle.test(title)
    if (craft && captureSystem.test(title))
      return match(
        'space',
        'rocket',
        '助推器捕获技术',
        '借鉴夹臂合拢的动作，用两束光框住商品。明确为合成，不宣称成功回收。',
      )
    if (craft && (recovery.test(title) || boosterCatch.test(title)))
      return match('space', 'rocket', '火箭回收')
    if (
      launch.test(title) &&
      (craft ||
        /\b(?:satellites?|crew|orbit|spacecraft)\b|卫星|太空|^(?:spacex|blue origin) launch$/iu.test(title))
    )
      return match(
        'space',
        'rocket',
        '航天发射',
        '沿升空轨迹拉高镜头，反向切到商品落台。标明创意合成，不推断回收结果。',
      )
    return null
  }
  if (carAction.test(title))
    return match('car', 'drift', /drift|漂移|ドリフト|甩尾/iu.test(title) ? '车辆漂移' : '赛车特技')
  if (motorsport.test(title)) return null
  if (dive.test(title)) return match('sport', 'dive', '高空运动')
  if (splash.test(title)) return match('sport', 'splash', '水花定格')
  if (watersport.test(title)) return match('sport', 'splash', '水上运动')
  if (outdoor.test(title)) return match('outdoor', 'camp', '户外探索')
  return null
}

export function classify(value) {
  const title = eligibleTitle(value)
  return title ? sceneFor(title) : null
}

const visualByScene = {
  dive: '蹦极回弹',
  drift: '飞车跃出',
  splash: '浪花揭幕',
  camp: '背包视角',
}
const actionByScene = { dive, drift: carAction, splash, camp: outdoor }
const emptyVisual = () => ({ visual: '', idea: '', products: [], matched: [] })

export function suggestVisual(value) {
  const title = eligibleTitle(value)
  if (!title) return emptyVisual()
  const scene = sceneFor(title)
  if (scene?.scene === 'rocket') {
    const evidence =
      title.match(captureSystem) || title.match(recovery) || title.match(boosterCatch) || title.match(launch)
    return { visual: scene.category, idea: scene.idea, products: [], matched: evidence ? [evidence[0]] : [] }
  }
  if (!scene && (space.test(title) || motorsport.test(title))) return emptyVisual()
  // The radar also supports editorial shot ideas (unboxing, a match cut…).
  // Never let its older broad keyword rules bypass the action requirement.
  for (const rule of rules) {
    if (scene && rule.visual !== visualByScene[scene.scene]) continue
    if (!scene && ['蹦极回弹', '飞车跃出'].includes(rule.visual)) continue
    const matched =
      title.match(rule.test) ||
      (scene && title.match(scene.category === '水上运动' ? watersport : actionByScene[scene.scene]))
    if (matched)
      return {
        visual: rule.visual,
        idea: rule.idea,
        products: [...rule.products],
        matched: [...new Set(matched)].slice(0, 4),
      }
  }
  return emptyVisual()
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
    const title = oneLine(video ? row?.title : row?.displayName)
    if (!title || title.length > 320 || !matches(title, source.search_term)) continue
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
