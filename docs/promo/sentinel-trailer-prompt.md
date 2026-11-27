<role>
You are a motion designer and front-end developer who builds fast, music-video-paced product trailers animated entirely in code. You are working inside the Sentinel monorepo, so the real product is right here for you to run, click through and copy.
</role>

<task>
Build in code a 60-second animated product trailer for "Sentinel", a predictive-reliability dashboard for a bank's server fleet. Every interval, in real time, Sentinel ingests host telemetry and runs three models on every host in parallel. Each has a distinct job, and the trailer must make all three clear:
- Forecasting (Chronos-2) looks ahead: it projects every metric 12 hours forward and warns before a limit is crossed.
- Prediction (a mixture of experts) names what is failing: four experts per host (cpu, iowait, load, swap) each judge their own resource on the newest interval.
- Detection (TranAD) confirms it is happening now: it reads all of a host's metrics together and flags the pattern as abnormal. A judge turns their flags into verdicts (confirmed or inconclusive), and root-cause analysis explains the confirmed ones. Operators then see a short list of alerts they can trust, not a flood of them.

The trailer MUST look like the real application. Every screen of Sentinel that appears in it is a faithful, animated recreation of a real page, with the same layout, type, colours, spacing, components and wording. It must not be a generic "dashboard-looking" mock-up. A viewer who has used Sentinel should recognise each page instantly.
</task>

<study_the_app_first>
Do this before you write any animation code. It is not optional.

1. Read `apps/design.md` (the design system rules), `apps/src/app/Index.css` (the exact tokens, light and dark), `apps/src/app/AppRoutes.tsx` (the pages and the sidebar), and the components of every page you will show: `apps/src/features/**` and `apps/src/shared/ui/**`.
2. Run the real app. Follow the root `README.md` ("Local Deployment"): `docker compose up -d --build`, then open http://localhost:8000. If the user's own stack is already running, do not stop it. Use the running one, or start an isolated copy with shifted ports. Sign in with the bootstrap admin from `docker-compose.yml` (`BOOTSTRAP_ADMIN_USER` / `BOOTSTRAP_ADMIN_PASSWORD`). Do not repeat those values in chat or in the trailer.
3. Use the app like an operator. Don't just take snapshots of it:
   - On Operations overview, use Simulate incident (demo mode). Pick a host, choose the "Batch load" scenario and press Inject. Watch the injection go from Pending to Delivered and its verdict arrive.
   - Follow that incident through Judge → Incidents → the incident → Verdict, read its root-cause analysis, and press Acknowledge. Open its Before and after page.
   - Open Machine metrics for the same host (observed series, forecast median, 10th–90th percentile band, "Now" line), plus Detection thresholds, Model health, Audit log and the notification bell.
   - Switch the theme to dark once and look at the same pages.
4. Capture reference screenshots at 1920×1080 of every page and state you will recreate, in light mode and in dark mode where a scene uses dark mode. Save them to `docs/promo/reference/` with descriptive names (`overview-light.png`, `verdict-confirmed-light.png`…). These screenshots fix the layout, components and UI wording. The data shown on those pages comes from <mock_story>, not from what the local replay happened to show.
5. Only then start building. Keep the screenshots open while you work and compare against them constantly.
</study_the_app_first>

<output_format>
- Write ONE self-contained HTML file, `docs/promo/sentinel-trailer.html` (inline HTML, CSS and JS).
- Allowed externals: Google Fonts (Source Sans 3) and the Tailwind v4 browser build (`https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4.1.13`), so you can paste the components' class strings verbatim. Put the `@theme` block from `apps/src/app/Index.css` in a `<style type="text/tailwindcss">` so `bg-panel`, `text-ink-muted`, `stroke-chart-line` and the rest resolve exactly as they do in the app. Icons: inline the lucide SVG paths the app uses (stroke 1.5).
- Use a fixed 1920×1080 stage, scaled to fit the window (letterboxed), with no scrolling.
- Drive it from a single master clock: expose `window.render(t)` (t in seconds), which draws the exact frame for time t and is called from requestAnimationFrame. Every animation MUST be a pure function of t, so the trailer can be rendered frame by frame.
- It autoplays and loops. Spacebar = play/pause, left/right arrows = previous/next scene.
</output_format>

<visual_system>
- The trailer wears Sentinel's own brand, a UBS-style document look: white page, black type, thin grey rules, pebble-grey panels, UBS red in small doses. Take every colour from the `Index.css` tokens. Do not use other hues.
- Two worlds:
  - LIGHT: `canvas` #ffffff, with `panel` #e9eae3 blocks and `rule` hairlines.
  - DARK: the app's dark `canvas` #141414, with a faint 8 px grid of `rule` lines and animated film grain (an SVG feTurbulence overlay at about 6% opacity).
  - No blue clouds, gradients or glows.
- Type: Source Sans 3 only. Headlines 700, tight leading. Big numbers 300 weight, tabular-nums (the app's StatBlock style, scaled up). Labels follow the app's `.eyebrow` style: sentence case, never uppercase.
- The hero element is "the red line": the app's observed chart series (`chart-line` #e60000, 1.5 px, scaled up to about 4 px when it fills the stage). It recurs through every scene. Anomalies are a `chart-anomaly-region` band with a `chart-highlight` point and a `red-ink` time label. The forecast is a dashed `ink-muted` median from a "Now" rule, inside a `chart-band` interval. Thresholds are a dotted `warning` line labelled with the limit. Follow `apps/design.md` → Charts exactly.
- App UI inside the trailer follows `apps/design.md` without exception:
  - Square panels, `rounded-sm` (2px) controls only, no shadows.
  - Red only as accent bars (StatBlock, active nav item), the focus ring, chart lines and chart highlights.
  - Buttons are never red. The primary button is `ink`.
  - Status is shown with StatusBadge (an 8 px square marker plus a word).
- Brand lockup: copy it from `apps/src/features/shell/components/Sidebar.tsx` or `AppLoading.tsx` ("Sentinel" wordmark). Do not use the UBS logo or the word "UBS" anywhere.
</visual_system>

<mock_story>
The data in the trailer is mocked. It should look like a real, high-stakes night in production, so the viewer feels the danger and then sees Sentinel defuse it. Use one consistent story everywhere. You may tune the numbers, but keep them internally consistent:
- Time: 02:14 on a weeknight. Fleet: 248 monitored hosts.
- The host: `core-db-07`, a core database. Its memory utilization climbs from a flat ~62 % baseline: 78 % … 86 % … 91 %. Swap out spikes and load average doubles.
- The three models flag it in a clear order:
  - 01:58, forecasting (Chronos-2) warns first. The median crosses the 95 % threshold in about 45 minutes, with the 10th–90th band entirely above the line.
  - 02:10, prediction (mixture of experts) names the cause. The swap and load experts fire, while cpu and iowait stay quiet ("Experts that fired: swap, load").
  - 02:14, detection (TranAD) confirms it is happening now, with a detection score well over the breach line.
- The incident's Sources read "Detection, Prediction, Forecasting". The judge's verdict is Confirmed, severity Critical.
- Root-cause analysis summary (sample, tighten it as you like): "Memory on core-db-07 has climbed for 40 minutes since the 01:30 batch-settlement job started. Swap out rose 6× and load average doubled. The job's worker pool is not releasing memory."
  - Suggested action: "Restart the batch-settlement workers on core-db-07 and cap the pool at 8."
- Contrast for the hook: the same night produces dozens of raw alerts across other hosts (cpu blips, a backup window, a noisy disk). The judge leaves those as Inconclusive. Only one incident is Confirmed.
- Payoff: Acknowledge, then Owner fills in "On-call: Priya N.". On the overview, the incident is resolved and the memory line drops back to ~62 % well before the forecast breach time.
- Other hosts get realistic names in the same style (`web-edge-03`, `batch-11`, `mq-broker-02`, `auth-api-05`…).
- Never show the "Simulated" badge or the demo-mode panel. In the trailer this incident is real.
</mock_story>

<scenes>
Every value comes from <mock_story>. From S2 on, never put a model's name (TranAD, mixture of experts, Chronos-2) on screen. Say what it does instead.

S1 0.0–3.2 HOOK (dark): Start calm. A line-drawn bedroom: someone asleep in bed under a blanket, z's drifting up, and an alarm clock on the bedside table reading 02:14. At 1.1 s the alarm rings: the clock shakes, red ring marks pulse either side, a faint red flash fills the frame, and the sleeper jolts awake with eyes open. From 1.3 s, about 60 monitoring notifications ("CPU above 90 %", "Swap out rising", "Load average high"…, each with a host name from the story) flood the entire frame, faster and faster, burying the bedroom. An "Alerts tonight" counter races to 1,284. At 2.55 s they all collapse inward and fold into a single red line drawn across the stage.

BRIDGE 3.2–6.6 OLD WAY → NEW WAY → THE PAYOFF (dark): The hook that says plainly what Sentinel is for.
- Two columns, upper half. Left: "The old way" label, "Reactive" (150 px, 700), "Woken up after it breaks." (40 px, muted).
- At ~1 s a 10 px red line strikes through "Reactive" and the column dims.
- A red arrow draws across the gap, then the right column reveals: "The new way", "Proactive", "Warned before it breaks.", with a red accent bar beside it.
- At ~1.9 s, centred below both columns, a short red rule draws, then "Save engineers time and energy." (76 px, 700) and "Be proactive: catch failures before they wake anyone up." (40 px, muted) reveal word by word. They hold to the cut.

S2 6.6–13.4 PIPELINE COUNTER (light):
- Left: the Machine metrics chart for core-db-07 (memory utilization), recreated from `MetricsChart.tsx`, with the red line live-drawing as it climbs.
- Right: a big counter "01" (180 px, weight 300) with a small "/05" and a label below.
- Every ~1.3 s the counter rolls up (masked vertical slide, digits staggered 40 ms) and the chart gains that stage's layer:
  - 01 Ingest, "Real-time telemetry, every interval": readings snap onto the interval grid.
  - 02 Detect, "Spots what looks abnormal": an anomaly region appears.
  - 03 Predict, "Names what is failing": four small expert markers (cpu, iowait, load, swap) appear under the chart, styled as StatusBadges. Swap and load switch to critical.
  - 04 Forecast, "Sees the next 12 hours": the "Now" line, dashed median and 10th–90th percentile band unfold to the right.
  - 05 Judge, "Confirms only what is real": a StatusBadge with the critical tone.
  - Order the counter by data flow (ingest → detect → predict → forecast → judge). The flag times in <mock_story> still tell the night's story: forecasting warns first and detection confirms last.

S3 13.4–15.0 TITLE (light): Everything blurs out (gaussian 0→40 px). "Fewer alerts." (140 px, 700) and "Focus on what matters." (80 px, 400) reveal with a masked upward slide. A 3 px UBS-red accent bar draws left to right under line 2.

S4+S5 15.0–41.2 DEMO (the real app, light), one continuous 26.2 s scene (the walkthrough after the bell plays about 7 % faster than the timeline below):
- Layout: the app sits in a window on the left (1380 px wide, 1 px rule edge, pebble-grey surround). A caption column on the right (canvas, left rule) explains each step. It shows the label "How Sentinel works", a step counter ("01 / 07") that rolls, and a 4 px red bar beside the caption. Each caption has a 52 px 700 title and a 30 px muted body, revealed word by word, and the previous one exits upward:
  1. Notifications: "Only flags that open or escalate an incident notify anyone. Repeats only count."
  2. Operations overview: "The whole fleet at a glance, live and in real time. Here core-db-07 is climbing towards its memory limit."
  3. Judge: "The judge sits between the models and the people. It weighs every flag, leaves noise inconclusive and confirms only what is real."
  4. Root-cause analysis: "Every confirmed incident gets an explanation: what happened, the evidence behind each sentence and a suggested action."
  5. Three models, one incident: "Forecasting warned first. Prediction named the failing resources. Detection confirmed it is happening now."
  6. Ownership: "One click on Acknowledge and the on-call engineer owns it, so the whole team can see who is on it."
  7. Forecast: "Forecasting looks 12 hours ahead. The fix lands before the predicted breach."
- Show the full app shell exactly as screenshotted: Topbar with breadcrumb and notification bell, Sidebar with the Monitoring and Administration sections and the red active-item bar, and the PageHeader. Each page is a recreation of its reference screenshot, matched pixel for pixel at 1:1 before any camera move.
- New rows never pop in. They slide in from the right with a fade (about 180 px over 0.5 s): the core-db-07 alert, the core-db-07 incident row and each flag in the timeline.
- Use slow virtual camera moves inside the window (zoom about 0.74→0.96 of full size, 1.25 on the chart, gentle pans onto the part that changes) and a blur pulse on each page change. Timeline:
  - 0–2 s: a tight shot of the bell. The count ticks to 1 and the dropdown opens with the app's real notification for a confirmed critical incident on core-db-07, stamped 02:14. A cursor clicks it.
  - 2–8.5 s: Operations overview. StatBlocks: 248 monitored hosts, healthy hosts dropping by one, open incidents 0 → 1. core-db-07 climbs to the top of "Hosts under most pressure" with its memory figure in critical. Fleet health moves it to "Needs attention", then the page scrolls to the pressure table.
  - 8.5–11.5 s: Judge → Incidents. Several Inconclusive rows sit quietly, then the core-db-07 row appears as Critical / Confirmed, and the cursor opens it.
  - 11.5–24 s: the Incident page (`IncidentPage.tsx`). In the real app a confirmed verdict opens as its incident, so there is no separate verdict page.
    - "Flagged by" reads "Detection, Prediction, Forecasting".
    - First the Root cause panel at the top: "Investigating the root cause…", then the story's summary types in with "Suggested action: …".
    - Then scroll down: the "Flags in this incident" timeline fills one row at a time (forecasting 01:58, prediction 02:10 for swap and load, detection 02:14).
    - Scroll back up to Ownership.
    - The cursor clicks Acknowledge and the ownership line fills in.
  - 24–28 s: Machine metrics for core-db-07, memory only. The forecast crosses the 95 % breach line, then the red line bends back down to baseline. Resolution happens before the breach.

S6 41.2–45.7 THREE MODELS (light):
- Left side: a small label "Three models, one verdict", a big model name, a grey subtitle and a tiny service label.
- The visual on the right morphs between models every 1.5 s with a blur-scale pulse. The order tells the story of the night:
  - "Forecasting" (Sees the next 12 hours, before a limit is crossed): the dashed median and band rising through the threshold, with "Breach in ~45 min".
  - "Prediction" (Names which resource is failing): the four expert badges cpu, iowait, load, swap, with swap and load lighting critical.
  - "Detection" (Confirms it is happening now): the anomaly region and highlight point on the red line.
- Check the subtitles against `services/forecasting/README.md`, `services/prediction/app.py` with `ml/pyod/moe.py`, and `services/detection/README.md`.

S7 45.7–49.7 EVERY INTERVAL (dark): "Every interval, in real time" big at bottom centre. A miniature of the Overview page sits centred, rendered in the app's real dark theme. The pipeline stages fade in around it as a scattered constellation: Incoming, Cleaning, Detection, Prediction, Forecasting, Judge, Root cause, Thresholds, Model health, Feedback, Notifications, Audit log. Waves light them up in UBS red in pipeline order, then a red line traces through them.

S8 49.7–56.0 CAROUSEL (light):
- A 3D perspective carousel (CSS perspective 1600 px) of real Sentinel pages slides right to left, one per ~0.9 s: Operations overview, Machine metrics, Incidents, Root cause (the incident page, so it doesn't read as a second "Incidents"), Detection thresholds (threshold history), Model health (the prediction experts' precision and recall table), Audit log.
- The front card is sharp and faces the camera. Side cards are rotated ±25° and blurred (6 px).
- Under the front card sit the page title (48 px Source Sans 700) and a one-line muted description of what the page is for (30 px). They swap together with a masked vertical roll.

S9 56.0–60.0 END CARD (dark): A blur transition to dark. The Sentinel lockup pops in with a spring, then "Sentinel" (130 px), "Predictive reliability for every host", a 3 px red accent bar, and small text "Built by Team Sentinel" (no university or course name). Hold, then everything fades to 60% opacity before looping.
</scenes>

<soundtrack>
An original track synthesised in code, so there are no samples and nothing to license: `docs/promo/src/music.py`. Run it with `uv run --with numpy --with scipy python docs/promo/src/music.py out.wav`, then mux it under the rendered video. Every accent sits on the trailer's timeline:
- 0–1.1 s: a sleepy pad and clock ticks.
- 1.1 s: the alarm rings.
- Under the alert flood: a riser, with one tick per alert card.
- 3.2 s: a hit as the alerts fold into the red line.
- Bridge: accents on the strike-through, the arrow and "Proactive", and a hit under "Save engineers time and energy."
- From 6.6 s: a 120 BPM Am–F–C–G groove.
  - Rising blips on the five counter steps.
  - A breath for the title.
  - A lighter mix under the demo captions.
  - Hits and crashes on scene changes.
  - Stripped back for "Every interval".
- 56 s: a final hit, then the held chord fades out by 60 s.
</soundtrack>

<motion_rules>
- Easing: cubic-bezier(0.22, 1, 0.36, 1) for entrances. Exits run ~30% faster than entrances.
- Scene transitions: NEVER a hard cut. The outgoing scene blurs to 40 px and fades over 0.25 s while the incoming one sharpens from 20 px.
- Text reveals: masked vertical slide (overflow hidden, translateY 100% → 0), staggered per word.
- Panel and page entrances: scale 0.97 → 1 with a slight spring overshoot (~2%) and blur 10 px → 0.
- Charts draw on with a stroke-dashoffset sweep, left to right.
- Keep the rhythm snappy: something visibly changes at least every 1.5 s.
- The app itself has no UI animation (see design.md). The motion belongs to the camera and the trailer layer. Inside a recreated page, only data changes (rows appearing, numbers rolling, text typing in, a cursor clicking).
</motion_rules>

<constraints>
- Draw all UI with HTML, CSS (Tailwind classes copied from the components) and inline SVG. Do NOT place the reference screenshots in the trailer as images. They are for matching only.
- Use the app's real wording: page titles, labels, button text, empty states and status words, exactly as they appear in the code and on screen. Sentence case, no exclamation marks, no emoji.
- The data is mocked (see <mock_story>), but the product is not. Do not invent features, pages or UI that Sentinel does not have. No accuracy percentages, customer names or prices.
- Never animate scale on body text inside recreated pages unless the whole page scales with the camera. Keep it crisp and readable.
- Respect prefers-reduced-motion by replacing blur, springs and the S1 collapse with simple fades.
- Don't push anything or open a PR. Leave the files for the user to review.
</constraints>

<acceptance_criteria>
- `docs/promo/reference/` holds screenshots you actually captured from the running app, covering every page in the demo, S7 and S8.
- Fidelity check: for each recreated page, render `window.render(t)` at a moment where that page is at 1:1 with no camera move. Screenshot it and put it side by side with its reference screenshot, saved as `docs/promo/reference/compare-<page>.png`. Fix any difference in layout, spacing, type, colour or wording until they match. Do not report done before this passes.
- Total duration is 60 s exactly, with the scenes in the order above (S4 and S5 merged into one demo scene) and a seamless loop.
- `window.render(t)` produces the same frame for the same t: deterministic, with no Math.random at render time. Use a seeded generator for grain and scatter.
- It runs at 60 fps in a recent Chrome with no console errors.
</acceptance_criteria>
