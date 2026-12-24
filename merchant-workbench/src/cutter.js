import { sceneFrame } from './motion.js'
import { kineticFrame } from './kinetic.js'
import { Muxer, ArrayBufferTarget } from 'mp4-muxer'

const FPS = 24,
  RATE = 48000
const tick = (ms = 0) => new Promise((r) => setTimeout(r, ms))
const clamp = (x, a, b) => Math.min(b, Math.max(a, x))
function observe(node, event, start, signal) {
  return new Promise((ok, no) => {
    const clear = () => {
        clearTimeout(timer)
        node.removeEventListener(event, done)
        node.removeEventListener('error', fail)
        signal.removeEventListener('abort', fail)
      },
      done = () => {
        clear()
        ok()
      },
      fail = () => {
        clear()
        no(Error('无法解码这份素材，请换用 JPG、PNG 或 H.264 视频'))
      }
    const timer = setTimeout(fail, 14000)
    node.addEventListener(event, done)
    node.addEventListener('error', fail)
    signal.addEventListener('abort', fail)
    try {
      start()
    } catch (e) {
      fail()
    }
  })
}
async function source(item, signal) {
  if (item.frames) return { frames: await Promise.all(item.frames.map((src) => source({ src }, signal))) }
  if (!item.video) {
    const el = new Image()
    await observe(el, 'load', () => (el.src = item.src), signal)
    return el
  }
  const el = document.createElement('video')
  el.muted = true
  el.playsInline = true
  el.preload = 'auto'
  await observe(el, 'loadeddata', () => (el.src = item.src), signal)
  if (!Number.isFinite(el.duration) || el.duration <= 0)
    throw Error('视频时长无法识别，请换用本机可播放的 MP4')
  return el
}
function title(ctx, str, x, y, size, max) {
  if (!str) return
  const font = () => (ctx.font = '650 ' + size + 'px -apple-system,system-ui,sans-serif')
  font()
  while (size > 17 && ctx.measureText(str).width > max) {
    size--
    font()
  }
  ctx.textAlign = 'center'
  ctx.textBaseline = 'middle'
  ctx.fillText(str, x, y, max)
}
const unitPhase = (x) => clamp(x, 0, 1)
async function paint(ctx, list, o, t, signal) {
  const { width: w, height: h } = ctx.canvas,
    size = Math.min(w, h),
    count = o.plates ? 1 : list.length === 1 && !list[0].frames && !list[0].videoWidth ? 3 : list.length
  const pos = (t / o.seconds) * count,
    n = Math.floor(pos),
    u = pos - n,
    d = o.seconds / count
  let frame = list[n % list.length]
  const spin = !!frame.frames,
    detail = count === 3 && list.length === 1 && n === 1
  if (spin) frame = frame.frames[Math.min(frame.frames.length - 1, Math.floor(u * frame.frames.length))]
  if (frame.videoWidth) {
    const length = frame.duration,
      remain = Math.max(0, length - 0.055)
    const at = clamp((length > d ? (length - d) * 0.22 : 0) + u * Math.min(d, remain), 0, remain)
    if (Math.abs(frame.currentTime - at) > 0.002)
      await observe(frame, 'seeked', () => (frame.currentTime = at), signal)
  }
  if (o.plates) {
    const start = o.scene === 'rocket' ? 2.32 : 1.04
    const v = unitPhase(((t / o.seconds) * 6 - start) / (o.scene === 'rocket' ? 2.62 : 2.94))
    const layer = list[0].frames
    sceneFrame(ctx, o.plates, layer ? layer[Math.round(v * (layer.length - 1))] : frame, o, t, w, h)
  } else {
    const sw = frame.videoWidth || frame.naturalWidth,
      sh = frame.videoHeight || frame.naturalHeight
    if (!sw || !sh) throw Error('这张素材没有画面，请重新选择')
    const moving = spin || frame.videoWidth
    const zoom = moving ? 1 : (detail ? 1.32 : 1) * (1 + (n % 2 ? 1 - u : u) * 0.073)
    const hasLabel = o.label.trim() || o.cta.trim()
    const s = o.fill ? Math.max(w / sw, h / sh) : Math.min(w / sw, (h * (hasLabel ? 0.79 : 0.98)) / sh)
    const dw = sw * s * zoom,
      dh = sh * s * zoom
    ctx.fillStyle = o.dark ? '#192c2b' : '#f1f2ed'
    ctx.fillRect(0, 0, w, h)
    ctx.save()
    if (!o.fill && !spin && (dw < w * 0.98 || dh < h * 0.58)) {
      ctx.filter = 'blur(40px)'
      ctx.globalAlpha = 0.21
      const b = Math.max(w / sw, h / sh) * 1.18
      ctx.drawImage(frame, (w - sw * b) / 2, (h - sh * b) / 2, sw * b, sh * b)
      ctx.filter = 'none'
      ctx.globalAlpha = 1
    }
    const intro = Math.max(0, 1 - u * d * 4)
    const y = (h - dh) / 2 - (hasLabel && !o.fill ? 0.055 * h : 0) + (spin ? 0 : intro ** 3 * size * 0.055)
    ctx.drawImage(frame, (w - dw) / 2, y, dw, dh)
    ctx.restore()
  }
  if (o.plates && o.energy !== false) {
    kineticFrame(ctx, o, t, w, h, o.pulses?.[Math.floor(t * FPS)] || 0)
    return
  }
  const end = !!o.cta && t >= o.seconds - Math.min(2.5, o.seconds * 0.29)
  const str = (
    end
      ? o.cta
      : o.plates && (t / o.seconds) * 6 < (o.scene === 'rocket' ? 2.32 : 1.04)
        ? o.hook || ''
        : o.label
  ).trim()
  if (str) {
    const cx = w / 2,
      cy = h * 0.831
    ctx.save()
    ctx.font = '650 ' + size * 0.049 + 'px -apple-system,system-ui,sans-serif'
    const rw = Math.min(w * 0.85, ctx.measureText(str).width + size * 0.105),
      rh = size * 0.106
    ctx.fillStyle = end ? '#d6f880' : 'rgba(11,26,24,.88)'
    ctx.beginPath()
    ctx.roundRect(cx - rw / 2, cy - rh / 2, rw, rh, rh / 2)
    ctx.fill()
    ctx.fillStyle = end ? '#102a20' : 'white'
    title(ctx, str, cx, cy, Math.round(size * 0.049), rw - size * 0.088)
    ctx.restore()
  }
}
async function soundtrack(o, seconds) {
  if (!o.sound) return null
  const embedded = window.MERCHANT_ART?.burst
  if (!o.track && !embedded) return null
  const Offline = globalThis.OfflineAudioContext || globalThis.webkitOfflineAudioContext
  if (!Offline) throw Error('当前窗口无法解码音乐，请关闭配乐后再试')
  try {
    const offline = new Offline(1, Math.round(seconds * RATE), RATE)
    const bytes = o.track
      ? await o.track.arrayBuffer()
      : Uint8Array.from(atob(embedded), (char) => char.charCodeAt(0)).buffer
    const decoded = await offline.decodeAudioData(bytes)
    const player = offline.createBufferSource()
    player.buffer = decoded
    player.loop = decoded.duration < seconds
    player.connect(offline.destination)
    player.start(0)
    const mix = await offline.startRendering()
    const samples = mix.getChannelData(0)
    // Fade only the clip boundaries. No generated music or effects.
    for (let i = 0; i < samples.length; i++) {
      samples[i] *= Math.min(1, i / 700, (samples.length - 1 - i) / (RATE * 0.17))
    }
    return samples
  } catch {
    throw Error(
      o.track ? '无法读取自选音轨，请更换音乐文件或关闭配乐' : '随附音轨未能解码，请关闭配乐后再试',
    )
  }
}

// A transient envelope from the decoded file drives the accent marks. It is
// indexed by frame so seeking and both video encoders produce identical cues.
function transients(samples) {
  const stride = RATE / FPS
  const cues = new Float32Array(Math.ceil(samples.length / stride))
  let average = 0,
    pulse = 0
  for (let n = 0; n < cues.length; n++) {
    let power = 0
    for (let i = n * stride; i < Math.min(samples.length, (n + 1) * stride); i++) power += samples[i] ** 2
    const level = Math.sqrt(power / stride)
    pulse = Math.max(pulse * 0.67, unitPhase((level - average) / Math.max(0.018, average)))
    cues[n] = pulse
    average = average * 0.77 + level * 0.23
  }
  return cues
}
async function encode(canvas, draw, o, sound, signal) {
  const { width, height } = canvas,
    video = {
      codec: 'avc1.42001f',
      width,
      height,
      bitrate: 3400000,
      framerate: FPS,
      avc: { format: 'avc' },
    },
    audio = { codec: 'mp4a.40.2', numberOfChannels: 1, sampleRate: RATE, bitrate: 96000 }
  if (
    !globalThis.VideoEncoder ||
    !(await VideoEncoder.isConfigSupported(video)).supported ||
    (sound && (!globalThis.AudioEncoder || !(await AudioEncoder.isConfigSupported(audio)).supported))
  )
    return null
  let fault
  const mux = new Muxer({
    target: new ArrayBufferTarget(),
    video: { codec: 'avc', width, height },
    ...(sound ? { audio: { codec: 'aac', numberOfChannels: 1, sampleRate: RATE } } : {}),
    fastStart: 'in-memory',
    firstTimestampBehavior: 'offset',
  })
  const error = (e) => (fault = e)
  const ve = new VideoEncoder({ output: (chunk, meta) => mux.addVideoChunk(chunk, meta), error })
  let ae
  try {
    ve.configure(video)
    if (sound) {
      ae = new AudioEncoder({ output: (chunk, meta) => mux.addAudioChunk(chunk, meta), error })
      ae.configure(audio)
      for (let i = 0; i < sound.length; i += 1024) {
        const data = sound.subarray(i, i + 1024)
        const frame = new AudioData({
          format: 'f32',
          sampleRate: RATE,
          numberOfChannels: 1,
          numberOfFrames: data.length,
          timestamp: Math.round((i * 1e6) / RATE),
          data,
        })
        ae.encode(frame)
        frame.close()
      }
      await ae.flush()
    }
    for (let i = 0; i < o.seconds * FPS; i++) {
      await draw(i / FPS)
      const frame = new VideoFrame(canvas, {
        timestamp: Math.round((i * 1e6) / FPS),
        duration: Math.round(1e6 / FPS),
      })
      ve.encode(frame, { keyFrame: i % (FPS * 2) === 0 })
      frame.close()
      if (i % 6 === 0) await tick()
      while (ve.encodeQueueSize > 8 && !fault && !signal.aborted) await tick(5)
      if (fault) throw fault
    }
    await ve.flush()
    mux.finalize()
    return new Blob([mux.target.buffer], { type: 'video/mp4' })
  } finally {
    if (ve.state !== 'closed') ve.close()
    if (ae && ae.state !== 'closed') ae.close()
  }
}
async function record(canvas, draw, o, sound, ac, signal) {
  const type = ['video/mp4', 'video/webm;codecs=vp8,opus', 'video/webm'].find((t) =>
    globalThis.MediaRecorder?.isTypeSupported(t),
  )
  if (!type || !canvas.captureStream) throw Error('此版本无法直接编码，请使用下方「交给豆包精剪」')
  const stream = canvas.captureStream(FPS),
    parts = []
  let player, rec
  try {
    if (sound) {
      if (ac?.state !== 'running') throw Error('声音未获允许，请关闭配乐后再试')
      const buf = ac.createBuffer(1, sound.length, RATE)
      buf.copyToChannel(sound, 0)
      player = ac.createBufferSource()
      player.buffer = buf
      const dest = ac.createMediaStreamDestination()
      player.connect(dest)
      stream.addTrack(dest.stream.getAudioTracks()[0])
    }
    rec = new MediaRecorder(stream, { mimeType: type, videoBitsPerSecond: 3400000 })
    rec.ondataavailable = (e) => {
      if (e.data.size) parts.push(e.data)
    }
    let failed = false
    const result = new Promise((resolve) => {
      rec.onstop = resolve
      rec.onerror = () => {
        failed = true
        resolve()
      }
    })
    await draw(0)
    rec.start()
    player?.start()
    const start = performance.now()
    for (let i = 1; i < o.seconds * FPS;) {
      await tick(Math.max(0, start + (i * 1000) / FPS - performance.now()))
      if (failed || signal.aborted) throw Error('录制已停止')
      await draw(i / FPS)
      i = Math.max(i + 1, Math.floor(((performance.now() - start) * FPS) / 1000))
    }
    await tick(Math.max(0, start + o.seconds * 1000 - performance.now()))
    rec.stop()
    await result
    if (!parts.length || failed) throw Error('录制失败，试试缩短时长或关闭配乐')
    return new Blob(parts, { type: type.split(';')[0] })
  } finally {
    if (rec?.state === 'recording') rec.stop()
    player?.disconnect()
    stream.getTracks().forEach((x) => x.stop())
  }
}
export async function cut(items, o, signal, progress) {
  const list = [],
    canvas = document.createElement('canvas')
  const ac = o.sound && globalThis.AudioContext ? new AudioContext() : null
  if (ac) ac.resume().catch(() => {})
  try {
    ;[canvas.width, canvas.height] = { '9:16': [720, 1280], '1:1': [900, 900], '16:9': [1280, 720] }[
      o.ratio
    ]
    const ctx = canvas.getContext('2d', { alpha: false })
    for (const item of items) {
      signal.throwIfAborted()
      list.push(await source(item, signal))
    }
    if (o.scene) {
      const gallery = window.MERCHANT_ART
      const urls = o.scene === 'rocket' ? gallery.launch : [gallery[o.scene]]
      o.plates = await Promise.all(urls.map((src) => source({ src }, signal)))
    }
    const sound = await soundtrack(o, o.seconds)
    if (sound && o.plates && o.energy !== false) o.pulses = transients(sound)
    const draw = async (t) => {
      signal.throwIfAborted()
      await paint(ctx, list, o, t, signal)
      progress(Math.max(1, Math.round((99 * t) / o.seconds)))
    }
    let blob
    try {
      blob = await encode(canvas, draw, o, sound, signal)
    } catch (err) {
      signal.throwIfAborted()
      if (err.message.includes('素材')) throw err
    }
    if (!blob) blob = await record(canvas, draw, o, sound, ac, signal)
    if (!blob.size) throw Error('编码未完成')
    return blob
  } finally {
    for (const el of list)
      if (el.tagName === 'VIDEO') {
        el.removeAttribute('src')
        el.load()
      }
    canvas.width = 0
    ac?.close().catch(() => {})
  }
}
