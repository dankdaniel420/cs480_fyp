/* Sentinel trailer engine. Everything visible is a pure function of t (seconds).
   Scenes register with T.add({name, start, end, theme, build(el), frame(lt, el)}).
   frame() gets local time lt = t - start; it must set every style it owns from lt alone. */
(function () {
  const W = 1920, H = 1080, DURATION = 60, XF = 0.25
  const RM = matchMedia('(prefers-reduced-motion: reduce)').matches

  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v))
  const lerp = (a, b, p) => a + (b - a) * p
  const prog = (lt, a, b) => clamp((lt - a) / (b - a))
  function bezier(x1, y1, x2, y2) {
    return (x) => {
      if (x <= 0) return 0
      if (x >= 1) return 1
      let t = x
      for (let i = 0; i < 8; i++) {
        const bx = 3 * x1 * t * (1 - t) ** 2 + 3 * x2 * t * t * (1 - t) + t ** 3 - x
        if (Math.abs(bx) < 1e-5) break
        const d = 3 * x1 * (1 - t) ** 2 + 6 * (x2 - x1) * t * (1 - t) + 3 * (1 - x2) * t * t
        t = clamp(t - bx / (d || 1e-6))
      }
      return 3 * y1 * t * (1 - t) ** 2 + 3 * y2 * t * t * (1 - t) + t ** 3
    }
  }
  const ease = bezier(0.22, 1, 0.36, 1)
  const easeIn = bezier(0.55, 0, 0.78, 0) // exits
  // ~2-3% overshoot spring; plain ease under reduced motion.
  const spring = (p) => { p = clamp(p); if (RM) return ease(p); const c = 0.55, q = p - 1; return 1 + (c + 1) * q ** 3 + c * q * q }
  const blurPx = (px) => (RM || px < 0.05 ? 'none' : `blur(${px.toFixed(2)}px)`)

  function rng(seed) { // mulberry32
    let a = seed >>> 0
    return () => { a = (a + 0x6d2b79f5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
  }

  // innerHTML only when the string changes, so per-frame calls are cheap.
  function setHTML(el, html) { if (el.__html !== html) { el.innerHTML = html; el.__html = html } }

  // Masked word reveal. wordsHTML() once in build; revealWords() every frame.
  const esc = (s) => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;')
  const wordsHTML = (text) => text.split(' ').map((w) => `<span class="mw"><span class="wi">${esc(w)}</span></span>`).join(' ')
  function revealWords(el, lt, start, stagger = 0.06, dur = 0.55, exitAt = Infinity, exitDur = 0.3) {
    el.querySelectorAll('.wi').forEach((w, i) => {
      const pin = RM ? (lt >= start ? 1 : 0) : ease(prog(lt, start + i * stagger, start + i * stagger + dur))
      const pout = RM || !isFinite(exitAt) ? 0 : easeIn(prog(lt, exitAt + i * stagger * 0.7, exitAt + i * stagger * 0.7 + exitDur))
      w.style.transform = `translateY(${((1 - pin) * 110 - pout * 110).toFixed(2)}%)`
      if (RM) w.style.opacity = String(pin * (1 - (lt > exitAt ? 1 : 0)))
    })
  }

  // ---- mock data: core-db-07 memory utilization, 15-minute buckets ending 02:14 ----
  const OBS = [], FC = []
  ;(() => {
    const r = rng(7)
    for (let i = 0; i < 64; i++) {
      let v = 62 + (r() - 0.5) * 2.4 + Math.sin(i / 4.7) * 0.9
      if (i >= 46) { const k = (i - 46) / 17; v = 62 + 29 * k * k * (0.55 + 0.45 * k) + (i === 63 ? 0 : (r() - 0.5) * 1.4) }
      OBS.push(v)
    }
    OBS[63] = 91
    for (let j = 0; j <= 20; j++) { const m = 91 + 9 * (1 - Math.exp(-j / 4)), s = 0.4 + 0.27 * j; FC.push({ m, lo: m - s, hi: Math.min(100, m + s) }) }
  })()
  const timeOf = (i) => { const mins = (2 * 60 + 14 - (63 - i) * 15 + 24 * 60 * 2) % (24 * 60); return `${String(Math.floor(mins / 60)).padStart(2, '0')}:${String(mins % 60).padStart(2, '0')}` }

  /* Hero chart in the app's chart language (design.md → Charts). Returns an SVG string.
     o: {w,h, draw 0..1, grid 0..1, anomaly 0..1, forecast 0..1, threshold 0..1, stroke (px, default 4),
         recovered 0..1 (bends the tail back to ~62 %), breachLabel 0..1 ("Breach in ~45 min" label opacity)} */
  function heroChart(o) {
    const w = o.w, h = o.h, padL = 64, padB = 44, padT = 24, padR = 24
    const n = OBS.length + FC.length - 2 // last index
    const X = (i) => padL + (i / n) * (w - padL - padR)
    const Y = (v) => padT + (1 - (v - 50) / 50) * (h - padT - padB)
    const obs = OBS.map((v, i) => (o.recovered && i > 58 ? lerp(v, 62 + (i - 58) * 0.2, ease(clamp(o.recovered * 1.4 - (63 - i) * 0.08))) : v))
    const pts = obs.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`)
    let len = 0
    for (let i = 1; i < obs.length; i++) len += Math.hypot(X(i) - X(i - 1), Y(obs[i]) - Y(obs[i - 1]))
    const sw = o.stroke || 4
    const draw = o.draw == null ? 1 : o.draw
    const grid = o.grid == null ? 1 : o.grid
    let s = `<svg width="${w}" height="${h}" viewBox="0 0 ${w} ${h}" style="overflow:visible;font-family:'Source Sans 3';font-size:20px">`
    for (const v of [60, 70, 80, 90, 100]) {
      s += `<line x1="${padL}" x2="${w - padR}" y1="${Y(v)}" y2="${Y(v)}" style="stroke:var(--rule);opacity:${grid}" stroke-width="1"/>`
      s += `<text x="${padL - 12}" y="${Y(v) + 6}" text-anchor="end" style="fill:var(--ink-muted);opacity:${grid}">${v} %</text>`
    }
    s += `<line x1="${padL}" x2="${w - padR}" y1="${h - padB}" y2="${h - padB}" style="stroke:var(--ink)" stroke-width="1.5"/>`
    for (const i of [15, 31, 47, 63]) s += `<text x="${X(i)}" y="${h - padB + 30}" text-anchor="middle" style="fill:var(--ink-muted);opacity:${grid}">${timeOf(i)}</text>`
    // 15-minute grid ticks (ingest)
    if (o.ticks) for (let i = 0; i < 64; i += 1) { const a = clamp(o.ticks * 64 - i); if (a > 0) s += `<line x1="${X(i)}" x2="${X(i)}" y1="${h - padB}" y2="${h - padB + 6 + (i % 4 ? 0 : 4)}" style="stroke:var(--ink-muted);opacity:${a}" stroke-width="1"/>` }
    const an = o.anomaly || 0
    if (an > 0) {
      const x0 = X(55.5), x1 = X(63) + 8
      s += `<rect x="${x0}" y="${padT}" width="${(x1 - x0) * ease(an)}" height="${h - padT - padB}" style="fill:var(--anomaly)"/>`
    }
    const fc = o.forecast || 0
    if (fc > 0) {
      const k = Math.max(1, Math.round(ease(fc) * (FC.length - 1)))
      const xs = (j) => X(63 + j)
      let band = ''
      for (let j = 0; j <= k; j++) band += `${xs(j)},${Y(FC[j].hi)} `
      for (let j = k; j >= 0; j--) band += `${xs(j)},${Y(FC[j].lo)} `
      s += `<polygon points="${band}" style="fill:var(--band)"/>`
      s += `<line x1="${X(63)}" x2="${X(63)}" y1="${padT - 8}" y2="${h - padB}" style="stroke:var(--rule)" stroke-width="1.5"/>`
      s += `<text x="${X(63) + 8}" y="${padT + 8}" style="fill:var(--ink-muted);font-weight:600">Now</text>`
      s += `<polyline points="${FC.slice(0, k + 1).map((f, j) => `${xs(j)},${Y(f.m)}`).join(' ')}" fill="none" style="stroke:var(--ink-muted)" stroke-width="2.5" stroke-dasharray="8 6"/>`
    }
    const th = o.threshold || 0
    if (th > 0) {
      s += `<line x1="${padL}" x2="${padL + (w - padR - padL) * ease(th)}" y1="${Y(95)}" y2="${Y(95)}" style="stroke:var(--warning)" stroke-width="2" stroke-dasharray="2 5" stroke-linecap="round"/>`
      s += `<text x="${padL + 8}" y="${Y(95) - 10}" style="fill:var(--warning);font-weight:600;opacity:${th}">Limit 95 %</text>`
    }
    s += `<polyline points="${pts.join(' ')}" fill="none" style="stroke:var(--chart-line)" stroke-width="${sw}" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="${len.toFixed(1)}" stroke-dashoffset="${(len * (1 - draw)).toFixed(1)}"/>`
    if (draw > 0.98) {
      const yl = Y(obs[63])
      if (an > 0) {
        s += `<circle cx="${X(63)}" cy="${yl}" r="${7 * ease(an)}" style="fill:var(--highlight)"/>`
        s += `<text x="${X(63) - 12}" y="${yl - 18}" text-anchor="end" style="fill:var(--red-ink);font-weight:600;opacity:${an}">02:14</text>`
      } else s += `<circle cx="${X(63)}" cy="${yl}" r="6" style="fill:var(--chart-line)"/>`
    }
    // above the plot area, right-aligned, so it never sits on the forecast band or lines
    if (o.breachLabel) s += `<text x="${w - padR}" y="${padT - 12}" text-anchor="end" style="fill:var(--warning);font-weight:600;font-size:24px;opacity:${o.breachLabel}">Breach in ~45 min</text>`
    return s + '</svg>'
  }

  // StatusBadge in the app's markup, sized by the caller's font-size.
  const badge = (tone, word) => `<span class="sb"><i style="background:var(--${tone === 'neutral' ? 'ink-subtle' : tone})"></i>${esc(word)}</span>`

  // Seeded film grain: 6 feTurbulence tiles, cycled at 24 fps.
  const GRAIN = Array.from({ length: 6 }, (_, k) => `url("data:image/svg+xml;utf8,${encodeURIComponent(`<svg xmlns='http://www.w3.org/2000/svg' width='256' height='256'><filter id='n'><feTurbulence type='fractalNoise' baseFrequency='0.85' numOctaves='2' seed='${k * 13 + 3}' stitchTiles='stitch'/><feColorMatrix type='saturate' values='0'/></filter><rect width='256' height='256' filter='url(%23n)'/></svg>`)}")`)

  const scenes = []
  const T = { W, H, DURATION, RM, clamp, lerp, prog, ease, easeIn, spring, blurPx, rng, setHTML, wordsHTML, revealWords, esc, heroChart, badge, OBS, FC, timeOf, scenes,
    add(s) { scenes.push(s); scenes.sort((a, b) => a.start - b.start) } }
  window.T = T

  let stage, worldLight, worldDark, grain
  function init() {
    stage = document.getElementById('stage')
    worldLight = document.getElementById('world-light')
    worldDark = document.getElementById('world-dark')
    grain = document.getElementById('grain')
    for (const s of scenes) {
      s.el = document.createElement('div')
      s.el.className = 'scene' + (s.theme === 'dark' ? ' dark' : '')
      s.el.dataset.scene = s.name
      stage.insertBefore(s.el, grain)
      s.build(s.el)
    }
    fit(); addEventListener('resize', fit)
  }
  function fit() {
    const k = Math.min(innerWidth / W, innerHeight / H)
    stage.style.transform = `translate(${(innerWidth - W * k) / 2}px, ${(innerHeight - H * k) / 2}px) scale(${k})`
  }

  function render(t) {
    t = ((t % DURATION) + DURATION) % DURATION
    let darkness = 0
    for (const s of scenes) {
      const on = t >= s.start - 0.001 && t < s.end + XF
      s.el.style.display = on ? '' : 'none'
      if (!on) continue
      const lt = t - s.start
      let op = 1, bl = 0
      if (lt < XF && s.start > 0) { const p = ease(lt / XF); op = p; bl = 20 * (1 - p) }
      if (t > s.end) { const q = (t - s.end) / XF; op = Math.min(op, 1 - q); bl = Math.max(bl, 40 * q) }
      s.el.style.opacity = RM ? String(op) : op.toFixed(3)
      s.el.style.filter = blurPx(bl)
      // summed, so a dark→dark crossfade stays fully dark instead of dipping to grey
      if (s.theme === 'dark') darkness = Math.min(1, darkness + (t > s.end ? 1 - (t - s.end) / XF : lt < XF && s.start > 0 ? lt / XF : 1))
      s.frame(lt, s.el)
    }
    worldDark.style.opacity = darkness.toFixed(3)
    grain.style.backgroundImage = GRAIN[Math.floor(t * 24) % GRAIN.length]
    grain.style.opacity = (0.02 + 0.05 * darkness).toFixed(3)
    T.now = t
  }
  T.render = window.render = render

  // ---- playback: rAF clock, space = play/pause, arrows = prev/next scene ----
  let playing = true, base = 0, origin = null
  function tick(ms) {
    if (origin === null) origin = ms
    if (playing) render(base + (ms - origin) / 1000)
    requestAnimationFrame(tick)
  }
  function seek(t) { base = t; origin = null; render(t) }
  T.seek = seek
  addEventListener('keydown', (e) => {
    const t = T.now || 0
    if (e.code === 'Space') { e.preventDefault(); if (playing) { playing = false; base = t } else { playing = true; seek(t) } }
    if (e.code === 'ArrowRight' || e.code === 'ArrowLeft') {
      const starts = scenes.map((s) => s.start)
      const cur = starts.filter((s) => s <= t + 0.01).length - 1
      const next = e.code === 'ArrowRight' ? starts[(cur + 1) % starts.length] : starts[Math.max(0, t - starts[cur] > 0.5 ? cur : cur - 1)]
      seek(next + 0.001)
    }
  })
  T.start = () => {
    init()
    const q = new URLSearchParams(location.search)
    if (q.has('t')) { playing = false; base = +q.get('t'); render(base) } else requestAnimationFrame(tick)
  }
})()
