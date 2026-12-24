import { pendingLink, publicProduct } from './linkFilm.js'
import React, { useState, useEffect, useRef } from 'react'
import {
  ImagePlus,
  Box,
  Store,
  ArrowRight,
  ArrowUpRight,
  X,
  ChevronRight,
  ChevronDown,
  CalendarDays,
  Calculator,
  Clapperboard,
  Radar,
  MessageCircleMore,
  RefreshCw,
  PackageOpen,
  Plus,
  SquarePen,
  BookImage,
  FolderClock,
  MonitorDown,
  FileDown,
  FileUp,
  MessageSquareText,
} from 'lucide-react'
import { demo, localStamp, markets, locale, readImage } from './domain.js'
import { planFor } from './marketing.js'
import './home.css'

export function useRecent(host, enabled) {
  const [items, show] = useState([]),
    [error, fail] = useState(''),
    [busy, wait] = useState(false)
  const run = useRef(0)
  async function refresh() {
    if (!enabled) return
    const token = ++run.current
    wait(true)
    try {
      const app = await host
      const data = await app?.recent()
      if (token !== run.current) return
      if (!data) fail('当前版本可在豆包左侧「最近」打开原会话。')
      else {
        show(data)
        fail('')
      }
    } catch {
      if (token === run.current) fail('未读到最近会话，可从豆包左侧「最近」继续。')
    } finally {
      if (token === run.current) wait(false)
    }
  }
  useEffect(() => {
    if (!enabled) return
    refresh()
    let off,
      closed = false
    host
      .then((app) => app?.watch(refresh))
      .then((unsub) => {
        if (closed) unsub?.()
        else off = unsub
      })
      .catch(() => {})
    return () => {
      closed = true
      run.current++
      off?.()
    }
  }, [enabled])
  return { items, refresh, error, busy }
}
export function Recent({ recent, toast, go, compact = false }) {
  const { items, refresh, error, busy } = recent
  if ((compact || error?.startsWith('当前版本')) && !items.length) return null
  return (
    <section className={'recentWork' + (compact ? ' one' : '')}>
      {!compact && (
        <div className="lineHead">
          <h2>豆包会话</h2>
          <button className="more" onClick={refresh} disabled={busy}>
            <RefreshCw />
            刷新
          </button>
        </div>
      )}
      {!compact && (error || !items.length) && (
        <p className="hint">
          {error || (busy ? '正在读取最近会话…' : '把任务发给豆包后，可在这里回到原会话。')}
        </p>
      )}
      {items.slice(0, compact ? 1 : 12).map((item) => (
        <div className="recentLine" key={item.id}>
          <button
            onClick={async () => {
              try {
                await item.open()
              } catch {
                toast('请在豆包左侧「最近」打开这条会话。')
              }
            }}
          >
            <span className="chatStamp">
              <MessageSquareText />
            </span>
            <span>
              <small>
                {compact ? '接着做 · 豆包会话' : item.busy ? '进行中' : '豆包会话'}
                {item.at ? '　' + localStamp(item.at) : ''}
              </small>
              <b>{item.title}</b>
            </span>
            <span>
              继续
              <ArrowUpRight />
            </span>
          </button>
          {compact && items.length > 1 && (
            <button className="more" onClick={() => go('projects')}>
              更多
            </button>
          )}
        </div>
      ))}
    </section>
  )
}

const launchTools = [
  ['cut', '自动剪片', '上传照片或视频', Clapperboard, 'leaf'],
  ['radar', '热点雷达', '找话题和热门镜头', Radar, 'honey'],
  ['daily', '今日运营', '排期、发帖和复盘', CalendarDays, 'ocean'],
  ['store', '店铺上新', '独立站和亚马逊', Store, 'grape'],
]
function OpenFile({ load }) {
  return (
    <label className="openSnapshot" title="打开之前创建的本机项目文件">
      <FolderClock />
      打开项目
      <input
        type="file"
        aria-label="打开已有项目"
        accept=".html,.htm"
        onChange={(e) => {
          load(e.target.files[0])
          e.target.value = ''
        }}
      />
    </label>
  )
}
export function Launch({
  load,
  embedded,
  product: p,
  market,
  openTask,
  go,
  art,
  M,
  begin,
  toast,
  plan,
  latest,
  titles,
  quick,
  setQuick,
}) {
  const sample = p.id === demo.id
  const [busy, wait] = useState(false)
  const { checks, title, tasks } = planFor(plan)
  const file = useRef()
  const text = quick.name.trim()
  const linkMode = /^[a-z][a-z0-9+.-]*:\/\//i.test(text)
  const linkSaved = pendingLink(p)
  const pick = async (f) => {
    if (!f) return
    if (/\.html?$/i.test(f.name)) return load(f)
    wait(true)
    try {
      const image = await readImage(f)
      setQuick((old) => ({ ...old, image }))
    } catch (e) {
      toast(e.message)
    } finally {
      wait(false)
    }
  }
  const launch = (id) => (sample && (text || quick.image) ? submit(id) : openTask(id))
  const submit = (dest = 'ads') => {
    const link = /^[a-z][a-z0-9+.-]*:\/\//i.test(text)
    if (link && !publicProduct(text)) return toast('请用不含登录凭证的公开 HTTPS 商品链接')
    if (!text && !quick.image) {
      M({ id: 'new', next: 'ads', quick: true })
      return
    }
    if (!link && text.length > 100) return toast('请只填写商品名，其他资料可以在下一步补充。')
    begin(
      {
        name: link ? '' : text,
        url: link ? text : '',
        images: quick.image ? [quick.image] : [],
      },
      dest,
    )
  }
  const stage = sample ? null : (
    <button className="productPreview" onClick={() => M({ id: 'edit', next: 'home' })}>
      {p.images[0] ? <img src={p.images[0]} alt="当前商品" /> : <PackageOpen />}
      <small>
        <SquarePen />
        编辑商品
      </small>
    </button>
  )
  return (
    <>
      <section className={'launch' + (sample ? '' : ' productActive')}>
        <div className="begin">
          {sample ? (
            <>
              <h1>今天想推广什么？</h1>
              <p>
                {linkMode
                  ? '找图、查热点、按图建模，剪出 Shorts 和 TikTok 两版。'
                  : '贴商品链接做短片，或填品名、加图写广告。'}
              </p>
              <div
                className="starter"
                onDragOver={(e) => e.preventDefault()}
                onDrop={(e) => {
                  e.preventDefault()
                  pick(e.dataTransfer.files[0])
                }}
                onPaste={(e) => {
                  const f = e.clipboardData.files[0]
                  if (f) {
                    e.preventDefault()
                    pick(f)
                  }
                }}
              >
                <input
                  type="file"
                  ref={file}
                  accept="image/jpeg,image/png,image/webp"
                  hidden
                  onChange={(e) => {
                    pick(e.target.files[0])
                    e.target.value = ''
                  }}
                />
                {quick.image ? (
                  <button
                    className="tinyShot"
                    aria-label="移除商品图"
                    onClick={() => setQuick((o) => ({ ...o, image: '' }))}
                  >
                    <img src={quick.image} />
                    <X />
                  </button>
                ) : (
                  <button
                    aria-label="添加商品图"
                    className="addShot"
                    title="添加商品图，也可拖入或粘贴"
                    onClick={() => file.current.click()}
                  >
                    <ImagePlus />
                  </button>
                )}
                <input
                  aria-label="商品名或链接"
                  maxLength={500}
                  placeholder={quick.image ? '已附图，可补充品名' : '商品名或公开商品链接'}
                  value={quick.name}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && !e.nativeEvent.isComposing && !busy) {
                      e.preventDefault()
                      submit()
                    }
                  }}
                  onChange={(e) => setQuick((old) => ({ ...old, name: e.target.value }))}
                />
                <button className="writeFirst" onClick={() => submit()} disabled={busy}>
                  {busy ? '读图中' : linkMode ? '做短片' : '写广告'}
                  <ArrowRight />
                </button>
              </div>
              <div className="starterLinks">
                <button
                  aria-label="用我的商品"
                  onClick={() => M({ id: 'new', next: 'ads', quick: true, seed: quick })}
                >
                  <Plus />
                  完善商品资料
                </button>
                {embedded && <OpenFile load={load} />}
                <button aria-label="试写广告" onClick={() => openTask('ads')}>
                  试用示例
                  <ChevronRight />
                </button>
              </div>
            </>
          ) : (
            <>
              <button className="currentPick" onClick={() => M({ id: 'switch' })}>
                当前商品 · {markets[market]}站<ChevronDown />
              </button>
              <h1>
                {p.brand} {p.name}
              </h1>
              <p>
                {linkSaved
                  ? '链接已保存。任务进度和成片在豆包会话里查看。'
                  : p.enName || p.facts.split('\n')[0] || p.audience || '补充实物卖点，让文案更具体'}
              </p>
              <div className="returnActions">
                <button
                  className="btn primary"
                  onClick={() => openTask(linkSaved ? 'linkFilm' : latest || 'ads')}
                >
                  {linkSaved ? '用链接做短片' : latest ? '继续' + titles[latest] : '写广告文案'}
                  <ArrowRight />
                </button>
                <button className="btn" onClick={() => go('library')}>
                  <BookImage />
                  商品素材
                </button>
                <button className="btn" onClick={() => openTask('studio')}>
                  <Box />
                  3D 建模
                </button>
                <button
                  className="ico"
                  title="添加商品"
                  aria-label="添加商品"
                  onClick={() => M({ id: 'new', next: 'ads', quick: true })}
                >
                  <Plus />
                </button>
              </div>
            </>
          )}
        </div>
        {sample ? (
          <button className="ws-gif" aria-label="3D 建模" onClick={() => launch('studio')}>
            <img src={art('turn')} alt="立领夹克三维转台示意" />
            <span>
              <small>外套示意</small>
              <b>
                3D 建模 <ArrowRight />
              </b>
              <em>贴链接试做</em>
            </span>
          </button>
        ) : (
          stage
        )}
      </section>
      <section className="launchTools">
        <div className="lineHead">
          <h2>常用任务</h2>
          <button className="more" disabled={busy} onClick={() => launch('tools')}>
            全部工具
            <ChevronRight />
          </button>
        </div>
        <div>
          {launchTools.map(([id, name, sub, Icon, color]) => {
            const info =
              id === 'week' && checks.length ? title + ' · ' + checks.length + '/' + tasks.length : sub
            return (
              <button key={id} aria-label={name} disabled={busy} onClick={() => launch(id)}>
                <span className={color}>
                  <Icon />
                </span>
                <span>
                  <b>{name}</b>
                  <small>{info}</small>
                </span>
              </button>
            )
          })}
        </div>
      </section>
    </>
  )
}
export function ProgressPanel({
  embedded,
  status,
  company,
  openBrief,
  exportAll,
  load,
  portableSave,
  packing,
  hasUpdates,
}) {
  const session = status.status === 'session'
  return (
    <section className="projectPanel">
      {embedded && session && (
        <div>
          <span>
            <MessageCircleMore />
          </span>
          <div>
            <b>下次在豆包接着做</b>
            <p>核对后把商品和文案摘要发给豆包。下次在左侧「最近」打开原会话。</p>
          </div>
          <button className="btn primary" onClick={openBrief}>
            预览进度
          </button>
        </div>
      )}
      {(!session || !embedded) && (
        <div>
          <span>
            <FolderClock />
          </span>
          <div>
            <b>
              {status.status === 'error'
                ? '自动保存已暂停'
                : company
                  ? '企业项目自动保存'
                  : session
                    ? '当前浏览器无法自动保存'
                    : '本机自动保存'}
            </b>
            <p>
              {status.detail} {status.at ? localStamp(status.at) : ''}
            </p>
            {!company && <p>请用同一浏览器打开同一文件。清理网站数据、切换设备前请先保留副本。</p>}
          </div>
        </div>
      )}
      <div>
        <span>
          <MonitorDown />
        </span>
        <div>
          <b>{session ? '保留完整项目' : '另存一份可打开的副本'}</b>
          <p>
            {session ? '退出工作台后页面会重置。' : '文件包含创建副本时的内容。'}
            在同一浏览器打开这份文件，后续修改会自动保存在浏览器里。
          </p>
        </div>
        <button className="btn" disabled={packing} onClick={portableSave}>
          {session ? '创建本机项目' : '另存副本'}
        </button>
      </div>
      <OpenFile load={load} />
      <details className="oldBackup">
        <summary>旧版存档与数据备份</summary>
        <div className="row wrap">
          <label className="btn">
            <FileUp />
            导入项目
            <input
              hidden
              type="file"
              accept=".json"
              onChange={(e) => {
                load(e.target.files[0])
                e.target.value = ''
              }}
            />
          </label>
          <button className="btn" onClick={exportAll} disabled={packing}>
            <FileDown />
            {packing ? '正在整理…' : '导出项目'}
          </button>
          <small>含全部商品和运营记录，请妥善保管。</small>
        </div>
      </details>
    </section>
  )
}
