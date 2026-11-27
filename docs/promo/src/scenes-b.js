/* Scenes S6 (models), S7 (every15), S8 (carousel). Every style is a pure function of lt. */
(function () {
  const { clamp, prog, ease, easeIn, spring, blurPx, rng, setHTML, wordsHTML, revealWords, heroChart, badge, RM } = T
  const SP = () => window.SP || {}
  const call = (fn, arg) => { try { const f = SP()[fn]; return f ? f(arg) : '' } catch (e) { console.error('scenes-b', fn, e); return '' } }
  // pages.js page functions return a full 1920x1080 frame (shell + content).
  const page = (fn, theme, state) => call(fn, Object.assign({ theme, bell: 1 }, state || {}))
  const el$ = (html) => { const d = document.createElement('div'); d.innerHTML = html; return d.firstElementChild }

  // pulse-in for a layer starting at s (scale .96 -> 1, blur 10 -> 0)
  const inP = (lt, s, d = 0.45) => (RM ? (lt >= s ? 1 : 0) : spring(prog(lt, s, s + d)))

  /* ---------------- S6 models ---------------- */
  const MODELS = [
    { name: 'Forecasting', sub: 'Sees the next 12 hours, before a limit is crossed', svc: 'forecasting service' },
    { name: 'Prediction', sub: 'Names which resource is failing', svc: 'prediction service' },
    { name: 'Detection', sub: 'Confirms it is happening now', svc: 'detection service' },
  ]
  const EXPERTS = [
    ['cpu', 'Within its usual range', 0],
    ['iowait', 'Within its usual range', 0],
    ['load', 'Load average doubled', 0.8],
    ['swap', 'Swap out up 6×', 0.5],
  ]
  const SEG = 1.5
  T.add({
    name: 'models', start: 41.2, end: 45.7, theme: 'light',
    build(el) {
      const slot = (id, top, h, cls) => `<div class="abs" data-slot="${id}" style="left:120px;top:${top}px;width:800px;height:${h}px;overflow:hidden">` +
        MODELS.map((m, i) => `<div class="abs ${cls}" data-i="${i}" style="left:0;top:0;white-space:nowrap">${id === 'name' ? m.name : id === 'sub' ? m.sub : m.svc}</div>`).join('') + '</div>'
      el.innerHTML =
        `<div class="abs eyebrowT" style="left:120px;top:300px">Three models, one verdict</div>` +
        `<div class="abs" style="left:120px;top:318px;width:44px;height:4px;background:var(--red);display:none"></div>` +
        `<div class="abs" style="left:120px;top:352px;width:800px;height:140px;overflow:hidden;font-size:120px;line-height:140px;font-weight:700;letter-spacing:-0.02em">` +
        MODELS.map((m, i) => `<div class="abs nm" data-i="${i}" style="left:0;top:0;white-space:nowrap">${m.name}</div>`).join('') + '</div>' +
        `<div class="abs" style="left:120px;top:512px;width:800px;height:52px;overflow:hidden;font-size:36px;line-height:52px;color:var(--ink-muted)">` +
        MODELS.map((m, i) => `<div class="abs sbt" data-i="${i}" style="left:0;top:0;white-space:nowrap">${m.sub}</div>`).join('') + '</div>' +
        `<div class="abs" style="left:120px;top:590px;width:800px;height:32px;overflow:hidden;font-size:22px;line-height:32px;font-weight:600;color:var(--ink-subtle)">` +
        MODELS.map((m, i) => `<div class="abs sv" data-i="${i}" style="left:0;top:0;white-space:nowrap">${m.svc}</div>`).join('') + '</div>' +
        // right visuals
        [0, 1, 2].map((i) => `<div class="abs vis" data-i="${i}" style="left:960px;top:200px;width:880px;height:640px;transform-origin:50% 50%"></div>`).join('')
      // static prediction content (badge cells are replaced per frame)
      const v1 = el.querySelector('.vis[data-i="1"]')
      v1.innerHTML = EXPERTS.map(([n, note], k) =>
        `<div class="abs" style="left:0;top:${40 + k * 140}px;width:880px;height:116px;border-top:1px solid var(--rule)">` +
        `<div class="abs eyebrowT" style="left:0;top:14px">${n}</div>` +
        `<div class="abs bd" data-k="${k}" style="left:0;top:46px;font-size:40px;line-height:52px"></div>` +
        `<div class="abs nt" data-k="${k}" style="left:330px;top:52px;font-size:30px;line-height:44px;color:var(--ink-muted);white-space:nowrap">${note}</div></div>`).join('')
      el.__v = [0, 1, 2].map((i) => el.querySelector(`.vis[data-i="${i}"]`))
      el.__q = (s) => [...el.querySelectorAll(s)]
    },
    frame(lt, el) {
      const ph = clamp(Math.floor(lt / SEG), 0, 2)
      // text rolls: item i shown during [i*SEG, (i+1)*SEG); last stays
      for (const [sel, lead] of [['.nm', 0], ['.sbt', 0.06], ['.sv', 0.12]]) {
        el.__q(sel).forEach((n, i) => {
          const s = i === 0 ? 0.15 + lead : i * SEG + lead, e = (i + 1) * SEG + lead
          const y = (1 - ease(prog(lt, s, s + 0.5))) * 110 - (i === 2 ? 0 : easeIn(prog(lt, e - 0.3, e)) * 110)
          n.style.transform = `translateY(${y.toFixed(2)}%)`
          if (RM) n.style.opacity = ph === i ? '1' : '0'
        })
      }
      // visuals: blur-scale pulse
      el.__v.forEach((v, i) => {
        const s = i * SEG, e = (i + 1) * SEG
        const pin = i === 0 ? ease(prog(lt, 0.1, 0.55)) : ease(prog(lt, s, s + 0.45))
        const pout = i === 2 ? 0 : easeIn(prog(lt, e - 0.18, e))
        const vis = pin > 0 && pout < 1
        v.style.display = vis ? '' : 'none'
        if (!vis) return
        const sc = (0.94 + 0.06 * pin) * (1 + 0.04 * pout)
        v.style.opacity = (pin * (1 - pout)).toFixed(3)
        v.style.transform = `scale(${sc.toFixed(4)})`
        v.style.filter = blurPx(10 * (1 - pin) + 10 * pout)
        if (i === 0) {
          const l = lt - 0.1
          setHTML(v, `<div class="abs" style="left:0;top:40px">${heroChart({ w: 880, h: 560, draw: ease(prog(l, 0, 0.9)), grid: ease(prog(l, 0, 0.4)), forecast: ease(prog(l, 0.5, 1.2)), threshold: ease(prog(l, 0.7, 1.2)), breachLabel: ease(prog(l, 1.0, 1.35)).toFixed(2) * 1 })}</div>`)
        } else if (i === 2) {
          const l = lt - s
          setHTML(v, `<div class="abs" style="left:0;top:40px">${heroChart({ w: 880, h: 560, draw: ease(prog(l, 0, 0.6)), anomaly: ease(prog(l, 0.5, 1.0)) })}</div>`)
        } else {
          const l = lt - s
          el.__q('.bd').forEach((b) => {
            const k = +b.dataset.k, [, , at] = EXPERTS[k]
            const crit = at > 0 && l >= 0.45 + at - 0.3
            setHTML(b, badge(crit ? 'critical' : 'positive', crit ? 'Critical' : 'Normal'))
            const row = b.parentElement
            const rp = ease(prog(l, 0.08 + k * 0.07, 0.5 + k * 0.07))
            row.style.opacity = rp.toFixed(3)
            row.style.transform = `translateY(${((1 - rp) * 24).toFixed(1)}px)`
            const flash = crit ? ease(prog(l, 0.15 + at, 0.5 + at)) : 0
            b.style.transform = `scale(${(1 + 0.08 * Math.sin(flash * Math.PI)).toFixed(3)})`
            b.style.transformOrigin = '0 50%'
            row.querySelector('.nt').style.color = crit ? 'var(--ink)' : 'var(--ink-muted)'
          })
        }
      })
    },
  })

  /* ---------------- S7 every interval ---------------- */
  const STAGES = ['Incoming', 'Cleaning', 'Detection', 'Prediction', 'Forecasting', 'Judge', 'Root cause', 'Thresholds', 'Model health', 'Feedback', 'Notifications', 'Audit log']
  const MINI = { x: 960 - 403, y: 440 - 227, w: 806, h: 454 }
  const S7 = (() => { // seeded scatter, rejection sampled, computed once
    const r = rng(1507), out = []
    const boxes = [{ x: MINI.x - 50, y: MINI.y - 40, w: MINI.w + 100, h: MINI.h + 80 }, { x: 0, y: 770, w: 1920, h: 310 }]
    let guard = 0
    while (out.length < 12 && guard++ < 20000) {
      const i = out.length, w = 40 + STAGES[i].length * 14, h = 44
      const x = 70 + r() * (1920 - 140 - w), y = 60 + r() * (760 - 60 - h)
      const b = { x: x - 30, y: y - 24, w: w + 60, h: h + 48 }
      const hit = (a, c) => a.x < c.x + c.w && a.x + a.w > c.x && a.y < c.y + c.h && a.y + a.h > c.y
      if (boxes.some((c) => hit(b, c)) || out.some((o) => hit(b, o.b))) continue
      out.push({ x, y, w, h, b })
    }
    // pipeline order runs clockwise around the miniature so the red line loops around it
    const ang = (o) => Math.atan2(o.y + 22 - 440, o.x + o.w / 2 - 960)
    out.sort((a, b) => ((ang(a) + 2.4 + 2 * Math.PI) % (2 * Math.PI)) - ((ang(b) + 2.4 + 2 * Math.PI) % (2 * Math.PI)))
    // path through marker squares in pipeline order
    let L = 0
    const pts = out.map((o) => [o.x - 22, o.y + o.h / 2])
    const cum = [0]
    for (let i = 1; i < pts.length; i++) { L += Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]); cum.push(L) }
    return { nodes: out, pts, cum, L }
  })()
  T.add({
    name: 'every15', start: 45.7, end: 49.7, theme: 'dark',
    build(el) {
      const n = S7.nodes
      el.innerHTML =
        `<svg class="abs" width="1920" height="1080" style="left:0;top:0"><polyline class="trace" points="${S7.pts.map((p) => p.map((v) => v.toFixed(1)).join(',')).join(' ')}" fill="none" stroke="var(--red)" stroke-width="3" stroke-linejoin="round" stroke-dasharray="${S7.L.toFixed(1)}" stroke-dashoffset="${S7.L.toFixed(1)}"/></svg>` +
        n.map((o, i) => `<div class="abs st" data-i="${i}" style="left:${o.x.toFixed(1)}px;top:${o.y.toFixed(1)}px;height:${o.h}px;font-size:32px;line-height:${o.h}px;font-weight:600;white-space:nowrap;background:var(--canvas);padding:0 10px 0 0">` +
          `<i class="mk" style="position:absolute;left:-30px;top:${o.h / 2 - 7}px;width:14px;height:14px;background:var(--line)"></i><span class="lb">${STAGES[i]}</span></div>`).join('') +
        `<div class="abs mini" style="left:${MINI.x}px;top:${MINI.y}px;width:${MINI.w}px;height:${MINI.h}px;border:1px solid var(--rule);overflow:hidden;background:var(--canvas);transform-origin:50% 50%">` +
        `<div class="dark" style="width:1920px;height:1080px;transform:scale(0.42);transform-origin:0 0;background:var(--canvas)">${page('overview', 'dark', { resolved: true })}</div></div>` +
        `<div class="abs ttl" style="left:0;width:1920px;top:810px;text-align:center;font-size:110px;line-height:130px;font-weight:700;letter-spacing:-0.02em">${wordsHTML('Every interval, in real time')}</div>`
      el.__st = [...el.querySelectorAll('.st')]
      el.__mini = el.querySelector('.mini')
      el.__trace = el.querySelector('.trace')
      el.__ttl = el.querySelector('.ttl')
    },
    frame(lt, el) {
      const mp = RM ? (lt > 0.05 ? 1 : 0) : spring(prog(lt, 0, 0.7))
      el.__mini.style.transform = `scale(${(0.97 + 0.03 * mp).toFixed(4)})`
      el.__mini.style.opacity = clamp(mp * 1.5).toFixed(3)
      el.__mini.style.filter = blurPx(10 * (1 - clamp(mp)))
      revealWords(el.__ttl, lt, 0.25)
      const tp = ease(prog(lt, 2.0, 3.45)), len = tp * S7.L
      el.__trace.style.strokeDashoffset = (S7.L * (1 - tp)).toFixed(1)
      el.__st.forEach((n, i) => {
        const a = ease(prog(lt, 0.2 + i * 0.05, 0.75 + i * 0.05))
        const w1 = lt >= 1.0 + i * 0.09 && lt < 1.0 + i * 0.09 + 0.3
        const lit = w1 || (tp > 0 && len >= S7.cum[i] - 1) || lt >= 3.6
        n.style.opacity = a.toFixed(3)
        n.style.transform = `translateY(${((1 - a) * 14).toFixed(1)}px)`
        n.querySelector('.lb').style.color = lit ? 'var(--red-ink)' : 'var(--ink-muted)'
        n.querySelector('.mk').style.background = lit ? 'var(--red)' : 'var(--line)'
      })
    },
  })

  /* ---------------- S8 carousel ---------------- */
  const PAGES = [
    ['Operations overview', 'overview', 'The whole fleet at a glance: health, live incidents and the hosts under most pressure.'],
    ['Machine metrics', 'metrics', 'Every metric for any host: the last 24 hours and a 12-hour forecast.'],
    ['Incidents', 'incidents', 'Every flag the judge has grouped into incidents, filterable by severity, owner and source.'],
    ['Root cause', 'incident', 'One incident end to end: which models flagged it, why it happened and who owns it.'],
    ['Detection thresholds', 'thresholds', 'The confirm line the judge uses, with a history of every change and why.'],
    ['Model health', 'modelHealth', 'Precision and recall for each expert, and a flag when it is time to retrain.'],
    ['Audit log', 'audit', 'Every acknowledgement, label and threshold change, with who did it and when.'],
  ]
  const STEP = 0.9, GLIDE = 0.5
  const posAt = (lt) => {
    const k = clamp(Math.floor(lt / STEP), 0, PAGES.length - 1), f = lt - k * STEP
    return Math.min(PAGES.length - 1, k + (k >= PAGES.length - 1 ? 0 : ease(prog(f, STEP - GLIDE, STEP))))
  }
  T.add({
    name: 'carousel', start: 49.7, end: 56.0, theme: 'light',
    build(el) {
      el.innerHTML =
        `<div class="abs car" style="left:0;top:0;width:1920px;height:1080px;perspective:1600px;perspective-origin:50% 40%">` +
        PAGES.map(([, f], i) => `<div class="abs cd" data-i="${i}" style="left:960px;top:410px;width:0;height:0"><div style="position:absolute;left:-960px;top:-540px;width:1920px;height:1080px;transform:scale(0.5);transform-origin:50% 50%;background:var(--canvas);outline:2px solid var(--rule)">${page(f, 'light')}</div></div>`).join('') + '</div>' +
        `<div class="abs" style="left:0;top:752px;width:1920px;height:124px;overflow:hidden">` +
        PAGES.map(([t, , d], i) => `<div class="abs tt" data-i="${i}" style="left:0;width:1920px;top:0;height:124px;text-align:center;white-space:nowrap"><div style="font-size:48px;line-height:72px;font-weight:700">${t}</div><div style="font-size:30px;line-height:44px;color:var(--ink-muted)">${d}</div></div>`).join('') + '</div>'
      el.__cd = [...el.querySelectorAll('.cd')]
      el.__tt = [...el.querySelectorAll('.tt')]
      el.__car = el.querySelector('.car')
    },
    frame(lt, el) {
      const pos = posAt(lt)
      const ep = RM ? (lt > 0.05 ? 1 : 0) : spring(prog(lt, 0, 0.6))
      el.__car.style.transform = `scale(${(0.97 + 0.03 * ep).toFixed(4)})`
      el.__car.style.opacity = clamp(ep * 1.5).toFixed(3)
      el.__cd.forEach((c, i) => {
        const d = i - pos, a = Math.abs(d), s = Math.sign(d), m = Math.min(a, 1)
        const x = s * (m * 640 + Math.max(0, a - 1) * 260)
        const op = a <= 1 ? 1 : clamp(1 - (a - 1) * 0.8) * (a > 2.2 ? 0 : 1)
        c.style.display = op > 0.01 ? '' : 'none'
        c.style.opacity = op.toFixed(3)
        c.style.transform = `translate3d(${x.toFixed(1)}px,0,${(-260 * m).toFixed(1)}px) rotateY(${(-s * 25 * m).toFixed(2)}deg)`
        c.style.filter = blurPx(6 * m)
        c.style.zIndex = String(100 - Math.round(a * 10))
      })
      // title roll: title i is active while pos rounds to i
      el.__tt.forEach((t, i) => {
        const d = i - pos
        const y = clamp(d, -1, 1) * 110 // approaching from below (d>0), leaving upward (d<0)
        t.style.transform = `translateY(${y.toFixed(2)}%)`
        t.style.opacity = RM ? (Math.abs(d) < 0.5 ? '1' : '0') : '1'
      })
    },
  })
})()
