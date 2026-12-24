import React, { useState } from 'react'
import {
  ArrowUpRight,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  CircleCheck,
  Clapperboard,
  Download,
  ExternalLink,
  FileCheck2,
  Landmark,
  LockKeyhole,
  MessageCircle,
  PencilLine,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserRound,
} from 'lucide-react'
import catalog from '../data/channels.json'
import { markets, locale } from './domain.js'
import { operationDraft, splitShortsCopy } from './operations.js'
import './social.css'

const profiles = {
  tiktok: {
    label: '短视频',
    formats: ['竖屏短片', '达人合作', '直播预告'],
    subjects: [
      '两秒动作开场',
      '使用细节拆解',
      '评论区答疑',
      '同款两种场景',
      '达人试用邀约',
      '幕后拍摄花絮',
      '开场对照测试',
    ],
    measure: '前两秒留存、完播率、商品点击',
    extra: '如已连接 TikTok One，补充可核验的达人匹配依据。音乐、特效和商业内容披露逐项审核。',
  },
  youtube: {
    label: '频道短视频',
    formats: ['竖屏演示', '细节特写', '评论答疑'],
    subjects: [
      '开头两秒换一种拍法',
      '一次看懂怎么用',
      '一个细节的近景',
      '回应一个选购问题',
      '同一商品两种用法',
      '开箱实拍',
      '本周评论答疑',
    ],
    measure: '继续观看的表现、频道资料链接带来的到站会话和可归因订单',
    extra:
      '给出 100 字符以内的 Shorts 标题、说明和竖屏镜头。说明和评论中的网址不可点击。仅在已设置频道资料链接时引导访问，否则邀请观众留言。分开报告播放、继续观看和店铺归因数据。',
  },
  x: {
    label: '品牌动态',
    formats: ['短帖', '图文串', '互动问答'],
    subjects: [
      '一图讲清用途',
      '用户常见问题',
      '使用小技巧',
      '细节特写',
      '开发手记',
      '场景投票',
      '本周问题回顾',
    ],
    measure: '有效回复、链接点击、到站转化',
    extra: '每条独立短帖采用常规帖长度，避免无关热词、重复内容或私信群发。',
  },
  reddit: {
    label: '社区讨论',
    formats: ['经验分享', '公开答疑', '社区调研'],
    subjects: [
      '使用场景提问',
      '材质选择讨论',
      '保养技巧',
      '设计取舍',
      '公开答疑',
      '原型反馈',
      '社区问题回顾',
    ],
    measure: '有效评论、提及的痛点与反馈质量',
    extra:
      '表明品牌关系，先核对每个社区的推广和外链规则。避免冒充消费者、批量发帖、采集用户身份或评论数据。',
  },
  facebook: {
    label: '公共主页',
    formats: ['Reels', '图文动态', '主页问答'],
    subjects: ['生活片段', '使用步骤', '品牌故事', '细节演示', '配送问答', '周末场景', '本周问题回顾'],
    measure: '主页询盘、有效线索、到站购买',
    extra: '区分自然贴文与广告。未确认的价格、优惠、配送或退换时限请留作待补项。',
  },
}
const platforms = catalog.channels.filter((c) => Object.hasOwn(profiles, c.id))
const zones = {
  US: ['America/New_York', '纽约'],
  GB: ['Europe/London', '伦敦'],
  DE: ['Europe/Berlin', '柏林'],
  JP: ['Asia/Tokyo', '东京'],
}
const week = '日一二三四五六'
const evidence = [
  '签约与收款主体一致',
  '权属及历史记录可核查',
  '平台书面许可或授权依据已核对',
  '交付范围与验收标准已写入合同',
  '退款时限与争议处理有书面依据',
  '权限可回收，退出机制已确认',
]
const subjects = ['账号转让', '代运营服务', '广告投放服务']
const checks = ['待核验', '已核验', '不符合']
const phases = ['待制作', '待审核', '已审稿', '已发布']
const valid = (v, items, d = items[0]) => (items.includes(v) ? v : d)
const str = (v) => (typeof v === 'string' ? v : '')
const object = (v) => (v && typeof v === 'object' && !Array.isArray(v) ? v : {})
const isDate = (v) => /^\d{4}-\d{2}-\d{2}$/.test(v) && !isNaN(Date.parse(v))
const dateAt = (zone) => {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-GB', {
      timeZone: zone,
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
      .formatToParts(new Date())
      .map((o) => [o.type, o.value]),
  )
  return [parts.year, parts.month, parts.day].join('-')
}
const shift = (date, n) => new Date(Date.parse(date) + n * 86400000).toISOString().slice(0, 10)
const short = (date) => date.slice(5).replace('-', '/')
const dayName = (date) => '周' + week[new Date(date).getUTCDay()]
const csv = (rows) =>
  '\ufeff' +
  rows
    .map((row) =>
      row
        .map((x) => {
          let t = String(x ?? '').replace(/[\r\n\t]+/gu, ' ')
          if (/^[\s\uFEFF]*[=+@-]/u.test(t)) t = "'" + t
          return '"' + t.replaceAll('"', '""') + '"'
        })
        .join(','),
    )
    .join('\r\n')
const credential =
  /(?:验证码|密码|密钥|令牌|password|authorization|cookie|bearer|token|api[_-]?key)\s*[:：= ]|[A-Za-z0-9_-]{45,}/iu

function ChannelIcon({ id }) {
  return (
    <svg className={'so-brand so-' + id} viewBox="0 0 24 24" width="24" height="24" aria-hidden="true">
      {id === 'tiktok' ? (
        <>
          <rect width="24" height="24" rx="7" fill="#111" />
          <path
            d="M13 4.3h2.6c.22 2.3 1.5 3.6 4 3.9v2.7a7.3 7.3 0 0 1-4-1.2v5.1a5.24 5.24 0 1 1-6-5.1v2.75a2.51 2.51 0 1 0 3.4 2.3z"
            fill="white"
          />
        </>
      ) : id === 'youtube' ? (
        <>
          <rect x="0" y="3.5" width="24" height="17" rx="5" fill="#ff0033" />
          <path d="M10 8.2 16.6 12 10 15.8Z" fill="white" />
        </>
      ) : id === 'x' ? (
        <>
          <rect width="24" height="24" rx="7" fill="#111" />
          <path
            d="M5 5h4.4L19 19h-4.4zM18.8 5 13 11.5M11 13.4 5.4 19"
            fill="none"
            stroke="white"
            strokeWidth="1.5"
          />
        </>
      ) : id === 'facebook' ? (
        <>
          <circle cx="12" cy="12" r="12" fill="#1877f2" />
          <path
            d="M10 24v-9H7v-3.6h3v-2c0-3.6 1.6-5.4 5-5.4h2.7v3.4h-1.9c-1.4 0-1.9.7-1.9 2v2H17l-.5 3.6h-2.6v9"
            fill="white"
          />
        </>
      ) : (
        <>
          <circle cx="12" cy="12" r="12" fill="#fa4d10" />
          <path d="m12 10 1.6-5 4 1" stroke="white" strokeWidth="1.4" fill="none" />
          <g fill="white">
            <circle cx="18" cy="6" r="1.5" />
            <circle cx="5.5" cy="12" r="2" />
            <circle cx="18.5" cy="12" r="2" />
            <ellipse cx="12" cy="14" rx="7.3" ry="5.3" />
          </g>
          <g fill="#fa4d10">
            <circle cx="9" cy="13" r="1.1" />
            <circle cx="15" cy="13" r="1.1" />
          </g>
          <path d="M9.5 16q2.5 1.7 5 0" stroke="#fa4d10" fill="none" strokeLinecap="round" />
        </>
      )}
    </svg>
  )
}

function Account({ channel, account, edit, toast, open, ask }) {
  const [editing, setEditing] = useState(!account.handle)
  const [fields, setFields] = useState({ handle: str(account.handle), owner: str(account.owner) })
  const steps = channel.steps
  const done = steps.map((_, i) => account.checks?.[i] === true)
  const count = done.filter(Boolean).length
  function register() {
    const handle = fields.handle.trim(),
      owner = fields.owner.trim()
    if (!handle || !owner || credential.test(handle + ' ' + owner) || /[\s/:?&=#]/.test(handle))
      return toast('请填写公开账号标识与所属主体，不填写网址或凭据')
    if (channel.id === 'youtube' && !/^@[\p{L}\p{N}][\p{L}\p{N}\p{M}_.·-]*$/u.test(handle))
      return toast('请填写 YouTube 频道的公开 @标识，例如 @brand，不填登录邮箱')
    const changed = account.handle && (account.handle !== handle || account.owner !== owner)
    edit({ handle, owner, checks: changed ? [] : done })
    setEditing(false)
    toast('已手工登记，实际权限以平台为准')
  }
  return (
    <aside className="so-box so-account">
      <div className="so-head">
        <h3>
          <UserRound />
          账号归属
        </h3>
        {!editing && (
          <button className="so-link" onClick={() => setEditing(true)}>
            <PencilLine />
            编辑
          </button>
        )}
      </div>
      {editing ? (
        <div className="so-stack">
          <label>
            公开账号标识
            <input
              value={fields.handle}
              maxLength={64}
              placeholder={channel.id === 'reddit' ? '品牌用户名' : channel.id === 'youtube' ? '@频道标识' : '@品牌账号'}
              onChange={(e) => setFields({ ...fields, handle: e.target.value })}
            />
          </label>
          <label>
            归属企业或团队
            <input
              maxLength={70}
              value={fields.owner}
              placeholder="如 海外品牌组"
              onChange={(e) => setFields({ ...fields, owner: e.target.value })}
            />
          </label>
          <div className="so-buttons">
            <button className="btn" onClick={register}>
              {account.handle ? '保存登记' : '登记账号'}
            </button>
            {account.handle && (
              <button
                className="so-link"
                onClick={() => {
                  setFields({ handle: account.handle, owner: account.owner })
                  setEditing(false)
                }}
              >
                取消
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="so-record">
          <strong>{str(account.handle)}</strong>
          <span>{str(account.owner)}</span>
          {channel.id === 'youtube' && (
            <button className="so-link" onClick={() => open('https://www.youtube.com/@' + encodeURIComponent(str(account.handle).slice(1)))}>
              核对公开频道 <ExternalLink />
            </button>
          )}
        </div>
      )}
      <p className="so-note">
        <LockKeyhole />
        仅记录公开信息，不输入密码和验证码。登记不会连接账号。
      </p>
      <hr />
      <div className="so-head">
        <h3>开通与授权</h3>
        <span className="so-count">
          {count} / {steps.length}
        </span>
      </div>
      <div className="so-progress">
        {steps.map((s, i) => (
          <i key={i} className={done[i] ? 'filled' : ''} />
        ))}
      </div>
      {steps.map((s, i) => (
        <label key={s} className="so-step">
          <input
            type="checkbox"
            checked={done[i]}
            onChange={(e) =>
              edit({ ...account, checks: done.map((v, k) => (k === i ? e.target.checked : v)) })
            }
          />
          <span>{s}</span>
        </label>
      ))}
      {channel.id === 'youtube' && <p className="so-caption">{channel.rules[0]}</p>}
      <div className="so-buttons">
        <button className="btn" onClick={() => open(channel.signup)}>
          官方开通
          <ArrowUpRight />
        </button>
        <button className="so-link" onClick={() => open(channel.docs)}>
          授权说明
          <ExternalLink />
        </button>
        {channel.createGuide && (
          <button className="so-link" onClick={() => open(channel.createGuide)}>
            创建频道 <ExternalLink />
          </button>
        )}
      </div>
      <button
        className="so-link so-guide"
        onClick={() =>
          ask(
            channel.name + ' 开户与交接',
            '查阅 ' +
              channel.name +
              ' 最新官方帮助和目标市场的适用条款，列出品牌开户、管理员设置、代运营最小权限、验收与撤销流程。标注需用户自行完成的身份验证。只给清单与可核验来源，不代注册，不索取凭据。',
          )
        }
      >
        请豆包核对开户条件
        <ArrowUpRight />
      </button>
    </aside>
  )
}

function ShortsDraft({ product, market, value, edit, copy, addDraft, toast }) {
  const initial = splitShortsCopy(operationDraft(product, market, 'youtube'))
  const title = typeof value.title === 'string' ? value.title : initial.title
  const description = typeof value.description === 'string' ? value.description : initial.description
  const text = [title.trim(), description.trim()].join('\n\n')
  const ready = title.trim() && description.trim() && Array.from(title).length <= 100 && !credential.test(text)
  function change(key, next) {
    if (credential.test(next)) return toast('请移除登录凭据。草稿只填写公开信息。')
    edit({ ...value, [key]: next })
  }
  return (
    <details className="so-shorts">
      <summary>Shorts 发布草稿 · {locale[market]}</summary>
      <p className="so-caption">首行用商品名或买家关心的问题。发布前请确认频道资料中的链接可用。</p>
      <label>
        Shorts 标题 · {Array.from(title).length}/100
        <input aria-label="Shorts 标题" value={title} maxLength={100} onChange={(e) => change('title', e.target.value)} />
      </label>
      <label>
        Shorts 说明
        <textarea rows="5" value={description} maxLength={5000} onChange={(e) => change('description', e.target.value)} />
      </label>
      <div className="so-buttons">
        <button className="btn" disabled={!ready} onClick={() => copy(text)}>复制草稿</button>
        <button className="so-link" disabled={!ready} onClick={() => addDraft(title.trim(), text, 'YouTube Shorts')}>
          存入我的项目
        </button>
      </div>
    </details>
  )
}

function Calendar({ channel, market, product, items, edit, create, save, toast, ask, open, go, children }) {
  const [zone, city] = zones[market]
  const today = dateAt(zone)
  const [start, setStart] = useState(today)
  const [date, setDate] = useState(today)
  const [removing, setRemoving] = useState(false)
  const cfg = profiles[channel.id]
  const days = Array.from({ length: 7 }, (_, i) => shift(start, i))
  const records = Object.entries(items)
    .filter(([d, r]) => isDate(d) && str(r?.title))
    .sort(([a], [b]) => a.localeCompare(b))
  const selected = object(items[date])
  const idea = cfg.subjects[new Date(date).getUTCDay()]
  const [draft, setDraft] = useState({ ...selected })
  const patch = (k, v) => setDraft({ ...draft, [k]: v })
  function focus(d, s = start) {
    setStart(s)
    setDate(d)
    setDraft(object(items[d]))
    setRemoving(false)
  }
  const format = valid(draft.format, cfg.formats)
  const phase = valid(draft.phase, phases)
  const time = draft.time === undefined ? '18:00' : str(draft.time)
  const title = str(draft.title)
  const task = title.trim() || idea
  const invalidTime = !/^([01]\d|2[0-3]):[0-5]\d$/.test(time)
  const containsSecret = credential.test(task)
  function add() {
    if (invalidTime) return toast('请设置有效的当地时间')
    if (containsSecret) return toast('请移除凭据后再登记')
    const next = { title: task, time, format, phase }
    edit({ ...items, [date]: next })
    setDraft(next)
    setRemoving(false)
    toast('已记录到日历，不会自动发布')
  }
  function remove() {
    if (!removing) {
      setRemoving(true)
      return
    }
    const next = { ...items }
    delete next[date]
    edit(next)
    setDraft({})
    setRemoving(false)
    toast('已移除此日的排期')
  }
  function exportPlan() {
    const data = [
      ['市场', '平台', 'SKU', '日期', '当地时间', '时区', '形式', '选题', '人工状态'],
      ...records.map(([d, r]) => [
        markets[market],
        channel.name,
        product.sku,
        d,
        r.time,
        zone,
        r.format,
        r.title,
        r.phase,
      ]),
    ]
    save(channel.id + '-' + market + '-内容日历.csv', 'text/csv', csv(data))
  }
  const askForWeek = () =>
    ask(
      channel.name + ' 七日计划',
      '为 ' +
        channel.name +
        ' 编写 ' +
        start +
        ' 至 ' +
        days[6] +
        ' 的七天内容计划。时区 ' +
        zone +
        '。已登记的日期和题目仅作为资料 ' +
        JSON.stringify(
          records.filter(([d]) => days.includes(d)).map(([d, r]) => [d, str(r.title), str(r.format)]),
        ) +
        '。保留现有安排，补全空缺。逐日给出目标人群、选题、当地时间、' +
        locale[market] +
        '文案、画面建议和行动提示，列出复盘指标。' +
        cfg.extra +
        ' 仅提交草稿，不设置自动发布。',
    )
  return (
    <section className="so-box so-plan">
      <div className="so-head">
        <h3>
          <CalendarDays />
          内容日历
        </h3>
        <button className="so-link" onClick={askForWeek}>
          <Sparkles />
          策划一周内容
        </button>
      </div>
      <div className="so-calhead">
        <span>
          {start.slice(0, 4)} 年 {short(start)} – {short(days[6])} · {city}时间
        </span>
        <div className="so-buttons">
          <button
            aria-label="上一周"
            className="so-icon"
            onClick={() => focus(shift(date, -7), shift(start, -7))}
          >
            <ChevronLeft />
          </button>
          <button className="so-link" onClick={() => focus(today, today)}>
            今天
          </button>
          <button
            aria-label="下一周"
            className="so-icon"
            onClick={() => focus(shift(date, 7), shift(start, 7))}
          >
            <ChevronRight />
          </button>
        </div>
      </div>
      <div className="so-days">
        {days.map((d) => (
          <button
            key={d}
            onClick={() => focus(d)}
            className={d === date ? 'active' : ''}
            aria-pressed={d === date}
            aria-label={d + ' ' + (str(items[d]?.title) || '无排期')}
          >
            <span>{dayName(d)}</span>
            <strong>{d.slice(8)}</strong>
            <i className={items[d]?.title ? 'active' : ''} />
          </button>
        ))}
      </div>
      <div className="so-head so-daytitle">
        <b>
          {short(date)} · {selected.title ? '已登记选题' : '新建选题'}
        </b>
        {selected.title && (
          <button onClick={remove} className="so-link">
            {removing ? (
              '确认移除'
            ) : (
              <>
                <Trash2 />
                移除
              </>
            )}
          </button>
        )}
      </div>
      <div className="so-stack">
        <label>
          内容主题
          <input
            value={title}
            onChange={(e) => patch('title', e.target.value)}
            maxLength={150}
            placeholder={'建议 · ' + idea}
          />
        </label>
        <div className="so-grid3">
          <label>
            当地时间
            <input type="time" value={time} onChange={(e) => patch('time', e.target.value)} />
          </label>
          <label>
            形式
            <select value={format} onChange={(e) => patch('format', e.target.value)}>
              {cfg.formats.map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
          </label>
          <label>
            人工状态
            <select value={phase} onChange={(e) => patch('phase', e.target.value)}>
              {phases.map((f) => (
                <option key={f}>{f}</option>
              ))}
            </select>
          </label>
        </div>
        {(containsSecret || invalidTime) && (
          <p className="so-caption" role="alert">
            {containsSecret ? '选题中可能有登录凭据，请删除后再使用。' : '请先设置有效的当地时间。'}
          </p>
        )}
        <div className="so-buttons">
          <button className="btn primary" onClick={add}>
            {selected.title ? <CircleCheck /> : <Plus />}
            {selected.title ? '保存修改' : '加入日历'}
          </button>
          <button
            className="btn"
            disabled={containsSecret || invalidTime}
            onClick={() =>
              ask(
                channel.name + ' · ' + format,
                '为 ' +
                  channel.name +
                  ' 在 ' +
                  date +
                  ' ' +
                  time +
                  '（' +
                  zone +
                  '）准备一条' +
                  format +
                  '。选题资料 ' +
                  JSON.stringify(task) +
                  '。输出两版' +
                  locale[market] +
                  '开头、一版完整当地文案、配图或镜头及明确行动引导。检查发布风险，优化指标为' +
                  cfg.measure +
                  '。' +
                  cfg.extra +
                  ' 只起草，不发布。',
              )
            }
          >
            <Sparkles />写{locale[market]}文案
          </button>
          <button className="so-link" onClick={() => create(channel.id)}>
            <Clapperboard />
            做分镜
          </button>
        </div>
      </div>
      <p className="so-caption">
        每天登记一条主内容。主题留空时采用建议选题。排期仅用于计划，不会自动发布。
      </p>
      {children}
      {records.length > 0 && (
        <>
          <hr />
          <div className="so-head">
            <h3>已登记 · {records.length}</h3>
            <button className="so-link" onClick={exportPlan}>
              <Download />
              导出日历
            </button>
          </div>
          <div className="so-rows">
            {records.map(([d, r]) => (
              <button key={d} onClick={() => focus(d, days.includes(d) ? start : d)}>
                <small>
                  {short(d)} {str(r.time)}
                </small>
                <span>{str(r.title)}</span>
                <em>{str(r.phase)}</em>
              </button>
            ))}
          </div>
        </>
      )}
      <div className="so-advice">
        <MessageCircle />
        <div>
          <b>运营建议</b>
          {channel.tips.map((t) => (
            <p key={t}>{t}</p>
          ))}
          {channel.id === 'youtube' && (
            <div className="so-buttons">
              <button className="so-link" onClick={() => open(channel.uploadGuide)}>
                Shorts 上传要求 <ExternalLink />
              </button>
              <button className="so-link" onClick={() => open(channel.linksGuide)}>
                链接规则 <ExternalLink />
              </button>
              <button className="so-link" onClick={() => go('measure', {entry: 'youtube'})}>
                频道追踪与复盘 <ChevronRight />
              </button>
            </div>
          )}
        </div>
      </div>
    </section>
  )
}

function VendorReview({ channel, market, value, edit, save, open, ask, toast }) {
  const [vendorIndex, setVendorIndex] = useState(0)
  const [kind, setKind] = useState(subjects[0])
  const vendor = catalog.vendors[vendorIndex]
  const id = vendorIndex + '_' + subjects.indexOf(kind)
  const record = object(value[id])
  const change = (k, v) => {
    if ((k === 'owner' || k === 'ref') && credential.test(v)) {
      toast('疑似登录凭据，未写入项目。请只填写部门或脱敏工单号')
      return
    }
    edit({ ...value, [id]: { ...record, [k]: v } })
  }
  const rows = evidence.map((_, i) => valid(record[i], checks))
  const verified = rows.filter((x) => x === checks[1]).length
  const blocked = channel.id === 'x' && kind === subjects[0]
  const result = blocked
    ? '停止采购 · X 禁止账号交易'
    : rows.includes('不符合')
      ? '暂停 · 存在不符合项'
      : vendor.status === '访问受限'
        ? '暂停 · 来源访问受限'
        : verified === rows.length && str(record.ref).trim() && str(record.owner).trim()
          ? '待企业复审'
          : '待补充资料'
  const reviewRows = [
    ['平台', channel.name],
    ['市场', markets[market]],
    ['供应商', vendor.name],
    ['来源', vendor.url],
    ['采购对象', kind],
    ['公开信息', vendor.summary],
    ['注意事项', vendor.caution],
    ['平台提示', channel.risk],
    ['条款', channel.policy],
    ['核验部门', str(record.owner)],
    ['脱敏工单编号', str(record.ref)],
    ...evidence.map((s, i) => [s, rows[i]]),
    ['初审建议', result],
    ['导出日期 UTC', new Date().toISOString().slice(0, 10)],
  ]
  function exportReview() {
    if (credential.test(str(record.owner) + ' ' + str(record.ref)))
      return toast('请移除登录凭据，仅登记部门及工单号')
    save(
      channel.id + '-' + market + '-' + vendorIndex + '-采购核验.csv',
      'text/csv',
      csv([['核验内容', '记录'], ...reviewRows]),
    )
  }
  return (
    <div className="so-layout so-buy">
      <section className="so-box">
        <div className="so-head">
          <h3>
            <FileCheck2 />
            采购核验表
          </h3>
          <button className="so-link" onClick={exportReview}>
            <Download />
            导出 CSV
          </button>
        </div>
        <div className="so-grid2">
          <label>
            参考供应商
            <select value={vendorIndex} onChange={(e) => setVendorIndex(Number(e.target.value))}>
              {catalog.vendors.map((v, i) => (
                <option key={v.url} value={i}>
                  {v.name}
                </option>
              ))}
            </select>
          </label>
          <label>
            采购对象
            <select value={kind} onChange={(e) => setKind(e.target.value)}>
              {subjects.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        </div>
        <div className="so-review-note">
          <b>
            {vendor.name} · {vendor.status}
          </b>
          <p>
            {vendor.summary} {vendor.caution}
          </p>
          <button className="so-link" onClick={() => open(vendor.url)}>
            查阅来源
            <ExternalLink />
          </button>
        </div>
        <div className="so-head">
          <h3>证明材料</h3>
          <span className="so-count">
            {verified} / {rows.length} 已核验
          </span>
        </div>
        {evidence.map((e, i) => (
          <label className="so-evidence" key={e}>
            <span>{e}</span>
            <select aria-label={e} value={rows[i]} onChange={(ev) => change(i, ev.target.value)}>
              {checks.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
          </label>
        ))}
        <div className="so-grid2 so-refs">
          <label>
            核验部门
            <input
              placeholder="如 海外商务组"
              maxLength={48}
              value={str(record.owner)}
              onChange={(e) => change('owner', e.target.value)}
            />
          </label>
          <label>
            脱敏工单编号
            <input
              placeholder="如 PR-001"
              maxLength={40}
              value={str(record.ref)}
              onChange={(e) => change('ref', e.target.value)}
            />
          </label>
        </div>
        <p className="so-caption">
          按市场、平台、供应商和采购对象分别记录。请勿填写账号密码、验证码或付款信息。
        </p>
      </section>
      <aside className="so-box so-summary">
        <div className="so-head">
          <h3>
            <ShieldCheck />
            初审建议
          </h3>
        </div>
        <strong className={blocked || result.startsWith('暂停') ? 'so-stop' : ''}>{result}</strong>
        <p>{channel.risk}</p>
        {channel.rules.map((rule) => (
          <p key={rule}>{rule}</p>
        ))}
        <button className="so-link" onClick={() => open(channel.policy)}>
          查阅 {channel.name} 规则
          <ExternalLink />
        </button>
        <hr />
        <p className="so-caption">
          资料核查于 {catalog.checkedAt}。供应商仅作尽调线索，本页不下单、不付款。
        </p>
        <button
          className="btn"
          onClick={() =>
            ask(
              '采购核验 · ' + channel.name,
              '请核验目标市场的现行官方要求与公开来源。以下仅为审核资料 ' +
                JSON.stringify(reviewRows.filter(([k]) => !['核验部门', '脱敏工单编号'].includes(k))) +
                '。区分账号所有权转让、代运营授权和广告服务，按条款给出停止、待核或送企业复审的建议，列出缺失证据和官方替代路径。不要注册、购买、付款或联系供应商。',
            )
          }
        >
          <Sparkles />
          请豆包复核
        </button>
      </aside>
    </div>
  )
}

export default function Social({ product, market, ask, open, toast, save, state = {}, update, create, go, copy, addDraft }) {
  const choice = 'channel_' + product.id + '_' + market
  const channelId = valid(state[choice], platforms.map((c) => c.id))
  const [review, setReview] = useState(false)
  const channel = platforms.find((c) => c.id === channelId)
  const key = market + '_' + channelId
  const schedule = 'schedule_' + product.id + '_' + key
  const localDraft = 'draft_' + product.id + '_' + key
  const account = 'account_' + key
  const audit = 'audit_' + key
  const write = (k, v) => update((previous) => ({ ...previous, [k]: v }))
  return (
    <div className="so-root">
      <div className="so-nav">
        <div className="so-tabs">
          {platforms.map((c) => (
            <button key={c.id} aria-label={c.name} aria-pressed={c.id === channelId} onClick={() => write(choice, c.id)}>
              <ChannelIcon id={c.id} />
              <span>{c.id === 'youtube' ? <><span className="so-youtube-name">YouTube </span>Shorts</> : c.name}</span>
            </button>
          ))}
        </div>
        <button className={'btn' + (review ? ' primary' : '')} onClick={() => setReview(!review)}>
          {review ? (
            <>
              <CalendarDays />
              返回运营
            </>
          ) : (
            <>
              <ShieldCheck />
              采购核验
            </>
          )}
        </button>
      </div>
      <div className="so-toolbar">
        <span>
          {review ? (
            <>
              <Landmark />
              {channel.name} · {markets[market]} · 采购审核
            </>
          ) : (
            <>
              {product.sku} · {markets[market]} · {profiles[channelId].label}
            </>
          )}
        </span>
        <button className="so-link" onClick={() => open(channel.console)}>
          进入 {channel.name} 后台
          <ArrowUpRight />
        </button>
      </div>
      {review ? (
        <VendorReview
          key={key}
          channel={channel}
          market={market}
          value={object(state[audit])}
          edit={(v) => write(audit, v)}
          {...{ save, open, ask, toast }}
        />
      ) : (
        <div className="so-layout">
          <Calendar
            key={schedule}
            items={object(state[schedule])}
            edit={(v) => write(schedule, v)}
            {...{ channel, product, market, save, ask, toast, create, open, go }}
          >
            {channelId === 'youtube' && (
              <ShortsDraft
                {...{ product, market, copy, addDraft, toast }}
                value={object(state[localDraft])}
                edit={(v) => write(localDraft, v)}
              />
            )}
          </Calendar>
          <Account
            key={account}
            account={object(state[account])}
            edit={(v) => write(account, v)}
            {...{ channel, toast, open, ask }}
          />
        </div>
      )}
    </div>
  )
}
