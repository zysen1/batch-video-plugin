// Real mesh frames from the studio. Foreground and effect tracks stay
// independent from the reference artwork. A title is never treated as news.
const unit = (x) => Math.min(1, Math.max(0, x))
const ease = (x) => {
  x = unit(x)
  return x * x * (3 - 2 * x)
}
function background(c, img, w, h, zoom = 1) {
  const sw = img.naturalWidth,
    sh = img.naturalHeight
  const f = Math.max(w / sw, h / sh) * zoom
  if (f * sw > w * 1.62) {
    // Portrait crop would hide the action. Keep the complete middle of the shot.
    const b = 1.19 * f
    c.save()
    c.filter = 'blur(24px) brightness(.66)'
    c.drawImage(img, (w - sw * b) / 2, (h - sh * b) / 2, sw * b, sh * b)
    c.restore()
    const s = (w / sw) * zoom
    c.drawImage(img, (w - sw * s) / 2, (h - sh * s) / 2, sw * s, sh * s)
    return
  }
  c.drawImage(img, (w - sw * f) / 2, (h - sh * f) / 2, sw * f, sh * f)
}
function bloom(c, x, y, r, tint, alpha) {
  const grad = c.createRadialGradient(x, y, 0, x, y, r)
  grad.addColorStop(0, 'rgba(' + tint + ',' + unit(alpha) + ')')
  grad.addColorStop(1, 'rgba(' + tint + ',0)')
  c.fillStyle = grad
  c.fillRect(x - r, y - r, r * 2, r * 2)
}
export function sceneFrame(ctx, plates, frame, o, t, w, h) {
  const id = o.scene
  const rocket = id === 'rocket',
    camp = id === 'camp',
    drift = id === 'drift',
    splash = id === 'splash'
  const u = (t / o.seconds) * 6,
    start = rocket ? 2.32 : 1.04
  const a = u - start
  const fade = ease(a / 0.5)
  const scale = Math.min(w * 1.26, h * 0.73)
  const arrival = rocket ? plates.length - 1 : 0
  let x = w / 2,
    y = h * 0.45,
    size = scale,
    angle = 0
  ctx.save()
  background(
    ctx,
    plates[rocket && a < 0 ? Math.floor((u / start) * arrival) : arrival],
    w,
    h,
    rocket ? 1 : 1 + 0.065 * ease(u / 1.4),
  )
  if (!rocket) {
    const g = ctx.createLinearGradient(0, 0, 0, h)
    g.addColorStop(0, 'rgba(12,25,25,.08)')
    g.addColorStop(0.56, 'rgba(22,34,39,' + (0.12 + 0.2 * fade) + ')')
    g.addColorStop(1, 'rgba(13,29,35,.70)')
    ctx.fillStyle = g
    ctx.fillRect(0, 0, w, h)
  }
  if (a >= 0) {
    if (drift) {
      const f = unit(a / 1.78)
      x = w * (0.04 + 0.46 * ease(f * 1.55))
      y = h * (0.57 - 0.9 * f * (1 - f))
      angle = -0.38 * (1 - f)
      size *= 0.52 + 0.48 * ease(f * 1.6)
    } else if (id === 'dive') {
      const rise = 1 - Math.exp(-a * 3.2) * Math.cos(a * 4.4)
      x -= 0.32 * w * Math.exp(-3 * a)
      y += h * (1 - rise) * 0.76
      angle = 0.34 * Math.exp(-a * 1.9) * Math.sin(3 * a)
      ctx.beginPath()
      ctx.moveTo(w * 0.48, -6)
      ctx.quadraticCurveTo(w * (0.35 + 0.08 * Math.sin(4 * a)), h * 0.1, x, y)
      ctx.lineWidth = 3
      ctx.strokeStyle = 'rgba(232,237,218,' + (1 - ease(a / 1.6)) + ')'
      ctx.stroke()
    } else if (splash) {
      size *= 1 + 0.95 * (1 - ease(a / 1.27))
      angle = 0.24 * (1 - ease(a / 1.5))
    } else if (camp) {
      size *= 0.86
      y = h * 0.46
      x += w * 0.12 * (1 - ease(a / 1.3))
      ctx.fillStyle = '#805237'
      ctx.fillRect(0, h * 0.743, w, h * 0.092)
      ctx.fillStyle = '#442d22'
      ctx.fillRect(0, h * 0.82, w, h * 0.04)
      for (let i = 0; i < 12; i++) {
        ctx.fillStyle = 'rgba(241,173,100,.13)'
        ctx.fillRect(w * 0.13 * Math.sin(i), h * (0.746 + i * 0.006), w * 0.92, 1.4)
      }
    } else {
      y = h * 0.466
      size *= 1 + 0.056 * ease(a / 2)
    }
    const shadow = ctx.createRadialGradient(0, 0, 0, 0, 0, size * 0.3)
    shadow.addColorStop(0, 'rgba(9,17,15,.52)')
    shadow.addColorStop(1, '#080e0c00')
    ctx.save()
    ctx.translate(x, h * (camp ? 0.777 : drift ? 0.86 : 0.783))
    ctx.scale(1, 0.119)
    ctx.fillStyle = shadow
    ctx.fillRect(-size, -size, size * 2, size * 2)
    ctx.restore()
    ctx.save()
    ctx.translate(x, y)
    ctx.rotate(angle)
    const aspect = frame.naturalWidth / frame.naturalHeight
    const fw = size * Math.min(1, aspect),
      fh = size / Math.max(1, aspect)
    ctx.drawImage(frame, -fw / 2, -fh / 2, fw, fh)
    ctx.restore()
  }
  if (drift && Math.abs(a) < 0.48) {
    const at = w * (-0.8 + 2.6 * ease((a + 0.48) / 0.96)),
      r = Math.max(w * 0.65, h * 0.6)
    ctx.save()
    ctx.translate(at, h * 0.51)
    ctx.rotate(a * 5)
    ctx.fillStyle = '#1e2424'
    ctx.beginPath()
    ctx.arc(0, 0, r, 0, 2 * Math.PI)
    ctx.fill()
    ctx.strokeStyle = '#565958'
    ctx.lineWidth = r * 0.11
    for (let i = 0; i < 8; i++) {
      ctx.rotate(Math.PI / 4)
      ctx.beginPath()
      ctx.moveTo(0, 0)
      ctx.lineTo(0, r * 0.72)
      ctx.stroke()
    }
    ctx.restore()
  } else if (rocket || splash) {
    const b = 1 - ease(Math.abs(a) / 0.28)
    if (b) {
      ctx.fillStyle = 'rgba(255,255,255,' + b + ')'
      ctx.fillRect(0, 0, w, h)
    }
  } else if (camp) {
    bloom(ctx, w * (1.6 - 2.4 * ease((a + 0.58) / 1.4)), h * 0.51, h * 0.6, '255,181,81', 0.93)
  }
  if (a > -0.3 && a < 2.6 && (splash || drift || rocket || camp)) {
    for (let i = 0; i < 48; i++) {
      const f = unit((a + 0.29 - (i % 8) * 0.08) / 1.9)
      if (f <= 0 || f >= 1) continue
      const dir = i % 2 ? 1 : -1
      const px = w * (0.5 + dir * (0.09 + (i % 9) * 0.042 + 0.45 * f))
      const py =
        h *
        ((camp ? 0.82 : rocket ? 0.81 : drift ? 0.86 : 0.56) -
          (f * (camp ? 0.57 : 0.92) * (i % 7)) / 7 +
          (splash ? 0.73 : 0) * f * f)
      const strength = Math.sin(Math.PI * f)
      bloom(
        ctx,
        px,
        py,
        ((drift || rocket ? 32 + (i % 9) * 6 : 4 + (i % 10)) * w) / 720,
        drift ? '255,186,111' : camp ? '255,184,81' : '232,248,255',
        strength * (drift || rocket ? 0.34 : 0.87),
      )
    }
  }
  ctx.restore()
}
