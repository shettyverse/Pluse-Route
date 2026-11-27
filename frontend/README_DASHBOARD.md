# Live SDN / UDP Loss-Recovery Dashboard

A zero-dependency, real-time animated web dashboard for visualizing and replaying SDN rerouting and UDP loss-recovery experiments.

---

## 1. Quick Start

### A) Test with Demo Generator (No Mininet or root required)

1. **Terminal 1** — Start the Dashboard Server:
   ```bash
   cd frontend
   python3 server.py --results ../backend/results --port 8080
   ```

2. **Terminal 2** — Run the Live Demo Generator:
   ```bash
   cd frontend
   # Live 40-second simulation:
   python3 demo_writer.py --speed 1
   ```

3. Open your browser at:
   ```
   http://localhost:8080
   ```
   The dashboard will automatically connect in **LIVE** mode and animate packets, fault injection, NACKs, and controller rerouting in real-time.

---

### B) Replay Mode (Instant Verification)

Generate a completed run instantly:
```bash
cd frontend
python3 demo_writer.py --instant
```
Open [http://localhost:8080/?mode=replay](http://localhost:8080/?mode=replay) to scrub through the timeline, change speeds (0.5x, 1x, 2x, 5x, 10x), and inspect post-recovery metrics.

---

### C) Real Mininet Experiment

1. **Terminal 1** — Run the experiment as root:
   ```bash
   cd backend
   sudo python3 run_experiment.py --loss 20 --mode full --trials 1
   ```

2. **Terminal 2** — Run the dashboard server (no root needed):
   ```bash
   cd frontend
   python3 server.py --results ../backend/results --port 8080
   ```
3. Open [http://localhost:8080](http://localhost:8080).

---

## 2. Server CLI Options

```bash
python3 server.py [OPTIONS]
```

- `--results <DIR>`: Path to experiment results directory (default: checks `../backend/results`, `../results`, `./results`).
- `--port <PORT>`: HTTP listening port (default: `8080`).
- `--host <HOST>`: Listening address (default: `0.0.0.0`).
- `--allow-run`: Enables triggering `run_experiment.py` directly from the UI via `POST /api/start` (requires running server as root if used).

---

## 3. URL Parameters

- `?mode=live|replay`: Selects initial mode (default: `live`).
- `?run=<RUN_ID>`: Directs dashboard to inspect a specific run directory.
- `?speed=<N>`: Sets replay speed multiplier (`0.5`, `1`, `2`, `5`, `10`).
- `?delay=<SECONDS>`: Adjusts live virtual clock display buffer delay (default: `1.5`).
- `?autoplay=0`: Disables autoplay upon loading in replay mode.

---

## 4. Architecture & Features

- **Backend**: Python standard library `ThreadingHTTPServer` + Server-Sent Events (SSE) streaming with 100ms non-blocking log tailing.
- **Frontend**: Vanilla JavaScript (ES modules) + SVG + Canvas 2D animations. **Zero external dependencies, no npm, no CDN, completely offline-compatible.**
- **Virtual Clock (`vt`)**: Synchronizes multi-source events smoothly while compensating for file system write jitter.
- **Components**:
  - SVG Topology with Canvas particle layer (DATA circles, RETX diamonds, NACK particles, loss disintegration ✕ bursts, and flowing alternate paths).
  - Live Window Loss Chart with threshold and milestone vertical markers.
  - 4000-cell Packet Matrix displaying delivery state per sequence number.
  - Milestone Progress Bar measuring detection, decision, and apply latencies.
  - Slide-in Results Panel with recovery time analysis, before/after loss bars, and comparative benchmarks.
