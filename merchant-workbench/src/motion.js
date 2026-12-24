// Timelines are in six-second units so the 3D views, camera and copy stay in sync.
// All particles are indexed by a deterministic seed. Seeking never changes a shot.
const { PI, sin, cos, exp, min, max, abs } = Math
const turn = PI * 2
const unit = (x) => min(1, max(0, x))
function ease(x) {
  x = unit(x)
  return x * x * (3 - 2 * x)
}
const gate = (x, a, b) => ease((x - a) / (b - a))
const rnd = (i) => {
  const p = sin(93.176 * i + 27.48) * 8264.8
  return p - Math.floor(p)
}
const sparks = Array.from({ length: 128 }, (_, i) => [rnd(i), rnd(i + 192), rnd(i + 351), rnd(i + 726)])
const colors = {
  rocket: ['#72edff', '#ff7d53', '#060922'],
  drift: ['#ffc365', '#ff6439', '#25151d'],
  dive: ['#b3ffe6', '#33d4b4', '#04242f'],
  splash: ['#c3f6ff', '#40c4f6', '#0b3b60'],
  camp: ['#ffe9b1', '#ff943f', '#201128'],
}
function alpha(c, v, fn) {
  if (v <= 0) return
  c.save()
  c.globalAlpha *= unit(v)
  fn()
  c.restore()
}
function fill(c, color, x, y, w, h) {
  c.fillStyle = color
  c.fillRect(x, y, w, h)
}
function stops(g, pairs) {
  for (const [p, color] of pairs) g.addColorStop(p, color)
  return g
}
const vertical = (c, y1, y2, pairs) => stops(c.createLinearGradient(0, y1, 0, y2), pairs)
function oval(c, x, y, rx, ry, color, width = 0) {
  c.beginPath()
  c.ellipse(x, y, rx, ry, 0, 0, turn)
  if (width) {
    c.strokeStyle = color
    c.lineWidth = width
    c.stroke()
  } else {
    c.fillStyle = color
    c.fill()
  }
}
function glow(c, x, y, rx, ry, color, strength) {
  if (strength <= 0.002 || min(rx, ry) <= 0) return
  c.save()
  c.translate(x, y)
  c.scale(rx, ry)
  c.globalAlpha *= unit(strength)
  const g = stops(c.createRadialGradient(0, 0, 0, 0, 0, 1), [
    [0, color],
    [0.34, color + '87'],
    [0.74, color + '20'],
    [1, color + '00'],
  ])
  fill(c, g, -1, -1, 2, 2)
  c.restore()
}
function flare(c, x, y, s, tint, amt = 1) {
  glow(c, x, y, s, s * 0.013, tint, amt)
  glow(c, x, y, s * 0.28, s * 0.15, tint, amt * 0.6)
  glow(c, x, y, s * 0.064, s * 0.045, '#ffffff', amt)
}
function stroke(c, col, width, draw) {
  c.beginPath()
  draw()
  c.strokeStyle = col
  c.lineWidth = width
  c.stroke()
}
function canvas(w, h, read = false) {
  const cv = document.createElement('canvas')
  cv.width = Math.round(w)
  cv.height = Math.round(h)
  return cv.getContext('2d', { willReadFrequently: read })
}

// Keep the whole action in the centre. Extend only the edge colours into
// portrait/landscape margins, then feather the original pixels over the join.
const cache = new WeakMap()
function plate(img, w, h, id) {
  let item = cache.get(img)
  if (item?.w === w && item.h === h && item.id === id) return item
  const sw = img.naturalWidth || img.width,
    sh = img.naturalHeight || img.height
  const rocket = id === 'rocket'
  const short = min(w, h),
    factor = min(1, (rocket ? 510 : 850) / short)
  const W = Math.round(w * factor),
    H = Math.round(h * factor)
  const s = canvas(W, H)
  const scale = max(W / sw, H / sh)
  const k = rocket
    ? min(scale, H / sh)
    : min(scale, max(W / sw, (H * ({ dive: 0.69, drift: 0.48, splash: 0.72, camp: 0.63 }[id] || 0.6)) / sh))
  const dw = k * sw,
    dh = k * sh
  const x = (W - dw) / 2,
    y = (H - dh) * (rocket ? 0.5 : 0.45)
  if (x > 1 || y > 1) {
    const b = canvas(W, H)
    if (x > 1) {
      b.drawImage(img, 0, 0, sw * 0.075, sh, -15, 0, x + 30, H)
      b.drawImage(img, sw * 0.925, 0, sw * 0.075, sh, W - x - 15, 0, x + 30, H)
    } else {
      b.drawImage(img, 0, 0, sw, sh * 0.095, x, -15, dw, y + 36)
      b.drawImage(img, 0, sh * 0.91, sw, sh * 0.09, x, y + dh - 21, dw, H - y - dh + 36)
    }
    b.drawImage(img, x, y, dw, dh)
    s.fillStyle = colors[id][2]
    s.fillRect(0, 0, W, H)
    s.filter = 'blur(' + Math.round(min(W, H) * 0.045) + 'px)'
    s.drawImage(b.canvas, -W * 0.035, -H * 0.035, W * 1.07, H * 1.07)
    s.filter = 'none'
    b.clearRect(0, 0, W, H)
    b.drawImage(img, x, y, dw, dh)
    b.globalCompositeOperation = 'destination-in'
    const mask = x > 1 ? b.createLinearGradient(x, 0, x + dw, 0) : b.createLinearGradient(0, y, 0, y + dh)
    fill(
      b,
      stops(mask, [
        [0, '#0000'],
        [0.155, '#000'],
        [0.845, '#000'],
        [1, '#0000'],
      ]),
      0,
      0,
      W,
      H,
    )
    s.drawImage(b.canvas, 0, 0)
  } else s.drawImage(img, x, y, dw, dh)
  let distant
  if (!rocket) {
    const far = canvas(W * 0.55, H * 0.55)
    far.filter = 'blur(' + max(4, short * factor * 0.015) + 'px)'
    far.drawImage(s.canvas, -0.04 * W, -0.04 * H, W * 0.63, H * 0.63)
    distant = far.canvas
  }
  item = { w, h, id, sharp: s.canvas, distant }
  cache.set(img, item)
  return item
}

function scenery(c, plates, q) {
  const { u, a, w, h, id, energy: e, s, rocket, ink } = q
  const depth = gate(a, -0.31, 0.55)
  let zoom = 1.05 + 0.115 * gate(u, 0, 1.38) + 0.065 * gate(a, 0.4, 4)
  let dx = 0.032 * w * sin(u * 1.1),
    dy = 0.018 * h * cos(u * 0.93)
  let i = 0,
    f = 0
  if (rocket) {
    // Leave the white flash in the source sequence out of the optical dissolve.
    const last = max(0, plates.length - 3)
    const pos = last * unit(u / 2.22)
    i = Math.floor(pos)
    f = pos - i
    const thrust = (0.18 + 0.82 * gate(u, 0.72, 1.94)) * e
    zoom = 1.048 + 0.036 * gate(u, 0, 2.18)
    dx = 0.004 * s * sin(u * 57) * thrust
    dy = 0.004 * s * sin(u * 41) * thrust
  } else if (id === 'dive') dy = -0.045 * h * cos(2.3 * u) * gate(u, 0, 0.45)
  else if (id === 'drift') {
    zoom += 0.102
    dx = 0.067 * w * (1 - 2 * gate(u, 0, 1.46))
  }
  // Camera translation is bounded by the available overscan, including on
  // the first frame where no previous pixels may be left in the encoder.
  dx = max(-w * (zoom - 1) * 0.48, min(w * (zoom - 1) * 0.48, dx))
  dy = max(-h * (zoom - 1) * 0.48, min(h * (zoom - 1) * 0.48, dy))
  const x = (w - w * zoom) * 0.5 + dx,
    y = (h - h * zoom) * 0.5 + dy
  const p = plate(plates[i], w, h, id)
  c.drawImage(p.sharp, x, y, w * zoom, h * zoom)
  if (rocket && f > 0.01) {
    alpha(c, gate(f, 0.43, 0.57), () =>
      c.drawImage(plate(plates[i + 1], w, h, id).sharp, x, y, w * zoom, h * zoom),
    )
  } else if (!rocket) alpha(c, depth, () => c.drawImage(p.distant, x, y, w * zoom, h * zoom))
  const tint = rocket ? '#151f4766' : ink + '77'
  const g = vertical(c, 0, h, [
    [0, tint],
    [0.33, ink + '06'],
    [0.57, ink + '13'],
    [1, ink + 'b8'],
  ])
  fill(c, g, 0, 0, w, h)
  if (!rocket) alpha(c, depth * 0.28, () => fill(c, ink, 0, 0, w, h))
}

// Motion energy is shared across the two ends of the match cut.
function booster(c, q) {
  const { u, s, h, w, energy: e } = q
  const px = w / 2,
    nozzle = h * (0.698 + 0.097 * gate(u, 0, 1.83))
  const burn = 1 - gate(u, 1.6, 2.12)
  const ground = gate(u, 1.02, 1.98)
  glow(c, w * 0.89, h * 0.25, s * 0.58, s * 0.63, '#519fff', 0.33 * e)
  glow(c, w * 0.16, h * 0.47, s * 0.56, s * 0.63, '#ffb681', 0.36 * e)
  if (burn) {
    const length = (0.235 + 0.015 * sin(63 * u)) * h * burn
    const r = min(h * 0.029, s * (0.035 + 0.009 * ground))
    glow(c, px, nozzle + length * 0.46, r * 4.6, length * 1.08, '#ff660d', 0.92 * burn)
    glow(c, px, nozzle + length * 0.25, r * 2.18, length * 0.7, '#fff4b9', 0.86 * burn)
    for (let j = 0; j < 3; j++) {
      const width = r * (1 - j * 0.28)
      const end = nozzle + length * (1 - j * 0.17)
      const color = ['#ff7033', '#ffc568', '#fffffc'][j]
      c.beginPath()
      c.moveTo(px - width, nozzle)
      c.bezierCurveTo(
        px - width * 1.3,
        nozzle + length * 0.2,
        px - width * 0.65,
        nozzle + length * 0.51,
        px + sin(u * 39) * width * 0.19,
        end,
      )
      c.quadraticCurveTo(px + width * 1.32, nozzle + length * 0.29, px + width, nozzle)
      c.fillStyle = vertical(c, nozzle, end, [
        [0, '#fffffd'],
        [0.45, color],
        [1, color + '00'],
      ])
      c.fill()
    }
    // The taper breaks into fast, intermittent exhaust streaks below the bell.
    if (e > 0.5) {
      for (const [v, k, b, d] of sparks.slice(0, 35)) {
        const t = (u * (1.54 + v * 1.63) + k) % 1
        const x = px + r * (b - 0.5) * (1.28 + 4 * t)
        const y = nozzle + length * t
        alpha(c, sin(PI * t) * burn, () =>
          stroke(c, '#ffdf91', s * (0.001 + 0.002 * d), () => {
            c.moveTo(x, y)
            c.lineTo(x + r * (b - 0.5) * 0.36, y + length * 0.085 * d)
          }),
        )
      }
    }
    flare(c, px, nozzle, s * 0.37, '#ffdcac', 0.77 * burn)
  }
  if (e > 0.5) {
    for (const [v, k, b, d] of sparks.slice(0, 52)) {
      const pos = (u * (0.23 + 0.56 * v) + k) % 1
      const x = w * 0.5 + (b - 0.5) * w * 1.32
      if (abs(x - w * 0.5) < s * 0.15) continue
      fill(c, '#bff4ff62', x, pos * h, s * 0.0012, s * 0.05 * d)
    }
  }
  glow(c, px, h * 0.917, s * 0.61, s * 0.28, '#ffa330', 0.87 * ground)
  if (ground) smoke(c, q, ground, 0.905, '#ffe7c1', 1.51)
}

function smoke(c, q, amount, base, color, birth) {
  const { s, h, w, u, energy: e } = q
  const count = e > 0.5 ? 40 : 14
  for (let i = 0; i < count; i++) {
    const [v, k, b, d] = sparks[i]
    const p = unit((u - birth - k * 0.34) / (1.2 + b * 0.84))
    if (p <= 0 || p >= 1) continue
    const x = w * 0.5 + (i % 2 ? 1 : -1) * w * (v * 0.12 + (1 - (1 - p) ** 2) * (0.14 + d * 0.69))
    const y = h * (base - 0.29 * p * (0.5 + b) + 0.052 * sin(u * 3 + v * 32))
    const radius = s * (0.09 + 0.15 * d + 0.23 * p)
    glow(c, x, y, radius, radius * 0.88, color, amount * 0.71 * sin(p * PI) * e)
  }
}

function orbit(c, q, f, front) {
  const { w, h, s, u, a, energy: e } = q
  if (e < 0.5) return
  const rx = min(w * 0.47, s * 0.62),
    ry = s * 0.103
  const cy = h * (0.718 - 0.37 * gate(a, 0, 1.46) + 0.09 * sin(a * 2.32))
  const start = front ? 0 : PI
  const sweep = (a * 0.73 + 1.05) * turn
  const strength = gate(a, -0.035, 0.55) * (1 - gate(a, 1.58, 2.86)) * f
  if (!strength) return
  c.save()
  c.translate(w * 0.5, cy)
  c.rotate(-0.29 + 0.13 * sin(u * 2.3))
  c.globalAlpha *= strength
  const g = stops(c.createLinearGradient(-rx, 0, rx, 0), [
    [0, '#fb9d60'],
    [0.19, '#e270ffb0'],
    [0.41, front ? '#fff0' : '#80ecff60'],
    [0.59, front ? '#fff0' : '#c9ffff87'],
    [0.82, '#45edfff0'],
    [1, '#e8ffff'],
  ])
  stroke(c, g, s * 0.004, () => c.ellipse(0, 0, rx, ry, 0, start, start + PI))
  stroke(c, g, s * 0.001, () => c.ellipse(0, 0, rx * 1.04, ry * 1.07, 0, start, start + PI))
  if (sin(sweep) > 0 === front && (!front || abs(cos(sweep)) > 0.44)) {
    const px = rx * cos(sweep),
      py = ry * sin(sweep)
    flare(c, px, py, s * 0.25, '#70fbff')
  }
  c.restore()
}

// A polished, luminous runway replaces the landing pad on the optical flash.
function runway(c, q) {
  const { u, a, s, w, h, energy: e } = q
  const g = vertical(c, 0, h, [
    [0, '#04071b'],
    [0.32, '#241951'],
    [0.59, '#122965'],
    [0.7, '#47165d'],
    [0.76, '#112346'],
    [1, '#04071a'],
  ])
  fill(c, g, 0, 0, w, h)
  const pulse = 0.86 + 0.11 * sin(4 * a)
  glow(c, w * 0.18, h * 0.56, s * 0.69, h * 0.45, '#bd36ee', e * 0.82)
  glow(c, w * 0.79, h * 0.42, s * 0.65, h * 0.54, '#234efd', 0.95 * e)
  glow(c, w * 0.54, h * 0.51, s * 0.56, h * 0.41, '#25c5ff', 0.72 * pulse)
  glow(c, w * 0.16, h * 0.695, s * 0.65, h * 0.19, '#ff6851', e * 0.69)
  for (let i = 0; i < 5; i++) {
    const x = w * (i / 4 + 0.05 * sin(u * 1.24 + i))
    const dx = s * (0.27 + 0.26 * cos(i + u * 0.67))
    const color = i % 2 ? '#ff69eb' : '#43defc'
    c.save()
    c.translate(x, h * 0.71)
    c.rotate(((i % 2 ? 1 : -1) * dx) / s)
    glow(c, 0, 0, s * 0.073, h * 0.89, color, 0.27 * e)
    glow(c, 0, 0, s * 0.013, h * 0.66, color, 0.39 * e)
    c.restore()
  }
  for (const [v, k, b, d] of sparks.slice(0, e > 0.5 ? 104 : 26)) {
    const x = w * ((v + 0.014 * u) % 1),
      y = h * (0.69 - ((k + 0.046 * b * u) % 0.69))
    const r = (0.001 + 0.003 * d) * s
    alpha(c, (0.46 + 0.45 * sin(u * (1 + k * 4) + v * 61)) * e, () => oval(c, x, y, r, r, '#d7efff'))
  }
  const floor = h * 0.695
  const horizon = vertical(c, floor, h, [
    [0, '#20194300'],
    [0.17, '#14225fcc'],
    [0.49, '#101438'],
    [1, '#020624'],
  ])
  fill(c, horizon, 0, floor, w, h - floor)
  flare(c, w * 0.72, floor, s * 0.75, '#70ffff', pulse * 0.9)
  flare(c, w * 0.18, floor, s * 0.56, '#fb8d73', pulse * 0.72)
  const x = w / 2,
    y = h * 0.744,
    r = min(w * 0.438, s * 0.82),
    ry = r * 0.11
  const stripe = stops(c.createLinearGradient(x - r, y, x + r, y), [
    [0, '#ff7438'],
    [0.27, '#ffd8ed'],
    [0.48, '#8348ff'],
    [0.75, '#32c5ff'],
    [1, '#76f8ff'],
  ])
  glow(c, x, y + ry, r * 1.42, ry * 2.29, '#3763ff', 0.97)
  oval(c, x, y + ry * 0.45, r, ry, '#080d2a')
  oval(c, x, y + ry * 0.39, r, ry, stripe, s * 0.004)
  oval(c, x, y, r, ry, '#22103d')
  oval(c, x, y, r, ry, stripe, s * 0.008)
  oval(c, x, y, r * 0.91, ry * 0.91, '#87e1ffbc', s * 0.002)
  glow(c, x, y, r * 0.86, ry * 0.97, '#506cff', 0.92)
  if (a < 1.42 && a > 0) {
    const p = unit(a / 1.42)
    alpha(c, (1 - p) * e, () =>
      oval(c, x, y, s * (0.12 + p * 0.92), s * (0.04 + p * 0.1), '#c7ffff', s * 0.009 * (1 - 0.85 * p)),
    )
  }
  orbit(c, q, 1, false)
}

function landing(c, q) {
  const { id, w, h, s, a, u, accent, ink, energy: e } = q
  const ice = id === 'splash',
    warm = id === 'camp'
  const k = gate(a, -0.16, 0.42)
  if (!k || id === 'dive') return
  const top = h * 0.697
  alpha(c, k, () => {
    const colors = ice
      ? ['#d8fdff', '#acdef4', '#32628f', '#092a55']
      : warm
        ? ['#bb7348', '#784532', '#3b2021', '#150f21']
        : ['#fba059', '#cb6238', '#602e2d', '#230f20']
    const floor = vertical(c, top, h, [
      [0, colors[0]],
      [0.2, colors[1]],
      [0.55, colors[2]],
      [1, colors[3]],
    ])
    fill(c, floor, 0, top, w, h - top)
    glow(c, w * 0.46, top, s * 0.67, h * 0.27, accent, 0.42)
    if (warm) {
      const light = 0.4 + 0.09 * sin(u * 11)
      glow(c, w * 0.76, h * 0.703, w * 0.18, h * 0.15, '#ffb74f', light)
      for (let i = 0; i < 110; i++) {
        const [v, k, b, d] = sparks[i]
        const y = top + 0.3 * h * b * b
        const x = w * (v - 0.32)
        const dx = w * (0.24 + 0.65 * d)
        stroke(c, i % 3 ? '#36162241' : '#ffc15d52', (0.0007 + 0.0021 * k) * s, () => {
          c.moveTo(x, y)
          c.bezierCurveTo(x + dx * 0.34, y + 3 * k, x + dx * 0.63, y - 4 * v, x + dx, y + 0.0015 * h)
        })
      }
      for (const z of [0.74, 0.812, 0.925]) fill(c, '#2b1422ab', 0, z * h, w, s * 0.0033)
      for (const pos of [-0.4, 0.19, 0.86, 1.49])
        stroke(c, '#2e1521b7', s * 0.002, () => {
          c.moveTo(w * pos, top)
          c.lineTo(w * (pos + (pos - 0.5) * 1.2), h)
        })
    } else if (ice) {
      for (let i = 0; i < 4; i++) {
        const p = (a * 0.34 + i * 0.25 + 1) % 1
        alpha(c, (1 - p) * e, () =>
          oval(
            c,
            w * 0.5,
            h * 0.747,
            s * (0.12 + p * 0.69),
            s * (0.022 + p * 0.083),
            '#ffffffcd',
            s * 0.004,
          ),
        )
      }
    } else {
      for (const [v, k, b, d] of sparks) {
        fill(
          c,
          b > 0.5 ? '#fcbe784f' : '#44121e57',
          w * v,
          top + 0.29 * h * k * k,
          s * 0.016 * d,
          s * 0.0015,
        )
      }
    }
    flare(c, w * 0.78, top, s * 0.59, accent, 0.79 * e)
    fill(
      c,
      vertical(c, 0.75 * h, h, [
        [0, ink + '00'],
        [1, ink + 'f5'],
      ]),
      0,
      0.75 * h,
      w,
      h * 0.25,
    )
  })
}

function tire(c, q) {
  const { w, h, s, a, energy: e } = q
  const p = gate(a, -0.49, 0.53)
  if (!p || p >= 1) return
  const r = Math.hypot(w, h) * 0.535
  const x = -r + (w + 2 * r) * p
  c.save()
  c.translate(x, h * 0.5)
  const metal = stops(c.createLinearGradient(-r, 0, r, 0), [
    [0, '#11182a'],
    [0.27, '#ecb281'],
    [0.42, '#646877'],
    [0.73, '#bec7cf'],
    [1, '#795944'],
  ])
  oval(c, 0, 0, r, r, '#0d0f14')
  oval(c, 0, 0, r * 0.98, r * 0.98, '#a4582a', s * 0.006)
  for (let i = 1; i < 6; i++) oval(c, 0, 0, r * (1 - 0.036 * i), r * (1 - 0.036 * i), '#24242b', r * 0.013)
  oval(c, 0, 0, r * 0.79, r * 0.79, metal)
  oval(c, 0, 0, r * 0.753, r * 0.753, '#0d0e16')
  oval(c, 0, 0, r * 0.56, r * 0.56, '#2d2a30')
  oval(c, 0, 0, r * 0.49, r * 0.49, '#99919444', r * 0.09)
  stroke(c, '#ee591e', r * 0.135, () => c.arc(0, 0, r * 0.53, 2.7, 3.7))
  c.rotate(p * 6.8)
  for (let i = 0; i < 10; i++) {
    c.rotate(PI / 5)
    c.beginPath()
    c.moveTo(-r * 0.06, -r * 0.07)
    c.lineTo(-r * 0.09, -r * 0.773)
    c.lineTo(-r * 0.011, -r * 0.773)
    c.lineTo(r * 0.074, -r * 0.132)
    c.closePath()
    c.fillStyle = metal
    c.fill()
    stroke(c, '#2d2732', r * 0.022, () => {
      c.moveTo(0, -r * 0.17)
      c.lineTo(-r * 0.062, -r * 0.755)
    })
  }
  oval(c, 0, 0, r * 0.226, r * 0.226, metal)
  oval(c, 0, 0, r * 0.205, r * 0.205, '#1a1721')
  oval(c, 0, 0, r * 0.112, r * 0.112, metal)
  for (let i = 0; i < 6; i++) {
    c.rotate(PI / 3)
    oval(c, 0, r * 0.16, r * 0.021, r * 0.021, metal)
  }
  c.restore()
  flare(c, x - r * 0.57, h * 0.22, s * 0.72, '#ff7f32', 0.9 * e)
}

function cords(c, q) {
  const { u, a, s, w, h } = q
  const stretch = gate(u, 0.19, 1.07),
    release = gate(a, 0.02, 0.96)
  const y = h * (0.99 - stretch * 0.36 + release * 0.77)
  if (y > h * 1.25) return
  c.save()
  c.translate(0, y)
  c.rotate(-0.32 + 0.83 * release)
  const draw = () => {
    c.moveTo(-w * 0.18, h * 0.12)
    c.bezierCurveTo(
      w * 0.31,
      (1 - stretch) * -h * 0.19,
      w * 0.69,
      (1 - stretch) * h * 0.42,
      w * 1.36,
      -h * 0.016,
    )
  }
  stroke(c, '#111720', s * 0.054, draw)
  stroke(c, '#353d49', s * 0.044, draw)
  c.save()
  c.setLineDash([s * 0.004, s * 0.007])
  c.lineDashOffset = u * s * 0.29
  stroke(c, '#0b182267', s * 0.042, draw)
  c.restore()
  c.translate(0, -0.014 * s)
  stroke(c, '#748a91a8', s * 0.004, draw)
  c.restore()
}

function wind(c, q) {
  const { w, h, s, a, u, energy: e } = q
  const force = (0.12 + gate(u, 0.03, 0.94)) * (1 - gate(a, 0.7, 2.3))
  if (!force) return
  for (const [v, k, b, d] of sparks.slice(0, e > 0.5 ? 62 : 19)) {
    const y = h * ((v + u * (0.28 + 0.69 * d)) % 1)
    const x = w * (k < 0.5 ? k * 0.44 : 1 - (1 - k) * 0.44)
    const speed = h * (0.02 + b * 0.15) * force
    const g = vertical(c, y - speed, y, [
      [0, '#c6fff000'],
      [1, '#edfff594'],
    ])
    stroke(c, g, s * (0.0007 + b * 0.0017), () => {
      c.moveTo(x, y)
      c.lineTo(x + (w * 0.5 - x) * 0.084 * force, y - speed)
    })
  }
}

function water(c, q, front) {
  const { w, h, s, a, energy: e } = q
  if (a < 0) return
  const p = 0.82 * (1 - exp(-3.6 * a)) + 0.25 * max(a - 2.32, 0)
  const count = e > 0.5 ? 88 : 37
  for (let i = 0; i < count; i++) {
    if ((i % 4 === 0) !== front) continue
    const [v, k, b, d] = sparks[i]
    const x = w * (0.5 + (v - 0.5) * p * 1.85)
    const y = h * (0.7 - (0.63 + k * 0.7) * p + 0.58 * p * p + 0.107 * max(0, a - 2.53) ** 2)
    if (y > h * 0.714 || y < 0 || (front && abs(x - w * 0.5) < min(w * 0.24, h * 0.25))) continue
    const r = s * (0.003 + b * b * (front ? 0.026 : 0.014))
    const glass = stops(c.createRadialGradient(x - r * 0.36, y - r * 0.39, 0, x, y, r), [
      [0, '#fffffffa'],
      [0.18, '#dffaff45'],
      [0.48, '#4ea3c652'],
      [0.73, '#0d517c94'],
      [0.94, '#aeecffc9'],
      [1, '#ffffffd1'],
    ])
    oval(c, x, y, r, r * (1 + d * 0.13), glass)
    oval(c, x - 0.32 * r, y - 0.49 * r, 0.28 * r, 0.14 * r, '#ffffffee')
    if (front && d > 0.69) flare(c, x - 0.28 * r, y - 0.39 * r, 4.5 * r, '#eeffff', 0.9)
  }
  if (a < 2.86 && !front && e > 0.5) {
    for (const sign of [-1, 1]) {
      c.save()
      c.translate(
        w * (0.5 + 0.48 * sign * p),
        h * (0.54 - 0.79 * p + 0.49 * p * p + 0.15 * max(a - 1.86, 0) ** 2),
      )
      const r = s * 0.094
      c.rotate(sign * a * 1.6)
      c.globalAlpha *= 1 - gate(a, 2.31, 2.86)
      c.scale(0.8 + 0.17 * cos(2 * a), 1)
      c.fillStyle = vertical(c, -r, r, [
        [0, '#e0fcffeb'],
        [0.38, '#4097ba45'],
        [1, '#c5fcffae'],
      ])
      c.beginPath()
      c.roundRect(-r, -r, 2 * r, 2 * r, r * 0.29)
      c.fill()
      c.strokeStyle = '#d5fbffcf'
      c.lineWidth = r * 0.042
      c.stroke()
      c.save()
      c.clip()
      const ref = q.reference
      const side = min(ref.naturalWidth, ref.naturalHeight) * 0.44
      c.globalAlpha *= 0.73
      c.drawImage(
        ref,
        ref.naturalWidth * 0.53 - side * 0.5,
        ref.naturalHeight * 0.44 - side * 0.5,
        side,
        side,
        -r,
        -r,
        2 * r,
        2 * r,
      )
      c.restore()
      c.beginPath()
      c.roundRect(-r * 0.73, -r * 0.8, 1.62 * r, 1.49 * r, r * 0.27)
      c.strokeStyle = '#ffffffa4'
      c.stroke()
      flare(c, -r * 0.66, -r * 0.81, r * 2.31, '#ffffff', 0.77)
      c.restore()
    }
  }
}

function atmosphere(c, q, front) {
  const { id, w, h, s, u, energy: e, a, accent } = q
  if (id === 'splash') return water(c, q, front)
  if (id === 'dive') {
    if (front) {
      wind(c, q)
      cords(c, q)
    }
    return
  }
  if (id === 'rocket') {
    if (front) orbit(c, q, 1, true)
    if (a > 1.73) return
    if (!front) smoke(c, q, 1 - gate(a, 1.03, 1.73), 0.75, '#73e6ff', 2.24)
  }
  if (id === 'drift') {
    if (front) {
      smoke(c, q, 0.51, 0.859, '#ffc068', 2.49)
      tire(c, q)
    } else smoke(c, q, 1, 0.817, '#ffb36e', 0.72)
  }
  const night = id === 'camp'
  if (night && !front) {
    const flame = 0.75 + 0.16 * sin(11 * u) + 0.04 * cos(16 * u)
    glow(c, w * 0.75, h * 0.642, s * 0.34, s * 0.25, '#ff8a30', 0.66 * flame)
    glow(c, w * 0.43, h * 0.657, s * 0.4, s * 0.38, '#ff923d', 0.36 * flame)
    for (const [v, k, b] of sparks.slice(0, 26)) {
      const r = s * (0.005 + 0.014 * b)
      alpha(c, (0.23 + 0.17 * sin(u * 2 + v * 23)) * gate(a, -0.15, 0.34), () =>
        oval(c, v * w, (0.33 + k * 0.34) * h, r, r, '#ffad58'),
      )
    }
  }
  for (let i = 0; i < (e > 0.5 ? 84 : 29); i++) {
    if ((i % 3 === 0) !== front) continue
    const [v, k, b, d] = sparks[i]
    let life, x, y
    if (night) {
      life = (v + u * (0.12 + b * 0.23)) % 1
      x = w * (0.73 + 0.12 * sin(v * 57 + u * 2.6) * life + (k - 0.48) * (0.27 + 0.49 * life))
      y = h * (0.706 - life * 0.57)
    } else {
      const elapsed = a + (id === 'drift' ? 0.45 : 0.19)
      life = unit((elapsed - d * 0.46) / (1.12 + v * 1.42))
      if (life <= 0 || life >= 1) continue
      x = w * (0.5 + (v - 0.5) * (0.14 + 1.84 * life))
      y = h * (0.77 - life * (0.22 + 0.77 * b) + life * life * 0.58)
    }
    if (front && abs(x - w * 0.5) < s * 0.205 && y < h * 0.734) continue
    const r = s * (0.0018 + 0.0042 * d) * (front ? 1.4 : 1)
    const strength = sin(life * PI)
    glow(c, x, y, r * 2.6, r * 2.9, accent, strength)
    const len = r * (night ? 1.2 : 3.8)
    alpha(c, strength, () =>
      stroke(c, '#ffedbd', r * 0.73, () => {
        c.moveTo(x, y)
        c.lineTo(x + (v - 0.5) * len, y - len)
      }),
    )
  }
}

// Measure the transparent margins once per mesh view. A short carton and a tall
// bottle should both make contact with the same plane without being stretched.
const boxes = new WeakMap()
function bounds(img) {
  if (boxes.has(img)) return boxes.get(img)
  const n = 96,
    sw = img.naturalWidth || img.videoWidth || img.width,
    sh = img.naturalHeight || img.videoHeight || img.height
  let x0 = n,
    y0 = n,
    x1 = 0,
    y1 = 0
  const probe = canvas(n, n, true)
  probe.drawImage(img, 0, 0, n, n)
  try {
    const p = probe.getImageData(0, 0, n, n).data
    for (let y = 0; y < n; y++)
      for (let x = 0; x < n; x++) {
        if (p[(x + n * y) * 4 + 3] > 42) {
          x0 = min(x0, x)
          y0 = min(y0, y)
          x1 = max(x1, x + 1)
          y1 = max(y1, y + 1)
        }
      }
  } catch {
    /* External images may disallow readback. Retain their full bounds. */
  }
  if (x0 >= x1 || y0 >= y1) {
    x0 = y0 = 0
    x1 = y1 = n
  }
  const info = {
    sw,
    sh,
    rx: (x1 - x0) / n,
    ry: (y1 - y0) / n,
    mx: (x1 + x0) / 2 / n,
    my: (y1 + y0) / 2 / n,
  }
  boxes.set(img, info)
  return info
}

const buffers = new WeakMap()
function product(c, img, q) {
  const { w, h, s, a, u, id, ink, accent, energy: e } = q
  if (a < 0) return
  const { sw, sh, rx, ry, mx, my } = bounds(img)
  const aspect = (rx * sw) / (ry * sh)
  let x = w * 0.5,
    y = h * 0.744,
    tilt = 0,
    size = 1,
    land = 1
  const clean = e < 0.5
  if (id === 'dive') {
    const bounce = exp(-a * 3.71) * cos(a * 5.49)
    x += w * (-0.32 * exp(-a * 2.85) * cos(a * 3.26))
    y = h * (0.744 + 0.82 * bounce + 0.01 * sin(3.11 * a))
    tilt = 0.38 * exp(-1.44 * a) * cos(a * 3.77)
    size = 0.76 + 0.24 * gate(a, 0, 0.76)
    land = 0
  } else if (id === 'drift') {
    const p = unit(a / 1.56)
    x -= w * 0.78 * (1 - p) ** 2.2
    y =
      h *
      (0.83 -
        0.086 * p -
        0.871 * p * (1 - p) -
        0.043 * abs(sin(max(a - 1.56, 0) * 14)) * exp(-max(a - 1.56, 0) * 4))
    tilt = -0.44 * (1 - p) + 0.09 * sin(p * turn)
    size = 0.51 + 0.49 * gate(a, 0.05, 1.39)
    land = gate(a, 0.91, 1.72)
  } else if (id === 'splash') {
    const pull = 1 - gate(a, 0.19, 1.77)
    size = 1 + (clean ? 0.32 : 0.81) * pull
    tilt = -0.22 * pull
    y += h * pull * (clean ? 0.14 : 0.366)
    land = 1 - pull
  } else if (id === 'camp') {
    const lift = 1 - gate(a, -0.07, 1.27)
    size = 1 - 0.31 * lift
    x += w * 0.34 * lift
    y -= h * 0.115 * lift
    tilt = lift * 0.14
    land = 1 - lift
  } else {
    const descent = 1 - gate(a, -0.09, 0.49)
    tilt = 0.071 * exp(-a * 2.93) * sin(a * 8)
    size = 0.91 + 0.09 * gate(a, 0.1, 0.61)
    y -= h * 0.175 * descent
    land = 1 - descent
  }
  const angle = tilt * (clean ? 0.5 : 1)
  const d = min(h * 0.576, (w * 0.79) / aspect) * (1 + 0.033 * gate(a, 1.95, 3.61)) * size
  const fw = (d * aspect) / rx,
    fh = d / ry
  const cy = y - d * 0.5
  const contact = land * (id === 'rocket' ? 0.89 : 0.72)
  const r = min(d * aspect * 0.68, w * 0.47)
  if (land) {
    glow(c, x, h * 0.748, r * 1.55, s * 0.056, ink, contact * 0.85)
    glow(c, x, h * 0.749, r, s * 0.019, '#020519', contact)
  }
  glow(c, x, cy, d * 0.61, d * 0.61, accent, 0.27 * e)
  // Keep all highlights inside the cutout. Reuse one compositing surface so
  // that a 48-frame product doesn't allocate a new HD buffer for every draw.
  let layer = buffers.get(c)
  if (!layer) {
    layer = canvas(min(sw, 1024), min(sh, 1024))
    buffers.set(c, layer)
  }
  const W = layer.canvas.width,
    H = layer.canvas.height
  layer.clearRect(0, 0, W, H)
  layer.drawImage(img, 0, 0, W, H)
  layer.save()
  layer.globalCompositeOperation = 'source-atop'
  const l = mx - rx / 2,
    b = mx + rx / 2
  const rim = stops(layer.createLinearGradient(l * W, 0, b * W, 0), [
    [0, accent + 'ab'],
    [0.062, accent + '34'],
    [0.16, ink + '14'],
    [0.33, ink + '00'],
    [0.7, ink + '00'],
    [0.86, ink + '1f'],
    [0.97, accent + '40'],
    [1, accent + 'ae'],
  ])
  fill(layer, rim, 0, 0, W, H)
  const sweep = gate(a, id === 'rocket' ? 2.31 : 2.63, id === 'rocket' ? 3.21 : 3.63)
  if (sweep > 0 && sweep < 1 && !clean) {
    const at = (l + rx * (1.7 * sweep - 0.35)) * W
    const sheen = stops(layer.createLinearGradient(at - W * 0.16, 0, at + W * 0.09, H * 0.028), [
      [0, '#fff0'],
      [0.26, '#ffffff12'],
      [0.57, '#ffffff56'],
      [0.68, '#ffffff17'],
      [1, '#fff0'],
    ])
    fill(layer, sheen, 0, 0, W, H)
  }
  layer.restore()
  c.save()
  c.translate(x, cy)
  c.rotate(angle)
  c.drawImage(layer.canvas, -fw * mx, -fh * my, fw, fh)
  c.restore()
  if (land && id !== 'camp') {
    // Fade the reflection in the product buffer after compositing the real
    // subject. This preserves the floor and avoids a rectangular crop.
    const lower = H * (my + ry * 0.5)
    layer.save()
    layer.globalCompositeOperation = 'destination-in'
    fill(
      layer,
      vertical(layer, lower - H * ry * 0.34, lower, [
        [0, '#0000'],
        [0.64, '#0005'],
        [1, '#000'],
      ]),
      0,
      0,
      W,
      H,
    )
    layer.restore()
    c.save()
    c.globalAlpha *= land * (id === 'drift' ? 0.16 : 0.34)
    c.translate(x, y)
    c.scale(1, -0.6)
    c.drawImage(layer.canvas, -fw * mx, -fh * my - d * 0.5, fw, fh)
    c.restore()
  }
  if (!clean && land > 0.91) {
    const p = 1 - gate(abs(a - (id === 'rocket' ? 2.99 : 3.45)), 0, 0.33)
    flare(c, x + min(r * 0.51, d * 0.26), cy - 0.41 * d, s * 0.236, '#ffffff', p * 0.9)
  }
}

function transition(c, q) {
  const { id, w, h, a, s, u, energy: e } = q
  if (id === 'drift' || id === 'dive') return
  if (id === 'camp') {
    const x = w * (1.36 - 1.89 * gate(a, -0.56, 0.82))
    const k = 1 - gate(abs(a), 0.02, 0.67)
    glow(c, x, h * 0.55, s * 0.89, s * 0.97, '#ff9524', k)
    glow(c, x, h * 0.5, s * 0.54, s * 0.72, '#fff3cb', k)
    flare(c, x, h * 0.48, s * 0.95, '#ffd694', e * k)
    return
  }
  const paint = id === 'rocket' ? '#ffe5ba' : '#d4fcff'
  const light = 1 - gate(abs(a), 0, 0.266)
  if (id === 'rocket' && a > -0.38 && a < 1.16)
    smoke(c, q, 0.68 * (1 - gate(a, 0.38, 1.16)), 0.74, '#ffe7e6', 1.92)
  if (light) {
    glow(c, w * 0.5, h * 0.64, h * 1.06, h * 0.96, paint, light)
    alpha(c, light * 0.94, () => fill(c, '#fff', 0, 0, w, h))
    flare(c, w * 0.5, h * (0.72 - sin(u) * 0.075), w, paint, light)
  }
}

export function sceneFrame(ctx, plates, frame, o, t, w, h) {
  const id = Object.hasOwn(colors, o.scene) ? o.scene : 'dive'
  const rocket = id === 'rocket'
  const u = unit(t / o.seconds) * 6,
    a = u - (rocket ? 2.32 : 1.04)
  const [accent, , ink] = colors[id]
  const q = {
    w,
    h,
    s: min(w, h),
    u,
    a,
    id,
    rocket,
    accent,
    ink,
    reference: plates[0],
    energy: o.energy === false ? 0.36 : 1,
  }
  ctx.save()
  ctx.imageSmoothingEnabled = true
  ctx.imageSmoothingQuality = 'high'
  if (rocket && a >= 0) runway(ctx, q)
  else {
    scenery(ctx, plates, q)
    if (rocket) booster(ctx, q)
    else landing(ctx, q)
  }
  if (!rocket || a >= 0) atmosphere(ctx, q, false)
  product(ctx, frame, q)
  if (!rocket || a >= 0) atmosphere(ctx, q, true)
  transition(ctx, q)
  // Keep title and CTA tracks legible without placing a bar over the product.
  const grad = vertical(ctx, 0, h, [
    [0, '#020715b9'],
    [0.163, '#02071500'],
    [rocket && a < 0 ? 0.79 : 0.72, '#02071500'],
    [0.863, rocket && a < 0 ? '#02071557' : '#0207159e'],
    [1, '#020715e0'],
  ])
  fill(ctx, grad, 0, 0, w, h)
  ctx.restore()
}
