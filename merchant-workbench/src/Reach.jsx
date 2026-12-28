import { useState, useRef } from 'react'
import {
  ArrowRight,
  ArrowUpRight,
  ChartNoAxesCombined,
  Play,
  Link2,
  Mail,
  Users,
  ChevronDown,
  Plus,
  Minus,
  Check,
  Copy,
  Globe2,
  FolderOpen,
  LayoutGrid,
  ChevronLeft,
  ChevronRight,
  X,
} from 'lucide-react'
import { reachBrief, websites, sources, periods, amounts, methods } from './reach.js'
const refs = [
  {
    id: 'scene',
    name: '场景代入',
    brand: 'Club del Sole',
    asset: 'cover',
    tag: '户外 · 场景代入',
    title: '把周末带去山里',
    sub: '跟着一次出行，看懂商品的使用场景。',
    case: '这家意大利度假品牌把目的地和户外体验放在前面，再引导观众访问预订页。活动中，从目的地页进入预订页的访客转化率为 9.75%。',
    try: '先让观众看到清晨的徒步路线，再切到背包侧袋里的水壶，最后定格开盖细节。缺少实拍的镜头只列为补拍建议。',
    link: 'club-del-sole-tiktok-success-story',
  },
  {
    id: 'demo',
    name: '细节演示',
    brand: 'Samsonite',
    asset: 'splash',
    tag: '饮品 · 细节演示',
    title: '拉近看，才懂细节',
    sub: '从局部特写转到完整外观。',
    case: 'Samsonite 在欧洲五个市场把创作者视频与商品轮播结合起来。TikTok 记录的这次视频购物广告投产比为 3。',
    try: '同一件商品拆成三步展示。拿水壶举例，先看提环和杯盖，再看握持方式，最后给出完整商品图。',
    link: 'samsonite',
  },
  {
    id: 'problem',
    name: '痛点切入',
    brand: 'Goodfair',
    asset: 'camp',
    tag: '露营 · 痛点切入',
    title: '出门，到底带哪件？',
    sub: '从一个真实的选购问题开始。',
    case: 'Goodfair 用仓库实拍和科普内容回答用户疑问。TikTok 的案例报告显示，活动点击率相较该账号平均值提高了 87.2%。',
    try: '先抛出买家在意的问题，再用商品细节回答。例如露营时怎样单手提水壶，可以展示提环和握持照片。',
    link: 'goodfair-466',
  },
]
const sample =
  'Hello,\n\nI’m reaching out from VELA about our 600 mL hiking bottle. Its carry loop makes it easy to pick up between stops on a trail.\n\nWould a product sheet help your outdoor buying team assess the fit?\n\nBest,\nVELA team\n\nIf you’d prefer no follow-up, please let me know.'
function Selector({ label, value, options, set, icon }) {
  return (
    <label className="rfield">
      {label}
      <span className="rbox">
        {icon}
        <select aria-label={label} value={value} onChange={(e) => set(e.target.value)}>
          {options.map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <ChevronDown size={15} />
      </span>
    </label>
  )
}
export default function Reach({
  brand,
  tab,
  setTab,
  go,
  market,
  setMarket,
  product,
  setProduct,
  submit,
  ready,
  waiting,
  sampleOpen,
  hosted,
  api,
  Dialog,
  say,
  draft,
  change,
  children,
}) {
  const leads = tab === 'leads',
    [error, fail] = useState(''),
    [preview, review] = useState(''),
    [showExample, detail] = useState(false),
    [idx, setIdx] = useState(0)
  const ref = refs[idx],
    field = useRef(),
    initial = useRef(!product.trim()),
    [manualCopy, markCopy] = useState(false),
    [custom, more] = useState(false)
  const list = draft.listOpen ?? !!draft.sites
  const { platform, method, days, amount, sites, audience, pitch, brand: company } = draft
  const edit = (patch) => {
    change({ ...draft, ...patch })
    fail('')
    review('')
  }
  const switchTo = (id) => {
    if (waiting) return
    setTab(id)
    fail('')
    review('')
    more(false)
    detail(false)
  }
  const onAction = async (kind, peek = false) => {
    if (waiting) return
    try {
      if (leads && list && !sites.trim()) throw Error('请粘贴官网，或收起名单改为按市场搜索。')
      const text = reachBrief({ ...draft, kind, market, product, sites: list ? sites : '' })
      fail('')
      if (!ready || peek) {
        review(text)
        return
      }
      await submit(
        text,
        { campaign: draft.includeLeads ? '营销素材与客户开发' : '热门营销 · 横竖视频与图文', research: '海外热点调研', leads: '开发客户' }[kind],
      )
    } catch (e) {
      fail(e.message)
      if (!product.trim()) field.current?.focus()
    }
  }
  const choose = () => {
    edit({ method: ref.id })
    detail(false)
    more(true)
    field.current?.focus()
  }
  const url = 'https://ads.tiktok.com/business/' + (idx === 2 ? 'en-US' : 'en') + '/inspiration/' + ref.link
  const source = async () => {
    if (!hosted) {
      window.open(url, '_blank', 'noopener,noreferrer')
      return
    }
    try {
      await api.open(url)
    } catch {
      try {
        await navigator.clipboard.writeText(url)
        say('已复制 TikTok 案例地址')
      } catch {
        review(url)
        detail(false)
      }
    }
  }
  const switchCase = (n) => setIdx((idx + n + refs.length) % refs.length)
  let summary = ''
  if (list && sites.trim())
    try {
      summary = '已识别 ' + websites(sites).length + ' 家企业'
    } catch (e) {
      summary = e.message
    }
  return (
    <div className="reach">
      <header>
        <div className="rbar">
          <button className="brand" onClick={() => switchTo('campaign')}>
            {brand}跨境营销
          </button>
          <nav aria-label="工作台">
            <button aria-current={!leads ? 'page' : undefined} onClick={() => switchTo('campaign')}>
              <ChartNoAxesCombined size={17} />
              热门营销
            </button>
            <button aria-current={leads ? 'page' : undefined} onClick={() => switchTo('leads')}>
              <Users size={17} />
              客户开发
            </button>
          </nav>
          <div className="reachLinks">
            <button onClick={() => go('files')} aria-label="我的项目">
              <FolderOpen size={17} />
              <span>我的项目</span>
            </button>
            <button onClick={() => go('home')} aria-label="更多工具">
              <LayoutGrid size={16} />
              <span>更多工具</span>
            </button>
          </div>
        </div>
      </header>
      <main className={'reachMain ' + (leads ? 'outreach' : '')}>
        <section className="reachSheet">
          <form
            onSubmit={(e) => {
              e.preventDefault()
              onAction(tab)
            }}
            noValidate
          >
            <h1>{leads ? '找海外客户，写开发信' : '把海外热点变成商品素材'}</h1>
            <p>
              {leads
                ? '找匹配的经销商，核对官网联系方式，逐家写信并跟进。'
                : '按产品查海外热点，生成横屏视频、竖屏短片和图文帖。'}
            </p>
            <fieldset disabled={waiting}>
              <label className="rfield">
                商品名称或链接
                <span className="rbox">
                  <Link2 size={17} />
                  <input
                    ref={field}
                    aria-label="商品名称或链接"
                    autoComplete="off"
                    type="text"
                    placeholder={
                      leads ? '例如 便携咖啡机，或粘贴商品页链接' : '输入商品名试做，或粘贴自家商品链接'
                    }
                    value={product}
                    onFocus={() => (initial.current = !product.trim())}
                    onChange={(e) => {
                      setProduct(e.target.value, initial.current)
                      fail('')
                      review('')
                    }}
                  />
                  {product && (
                    <button
                      type="button"
                      aria-label="清空商品"
                      onClick={() => {
                        setProduct('')
                        fail('')
                        field.current.focus()
                        initial.current = true
                      }}
                    >
                      <X size={15} />
                    </button>
                  )}
                </span>
              </label>
              <div className={'rgrid ' + (leads ? 'two' : '')}>
                <Selector
                  icon={<Globe2 size={16} />}
                  label="目标市场"
                  value={market}
                  options={Object.entries({ US: '美国', GB: '英国', DE: '德国', JP: '日本' })}
                  set={(val) => {
                    setMarket(val)
                    fail('')
                  }}
                />
                {leads ? (
                  <label className="rfield">
                    目标客户
                    <span className="rbox">
                      <input
                        aria-label="目标客户"
                        value={audience}
                        placeholder="自动匹配经销商和零售商"
                        onChange={(e) => edit({ audience: e.target.value })}
                      />
                    </span>
                  </label>
                ) : (
                  <>
                    <Selector
                      label="参考平台"
                      options={sources.map((x) => [x, x === '跨平台' ? '全部 6 个平台' : x])}
                      value={platform}
                      set={(value) => edit({ platform: value })}
                    />
                    <Selector
                      label="时间范围"
                      options={periods.map((x) => [x, '近 ' + x + ' 天'])}
                      value={days}
                      set={(value) => edit({ days: +value })}
                    />
                  </>
                )}
              </div>
              {!leads && platform==='跨平台' && (
                <div className="reachNetworks" aria-label="所选平台">
                  {sources.slice(1,7).map(name=><button type="button" key={name} onClick={()=>edit({platform:name})}
                    title={'只查 '+name} aria-label={'只查 '+name}>{name}</button>)}
                </div>
              )}
              {leads && (
                <div className="rangeLine">
                  <button
                    type="button"
                    aria-expanded={list}
                    onClick={() => edit({ listOpen: !list })}
                  >
                    {list ? <Minus size={15} /> : <Plus size={15} />}已有客户官网
                  </button>
                  {!list && (
                    <label>
                      最多
                      <select
                        aria-label="企业数量"
                        value={amount}
                        onChange={(e) => edit({ amount: +e.target.value })}
                      >
                        {amounts.map((n) => (
                          <option key={n} value={n}>
                            {n} 家
                          </option>
                        ))}
                      </select>
                    </label>
                  )}
                </div>
              )}
              {leads && list && (
                <label className="siteList">
                  <textarea
                    aria-label="客户官网名单"
                    rows="3"
                    placeholder={'每行一个官网，最多 50 家。填写后只核对这些公司。'}
                    value={sites}
                    onChange={(e) => edit({ sites: e.target.value })}
                  />
                  <small>{summary || '只填企业官网，不填私人邮箱。'}</small>
                </label>
              )}
              <button type="button" className="openMore" aria-expanded={custom} onClick={() => more(!custom)}>
                {custom ? <Minus size={15} /> : <Plus size={15} />}
                {leads
                  ? '品牌与卖点'
                  : method === 'auto'
                    ? '卖点与创意偏好'
                    : '创意偏好 · ' + methods[method]}
                <small>{pitch || (leads && company) ? '已填写' : '选填'}</small>
              </button>
              {custom && (
                <div className="rgrid prefs">
                  {leads ? (
                    <label className="rfield">
                      品牌
                      <span className="rbox">
                        <input
                          aria-label="品牌"
                          value={company}
                          placeholder="发信品牌"
                          onChange={(e) => edit({ brand: e.target.value })}
                        />
                      </span>
                    </label>
                  ) : (
                    <Selector
                      label="营销手法"
                      options={Object.entries(methods)}
                      value={method}
                      set={(value) => edit({ method: value })}
                    />
                  )}
                  <label className="rfield">
                    商品卖点
                    <span className="rbox">
                      <input
                        value={pitch}
                        aria-label="商品卖点"
                        placeholder="填写已确认的商品特色"
                        onChange={(e) => edit({ pitch: e.target.value })}
                      />
                    </span>
                  </label>
                </div>
              )}
              {!leads && (
                <label className="withLeads">
                  <input type="checkbox" checked={!!draft.includeLeads}
                    onChange={(e)=>edit({ includeLeads:e.target.checked })}/>
                  同时找最多 10 家客户并写开发信
                </label>
              )}
              {error && (
                <p role="alert" className="error">
                  {error}
                </p>
              )}
              <div className="reachActions">
                <button className="solid" type="submit">
                  {waiting ? '提交中…' : leads ? '找客户并写开发信' : draft.includeLeads ? '生成素材并开发客户' : '生成横竖视频和图文'}
                  <ArrowRight size={17} />
                </button>
                <button
                  type="button"
                  className="altAction"
                  onClick={() => onAction(leads ? 'leads' : 'research', leads)}
                >
                  {leads ? '预览任务' : '只查热点'}
                </button>
              </div>
            </fieldset>
            <p className="reachTip">
              {leads
                ? '可改信、记录进度、导出名单。只写草稿，不发送。'
                : (market === 'DE' || market === 'JP' ? '素材内为英文，另附当地语言文案。' : '') +
                  (product.trim() && !/^https:\/\//i.test(product.trim())
                    ? '仅填品类会制作内部样稿。推广自己的款式请贴商品链接。'
                    : '按需联网查原帖，缺少可核实的数据时标注为测试方向。')}
            </p>
          </form>
          {leads ? (
            <aside className="letterPane">
              <div className="letter">
                <div className="letterTop">
                  <Mail size={18} />
                  开发信示例 <small>未发送</small>
                </div>
                <strong>Hiking bottles for your outdoor range</strong>
                <div className="mailText" lang="en">
                  {sample}
                </div>
                <button
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(sample)
                      say('已复制示例开发信')
                    } catch {
                      review(sample)
                    }
                  }}
                >
                  <Copy size={14} />
                  复制示例
                </button>
              </div>
            </aside>
          ) : (
            <aside className={'rposter case-' + ref.asset}>
              <img key={idx} src={__DESK_MEDIA__[ref.asset]} alt="" />
              <div className="rposterTop">
                <span>创意示例</span>
                <button onClick={sampleOpen} aria-label="看样片">
                  <Play size={12} fill="currentColor" />
                  水壶样片
                </button>
              </div>
              <div className="rposterText">
                <small>{ref.tag}</small>
                <h2>{ref.title}</h2>
                <div>
                  <button onClick={() => detail(true)}>
                    看案例拆解 <ArrowUpRight size={16} />
                  </button>
                  <div className="stepCase">
                    <button aria-label="上一个案例" onClick={() => switchCase(-1)}>
                      <ChevronLeft size={17} />
                    </button>
                    <button aria-label="下一个案例" onClick={() => switchCase(1)}>
                      <ChevronRight size={17} />
                    </button>
                  </div>
                </div>
              </div>
            </aside>
          )}
        </section>
        {children}
      </main>
      {preview && (
        <Dialog
          close={() => {
            markCopy(false)
            review('')
          }}
          title={preview === sample ? '示例邮件' : hosted ? '任务预览' : '复制到豆包工作'}
        >
          <div className="copyReady">
            <textarea
              aria-label="任务正文"
              readOnly
              rows={10}
              key={preview}
              value={preview}
              onFocus={(e) => e.target.select()}
            />
            {manualCopy && <p role="alert">文字已选中，请按 ⌘C 或 Ctrl+C 复制。</p>}
          </div>
          <div className="actions">
            <button
              className="plain"
              onClick={() => {
                markCopy(false)
                review('')
              }}
            >
              返回
            </button>
            <button
              className="solid"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(preview)
                  markCopy(false)
                  review('')
                  say(preview === sample ? '已复制示例' : '已复制，粘贴到豆包工作即可')
                } catch {
                  document.querySelector('dialog textarea')?.select()
                  markCopy(true)
                }
              }}
            >
              <Copy size={16} />
              复制内容
            </button>
          </div>
        </Dialog>
      )}
      {showExample && (
        <Dialog close={() => detail(false)} title={ref.name}>
          <div className="notes">
            <h3>{ref.brand} · 海外案例</h3>
            <p>{ref.case}</p>
            <button className="more" onClick={source}>
              TikTok for Business 原文 <ArrowUpRight size={14} />
            </button>
            <h3>用在你的商品上</h3>
            <p>{ref.try}</p>
            <p className="muted">历史案例供选手法，近期热度会按商品和市场重新检索。</p>
            <button className="solid full" onClick={choose}>
              采用这个手法 <Check size={15} />
            </button>
          </div>
        </Dialog>
      )}
    </div>
  )
}
