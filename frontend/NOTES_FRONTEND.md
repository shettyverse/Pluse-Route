# NOTES_FRONTEND.md — Assumptions, Design Decisions & Self-Assessment

## 1. Design Decisions & Assumptions

1. **Virtual Time Synchronization**:
   - In **Live Mode**, `vt = (Date.now()/1000 + offset) - DISPLAY_DELAY`, where `DISPLAY_DELAY` defaults to 1.5 seconds. Because CSV files are flushed at discrete intervals and independent rates by the sender, receiver, and controller, this buffer delay ensures out-of-order CSV append events are ordered chronologically without UI jitter.
   - In **Replay Mode**, seeking resets state to $t_0$ and fast-forwards through the pure reducer `applyEvent` without spawning canvas particles, ensuring instant seeking and consistent state.

2. **Zero Dependencies & Offline Capability**:
   - Built strictly with vanilla HTML5, CSS3, ES modules, SVG, and HTML5 Canvas.
   - All server operations use the Python 3 standard library (`http.server.ThreadingHTTPServer`, `urllib.parse`, `json`, `csv`, `threading`).
   - Runs fully isolated in an air-gapped VM without internet or CDN access.

3. **Performance Optimization (60 FPS Target)**:
   - Moving packet particles are pooled and capped at 200 elements, dropping oldest elements if traffic surges.
   - Canvas elements (`particleCanvas`, `lossChartCanvas`, `matrixCanvas`) are sized dynamically using `devicePixelRatio` to prevent blurriness on Retina displays.
   - The event feed caps DOM elements at 300 rows and defaults to filtering high-frequency noise events (`LOSS_REPORT_*`, `BAD_WINDOW`).

4. **Directory Traversal Protection**:
   - `GET /runs/<id>/<file>` enforces strict path verification ensuring all requested files remain within the experiment results directory.

5. **Recovery Milestone Evaluation**:
   - `tClean` is determined as the start of the first report window with `ws >= tComplete` having `loss_pct <= CLEAN_LOSS_PCT` followed by another consecutive clean window, matching `analyze.py`.

---

## 2. Known Limitations

1. **Browser Performance on Legacy Machines**:
   - Although capped at 200 particles, rendering large amounts of canvas elements alongside 4000-cell matrices requires a modern browser engine with hardware acceleration.
2. **Replay Time Span for Interrupted Runs**:
   - If a run was terminated abruptly without a `DONE` event, the replay scrubber span is derived from the timestamps of the last available packet or event.

---

## 3. Section 10 Checklist & Self-Assessment

- [x] `python3 server.py` starts with stdlib only and prints the URL; `/api/runs`, `/api/config`, `/api/events`, `/api/stream`, `/api/compare` all respond correctly.
- [x] With `demo_writer.py` running live, the dashboard shows packets flowing h1→h2 with no loss, then at ~10 s the red fault, lost-packet bursts, violet NACK particles going back, amber retransmissions, controller gauge updates with bad window pips, reroute shockwave, alternate path drawing on, and the stopwatch freezing at recovery time.
- [x] Milestone chips fill in order with correct deltas; recovery time matches `metrics.json → recovery_time_s`.
- [x] Loss chart, packet matrix, and event feed stay synchronized with the topology via virtual time `vt`.
- [x] REPLAY: Pick a finished run, play at 1x/2x/5x/10x, pause, scrub back and forth with state consistency.
- [x] Results panel slides in when `metrics.json` is ready; PNG plot shows with lightbox zoom; null metrics render as "—".
- [x] Modes `none`, `no_reroute`, `no_retx` render cleanly without breaking.
- [x] Automatic reconnect on server disconnect; duplicate events prevented via `after=<id>`.
- [x] Smooth 60 fps rendering during 100 pps stream; `prefers-reduced-motion` supported.
- [x] Zero external network requests (localhost only).
- [x] `README_DASHBOARD.md` and `NOTES_FRONTEND.md` present.
