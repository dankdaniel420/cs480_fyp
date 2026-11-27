/* Scenes S1–S5 and S9. See engine.js for the contract; pages come from pages.js (window.SP). */
(function () {
  const { ease, easeIn, spring, prog, lerp, clamp, blurPx, rng, setHTML, wordsHTML, revealWords, heroChart, badge, esc } = T

  // ---- shared helpers ----
  const RCA_LEN = 'Memory on core-db-07 has climbed for 40 minutes since the 01:30 batch-settlement job started. Swap out rose 6× and load average doubled. The job\'s worker pool is not releasing memory.'.length +
    'Restart the batch-settlement workers on core-db-07 and cap the pool at 8.'.length
  const has = (f) => window.SP && typeof SP[f] === 'function'
  const page = (f, s) => (has(f) ? SP[f](s || {}) : `<div style="padding:64px;font-size:28px;color:var(--ink-muted)">pages.js: SP.${f} missing</div>`)

  // Element position in the 1920×1080 frame's own coordinates, whatever transforms sit above it.
  function hook(frame, name) {
    const el = frame.querySelector(`[data-hook="${name}"]`)
    if (!el) return null
    const f = frame.getBoundingClientRect(), r = el.getBoundingClientRect(), k = f.width / 1920 || 1
    return { x: (r.left - f.left) / k, y: (r.top - f.top) / k, w: r.width / k, h: r.height / k, cx: (r.left - f.left + r.width / 2) / k, cy: (r.top - f.top + r.height / 2) / k }
  }
  // Camera: zoom z centred on (fx, fy) in frame coords, inside a VW×VH viewport. A frame smaller than the
  // viewport is centred; a larger one is clamped so it always fills the viewport.
  function camera(el, z, fx, fy, VW = 1920, VH = 1080) {
    const fw = 1920 * z, fh = 1080 * z
    const tx = fw <= VW ? (VW - fw) / 2 : clamp(VW / 2 - fx * z, VW - fw, 0)
    const ty = fh <= VH ? (VH - fh) / 2 : clamp(VH / 2 - fy * z, VH - fh, 0)
    el.style.transform = `translate(${tx.toFixed(2)}px, ${ty.toFixed(2)}px) scale(${z.toFixed(4)})`
    return (x, y) => ({ x: tx + x * z, y: ty + y * z })
  }
  const CURSOR = `<svg class="cursor" viewBox="0 0 24 24"><path d="M4 2 L4 19 L8.6 14.8 L11.6 21.4 L14.4 20.2 L11.4 13.6 L17.6 13.6 Z" fill="#1a1a1a" stroke="#ffffff" stroke-width="1.4" stroke-linejoin="round"/></svg>`
  // Cursor glides from a→b over [t0,t1], clicks at tc (ring + press).
  function cursor(cur, ring, lt, a, b, t0, t1, tc, visibleFrom = t0 - 0.2) {
    if (!a || !b || lt < visibleFrom) { cur.style.display = ring.style.display = 'none'; return }
    const p = ease(prog(lt, t0, t1))
    const press = lt > tc && lt < tc + 0.12 ? 0.86 : 1
    cur.style.display = ''
    cur.style.opacity = String(prog(lt, visibleFrom, visibleFrom + 0.15))
    cur.style.transform = `translate(${lerp(a.x, b.x, p) - 6}px, ${lerp(a.y, b.y, p) - 3}px) scale(${press})`
    const rp = prog(lt, tc, tc + 0.4)
    ring.style.display = rp > 0 && rp < 1 ? '' : 'none'
    const r = 10 + 30 * ease(rp)
    ring.style.cssText += `;left:${b.x - r}px;top:${b.y - r}px;width:${2 * r}px;height:${2 * r}px;opacity:${(1 - rp).toFixed(2)}`
  }
  // Masked roll between stacked items: k is the (fractional) index shown.
  const rollHTML = (items, cls, h) => `<div style="height:${h}px;overflow:hidden"><div class="roll">${items.map((s) => `<div class="${cls}" style="height:${h}px;line-height:${h}px;white-space:nowrap">${s}</div>`).join('')}</div></div>`
  const setRoll = (el, k, h) => { el.querySelector('.roll').style.transform = `translateY(${(-k * h).toFixed(2)}px)` }
  // Eased step index: holds on each integer, glides over `glide` s after each boundary.
  const stepK = (lt, bounds, glide = 0.45) => bounds.reduce((k, b, i) => (i === 0 ? k : k + ease(prog(lt, b, b + glide))), 0)

  // ============ S1 HOOK (dark) 0.0–3.2 ============
  const ALERTS = [
    ['critical', 'CPU above 90 %', 'web-edge-03'], ['warning', 'Swap out rising', 'batch-11'], ['warning', 'Load average high', 'mq-broker-02'],
    ['critical', 'Disk queue saturated', 'etl-04'], ['warning', 'Memory above 85 %', 'auth-api-05'], ['critical', 'CPU above 90 %', 'pay-gw-02'],
    ['warning', 'Write operations spiking', 'cache-09'], ['warning', 'Load average high', 'web-edge-01'], ['critical', 'Swap out rising', 'core-db-07'],
    ['warning', 'I/O wait above 40 %', 'etl-02'], ['critical', 'Bandwidth above 95 %', 'web-edge-05'], ['warning', 'CPU above 90 %', 'batch-07'],
    ['warning', 'Memory above 85 %', 'mq-broker-01'], ['critical', 'Load average high', 'auth-api-02'], ['warning', 'Disk queue saturated', 'cache-03'],
    ['critical', 'Memory above 85 %', 'core-db-07'], ['warning', 'Swap out rising', 'etl-04'], ['warning', 'CPU above 90 %', 'web-edge-03'],
    ['critical', 'Request rate dropped', 'pay-gw-01'], ['warning', 'I/O wait above 40 %', 'batch-11'], ['critical', 'Load average high', 'core-db-07'],
    ['warning', 'CPU above 90 %', 'mq-broker-02'], ['warning', 'Memory above 85 %', 'web-edge-02'], ['critical', 'Swap out rising', 'auth-api-05'],
  ]
  // Story: someone asleep at 02:14 → the alarm rings → alerts flood the whole frame → they fold into one red line.
  const RING = 1.1, FLOOD = [1.3, 2.5], FOLD = [2.55, 2.9]
  const r1 = rng(42)
  const CARDS = Array.from({ length: 60 }, (_, i) => ({ a: ALERTS[i % ALERTS.length], x: -60 + r1() * 1600, y: -30 + r1() * 1040, rot: (r1() - 0.5) * 5,
    t: FLOOD[0] + (FLOOD[1] - FLOOD[0]) * (1 - (1 - i / 60) ** 2), mins: 14 - Math.floor(i / 6) }))
  const CLOCK_SVG = `<svg class="cbody" width="220" height="236" viewBox="-40 0 280 230" style="overflow:visible;transform-origin:50% 60%">
            <path class="rg" d="M -6 78 Q -26 112 -6 146 M -22 64 Q -50 112 -22 160" fill="none" stroke="#e60000" stroke-width="7" stroke-linecap="round"/>
            <path class="rg" d="M 206 78 Q 226 112 206 146 M 222 64 Q 250 112 222 160" fill="none" stroke="#e60000" stroke-width="7" stroke-linecap="round"/>
            <line x1="100" y1="10" x2="100" y2="34" style="stroke:var(--ink)" stroke-width="8" stroke-linecap="round"/>
            <circle cx="50" cy="44" r="24" style="fill:var(--ink)"/><circle cx="150" cy="44" r="24" style="fill:var(--ink)"/>
            <line x1="52" y1="182" x2="34" y2="212" style="stroke:var(--ink)" stroke-width="9" stroke-linecap="round"/>
            <line x1="148" y1="182" x2="166" y2="212" style="stroke:var(--ink)" stroke-width="9" stroke-linecap="round"/>
            <circle cx="100" cy="118" r="80" style="fill:var(--surface);stroke:var(--ink)" stroke-width="9"/>
            ${Array.from({ length: 12 }, (_, i) => { const a = (i * 30 * Math.PI) / 180; return `<line x1="${100 + 62 * Math.sin(a)}" y1="${118 - 62 * Math.cos(a)}" x2="${100 + 70 * Math.sin(a)}" y2="${118 - 70 * Math.cos(a)}" style="stroke:var(--ink-muted)" stroke-width="${i % 3 ? 3 : 5}"/>` }).join('')}
            <line x1="100" y1="118" x2="${100 + 38 * Math.sin((67 * Math.PI) / 180)}" y2="${118 - 38 * Math.cos((67 * Math.PI) / 180)}" style="stroke:var(--ink)" stroke-width="9" stroke-linecap="round"/>
            <line x1="100" y1="118" x2="${100 + 58 * Math.sin((84 * Math.PI) / 180)}" y2="${118 - 58 * Math.cos((84 * Math.PI) / 180)}" style="stroke:var(--ink)" stroke-width="6" stroke-linecap="round"/>
            <circle cx="100" cy="118" r="8" fill="#e60000"/>
          </svg>`
  // Line-drawn bedroom: bed, sleeper under a blanket, bedside table with the alarm clock.
  const ROOM_SVG = `<svg class="abs" width="1920" height="1080" style="left:0;top:0;overflow:visible" fill="none" stroke-linecap="round" stroke-linejoin="round">
      <line x1="260" y1="832" x2="1700" y2="832" style="stroke:var(--rule)" stroke-width="3"/>
      <rect x="500" y="540" width="26" height="292" style="fill:var(--surface);stroke:var(--ink)" stroke-width="6"/>
      <rect x="526" y="742" width="830" height="58" style="fill:var(--surface);stroke:var(--ink)" stroke-width="6"/>
      <line x1="1340" y1="800" x2="1340" y2="832" style="stroke:var(--ink)" stroke-width="6"/>
      <rect x="526" y="700" width="830" height="42" style="fill:var(--panel);stroke:var(--ink)" stroke-width="6"/>
      <rect x="548" y="640" width="200" height="62" rx="30" style="fill:var(--surface);stroke:var(--ink)" stroke-width="6"/>
      <g class="head" style="transform-box:fill-box;transform-origin:50% 100%">
        <circle cx="650" cy="636" r="50" style="fill:var(--surface);stroke:var(--ink)" stroke-width="6"/>
        <path d="M 606 612 C 620 578, 680 574, 698 606" style="stroke:var(--ink)" stroke-width="6"/>
        <path class="eye-shut" d="M 666 642 Q 678 652 690 642" style="stroke:var(--ink)" stroke-width="5"/>
        <circle class="eye-open" cx="678" cy="642" r="7" style="fill:var(--ink)"/>
      </g>
      <path d="M 700 700 C 760 606, 900 590, 1010 612 S 1260 640 1356 664 L 1356 700 Z" style="fill:var(--panel);stroke:var(--ink)" stroke-width="6"/>
      <path d="M 790 660 C 860 640, 940 640, 1000 650" style="stroke:var(--ink-subtle)" stroke-width="4"/>
      <rect x="1420" y="700" width="210" height="132" style="fill:var(--surface);stroke:var(--ink)" stroke-width="6"/>
      <line x1="1420" y1="764" x2="1630" y2="764" style="stroke:var(--ink-subtle)" stroke-width="4"/>
      ${[0, 1, 2].map((k) => `<text class="zz" x="0" y="0" style="fill:var(--ink-muted);font-family:'Source Sans 3';font-weight:700;font-size:${34 + k * 12}px">z</text>`).join('')}
    </svg>`
  T.add({
    name: 'hook', start: 0, end: 3.2, theme: 'dark',
    build(el) {
      el.innerHTML = `
        <div class="abs room" style="left:0;top:0;width:1920px;height:1080px">${ROOM_SVG}
          <div class="abs clock" style="left:1415px;top:476px;width:220px;text-align:center">${CLOCK_SVG}</div></div>
        <div class="abs flash" style="left:0;top:0;width:1920px;height:1080px;background:var(--red);pointer-events:none"></div>
        ${CARDS.map((c) => `<div class="abs card" style="width:440px;padding:18px 22px;background:var(--surface);border:1px solid var(--rule);font-size:24px;line-height:30px">
          <div style="display:flex;justify-content:space-between;align-items:center">${badge(c.a[0], c.a[1])}<span class="tab" style="color:var(--ink-muted);font-size:20px">02:${String(Math.max(0, c.mins)).padStart(2, '0')}</span></div>
          <div style="color:var(--ink-muted);font-size:20px;margin-top:4px">${c.a[2]}</div></div>`).join('')}
        <div class="abs counter" style="left:72px;top:56px;z-index:200;background:var(--canvas);padding:16px 28px 18px 24px;border-left:4px solid var(--red)"><div class="eyebrowT">Alerts tonight</div><div class="tab cnt" style="font-size:96px;line-height:104px;font-weight:300">0</div></div>
        <svg class="abs" width="1920" height="1080" style="left:0;top:0;overflow:visible;z-index:210"><path class="line" d="M -20 640 L 760 640 C 1000 640 1180 636 1340 610 S 1640 470 1940 380" fill="none" stroke="#e60000" stroke-width="5" stroke-linecap="round"/></svg>`
      el.__cards = [...el.querySelectorAll('.card')]
      el.__zz = [...el.querySelectorAll('.zz')]
      const line = el.querySelector('.line'); el.__len = line.getTotalLength(); el.__line = line
      line.style.strokeDasharray = el.__len
    },
    frame(lt, el) {
      const fold = easeIn(prog(lt, FOLD[0], FOLD[1]))
      // the sleeper: z's drift up until the alarm, then the head jolts and the eyes open
      const awake = lt >= RING
      el.__zz.forEach((z, k) => {
        const ph = (lt * 0.7 + k / 3) % 1
        z.setAttribute('x', (712 + ph * 70 + k * 22).toFixed(1)); z.setAttribute('y', (590 - ph * 150).toFixed(1))
        z.style.opacity = (Math.sin(Math.PI * ph) * (1 - prog(lt, RING, RING + 0.15))).toFixed(3)
      })
      const jolt = awake ? Math.sin(Math.PI * prog(lt, RING, RING + 0.35)) : 0
      el.querySelector('.head').style.transform = `translateY(${(-26 * jolt - (awake ? 8 : 0)).toFixed(1)}px)`
      el.querySelector('.eye-shut').style.opacity = awake ? '0' : '1'
      el.querySelector('.eye-open').style.opacity = awake ? '1' : '0'
      // the alarm clock: quiet, then rings
      const ring = awake && !T.RM ? Math.sin(lt * Math.PI * 2 * 14) : 0
      el.querySelector('.cbody').style.transform = `rotate(${(ring * 8).toFixed(2)}deg) translateX(${(ring * 3).toFixed(2)}px)`
      el.querySelectorAll('.rg').forEach((g, i) => { g.style.opacity = awake ? (0.35 + 0.65 * Math.abs(Math.sin(lt * Math.PI * 7 + i))).toFixed(3) : '0' })
      el.querySelector('.flash').style.opacity = (awake ? 0.16 * (1 - prog(lt, RING, RING + 0.4)) : 0).toFixed(3)
      el.querySelector('.room').style.opacity = (1 - fold).toFixed(3)
      // the flood: cards pile over everything, faster and faster, then fold into the line
      el.__cards.forEach((c, i) => {
        const d = CARDS[i], p = ease(prog(lt, d.t, d.t + 0.16))
        const x = lerp(d.x, 960 - 220, fold), y = lerp(d.y + (1 - p) * 24, 640 - 40, fold)
        c.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px) rotate(${(d.rot * (1 - fold)).toFixed(2)}deg) scale(${(lerp(0.9, 1, p) * (1 - 0.8 * fold)).toFixed(3)})`
        c.style.opacity = (p * (1 - fold)).toFixed(3)
        c.style.zIndex = String(10 + i)
      })
      const n = Math.round(1284 * easeIn(prog(lt, FLOOD[0], FLOOD[1] + 0.05)) ** 0.8)
      el.querySelector('.cnt').textContent = n.toLocaleString('en-GB')
      el.querySelector('.counter').style.opacity = (prog(lt, FLOOD[0], FLOOD[0] + 0.1) * (1 - fold)).toFixed(3)
      el.__line.style.strokeDashoffset = (el.__len * (1 - ease(prog(lt, FOLD[0] + 0.1, 3.2)))).toFixed(1)
    },
  })

  // ============ BRIDGE (dark) 3.2–6.6: the old way → the new way, and what it buys engineers ============
  T.add({
    name: 'bridge', start: 3.2, end: 6.6, theme: 'dark',
    build(el) {
      const col = (x, cls, eyebrow, word, sub) => `<div class="abs ${cls}" style="left:${x}px;top:230px;width:640px">
          <div class="eb eyebrowT" style="font-size:28px">${wordsHTML(eyebrow)}</div>
          <div class="wd" style="position:relative;display:inline-block;margin-top:8px;font-size:150px;line-height:160px;font-weight:700;letter-spacing:-0.02em">${wordsHTML(word)}</div>
          <div class="sb2" style="margin-top:12px;font-size:40px;line-height:52px;color:var(--ink-muted)">${wordsHTML(sub)}</div></div>`
      el.innerHTML = col(200, 'old', 'The old way', 'Reactive', 'Woken up after it breaks.') + col(1100, 'new', 'The new way', 'Proactive', 'Warned before it breaks.') +
        `<svg class="abs" width="1920" height="1080" style="left:0;top:0;overflow:visible" fill="none" stroke="#e60000" stroke-linecap="round" stroke-linejoin="round">
           <line class="strike" x1="196" y1="360" x2="796" y2="360" stroke-width="10"/>
           <path class="arrow" d="M 880 360 L 1030 360 M 1000 332 L 1032 360 L 1000 388" stroke-width="8"/></svg>
         <div class="abs nbar redbar" style="left:1076px;top:230px;width:6px;height:296px;transform-origin:50% 0"></div>
         <div class="abs value" style="left:0;width:1920px;top:690px;text-align:center">
           <div class="vrule" style="width:120px;height:4px;margin:0 auto 36px;background:var(--red);transform-origin:50% 50%"></div>
           <div class="v1" style="font-size:76px;line-height:88px;font-weight:700;letter-spacing:-0.01em">${wordsHTML('Save engineers time and energy.')}</div>
           <div class="v2" style="margin-top:14px;font-size:40px;line-height:52px;color:var(--ink-muted)">${wordsHTML('Be proactive: catch failures before they wake anyone up.')}</div></div>`
      for (const sel of ['.strike', '.arrow']) { const n = el.querySelector(sel); const L = n.getTotalLength(); n.style.strokeDasharray = L; n.__L = L }
    },
    frame(lt, el) {
      const old = el.querySelector('.old'), nw = el.querySelector('.new')
      revealWords(old.querySelector('.eb'), lt, 0.05, 0.05); revealWords(old.querySelector('.wd'), lt, 0.12); revealWords(old.querySelector('.sb2'), lt, 0.3, 0.04)
      const strike = el.querySelector('.strike'), arrow = el.querySelector('.arrow')
      strike.style.strokeDashoffset = (strike.__L * (1 - ease(prog(lt, 0.95, 1.25)))).toFixed(1)
      strike.style.opacity = lt > 0.95 ? '1' : '0'; arrow.style.opacity = lt > 1.25 ? '1' : '0' // no round-cap dots before drawing
      old.style.opacity = lerp(1, 0.45, ease(prog(lt, 1.15, 1.5))).toFixed(3)
      arrow.style.strokeDashoffset = (arrow.__L * (1 - ease(prog(lt, 1.25, 1.6)))).toFixed(1)
      revealWords(nw.querySelector('.eb'), lt, 1.45, 0.05); revealWords(nw.querySelector('.wd'), lt, 1.52); revealWords(nw.querySelector('.sb2'), lt, 1.7, 0.04)
      el.querySelector('.nbar').style.transform = `scaleY(${ease(prog(lt, 1.5, 1.95)).toFixed(4)})`
      // the payoff, said plainly
      el.querySelector('.vrule').style.transform = `scaleX(${ease(prog(lt, 1.9, 2.25)).toFixed(4)})`
      revealWords(el.querySelector('.v1'), lt, 1.95, 0.06)
      revealWords(el.querySelector('.v2'), lt, 2.3, 0.035)
    },
  })

  // ============ S2 PIPELINE COUNTER (light) 1.2–8.0 ============
  const STAGES = [['Ingest', 'Real-time telemetry, every interval'], ['Detect', 'Spots what looks abnormal'], ['Predict', 'Names what is failing'], ['Forecast', 'Sees the next 12 hours'], ['Judge', 'Confirms only what is real']]
  const SB = [0.3, 1.6, 2.9, 4.2, 5.5]
  const EXPERTS = ['cpu', 'iowait', 'load', 'swap']
  T.add({
    name: 'pipeline', start: 6.6, end: 13.4, theme: 'light',
    build(el) {
      el.innerHTML = `
        <div class="abs" style="left:110px;top:150px"><div class="eyebrowT">Machine metrics</div><div style="font-size:40px;line-height:48px;font-weight:600;margin-top:4px">core-db-07 · Memory utilization</div></div>
        <div class="abs chart" style="left:110px;top:270px"></div>
        <div class="abs experts" style="left:174px;top:880px;display:flex;gap:48px;font-size:32px">${EXPERTS.map((e) => `<div class="ex">${badge('positive', e)}</div>`).join('')}</div>
        <div class="abs verdict" style="left:1300px;top:720px;background:var(--panel);padding:28px 36px;font-size:32px;transform-origin:0 50%">
          <div class="eyebrowT">Verdict</div><div style="margin-top:10px;font-size:44px">${badge('critical', 'Confirmed')}</div>
          <div style="margin-top:6px;color:var(--ink-muted)">core-db-07 · Critical</div></div>
        <div class="abs" style="left:1260px;top:250px;padding-left:40px">
          <div class="abs redbar" style="left:0;top:20px;width:6px;height:190px"></div>
          <div style="display:flex;align-items:flex-start;font-weight:300" class="tab">
            <div style="font-size:200px;line-height:220px">0</div>
            <div class="ones">${rollHTML([1, 2, 3, 4, 5], 'big', 220)}</div>
            <div style="font-size:56px;line-height:72px;color:var(--ink-muted);margin-top:28px;margin-left:12px">/05</div>
          </div>
          <div class="lab" style="margin-top:20px">${rollHTML(STAGES.map((s) => s[0]), 'labi', 84)}</div>
          <div class="sub" style="margin-top:4px">${rollHTML(STAGES.map((s) => esc(s[1])), 'subi', 48)}</div>
        </div>`
      el.querySelectorAll('.labi').forEach((d) => { d.style.fontSize = '72px'; d.style.fontWeight = '700' })
      el.querySelectorAll('.subi').forEach((d) => { d.style.fontSize = '36px'; d.style.color = 'var(--ink-muted)' })
      el.querySelectorAll('.big').forEach((d) => { d.style.fontSize = '200px' })
    },
    frame(lt, el) {
      setHTML(el.querySelector('.chart'), heroChart({
        w: 1040, h: 580, draw: ease(prog(lt, 0.05, 1.5)), ticks: prog(lt, 0.4, 1.4), grid: ease(prog(lt, 0, 0.4)),
        anomaly: prog(lt, 1.7, 2.2), forecast: prog(lt, 4.3, 5.1), threshold: prog(lt, 4.3, 4.8), breachLabel: prog(lt, 5.0, 5.3),
      }))
      const k = stepK(lt, SB)
      setRoll(el.querySelector('.ones'), k, 220)
      setRoll(el.querySelector('.lab'), stepK(lt - 0.04, SB), 84)
      setRoll(el.querySelector('.sub'), stepK(lt - 0.08, SB), 48)
      el.querySelectorAll('.ex').forEach((ex, i) => {
        const p = ease(prog(lt, 2.95 + i * 0.08, 3.35 + i * 0.08))
        ex.style.opacity = p.toFixed(3); ex.style.transform = `translateY(${(1 - p) * 20}px)`
        const fire = (i === 3 && lt > 3.35) || (i === 2 && lt > 3.55)
        ex.querySelector('i').style.background = fire ? 'var(--critical)' : 'var(--positive)'
        ex.querySelector('.sb').style.color = fire ? 'var(--critical)' : 'var(--ink)'
      })
      const v = spring(prog(lt, 5.6, 6.1))
      const vd = el.querySelector('.verdict')
      vd.style.opacity = prog(lt, 5.6, 5.8).toFixed(3)
      vd.style.transform = `scale(${lerp(0.85, 1, v).toFixed(4)})`
      vd.style.filter = blurPx(10 * (1 - ease(prog(lt, 5.6, 5.95))))
    },
  })

  // ============ S3 TITLE (light) 8.0–10.0 ============
  T.add({
    name: 'title', start: 13.4, end: 15.0, theme: 'light',
    build(el) {
      el.innerHTML = `<div class="abs" style="left:0;right:0;top:330px;text-align:center">
        <div class="l1" style="font-size:140px;line-height:150px;font-weight:700;letter-spacing:-0.01em">${wordsHTML('Fewer alerts.')}</div>
        <div style="display:inline-block;margin-top:18px"><div class="l2" style="font-size:80px;line-height:92px;font-weight:400">${wordsHTML('Focus on what matters.')}</div>
        <div class="bar redbar" style="height:4px;margin-top:20px;transform-origin:0 0"></div></div></div>`
    },
    frame(lt, el) {
      revealWords(el.querySelector('.l1'), lt, 0.1, 0.07)
      revealWords(el.querySelector('.l2'), lt, 0.45, 0.07)
      el.querySelector('.bar').style.transform = `scaleX(${ease(prog(lt, 0.9, 1.45)).toFixed(4)})`
    },
  })

  // ============ DEMO (light) 15.0–41.2, local 0–26.2 (walkthrough plays 26 s of story in 24.2 s) ============
  // The real app in a window on the left; a caption column on the right says what each part is.
  // 0–2 bell · then u = lt − 2: overview 0–6.5 · incidents 6.5–9.5 · incident 9.5–22 (root cause, then flags below, then acknowledge) · forecast 22–26
  const VW = 1380
  const SPEED = 26 / 24.2 // story seconds per screen second after the bell
  const CAPTIONS = [
    [0.0, 'Notifications', 'Only flags that open or escalate an incident notify anyone. Repeats only count.'],
    [2.0, 'Operations overview', 'The whole fleet at a glance, live and in real time. Here core-db-07 is climbing towards its memory limit.'],
    [8.5, 'Judge', 'The judge sits between the models and the people. It weighs every flag, leaves noise inconclusive and confirms only what is real.'],
    [11.5, 'Root-cause analysis', 'Every confirmed incident gets an explanation: what happened, the evidence behind each sentence and a suggested action.'],
    [16.2, 'Three models, one incident', 'Forecasting warned first. Prediction named the failing resources. Detection confirmed it is happening now.'],
    [21.5, 'Ownership', 'One click on Acknowledge and the on-call engineer owns it, so the whole team can see who is on it.'],
    [24.0, 'Forecast', 'Forecasting looks 12 hours ahead. The fix lands before the predicted breach.'],
  ]
  CAPTIONS.forEach((c) => { if (c[0] > 2) c[0] = 2 + (c[0] - 2) / SPEED })
  const CUTS = [6.5, 9.5, 22.0] // page changes, in u
  T.add({
    name: 'demo', start: 15.0, end: 41.2, theme: 'light',
    build(el) {
      el.innerHTML = `
        <div class="abs vp" style="left:0;top:0;width:${VW}px;height:1080px;overflow:hidden;background:var(--panel)">
          <div class="abs app" style="left:0;top:0;width:1920px;height:1080px;transform-origin:0 0;outline:1px solid var(--rule)"></div>
          ${CURSOR}<div class="ring"></div></div>
        <div class="abs" style="left:${VW}px;top:0;width:${1920 - VW}px;height:1080px;border-left:1px solid var(--rule);background:var(--canvas)">
          <div class="abs eyebrowT" style="left:64px;top:300px">How Sentinel works</div>
          <div class="abs cnt tab" style="left:64px;top:336px;font-size:26px;color:var(--ink-subtle)"><div class="cntroll" style="height:34px;overflow:hidden"><div class="roll">${CAPTIONS.map((c, i) => `<div style="height:34px;line-height:34px">${String(i + 1).padStart(2, '0')} / ${String(CAPTIONS.length).padStart(2, '0')}</div>`).join('')}</div></div></div>
          <div class="abs redbar cbar" style="left:64px;top:404px;width:4px;height:320px;transform-origin:50% 0"></div>
          ${CAPTIONS.map(([, t, d]) => `<div class="abs cap" style="left:96px;top:398px;width:${1920 - VW - 96 - 56}px">
            <div class="ct" style="font-size:52px;line-height:60px;font-weight:700;letter-spacing:-0.01em">${wordsHTML(t)}</div>
            <div class="cd2" style="margin-top:20px;font-size:30px;line-height:42px;color:var(--ink-muted)">${wordsHTML(d)}</div></div>`).join('')}
        </div>`
      el.__caps = [...el.querySelectorAll('.cap')]
    },
    frame(lt, el) {
      const app = el.querySelector('.app'), cur = el.querySelector('.cursor'), ring = el.querySelector('.ring')
      // ---- captions ----
      el.__caps.forEach((c, i) => {
        const s0 = CAPTIONS[i][0], s1 = i + 1 < CAPTIONS.length ? CAPTIONS[i + 1][0] : Infinity
        const on = lt >= s0 - 0.05 && lt < s1 + 0.5
        c.style.display = on ? '' : 'none'
        if (!on) return
        revealWords(c.querySelector('.ct'), lt, s0 + 0.1, 0.05, 0.5, s1 - 0.32, 0.28)
        revealWords(c.querySelector('.cd2'), lt, s0 + 0.3, 0.025, 0.45, s1 - 0.32, 0.28)
      })
      const k = stepK(lt, CAPTIONS.map((c) => c[0]), 0.4)
      setRoll(el.querySelector('.cntroll'), k, 34)
      el.querySelector('.cbar').style.transform = `scaleY(${ease(prog(lt, 0.1, 0.6)).toFixed(4)})`

      // ---- bell (lt 0–2) ----
      if (lt < 2.0) {
        setHTML(app, page('overview', { pressure: 0.9, incidents: 1, bell: lt > 0.3 ? 1 : 0, bellOpen: lt > 0.7, bellHl: lt > 1.55 }))
        const b = hook(app, 'bell') || { cx: 1780, cy: 28 }, n = hook(app, 'notif-core')
        const z = lerp(1.6, 1.85, ease(prog(lt, 0, 2.0)))
        const w = ease(prog(lt, 0.7, 1.3))
        const toStage = camera(app, z, n ? lerp(b.cx, (b.cx + n.cx) / 2, w) : b.cx, n ? lerp(b.cy + 120, (b.cy + n.cy) / 2, w) : b.cy + 120, VW)
        const bellEl = app.querySelector('[data-hook="bell"]')
        if (bellEl) bellEl.style.transform = `scale(${(1 + 0.25 * Math.sin(Math.PI * prog(lt, 0.3, 0.55))).toFixed(3)})`
        app.style.filter = 'none'
        cursor(cur, ring, lt, toStage(b.cx - 140, b.cy + 260), n ? toStage(n.cx, n.cy) : null, 1.0, 1.5, 1.6, 0.9)
        return
      }

      // ---- the walkthrough (u = lt − 2) ----
      const u = (lt - 2) * SPEED
      let html, focus = 'pressure-core', z = 0.74, scrollTo = null, scrollWin = [0, 1]
      if (u < 6.5) {
        html = page('overview', { pressure: ease(prog(u, 0.3, 4.5)), incidents: u > 3.5 ? 1 : 0, bell: 1 })
        z = lerp(0.74, 0.9, ease(prog(u, 0.4, 6.0)))
        scrollTo = 'pressure-core'; scrollWin = [4.4, 5.4]
      } else if (u < 9.5) {
        html = page('incidents', { showCore: u > 7.3, rcaReady: false, bell: 1 })
        focus = 'incident-core'; z = 0.92
      } else if (u < 22.0) {
        // A confirmed verdict opens as its incident: flags timeline, then root cause, then acknowledge.
        const rcaP = prog(u, 10.3, 13.8)
        html = page('incident', { bell: 1, flags: [15.0, 15.7, 16.4].filter((x) => u > x).length,
          rca: { phase: u < 10.3 ? 'investigating' : rcaP < 1 ? 'typing' : 'done', chars: Math.floor(RCA_LEN * rcaP) }, acked: u > 20.75 })
        z = 0.96
        if (u > 14.2 && u < 18.4) { scrollTo = 'flags'; scrollWin = [14.2, 14.8] }
      } else {
        html = page('metrics', { charts: 'memory', draw: 1, recovered: ease(prog(u, 22.8, 25.0)), bell: 0 })
        focus = 'metrics-chart'; z = 1.25
      }
      setHTML(app, html)
      const scroll = app.querySelector('[data-hook="scroll"]')
      if (scroll) {
        const kk = app.getBoundingClientRect().width / 1920, sTop = scroll.getBoundingClientRect().top
        const off = (name, pad) => { const t = app.querySelector(`[data-hook="${name}"]`); return t ? Math.max(0, (t.getBoundingClientRect().top - sTop) / kk - pad) : 0 }
        let y = 0
        if (scrollTo) y = off(scrollTo, scrollTo === 'flags' ? 260 : 520) * ease(prog(u, scrollWin[0], scrollWin[1]))
        else if (u >= 18.4 && u < 22.0) y = off('flags', 260) * (1 - ease(prog(u, 18.4, 19.0)))
        scroll.style.transform = `translateY(${(-y).toFixed(1)}px)`
      }
      let f = hook(app, focus) || { cx: 960, cy: 540 }
      if (u >= 6.5 && u < 9.5) { // aim at the table's first row: core-db-07 arrives in that same slot, so the camera never jumps
        const r = app.querySelector('table tbody tr'), fr = app.getBoundingClientRect(), kk = fr.width / 1920
        // x from the table (never transformed), y from the row (the slide only moves it sideways)
        if (r) { const tb = r.closest('table').getBoundingClientRect(), b = r.getBoundingClientRect(); f = { cx: (tb.left - fr.left + tb.width / 2) / kk, cy: (b.top - fr.top + b.height / 2) / kk } }
      }
      if (u >= 9.5 && u < 22.0) { // blend between incident-page targets instead of jumping
        const P = (n) => hook(app, n) || { cx: 960, cy: 540 }
        const rc = P('rca'), fl = P('flags'), ak = P('ack')
        const wf = ease(prog(u, 14.2, 14.8)) * (1 - ease(prog(u, 18.4, 19.0))), wa = ease(prog(u, 19.6, 20.2))
        const mix = (q) => lerp(lerp(rc[q], fl[q], wf), ak[q], wa)
        f = { cx: mix('cx'), cy: mix('cy') }
      }
      const segStart = [0, ...CUTS].filter((c) => c <= u).pop()
      const settle = u < 6.5 ? ease(prog(u, 0.6, 6.0)) : ease(prog(u, segStart, segStart + 1.2))
      // Overview: a pure zoom about one point (x 980 never hits the window's edge clamp at any zoom used here). Following the core-db-07 row nudged
      // the camera sideways as the row entered the table and climbed it.
      const toStage = u < 6.5 ? camera(app, z, 980, 540, VW) : camera(app, z, lerp(960, f.cx, settle), lerp(540, f.cy, settle), VW)
      // New rows slide in from the right instead of popping in. Applied after the camera has
      // measured its target, so the camera holds still while the row moves.
      const slide = (node, t0) => {
        if (!node) return
        const p = T.RM ? 1 : ease(prog(u, t0, t0 + 0.5))
        node.style.transform = `translateX(${((1 - p) * 180).toFixed(1)}px)`
        node.style.opacity = p.toFixed(3)
      }
      if (u < 6.5 && u > 3.5) slide(app.querySelector('section[aria-label="Active alerts"] article'), 3.5)
      if (u >= 6.5 && u < 9.5 && u > 7.3) slide(app.querySelector('[data-hook="incident-core"]'), 7.3)
      if (u >= 9.5 && u < 22.0) app.querySelectorAll('[data-hook="flags"] tbody tr').forEach((tr, i) => slide(tr, [15.0, 15.7, 16.4][i] ?? 0))
      const pulse = Math.max(0, ...[0, ...CUTS].map((c) => 1 - Math.abs(u - c) / 0.2))
      app.style.filter = blurPx(16 * pulse)
      // The cursor leads the eye: it glides to whatever the camera is focusing on, and clicks where the user would.
      // Each waypoint [u, point, clickAt?] is reached at u after a 0.7 s glide from the previous one.
      const fr = app.getBoundingClientRect(), kk = fr.width / 1920
      // Aim at where an element rests: a row mid-slide carries translateX, which is taken back out so the cursor waits for the row.
      const slid = (el) => { const m = /translateX\((-?[\d.]+)px\)/.exec(el.style.transform || ''); return m ? +m[1] : 0 }
      const at = (el, fx = 0.5, fy = 0.5) => { if (!el) return null; const b = el.getBoundingClientRect(); return toStage((b.left - fr.left + b.width * fx) / kk - slid(el), (b.top - fr.top + b.height * fy) / kk) }
      const H = (n) => app.querySelector(`[data-hook="${n}"]`)
      const rows = () => [...app.querySelectorAll('[data-hook="flags"] tbody tr')]
      const track = u < 6.5 ? [
        [0, { x: 760, y: 760 }],
        [1.6, at([...app.querySelectorAll('article')].find((a) => a.textContent.includes('Healthy hosts')), 0.12, 0.62)],
        [2.7, at([...app.querySelectorAll('article')].find((a) => a.textContent.includes('Needs attention')), 0.12, 0.62)],
        [3.7, at([...app.querySelectorAll('article')].find((a) => a.textContent.includes('Open incidents')), 0.12, 0.62)],
        [4.4, at(app.querySelector('section[aria-label="Active alerts"] article'), 0.3, 0.25)],
        [5.1, { x: 690, y: 600 }], // rest on screen while the page scrolls
        [6.0, at(H('pressure-core'), 0.8, 0.5)], // its memory figure, in critical
      ] : u < 9.5 ? [
        [6.5, { x: 1000, y: 880 }],
        [8.6, at(H('incident-core'), 0.15, 0.5), 8.8],
      ] : u < 22.0 ? [
        [9.5, { x: 820, y: 820 }],
        [10.6, at(H('rca'), 0.08, 0.1)], [13.4, at(H('rca'), 0.55, 0.5)],
        [14.2, { x: 690, y: 560 }], // rest on screen while scrolling down
        // each glide starts only once its row exists (rows appear at 15.0 / 15.7 / 16.4)
        [15.75, at(rows()[0], 0.45, 0.5)], [16.45, at(rows()[1], 0.45, 0.5)], [17.15, at(rows()[2], 0.45, 0.5)],
        [18.4, { x: 690, y: 620 }], // rest on screen while scrolling back up
        // left edge + 50 px: the button and the 'Acknowledged by' line that replaces it share that spot
        [20.5, ((pt) => pt && { x: pt.x + 50, y: pt.y })(at(H('ack'), 0, 0.5)), 20.7],
      ] : [
        [22.0, { x: 760, y: 880 }],
        [23.2, at(H('metrics-chart'), 0.6, 0.3)], [25.2, at(H('metrics-chart'), 0.85, 0.62)],
      ]
      for (let i = 1; i < track.length; i++) if (!track[i][1]) track[i][1] = track[i - 1][1]
      let wi = 0
      for (let i = 1; i < track.length; i++) if (u >= track[i][0] - 0.7) wi = i
      const [tk, pk, ck] = track[wi], prev = track[Math.max(0, wi - 1)][1]
      cursor(cur, ring, u, wi ? prev : pk, pk, tk - 0.7, tk, ck ?? -9, track[0][0] + 0.15) // fades in just after each page cut
    },
  })

  // ============ S9 END CARD (dark) 56.0–60.0, local 0–4.0 ============
  T.add({
    name: 'end', start: 56.0, end: 60.0, theme: 'dark',
    build(el) {
      el.innerHTML = `<div class="abs all" style="left:0;right:0;top:0;bottom:0">
        <div class="abs lock" style="left:0;right:0;top:330px;display:flex;justify-content:center;align-items:center;gap:40px">
          <span class="redbar" style="width:12px;height:150px;display:block"></span>
          <span style="font-size:130px;line-height:150px;font-weight:700;letter-spacing:-0.01em">Sentinel</span></div>
        <div class="abs tag" style="left:0;right:0;top:520px;text-align:center;font-size:48px;line-height:60px;color:var(--ink-muted)">${wordsHTML('Predictive reliability for every host')}</div>
        <div class="abs bar redbar" style="left:810px;top:620px;width:300px;height:3px;transform-origin:50% 50%"></div>
        <div class="abs by" style="left:0;right:0;top:668px;text-align:center;font-size:28px;font-weight:600;color:var(--ink-muted)">Built by Team Sentinel</div></div>`
    },
    frame(lt, el) {
      const s = spring(prog(lt, 0.15, 0.75))
      const lock = el.querySelector('.lock')
      lock.style.transform = `scale(${lerp(0.85, 1, s).toFixed(4)})`
      lock.style.opacity = prog(lt, 0.15, 0.35).toFixed(3)
      lock.style.filter = blurPx(10 * (1 - ease(prog(lt, 0.15, 0.6))))
      revealWords(el.querySelector('.tag'), lt, 0.7, 0.06)
      el.querySelector('.bar').style.transform = `scaleX(${ease(prog(lt, 1.2, 1.8)).toFixed(4)})`
      el.querySelector('.by').style.opacity = ease(prog(lt, 1.6, 2.1)).toFixed(3)
      // hold, dim to 60 %, then blur out so the loop back to the dark hook never cuts
      const all = el.querySelector('.all')
      const out = prog(lt, 3.72, 4.0)
      all.style.opacity = (lerp(1, 0.6, ease(prog(lt, 2.9, 3.7))) * (1 - out)).toFixed(3)
      all.style.filter = blurPx(40 * out)
    },
  })
})()
