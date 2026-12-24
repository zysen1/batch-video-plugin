import React, { useEffect, useState } from 'react'
import { ArrowUpRight, ChevronDown, RefreshCw, Radio, RotateCw, Sparkles, X } from 'lucide-react'
import { markets } from './domain.js'
import {
  interests,
  lookup,
  isFresh,
  manualTopic,
  refreshInterval,
  savedInterest,
  verification,
} from './live.js'
import './live.css'

const pad = (n) => String(n).padStart(2, '0')
const stamp = (iso) => {
  const d = new Date(iso)
  return (
    [pad(d.getMonth() + 1), pad(d.getDate())].join('/') + ' ' + pad(d.getHours()) + ':' + pad(d.getMinutes())
  )
}
function Source({ item, open }) {
  const social = item.kind === 'social'
  const desc = social ? '话题起始' : '视频发布'
  const origin = social
    ? 'Bluesky 全球话题'
    : item.market === 'GLOBAL'
      ? 'Dailymotion 全球检索'
      : 'Dailymotion ' + markets[item.market] + '榜单'
  const detail = [
    item.title,
    origin,
    item.metric,
    desc + ' ' + stamp(item.published_at),
    '抓取 ' + stamp(item.fetched_at),
    '本机时间，事件发生日期待核实',
  ]
    .filter(Boolean)
    .join('\n')
  return (
    <button
      className="live-source"
      onClick={() => open(item.url)}
      title={detail}
      aria-label={'查看原始来源 ' + detail}
    >
      <span className="live-headline">
        <b>{item.category}</b>
        <span dir="auto">{item.title}</span>
        <ArrowUpRight />
      </span>
      <span className="live-byline" title="本机时间，事件日期待核实">
        <span>{origin}</span>
        <span>
          {social ? '话题起始' : '视频发布'}{' '}
          <time dateTime={item.published_at}>{stamp(item.published_at)}</time>
        </span>
        <span>
          抓取 <time dateTime={item.fetched_at}>{stamp(item.fetched_at)}</time>
        </span>
        <span>事件日期待核实</span>
      </span>
    </button>
  )
}

function Manual({ market, choose, close }) {
  const [value, setValue] = useState('')
  const topic = manualTopic(value, market)
  const apply = () => {
    if (topic) choose(topic.scene, topic)
  }
  return (
    <div className="live-strip live-manual">
      <div className="live-input">
        <input
          autoFocus
          autoComplete="off"
          aria-label="热点标题或画面描述"
          aria-describedby="live-result"
          placeholder="粘贴社媒标题，或输入「火箭回收」"
          maxLength={300}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.nativeEvent.isComposing) return
            if (e.key === 'Escape') close()
            if (e.key === 'Enter') apply()
          }}
        />
        <span role="status" id="live-result">
          {topic ? (
            <>
              <b>{topic.category}</b> · 商家提供，事件未核实
            </>
          ) : value.trim() ? (
            '未匹配。请描述画面，如飞车漂移、蹦极、海浪或露营'
          ) : (
            '仅在本机匹配，不打开链接。请勿粘贴账号资料'
          )}
        </span>
      </div>
      <div className="live-actions">
        <button className="live-do" title={topic?.idea} disabled={!topic} onClick={apply}>
          做同款
        </button>
        <button title="返回公开线索" aria-label="返回公开线索" onClick={close}>
          <X />
        </button>
      </div>
    </div>
  )
}

function Signals({ market, interest, setInterest, ask, open, choose, go }) {
  const [report, setReport] = useState(null)
  const [busy, setBusy] = useState(true)
  const [manual, setManual] = useState(0)
  const [index, setIndex] = useState(0)
  const [custom, setCustom] = useState(false)
  const [, recheck] = useState(0)
  useEffect(() => {
    let active = true,
      pending = false,
      last = 0
    const load = async (force = false) => {
      if (pending) return
      pending = true
      setBusy(true)
      try {
        const result = await lookup(market, interest, force)
        if (active) {
          setReport(result)
          setIndex(0)
        }
      } catch {
        if (active) setReport({ items: [], unavailable: true })
      } finally {
        pending = false
        last = Date.now()
        if (active) setBusy(false)
      }
    }
    function check() {
      if (document.hidden) return
      recheck((n) => n + 1)
      if (Date.now() - last >= refreshInterval) void load()
    }
    void load(manual > 0)
    const timer = setInterval(check, 60000)
    document.addEventListener('visibilitychange', check)
    return () => {
      active = false
      clearInterval(timer)
      document.removeEventListener('visibilitychange', check)
    }
  }, [market, interest, manual])

  const items = (report?.items || []).filter((item) => isFresh(item))
  const item = items.length ? items[index % items.length] : null
  const refresh = () => setManual((n) => n + 1)
  const verify = () => ask('查证公开热点', verification(market, interest, item))
  const message = busy
    ? '正在查找公开线索…'
    : report?.unavailable
      ? '暂时连不上来源'
      : report?.partial
        ? '来源不全，暂无新线索'
        : '近 72 小时暂无匹配'
  const statusTitle = report?.partial
    ? '部分来源暂时不可用。可刷新或交给豆包联网查证。'
    : '仅展示近 72 小时内发布的视频或出现的话题，时间按本机显示。'
  if (custom) return <Manual {...{ market, choose }} close={() => setCustom(false)} />
  return (
    <div className={'live-strip' + (item ? ' live-found' : '')} aria-busy={busy}>
      <div className="live-lead">
        <button title="打开热点雷达" aria-label="打开热点雷达" onClick={() => go('radar')}>
          <Radio />
          <span>热点线索</span>
        </button>
        <label>
          {interests[interest]}
          <ChevronDown />
          <select value={interest} aria-label="关注领域" onChange={(e) => setInterest(e.target.value)}>
            {Object.entries(interests).map(([key, name]) => (
              <option key={key} value={key}>
                {name}
              </option>
            ))}
          </select>
        </label>
      </div>
      {item ? (
        <Source item={item} open={open} />
      ) : (
        <span className="live-empty" role="status" title={statusTitle}>
          {message}
        </span>
      )}
      <div className="live-actions">
        <button
          title="刷新公开线索"
          aria-label="刷新热点"
          className="live-refresh"
          onClick={refresh}
          disabled={busy}
        >
          <RefreshCw />
        </button>
        {item && items.length > 1 && (
          <button
            onClick={() => setIndex((n) => (n + 1) % items.length)}
            title={'共 ' + items.length + ' 条线索'}
          >
            <RotateCw />
            换一条
          </button>
        )}
        <button className="live-enter" onClick={() => setCustom(true)} title="用自己的标题或画面描述做同款">
          粘贴热点
        </button>
        <button
          className="live-ask"
          aria-label="豆包联网查证"
          onClick={verify}
          title="请豆包核对原始来源和事件日期"
        >
          <Sparkles />
          <span>豆包</span>查证
        </button>
        {item && (
          <button
            className="live-do"
            title={item.idea}
            onClick={() => (isFresh(item) ? choose(item.scene, item) : refresh())}
          >
            做同款
          </button>
        )}
      </div>
    </div>
  )
}

export default function Live({ market, ask, open, go, choose, state, update }) {
  const [local, setLocal] = useState({})
  const interest = savedInterest(update ? state : local[market])
  function setInterest(next) {
    if (update) update({ interest: next })
    else setLocal((prev) => ({ ...prev, [market]: { interest: next } }))
  }
  return (
    <section className="live-root" aria-label="公开热点线索">
      <Signals key={market + interest} {...{ market, interest, setInterest, ask, open, go, choose }} />
    </section>
  )
}
