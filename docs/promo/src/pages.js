/* Sentinel promo trailer: pixel-faithful recreations of the real app pages.
 * Plain browser script, no imports. Defines window.SP. Every function is pure: (state) => html string.
 * Deterministic: no Math.random, no Date.now.
 *
 * Every page function returns a full 1920x1080 frame (shell + page). Content-only variants live in SP.content.*
 *
 * SHELL STATE (accepted by every page function and by SP.shell):
 *   theme    'light' | 'dark'                 default 'light' (dark = outer .dark wrapper)
 *   bell     number of unread notifications   default 1 (0 hides the count)
 *   bellOpen true renders the bell dropdown open in place (needs bell >= 1 to list the notification)
 *   bellHl   true highlights the notification row (hover state)
 *   crumbs   [{label}] breadcrumb items       default per page
 *   active   'overview'|'metrics'|'judge'|'thresholds'|'models'|'users'|'audit'
 *   content  (SP.shell only) html string for <main>
 *
 * Hooks (data-hook): main, scroll (inside main; the engine sets transform on it), bell, notif-core, pressure-core,
 *   fleet-health, incident-core, flags, rca, ack, metrics-chart.
 *
 * SP.overview(s)    pressure 0..1 (core-db-07 climbing: memory 62->78->86->91 %, CPU 41->93 %; default 1)
 *                   incidents 0|1 (confirmed open incidents; default 1)
 *                   quiet     number of Inconclusive alerts also open in "Active alerts" (default 3)
 *                   resolved  true|number>0: incident closed, pressure forced back to 0, incidents 0
 *                   acked     true: the core-db-07 alert is acknowledged (moves to "Acknowledged (1)")
 *                   Healthy hosts drops by one once core-db-07 CPU >= 80 %; Fleet health shows it under "Needs attention"
 *                   (80-90 % CPU) and then "Critical" (>= 90 %), exactly as the real FleetStatus rules do.
 * SP.bell(s)        count, open (default true), highlight, theme. A cropped topbar strip, 500x300.
 * SP.incidents(s)   showCore (default true): core-db-07 Confirmed row at the top; rows: number of other rows (default 8);
 *                   acked: Owner of the core row reads ownerName; rcaReady (default true; false shows "Investigating…").
 * SP.incident(s)    flags 0..3 rows in "Flags in this incident" (forecasting 01:58, prediction 02:10, detection 02:14)
 *                   rca {phase:'investigating'|'typing'|'done', chars}  (default done); chars counts characters of the summary
 *                   acked true: Ownership shows "Acknowledged by <ownerName> · time — <ownerNote>"
 *                   ownerName (default 'Priya N.'), ownerNote (default 'On-call'); set ownerName:'On-call: Priya N.' to read literally
 *                   draw/recovered/forecast/anomaly: passed to the machine chart at the bottom (see SP.metrics)
 * SP.metrics(s)     draw 0..1 (red line sweep), recovered 0..1 (line bends back to ~62 %, forecast flattens),
 *                   forecast 0..1 (opacity of Now rule/median/band, default 1), threshold 0..1 (opacity of the dotted line, default 1),
 *                   anomaly 0..1 (opacity of the anomaly region/point/label; default 1; design.md pattern, not drawn by the real page)
 *                   charts 'all' (default) | 'memory' (only the Memory utilization chart section)
 * SP.thresholds(), SP.modelHealth(), SP.audit()   shell state only.
 * SP.verdict(s)     not the real route (verdicts redirect to the incident): alias of SP.incident.
 * SP.css            @theme + dark tokens (.dark) + @layer components copied from Index.css.
 */
(function () {
  const TZ = 'GMT+8';
  const clamp = (v, a = 0, b = 1) => Math.min(b, Math.max(a, v));
  const lerp = (a, b, t) => a + (b - a) * t;
  const fmtN = (n) => n.toLocaleString('en-GB');
  const rnd = (i, k) => { const x = Math.sin(i * 12.9898 + k * 78.233) * 43758.5453; return x - Math.floor(x); };
  const kf = (p, pts) => { // piecewise-linear keyframes [[p,v],...]
    for (let i = 1; i < pts.length; i++) if (p <= pts[i][0]) return lerp(pts[i - 1][1], pts[i][1], (p - pts[i - 1][0]) / (pts[i][0] - pts[i - 1][0]));
    return pts[pts.length - 1][1];
  };

  /* ---------- CSS ---------- */
  const css = String.raw`@custom-variant dark (&:where(.dark, .dark *));
@theme {
  --color-canvas: #ffffff;
  --color-surface: #ffffff;
  --color-panel: #e9eae3;
  --color-rule: #bfbfbf;
  --color-line: #8c8c8c;
  --color-ink: #1a1a1a;
  --color-ink-muted: #5c5c5a;
  --color-ink-subtle: #767676;
  --color-on-ink: #ffffff;
  --color-ink-hover: #3a3a3a;
  --color-red: #e60000;
  --color-red-strong: #bd0013;
  --color-red-ink: #bd0013;
  --color-focus-ring: #e60000;
  --color-critical: #a3000f;
  --color-critical-surface: #fbe9e9;
  --color-warning: #8a4b00;
  --color-warning-surface: #fbf1e1;
  --color-positive: #3f6b1f;
  --color-positive-surface: #ecf2e3;
  --color-info: #2f5596;
  --color-info-surface: #eaf0f8;
  --color-chart-line: #e60000;
  --color-chart-bar: #cac8b9;
  --color-chart-highlight: #bd0013;
  --color-chart-band: #e9eae3;
  --color-chart-anomaly-region: rgba(189, 0, 19, 0.08);
  --color-overlay: rgba(20, 20, 20, 0.4);
  --color-scrollbar: #a9a9a2;
  --color-scrollbar-hover: #767676;
  --radius-sm: 2px;
  --font-sans: "Source Sans 3", "Segoe UI", Arial, sans-serif;
  --font-mono: ui-monospace, "SF Mono", Menlo, Consolas, monospace;
}
.dark { --color-canvas: #141414; --color-surface: #1c1c1b; --color-panel: #2a2a26; --color-rule: #3d3d39; --color-line: #7a7a74; --color-ink: #f2f2ef; --color-ink-muted: #b4b4ad; --color-ink-subtle: #8f8f88; --color-on-ink: #141414; --color-ink-hover: #d6d6d1; --color-red-ink: #ff7a70; --color-focus-ring: #ff4d4d; --color-critical: #ff8f85; --color-critical-surface: #3d1714; --color-warning: #f2b766; --color-warning-surface: #35270f; --color-positive: #9cc77a; --color-positive-surface: #1f2b15; --color-info: #9dbdf0; --color-info-surface: #17233a; --color-chart-line: #e60000; --color-chart-bar: #6b6a5e; --color-chart-band: #2a2a26; --color-chart-anomaly-region: rgba(255, 122, 112, 0.16); --color-scrollbar: #55554f; --color-scrollbar-hover: #8f8f88; color-scheme: dark; }
@layer base {
  * { @apply border-rule; }
  button, input, textarea, select { font: inherit; }
}
@layer components {
  .icon-button { @apply inline-grid size-10 cursor-pointer place-items-center rounded-sm text-ink-muted hover:bg-panel hover:text-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring; }
  .input { @apply h-10 w-full rounded-sm border border-line bg-surface px-3 text-sm font-normal text-ink outline-none placeholder:text-ink-subtle focus:border-ink focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring aria-invalid:border-critical; }
  .eyebrow { @apply text-xs font-semibold text-ink-muted; }
  .menu-content { @apply z-50 min-w-48 rounded-sm border border-rule bg-surface p-1 outline-none; }
  .menu-label { @apply px-3 pt-2 pb-1 text-xs font-semibold text-ink-muted; }
  .menu-item { @apply flex h-9 cursor-pointer items-center gap-2 rounded-sm px-3 text-sm text-ink outline-none select-none data-highlighted:bg-panel; }
  .tooltip-content { @apply z-50 rounded-sm bg-ink px-2 py-1 text-xs font-semibold text-canvas; }
  .sidebar-link { @apply relative flex h-10 cursor-pointer items-center gap-3 px-4 text-sm text-ink-muted hover:bg-panel hover:text-ink focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-focus-ring aria-[current=page]:font-semibold aria-[current=page]:text-ink aria-[current=page]:before:absolute aria-[current=page]:before:inset-y-2 aria-[current=page]:before:left-0 aria-[current=page]:before:w-[3px] aria-[current=page]:before:bg-red; }
  .data-table { @apply w-full border-collapse text-sm tabular-nums; }
  .data-table th { @apply border-b border-ink px-3 py-2 text-left text-xs font-semibold text-ink-muted; }
  .data-table td { @apply border-b border-rule px-3 py-3; }
  .data-table tbody tr:hover { @apply bg-panel; }
}`;

  /* ---------- icons (lucide, stroke 1.5) ---------- */
  const P = (d) => `<path d="${d}"/>`;
  const ICONS = {
    dashboard: '<rect width="7" height="9" x="3" y="3" rx="1"/><rect width="7" height="5" x="14" y="3" rx="1"/><rect width="7" height="9" x="14" y="12" rx="1"/><rect width="7" height="5" x="3" y="16" rx="1"/>',
    chart4: P('M13 17V9') + P('M18 17V5') + P('M3 3v16a2 2 0 0 0 2 2h16') + P('M8 17v-3'),
    chart3: P('M3 3v16a2 2 0 0 0 2 2h16') + P('M18 17V9') + P('M13 17V5') + P('M8 17v-3'),
    gavel: P('m14 13-8.381 8.38a1 1 0 0 1-3.001-3l8.384-8.381') + P('m16 16 6-6') + P('m21.5 10.5-8-8') + P('m8 8 6-6') + P('m8.5 7.5 8 8'),
    sliders: P('M10 5H3') + P('M12 19H3') + P('M14 3v4') + P('M16 17v4') + P('M21 12h-9') + P('M21 19h-5') + P('M21 5h-7') + P('M8 10v4') + P('M8 12H3'),
    activity: P('M22 12h-2.48a2 2 0 0 0-1.93 1.46l-2.35 8.36a.25.25 0 0 1-.48 0L9.24 2.18a.25.25 0 0 0-.48 0l-2.35 8.36A2 2 0 0 1 4.49 12H2'),
    users: P('M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2') + P('M16 3.128a4 4 0 0 1 0 7.744') + P('M22 21v-2a4 4 0 0 0-3-3.87') + '<circle cx="9" cy="7" r="4"/>',
    scroll: P('M15 12h-5') + P('M15 8h-5') + P('M19 17V5a2 2 0 0 0-2-2H4') + P('M8 21h12a2 2 0 0 0 2-2v-1a1 1 0 0 0-1-1H11a1 1 0 0 0-1 1v1a2 2 0 1 1-4 0V5a2 2 0 1 0-4 0v2a1 1 0 0 0 1 1h3'),
    panelClose: '<rect width="18" height="18" x="3" y="3" rx="2"/>' + P('M9 3v18') + P('m16 15-3-3 3-3'),
    bell: P('M10.268 21a2 2 0 0 0 3.464 0') + P('M3.262 15.326A1 1 0 0 0 4 17h16a1 1 0 0 0 .74-1.673C19.41 13.956 18 12.499 18 8A6 6 0 0 0 6 8c0 4.499-1.411 5.956-2.738 7.326'),
    sun: '<circle cx="12" cy="12" r="4"/>' + P('M12 2v2') + P('M12 20v2') + P('m4.93 4.93 1.41 1.41') + P('m17.66 17.66 1.41 1.41') + P('M2 12h2') + P('M20 12h2') + P('m6.34 17.66-1.41 1.41') + P('m19.07 4.93-1.41 1.41'),
    moon: P('M20.985 12.486a9 9 0 1 1-9.473-9.472c.405-.022.617.46.402.803a6 6 0 0 0 8.268 8.268c.344-.215.825-.004.803.401'),
    chevR: P('m9 18 6-6-6-6'),
    chevD: P('m6 9 6 6 6-6'),
    search: P('m21 21-4.34-4.34') + '<circle cx="11" cy="11" r="8"/>',
    x: P('M18 6 6 18') + P('m6 6 12 12'),
    arrowDown: P('M12 5v14') + P('m19 12-7 7-7-7'),
    arrowLeft: P('m12 19-7-7 7-7') + P('M19 12H5'),
    serverCrash: P('M6 10H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v4a2 2 0 0 1-2 2h-2') + P('M6 14H4a2 2 0 0 0-2 2v4a2 2 0 0 0 2 2h16a2 2 0 0 0 2-2v-4a2 2 0 0 0-2-2h-2') + P('M6 6h.01') + P('M6 18h.01') + P('m13 6-4 6h6l-4 6'),
    checkBig: P('M21.801 10A10 10 0 1 1 17 3.335') + P('m9 11 3 3L22 4'),
    userCheck: P('m16 11 2 2 4-4') + P('M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2') + '<circle cx="9" cy="7" r="4"/>',
    calendar: P('M8 2v4') + P('M16 2v4') + '<rect width="18" height="18" x="3" y="4" rx="2"/>' + P('M3 10h18'),
    refresh: P('M3 12a9 9 0 0 1 9-9 9.75 9.75 0 0 1 6.74 2.74L21 8') + P('M21 3v5h-5') + P('M21 12a9 9 0 0 1-9 9 9.75 9.75 0 0 1-6.74-2.74L3 16') + P('M8 16H3v5'),
    history: P('M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8') + P('M3 3v5h5') + P('M12 7v5l4 2'),
    rotate: P('M3 12a9 9 0 1 0 9-9 9.75 9.75 0 0 0-6.74 2.74L3 8') + P('M3 3v5h5'),
    clock: '<circle cx="12" cy="12" r="10"/>' + P('M12 6v6h4'),
    searchIc: P('m21 21-4.34-4.34') + '<circle cx="11" cy="11" r="8"/>',
    chevL: P('m15 18-6-6 6-6'),
  };
  const ic = (name, size = 16, cls = '') => `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" class="${cls}">${ICONS[name]}</svg>`;

  /* ---------- shared components ---------- */
  const marker = { critical: 'before:bg-critical', warning: 'before:bg-warning', positive: 'before:bg-positive', info: 'before:bg-info', neutral: 'before:bg-ink-subtle' };
  const badge = (tone, text, cls = '') => `<span class="inline-flex items-center gap-1.5 whitespace-nowrap text-xs font-semibold text-ink before:size-2 before:shrink-0 before:content-[''] ${marker[tone]} ${cls}">${text}</span>`;
  const btnBase = 'inline-flex cursor-pointer items-center justify-center gap-2 rounded-sm border border-transparent text-sm font-semibold focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-45';
  const button = (variant, text, o = {}) => {
    const size = o.size === 'sm' ? 'h-8 px-3' : 'h-10 px-4';
    const v = { primary: 'bg-ink text-on-ink hover:bg-ink-hover', secondary: 'border-line bg-surface text-ink hover:bg-panel', ghost: 'text-ink-muted hover:bg-panel hover:text-ink' }[variant];
    return `<button class="${btnBase} ${size} ${v} ${o.cls || ''}"${o.hook ? ` data-hook="${o.hook}"` : ''}${o.disabled ? ' disabled' : ''}>${text}</button>`;
  };
  const statBlock = (label, value, detail) => `<article class="relative pl-4 before:absolute before:inset-y-0 before:left-0 before:w-[3px] before:bg-red"><p class="text-ink-muted">${label}</p><p class="mt-3 text-[40px] leading-[48px] font-light tracking-[-0.01em] tabular-nums text-ink">${value}</p>${detail ? `<div class="mt-1 text-xs text-ink-muted">${detail}</div>` : ''}</article>`;
  const pageHeader = ({ section, title, description, meta, actions }) => `<header class="flex flex-wrap items-end justify-between gap-6 border-b border-rule pb-6"><div class="min-w-0"><p class="eyebrow">${section}</p><h1 class="mt-1 text-[26px] leading-8 font-bold text-ink">${title}</h1>${description ? `<div class="mt-2 max-w-2xl text-ink-muted">${description}</div>` : ''}${meta ? `<div class="mt-1 text-xs text-ink-muted">${meta}</div>` : ''}</div>${actions ? `<div class="flex flex-wrap items-center gap-2">${actions}</div>` : ''}</header>`;
  const panel = (eyebrow, title, body, o = {}) => `<section class="border-t border-rule pt-6"${o.hook ? ` data-hook="${o.hook}"` : ''} aria-label="${o.label || title}"><p class="eyebrow">${eyebrow}</p><h2 class="mt-1 text-base font-semibold text-ink">${title}</h2><div class="mt-4">${body}</div></section>`;
  const fact = (t, v) => `<dt class="border-b border-rule py-2 text-ink-muted">${t}</dt><dd class="border-b border-rule py-2 text-ink">${v}</dd>`;
  const backLink = `<a class="inline-flex items-center gap-1.5 text-sm text-ink-muted hover:text-ink">${ic('arrowLeft', 15)}All incidents</a>`;
  const selectBtn = (text, cls = '') => `<button class="flex h-10 w-full cursor-pointer items-center justify-between gap-3 whitespace-nowrap rounded-sm [&>span]:truncate border border-line bg-surface px-3 text-left text-sm text-ink hover:bg-panel focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-focus-ring disabled:cursor-not-allowed disabled:opacity-50 ${cls}"><span>${text}</span><span class="shrink-0 text-ink-muted">${ic('chevD', 16, '')}</span></button>`;
  const link = (t) => `<a class="font-semibold text-ink hover:underline">${t}</a>`;

  /* ---------- time ---------- */
  const DAY = '11 Nov 2026';
  const at = (h, m, day = DAY) => `${day}, ${String(h).padStart(2, '0')}:${String(m).padStart(2, '0')} ${TZ}`;
  const hhmm = (min) => { const m = ((min % 1440) + 1440) % 1440; return `${String(Math.floor(m / 60)).padStart(2, '0')}:${String(m % 60).padStart(2, '0')} ${TZ}`; };

  /* ---------- shell ---------- */
  const NOTE_TITLE = 'Alert confirmed on core-db-07';
  const NOTE_BODY = "detection scored 0.98, at or above the 0.80 confirm threshold. The newest bucket sat at 6.2x this host's alarm line. Behind it: memUsedPct 91.00 (41% of the score); pgSwapOutGB 0.12 (33% of the score); LoadAvg 6.40 (26% of the score).";
  const notifMenu = (count, hl) => `<div class="menu-content w-96 max-w-[calc(100vw-2rem)]"><div class="flex items-center justify-between border-b border-rule px-3 py-2"><span class="eyebrow">Notifications</span>${count ? `<div class="menu-item h-7 text-xs font-semibold underline">Mark all read</div>` : ''}</div><div class="max-h-96 overflow-y-auto">${count ? `<div data-hook="notif-core" class="flex cursor-pointer select-none items-start gap-3 border-b border-rule px-3 py-3 outline-none ${hl ? 'bg-panel' : ''}"><span aria-hidden="true" class="mt-1.5 size-2 shrink-0 bg-ink"></span><span class="min-w-0"><span class="block text-sm font-semibold text-ink">${NOTE_TITLE}</span><span class="mt-0.5 line-clamp-2 block text-xs text-ink-muted">${NOTE_BODY}</span><span class="mt-1 block text-xs text-ink-muted">${at(2, 14)}</span></span></div>` : `<p class="px-3 py-6 text-center text-sm text-ink-muted">Nothing yet. Choose what reaches you in Profile and settings.</p>`}</div></div>`;
  const bellBtn = (count, open) => `<button data-hook="bell" class="icon-button relative ${open ? 'bg-panel text-ink' : ''}" type="button">${ic('bell', 20)}${count ? `<span aria-hidden="true" class="absolute -right-0.5 -top-0.5 grid h-4 min-w-4 place-items-center bg-ink px-1 text-[11px] font-semibold leading-none text-on-ink">${count > 99 ? '99+' : count}</span>` : ''}</button>`;
  const bellWrap = (count, open, hl) => `<span class="relative inline-block">${bellBtn(count, open)}${open ? `<div class="absolute right-0 top-12 z-50">${notifMenu(count, hl)}</div>` : ''}</span>`;

  const NAV = [
    ['Monitoring', [['overview', 'Overview', 'dashboard'], ['metrics', 'Metrics', 'chart4'], ['judge', 'Judge', 'gavel'], ['thresholds', 'Thresholds', 'sliders'], ['models', 'Model health', 'activity']]],
    ['Administration', [['users', 'Users', 'users'], ['audit', 'Audit log', 'scroll']]],
  ];
  const sidebar = (active) => `<aside class="absolute bottom-0 left-0 top-14 z-20 w-60 border-r border-rule bg-surface px-4 py-6"><div class="flex h-full flex-col"><div class="flex items-center gap-3"><span aria-hidden="true" class="h-8 w-[3px] shrink-0 bg-red"></span><div class="min-w-0 leading-tight"><p class="truncate text-lg font-semibold text-ink">Sentinel</p><p class="text-xs text-ink-muted">Operations center</p></div></div><div class="mt-10 flex-1"><nav class="space-y-6" aria-label="Primary navigation">${NAV.map(([sec, items]) => `<div><p class="eyebrow mb-2 px-4">${sec}</p><div>${items.map(([k, label, icon]) => `<a class="sidebar-link"${k === active ? ' aria-current="page"' : ''} aria-label="${label}">${ic(icon, 16)}${label}</a>`).join('')}</div></div>`).join('')}</nav></div><div class="border-t border-rule pt-4"><div>${badge('positive', 'Hosts reporting')}<p class="mt-1 text-xs text-ink-muted">248 of 248 in the newest bucket</p></div></div></div></aside>`;
  const breadcrumb = (items) => `<nav aria-label="Breadcrumb"><ol class="flex items-center gap-1.5 text-sm">${items.map((it, i) => `<li class="flex items-center gap-1.5">${i > 0 ? ic('chevR', 14, 'text-ink-subtle') : ''}${i === items.length - 1 ? `<span aria-current="page" class="font-semibold text-ink">${it.label}</span>` : `<a class="cursor-pointer text-ink-muted hover:text-ink hover:underline">${it.label}</a>`}</li>`).join('')}</ol></nav>`;
  const topbar = (crumbs, count, open, hl, dark) => `<header class="absolute left-0 top-0 z-50 flex h-14 items-center justify-between border-b border-rule bg-surface px-6" style="width:1910px"><div class="flex items-center gap-3"><button class="icon-button" type="button">${ic('panelClose', 20)}</button>${breadcrumb(crumbs)}</div><div class="flex items-center gap-1">${bellWrap(count, open, hl)}<button class="icon-button" type="button">${ic(dark ? 'moon' : 'sun', 20)}</button><button class="grid size-8 cursor-pointer place-items-center rounded-full bg-panel text-xs font-semibold text-ink">A</button></div></header>`;

  function shell(s) {
    const count = s.bell === undefined ? 1 : (typeof s.bell === 'object' ? s.bell.count : s.bell);
    const dark = s.theme === 'dark';
    return `<div class="${dark ? 'dark' : ''}" style="width:1920px;height:1080px;overflow:hidden;position:relative"><div class="bg-canvas text-ink font-sans text-sm antialiased relative" style="width:1920px;height:1080px;overflow:hidden">${topbar(s.crumbs || [{ label: 'Reliability' }], count, s.bellOpen, s.bellHl, dark)}${sidebar(s.active)}<div class="absolute overflow-hidden" style="left:240px;top:56px;width:1670px;height:1024px"><main data-hook="main" class="mx-auto w-full max-w-7xl p-8"><div data-hook="scroll">${s.content || ''}</div></main></div></div></div>`;
  }
  const page = (active, crumbs, build) => {
    const f = (s = {}) => shell({ ...s, active, crumbs: s.crumbs || crumbs, content: build(s) });
    f.content = (s = {}) => build(s);
    return f;
  };
  const R = [{ label: 'Reliability' }];

  /* ---------- overview ---------- */
  const OTHERS = [
    ['batch-11', 'SIN', 89.6, 5.84, 71.2], ['web-edge-03', 'LDN', 86.1, 4.61, 58.4], ['mq-broker-02', 'NYC', 84.2, 3.92, 66.0],
    ['pay-gw-02', 'SIN', 82.7, 3.15, 61.7], ['etl-04', 'ZUR', 81.3, 3.40, 74.9], ['auth-api-05', 'LDN', 80.4, 2.71, 52.3],
    ['cache-09', 'NYC', 76.8, 2.55, 49.6], ['api-gw-01', 'ZUR', 71.5, 2.02, 55.1],
  ];
  const statusOf = (cpu) => (cpu >= 90 ? 'critical' : cpu >= 80 ? 'attention' : 'healthy');
  const tone = { critical: 'critical', attention: 'warning', healthy: 'positive' };
  const label = { critical: 'Critical', attention: 'Attention', healthy: 'Healthy' };
  const QUIET = [['web-edge-03', 'Detection', 0.71, 9], ['batch-11', 'Detection, Prediction', 0.66, 3], ['mq-broker-02', 'Prediction', 0.58, 52], ['auth-api-05', 'Forecasting', 0.61, 21], ['pay-gw-02', 'Detection', 0.47, 58], ['etl-04', 'Prediction', 0.69, 40]];

  function overviewContent(s) {
    const res = s.resolved === true || s.resolved > 0;
    const p = res ? 0 : clamp(s.pressure === undefined ? 1 : s.pressure);
    const cpu = kf(p, [[0, 41.2], [0.33, 66], [0.66, 84.5], [1, 93.4]]);
    const load = lerp(3.2, 6.4, p);
    const mem = kf(p, [[0, 62.3], [0.33, 78], [0.66, 86], [1, 91]]);
    const core = ['core-db-07', 'LDN', cpu, load, mem];
    const hosts = [...OTHERS, core].sort((a, b) => b[2] - a[2]);
    const cs = statusOf(cpu);
    const healthy = 234 + (cs === 'healthy' ? 1 : 0), attention = 13 + (cs === 'attention' ? 1 : 0), critical = cs === 'critical' ? 1 : 0;
    const incidents = res ? 0 : (s.incidents === undefined ? 1 : s.incidents);
    const quietN = Math.min(s.quiet === undefined ? 3 : s.quiet, QUIET.length);
    const seg = [['Healthy', healthy, 'bg-positive'], ['Needs attention', attention, 'bg-warning'], ['Critical', critical, 'bg-critical']];
    const alertItem = (host, tn, text, last, o = {}) => `<article class="space-y-3 py-4 first:pt-0 last:pb-0"><div class="flex items-start gap-3"><div class="min-w-0 flex-1"><div class="flex flex-wrap items-start justify-between gap-2">${link(host)}<span class="flex items-center gap-3">${badge(tn === 'critical' ? 'critical' : 'warning', tn === 'critical' ? 'Confirmed' : 'Inconclusive')}</span></div><p class="mt-1 text-sm text-ink-muted">${text}</p><p class="mt-2 flex items-center gap-1.5 text-xs text-ink-subtle">${ic('clock', 13)}Last flagged ${last}</p></div></div>${o.noAck ? '' : `<div class="pl-5">${button('secondary', ic('userCheck', 16) + 'Acknowledge', { hook: o.ackHook })}</div>`}</article>`;
    const open = [];
    if (incidents && !s.acked) open.push(alertItem('core-db-07', 'critical', 'Flagged 3× by <span class="capitalize">detection, prediction, forecasting</span> · peak 0.98', at(2, 14), { ackHook: 'ack' }));
    QUIET.slice(0, quietN).forEach(([h, src, sc, mins]) => open.push(alertItem(h, 'warning', `Flagged 1× by <span class="capitalize">${src.toLowerCase()}</span> · peak ${sc.toFixed(2)}`, `${DAY}, ${hhmm(134 - mins)}`)));
    const ackedBlock = incidents && s.acked ? `<div class="mt-6 border-t border-rule pt-4"><div class="flex w-full cursor-pointer items-center justify-between text-sm font-semibold text-ink-muted">Acknowledged (1)${ic('chevD', 16)}</div></div>` : '';
    const days = [['11-05', 4, '25%'], ['11-06', 6, '17%'], ['11-07', 3, '–'], ['11-08', 5, '20%'], ['11-09', 2, '–'], ['11-10', 4, '25%'], ['11-11', res || !incidents ? 3 : 4, '–']];
    const maxA = 6;
    return `<div class="space-y-8">${pageHeader({
      section: 'Infrastructure operations', title: 'System reliability',
      description: 'Monitor server and machine health, respond to active incidents, and identify likely failures before they interrupt critical services.',
      actions: `<p class="flex items-center gap-2 text-sm font-semibold text-ink-muted">${ic('serverCrash', 16, critical > 0 ? 'text-critical' : 'text-positive')}${critical > 0 ? `${critical} host(s) critical` : 'No hosts critical'}</p>`,
    })}
<section class="grid grid-cols-2 gap-8 lg:grid-cols-4" aria-label="Infrastructure summary">${statBlock('Monitored hosts', '248', '9 sites reporting')}${statBlock('Healthy hosts', fmtN(healthy), 'Within CPU thresholds')}${statBlock('Needs attention', fmtN(attention + critical), `CPU at or above 80% · ${critical} critical (90%+)`)}${statBlock('Open incidents', String(incidents), 'Confirmed and still open')}</section>
<div class="grid gap-8 xl:grid-cols-[1.35fr_1fr]">
<section data-hook="fleet-health"><div><p class="eyebrow">Fleet health</p><h2 class="mt-1 text-xl font-semibold text-ink">248 monitored assets</h2></div><div class="mt-7 flex items-end justify-between border-b border-rule pb-6"><div><p class="text-sm text-ink-muted">Hosts within thresholds</p><p class="mt-1 text-[40px] leading-[48px] font-light tabular-nums text-ink">${(healthy / 248 * 100).toFixed(2)}%</p></div><div class="flex items-center gap-2 text-sm font-semibold ${critical > 0 ? 'text-critical' : 'text-positive'}">${ic('activity', 16)}${critical > 0 ? 'Degraded' : 'Stable'}</div></div><div class="mt-6 space-y-5">${seg.map(([l, v, c]) => `<div><div class="mb-2 flex items-center justify-between text-sm"><span class="text-ink-muted">${l}</span><span class="font-semibold tabular-nums text-ink">${fmtN(v)}</span></div><div class="h-1 overflow-hidden bg-panel"><div class="h-full ${c}" style="width:${v / 248 * 100}%"></div></div></div>`).join('')}</div></section>
<section aria-label="Active alerts"><div class="flex items-start justify-between gap-4"><div><p class="eyebrow">Live incidents</p><h2 class="mt-1 text-xl font-semibold text-ink">Active alerts${open.length ? `<span class="ml-2 text-sm font-semibold text-ink-muted">${open.length} open</span>` : ''}</h2></div><div class="flex items-center gap-2"></div></div>${open.length ? `<div class="mt-6 max-h-[28rem] divide-y divide-rule overflow-y-auto overscroll-contain pr-2">${open.join('')}</div>` : `<p class="mt-6 text-sm text-ink-muted">No open incidents. Alerts appear here once the judge flags a host.</p>`}${ackedBlock}</section></div>
<section><div><p class="eyebrow">Current load</p><h2 class="mt-1 text-xl font-semibold text-ink">Hosts under most pressure</h2><p class="mt-2 text-sm text-ink-muted">Ranked by CPU in the newest 15-minute bucket. Warning at 80%, critical at 90%.</p></div><table class="data-table mt-6"><thead><tr><th scope="col">Host</th><th scope="col">Site</th><th class="text-right" scope="col">CPU</th><th class="text-right" scope="col">Load</th><th class="text-right" scope="col">Memory</th><th scope="col">Status</th></tr></thead><tbody>${hosts.slice(0, 6).map((h) => { const st = statusOf(h[2]); return `<tr${h[0] === 'core-db-07' ? ' data-hook="pressure-core"' : ''}><td class="font-semibold">${h[0]}</td><td class="text-ink-muted uppercase">${h[1]}</td><td class="text-right">${h[2].toFixed(1)}%</td><td class="text-right">${h[3].toFixed(2)}</td><td class="text-right">${h[4].toFixed(1)}%</td><td>${badge(tone[st], label[st])}</td></tr>`; }).join('')}</tbody></table></section>
<section aria-label="Alert volume and precision"><div class="flex flex-wrap items-start justify-between gap-3"><div><p class="flex items-center gap-2 text-base font-semibold text-ink">${ic('chart3', 16)}Alert volume &amp; precision</p><p class="mt-1 text-sm text-ink-muted">Confirmed alerts per day. The rate is labelled false alarms ÷ labelled alerts; days without labels show no rate.</p></div><div class="flex flex-wrap items-end gap-2"><label class="text-xs text-ink-muted">Host<input placeholder="All hosts" class="mt-1 block h-8 w-40 input"></label><div class="w-60"><span class="mb-1 block text-xs text-ink-muted">Period</span><div class="flex h-8 w-full items-center gap-2 whitespace-nowrap rounded-sm border border-line bg-surface px-3 text-left text-sm text-ink">${ic('calendar', 16, 'shrink-0 text-ink-muted')}<span class="flex-1 truncate tabular-nums">5 – 11 Nov 2026</span>${ic('chevD', 16, 'shrink-0 text-ink-muted')}</div></div>${button('secondary', 'Apply', { cls: 'h-8' })}</div></div><div class="mt-6"><div class="flex h-[140px] items-end gap-2 border-b border-ink">${days.map((d, i) => `<div class="flex h-full min-w-0 flex-1 flex-col items-center justify-end gap-1 border-t border-rule"><span class="text-xs font-semibold tabular-nums text-ink">${d[1]}</span><div class="w-full ${d[1] === maxA ? 'bg-chart-highlight' : 'bg-chart-bar'}" style="height:${Math.max(2, d[1] / maxA * 100)}px"></div></div>`).join('')}</div><div class="mt-1 flex gap-2">${days.map((d) => `<div class="flex min-w-0 flex-1 flex-col items-center"><span class="text-xs text-ink-muted">${d[0]}</span><span class="text-xs tabular-nums text-ink-muted">${d[2]}</span></div>`).join('')}</div></div></section></div>`;
  }

  /* ---------- incidents list ---------- */
  const OTHER_ROWS = [
    [[2, 9], 'web-edge-03', 2, 0.64, 'Detection', 1], [[1, 52], 'batch-11', 3, 0.58, 'Detection, Prediction', 1], [[1, 37], 'mq-broker-02', 1, 0.52, 'Prediction', 1],
    [[1, 21], 'auth-api-05', 2, 0.61, 'Forecasting', 1], [[0, 58], 'pay-gw-02', 1, 0.47, 'Detection', 1], [[0, 40], 'etl-04', 4, 0.66, 'Detection, Prediction', 1],
    [[23, 48, '10 Nov 2026'], 'cache-09', 1, 0.44, 'Forecasting', 0], [[23, 12, '10 Nov 2026'], 'api-gw-01', 2, 0.55, 'Detection', 0],
  ];
  function incidentsContent(s) {
    const showCore = s.showCore !== false;
    const nOther = s.rows === undefined ? 8 : s.rows;
    const ownerName = s.ownerName || 'Priya N.';
    const row = (t, host, sev, flags, peak, cause, owner, sub, hook) => `<tr class="cursor-pointer"${hook ? ` data-hook="${hook}"` : ''}><td class="whitespace-nowrap text-ink-muted">${at(...t)}</td><td>${link(host)}<p class="text-xs text-ink-muted">${sub}</p></td><td>${sev}</td><td>${flags}×</td><td class="font-semibold">${peak.toFixed(2)}</td><td class="text-ink-muted">${cause}</td><td>${owner}</td></tr>`;
    const unowned = badge('neutral', 'Unowned');
    const rows = [];
    if (showCore) rows.push(row([2, 14], 'core-db-07', badge('critical', 'Confirmed'), 3, 0.98, s.rcaReady === false ? '<span>Investigating…</span>' : 'Memory pressure', s.acked ? `<span class="text-ink">${ownerName}</span>` : unowned, 'Open · <span class="capitalize">Detection, Prediction, Forecasting</span>', 'incident-core'));
    OTHER_ROWS.slice(0, nOther).forEach((r) => rows.push(row(r[0], r[1], badge(r[5] ? 'warning' : 'neutral', 'Inconclusive'), r[2], r[3], '—', unowned, `${r[5] ? 'Open' : 'Resolved, went quiet'} · <span class="capitalize">${r[4]}</span>`)));
    const sel = (t) => selectBtn(t);
    return `<div class="space-y-8">${pageHeader({ section: 'Alert adjudication', title: 'Incidents', actions: `<p class="flex items-center gap-2 text-sm text-ink-muted">${ic('gavel', 16)}Refreshed every 60 seconds</p>` })}
<p class="max-w-2xl text-ink-muted">Every host flagged by detection, prediction or forecasting, grouped so repeat flags of the same problem are one incident. Open one for its root cause, flags, metrics and forecast.</p>
<section class="grid gap-3 md:grid-cols-[2fr_1fr_1fr_1fr_1fr_auto]" aria-label="Filter incidents"><label class="relative block"><span class="sr-only">Search host</span>${ic('search', 16, 'pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-ink-muted')}<input class="input pl-9" placeholder="Search host…"></label>${sel('Open and resolved')}${sel('Any severity')}${sel('Any owner')}${sel('All sources')}${button('ghost', ic('x', 16) + 'Clear', { disabled: true })}</section>
<section><p class="pb-3 text-xs text-ink-muted">Showing ${rows.length} of ${rows.length} incidents</p><div class="overflow-x-auto"><table class="data-table"><thead><tr><th scope="col"><button type="button" class="flex cursor-pointer items-center gap-1 font-semibold">Last flagged${ic('arrowDown', 13)}</button></th><th scope="col">Host</th><th scope="col">Severity</th><th scope="col"><button type="button" class="flex cursor-pointer items-center gap-1 font-semibold">Flags</button></th><th scope="col"><button type="button" class="flex cursor-pointer items-center gap-1 font-semibold">Peak score</button></th><th scope="col">Root cause</th><th scope="col">Owner</th></tr></thead><tbody>${rows.join('')}</tbody></table></div></section></div>`;
  }

  /* ---------- RCA ---------- */
  const RCA_HEAD = 'Memory on core-db-07 has climbed for 40 minutes since the 01:30 batch-settlement job started.';
  const RCA_FIND = ['Swap out rose 6× and load average doubled.', "The job's worker pool is not releasing memory."];
  const RCA_FULL = [RCA_HEAD, ...RCA_FIND].join('\n');
  function rcaPanel(r) {
    r = r || { phase: 'done' };
    if (r.phase === 'investigating') return `<p class="flex items-center gap-2 text-xs text-ink-muted">${ic('searchIc', 16)}Investigating the root cause…</p>`;
    const chars = r.phase === 'done' ? RCA_FULL.length : clamp(r.chars || 0, 0, RCA_FULL.length);
    const done = chars >= RCA_FULL.length;
    const shown = RCA_FULL.slice(0, chars).split('\n');
    const [h, ...f] = shown;
    const ev = [['model-1', 'detection.score', at(2, 14), 'Detection scored 0.98, at or above the 0.80 confirm threshold. The newest bucket sat at 6.2x this host\'s alarm line. Behind it: memUsedPct 91.00 (41% of the score); pgSwapOutGB 0.12 (33% of the score); LoadAvg 6.40 (26% of the score).'], ['metric-1', 'memUsedPct', at(2, 14), 'Memory utilization rose from 62.3% to 91.0% over the last 45 min, above its 80% alarm line'], ['metric-2', 'pgSwapOutGB', at(2, 14), 'Swap-out rose 6× to about 0.12 GB over the last 45 min, above its 0.05 GB alarm line']];
    return `<section aria-label="Root cause"><div class="flex flex-wrap items-center gap-x-4 gap-y-2 text-xs"><span class="font-semibold text-ink">Memory pressure</span>${badge('positive', 'high confidence')}</div><p class="mt-3 text-base font-semibold leading-6 text-ink">${h}</p>${f.length ? `<ul class="mt-2 list-disc space-y-1 pl-5 text-sm leading-6 text-ink-muted">${f.map((x) => `<li>${x}</li>`).join('')}</ul>` : ''}${done ? `<p class="mt-2 text-sm text-ink"><span class="font-semibold">Suggested action: </span>Restart the batch-settlement workers on core-db-07 and cap the pool at 8.</p><div class="mt-3 text-xs"><div class="group flex cursor-pointer items-center gap-1 rounded-sm font-semibold text-ink-muted">${ic('chevD', 16)}Evidence (3)</div><ul class="mt-2 divide-y divide-rule">${ev.map((e) => `<li class="py-2"><div class="flex flex-wrap items-center gap-2 text-ink-muted"><span class="font-mono">[${e[0]}]</span><span>${e[1]}</span><span>${e[2]}</span></div><p class="mt-1 text-ink-muted">${e[3]}</p></li>`).join('')}</ul><p class="mt-2 text-ink-muted">Summary built from the evidence alone; every sentence cites its evidence.</p></div>` : ''}</section>`;
  }

  /* ---------- charts ---------- */
  function niceStep(x) { const pw = 10 ** Math.floor(Math.log10(x)); const f = x / pw; return (f < 1.5 ? 1 : f < 3 ? 2 : f < 7 ? 5 : 10) * pw; }
  function niceAxis(low, high, ceiling) {
    const mid = (low + high) / 2;
    const minSpan = low === 0 && high === 0 ? 1 : Math.max(Math.abs(mid) * 0.02, 0.01);
    const span = Math.max(high - low, minSpan), pad = span * 0.12;
    let lo = mid - span / 2 - pad, up = mid + span / 2 + pad;
    if (low >= 0) lo = Math.max(0, lo);
    if (ceiling !== undefined && high <= ceiling) up = Math.min(ceiling, up);
    const step = niceStep((up - lo) / 4);
    const first = Math.floor(lo / step + 1e-9);
    let last = Math.ceil(up / step - 1e-9);
    if (ceiling !== undefined && high <= ceiling) last = Math.min(last, Math.floor(ceiling / step + 1e-9));
    const decimals = Math.min(4, Math.max(0, -Math.floor(Math.log10(step) + 1e-9)));
    const ticks = Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toFixed(6)));
    return { min: ticks[0], max: ticks[ticks.length - 1], ticks, decimals };
  }
  const fv = (v) => (v >= 100 ? v.toFixed(0) : v.toFixed(2));

  const MET = [
    { key: 'Avg_CPU', label: 'Average CPU', unit: '%', desc: 'Average CPU utilization.', group: 'Compute', base: 38, amp: 7, peak: 93.4, thr: 80, slope: 0.15, bw: 2.5, cap: 99, chance: 0.38 },
    { key: 'LoadAvg', label: 'Load average', unit: 'load', desc: 'CPU and system runnable-queue pressure.', group: 'Compute', base: 3.2, amp: 0.35, peak: 6.4, thr: 8, slope: 0.05, bw: 0.3, chance: 0.31 },
    { key: 'memUsedGB', label: 'Used memory', unit: 'GB', desc: 'Memory currently in use.', group: 'Memory', derived: 'used', slope: 3.4, bw: 3, cap: 256, cap2: 256 },
    { key: 'memFreeGB', label: 'Free memory', unit: 'GB', desc: 'Memory currently available.', group: 'Memory', derived: 'free', slope: -3.4, bw: 3, floor: 0 },
    { key: 'memTotalGB', label: 'Total memory', unit: 'GB', desc: 'Installed physical memory.', group: 'Memory', derived: 'total', slope: 0, bw: 0.05 },
    { key: 'memUsedPct', label: 'Memory utilization', unit: '%', desc: 'Used memory as a share of installed memory.', group: 'Memory', base: 62.3, amp: 0.5, peak: 91, thr: 95, slope: 1.35, bw: 1.1, cap: 99.4, chance: 0.97, hook: 'metrics-chart' },
    { key: 'pgSwapOutGB', label: 'Swap out', unit: 'GB', desc: 'Memory paged or swapped out.', group: 'Memory', base: 0.02, amp: 0.005, peak: 0.12, thr: 0.25, slope: 0.006, bw: 0.01, chance: 0.54 },
    { key: 'Avg Queue', label: 'Average queue', unit: 'queue depth', desc: 'Average disk or I/O queue backlog.', group: 'Storage I/O', base: 0.8, amp: 0.3, peak: 2.1, slope: 0, bw: 0.4, chance: 0.12 },
    { key: 'Avg Wait', label: 'Average wait', unit: 'ms', desc: 'Average disk or I/O wait time.', group: 'Storage I/O', base: 4.2, amp: 1.2, peak: 11, slope: 0, bw: 1.2 },
    { key: 'Req/S', label: 'Requests', unit: 'req/s', desc: 'Disk, application, or storage requests per second.', group: 'Storage I/O', base: 1200, amp: 150, peak: 1900, slope: 0, bw: 120 },
    { key: 'Write/S', label: 'Write operations', unit: 'ops/s', desc: 'Disk or storage write activity per second.', group: 'Storage I/O', base: 640, amp: 90, peak: 1100, slope: 0, bw: 80 },
    { key: 'BandwPct', label: 'Bandwidth utilization', unit: '%', desc: 'Disk and storage bandwidth utilization.', group: 'Storage I/O', base: 31, amp: 4, peak: 52, slope: 0, bw: 2 },
  ];
  const PROFILE = [0, 0.55, 0.8, 1, 0.78, 0.5, 0.28, 0.1, 0.02]; // j = 92..100
  const MEMPCT = MET[5];
  function extRaw(m, j) { // value of metric at extended index j (0..100); 95 = 02:14 peak
    const pctAt = (jj) => (jj >= 92 ? MEMPCT.base + (MEMPCT.peak - MEMPCT.base) * PROFILE[jj - 92] : MEMPCT.base + MEMPCT.amp * (rnd(jj, 7) * 2 - 1));
    if (m.derived === 'used') return pctAt(j) * 2.56;
    if (m.derived === 'free') return 256 - pctAt(j) * 2.56;
    if (m.derived === 'total') return 256;
    const k = m.key.length;
    return j >= 92 ? m.base + (m.peak - m.base) * PROFILE[j - 92] + m.amp * 0.3 * (rnd(j, k) - 0.5) * (j > 95 ? 1 : 0) : m.base + m.amp * (rnd(j, k) * 2 - 1);
  }
  const extAt = (m, x) => { const a = Math.floor(x), f = x - a; return f < 1e-9 ? extRaw(m, a) : lerp(extRaw(m, a), extRaw(m, a + 1), f); };

  /** chart. o: {m metric, shift (0..5), r recovered, draw, fc, thr, anom, hook, forecast bool, series override} */
  function chart(o) {
    const W = 640, H = 260, B = { top: 18, right: 20, bottom: 38, left: 54 };
    const m = o.m, s = o.shift || 0, draw = o.draw === undefined ? 1 : o.draw;
    const hist = o.series || Array.from({ length: 96 }, (_, i) => extAt(m, i + s));
    const cur = hist[95];
    const r = o.r || 0;
    const steps = [];
    if (o.forecast !== false) for (let k = 1; k <= 48; k++) {
      const slope = (m.slope || 0) * (1 - r);
      let med = cur + slope * k; const hi = m.cap !== undefined ? m.cap : m.unit === '%' ? 99 : Infinity;
      med = Math.min(hi, Math.max(m.floor === undefined ? -Infinity : m.floor, med));
      const w = m.bw * (1 + 0.05 * k) * (1 - 0.3 * r);
      steps.push({ p50: med, p10: Math.max(m.floor === undefined ? -Infinity : m.floor, med - w), p90: Math.min(m.unit === '%' ? 100 : (m.cap2 || Infinity), med + w * 1.3) });
    }
    const thr = m.thr === undefined ? null : m.thr;
    const shown = [...hist, ...steps.flatMap((x) => [x.p10, x.p90]), ...(thr === null ? [] : [thr])];
    const axis = niceAxis(Math.min(...shown), Math.max(...shown), m.unit === '%' ? 100 : undefined);
    const pw = W - B.left - B.right, ph = H - B.top - B.bottom, range = axis.max - axis.min || 1;
    const span = steps.length ? 95 + 48 : 95;
    const xOf = (i) => B.left + (i / span) * pw;
    const yOf = (v) => B.top + (1 - (v - axis.min) / range) * ph;
    const pth = (pts) => pts.map(([x, y], i) => `${i ? 'L' : 'M'} ${+x.toFixed(2)} ${+y.toFixed(2)}`).join(' ');
    const line = pth(hist.map((v, i) => [xOf(i), yOf(v)]));
    const cp = [xOf(95), yOf(cur)];
    const up = [cp, ...steps.map((x, k) => [xOf(96 + k), yOf(x.p90)])], lo = [cp, ...steps.map((x, k) => [xOf(96 + k), yOf(x.p10)])];
    const band = steps.length ? `${pth(up)} ${pth([...lo].reverse()).replace('M', 'L')} Z` : '';
    const med = steps.length ? pth([cp, ...steps.map((x, k) => [xOf(96 + k), yOf(x.p50)])]) : '';
    const nowMin = 134 + s * 15;
    const xt = [[xOf(0), hhmm(nowMin - 95 * 15)], [cp[0], hhmm(nowMin)], [xOf(143), hhmm(nowMin + 720)]];
    const fa = o.fc === undefined ? 1 : o.fc, ta = o.thr === undefined ? 1 : o.thr, aa = o.anom === undefined ? 1 : o.anom;
    const cid = 'clip-' + m.key.replace(/\W/g, '') + (o.uid || '');
    const clip = draw >= 1 ? '' : ` clip-path="url(#${cid})"`;
    const chance = m.chance === undefined ? undefined : (m.key === 'memUsedPct' && r >= 0.5 ? 0.03 : m.chance);
    const ax = ((a) => a)(0);
    const anomX0 = xOf(93 - s), anomX1 = xOf(95 - s), ay = yOf(extAt(m, 95));
    const anomaly = o.anomaly && aa > 0 && 95 - s >= 0 ? `<g opacity="${aa}"><rect x="${anomX0}" y="${B.top}" width="${anomX1 - anomX0}" height="${ph}" class="fill-chart-anomaly-region"/><circle cx="${anomX1}" cy="${yOf(hist[Math.max(0, 95 - Math.round(s))]) }" r="4" class="fill-chart-highlight"/><text x="${anomX1 - 6}" y="${B.top + 12}" text-anchor="end" class="fill-red-ink text-xs">${hhmm(134).slice(0, 5)}</text></g>` : '';
    const idm = o.hook ? ` data-hook="${o.hook}"` : '';
    return `<article${idm}><div class="flex flex-col justify-between gap-4 sm:flex-row sm:items-start"><div><h3 class="text-base font-semibold text-ink">${o.title || m.label}</h3><p class="mt-1 text-sm text-ink-muted">${o.desc || m.desc}</p></div><div class="shrink-0 sm:text-right"><p class="eyebrow">Latest</p><p class="mt-1 text-2xl font-light tabular-nums text-ink">${fv(cur)} <span class="text-sm text-ink-muted">${m.unit}</span></p>${chance !== undefined ? badge(chance >= 0.5 ? 'warning' : 'neutral', `${Math.round(chance * 100)}% chance of a sustained breach within 4 h`, 'mt-1') : ''}</div></div>
<div class="mt-6 overflow-x-auto"><svg viewBox="0 0 ${W} ${H}" class="h-56 min-w-130 w-full" role="img">${axis.ticks.map((v, i) => { const y = yOf(v); return `<g><line x1="${B.left}" x2="${B.left + pw}" y1="${y}" y2="${y}" class="${i === 0 ? 'stroke-ink' : 'stroke-rule'}" stroke-width="1"/><text x="${B.left - 9}" y="${y + 4}" text-anchor="end" class="fill-ink-muted text-xs">${v.toFixed(axis.decimals)}</text></g>`; }).join('')}${xt.map((t, i) => `<text x="${t[0]}" y="${H - 10}" text-anchor="${i === 0 ? 'start' : i === 2 ? 'end' : 'middle'}" class="fill-ink-muted text-xs">${steps.length && i === 1 ? 'now ' : ''}${t[1]}</text>`).join('')}${draw >= 1 ? '' : `<clipPath id="${cid}"><rect x="0" y="0" width="${(B.left + draw * (xOf(95) - B.left)).toFixed(2)}" height="${H}"/></clipPath>`}${anomaly}<path d="${line}" fill="none" class="stroke-chart-line" stroke-width="1.5" vector-effect="non-scaling-stroke"${clip}/>${steps.length ? `<g opacity="${fa}"><line x1="${cp[0]}" x2="${cp[0]}" y1="${B.top}" y2="${B.top + ph}" class="stroke-rule" stroke-width="1"/><path d="${band}" class="fill-chart-band"/><path d="${med}" fill="none" class="stroke-ink-muted" stroke-width="1.5" stroke-dasharray="4 3" vector-effect="non-scaling-stroke"/></g>` : ''}${thr !== null ? `<g opacity="${ta}"><line x1="${B.left}" x2="${B.left + pw}" y1="${yOf(thr)}" y2="${yOf(thr)}" class="stroke-warning" stroke-width="1.5" stroke-dasharray="1 3" stroke-linecap="round"/><text x="${B.left + pw}" y="${yOf(thr) - 5}" text-anchor="end" class="fill-warning text-xs">breach line ${fv(thr)}</text></g>` : ''}${draw >= 1 ? `<circle cx="${cp[0]}" cy="${cp[1]}" r="3" class="fill-chart-line"/>` : ''}</svg></div>
${(steps.length || o.legend) ? `<p class="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-ink-muted"><span class="flex items-center gap-1.5"><span class="h-0.5 w-4 bg-chart-line" aria-hidden="true"></span>Last 24 h</span>${steps.length ? `<span class="flex items-center gap-1.5"><span class="h-2.5 w-4 bg-chart-band" aria-hidden="true"></span>Forecast, 10th–90th percentile</span><span class="flex items-center gap-1.5"><span class="h-0.5 w-4 border-t-2 border-dashed border-ink-muted" aria-hidden="true"></span>Forecast median</span>` : ''}${thr !== null ? `<span class="flex items-center gap-1.5"><span class="h-0.5 w-4 border-t-2 border-dotted border-warning" aria-hidden="true"></span>Breach line</span>` : ''}</p>` : ''}
<dl class="mt-4 grid grid-cols-3 border-t border-rule pt-4 text-sm"><div><dt class="text-ink-muted">Low</dt><dd class="mt-1 font-semibold text-ink">${fv(Math.min(...hist))} ${m.unit}</dd></div><div class="border-x border-rule px-4"><dt class="text-ink-muted">Average</dt><dd class="mt-1 font-semibold text-ink">${fv(hist.reduce((a, b) => a + b, 0) / hist.length)} ${m.unit}</dd></div><div class="text-right"><dt class="text-ink-muted">High</dt><dd class="mt-1 font-semibold text-ink">${fv(Math.max(...hist))} ${m.unit}</dd></div></dl></article>`;
  }

  const forecastSummary = (r) => r >= 0.5
    ? badge('positive', 'No sustained breach forecast in the next 4 h', 'text-sm')
    : badge('warning', 'Sustained breach forecast within 4 h: Memory utilization, Swap out', 'text-sm');

  function chartOpts(s, m) {
    const r = clamp(s.recovered || 0);
    return { m, shift: r * 5, r, draw: s.draw, fc: s.forecast, thr: s.threshold, anom: s.anomaly, anomaly: !!m.hook && s.anomaly !== 0 && s.anomaly !== false, hook: m.hook };
  }

  function metricsContent(s) {
    const r = clamp(s.recovered || 0);
    const groups = ['Compute', 'Memory', 'Storage I/O'];
    const only = s.charts === 'memory';
    const body = groups.filter((g) => !only || g === 'Memory').map((g) => {
      const ms = MET.filter((m) => m.group === g && (!only || m.key === 'memUsedPct'));
      return `<section class="border-t border-rule pt-6"><div class="mb-4"><p class="eyebrow">${g}</p><h2 class="mt-1 text-xl font-semibold text-ink">${g === 'Storage I/O' ? 'Storage and I/O throughput' : g + ' performance'}</h2></div><div class="grid gap-8 xl:grid-cols-2">${ms.map((m) => chart(chartOpts(s, m))).join('')}</div></section>`;
    }).join('');
    return `<div class="space-y-8">${pageHeader({
      section: 'Infrastructure monitoring', title: 'Machine metrics',
      description: `<p>Compare the 24-hour performance profile of each monitored machine, sampled on the platform's 15-minute grid.</p>`,
      actions: `<dl class="mr-2 text-right text-xs text-ink-muted"><div><dt class="inline">Refreshed </dt><dd class="inline font-semibold text-ink">${hhmm(135)}</dd></div><div class="mt-1"><dt class="inline">Newest reading </dt><dd class="inline font-semibold text-ink">${at(2, 14)}</dd></div></dl>${button('secondary', ic('refresh', 16) + 'Refresh')}`,
    })}
<section><div class="flex flex-col gap-5 lg:flex-row lg:items-end lg:justify-between"><div class="w-full max-w-xl"><p class="text-sm font-semibold text-ink">Machine</p><p class="mt-1 text-sm text-ink-muted">Choose a host to load its individual metric series.</p><div class="mt-3"><button class="flex h-10 w-full cursor-pointer items-center justify-between gap-3 rounded-sm border border-line bg-surface px-3 text-left text-sm font-semibold text-ink hover:bg-panel"><span>core-db-07</span><span class="shrink-0 text-ink-muted">${ic('chevD', 16)}</span></button></div></div><div class="space-y-2 text-sm lg:text-right"><p class="flex items-center gap-2 text-ink-muted lg:justify-end">${ic('clock', 16)}24 hours · 15-minute cadence · 12-hour forecast</p>${forecastSummary(r)}</div></div></section>${body}</div>`;
  }

  /* ---------- incident ---------- */
  const FLAGS = [
    [[1, 58], 'Forecasting', '20261110T175800Z/core-db-07', 0.61, 'Inconclusive', ['info', 'Opened']],
    [[2, 10], 'Prediction', '20261110T181000Z/core-db-07', 0.74, 'Inconclusive', ['neutral', 'Repeat']],
    [[2, 14], 'Detection', '20261110T181400Z/core-db-07', 0.98, 'Confirmed', ['warning', 'Escalated']],
  ];
  function incidentContent(s) {
    const n = clamp(s.flags === undefined ? 3 : s.flags, 0, 3);
    const ownerName = s.ownerName || 'Priya N.', ownerNote = s.ownerNote === undefined ? 'On-call' : s.ownerNote;
    const ownership = s.acked
      ? `<div class="space-y-2"><div class="flex flex-wrap items-center justify-between gap-2"><p class="font-semibold text-ink" data-hook="ack">${ic('userCheck', 16, 'mr-1.5 inline align-[-2px]')}Acknowledged by ${ownerName} · ${at(2, 15)}${ownerNote ? `<span class="font-normal text-ink-muted"> — ${ownerNote}</span>` : ''}</p>${button('ghost', 'Un-acknowledge', { size: 'sm' })}</div></div>`
      : `<div class="space-y-2">${button('secondary', ic('userCheck', 16) + 'Acknowledge', { hook: 'ack' })}</div>`;
    const feedback = `<div><p class="eyebrow">Feedback</p><textarea rows="2" placeholder="Add a note (optional)" class="input mt-1 h-auto min-h-24 cursor-text py-2"></textarea><p class="text-right text-xs text-ink-muted">0/500</p><div class="mt-2 flex flex-wrap items-center gap-2">${button('secondary', 'Real incident', { size: 'sm' })}${button('secondary', 'False alarm', { size: 'sm' })}</div></div>`;
    const flagsTable = `<div class="overflow-x-auto"><table class="data-table" data-hook="flags"><thead><tr><th scope="col">Judged</th><th scope="col">Source</th><th scope="col">Score</th><th scope="col">Verdict</th><th scope="col">Effect</th></tr></thead><tbody>${FLAGS.slice(0, Math.round(n)).map((f) => `<tr><td class="whitespace-nowrap text-ink-muted">${at(...f[0])}</td><td class="capitalize">${f[1]}<p class="text-xs font-normal normal-case text-ink-muted">${f[2]}</p></td><td class="font-semibold">${f[3].toFixed(2)}</td><td class="text-ink-muted capitalize">${f[4]}</td><td>${badge(f[5][0], f[5][1])}</td></tr>`).join('')}</tbody></table></div><p class="mt-3 text-xs text-ink-muted">Only flags that open or escalate an incident notify anyone; repeats only count.</p>`;
    const m = MEMPCT, r = clamp(s.recovered || 0);
    return `<div class="space-y-8">${backLink}${pageHeader({
      section: 'Open incident',
      title: `<span class="flex flex-wrap items-center gap-3">core-db-07${badge('critical', 'Confirmed')}</span>`,
      actions: `${button('secondary', ic('checkBig', 16) + 'Resolve')}<a class="inline-flex h-10 cursor-pointer items-center gap-2 rounded-sm border border-line bg-surface px-4 text-sm font-semibold text-ink hover:bg-panel">${ic('chart4', 16)}Open in Metrics</a>`,
    })}
<p class="max-w-3xl text-ink-muted">Flagged 3 times by <span class="capitalize">Detection</span> and <span class="capitalize">Prediction</span> and <span class="capitalize">Forecasting</span>, from ${at(1, 58)} to ${at(2, 14)}.</p>
<div class="grid gap-8 xl:grid-cols-[1fr_1.4fr]"><div class="space-y-8">${panel('Incident', 'What, where and when', `<dl class="grid grid-cols-[160px_1fr]">${fact('Flagged by', '<span class="capitalize">Detection, Prediction, Forecasting</span>')}${fact('Peak score', '0.98')}${fact('Host', 'core-db-07')}${fact('Site', 'LDN')}${fact('First flagged', at(1, 58))}${fact('Last flagged', at(2, 14))}${fact('Flags', '3')}${fact('Host last reported', at(2, 14))}</dl>`)}${panel('Ownership', "Who's on it", ownership)}${panel('Follow-up', 'Was it real?', feedback, { label: 'Feedback' })}</div>${panel('Analysis', 'Root cause', rcaPanel(s.rca), { label: 'Root-cause analysis', hook: 'rca' })}</div>
${panel('Timeline', 'Flags in this incident', flagsTable, { label: 'Flags' })}
<section class="space-y-8" aria-label="Host metrics"><div class="flex flex-col justify-between gap-3 border-t border-rule pt-6 md:flex-row md:items-center"><div><p class="eyebrow">Machine</p><h2 class="mt-1 text-base font-semibold text-ink">core-db-07: last 24 hours and forecast</h2></div><div class="text-sm">${forecastSummary(r)}</div></div><div class="grid gap-8 xl:grid-cols-2">${chart(chartOpts(s, m))}</div></section></div>`;
  }

  /* ---------- thresholds ---------- */
  function thresholdsContent() {
    const hist = [[3, '0.80', 'Administrator', at(0, 41, '2 Nov 2026'), 'Back to 0.80: keeps routine blips inconclusive'], [2, '0.75', 'Administrator', at(17, 20, '19 Oct 2026'), 'Trial at 0.75 after the overnight review'], [1, '0.80', 'system', at(0, 28, '4 Oct 2026'), 'Seeded from JUDGE_CONFIRM_THRESHOLD']];
    return `<div class="space-y-8">${pageHeader({ section: 'Alert adjudication', title: 'Detection thresholds' })}
<p class="max-w-2xl text-ink-muted">A flagged host scoring at or above the confirm threshold is confirmed; below it, the verdict is inconclusive and left for a person. Every change is kept, with who made it and why.</p>
<section aria-label="Current thresholds">${statBlock('In force', '0.80', 'Confirm threshold · version 3')}<p class="mt-4 text-ink-muted">Set by ${hist[0][2]} on ${hist[0][3]}: “${hist[0][4]}”</p></section>
<div><form class="border-t border-rule pt-6" aria-label="Change thresholds"><p class="eyebrow">Admin</p><h2 class="mt-1 text-base font-semibold text-ink">Change the confirm threshold</h2><div class="mt-4 grid gap-4 md:grid-cols-[12rem_1fr]"><label class="eyebrow block">Confirm threshold<input class="input mt-2" type="number" value="0.8"></label><label class="eyebrow block">Reason<input class="input mt-2" placeholder="Why this value, e.g. the target it meets"></label></div>${button('primary', 'Save as a new version', { cls: 'mt-6' })}</form></div>
<section class="border-t border-rule pt-6" aria-label="Threshold history"><h2 class="flex items-center gap-2 text-base font-semibold text-ink">${ic('history', 16)}History</h2><div class="mt-4 overflow-x-auto"><table class="data-table"><thead><tr><th>Version</th><th>Threshold</th><th>Who</th><th>When</th><th>Reason</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody>${hist.map((h, i) => `<tr><td class="font-semibold">v${h[0]}</td><td>${h[1]}</td><td class="text-ink-muted">${h[2]}</td><td class="whitespace-nowrap text-ink-muted">${h[3]}</td><td class="text-ink-muted">${h[4]}</td><td class="text-right">${i ? button('ghost', ic('rotate', 14) + 'Restore', { size: 'sm' }) : ''}</td></tr>`).join('')}</tbody></table></div></section></div>`;
  }

  /* ---------- model health ---------- */
  function modelsContent() {
    const rate = (v, d = 1) => `${(v * 100).toFixed(d)}%`;
    const TN = 15990;
    const ex = [['CPU', 40, 25, 4], ['I/O wait', 18, 22, 6], ['Load per core', 52, 14, 5], ['Swap', 44, 3, 0]];
    const tp = ex.reduce((a, e) => a + e[1], 0), fp = ex.reduce((a, e) => a + e[2], 0), fn = ex.reduce((a, e) => a + e[3], 0);
    const P_ = tp / (tp + fp), R_ = tp / (tp + fn), F1 = 2 * P_ * R_ / (P_ + R_);
    const tile = (l, v, h) => statBlock(l, v, h);
    const days = Array.from({ length: 30 }, (_, i) => ({ f1: clamp(0.78 + 0.1 * Math.sin(i / 4) + (rnd(i, 1) - 0.5) * 0.1), recall: clamp(0.93 + (rnd(i, 2) - 0.5) * 0.12), fpr: clamp(0.004 + rnd(i, 3) * 0.006) }));
    const w = 640, h = 180, pad = { left: 36, top: 8, bottom: 22 }, pw = w - pad.left - 8, ph = h - pad.top - pad.bottom;
    const path = (k) => days.map((d, i) => `${i ? 'L' : 'M'}${(i * pw / 29).toFixed(1)} ${((1 - d[k]) * ph).toFixed(1)}`).join(' ');
    const fprY = pad.top + (1 - 0.05) * ph;
    const toggle = (t, on) => `<button type="button" class="h-8 cursor-pointer rounded-sm border px-3 text-sm font-semibold ${on ? 'border-ink bg-panel text-ink' : 'border-line text-ink-muted hover:bg-panel hover:text-ink'}">${t}</button>`;
    const holdout = (f, p, r, fpr) => `<span>F1 ${f} · P ${p} · R ${r} · FPR ${fpr}</span>`;
    const series = [['F1', 'text-chart-line', ''], ['Recall', 'text-ink-muted', '4 3'], ['False-positive rate', 'text-ink-muted', '1 3']];
    return `<div class="space-y-8">${pageHeader({
      section: 'Prediction model', title: 'Model health',
      description: `<p>Every bucket the MoE model scores, flagged or not, checked against the critical-state rules on the same clean data. Windows end at the newest data bucket (${at(2, 14)}).</p>`,
      actions: `<span class="flex items-center gap-2 text-sm font-semibold text-ink">${ic('activity', 16)}moe_w1_005_Standard_prc_p99_min1_v2_joint</span>${selectBtn("Serving now", "w-64")}`,
    })}
<section class="space-y-4" aria-label="Performance by window"><div class="inline-flex gap-2" role="group">${toggle('Last 24 hours')}${toggle('Last 7 days', true)}${toggle('Last 30 days')}</div><p class="text-sm text-ink-muted">${fmtN(tp + fp + fn + TN)} host-buckets scored.</p>
<div class="space-y-8"><div class="grid grid-cols-2 gap-8 lg:grid-cols-4">${tile('Precision', rate(P_), `${tp} right of ${tp + fp} flagged`)}${tile('Recall', rate(R_), `${tp} caught of ${tp + fn} critical`)}${tile('F1', F1.toFixed(2), 'Balance of the two')}${tile('False-positive rate', rate(fp / (fp + TN), 2), `${fp} of ${fp + TN} normal buckets · target ≤ 5%`)}</div>
<div class="overflow-x-auto"><table class="data-table"><thead><tr><th>Expert</th><th class="text-right">Precision</th><th class="text-right">Recall</th><th class="text-right">FPR</th><th class="text-right">TP / FP / FN</th></tr></thead><tbody>${ex.map((e) => `<tr><td class="font-semibold text-ink">${e[0]}</td><td class="text-right text-ink">${rate(e[1] / (e[1] + e[2]))}</td><td class="text-right text-ink">${rate(e[3] === 0 && e[1] === 0 ? 0 : e[1] / (e[1] + e[3]))}</td><td class="text-right text-ink">${rate(e[2] / (e[2] + TN), 2)}</td><td class="text-right text-ink-muted">${e[1]} / ${e[2]} / ${e[3]}</td></tr>`).join('')}</tbody></table></div></div></section>
<section class="border-t border-rule pt-6" aria-label="Daily trend"><h2 class="text-xl font-semibold text-ink">Daily trend</h2><p class="mt-1 text-sm text-ink-muted">Each data day of the last 30. A missing point is a day where the rate is undefined.</p><svg class="mt-4 w-full" viewBox="0 0 ${w} ${h}" role="img">${[0, 0.5, 1].map((t) => { const y = pad.top + (1 - t) * ph; return `<g><line x1="${pad.left}" x2="${pad.left + pw}" y1="${y}" y2="${y}" class="${t === 0 ? 'stroke-ink' : 'stroke-rule'}"/><text x="${pad.left - 6}" y="${y + 4}" text-anchor="end" class="fill-ink-muted text-xs">${t * 100}%</text></g>`; }).join('')}<line x1="${pad.left}" x2="${pad.left + pw}" y1="${fprY}" y2="${fprY}" class="stroke-warning" stroke-width="1.5" stroke-dasharray="1 3" stroke-linecap="round"/><text x="${pad.left + pw}" y="${fprY - 5}" text-anchor="end" class="fill-warning text-xs">FPR target 5%</text><g transform="translate(${pad.left} ${pad.top})">${[['f1', 'text-chart-line', ''], ['recall', 'text-ink-muted', '4 3'], ['fpr', 'text-ink-muted', '1 3']].map(([k, c, d]) => `<path d="${path(k)}" fill="none" class="${c}" stroke="currentColor" stroke-width="1.5" ${d ? `stroke-dasharray="${d}"` : ''} vector-effect="non-scaling-stroke"/>`).join('')}</g><text x="${pad.left}" y="${h - 6}" class="fill-ink-muted text-xs">2026-10-13</text><text x="${pad.left + pw}" y="${h - 6}" text-anchor="end" class="fill-ink-muted text-xs">2026-11-11</text></svg><ul class="mt-3 flex flex-wrap gap-4 text-xs text-ink-muted">${series.map((x) => `<li class="flex items-center gap-2"><span class="h-0.5 w-4 ${x[2] ? 'border-t-2 border-current ' + (x[2] === '1 3' ? 'border-dotted' : 'border-dashed') : 'bg-current'} ${x[1]}"></span>${x[0]}</li>`).join('')}</ul></section>
<section class="border-t border-rule pt-6" aria-label="Model versions"><div class="mb-4 flex flex-wrap items-center justify-between gap-3"><div><h2 class="text-xl font-semibold text-ink">Versions</h2><p class="mt-1 text-sm text-ink-muted">A retrain trains a candidate on the data before the last week, then scores it and the current model on that week.</p></div>${button('primary', ic('refresh', 16) + 'Retrain')}</div><div class="overflow-x-auto"><table class="data-table"><thead><tr><th>Version</th><th>Status</th><th>Holdout: this version</th><th>Holdout: model it replaces</th><th><span class="sr-only">Actions</span></th></tr></thead><tbody><tr><td><p class="font-semibold text-ink">moe_w1_005_Standard_prc_p99_min1_v2_joint</p><p class="text-xs text-ink-muted">${at(9, 12, '2 Nov 2026')} · promoted by Administrator</p></td><td>${badge('positive', 'current')}</td><td class="text-ink">${holdout('0.80', '71%', '91%', '0.40%')}</td><td class="text-ink-muted">${holdout('0.74', '66%', '88%', '0.52%')}<p class="text-xs">moe_w1_004_Standard</p></td><td></td></tr><tr><td><p class="font-semibold text-ink">moe_w1_004_Standard</p><p class="text-xs text-ink-muted">${at(9, 5, '5 Oct 2026')}</p></td><td>${badge('neutral', 'retired')}</td><td class="text-ink">${holdout('0.74', '66%', '88%', '0.52%')}</td><td class="text-ink-muted">${holdout('0.69', '61%', '84%', '0.61%')}<p class="text-xs">moe_w1_003_Standard</p></td><td></td></tr></tbody></table></div></section></div>`;
  }

  /* ---------- audit ---------- */
  function auditContent() {
    const LAB = { 'alert.acknowledge': 'Acknowledged alert', 'alert.unacknowledge': 'Reopened alert', 'alert.feedback': 'Labelled alert', 'threshold.update': 'Changed thresholds', 'user.create': 'Created user', 'user.update': 'Changed user', 'auth.password_change': 'Changed own password', 'session.revoke': 'Signed out a session', 'session.revoke_all': 'Signed out everywhere' };
    const id = (k) => `${(0x1000 + k * 7919).toString(16).slice(0, 4)}${(0xa000 + k * 104729).toString(16).slice(0, 4)}-${(0x3c00 + k * 37).toString(16)}-4b1${k % 10}-9c${k % 10}e-5a21d8b7e60${k % 10}`;
    const A = 'admin', Pn = 'Priya N.';
    const rows = [
      [[2, 15], Pn, 'alert.acknowledge', 'verdict', 1, '“On-call”'],
      [[2, 11], A, 'alert.feedback', 'verdict', 2, 'false_alarm'],
      [[2, 4], A, 'alert.feedback', 'verdict', 3, 'false_alarm'],
      [[1, 58], A, 'incident.resolve', 'incident', 4, ''],
      [[1, 52], Pn, 'alert.acknowledge', 'verdict', 5, ''],
      [[1, 47], A, 'alert.acknowledge', 'verdict', 6, ''],
      [[1, 41], A, 'incident.resolve', 'incident', 7, ''],
      [[1, 36], Pn, 'alert.unacknowledge', 'verdict', 8, ''],
      [[1, 33], Pn, 'alert.acknowledge', 'verdict', 8, ''],
      [[1, 27], A, 'alert.feedback', 'verdict', 9, 'real_incident'],
      [[1, 18], A, 'threshold.update', 'threshold', 10, '“Back to 0.80: keeps routine blips inconclusive”'],
      [[1, 12], A, 'incident.resolve', 'incident', 11, ''],
      [[1, 6], Pn, 'alert.acknowledge', 'verdict', 12, ''],
      [[1, 1], A, 'alert.feedback', 'verdict', 13, 'real_incident'],
    ].map((r) => [at(...r[0]), r[1], r[1] === 'admin' ? 'Admin' : 'Operator', LAB[r[2]] || r[2], `${r[3]}: ${id(r[4])}`, 'success', r[5]]);
    const outTone = { success: 'positive', denied: 'critical', failed: 'warning' };
    return `<div class="space-y-8">${pageHeader({ section: 'Administration', title: 'Audit log', description: `<span>Every change made through Sentinel and every refused attempt, newest first. Entries can't be edited or deleted.</span>` })}
<form class="grid gap-4 md:grid-cols-[1fr_14rem_16rem_auto] md:items-end" aria-label="Filter the audit log"><label class="block eyebrow">User<input class="input mt-2 h-10" placeholder="Username"></label><div><span class="eyebrow mb-2 block">Action</span>${selectBtn('All actions')}</div><div><span class="mb-2 block eyebrow">Date range</span><div class="flex h-10 w-full cursor-pointer items-center gap-2 whitespace-nowrap rounded-sm border border-line bg-surface px-3 text-left text-sm text-ink">${ic('calendar', 16, 'shrink-0 text-ink-muted')}<span class="flex-1 truncate tabular-nums">Any date</span>${ic('chevD', 16, 'shrink-0 text-ink-muted')}</div></div>${button('primary', 'Apply')}</form>
<section aria-label="Audit entries"><div class="overflow-x-auto"><table class="data-table"><thead><tr><th>When</th><th>Who</th><th>Action</th><th>Outcome</th><th>Detail</th></tr></thead><tbody>${rows.map((r) => `<tr class="align-top"><td class="whitespace-nowrap text-ink-muted">${r[0]}</td><td><p class="font-semibold text-ink">${r[1]}</p><p class="text-xs capitalize text-ink-muted">${r[2]}</p></td><td class="text-ink">${r[3]}<p class="max-w-56 truncate text-xs text-ink-muted">${r[4]}</p></td><td>${badge(outTone[r[5]], r[5], 'capitalize')}</td><td class="text-ink-muted">${r[6]}</td></tr>`).join('')}</tbody></table></div><div class="mt-4 flex items-center justify-between gap-4 text-sm text-ink-muted"><p class="flex items-center gap-2">${ic('scroll', 16)}1–${rows.length} of ${rows.length}</p><div class="flex gap-2">${button('secondary', ic('chevL', 16) + 'Newer', { cls: 'h-9', disabled: true })}${button('secondary', 'Older' + ic('chevR', 16), { cls: 'h-9', disabled: true })}</div></div></section></div>`;
  }

  /* ---------- bell (cropped) ---------- */
  function bellFrag(s = {}) {
    const dark = s.theme === 'dark', count = s.count === undefined ? 1 : s.count, open = s.open !== false;
    return `<div class="${dark ? 'dark' : ''}" style="width:500px;height:300px;overflow:hidden;position:relative"><div class="bg-canvas text-ink font-sans text-sm antialiased relative" style="width:500px;height:300px;overflow:hidden"><div class="absolute left-0 top-0 z-50 flex h-14 items-center justify-end gap-1 border-b border-rule bg-surface px-6" style="width:500px">${bellWrap(count, open, s.highlight)}<button class="icon-button" type="button">${ic(dark ? 'moon' : 'sun', 20)}</button><button class="grid size-8 place-items-center rounded-full bg-panel text-xs font-semibold text-ink">A</button></div></div></div>`;
  }

  const SP = {
    css, shell,
    overview: page('overview', [...R, { label: 'Operations' }], overviewContent),
    metrics: page('metrics', [...R, { label: 'Metrics' }], metricsContent),
    incidents: page('judge', [...R, { label: 'Judge' }], incidentsContent),
    incident: page('judge', [...R, { label: 'Judge' }, { label: 'Incident' }], incidentContent),
    thresholds: page('thresholds', [...R, { label: 'Thresholds' }], thresholdsContent),
    modelHealth: page('models', [...R, { label: 'Model health' }], modelsContent),
    audit: page('audit', [...R, { label: 'Audit log' }], auditContent),
    bell: bellFrag,
  };
  SP.verdict = SP.incident;
  SP.content = { overview: SP.overview.content, metrics: SP.metrics.content, incidents: SP.incidents.content, incident: SP.incident.content, thresholds: SP.thresholds.content, modelHealth: SP.modelHealth.content, audit: SP.audit.content };
  window.SP = SP;
})();
