// Optical titles for the five scene timelines. The text comes exclusively
// from the merchant's editable fields. The middle of the frame stays clear.
const themes = {
  rocket: { color: '#81f5ff', glow: '#6577ff', shadow: '#040824', skew: -0.055 },
  splash: { color: '#9fffff', glow: '#1ec1e9', shadow: '#002746', skew: 0 },
  camp: { color: '#ffdb8a', glow: '#ff9841', shadow: '#25121a', skew: 0 },
  dive: { color: '#adffda', glow: '#0ec798', shadow: '#062926', skew: -0.035 },
  drift: { color: '#ffbc57', glow: '#ff6b23', shadow: '#260f16', skew: -0.145 },
}
const unit = (x) => Math.max(0, Math.min(1, x))
function smooth(x) {
  const p = unit(x)
  return p * p * (3 - 2 * p)
}
const arrive = (x) => 1 - (1 - unit(x)) ** 4
const clean = (str) =>
  String(str || '')
    .trim()
    .replace(/\s+/g, ' ')
const sans = '"Arial Black","Helvetica Neue","Arial",system-ui,sans-serif'
function face(c, size, serif = false) {
  c.font = serif
    ? 'italic 700 ' + size + 'px Georgia,"Times New Roman",serif'
    : '900 ' + size + 'px ' + sans
  c.letterSpacing = (serif ? -0.033 : -0.024) * size + 'px'
}

// Prefer real word boundaries. Japanese and Chinese can break between glyphs.
function split(c, str, force) {
  const words = str.split(' ')
  const separated = words.length > 1
  const parts = separated ? words : Array.from(str)
  if (!separated && !/[\u3040-\u30ff\u3400-\u9fff]/u.test(str)) return [str]
  if (!force || parts.length < 2) return [str]
  let best = Infinity,
    result = [str]
  for (let i = 1; i < parts.length; i++) {
    const left = parts.slice(0, i).join(separated ? ' ' : '')
    const right = parts.slice(i).join(separated ? ' ' : '')
    if (/^[!?,.。！？、：]/u.test(right)) continue
    const a = c.measureText(left).width,
      b = c.measureText(right).width
    const penalty = Math.max(a, b) + 0.12 * Math.abs(a - b) + (right.length === 1 ? 30 : 0)
    if (penalty < best) {
      best = penalty
      result = [left, right]
    }
  }
  return result
}

function layout(c, text, maxWidth, maxHeight, preferred, serif, stack) {
  face(c, 100, serif)
  const measure = (str) => c.measureText(str).width * 0.01
  const lines = split(c, text, stack || measure(text) * preferred > maxWidth * 1.15)
  const widest = Math.max(...lines.map(measure), 0.1)
  const size = Math.min(preferred, maxWidth / widest, maxHeight / (0.92 * lines.length))
  face(c, size, serif)
  return { lines, size, span: Math.max(...lines.map((str) => c.measureText(str).width)) }
}

function bar(c, x, y, w, h, color) {
  c.fillStyle = color
  c.fillRect(x, y, w, h)
}

function wordmark(c, brand, q) {
  if (!brand) return
  const { w, h, s, u, pulse, theme, id } = q
  const size = Math.min(s * 0.061, h * 0.059)
  c.save()
  c.translate(w * 0.065, h * 0.084)
  const p = arrive((u + 0.055) / 0.31)
  c.globalAlpha = 0.54 + 0.46 * p
  c.translate(0, (1 - p) * size * 0.37)
  // An animated scene-specific mark stays beside the brand, never over it.
  c.fillStyle = theme.color
  if (id === 'splash' || id === 'camp') {
    const r = size * (0.28 + 0.027 * pulse)
    c.lineWidth = size * 0.071
    c.strokeStyle = theme.color
    c.beginPath()
    c.arc(r, 0, r, 0, 2 * Math.PI)
    c.stroke()
    if (id === 'camp') {
      for (let i = 0; i < 8; i++) {
        c.save()
        c.translate(r, 0)
        c.rotate((i * Math.PI) / 4)
        c.fillRect(-size * 0.026, -r * 1.58, size * 0.052, r * 0.4)
        c.restore()
      }
    } else {
      c.beginPath()
      c.arc(r * 0.78, -r * 0.36, r * 0.28, 0, 2 * Math.PI)
      c.fill()
    }
  } else {
    c.save()
    c.transform(1, 0, id === 'dive' ? 0.29 : -0.29, 1, 0, 0)
    for (let i = 0; i < 3; i++) {
      const d = size * (0.32 + i * 0.165 + 0.156 * pulse)
      c.fillRect(i * size * 0.208, -d / 2, size * 0.138, d)
    }
    c.restore()
  }
  face(c, size)
  c.letterSpacing = size * 0.045 + 'px'
  const limit = w * 0.74
  const f = Math.min(1, limit / Math.max(1, c.measureText(brand).width))
  c.translate(size * 0.94, 0)
  c.scale(f, f)
  c.textAlign = 'left'
  c.textBaseline = 'middle'
  c.shadowColor = '#04182baf'
  c.shadowBlur = s * 0.016
  c.fillStyle = '#fff'
  c.fillText(brand, 0, 0)
  c.restore()
}

function display(c, text, q, hook, start, end) {
  if (!text) return
  const { w, h, s, u, theme, id, pulse } = q
  const camp = id === 'camp',
    speed = id === 'drift',
    portrait = h > w
  const serif = camp && hook
  const title = hook && !serif ? text.toUpperCase() : text
  const elapsed = u - start
  const entry = arrive((elapsed + (hook ? 0.09 : 0)) / 0.34)
  const exit = Number.isFinite(end) ? smooth((u - end + 0.142) / 0.142) : 0
  if (exit >= 1 || entry <= 0) return
  const center = !hook || (id !== 'drift' && id !== 'rocket')
  const sw = w * (speed ? 0.8 : 0.845)
  const { lines, size, span } = layout(
    c,
    title,
    sw,
    h * (hook ? 0.168 : 0.128),
    Math.min(s * (hook ? 0.128 : 0.17), h * (hook ? 0.11 : 0.125)),
    serif,
    portrait && hook && title.length > 10,
  )
  const lineHeight = size * 0.934
  const x = center ? w / 2 : w * 0.078
  const y = h * (hook ? 0.827 : 0.84)
  c.save()
  c.translate(x, y)
  c.globalAlpha *= Math.min(1, entry * 1.4) * (1 - exit)
  c.scale(1 + 0.012 * pulse, 1 + 0.012 * pulse)
  if (speed) c.rotate(-0.034)
  c.transform(1, 0, theme.skew, 1, 0, 0)
  c.textAlign = center ? 'center' : 'left'
  c.textBaseline = 'middle'
  for (let i = 0; i < lines.length; i++) {
    const stage = arrive((elapsed + (hook ? 0.11 : 0) - i * 0.06) / 0.31)
    if (!stage) continue
    const row = (i - (lines.length - 1) / 2) * lineHeight
    const shift = (1 - stage) * size
    const tx = speed ? -1.52 * shift : 0
    const ty = row + (speed ? 0 : 0.57 * shift) - exit * 0.32 * size
    c.save()
    c.globalAlpha *= Math.min(1, stage * 1.35)
    c.translate(tx, ty)
    if (!hook && stage < 0.97) {
      c.lineWidth = size * 0.015
      c.strokeStyle = theme.color + '91'
      c.strokeText(lines[i], shift * 0.33, shift * 0.34)
    }
    const highlight = hook && i === lines.length - 1 && lines.length > 1
    const gradient = c.createLinearGradient(0, -size * 0.5, 0, size * 0.45)
    gradient.addColorStop(0, highlight ? theme.color : '#ffffff')
    gradient.addColorStop(0.53, highlight ? theme.color : '#ffffff')
    gradient.addColorStop(1, highlight ? theme.color : theme.color + 'ef')
    c.fillStyle = gradient
    c.shadowColor = theme.shadow + 'da'
    c.shadowBlur = s * 0.022
    c.shadowOffsetY = s * 0.004
    c.fillText(lines[i], 0, 0)
    c.restore()
  }
  // A short dividing stroke doubles as a moving reflection on the reveal.
  if (!hook || id === 'drift') {
    const length = Math.min(s * 0.198, span * 0.69) * smooth((elapsed + 0.04) / 0.44)
    const left = center ? -length * 0.5 : 0
    const top = 0.51 * lines.length * lineHeight + 0.012 * s
    bar(c, left, top, length, s * 0.0058, theme.color)
    const head = left + length * (0.5 + 0.5 * Math.sin(4.1 * elapsed))
    c.shadowColor = theme.glow
    c.shadowBlur = s * 0.025
    bar(c, head - s * 0.016, top - s * 0.001, s * 0.032, s * 0.008, '#fff')
  }
  c.restore()
}

function action(c, text, q, start) {
  if (!text) return
  const { w, h, s, u, theme, pulse, id } = q
  const p = arrive((u - start) / 0.31)
  if (!p) return
  c.save()
  const { lines, size, span } = layout(
    c,
    text,
    w * 0.65,
    h * 0.106,
    Math.min(s * 0.078, h * 0.069),
    false,
    false,
  )
  const aw = s * 0.077,
    pad = s * 0.063
  const bw = span + aw + pad * 2,
    bh = Math.min(h * 0.155, size * (0.96 * lines.length + 0.6))
  const y = h * 0.846
  c.translate(w / 2, y + (1 - p) * 0.036 * h)
  c.globalAlpha *= p
  const scale = 0.87 + 0.13 * p + 0.018 * pulse
  c.scale(scale, scale)
  c.save()
  const offset = id === 'drift' ? -0.17 : id === 'rocket' ? -0.075 : 0
  c.transform(1, 0, offset, 1, 0, 0)
  c.beginPath()
  c.roundRect(-bw / 2, -bh / 2, bw, bh, id === 'camp' || id === 'splash' ? bh * 0.4 : bh * 0.12)
  const g = c.createLinearGradient(-bw * 0.5, -bh * 0.5, bw * 0.53, bh * 0.41)
  g.addColorStop(0, '#fff')
  g.addColorStop(0.54, theme.color)
  g.addColorStop(1, theme.color)
  c.shadowColor = theme.glow + 'bb'
  c.shadowBlur = s * (0.036 + 0.021 * pulse)
  c.fillStyle = g
  c.fill()
  c.restore()
  c.textAlign = 'center'
  c.textBaseline = 'middle'
  c.fillStyle = theme.shadow
  lines.forEach((line, i) => c.fillText(line, -aw * 0.5, (i - (lines.length - 1) * 0.5) * size * 0.94))
  c.translate(bw / 2 - pad * 0.79 - aw * 0.31 + s * 0.01 * pulse, 0)
  c.strokeStyle = theme.shadow
  c.lineJoin = 'round'
  c.lineCap = 'round'
  const r = Math.min(aw * 0.33, bh * 0.19)
  c.lineWidth = r * 0.26
  c.beginPath()
  c.moveTo(-r, 0)
  c.lineTo(r, 0)
  c.moveTo(0, -r)
  c.lineTo(r, 0)
  c.lineTo(0, r)
  c.stroke()
  c.restore()
}

export function kineticFrame(c, o, t, w, h, pulse = 0) {
  const id = o.scene
  const theme = themes[id]
  if (!theme || o.energy === false) return
  const u = (t / o.seconds) * 6
  const s = Math.min(w, h)
  const q = { w, h, s, u, id, theme, pulse }
  const hook = clean(o.hook),
    label = clean(o.label),
    brand = clean(o.signature),
    cta = clean(o.cta)
  const start = id === 'rocket' ? 2.32 : 1.04
  // A macro or a fast rising product crosses the lower third. Let it clear
  // the type area before revealing the product name on the following beat.
  const reveal = id === 'splash' ? 2.59 : id === 'dive' || id === 'drift' ? 1.49 : start
  const finish = cta ? 4.43 : Infinity
  const intro = u < start
  const end = u >= finish
  c.save()
  const fragment = intro ? hook : end ? cta : u >= reveal ? label : ''
  if (fragment) {
    const shade = c.createLinearGradient(0, h * 0.676, 0, h * 0.975)
    shade.addColorStop(0, theme.shadow + '00')
    shade.addColorStop(0.57, theme.shadow + (intro ? 'b8' : '69'))
    shade.addColorStop(1, theme.shadow + '12')
    bar(c, 0, h * 0.676, w, h * 0.324, shade)
  }
  if (intro || end || label.toLowerCase() !== brand.toLowerCase()) wordmark(c, brand, q)
  if (intro) display(c, hook, q, true, 0, start)
  else if (end) action(c, cta, q, finish)
  else display(c, label, q, false, reveal, finish)
  c.restore()
}
