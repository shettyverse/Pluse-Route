# FRONTEND SPEC — Live SDN / UDP Loss-Recovery Dashboard

> **HOW TO USE THIS FILE (for the human)**
> 1. Open a fresh Gemini chat. Upload this file (optionally also `UDP_SDN_Project_Master_Spec.md` for extra context; this file is self-contained).
> 2. Send this one line: **"Execute this spec."**
> 3. Gemini outputs every file under its exact file name. If it runs out of room it will stop at a file boundary; reply **"continue"** and it resumes with the next file.
> 4. Save the files into `project/dashboard/` (next to your `results/` folder), then follow Section 9 to test it **without Mininet first** using the demo writer.

---

## 0. INSTRUCTIONS TO THE AI (read first, obey strictly)

You are a senior front-end + Python engineer. The backend of this project is finished and produces log files. Your job is a **live, animated dashboard** that visualises one experiment run while it is happening (and can replay finished runs).

Rules:
1. Do **not** modify or re-implement the backend (`controller.py`, `sender.py`, `receiver.py`, `run_experiment.py`, `analyze.py`, `config.py`, ...). The dashboard only **reads** the files in `results/<run_dir>/` (Section 2).
2. Output **complete, runnable files**, no placeholders, no "rest stays the same". Each file under a heading with its exact path, in a single code block.
3. **No build step, no npm, no CDN, no web fonts.** The VM may be offline. Frontend = plain HTML + CSS + vanilla JavaScript (ES modules allowed, served by the Python server). Charts and animation are hand-drawn with `<svg>` and `<canvas>`. Server = Python 3 **standard library only**.
4. Follow the file names, API routes, JSON shapes, colours and node coordinates in this spec exactly, so that the parts fit together.
5. Where the spec leaves a detail open, pick the simplest reasonable default and record it in `NOTES_FRONTEND.md`. Do not ask questions unless completely blocked.
6. Add short comments. Keep functions small. Never block the animation loop; target 60 fps with up to ~150 moving packets.
7. After the code give: (a) exact commands to run, (b) the Section 10 checklist with your self-assessment, (c) known limitations.

Priority labels: **MUST** = required, **SHOULD** = do if it does not risk the MUSTs, **COULD** = bonus, last.

---

## 1. What the dashboard must show

The experiment: host `h1` streams numbered UDP packets to `h2` over the primary path `s1–s2–s4`. At ~10 s a 20 % packet-loss fault is injected on the primary link. The receiver detects gaps, sends NACKs, the sender retransmits, and the receiver reports its loss rate to the SDN controller every 0.5 s. After 2 consecutive bad windows (> 10 % loss) the controller reroutes via `s1–s3–s4`, and loss disappears.

The dashboard tells exactly this story, live, in one screen:

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ HEADER: title · [LIVE | REPLAY] · run picker · ▶/⏸ · speed · scrubber · status │
├──────────────────────────────────────────────────────┬───────────────────────┤
│                                                      │  KPI cards            │
│   TOPOLOGY CARD (animated diamond, packets, banner)  │  (sent, delivered,    │
│                                                      │   retx, NACKs, loss,  │
│                                                      │   path, stopwatch)    │
├──────────────────────────────────────────────────────┴───────────────────────┤
│ MILESTONE BAR: Fault → First gap → Reroute triggered → Reroute done → Clean   │
├───────────────────────────────┬───────────────────────┬──────────────────────┤
│ LIVE LOSS CHART (per window)  │ PACKET MATRIX (4000)  │ EVENT FEED           │
├───────────────────────────────┴───────────────────────┴──────────────────────┤
│ RESULTS PANEL (slides in when the run finishes) · [Compare runs] tab (SHOULD) │
└──────────────────────────────────────────────────────────────────────────────┘
```

Layout is a CSS grid, dark theme, designed for 1280×720 up to 1920×1080. It must not scroll horizontally; the page may scroll vertically on small screens.

---

## 2. Backend facts you can rely on (condensed from the master spec)

All timestamps are `time.time()` epoch floats from one machine. A run folder is `results/run_<YYYYmmdd_HHMMSS>_loss<L>_<mode>_t<trial>/` (name sorts chronologically). Files appear **progressively** while the run is live; some do not exist yet or at all.

| File | Columns / content |
|---|---|
| `run_meta.json` | `run_id, mode, fault_loss_pct, retx_enabled, reroute_enabled, total_packets, rate_pps, window_sec` |
| `sender_packets.csv` | `time,seq,pkt_type` — `pkt_type` is `1` (DATA) or `2` (RETX); one row per packet sent |
| `receiver_packets.csv` | `recv_time,seq,pkt_type,send_time` — one row per DATA/RETX received (`1`/`2`) |
| `loss_reports.csv` | `window_start,window_end,expected,received,loss_pct,seq_high` — one row per 0.5 s window |
| `sender_events.csv` | `time,event,detail` — events: `START, FIN_SENT, DONE` |
| `receiver_events.csv` | `time,event,detail` — events: `START, FIRST_PACKET, GAP_DETECTED (detail "start-end"), NACK_SENT (detail = count), LOSS_REPORT_SENT, FIN_RECEIVED, CTRL_SOCKET_UNAVAILABLE, DONE` |
| `controller_log.csv` | `time,event,detail` — events: `CONTROLLER_START, SWITCH_CONNECTED (dpid), READY, LOSS_REPORT_RX (detail = loss_pct), BAD_WINDOW (detail = consecutive count), REROUTE_TRIGGERED, REROUTE_COMPLETE, REROUTE_SKIPPED`, optionally `PORT_STATS` |
| `fault_log.csv` | `time,event,detail` — events: `FAULT_ON (detail loss %), FAULT_OFF` |
| `sender_summary.json` | `packets_sent, retransmissions, nacks_received, start_time, end_time, retx_enabled` |
| `receiver_summary.json` | `total_expected, unique_received, first_pass_received, retx_received, duplicates, never_delivered, first_pass_loss_pct, effective_loss_pct, start_time, end_time, retx_enabled` |
| `metrics.json` (written last by `analyze.py`) | `run_id, mode, fault_loss_pct, t_fault, t_first_gap, t_reroute_triggered, t_reroute_complete, t_clean, detection_latency_s, reroute_decision_latency_s, reroute_apply_latency_s, recovery_time_s, loss_pre_fault_pct, loss_before_recovery_pct, loss_after_recovery_pct, effective_loss_pct, first_pass_loss_pct, retransmissions, duplicates, mean_latency_ms, p95_latency_ms` (any may be `null`) |
| `loss_over_time.png`, `loss_timeline.csv` | written by `analyze.py` |
| `results/comparison.csv` | written by `analyze.py --compare results/` |

Modes: `full` (retx + reroute), `no_reroute` (retx only), `no_retx` (reroute only), `none` (neither). In modes without reroute the milestone/banner simply stays at "fault" — handle `null`s everywhere.

Constants come from `config.py` (`LOSS_THRESHOLD_PCT=10`, `CLEAN_LOSS_PCT=1`, `BAD_WINDOWS_REQUIRED=2`, `REPORT_WINDOW_SEC=0.5`, `SEND_RATE_PPS=100`, `TOTAL_PACKETS=4000`, `FAULT_START_SEC=10`, ...). **Never hard-code them in the frontend**; the server exposes them (Section 4).

Topology facts for the animation: loss is injected on the **s1 egress towards s2** (link `s1–s2`), data direction only. Before `REROUTE_COMPLETE` data takes `h1→s1→s2→s4→h2`; after it, `h1→s1→s3→s4→h2`. Reverse traffic (NACK/ACK) follows the mirrored path.

---

## 3. Deliverables (output in this order)

```
dashboard/
  server.py              Python stdlib HTTP + SSE server, tails the log files
  demo_writer.py         writes a fake but contract-correct run (live or instant) for testing
  static/
    index.html           page skeleton, loads the modules below
    style.css            theme, grid, animations (CSS keyframes)
    main.js              bootstrap: modes, clock, data source, wiring
    state.js             pure reducer: events -> derived state (no DOM)
    topology.js          SVG diamond + canvas particle layer
    chart.js             live loss chart (canvas)
    matrix.js            4000-cell packet matrix (canvas)
    feed.js              milestone bar + event feed
    results.js           results panel, count-up animations, compare tab
  README_DASHBOARD.md    how to run (dev/demo/real), URL parameters
  NOTES_FRONTEND.md      assumptions, deviations, limitations
```

---

## 4. `server.py` — contract

CLI: `python3 server.py [--results ../results] [--port 8080] [--host 0.0.0.0] [--allow-run]`. Python 3 stdlib only (`http.server.ThreadingHTTPServer`, `threading`, `json`, `csv`, `queue`/`time`). No root needed (reads only), except when `--allow-run` is used (COULD, Section 8).

### 4.1 Tailing
Per run, per file keep a **byte offset**; every **100 ms** read only newly appended **complete lines** (ends with `\n`), skip the header line, tolerate missing files, files that appear later, and a half-written last line. Never crash on malformed rows (skip them). A finished run is parsed once and cached. Newest run = last folder name in sorted order matching `run_*`.

### 4.2 Normalised event schema
The server converts every row into one event with a per-run increasing id `i` (order of ingestion). Short keys keep the payload small:

```json
{"i":0,  "t":1700000000.10, "k":"pkt_sent", "seq":12, "pt":"DATA"}
{"i":1,  "t":1700000000.11, "k":"pkt_recv", "seq":12, "pt":"DATA", "ts":1700000000.10}
{"i":2,  "t":1700000000.62, "k":"loss",     "ws":1700000000.12, "we":1700000000.62, "exp":50, "rcv":38, "pct":24.0, "hi":1234}
{"i":3,  "t":1700000010.01, "k":"ev",       "src":"fault", "name":"FAULT_ON", "detail":"20"}
```
- `pt` is `"DATA"` or `"RETX"` (mapped from 1/2). For `pkt_recv`, `t = recv_time`, `ts = send_time`.
- `k:"loss"` uses `t = window_end`.
- `k:"ev"` covers all `*_events.csv`, `controller_log.csv`, `fault_log.csv`; `src` ∈ `sender | receiver | controller | fault`. `PORT_STATS` rows are ignored unless trivial to include.
- Within each batch, events are sorted by `t`.

### 4.3 Routes
| Route | Response |
|---|---|
| `GET /` and `/static/...` | files from `static/` (correct MIME types, no caching during dev) |
| `GET /api/config` | JSON of the constants listed in Section 2 (import `../config.py` via `sys.path`; fall back to the defaults above if import fails) |
| `GET /api/runs` | `[{"id","mtime","meta":{run_meta or null},"status":"running"\|"finished","has_metrics":bool}]`, newest first. `finished` = `metrics.json` exists **or** both `sender_events` and `receiver_events` contain `DONE` |
| `GET /api/events?run=<id>&after=<i>` | `{"events":[...],"next":<int>,"finished":bool}` — all events with id > `after` (used for replay; `after=-1` = everything) |
| `GET /api/stream?run=<id\|latest>&after=-1` | **Server-Sent Events**. Event `meta` (run_meta + id), event `batch` = `{"events":[...],"next":N,"server_time":<epoch>,"finished":bool}` roughly every 100 ms when there is news (chunk backlog into ≤ 2000 events per batch), event `metrics` = the parsed `metrics.json` once it appears, event `ping` every 15 s. With `run=latest`, if a **newer run folder appears**, send event `newrun` `{"id":...}` and close |
| `GET /api/compare` | rows of `results/comparison.csv` as JSON; if missing, aggregate every `metrics.json` (mean recovery time etc. per loss level and mode) |
| `GET /runs/<id>/<file>` | static serving of files inside a run folder (PNG/JSON/CSV) with **path-traversal protection** |

Handle client disconnects silently (`BrokenPipeError`, `ConnectionResetError`). Print one line at start with the URL.

---

## 5. Frontend architecture

### 5.1 Data source and virtual clock (important — read carefully)
Events come from two sources behind one interface: **LIVE** (`EventSource('/api/stream?run=latest')`, auto-reconnect with backoff, follows `newrun`) and **REPLAY** (`fetch('/api/events?run=ID&after=-1')`, then play locally).

All animation is driven by a **virtual time `vt`**, not by arrival time:
- **LIVE:** `vt = (Date.now()/1000 + offset) − DISPLAY_DELAY`, where `offset = server_time − Date.now()/1000` (refresh on each batch) and `DISPLAY_DELAY` defaults to **1.5 s** (adjustable by a header slider 0.5–4 s, and `?delay=` URL parameter). The delay exists because the backend flushes CSVs with a small lag and different files arrive at different times; the buffer re-orders them. Events are inserted into a time-sorted buffer and **applied when `t ≤ vt`**. Events that arrive late (`t` already behind `vt`) are applied immediately.
- **REPLAY:** `vt` advances by `Δwall × speed` from the first event time; speeds 0.5×, 1×, 2×, 5×, 10×; play/pause; draggable **scrubber** over the run's time span. Seeking resets the state and **fast-forwards** by applying all events ≤ target `vt` through the reducer **without spawning particles or CSS animations**, then resumes normally.
- The header shows `t = +12.34 s` (vt minus sender `START`) in both modes.

### 5.2 State (`state.js`) — a pure reducer
`applyEvent(state, ev)` mutates/returns derived state with no DOM access, so it can be re-run for seeking. State includes at least:
- `t0` (sender `START`), `config`, `meta`.
- Counters: `sentData, sentRetx, recvUniqueFirstPass, recvRetx, nacks (sum of NACK_SENT detail), nackEvents, gaps`.
- `seqState[0..total-1]` (Uint8Array): `0 unsent, 1 sent, 2 delivered-first-pass, 3 lost (no DATA arrival within 0.5 s of send), 4 recovered-by-retx`.
- `windows[]` (loss reports), `curLossPct`, `curBadCount` (from controller `BAD_WINDOW` / reset by a good `LOSS_REPORT_RX`).
- Milestones: `tFault, tFirstGap (first GAP_DETECTED after tFault), tTrigger, tComplete, tClean, tDone`.
  `tClean` = `window_start` of the first window with `ws ≥ tComplete` and `pct ≤ CLEAN_LOSS_PCT` that is followed by another such window (same rule as `analyze.py`).
- `phase`: `waiting → streaming → fault → rerouting → rerouted → recovered → finished`.
- `activePath`: `"primary"` until `tComplete`, then `"alternate"`.
- `faultActive` (between `FAULT_ON` and `FAULT_OFF`/end).
- Rolling one-way latency (mean of last 100 first arrivals, ms) from `recv_time − ts`.
- `lossDecision(seq)` helper: a sent packet is **lost** if no `pkt_recv` with the same `seq` and `pt` exists with `recv_time ∈ [t_sent, t_sent + 0.5]`.

### 5.3 Colour palette (CSS variables, use exactly)
```
--bg:#0b1020  --panel:#121a33  --panel2:#18224a  --text:#e6ebff  --muted:#8a94b8
--data:#4cc9f0  --retx:#ffb703  --nack:#b388ff  --lost:#ff4d6d
--ok:#2ee59d   --ctrl:#5b8cff  --warn:#ffd166
```
System font stack only. Rounded cards (14 px), soft shadows, subtle 1 px borders. Respect `prefers-reduced-motion` (replace motion with fades; keep counters/charts working).

---

## 6. Components and animations (MUST unless noted)

### 6.1 Topology card (`topology.js`)
One coordinate system, **viewBox 1000 × 440**, `<svg>` for static parts and a `<canvas>` of identical size/aspect (scaled with `devicePixelRatio`) overlaid for particles. Node centres (use exactly):

| Node | x, y | Look |
|---|---|---|
| h1 (sender) | 70, 235 | rounded rect "h1 · 10.0.0.1 · Sender" |
| s1 | 250, 235 | switch icon, label "s1" |
| s2 (primary) | 500, 125 | label "s2" |
| s3 (alternate) | 500, 345 | label "s3" |
| s4 | 750, 235 | label "s4" |
| h2 (receiver) | 930, 235 | "h2 · 10.0.0.2 · Receiver" |
| controller | 500, 30 | "Ryu controller" with a ring gauge |

Links: `h1–s1`, `s1–s2`, `s2–s4` (primary, label "primary"), `s1–s3`, `s3–s4` (alternate, label "alternate"), `s4–h2`. Dashed **control-plane** lines: controller→s1, controller→s4 (flow-mods) and h2→controller (loss reports, curved). Show the loss-injection point as a small lightning badge on `s1–s2` near s1.

Animations:
1. **Packet flow.** Every `pkt_sent` event applied spawns a particle at h1 that travels along the **active path** (polyline h1→s1→(s2|s3)→s4→h2, ~0.7 s end to end, constant speed, slight glow). `DATA` = `--data` circle, `RETX` = `--retx` diamond slightly larger. Use an object pool; cap at 200 live particles (drop the oldest quietly).
2. **Loss.** If `lossDecision` says lost, the particle continues until ~15 % along the first link after s1, then turns `--lost`, jitters, bursts into 4–6 tiny fragments with an ✕ and fades (~0.4 s).
3. **Delivery.** Delivered particles end at h2 with a tiny green ring pulse (cheap, every ~5th packet is enough at 100 pps).
4. **Fault.** On `FAULT_ON` the `s1–s2` link flickers red, a "netem 20 % loss" badge pops in with a shake; on `FAULT_OFF` it calms.
5. **NACK.** On `NACK_SENT` a `--nack` particle (size scales with the count in `detail`) travels **h2→h1** along the reverse of the active path; on arrival h1 flashes. Retransmitted RETX particles then follow from the normal `pkt_sent` events.
6. **Loss reports.** Each `loss` window sends a small pulse along the dashed h2→controller line; the controller's **ring gauge** animates to `pct` (green ≤ threshold, red above) and shows `BAD n/N` pips (`curBadCount / BAD_WINDOWS_REQUIRED`).
7. **Reroute.** On `REROUTE_TRIGGERED`: shockwave ripple from the controller, bright pulses along the dashed lines to s1 and s4, banner "REROUTING…". On `REROUTE_COMPLETE`: primary path dims to grey dashed, alternate path **draws on** in `--ok` with flowing dashes (`stroke-dashoffset` animation), banner "REROUTED via s3", and new particles take the alternate path.
8. **Phase banner** (top-left of the card): `WAITING / STREAMING / FAULT INJECTED / REROUTING / REROUTED / RECOVERED / FINISHED` with colour + icon, changing with a short slide animation.
9. **Recovery stopwatch** (in the card, large mono digits): starts at `FAULT_ON`, ticks with `vt`, **freezes at `tClean`** with a green flash and the text "Recovered in 1.52 s". In modes without reroute it keeps running until the end and then shows "not recovered".

### 6.2 KPI cards (right column, `main.js`/`results.js` helpers)
Cards with **smooth count-up** (≈300 ms ease-out) numbers: Packets sent (DATA), Retransmissions, NACKs sent, Delivered first-pass (%), Current window loss (%), Active path (badge), Rolling latency (ms), Elapsed (+s). Current-loss card changes colour by threshold (`ok / warn / lost`). Show the run's mode and fault loss % as chips.

### 6.3 Live loss chart (`chart.js`, canvas)
- X = seconds since `t0` (fixed width = `total/rate + 5 s`), Y = window `loss_pct` (auto-scale to at least 0–30 %, grows if needed). Draw as a step line with a soft gradient area under it; new points ease in.
- Dashed horizontal lines: **threshold** (`LOSS_THRESHOLD_PCT`, red) and **clean** (`CLEAN_LOSS_PCT`, green), labelled.
- Background phase bands: `fault_unrecovered` (red tint, from `tFault` to `tComplete` or run end), `after_reroute` (green tint, after `tComplete`).
- Vertical marker lines with small labels that "pop" in when reached: Fault, First gap, Reroute triggered, Reroute complete, Clean.
- Hover tooltip: window time, expected/received, loss %. Redraw only when needed (state version changed or hover).

### 6.4 Packet matrix (`matrix.js`, canvas) — SHOULD
A grid of `total_packets` cells (e.g. 80 × 50), one cell per sequence number, painted in order as packets are sent: sent = dim `--data`, delivered = `--ok`, lost = `--lost` (blinks briefly), recovered by retx = `--retx`, unsent = `--panel2`. A cell recovering from red to amber is a satisfying visual; give it a 200 ms colour transition. Legend underneath with counts. Hover shows `seq` and status.

### 6.5 Milestone bar and event feed (`feed.js`)
- **Milestone bar:** five chips — *Fault injected → First gap detected → Reroute triggered → Reroute complete → Traffic clean*. Each is grey until reached, then fills with a check animation and shows the **delta from the previous chip** (`+0.31 s`) and the delta from the fault. The three headline latencies are labelled: *detection latency, decision latency, apply latency*, plus *recovery time* at the end.
- **Event feed:** newest on top, each row = relative time `+10.02 s`, source badge (colours: sender=`--data`, receiver=`--ok`, controller=`--ctrl`, fault=`--lost`), event name, detail. Important events (`FAULT_ON, GAP_DETECTED (first), REROUTE_*, DONE`) are highlighted and slide in. High-frequency events (`LOSS_REPORT_RX, LOSS_REPORT_SENT, NACK_SENT, BAD_WINDOW`) are hidden by default behind a "show noisy events" toggle. Keep at most 300 rows in the DOM.

### 6.6 Results panel (`results.js`)
When the run is finished (server `finished:true` and `metrics` event / `metrics.json`), slide in a panel with:
- Big cards: **Recovery time**, detection latency, decision latency, apply latency (count-up; `—` for null).
- **Before vs after recovery** animated bars: `loss_before_recovery_pct` vs `loss_after_recovery_pct`, plus effective loss vs first-pass loss.
- Retransmissions, duplicates, mean / p95 latency.
- The server-rendered image `/runs/<id>/loss_over_time.png` (hide gracefully if missing) with a click-to-zoom lightbox.
- If `metrics.json` is missing but summaries exist, compute what you can from the live state and say "analysis not available yet".

**Compare tab (SHOULD):** from `/api/compare`, draw (canvas or SVG, hand-drawn) grouped bar charts: mean recovery time per loss level; loss before vs after recovery; effective loss with vs without retransmission (grouped by mode). Animate bars growing from zero; show std-dev error bars if present; empty-state message when no data.

### 6.7 Header (`main.js`)
- **LIVE / REPLAY** toggle; run picker (from `/api/runs`, refresh every 5 s; shows id, mode, loss %, status chip); connection status dot (green connected, amber reconnecting, red offline); play/pause, speed, scrubber (replay only; in live the scrubber is hidden and a "● LIVE" pulsing badge is shown); delay slider (live only).
- URL parameters: `?run=<id>`, `?mode=live|replay`, `?speed=2`, `?delay=1.5`, `?autoplay=0`.
- When a **finished** run is selected in LIVE mode, switch to REPLAY automatically. When a **new run** starts while following latest, show a toast "New run detected" and reset everything cleanly (state, canvases, feed, results).

---

## 7. Robustness requirements (MUST)

- Works if files are missing, empty, appear late, or the run never reroutes (modes `none`, `no_reroute`, `no_retx` must render sensibly: no alternate-path animation, stopwatch ends "not recovered").
- Works if `LOSS_REPORT`s stop (receiver finished) — chart simply ends.
- Reconnects to the server automatically; no duplicated events after reconnect (use `after=<next>`).
- No uncaught exceptions on empty data; no memory growth beyond caps (particles ≤ 200, feed rows ≤ 300, canvas redraw only when necessary).
- `server.py` must not leak threads/sockets when many browser tabs open and close.
- All numbers formatted consistently: seconds 2 decimals, percentages 1 decimal, milliseconds 1 decimal.

---

## 8. `demo_writer.py` (MUST — this is how I test without Mininet) and optional run control

`python3 demo_writer.py [--results ../results] [--loss 20] [--mode full] [--speed 1] [--instant]`

Writes a **contract-correct** run folder `results/run_<YYYYmmdd_HHMMSS>_loss<L>_<mode>_t1_demo/` with every file/column/event name from Section 2. Real-time mode appends to the files progressively (flush after every write, like the real backend) using real `time.time()` stamps; `--speed N` compresses time (timestamps are scaled so the dashboard still sees plausible epoch times); `--instant` writes the whole finished run at once for REPLAY testing.

Simulation, 4000 packets at 100 pps:
- `START` at t0. Fault at t0+10 s: while the fault is active and the path is primary, each first-pass DATA packet and each RETX is dropped with probability `loss`% (not written to `receiver_packets.csv`); others arrive after 1–3 ms.
- Receiver emits `FIRST_PACKET`, `GAP_DETECTED` (first gap after fault), `NACK_SENT` every 0.05 s for gaps older than 20 ms (batched), sender answers with RETX rows ~2 ms later. `loss_reports.csv` row every 0.5 s with the contract's expected/received/loss_pct formula; matching `LOSS_REPORT_SENT` (receiver) and `LOSS_REPORT_RX` (controller) events 1 ms later.
- Controller: `CONTROLLER_START, SWITCH_CONNECTED ×4, READY` before t0; `BAD_WINDOW` counts; `REROUTE_TRIGGERED` after the 2nd consecutive bad window, `REROUTE_COMPLETE` ~15 ms later (skip both when mode has no reroute and log `REROUTE_SKIPPED`). After completion no more loss.
- `FAULT_ON` (detail = loss) and, at run end, `FAULT_OFF`; `FIN_SENT`, `FIN_RECEIVED`, `DONE` events; both summaries; `run_meta.json`.
- At the end try `python3 ../analyze.py --run <dir>`; if that fails or is absent, write an approximate `metrics.json` itself (same keys as Section 2).

**Run control (COULD):** `server.py --allow-run` adds `POST /api/start` with body `{"loss":20,"mode":"full"}` that spawns `sudo python3 ../run_experiment.py --loss L --mode M --trials 1` (subprocess, output to a log file) and a "Start experiment" panel in the header (loss slider 5–30, mode dropdown, start button, disabled while a run is active). Requires launching the server with sudo; document the risk in the README. Default is off.

---

## 9. How I will run it (include these in `README_DASHBOARD.md`)

```bash
cd project/dashboard

# A) Fake live run — no Mininet needed
python3 demo_writer.py --speed 1            # terminal 1 (40 s run)
python3 server.py --results ../results      # terminal 2
# open http://localhost:8080  (LIVE mode follows the demo as it is written)

# B) Instant finished run for replay testing
python3 demo_writer.py --instant
# open http://localhost:8080/?mode=replay

# C) Real experiment
sudo python3 ../run_experiment.py --loss 20 --mode full --trials 1   # terminal 1
python3 server.py --results ../results                                # terminal 2 (no sudo needed)
# VM + browser on host: use the VM's IP, or forward port 8080
```

---

## 10. Definition of Done

- [ ] `python3 server.py` starts with stdlib only and prints the URL; `/api/runs`, `/api/config`, `/api/events`, `/api/stream`, `/api/compare` all respond correctly.
- [ ] With `demo_writer.py` running live, the dashboard shows packets flowing h1→h2 with no loss, then at ~10 s the red fault, lost-packet bursts, violet NACK particles going back, amber retransmissions, the controller gauge and `BAD 1/2 → 2/2`, the reroute ripple, the alternate path drawing on, loss dropping to ~0, and the stopwatch freezing on the recovery time.
- [ ] Milestone chips fill in order with correct deltas; recovery time equals `metrics.json → recovery_time_s` within one report window.
- [ ] Loss chart, packet matrix and event feed stay in sync with the topology (same `vt`).
- [ ] REPLAY: pick a finished run, play at 1×/5×/10×, pause, scrub back and forth — state is always consistent (no stale particles, correct banner/path after seeking).
- [ ] Results panel appears when `metrics.json` exists; PNG shows; null metrics render as "—".
- [ ] Modes `none`, `no_reroute`, `no_retx` do not break anything.
- [ ] Browser tab reconnects after the server is restarted; no duplicate events.
- [ ] Smooth (~60 fps) on a laptop during the 100 pps stream; reduced-motion respected.
- [ ] No external network requests (check the browser Network tab: only `localhost`).
- [ ] `README_DASHBOARD.md` and `NOTES_FRONTEND.md` present.
