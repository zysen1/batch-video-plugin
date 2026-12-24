import React, { useRef, useState, useEffect } from 'react'
import {
  Plus,
  Film,
  ArrowRight,
  Download,
  Sparkles,
  Box,
  ArrowLeft,
  X,
  RefreshCw,
  ImagePlus,
  Music2,
  Clapperboard,
} from 'lucide-react'
import { cut } from './cutter.js'
import { demo, filmRatio, platforms, scenes } from './domain.js'
import { filmBrief, filmPlan } from './filmBrief.js'
import './workshop.css'

export function Cut({
  product: p,
  market,
  go,
  save,
  ask,
  toast,
  state,
  update,
  session,
  editProduct,
  replaceProduct,
  library,
  guide,
}) {
  const example = p.id === demo.id
  const [items, put] = useState(
    () => session.items ?? library.slice(0, example ? 3 : 8).map(([src, name]) => ({ src, name })),
  )
  const file = useRef(),
    audio = useRef(),
    job = useRef()
  const [output, show] = useState(session.result),
    [progress, set] = useState(null),
    [error, fail] = useState(''),
    [track, music] = useState(session.track)
  const busy = progress !== null
  const theme = scenes.find((s) => s.id === state.scene)
  const [style, setStyle] = useState(
    !!theme && !!session.style && (session.auto || session.useScene !== false),
  )
  const active = theme && style && items.length === 1 && items[0] === session.style
  useEffect(() => {
    if (session.auto && active) {
      session.auto = false
      session.useScene = true
      render()
    }
  }, [])
  const o = {
    seconds: 6,
    ratio: '9:16',
    plainChannel: 'tiktok',
    fill: false,
    dark: false,
    sound: true,
    energy: true,
    signature: (session.recipe?.brand || p.brand || '').slice(0, 32),
    label: (p.enName || p.brand || (/^(待识别商品|新商品)/.test(p.name) ? '' : p.name)).slice(0, 52),
    cta: { DE: 'Mehr erfahren', JP: '詳しく見る' }[market] || 'See details',
    ...state,
  }
  useEffect(() => () => job.current?.abort(), [])
  function clear() {
    if (session.result) URL.revokeObjectURL(session.result.url)
    session.result = null
    session.plan = null
    show(null)
    fail('')
  }
  function change(patch) {
    clear()
    update({ ...o, ...patch })
  }
  function replace(arr) {
    for (const item of items) if (item.file && !arr.includes(item)) URL.revokeObjectURL(item.src)
    session.items = arr
    put(arr)
    clear()
  }
  function choose(files) {
    if (busy || !files.length) return
    const added = [...files].filter(
      (f) =>
        /^(video\/(mp4|webm|quicktime)|image\/(jpeg|webp|png))$/.test(f.type) &&
        f.size <= 250 * 1024 ** 2 &&
        f.size,
    )
    if (!added.length) return toast('请选择 JPG、PNG、WebP 或视频，单个文件不超过 250 MB')
    const prev = example && !session.items && !p.images.length ? [] : items
    const inputs = added.slice(0, 8 - prev.length)
    replace([
      ...prev,
      ...inputs.map((f) => ({
        name: f.name,
        file: f,
        src: URL.createObjectURL(f),
        video: f.type.startsWith('video/'),
      })),
    ])
    if (example && !prev.length) change({ label: '' })
    if (inputs.length !== files.length)
      toast('已加入 ' + inputs.length + ' 份。最多 8 份，超大或不支持的格式已跳过')
  }
  async function render() {
    const controller = new AbortController()
    job.current = controller
    set(0)
    clear()
    try {
      const blob = await cut(items, { ...o, track, scene: active ? theme.id : '' }, controller.signal, set)
      controller.signal.throwIfAborted()
      const result = {
        blob,
        url: URL.createObjectURL(blob),
        ext: blob.type.split(';')[0].split('/')[1],
        madeAt: new Date().toISOString(),
      }
      session.result = result
      show(result)
    } catch (e) {
      if (!controller.signal.aborted) fail(e.message + '。可以移除该素材，或交给豆包精剪。')
    } finally {
      set(null)
    }
  }
  const currentScene = active ? theme : null
  const plan = output && filmPlan(o, output, currentScene, session.source)
  function schedule() {
    if (!plan) return
    if (example && items.some((v) => v.file)) return replaceProduct()
    session.plan = plan
    go('daily')
  }
  function request(search) {
    if (example && items.some((i) => i.file)) return replaceProduct()
    const { text, labelImage } = filmBrief({
      options: o,
      market,
      theme: currentScene,
      source: session.source,
      recipe: session.recipe,
      hasModel: items.some((item) => item.frames?.length),
      search,
      customMusic: !!track,
    })
    ask(search ? '找配景并剪片' : '用本地素材精剪', text, true, labelImage)
  }
  const first = items[0]
  return (
    <>
      {active && guide}
      <section className="ws-cut" data-ready={!!output}>
        <div className="ws-stage">
          <div
            className={'ws-view ' + (o.dark ? 'ws-night' : '')}
            style={{ aspectRatio: o.ratio.replace(':', '/') }}
          >
            {output ? (
              <video key={output.url} controls playsInline loop src={output.url} aria-label="成片预览" />
            ) : first ? (
              <>
                {first.video ? (
                  <video
                    src={first.src}
                    muted
                    playsInline
                    style={{ objectFit: o.fill ? 'cover' : 'contain' }}
                  />
                ) : (
                  <img alt="首镜" src={first.src} style={{ objectFit: o.fill ? 'cover' : 'contain' }} />
                )}
                {o.label && <span>{o.label}</span>}
              </>
            ) : (
              <button disabled={busy} onClick={() => file.current.click()}>
                <ImagePlus />
                添加素材
              </button>
            )}
            {busy && (
              <div role="status">
                <b>{progress}%</b>正在剪辑<button onClick={() => job.current.abort()}>取消</button>
              </div>
            )}
          </div>
          <small>
            {output
              ? output.ext.toUpperCase() + ' · ' + (output.blob.size / 1048576).toFixed(1) + ' MB'
              : first
                ? '首镜预览 · ' + (example && !session.items ? '示例商品' : first.name)
                : '添加一张照片就能剪片'}
          </small>
        </div>
        <div className="ws-form">
          <fieldset disabled={busy}>
            {theme && session.style && (
              <div className="ws-path">
                <button type="button" onClick={() => go('creative')}>
                  重新选场景
                </button>
                {active ? (
                  <>
                    <b>
                      {theme.title} · {platforms[session.source?.channel] || '合成'}
                    </b>
                    <button
                      onClick={() => {
                        session.useScene = false
                        setStyle(false)
                        clear()
                      }}
                    >
                      去掉场景
                    </button>
                  </>
                ) : (
                  <button
                    onClick={() => {
                      session.useScene = true
                      setStyle(true)
                      replace([session.style])
                    }}
                  >
                    只用{theme.title}与商品
                  </button>
                )}
              </div>
            )}
            <div className="ws-head">
              <h2>镜头顺序</h2>
              <button onClick={() => go('studio')}>
                <Box />
                3D 建模
              </button>
              <button onClick={() => request(true)}>
                <Sparkles />
                豆包找素材
              </button>
            </div>
            <div
              className="ws-strip"
              onDragOver={(e) => e.preventDefault()}
              onDrop={(e) => {
                e.preventDefault()
                choose(e.dataTransfer.files)
              }}
            >
              <input
                type="file"
                hidden
                multiple
                ref={file}
                aria-label="选择剪辑素材"
                accept="image/jpeg,image/png,image/webp,video/mp4,video/webm,video/quicktime"
                onChange={(e) => {
                  choose(e.target.files)
                  e.target.value = ''
                }}
              />
              {items.map((v, i) => (
                <div key={v.src.slice(-22) + i} title={v.name}>
                  {v.video ? <video src={v.src} muted playsInline /> : <img src={v.src} alt={v.name} />}
                  <i>{i + 1}</i>
                  {i > 0 && (
                    <button
                      aria-label={'前移镜头 ' + (i + 1)}
                      onClick={() => {
                        let a = [...items]
                        ;[a[i], a[i - 1]] = [a[i - 1], a[i]]
                        replace(a)
                      }}
                    >
                      <ArrowLeft />
                    </button>
                  )}
                  <button
                    aria-label={'移除镜头 ' + (i + 1)}
                    onClick={() => replace(items.filter((x) => x !== v))}
                  >
                    <X />
                  </button>
                </div>
              ))}
              {items.length < 8 && (
                <button className="ws-add" onClick={() => file.current.click()}>
                  <Plus />
                  {items.length ? '加素材' : '选图片或视频'}
                </button>
              )}
            </div>
            <div className="ws-hint">
              <span>
                {example && !session.items
                  ? '选择自己的图或视频，会替换示例镜头。'
                  : '拖入图片或视频，最多 8 份。原声静音。加入新镜头后改用普通剪辑。'}
              </span>
              {library.length > 0 && (
                <button
                  onClick={() => {
                    replace(library.slice(0, 8).map(([src, name]) => ({ src, name })))
                    change({ label: p.enName || p.name })
                  }}
                >
                  重载{example ? '示例' : '商品图'}
                </button>
              )}
            </div>
            <div className={active ? 'ws-fields' : 'ws-text'}>
              {!active && (
                <label>
                  渠道
                  <select
                    aria-label="成片渠道"
                    value={o.plainChannel}
                    onChange={(e) => {
                      const plainChannel = e.target.value
                      change({ plainChannel, ratio: filmRatio(plainChannel, o.ratioByChannel) })
                    }}
                  >
                    {Object.entries(platforms).map(([id, name]) => (
                      <option key={id} value={id}>
                        {name}
                      </option>
                    ))}
                  </select>
                </label>
              )}
              <label>
                画幅
                <select
                  aria-label="成片画幅"
                  value={o.ratio}
                  onChange={(e) => {
                    const ratio = e.target.value
                    const channel = active ? session.source?.channel : o.plainChannel
                    change({ ratio, ratioByChannel: { ...o.ratioByChannel, [channel]: ratio } })
                  }}
                >
                  <option value="9:16">9∶16 竖屏</option>
                  <option value="1:1">1∶1 方形</option>
                  <option value="16:9">16∶9 横屏</option>
                </select>
              </label>
              <label>
                片长
                <select
                  aria-label="成片时长"
                  value={o.seconds}
                  onChange={(e) => change({ seconds: +e.target.value })}
                >
                  {[6, 10, 15].map((t) => (
                    <option key={t} value={t}>
                      {t} 秒
                    </option>
                  ))}
                </select>
              </label>
              {active ? (
                <label>
                  动效风格
                  <select
                    aria-label="动效风格"
                    value={o.energy === false ? 'simple' : 'vivid'}
                    onChange={(e) => change({ energy: e.target.value === 'vivid' })}
                  >
                    <option value="vivid">炫彩</option>
                    <option value="simple">简约</option>
                  </select>
                </label>
              ) : (
                <label>
                  构图
                  <select
                    aria-label="构图"
                    value={o.fill ? 'fill' : o.dark ? 'dark' : 'light'}
                    onChange={(e) =>
                      change({ fill: e.target.value === 'fill', dark: e.target.value === 'dark' })
                    }
                  >
                    <option value="light">浅色留白</option>
                    <option value="dark">深色留白</option>
                    <option value="fill">裁切铺满</option>
                  </select>
                </label>
              )}
            </div>
            <div className="ws-text">
              <label>
                画面标题
                <input
                  maxLength={52}
                  value={o.label}
                  placeholder="留空则隐藏"
                  onChange={(e) => change({ label: e.target.value })}
                />
              </label>
              <label>
                结尾引导
                <input
                  maxLength={42}
                  value={o.cta}
                  placeholder="留空则隐藏"
                  onChange={(e) => change({ cta: e.target.value })}
                />
              </label>
            </div>
            {active && (
              <div className={o.energy === false ? 'ws-hook' : 'ws-text'}>
                <label>
                  开头字幕
                  <input
                    value={o.hook || ''}
                    maxLength={56}
                    placeholder="留空则隐藏"
                    onChange={(e) => change({ hook: e.target.value })}
                  />
                </label>
                {o.energy !== false && (
                  <label>
                    品牌名
                    <input
                      value={o.signature || ''}
                      maxLength={32}
                      placeholder="留空则隐藏"
                      onChange={(e) => change({ signature: e.target.value })}
                    />
                  </label>
                )}
              </div>
            )}
            <div className="ws-audio">
              <label>
                <input
                  type="checkbox"
                  checked={o.sound}
                  onChange={(e) => change({ sound: e.target.checked })}
                />
                {track ? track.name : '原创节拍'}
              </label>
              <input
                hidden
                type="file"
                aria-label="导入音频"
                ref={audio}
                accept="audio/*"
                onChange={(e) => {
                  const f = e.target.files[0]
                  e.target.value = ''
                  if (!f) return
                  if (f.size > 25 * 1024 * 1024) return toast('音频请小于 25 MB')
                  session.track = f
                  music(f)
                  change({ sound: true })
                }}
              />
              <button onClick={() => audio.current.click()}>
                <Music2 />
                自选音乐
              </button>
              {track && (
                <button
                  onClick={() => {
                    session.track = null
                    music(null)
                    clear()
                  }}
                >
                  移除音乐
                </button>
              )}
            </div>
            {error && <p role="alert">{error}</p>}
            <div className="ws-actions">
              {output ? (
                <>
                  <button
                    className="btn primary"
                    onClick={async () =>
                      save(plan.filename, output.blob.type, await output.blob.arrayBuffer())
                    }
                  >
                    <Download />
                    保存 {output.ext.toUpperCase()}
                  </button>
                  <button className="btn" onClick={schedule}>
                    {example && items.some((v) => v.file) ? '添加我的商品' : '安排发布'}
                    <ArrowRight />
                  </button>
                </>
              ) : (
                <button className="btn primary" disabled={!first} onClick={render}>
                  <Clapperboard />
                  {busy ? '剪辑中…' : '自动剪片 · ' + o.seconds + ' 秒'}
                </button>
              )}
              <button className="textBtn" onClick={() => request(false)}>
                交给豆包精剪
              </button>
            </div>
          </fieldset>
          <p className="ws-note">
            素材和成片只在本次打开时保留，请及时保存。精剪需向豆包另行提供视频或目录。
          </p>
        </div>
      </section>
    </>
  )
}
