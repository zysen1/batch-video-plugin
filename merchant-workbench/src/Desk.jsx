import { useState, useRef, useEffect, useMemo } from 'react'
import { createRoot } from 'react-dom/client'
import {
  Sparkles,
  ArrowRight,
  ArrowUpRight,
  CircleHelp,
  Globe2,
  ChevronDown,
  ChevronRight,
  ChevronLeft,
  Link2,
  Play,
  Pause,
  CalendarDays,
  Clapperboard,
  Box,
  ChartNoAxesCombined,
  Flame,
  Store,
  Film,
  X,
  Plus,
  Check,
  FolderOpen,
  MessageSquareText,
  FolderClock,
  RefreshCw,
  Send,
  Copy,
  Search,
  CalendarPlus,
  WandSparkles,
  Megaphone,
  FileText,
  Images,
  Image as Picture,
} from 'lucide-react'
import Reach from './Reach.jsx'
import ReviseForm from './ReviseForm.jsx'
import { connectHost } from './doubao.js'
import { flows, buildTask } from './deskFlows.js'
import { readImage } from './domain.js'

const media = __DESK_MEDIA__
if (window.parent !== window) document.documentElement.classList.add('inDoubao')
// The desktop can mount the iframe before the host listener is ready.
// Only repeat initialization. Business actions always require a user click.
const host = connectHost().catch(async () => {
  console.warn('工作台首次连接未完成，正在重新连接')
  return connectHost().catch(() => {
    console.error('工作台连接失败，请重新打开')
    return null
  })
})
const markets = {
  US: ['美国', 'America/New_York'],
  GB: ['英国', 'Europe/London'],
  DE: ['德国', 'Europe/Berlin'],
  JP: ['日本', 'Asia/Tokyo'],
}
const channels = ['双平台', 'TikTok', 'YouTube Shorts']
const tools = {
  film: [Clapperboard, '#137361', '#e0f4ec'],
  trend: [Flame, '#e06636', '#fff0e8'],
  model: [Box, '#4d71ce', '#e7f0ff'],
  social: [MessageSquareText, '#7c58c8', '#f1ebff'],
  store: [Store, '#178469', '#ddf4ed'],
  ads: [Megaphone, '#c6567f', '#ffe9ef'],
  plan: [CalendarDays, '#327faf', '#e5f4fb'],
  review: [ChartNoAxesCombined, '#af7624', '#fff2d5'],
}
const flowBy = (id) => flows.find((x) => x.id === id)
const routes = [
  ['home', '创作台'],
  ['ideas', '灵感库'],
  ['week', '运营日历'],
  ['files', '我的项目'],
]
const stories = [
  {
    id: 'dive',
    title: '高空俯冲',
    tag: '户外运动',
    focus: '从峡谷蹦极的下坠感，切到悬停的商品。',
    phrase: '俯冲到最低点时切换至商品特写，再用转台展示完整外观。',
    steps: ['从崖边跳下，视线落向峡谷', '落到最低点，切到悬停的商品', '正面定格，露出商品名和颜色'],
  },
  {
    id: 'drift',
    title: '飞车破空',
    tag: '数码配件',
    focus: '用越野飞车掠过的瞬间遮挡转场。',
    phrase: '飞车从画面左侧掠过，借车身遮挡切到商品轮廓，再定格细节。',
    steps: ['飞车腾空，扬起一片尘土', '借车身遮挡切到商品特写', '车身离场，留下商品正面'],
  },
  {
    id: 'splash',
    title: '冰浪瞬间',
    tag: '饮品个护',
    focus: '让水花成为场景和产品之间的转场。',
    phrase: '冰块与水花占满画面时切到商品主图，用同色背景连接前后镜头。',
    steps: ['从冰块和水珠的近景开始', '水花展开时切到商品主体', '用浅色商品图收尾，保留品牌名'],
  },
  {
    id: 'camp',
    title: '山野入夜',
    tag: '户外运动',
    focus: '在傍晚的营地展示出行装备。',
    phrase: '用暮色营地和暖色灯光开场，接实拍用品细节，再回到同款全貌。',
    steps: ['暮色下点亮帐篷', '实拍细节展现材质', '商品定格，邀请观众分享清单'],
  },
  {
    id: 'rocket',
    title: '精准着陆',
    tag: '数码配件',
    focus: '将火箭垂直降落的节奏用在新品亮相。',
    phrase: '借助原创火箭着陆场景，烟尘散去时让商品定格。避免暗示真实事件或品牌关联。',
    steps: ['回收舱落向平台', '烟雾散去，侧面露出商品', '等镜头稳定再展示细节'],
  },
  {
    id: 'cover',
    title: '湖畔晨光',
    tag: '生活方式',
    focus: '用晨光色调从实拍全景推向商品细节。',
    phrase: '用本次商品实拍与柔和晨光开场，再拉近材质细节。',
    steps: ['暖光下展示实拍', '柔光衬托商品轮廓', '露出品名与可核对的规格'],
  },
]
const cadence = [
  ['双平台', '确认商品与素材', '核对款色、实拍授权和商品页库存。', 'model', '整理素材'],
  ['TikTok', '发布第一条短片', '用一个场景问题开场，在首评询问买家最关心的细节。', 'social', '写配文'],
  [
    'YouTube Shorts',
    '准备 Shorts 标题',
    '用具体使用场景命名，检查缩略图、简介和频道主页。',
    'social',
    '写标题',
  ],
  [
    'TikTok',
    '查看 48 小时表现',
    '对照上条同长度短片的平均观看秒数，记录买家的实际问题。',
    'review',
    '做复盘',
  ],
  [
    'YouTube Shorts',
    '比较观看与订阅',
    '核对继续观看比例和新增订阅。只记录来源可核对的订单。',
    'review',
    '做复盘',
  ],
  ['双平台', '从评论找新选题', '把买家反复提问的规格或使用场景做成下一条分镜。', 'trend', '找选题'],
  ['双平台', '决定下周的开场', '对比两个平台的表现，每次只改一个变量。', 'ads', '试新开场'],
]
const editTemplates = ['改 TikTok 开场', '改 YouTube 收尾', '接着排七天']
const openers = [{ id: '', title: '自动', phrase: '' }, ...stories]
function OpenerPicker({ selected, update }) {
  return (
    <div role="group" aria-label="选择短片开场" className="openerPicker">
      <div>
        短片开场 <span>{selected ? '按所选场景转入商品' : '按商品素材自动剪辑'}</span>
      </div>
      <div className="openerRail">
        {openers.map((o) => (
          <button
            key={o.id}
            type="button"
            aria-label={'开场选用' + o.title}
            aria-pressed={(selected || '') === o.id}
            onClick={() => update(o)}
          >
            <span>{o.id ? <img src={media[o.id]} alt="" /> : <Sparkles size={18} />}</span>
            {o.title}
          </button>
        ))}
      </div>
    </div>
  )
}
const types = {
  image: '图片',
  video: '视频',
  document: '文档',
  file: '文件',
  link: '链接',
}
const iso = (d) => d.toISOString().slice(0, 10)
function today(m) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en', {
      timeZone: markets[m][1],
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
      .formatToParts(new Date())
      .map((p) => [p.type, p.value]),
  )
  return [parts.year, parts.month, parts.day].join('-')
}
function plus(d, n) {
  const t = new Date(d + 'T12:00:00Z')
  t.setUTCDate(t.getUTCDate() + n)
  return iso(t)
}
function shortDate(d) {
  return d.slice(5).replace('-', '/')
}
function when(at) {
  if (!at) return ''
  const d = new Date(typeof at === 'number' && at < 1e11 ? at * 1000 : at)
  return isNaN(+d) ? '' : d.toLocaleDateString('zh-CN', { month: 'short', day: 'numeric' })
}
function Brand() {
  return (
    <svg width="32" height="32" viewBox="0 0 36 36" fill="none" aria-hidden="true">
      <path d="M3 9.5 29.5 2c2.1-.5 3.6 1 3.1 3.1l-7.3 26.1a2.1 2.1 0 0 1-3.7.8L14 22Z" fill="#118670" />
      <path d="M3 9.5 30.4 2a1.8 1.8 0 0 1 1.3.3L10.4 18.7 2.2 13A2 2 0 0 1 3 9.5Z" fill="#27c9a0" />
      <path d="m10.4 18.7 21.4-16.4L14 22l-2.1 8.8c-.4 1-1.6.9-1.6-.1Z" fill="#07473e" />
      <path d="M11.8 31 14 22l3.5 4.5Z" fill="#1fac8d" />
    </svg>
  )
}
function Platforms() {
  return (
    <div className="platforms">
      <svg width="19" height="21" viewBox="0 0 24 24" fill="currentColor">
        <path d="M14 2h3c.3 2.7 1.8 4.4 5 4.8v3.6c-2-.2-3.5-.7-5-1.8v7.1A6.6 6.6 0 1 1 9.4 9v3.7a3 3 0 1 0 3.9 3V2z" />
      </svg>
      TikTok
      <i />
      <svg width="23" height="19" viewBox="0 0 26 20">
        <rect x="1" y="2" width="24" height="16" rx="5" fill="#ff313b" />
        <path d="m11 6 6.4 4-6.4 4Z" fill="white" />
      </svg>
      YouTube Shorts
    </div>
  )
}
function Badge({ id }) {
  const [Icon, c, bg] = tools[id]
  return (
    <span className="badge" style={{ color: c, background: bg }}>
      <Icon size={21} />
    </span>
  )
}
function More({ children, onClick }) {
  return (
    <button type="button" className="more" onClick={onClick}>
      {children}
      <ChevronRight size={15} />
    </button>
  )
}
function Dialog({ title, close, children, wide = false }) {
  const ref = useRef()
  useEffect(() => {
    const box = ref.current
    box.showModal()
    return () => box.close()
  }, [])
  return (
    <dialog
      className={wide ? 'wide' : ''}
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault()
        close()
      }}
      onClick={(e) => {
        if (e.target === ref.current) close()
      }}
    >
      <div className="dialogBody">
        <div className="dialogTitle">
          <h2>{title}</h2>
          <button className="icon" aria-label="关闭" onClick={close}>
            <X size={19} />
          </button>
        </div>
        {children}
      </div>
    </dialog>
  )
}
function Select({ val, update, options, label }) {
  return (
    <div className="select">
      <select aria-label={label} value={val} onChange={(e) => update(e.target.value)}>
        {options.map((o) =>
          typeof o === 'string' ? (
            <option value={o} key={o}>
              {o}
            </option>
          ) : (
            <option key={o[0]} value={o[0]}>
              {o[1]}
            </option>
          ),
        )}
      </select>
      <ChevronDown size={15} />
    </div>
  )
}
// The desktop sandbox can refuse MP4 playback despite supporting inline images.
// Keep the normal player whenever possible, and switch only for this preview.
function SamplePlayer() {
  const player = useRef(null)
  const [fallback, setFallback] = useState(false)
  useEffect(() => {
    if (fallback) return
    const id = setTimeout(() => {
      if (player.current && player.current.readyState < 2) setFallback(true)
    }, 2500)
    return () => clearTimeout(id)
  }, [fallback])
  if (fallback) return <SampleFrames />
  return (
    <video
      ref={player}
      aria-label="水壶样片"
      muted
      playsInline
      autoPlay
      loop
      controls
      src={media.sample}
      onError={() => setFallback(true)}
    />
  )
}

// 48 frames from the same six-second cut, tiled in 6 columns at 8 fps.
function SampleFrames() {
  const [playing, setPlaying] = useState(() => !window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [frame, setFrame] = useState(0)
  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => setFrame((i) => (i + 1) % 48), 125)
    return () => clearInterval(id)
  }, [playing])
  return (
    <div className="sampleFrames" role="group" aria-label="水壶样片逐帧预览">
      <div className="sampleFrame">
        <div>
          <img
            src={media.sampleFrames}
            draggable={false}
            alt="水壶样片"
            style={{ left: -(frame % 6) * 100 + '%', top: -Math.floor(frame / 6) * 100 + '%' }}
          />
        </div>
      </div>
      <div className="sampleControls">
        <button aria-label={playing ? '暂停样片' : '播放样片'} onClick={() => setPlaying(!playing)}>
          {playing ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
        </button>
        <input
          type="range"
          aria-label="样片进度"
          min="0"
          max="47"
          step="1"
          value={frame}
          aria-valuetext={'第 ' + (frame + 1) + ' 帧，共 48 帧'}
          onChange={(event) => {
            setPlaying(false)
            setFrame(event.target.valueAsNumber)
          }}
        />
        <span>0:0{Math.floor(frame / 8)} / 0:06</span>
      </div>
    </div>
  )
}

function Cut({ story, choose }) {
  const [at, seek] = useState(0),
    [playing, run] = useState(true)
  useEffect(() => {
    if (!playing) return
    const id = setInterval(() => seek((i) => (i + 1) % 3), 2000)
    return () => clearInterval(id)
  }, [playing])
  return (
    <div className="storyDialog">
      <div className={'stage cut' + at}>
        <img src={media[story.id]} alt={story.title} />
        {at > 0 && <img className="pack" src={media[at === 1 ? 'angle' : 'hero']} alt="示例商品" />}
        <div className="stageHead">
          <span>分镜示意</span>
          <span>0{at + 1} / 03</span>
        </div>
        <button onClick={() => run((v) => !v)} aria-label={playing ? '暂停示意' : '播放示意'}>
          {playing ? <Pause size={15} /> : <Play size={15} />}
        </button>
      </div>
      <div>
        <h3>{story.focus}</h3>
        {story.steps.map((s, i) => (
          <button
            key={s}
            className={'step ' + (i === at ? 'selected' : '')}
            onClick={() => {
              seek(i)
              run(false)
            }}
          >
            <span>0{i * 2}s</span>
            {s}
          </button>
        ))}
        <p className="muted">
          {story.id === 'cover'
            ? '示意使用水壶。成片为你的商品实拍加暖色柔光。'
            : '成片使用场景插画转场，接入你的商品图或三维示意。画面里的水壶仅供预览。'}
        </p>
        <button className="solid full" onClick={choose}>
          <WandSparkles size={17} />
          用这个创意
        </button>
      </div>
    </div>
  )
}
function SceneCard({ item, onClick }) {
  return (
    <button className="scene" onClick={onClick} aria-label={'预览' + item.title}>
      <img src={media[item.id]} alt="" />
      <span className="sceneShade" />
      <span className="play">
        <Play fill="currentColor" size={12} />
      </span>
      <span className="sceneLabel">
        <strong>{item.title}</strong>
        <small>
          {item.tag}
          <span> · </span>3 个分镜
        </small>
      </span>
    </button>
  )
}
function DayPicker({ base, index, set }) {
  const now = Date.parse(base + 'T00:00:00Z')
  return (
    <div className="days">
      {cadence.map((t, i) => {
        const d = new Date(now + i * 86400000)
        return (
          <button key={i} aria-label={iso(d) + ' ' + t[1]} aria-pressed={i === index} onClick={() => set(i)}>
            <small>{'日一二三四五六'[d.getUTCDay()]}</small>
            <b>{d.getUTCDate()}</b>
          </button>
        )
      })}
    </div>
  )
}
function getSaved() {
  try {
    return window.parent === window ? JSON.parse(localStorage.getItem('desk46') || '{}') : {}
  } catch {
    return {}
  }
}
function mergeHistory(page, previous) {
  if (!page) return null
  // Keep one row per item across overlapping pages. Stop on a repeated cursor.
  const rows = new Map((previous?.items || []).map((item) => [item.id, item]))
  for (const item of page.items) {
    const prior = rows.get(item.id)
    if (!prior || (item.at || 0) > (prior.at || 0)) rows.set(item.id, item)
  }
  const seen = new Set(previous?.seen)
  if (previous?.nextCursor) seen.add(previous.nextCursor)
  return {
    items: [...rows.values()].sort((a, b) => (b.at || 0) - (a.at || 0)),
    nextCursor: seen.has(page.nextCursor) ? undefined : page.nextCursor,
    seen,
  }
}
function App() {
  const saved = useMemo(getSaved, [])
  const [tab,setTab] = useState('campaign')
  const [brief,changeBrief] = useState({method:'auto',platform:'跨平台',days:30,amount:10,audience:'',sites:'',brand:'',pitch:''})
  const [page, show] = useState('reach'),
    [popup, modal] = useState(''),
    [story, setStory] = useState(''),
    [filter, pick] = useState('全部')
  const [api, connect] = useState(null),
    [projectPage, loadProjects] = useState(null),
    [mediaPage, loadFiles] = useState(null),
    [updating, busy] = useState(false)
  const [group, selectGroup] = useState('商品会话'),
    [query, search] = useState(''),
    [toast, notify] = useState('')
  const [product, write] = useState(''),
    [market, region] = useState(Object.hasOwn(markets, saved?.market) ? saved.market : 'US')
  const [channel, route] = useState('双平台'),
    [options, change] = useState({}),
    [photo, image] = useState(null)
  const [waiting, setWaiting] = useState(false),
    [msg, alert] = useState(''),
    [copyBox, manual] = useState(''),
    [prepared, preview] = useState('')
  const [start, schedule] = useState(''),
    [day, focus] = useState(0),
    [dayTask, setDayTask] = useState(null)
  const [date, shift] = useState(() => today(market))
  const [currentJob, job] = useState(0),
    [chosenRow, selectRow] = useState(null),
    [log, record] = useState([])
  const input = useRef(null),
    firstEntry = useRef(false),
    photoRequest = useRef(0),
    pid = useRef(0),
    lock = useRef(false),
    toastTimeout = useRef()
  const currentMarket = useRef(market)
  currentMarket.current = market
  const days = start || date
  const current = cadence[day]
  const flow = flowBy(popup)
  const projects = projectPage?.items
  const activeHistory = group === '商品会话' ? projectPage : mediaPage
  const hosted = window.parent !== window
  const message = api?.capabilities?.message
  const ready = message && (!Object.keys(message).length || message.text) ? message : null
  const supportsPics = !hosted || ready?.image
  const changeMarket = (m) => {
    region(m)
    shift(today(m))
    schedule('')
    focus(0)
    try {
      if (!hosted) localStorage.setItem('desk46', JSON.stringify({ market: m }))
    } catch {}
  }
  function say(s) {
    clearTimeout(toastTimeout.current)
    notify(s)
    toastTimeout.current = setTimeout(() => notify(''), 3600)
  }
  async function refresh(h = api) {
    const id = ++pid.current
    busy(true)
    try {
      h = h || (await connectHost())
      if (h) connect(h)
      if (!h) return
      await Promise.all(
        [
          ['recent', loadProjects],
          ['artifacts', loadFiles],
        ].map(async ([key, load]) => {
          try {
            const result = await h.historyPage(key)
            if (pid.current === id) load(mergeHistory(result))
          } catch {
            // A failed refresh must not discard an earlier page or its cursor.
            if (pid.current === id) load((previous) => ({ ...previous, failed: true }))
          }
        }),
      )
    } catch {
      say('暂时连不上豆包，可以从左侧历史会话继续。')
    } finally {
      if (pid.current === id) busy(false)
    }
  }
  async function moreHistory() {
    if (updating || !api || !activeHistory?.nextCursor) return
    const id = ++pid.current
    const isProject = group === '商品会话'
    busy(true)
    try {
      const next = await api.historyPage(isProject ? 'recent' : 'artifacts', activeHistory.nextCursor)
      if (pid.current !== id) return
      if (!next) throw Error('列表不可用')
      const load = isProject ? loadProjects : loadFiles
      load(mergeHistory(next, activeHistory))
    } catch {
      if (pid.current === id) say('暂时未读到更早的记录，请重试。')
    } finally {
      if (pid.current === id) busy(false)
    }
  }
  useEffect(() => {
    let off,
      closed = false
    host.then(async (h) => {
      if (!h || closed) return
      connect(h)
      refresh(h)
      const fn = await h
        .watch(() => {
          shift(today(currentMarket.current))
          refresh(h)
        })
        .catch(() => null)
      if (closed) fn?.()
      else off = fn
    })
    return () => {
      closed = true
      off?.()
      clearTimeout(toastTimeout.current)
    }
  }, [])
  useEffect(() => {
    const tick = () => shift(today(market))
    const id = setInterval(tick, 60000)
    window.addEventListener('focus', tick)
    return () => {
      clearInterval(id)
      window.removeEventListener('focus', tick)
    }
  }, [market])
  function close() {
    if (lock.current) return
    photoRequest.current++
    modal('')
    setDayTask(null)
    alert('')
    manual('')
    preview('')
  }
  function go(next) {
    close()
    notify('')
    show(next)
    window.scrollTo({ top: 0, behavior: 'instant' })
    if (next === 'files' && api) refresh(api)
  }
  function launch(id, extra = {}, priority = '双平台') {
    close()
    route(priority)
    if (Object.keys(extra).length) change((old) => ({ ...old, [id]: { ...old[id], ...extra } }))
    modal(id)
  }
  function invalidatePreview() {
    alert('')
    manual('')
    preview('')
  }
  function updateProduct(value, enteringBlank = false) {
    if (value.trim() !== product.trim()) {
      if(product.trim() && !enteringBlank) changeBrief(prev=>({...prev,pitch:'',brand:'',sites:'',audience:'',listOpen:false,includeLeads:false}))
      photoRequest.current++
      // A first link can accompany a picture deliberately added in this form.
      // Hidden drafts and pictures from a different product must never follow it.
      const enteringFirstProduct =
        flow &&
        firstEntry.current &&
        !!value.trim() &&
        (!product.trim() || (value.startsWith(product) && value.length === product.length + 1))
      if (!enteringFirstProduct || popup !== 'film') image(null)
      change((old) => {
        if (!flow) return {}
        const draft = old[popup] || {}
        if (enteringFirstProduct) return { [popup]: draft }
        const keep = {}
        for (const field of flow.fields) {
          if (field.options || field.key === 'start') keep[field.key] = draft[field.key]
        }
        if (popup === 'film' && draft.style) {
          keep.style = draft.style
          keep.scene = stories.find((s) => s.id === draft.style)?.phrase
        }
        return { [popup]: keep }
      })
    }
    write(value)
    invalidatePreview()
  }
  function choose(s) {
    alert('')
    setStory(s)
    modal('story')
  }
  function writeOpt(key, value) {
    manual('')
    change((old) => ({ ...old, [popup]: { ...old[popup], [key]: value } }))
    alert('')
    preview('')
  }
  async function copy(t) {
    try {
      await navigator.clipboard.writeText(t)
      say('已复制，回到豆包会话粘贴即可')
      return true
    } catch {
      const el = document.createElement('textarea')
      el.value = t
      el.style.position = 'fixed'
      el.style.opacity = '0'
      el.readOnly = true
      ;(document.querySelector('dialog[open]') || document.body).appendChild(el)
      el.select()
      let ok = false
      try {
        ok = document.execCommand('copy')
      } catch {}
      el.remove()
      if (ok) {
        say('已复制到剪贴板')
        return true
      } else {
        manual(t)
        if (!popup) modal('manual')
        return false
      }
    }
  }
  function startEdit(index, row = null) {
    selectRow(row)
    job(index)
    modal('repeat')
  }
  function applyOpener(o) {
    const old = options.film || {}
    const keep = old.scene && !stories.some((s) => s.phrase === old.scene)
    change({
      ...options,
      film: { ...old, style: o.id, scene: keep ? old.scene : o.phrase },
    })
    alert('')
    preview('')
    manual('')
  }
  async function enter(item) {
    if (item.open) {
      try {
        await item.open()
        return
      } catch {
        // The host can withdraw navigation support while this page is open.
      }
    }
    // A receipt identifies the submitted product, not the resulting chat title.
    if (item.kind) return say('未能打开会话，请从豆包左侧「最近」进入。')
    const title = item.type ? projects?.find((p) => p.id === item.conversationId)?.title : item.title
    say(
      title ? '请在豆包左侧「最近」查找“' + title.slice(0, 35) + '”' : '请在豆包左侧「最近」打开原商品会话。',
    )
  }
  function phrase(id) {
    const task = buildTask(id, { product, market, channel, hasPhoto: !!photo, ...options[id] })
    return dayTask
      ? `运营日历 · 当地 ${dayTask.date} · ${dayTask.action}。${dayTask.detail}只做准备，不实际发布。\n${task}`
      : task
  }
  function check() {
    try {
      const task = phrase(popup)
      preview(task)
      alert('')
      return task
    } catch (e) {
      alert(e.message)
      preview('')
      return ''
    }
  }
  async function direct(text, kind) {
    if(lock.current||!api)return
    lock.current=true
    setWaiting(true)
    try {
      const reply=await api.send(text)
      const item={kind,title:product.trim(),market,at:Date.now(),open:reply.open}
      record(old=>[item,...old].slice(0,8))
      say('任务已交给豆包，进度和文件请在对话中查看。')
    } finally {lock.current=false;setWaiting(false)}
  }
  async function submit() {
    if (lock.current) return
    const task = check()
    if (!task || !ready) return
    setWaiting(true)
    lock.current = true
    try {
      const reply = await api.send(task, popup === 'film' ? photo?.url : null)
      const name = product.trim() || (popup === 'film' && photo?.name) || '本次商品'
      record((old) =>
        [
          {
            title: name,
            kind: flow.title,
            open: reply.open,
            market,
            at: Date.now(),
          },
          ...old,
        ].slice(0, 8),
      )
      lock.current = false
      close()
      say('任务已交给豆包，进度和文件请在对话中查看。')
    } catch (e) {
      alert(e.message)
    } finally {
      lock.current = false
      setWaiting(false)
    }
  }
  function startFilm() {
    if (!product.trim() && !photo) {
      input.current?.focus()
      alert('请粘贴商品详情页链接。')
      return
    }
    launch('film', {}, '双平台')
  }
  async function addImage(f) {
    if (!f) return
    const request = ++photoRequest.current
    try {
      const url = await readImage(f)
      if (request !== photoRequest.current) return
      image({ url, name: f.name })
      if (popup === 'film') invalidatePreview()
      else launch('film')
    } catch (e) {
      if (request === photoRequest.current) say(e.message)
    }
  }
  function applyDay(i) {
    const [c, action, detail, id] = cadence[i]
    launch(id, id === 'model' ? { output: '商品素材库' } : id === 'social' ? { format: '短视频配文' } : {}, c)
    setDayTask({ date: plus(days, i), action, detail })
  }
  function nextWeek(n) {
    const d = plus(days, n * 7)
    if (d.length === 10 && d >= '1900-01-01' && d <= '2099-12-25') {
      schedule(d)
      focus(0)
    }
  }
  const regionSelect = (
    <Select
      val={market}
      update={changeMarket}
      options={Object.keys(markets).map((m) => [m, markets[m][0] + '市场'])}
      label="目标市场"
    />
  )
  const uploader = (
    <label
      className="icon upload"
      tabIndex="0"
      role="button"
      aria-label="添加商品图"
      title="添加 JPG、PNG 或 WebP 商品图"
      onKeyDown={(e) => {
        if (e.key === ' ' || e.key === 'Enter') {
          e.preventDefault()
          e.currentTarget.firstChild.click()
        }
      }}
    >
      <input
        type="file"
        hidden
        accept="image/jpeg,image/png,image/webp"
        onChange={(e) => {
          addImage(e.target.files[0])
          e.target.value = ''
        }}
      />
      <Picture size={19} />
    </label>
  )
  const taskError = msg ? (
    <div role="alert" className="error">
      {msg}
    </div>
  ) : null
  const fileList = activeHistory?.items
  const listName = group === '商品会话' ? '会话列表' : '素材列表'
  const historyNotice =
    !hosted || fileList?.length
      ? ''
      : updating
        ? '正在读取' + listName
        : !api
          ? '暂未连上豆包'
          : activeHistory?.failed
            ? listName + '读取失败'
            : !activeHistory
              ? '当前豆包未提供' + listName
              : ''
  const matches = (fileList || []).filter((x) => x.title.toLowerCase().includes(query.trim().toLowerCase()))
  const taskItem = (row, k) => (
    <div className="projectLine" key={row.id || k}>
      <button className="recentRow" onClick={() => enter(row)}>
        <span className="stamp">
          {row.type === 'video' ? (
            <Film />
          ) : row.type === 'image' ? (
            <Picture />
          ) : row.type ? (
            <FileText />
          ) : (
            <FolderOpen />
          )}
        </span>
        <span className="recentLabel">
          <strong>{row.title}</strong>
          <small>
            {types[row.type] || '豆包会话'}
            {row.busy ? ' · 进行中' : ''}
            {row.at ? ' · ' + when(row.at) : ''}
          </small>
        </span>
        <span className="recentEnd">
          {row.open ? (row.type ? '回到原会话' : '继续') : '查找会话'}
          {row.open ? <ArrowUpRight size={16} /> : <Search size={16} />}
        </span>
      </button>
      {(!row.type || row.type === 'video') && (
        <button
          className="rowEdit"
          aria-label={'改片与排期 ' + row.title}
          onClick={() => startEdit(/YouTube/i.test(row.title) ? 1 : 0, row)}
        >
          <Clapperboard size={15} />
          <span>改片与排期</span>
        </button>
      )}
    </div>
  )

  const cardStart = (
    <div className="weekKey">
      <button className="icon" onClick={() => nextWeek(-1)} aria-label="上一周">
        <ChevronLeft size={16} />
      </button>
      <b>
        {shortDate(days)} – {shortDate(plus(days, 6))}
      </b>
      <button className="icon" onClick={() => nextWeek(1)} aria-label="下一周">
        <ChevronRight size={16} />
      </button>
    </div>
  )
  return (
    <>
      {page==='reach'?<Reach brand={<Brand/>} tab={tab} setTab={setTab} go={go} market={market} setMarket={changeMarket} product={product} setProduct={updateProduct} submit={direct} ready={ready} waiting={waiting} sampleOpen={()=>modal('sample')} hosted={hosted} api={api} Dialog={Dialog} say={say} draft={brief} change={changeBrief}>
        {log[0]&&<div className="latestBrief"><span>最近提交</span><b>{log[0].kind}</b><small>{log[0].title}</small><button className="more" onClick={()=>log[0].open?enter(log[0]):go('files')}>{log[0].open?'打开原会话':'我的项目'}<ArrowUpRight size={14}/></button></div>}
      </Reach>:<>
      <header>
        <div className="wrap bar">
          <button className="brand" onClick={() => go('reach')} aria-label="返回营销首页">
            <ChevronLeft size={18}/>
            营销首页
          </button>
          <nav>
            {routes.map(([key, label]) => (
              <button key={key} onClick={() => go(key)} aria-current={page === key ? 'page' : undefined}>
                {label}
              </button>
            ))}
          </nav>
          <div className="region">
            <Globe2 size={17} />
            {regionSelect}
          </div>
          <button className="icon help" onClick={() => modal('help')} aria-label="上手指南">
            <CircleHelp size={19} />
          </button>
        </div>
      </header>
      <main className="wrap">
        {page === 'home' && (
          <>
            <section className="hero">
              <img alt="" className="cover" src={media.cover} />
              <div className="heroInner">
                <Platforms />
                <h1>一条链接，生成两版短片</h1>
                <form
                  className="linkBar"
                  onSubmit={(e) => {
                    e.preventDefault()
                    startFilm()
                  }}
                >
                  <Link2 size={19} />
                  <input
                    type="text"
                    placeholder="粘贴商品详情页链接"
                    aria-label="商品链接"
                    ref={input}
                    value={product}
                    onChange={(e) => updateProduct(e.target.value)}
                  />
                  {product && (
                    <button
                      type="button"
                      className="icon"
                      aria-label="清空商品链接"
                      onClick={() => {
                        updateProduct('')
                        input.current.focus()
                      }}
                    >
                      <X size={16} />
                    </button>
                  )}
                  {supportsPics && uploader}
                  <button className="create" type="submit">
                    <Sparkles size={17} />
                    开始制作
                  </button>
                </form>
                {!popup && msg ? (
                  taskError
                ) : (
                  <div className="how">
                    {['采集素材', '匹配热点', '3D 建模', '自动剪辑'].map((t, i) => (
                      <span key={t}>
                        {i > 0 && <ChevronRight size={13} />}
                        {t}
                      </span>
                    ))}
                  </div>
                )}
              </div>
              <button className="viewSample" onClick={() => modal('sample')}>
                <Play size={12} fill="currentColor" />
                看样片<span>0:06</span>
              </button>
            </section>
            <section className="quick" aria-label="常用工具">
              {['trend', 'model', 'social', 'store', 'ads', 'plan', 'review'].map((k) => (
                <button key={k} onClick={() => launch(k)} title={flowBy(k).desc}>
                  <Badge id={k} />
                  {flowBy(k).title}
                </button>
              ))}
              <button
                className="smallFiles"
                onClick={() => {
                  selectGroup('素材与成片')
                  go('files')
                }}
              >
                <span className="stamp">
                  <Images size={18} />
                </span>
                素材与成片
              </button>
            </section>
            <div className="split">
              <section className="inspo">
                <div className="head">
                  <h2>短片灵感</h2>
                  <More onClick={() => go('ideas')}>全部灵感</More>
                </div>
                <div className="gallery">
                  {stories.slice(0, 3).map((s) => (
                    <SceneCard key={s.id} item={s} onClick={() => choose(s)} />
                  ))}
                </div>
              </section>
              <section className="today">
                <div className="head">
                  <h2>运营日历</h2>
                  {cardStart}
                </div>
                <div className="panel agenda">
                  <DayPicker base={days} index={day} set={focus} />
                  <button className="todayAction" onClick={() => go('week')}>
                    <span>
                      <small>{current[0]} · 建议任务</small>
                      <strong>{current[1]}</strong>
                    </span>
                    <ArrowUpRight size={18} />
                  </button>
                </div>
              </section>
            </div>
            <section className="continuation">
              {!!projects?.length && (
                <div className="head">
                  <h2>最近项目</h2>
                  <More onClick={() => go('files')}>我的项目</More>
                </div>
              )}
              <div className="panel">
                {projects?.length ? (
                  projects.slice(0, 2).map(taskItem)
                ) : (
                  <div className="recentRow intro">
                    <span className="stamp">
                      <FolderClock />
                    </span>
                    <span className="recentLabel">
                      <strong>{hosted ? '接着上次的商品做' : '已有成片？'}</strong>
                      <small>
                        {hosted ? '在原会话里改片、调排期，保留每一版成片。' : '回到豆包原会话改片或排期。'}
                      </small>
                    </span>
                    <More onClick={() => modal('resume')}>修改上一版</More>
                  </div>
                )}
              </div>
            </section>
          </>
        )}
        {page === 'ideas' && (
          <>
            <div className="pageTitle">
              <div>
                <h1>灵感库</h1>
                <p>选一组分镜预览节奏，再换成你的商品。</p>
              </div>
              <button className="solid" onClick={() => launch('trend')}>
                <Flame size={17} />
                查近期热点
              </button>
            </div>
            <div className="filters">
              {['全部', ...new Set(stories.map((s) => s.tag))].map((t) => (
                <button aria-pressed={filter === t} key={t} onClick={() => pick(t)}>
                  {t}
                </button>
              ))}
            </div>
            <div className="gallery library">
              {stories
                .filter((s) => filter === '全部' || s.tag === filter)
                .map((s) => (
                  <article key={s.id}>
                    <SceneCard item={s} onClick={() => choose(s)} />
                    <div className="caption">
                      <p>{s.focus}</p>
                      <More onClick={() => launch('film', { style: s.id, scene: s.phrase })}>用这个创意</More>
                    </div>
                  </article>
                ))}
            </div>
          </>
        )}
        {page === 'week' && (
          <>
            <div className="pageTitle">
              <div>
                <h1>运营日历</h1>
                <p>{markets[market][0]}当地时间 · 七天建议，可按商品调整</p>
              </div>
              <button className="solid" onClick={() => launch('plan', { start: plus(days, day) })}>
                <CalendarPlus size={17} />
                生成商品排期
              </button>
            </div>
            <div className="planGrid">
              <div className="panel weekList">
                <div className="weekControls">
                  {cardStart}
                  <button
                    className="more"
                    onClick={() => {
                      schedule('')
                      focus(0)
                    }}
                  >
                    回到今天
                  </button>
                </div>
                {cadence.map((r, i) => (
                  <button className="line" aria-pressed={i === day} key={i} onClick={() => focus(i)}>
                    <span>{shortDate(plus(days, i))}</span>
                    <b>{r[1]}</b>
                    <small>{r[0]}</small>
                  </button>
                ))}
              </div>
              <div className="panel dayDetail">
                <Badge id={current[3]} />
                <p className="minor">
                  {plus(days, day)} · {current[0]}
                </p>
                <h2>{current[1]}</h2>
                <p>{current[2]}</p>
                <button className="solid" onClick={() => applyDay(day)}>
                  {current[4]}
                  <ArrowRight size={15} />
                </button>
                <div className="tip">
                  已有成片？回到商品会话，可以只调整日期，沿用已做好的两条视频。
                  <More onClick={() => modal('resume')}>沿用成片排期</More>
                </div>
              </div>
            </div>
          </>
        )}
        {page === 'files' && (
          <>
            <div className="pageTitle">
              <div>
                <h1>我的项目</h1>
                <p>回到原会话，查看成片、继续改稿或排期。</p>
              </div>
              <button className="solid" onClick={() => launch('film')}>
                <Plus size={17} />
                新建短片
              </button>
            </div>
            <div className="fileBar">
              <div className="filters">
                {['商品会话', '素材与成片'].map((g) => (
                  <button
                    key={g}
                    onClick={() => {
                      selectGroup(g)
                      search('')
                    }}
                    aria-pressed={group === g}
                  >
                    {g}
                  </button>
                ))}
              </div>
              {(fileList || query) && (
                <div className="find">
                  <Search size={16} />
                  <input
                    type="search"
                    value={query}
                    onChange={(e) => search(e.target.value)}
                    placeholder="搜索当前列表"
                    aria-label="搜索当前列表"
                  />
                </div>
              )}
              {hosted && (
                <button className="icon" onClick={() => refresh()} aria-label="刷新列表" disabled={updating}>
                  <RefreshCw size={17} className={updating ? 'spin' : ''} />
                </button>
              )}
            </div>
            <div className="panel">
              {activeHistory?.failed && !!fileList?.length && (
                <p className="historyStatus" role="status">
                  刷新失败，仍显示上次读取的记录。
                </p>
              )}
              {matches.length ? (
                matches.map(taskItem)
              ) : historyNotice ? (
                <div className="historyStatus" role="status">
                  <strong>{historyNotice}</strong>
                  {!updating && <span>从豆包左侧「最近」打开原商品会话。</span>}
                </div>
              ) : (
                <div className="empty">
                  <FolderOpen size={29} />
                  <h3>
                    {query
                      ? activeHistory?.nextCursor
                        ? '已加载的记录中没有匹配项'
                        : '没有匹配的结果'
                      : fileList
                        ? activeHistory.nextCursor
                          ? '本页暂无记录'
                          : '暂无记录'
                        : '在豆包工作里打开此页'}
                  </h3>
                  <p>
                    {query
                      ? activeHistory?.nextCursor
                        ? '加载更多记录，继续按当前关键词查找。'
                        : '清除搜索词，查看当前列表。'
                      : '项目和素材保存在原商品会话里，也可以从豆包左侧最近记录进入。'}
                  </p>
                  {query ? (
                    <button className="plain" onClick={() => search('')}>
                      清除搜索
                    </button>
                  ) : (
                    <button className="plain" onClick={() => modal('sample')}>
                      <Play size={14} />
                      看示例短片
                    </button>
                  )}
                </div>
              )}
            </div>
            {activeHistory?.nextCursor && (
              <button className="plain full historyMore" onClick={moreHistory} disabled={updating}>
                <ChevronDown size={16} />
                {updating ? '正在读取' : '加载更多'}
              </button>
            )}
            {!!log.length && (
              <div className="panel session">
                <h3>本次已提交的任务</h3>
                {log.map((r, i) => (
                  <div className="recentRow" key={i}>
                    <span className="recentLabel">
                      <strong>
                        {r.kind} · {markets[r.market][0]} ·{' '}
                        {new Date(r.at).toLocaleTimeString('zh-CN', { timeZone: markets[r.market][1] })}
                      </strong>
                      <small title={r.title}>{r.title}</small>
                    </span>
                    {r.open ? (
                      <button className="more" onClick={() => enter(r)}>
                        打开原会话 <ArrowUpRight size={15} />
                      </button>
                    ) : (
                      <small>从左侧「最近」打开</small>
                    )}
                  </div>
                ))}
              </div>
            )}
            <div className="head">
              <h2>继续做什么</h2>
            </div>
            <div className="related">
              {editTemplates.map((label, i) => (
                <button key={label} className="panel" onClick={() => startEdit(i)}>
                  {label}
                  <ArrowUpRight size={16} />
                </button>
              ))}
            </div>
          </>
        )}
      </main>
      </>}
      {popup && (
        <Dialog
          key={popup}
          close={close}
          title={
            flow?.title ||
            {
              sample: '短片样片',
              help: '上手指南',
              story: story?.title,
              resume: '接着做上一版',
              repeat: '在原会话继续',
              manual: '手动复制',
            }[popup]
          }
          wide={popup === 'story' || popup === 'sample'}
        >
          {flow && (
            <>
              {(dayTask || popup !== 'film') && (
                <div className={'introFlow' + (dayTask ? ' calendarIntro' : '')}>
                  <Badge id={flow.id} />
                  <span>{dayTask ? dayTask.date + ' · ' + dayTask.action : flow.desc}</span>
                </div>
              )}
              <div className="formFields">
                <label>
                  商品{popup === 'film' ? '链接' : '名称或链接'}
                  <div className="fieldLine">
                    <input
                      type="text"
                      aria-label="本次商品"
                      placeholder={
                        popup === 'film' ? '粘贴公开的 HTTPS 商品链接' : '输入商品名或公开商品链接'
                      }
                      value={product}
                      onFocus={() => {
                        firstEntry.current = !product.trim()
                      }}
                      onChange={(e) => updateProduct(e.target.value)}
                    />
                    {supportsPics && popup === 'film' && uploader}
                  </div>
                </label>
                {photo && popup === 'film' && (
                  <div className="pic">
                    <img src={photo.url} alt="待发送商品图" />
                    <span>{photo.name}</span>
                    <button
                      className="icon"
                      aria-label="移除商品图"
                      onClick={() => {
                        photoRequest.current++
                        image(null)
                        invalidatePreview()
                      }}
                    >
                      <X size={16} />
                    </button>
                  </div>
                )}
                <div className={'columns' + (popup === 'film' ? ' filmOptions' : '')}>
                  <label>
                    目标市场
                    <Select
                      val={market}
                      update={(v) => {
                        changeMarket(v)
                        invalidatePreview()
                      }}
                      options={Object.entries(markets).map(([k, v]) => [k, v[0]])}
                      label="制作市场"
                    />
                  </label>
                  {!['store', 'model'].includes(popup) &&
                    !(
                      popup === 'social' &&
                      options.social?.format &&
                      options.social.format !== '短视频配文'
                    ) && (
                      <label>
                        {popup === 'film' ? '优先预览' : '目标平台'}
                        <Select
                          val={channel}
                          update={(v) => {
                            route(v)
                            invalidatePreview()
                          }}
                          options={channels}
                          label="目标平台"
                        />
                      </label>
                    )}
                  {popup === 'film' && (
                    <label>
                      制作方式
                      <Select
                        label="制作方式"
                        val={options.film?.mode || flow.fields[1].options[0]}
                        update={(v) => writeOpt('mode', v)}
                        options={flow.fields[1].options}
                      />
                    </label>
                  )}
                </div>
                {popup === 'film' && (!photo || product.trim()) && (
                  <OpenerPicker selected={options.film?.style} update={applyOpener} />
                )}
                {popup === 'film' && (
                  <label>
                    创意方向<small>选填</small>
                    <input
                      type="text"
                      aria-label="创意方向"
                      placeholder={flow.fields[0].placeholder}
                      value={options.film?.scene || ''}
                      onChange={(e) => writeOpt('scene', e.target.value)}
                    />
                  </label>
                )}
                {popup !== 'film' &&
                  flow.fields.map((f) => {
                    const val = options[popup]?.[f.key] || f.options?.[0] || ''
                    const props = {
                      value: val,
                      placeholder: f.placeholder,
                      'aria-label': f.label,
                      onChange: (e) => writeOpt(f.key, e.target.value),
                    }
                    return (
                      <label key={f.key}>
                        {f.label}
                        {!f.options && <small>选填</small>}
                        {f.options ? (
                          <Select
                            label={f.label}
                            val={val}
                            update={(v) => writeOpt(f.key, v)}
                            options={f.options}
                          />
                        ) : f.multiline ? (
                          <textarea rows={3} {...props} />
                        ) : (
                          <input type={f.key === 'start' ? 'date' : 'text'} {...props} />
                        )}
                      </label>
                    )
                  })}
              </div>
              <p className="muted">
                {popup === 'film'
                  ? (['DE', 'JP'].includes(market)
                      ? '视频内嵌英文字幕，另附当地语言发布稿和字幕对照。'
                      : '') +
                    (options.film?.mode === '仅用实拍图'
                      ? '商品使用实拍图，不做三维建模。'
                      : '首次完整制作约下载 290–430 MB，之后复用。') +
                    '仅供审片，发布前请核对授权。'
                  : '仅生成待审草稿，不会自动发布、投放或付款。'}
              </p>
              {taskError}
              {prepared && (
                <div className="copyReady">
                  <strong>{ready ? '本次任务' : '复制到豆包工作继续'}</strong>
                  <textarea rows={4} readOnly value={prepared} onFocus={(e) => e.target.select()} />
                  {!ready && photo && popup === 'film' && (
                    <p className="muted">复制文字后，在豆包会话中附上商品图片。</p>
                  )}
                </div>
              )}
              <div className="actions">
                <button
                  className="plain"
                  onClick={() => {
                    const t = check()
                    if (t) copy(t)
                  }}
                >
                  <Copy size={15} />
                  复制任务
                </button>
                {ready ? (
                  <button className="solid" onClick={submit} disabled={waiting}>
                    <Send size={16} />
                    {waiting ? '正在提交' : '发给豆包'}
                  </button>
                ) : !prepared ? (
                  <button className="solid" onClick={check}>
                    预览任务
                    <ArrowRight size={15} />
                  </button>
                ) : (
                  <button className="solid" onClick={close}>
                    完成
                    <Check size={16} />
                  </button>
                )}
              </div>
            </>
          )}
          {popup === 'story' && (
            <Cut story={story} choose={() => launch('film', { style: story.id, scene: story.phrase })} />
          )}
          {popup === 'sample' && (
            <div className="storyDialog sample">
              <SamplePlayer />
              <div>
                <small className="minor">示例商品 · 9:16</small>
                <h3>VELA 户外水壶</h3>
                <p>先看完整轮廓，再把手柄和瓶盖推到画面中央，最后留出品牌与容量的位置。</p>
                <p className="muted">
                  这条 6 秒样片展示了三维转台和特写。制作时，请使用自己的商品链接或图片。
                </p>
                <button
                  className="solid"
                  onClick={() =>
                    launch('film', {
                      style: '',
                      scene: '先展示完整外观，再拉近商品细节，最后用正面全貌收尾。',
                    })
                  }
                >
                  制作我的短片
                  <ArrowRight size={16} />
                </button>
              </div>
            </div>
          )}
          {popup === 'help' && (
            <div className="notes">
              <h3>从一条商品链接开始</h3>
              <p>
                粘贴公开商品页，选择市场，再确认制作。默认找图、选题和建模，交付 TikTok 与 YouTube Shorts
                两版。图片不够时，可在任务里补充实拍。
              </p>
              <h3>预览和修改</h3>
              <p>在豆包会话点开视频卡片。要改片，回到原会话说“只改 TikTok 的开头，保留 YouTube”。</p>
              <h3>接着运营</h3>
              <p>在原会话指定起始日期，继续生成七天排期和渠道文案。建议任务不会自动创建提醒或发布帖子。</p>
              <div className="actions">
                <button className="plain" onClick={() => go('files')}>
                  我的项目
                </button>
                <button className="solid" onClick={() => launch('film')}>
                  开始制作
                </button>
              </div>
            </div>
          )}
          {popup === 'resume' && (
            <div className="notes">
              <p>选一种修改，复制要求，再进原会话发送。保留原片，另存修改版。</p>
              {editTemplates.map((label, i) => (
                <button key={label} className="recentRow" onClick={() => startEdit(i)}>
                  {label}
                  <ChevronRight size={15} />
                </button>
              ))}
              <button className="solid full" onClick={() => go('files')}>
                打开我的项目
              </button>
            </div>
          )}
          {popup === 'repeat' && (
            <ReviseForm
              initial={currentJob}
              initialDate={page === 'week' && currentJob === 2 ? plus(days, day) : ''}
              copy={copy}
              findProject={() => (chosenRow ? enter(chosenRow) : go('files'))}
              original={chosenRow}
              openOriginal={chosenRow?.open ? () => enter(chosenRow) : undefined}
              onChange={() => manual('')}
            />
          )}
          {copyBox && (
            <div className="copyReady">
              <label>
                请选择下方文字手动复制
                <textarea readOnly rows={3} onFocus={(e) => e.target.select()} value={copyBox} />
              </label>
            </div>
          )}
          {toast && (
            <div role="status" className="inlineNotice">
              {toast}
            </div>
          )}
        </Dialog>
      )}
      {!popup && toast && (
        <div role="status" className="notice">
          {toast}
        </div>
      )}
    </>
  )
}
createRoot(document.getElementById('desk')).render(<App />)
