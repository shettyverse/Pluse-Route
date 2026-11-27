// main.js — Application bootstrap, virtual clock, presenter auto-pause & component wiring

import { createInitialState, applyEvent } from "./state.js";
import { TopologyRenderer } from "./topology.js";
import { LossChartRenderer } from "./chart.js";
import { PacketMatrixRenderer } from "./matrix.js";
import { FeedRenderer } from "./feed.js";
import { ResultsManager } from "./results.js";

class DashboardApp {
  constructor() {
    this.mode = "live"; // "live" | "replay"
    this.currentRunId = "latest";
    this.hasStarted = false; // Waiting for user to click Start
    this.isReplayPlaying = false; // Do not auto-play on load
    this.isLivePaused = true; // Do not auto-stream until Start clicked
    this.speed = 1.0;
    this.displayDelay = 1.5;

    // Presentation Mode: Auto-Pause on Key Milestones
    this.autoPauseEnabled = true;
    this.pausedMilestones = new Set();
    this.currentPausedReason = null;
    this.lastResumeVt = null; // Simulation VT at last user resume/unpause
    this.availableRuns = [];

    // Virtual Clock
    this.serverTimeOffset = 0;
    this.vt = 0;
    this.lastFrameTime = performance.now();
    this.replayMinTime = 0;
    this.replayMaxTime = 0;
    this.replayEventIndex = 0;

    // Loss Precomputation / Tracking
    this.replayLostSeqs = new Set();
    this.liveRecvSeqs = new Set();
    this.liveLostSeqs = new Set();

    // Event Buffers
    this.bufferedEvents = []; // time-sorted queue of pending live events
    this.allEvents = []; // complete history for seeking in replay

    // Initialize DOM references
    this._initDom();

    // Initialize Components
    this.topology = new TopologyRenderer(this.dom.topologySvg, this.dom.particleCanvas);
    this.chart = new LossChartRenderer(this.dom.lossChartCanvas, this.dom.chartTooltip);
    this.matrix = new PacketMatrixRenderer(this.dom.matrixCanvas, this.dom.matrixTooltip);
    this.feed = new FeedRenderer(this.dom.feedList, {
      mFault: { chip: this.dom.mFault, time: this.dom.mFaultTime, delta: null },
      mGap: { chip: this.dom.mGap, time: this.dom.mGapTime, delta: this.dom.mGapDelta },
      mTrigger: { chip: this.dom.mTrigger, time: this.dom.mTriggerTime, delta: this.dom.mTriggerDelta },
      mComplete: { chip: this.dom.mComplete, time: this.dom.mCompleteTime, delta: this.dom.mCompleteDelta },
      mClean: { chip: this.dom.mClean, time: this.dom.mCleanTime, delta: this.dom.mCleanDelta },
    });
    this.resultsMgr = new ResultsManager(this.dom.resultsPanel, this.dom.resultsContent, this.dom.compareModal, this.dom.compareBody);

    // Initial state
    this.config = {};
    this.meta = {};
    this.state = createInitialState(this.config, this.meta);

    // Parse URL params & setup listeners
    this._parseUrlParams();
    this._setupEventListeners();
    this._loadConfigAndRuns();

    // Start main RAF loop
    requestAnimationFrame((t) => this._loop(t));
  }

  _initDom() {
    this.dom = {
      btnModeLive: document.getElementById("btnModeLive"),
      btnModeReplay: document.getElementById("btnModeReplay"),
      runSelect: document.getElementById("runSelect"),

      // Replay controls
      btnReplayRestart: document.getElementById("btnReplayRestart"),
      btnReplayPlayPause: document.getElementById("btnReplayPlayPause"),
      timeScrubber: document.getElementById("timeScrubber"),
      scrubberTime: document.getElementById("scrubberTime"),
      speedSelect: document.getElementById("speedSelect"),
      chkAutoPause: document.getElementById("chkAutoPause"),

      // Live controls
      btnLivePlayPause: document.getElementById("btnLivePlayPause"),
      btnLiveCatchUp: document.getElementById("btnLiveCatchUp"),
      liveBadge: document.getElementById("liveBadge"),
      delaySlider: document.getElementById("delaySlider"),
      delayVal: document.getElementById("delayVal"),
      chkLiveAutoPause: document.getElementById("chkLiveAutoPause"),

      // Presentation Milestone Alert Banner
      milestoneAlert: document.getElementById("milestoneAlert"),
      milestoneAlertTitle: document.getElementById("milestoneAlertTitle"),
      milestoneAlertDetail: document.getElementById("milestoneAlertDetail"),
      btnMilestoneContinue: document.getElementById("btnMilestoneContinue"),

      replayControls: document.getElementById("replayControls"),
      liveControls: document.getElementById("liveControls"),
      virtualClock: document.getElementById("virtualClock"),
      statusDot: document.getElementById("statusDot"),
      statusText: document.getElementById("statusText"),
      btnOpenCompare: document.getElementById("btnOpenCompare"),
      btnCloseCompare: document.getElementById("btnCloseCompare"),
      compareModal: document.getElementById("compareModal"),
      compareBody: document.getElementById("compareBody"),
      btnCloseLightbox: document.getElementById("btnCloseLightbox"),
      lightboxModal: document.getElementById("lightboxModal"),

      phaseBanner: document.getElementById("phaseBanner"),
      runMetaChips: document.getElementById("runMetaChips"),
      stopwatchVal: document.getElementById("stopwatchVal"),
      topologySvg: document.getElementById("topologySvg"),
      particleCanvas: document.getElementById("particleCanvas"),

      kpiLoss: document.getElementById("kpiLoss"),
      kpiLossBar: document.getElementById("kpiLossBar"),
      kpiPath: document.getElementById("kpiPath"),
      kpiSent: document.getElementById("kpiSent"),
      kpiDelivered: document.getElementById("kpiDelivered"),
      kpiRetx: document.getElementById("kpiRetx"),
      kpiNacks: document.getElementById("kpiNacks"),
      kpiLatency: document.getElementById("kpiLatency"),

      mFault: document.getElementById("mFault"),
      mFaultTime: document.getElementById("mFaultTime"),
      mGap: document.getElementById("mGap"),
      mGapTime: document.getElementById("mGapTime"),
      mGapDelta: document.getElementById("mGapDelta"),
      mTrigger: document.getElementById("mTrigger"),
      mTriggerTime: document.getElementById("mTriggerTime"),
      mTriggerDelta: document.getElementById("mTriggerDelta"),
      mComplete: document.getElementById("mComplete"),
      mCompleteTime: document.getElementById("mCompleteTime"),
      mCompleteDelta: document.getElementById("mCompleteDelta"),
      mClean: document.getElementById("mClean"),
      mCleanTime: document.getElementById("mCleanTime"),
      mCleanDelta: document.getElementById("mCleanDelta"),

      lossChartCanvas: document.getElementById("lossChartCanvas"),
      chartTooltip: document.getElementById("chartTooltip"),
      matrixCanvas: document.getElementById("matrixCanvas"),
      matrixTooltip: document.getElementById("matrixTooltip"),
      feedList: document.getElementById("feedList"),
      chkFilterNoisy: document.getElementById("chkFilterNoisy"),

      resultsPanel: document.getElementById("resultsPanel"),
      resultsContent: document.getElementById("resultsContent"),
      btnCloseResults: document.getElementById("btnCloseResults"),
    };
  }

  _parseUrlParams() {
    const params = new URLSearchParams(window.location.search);
    if (params.has("mode")) {
      this.mode = params.get("mode") === "replay" ? "replay" : "live";
    }
    if (params.has("run")) {
      this.currentRunId = params.get("run");
    }
    if (params.has("speed")) {
      this.speed = parseFloat(params.get("speed")) || 1.0;
      if (this.dom.speedSelect) this.dom.speedSelect.value = String(this.speed);
    }
    if (params.has("delay")) {
      this.displayDelay = parseFloat(params.get("delay")) || 1.5;
      if (this.dom.delaySlider) {
        this.dom.delaySlider.value = this.displayDelay;
        this.dom.delayVal.textContent = `${this.displayDelay}s`;
      }
    }
    if (params.get("autopause") === "0") {
      this.autoPauseEnabled = false;
      if (this.dom.chkAutoPause) this.dom.chkAutoPause.checked = false;
      if (this.dom.chkLiveAutoPause) this.dom.chkLiveAutoPause.checked = false;
    }
    if (params.get("autoplay") === "1") {
      this.hasStarted = true;
      if (this.mode === "replay") this.isReplayPlaying = true;
      if (this.mode === "live") this.isLivePaused = false;
    }
    this._updateModeUi();
  }

  _setupEventListeners() {
    // Mode toggles
    this.dom.btnModeLive.addEventListener("click", () => this.setMode("live"));
    this.dom.btnModeReplay.addEventListener("click", () => this.setMode("replay"));

    // Run selector
    this.dom.runSelect.addEventListener("change", (e) => {
      this.switchRun(e.target.value);
    });

    // Replay Controls
    if (this.dom.btnReplayPlayPause) {
      this.dom.btnReplayPlayPause.addEventListener("click", () => this.toggleReplayPlayPause());
    }
    if (this.dom.btnReplayRestart) {
      this.dom.btnReplayRestart.addEventListener("click", () => this.restartReplay());
    }

    // Live Controls
    if (this.dom.btnLivePlayPause) {
      this.dom.btnLivePlayPause.addEventListener("click", () => this.toggleLivePlayPause());
    }
    if (this.dom.btnLiveCatchUp) {
      this.dom.btnLiveCatchUp.addEventListener("click", () => this.liveCatchUp());
    }

    // Auto-Pause Checkbox toggles
    if (this.dom.chkAutoPause) {
      this.dom.chkAutoPause.addEventListener("change", (e) => {
        this.autoPauseEnabled = e.target.checked;
        if (this.dom.chkLiveAutoPause) this.dom.chkLiveAutoPause.checked = this.autoPauseEnabled;
      });
    }
    if (this.dom.chkLiveAutoPause) {
      this.dom.chkLiveAutoPause.addEventListener("change", (e) => {
        this.autoPauseEnabled = e.target.checked;
        if (this.dom.chkAutoPause) this.dom.chkAutoPause.checked = this.autoPauseEnabled;
      });
    }

    // Milestone Continue button
    if (this.dom.btnMilestoneContinue) {
      this.dom.btnMilestoneContinue.addEventListener("click", () => {
        this.continueFromMilestone();
      });
    }

    // Speed picker
    this.dom.speedSelect.addEventListener("change", (e) => {
      this.speed = parseFloat(e.target.value);
    });

    // Scrubber
    this.dom.timeScrubber.addEventListener("input", (e) => {
      const pct = parseFloat(e.target.value) / 100.0;
      const targetVt = this.replayMinTime + pct * (this.replayMaxTime - this.replayMinTime);
      this.seekTo(targetVt);
    });

    // Delay slider
    this.dom.delaySlider.addEventListener("input", (e) => {
      this.displayDelay = parseFloat(e.target.value);
      this.dom.delayVal.textContent = `${this.displayDelay}s`;
    });

    // Filter noisy events
    this.dom.chkFilterNoisy.addEventListener("change", (e) => {
      this.feed.setFilterNoisy(e.target.checked);
    });

    // Modals
    this.dom.btnOpenCompare.addEventListener("click", () => this.resultsMgr.openCompareModal());
    this.dom.btnCloseCompare.addEventListener("click", () => this.dom.compareModal.classList.add("hidden"));
    this.dom.btnCloseResults.addEventListener("click", () => this.resultsMgr.closeResults());
    this.dom.btnCloseLightbox.addEventListener("click", () => this.dom.lightboxModal.classList.add("hidden"));

    // Keyboard Shortcuts for easy demonstration
    window.addEventListener("keydown", (e) => {
      if (e.target.tagName === "INPUT" || e.target.tagName === "SELECT") return;
      if (e.code === "Space") {
        e.preventDefault();
        if (this.currentPausedReason) {
          this.continueFromMilestone();
        } else if (this.mode === "live") {
          this.toggleLivePlayPause();
        } else {
          this.toggleReplayPlayPause();
        }
      } else if (e.code === "KeyR" && this.mode === "replay") {
        e.preventDefault();
        this.restartReplay();
      } else if (e.code === "KeyC" && this.mode === "live") {
        e.preventDefault();
        this.liveCatchUp();
      } else if (this.mode === "replay") {
        if (e.code === "ArrowLeft") {
          e.preventDefault();
          this.seekTo(Math.max(this.replayMinTime, this.vt - 1.0));
        } else if (e.code === "ArrowRight") {
          e.preventDefault();
          this.seekTo(Math.min(this.replayMaxTime, this.vt + 1.0));
        }
      }
    });
  }

  setMode(mode) {
    if (this.mode === mode) return;
    this.mode = mode;
    this.hasStarted = false;
    this._updateModeUi();
    if (mode === "live") {
      this.currentRunId = "latest";
      this.startLiveStream();
    } else {
      this.loadReplayData();
    }
  }

  _updateModeUi() {
    const isLive = this.mode === "live";
    this.dom.btnModeLive.classList.toggle("active", isLive);
    this.dom.btnModeReplay.classList.toggle("active", !isLive);
    this.dom.liveControls.classList.toggle("hidden", !isLive);
    this.dom.replayControls.classList.toggle("hidden", isLive);
    if (isLive) {
      this._updateLiveControlsUi();
    } else {
      this._updateReplayControlsUi();
    }
  }

  async _loadConfigAndRuns() {
    try {
      const cfgResp = await fetch("/api/config");
      this.config = await cfgResp.json();
    } catch (e) {
      console.warn("Could not load /api/config:", e);
    }

    await this._refreshRuns();
    // Periodically poll run list every 5s
    setInterval(() => this._refreshRuns(), 5000);

    // Auto-switch to replay mode if latest run is finished and mode was not explicitly requested via URL
    const urlParams = new URLSearchParams(window.location.search);
    if (!urlParams.has("mode") && this.availableRuns && this.availableRuns.length > 0) {
      const latest = this.availableRuns[0];
      if (latest.status === "finished") {
        this.mode = "replay";
        this._updateModeUi();
      }
    }

    if (this.mode === "live") {
      this.startLiveStream();
    } else {
      this.loadReplayData();
    }
  }

  async _refreshRuns() {
    try {
      const resp = await fetch("/api/runs");
      const runs = await resp.json();
      this.availableRuns = runs;

      const curVal = this.dom.runSelect.value;
      this.dom.runSelect.innerHTML = `<option value="latest">Latest Run (${this.mode === "live" ? "Live" : "Auto"})</option>`;

      for (const r of runs) {
        const opt = document.createElement("option");
        opt.value = r.id;
        const loss = r.meta ? `${r.meta.fault_loss_pct}%` : "";
        const mode = r.meta ? r.meta.mode : "";
        opt.textContent = `${r.id} [${mode} ${loss}] (${r.status})`;
        this.dom.runSelect.appendChild(opt);
      }

      if (curVal && Array.from(this.dom.runSelect.options).some((o) => o.value === curVal)) {
        this.dom.runSelect.value = curVal;
      }
    } catch (e) {
      console.error("Error refreshing runs:", e);
    }
  }

  switchRun(runId) {
    this.currentRunId = runId;
    this.hasStarted = false;

    // Spec 6.7: When a finished run is selected in LIVE mode, switch to REPLAY automatically
    if (this.availableRuns) {
      const targetRun = runId === "latest" ? this.availableRuns[0] : this.availableRuns.find((r) => r.id === runId);
      if (targetRun && targetRun.status === "finished" && this.mode === "live") {
        this.setMode("replay");
        return;
      }
    }

    if (this.mode === "live") {
      this.startLiveStream();
    } else {
      this.loadReplayData();
    }
  }

  resetState() {
    this.bufferedEvents = [];
    this.allEvents = [];
    this.replayEventIndex = 0;
    this.pausedMilestones.clear();
    this.currentPausedReason = null;
    if (this.dom.milestoneAlert) {
      this.dom.milestoneAlert.classList.add("hidden");
    }
    this.state = createInitialState(this.config, this.meta);
    this.topology.clearParticles();
    this.feed.clear();
    this.resultsMgr.closeResults();
    this._updateDomDisplays();
  }

  // --- PRESENTER MILESTONE PAUSE & RESUME ---
  triggerMilestonePause(milestone) {
    this.pausedMilestones.add(milestone.id);
    this.currentPausedReason = milestone.title;

    if (this.mode === "live") {
      this.isLivePaused = true;
      this._updateLiveControlsUi();
    } else {
      this.isReplayPlaying = false;
      this._updateReplayControlsUi();
    }

    if (this.dom.milestoneAlert) {
      if (this.dom.milestoneAlertTitle) this.dom.milestoneAlertTitle.textContent = milestone.title;
      if (this.dom.milestoneAlertDetail) this.dom.milestoneAlertDetail.textContent = milestone.detail;
      this.dom.milestoneAlert.classList.remove("hidden");
    }
  }

  continueFromMilestone() {
    this.currentPausedReason = null;
    this.lastResumeVt = this.vt;
    if (this.dom.milestoneAlert) {
      this.dom.milestoneAlert.classList.add("hidden");
    }

    if (this.mode === "live") {
      this.hasStarted = true;
      this.isLivePaused = false;
      this._updateLiveControlsUi();
    } else {
      this.hasStarted = true;
      this.isReplayPlaying = true;
      this._updateReplayControlsUi();
    }
  }

  // --- LIVE CONTROLS & STREAMING ---
  toggleLivePlayPause() {
    if (this.currentPausedReason) {
      this.continueFromMilestone();
      return;
    }

    if (!this.hasStarted) {
      this.hasStarted = true;
      this.isLivePaused = false;
      const nowEpoch = Date.now() / 1000 + this.serverTimeOffset;
      const targetVt = nowEpoch - this.displayDelay;
      // Anchor VT to the first event or current live delay
      this.vt = this.bufferedEvents.length > 0 ? (this.bufferedEvents[0].t - 0.1) : targetVt;
      this.lastResumeVt = this.vt;
    } else {
      this.isLivePaused = !this.isLivePaused;
      if (!this.isLivePaused) {
        this.lastResumeVt = this.vt;
      }
    }

    this._updateLiveControlsUi();
  }

  _updateLiveControlsUi() {
    if (!this.dom.btnLivePlayPause) return;
    this.dom.btnLivePlayPause.classList.remove("btn-start", "btn-continue", "paused");

    if (!this.hasStarted) {
      this.dom.btnLivePlayPause.textContent = "▶ Start Live";
      this.dom.btnLivePlayPause.classList.add("btn-start");
      if (this.dom.liveBadge) {
        this.dom.liveBadge.innerHTML = `<span class="live-dot paused"></span> READY`;
        this.dom.liveBadge.classList.add("paused");
      }
    } else if (this.currentPausedReason) {
      this.dom.btnLivePlayPause.textContent = "▶ Continue (Space)";
      this.dom.btnLivePlayPause.classList.add("btn-continue");
      if (this.dom.liveBadge) {
        this.dom.liveBadge.innerHTML = `<span class="live-dot paused"></span> PAUSED`;
        this.dom.liveBadge.classList.add("paused");
      }
      if (this.dom.btnLiveCatchUp) {
        this.dom.btnLiveCatchUp.classList.remove("hidden");
      }
    } else if (this.isLivePaused) {
      this.dom.btnLivePlayPause.textContent = "▶ Resume Live";
      this.dom.btnLivePlayPause.classList.add("paused");
      if (this.dom.liveBadge) {
        this.dom.liveBadge.innerHTML = `<span class="live-dot paused"></span> PAUSED`;
        this.dom.liveBadge.classList.add("paused");
      }
      if (this.dom.btnLiveCatchUp) {
        this.dom.btnLiveCatchUp.classList.remove("hidden");
      }
    } else {
      this.dom.btnLivePlayPause.textContent = "⏸ Pause Live";
      if (this.dom.liveBadge) {
        this.dom.liveBadge.innerHTML = `<span class="live-dot"></span> LIVE`;
        this.dom.liveBadge.classList.remove("paused");
      }
    }
  }

  liveCatchUp() {
    const nowEpoch = Date.now() / 1000 + this.serverTimeOffset;
    const targetVt = nowEpoch - this.displayDelay;
    this.vt = targetVt;

    // Fast-forward buffered events up to targetVt without particle explosion
    while (this.bufferedEvents.length > 0 && this.bufferedEvents[0].t <= this.vt) {
      const ev = this.bufferedEvents.shift();
      this._processEvent(ev, false);
    }

    this.topology.clearParticles();
    this.hasStarted = true;
    this.isLivePaused = false;
    this.currentPausedReason = null;
    if (this.dom.milestoneAlert) {
      this.dom.milestoneAlert.classList.add("hidden");
    }
    this._updateLiveControlsUi();
    if (this.dom.btnLiveCatchUp) {
      this.dom.btnLiveCatchUp.classList.add("hidden");
    }
  }

  startLiveStream() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }

    this.resetState();
    this.liveRecvSeqs.clear();
    this.liveLostSeqs.clear();
    this.hasStarted = false;
    this.isLivePaused = true;
    this._updateLiveControlsUi();
    if (this.dom.btnLiveCatchUp) {
      this.dom.btnLiveCatchUp.classList.add("hidden");
    }

    this._setConnStatus("amber", "Connecting...");

    const url = `/api/stream?run=${encodeURIComponent(this.currentRunId)}&after=-1`;
    this.eventSource = new EventSource(url);

    this.eventSource.addEventListener("meta", (e) => {
      const data = JSON.parse(e.data);
      this.meta = data.meta || {};
      this.currentRunId = data.id || this.currentRunId;
      this.state.meta = this.meta;
      this._updateMetaChips();
    });

    this.eventSource.addEventListener("batch", (e) => {
      this._setConnStatus("green", "Live");
      const data = JSON.parse(e.data);
      if (data.server_time) {
        this.serverTimeOffset = data.server_time - Date.now() / 1000;
      }

      for (const ev of data.events) {
        this.bufferedEvents.push(ev);
        this.allEvents.push(ev);

        // Pre-track live packet deliveries & loss for the 1.5s display delay window
        if (ev.k === "pkt_recv" && ev.pt !== "RETX") {
          this.liveRecvSeqs.add(ev.seq);
        } else if (ev.k === "ev" && ev.name === "GAP_DETECTED" && ev.detail) {
          if (ev.detail.includes("-")) {
            const [sStr, eStr] = ev.detail.split("-");
            const s = parseInt(sStr, 10);
            const e = parseInt(eStr, 10);
            for (let i = s; i <= e; i++) {
              this.liveLostSeqs.add(i);
            }
          }
        }
      }

      // Sort buffered events by time
      this.bufferedEvents.sort((a, b) => a.t - b.t);

      if (data.finished && !this.state.tDone) {
        // Run finished
      }
    });

    this.eventSource.addEventListener("metrics", (e) => {
      const metrics = JSON.parse(e.data);
      this.resultsMgr.showResults(metrics, this.currentRunId, this.state);
    });

    this.eventSource.addEventListener("newrun", (e) => {
      const data = JSON.parse(e.data);
      console.log("New run detected:", data.id);
      this.currentRunId = data.id;
      this.startLiveStream();
    });

    this.eventSource.addEventListener("ping", () => {
      this._setConnStatus("green", "Live");
    });

    this.eventSource.onerror = () => {
      this._setConnStatus("red", "Reconnecting...");
    };
  }

  // --- REPLAY CONTROLS & PLAYBACK ---
  toggleReplayPlayPause() {
    if (this.currentPausedReason) {
      this.continueFromMilestone();
      return;
    }

    if (!this.hasStarted) {
      this.hasStarted = true;
      this.isReplayPlaying = true;
      this.lastResumeVt = this.vt;
    } else {
      this.isReplayPlaying = !this.isReplayPlaying;
      if (this.isReplayPlaying) {
        this.lastResumeVt = this.vt;
      }
    }

    this._updateReplayControlsUi();
  }

  _updateReplayControlsUi() {
    if (!this.dom.btnReplayPlayPause) return;
    this.dom.btnReplayPlayPause.classList.remove("btn-start", "btn-continue", "paused");

    if (!this.hasStarted) {
      this.dom.btnReplayPlayPause.textContent = "▶ Start Replay";
      this.dom.btnReplayPlayPause.classList.add("btn-start");
    } else if (this.currentPausedReason) {
      this.dom.btnReplayPlayPause.textContent = "▶ Continue (Space)";
      this.dom.btnReplayPlayPause.classList.add("btn-continue");
    } else if (this.isReplayPlaying) {
      this.dom.btnReplayPlayPause.textContent = "⏸ Pause";
    } else {
      this.dom.btnReplayPlayPause.textContent = "▶ Resume";
      this.dom.btnReplayPlayPause.classList.add("paused");
    }
  }

  restartReplay() {
    this.pausedMilestones.clear();
    this.currentPausedReason = null;
    this.lastResumeVt = null;
    if (this.dom.milestoneAlert) {
      this.dom.milestoneAlert.classList.add("hidden");
    }
    this.hasStarted = false;
    this.seekTo(this.replayMinTime);
    this.isReplayPlaying = false;
    this._updateReplayControlsUi();
  }

  async loadReplayData() {
    if (this.eventSource) {
      this.eventSource.close();
      this.eventSource = null;
    }

    this.resetState();
    this.hasStarted = false;
    this.isReplayPlaying = false;
    this.lastResumeVt = null;
    this._updateReplayControlsUi();
    this._setConnStatus("amber", "Loading Replay...");

    try {
      const resp = await fetch(`/api/events?run=${encodeURIComponent(this.currentRunId)}&after=-1`);
      const data = await resp.json();

      this.meta = data.meta || {};
      this.state.meta = this.meta;
      this._updateMetaChips();

      this.allEvents = data.events || [];
      this.allEvents.sort((a, b) => a.t - b.t);

      // Sanitize timestamps: filter out anomalies far from median run time
      if (this.allEvents.length > 0) {
        const midIdx = Math.floor(this.allEvents.length / 2);
        const medT = this.allEvents[midIdx].t;
        this.allEvents = this.allEvents.filter((ev) => Math.abs(ev.t - medT) <= 300);
      }

      // Pre-compute which DATA packets are lost on first pass so they accurately burst
      this.replayLostSeqs = new Set();
      const recvDataSeqs = new Set();

      for (const ev of this.allEvents) {
        if (ev.k === "pkt_recv" && ev.pt !== "RETX") {
          recvDataSeqs.add(ev.seq);
        } else if (ev.k === "ev" && ev.name === "GAP_DETECTED" && ev.detail) {
          if (ev.detail.includes("-")) {
            const [sStr, eStr] = ev.detail.split("-");
            const s = parseInt(sStr, 10);
            const e = parseInt(eStr, 10);
            for (let i = s; i <= e; i++) {
              this.replayLostSeqs.add(i);
            }
          }
        }
      }

      for (const ev of this.allEvents) {
        if (ev.k === "pkt_sent" && ev.pt !== "RETX") {
          if (!recvDataSeqs.has(ev.seq)) {
            this.replayLostSeqs.add(ev.seq);
          }
        }
      }

      if (this.allEvents.length > 0) {
        this.replayMinTime = this.allEvents[0].t;
        this.replayMaxTime = this.allEvents[this.allEvents.length - 1].t;
        this.vt = this.replayMinTime;
      } else {
        this.replayMinTime = 0;
        this.replayMaxTime = 40;
        this.vt = 0;
      }

      this.replayEventIndex = 0;
      this.hasStarted = false;
      this.isReplayPlaying = false;
      this._updateReplayControlsUi();

      this._setConnStatus("green", "Replay Ready");

      // Check if metrics.json exists for results panel
      const metricsResp = await fetch(`/runs/${this.currentRunId}/metrics.json`);
      if (metricsResp.ok) {
        const metrics = await metricsResp.json();
        this.metrics = metrics;
      }
    } catch (e) {
      console.error("Error loading replay data:", e);
      this._setConnStatus("red", "Load Failed");
    }
  }

  seekTo(targetVt) {
    this.vt = Math.max(this.replayMinTime, Math.min(this.replayMaxTime, targetVt));

    // Reset components & state
    this.state = createInitialState(this.config, this.meta);
    this.topology.clearParticles();
    this.feed.clear();
    this.replayEventIndex = 0;
    this.currentPausedReason = null;
    if (this.dom.milestoneAlert) {
      this.dom.milestoneAlert.classList.add("hidden");
    }

    // Re-evaluate passed milestones so upcoming ones can still pause
    this.pausedMilestones.clear();

    // Fast forward cursor up to targetVt in O(N) once
    while (this.replayEventIndex < this.allEvents.length && this.allEvents[this.replayEventIndex].t <= this.vt) {
      const ev = this.allEvents[this.replayEventIndex];
      applyEvent(this.state, ev);
      if (ev.k === "ev") {
        this.feed.appendEvent(ev, this.state.t0);
        if (ev.name === "FAULT_ON") this.pausedMilestones.add("fault");
        if (ev.name === "REROUTE_COMPLETE") this.pausedMilestones.add("reroute_comp");
        if (ev.name === "DONE") this.pausedMilestones.add("done");
      } else if (ev.k === "loss" && this.state.tClean !== null) {
        this.pausedMilestones.add("clean");
      }
      this.replayEventIndex++;
    }

    this.lastResumeVt = this.vt;
    this._updateDomDisplays();
    this.topology.updateTopologyState(this.state);
    this._updateReplayControlsUi();
  }

  _setConnStatus(color, text) {
    if (this.dom.statusDot) {
      this.dom.statusDot.className = `status-dot ${color}`;
    }
    if (this.dom.statusText) {
      this.dom.statusText.textContent = text;
    }
  }

  _updateMetaChips() {
    if (!this.dom.runMetaChips) return;
    const mode = this.meta.mode || "full";
    const loss = this.meta.fault_loss_pct || 20;
    this.dom.runMetaChips.innerHTML = `
      <span class="meta-chip">mode: ${mode}</span>
      <span class="meta-chip">loss: ${loss}%</span>
    `;
  }

  // --- Animation & Clock Loop (Target 60 fps) ---
  _loop(now) {
    const dt = Math.min(0.1, (now - this.lastFrameTime) / 1000);
    this.lastFrameTime = now;

    if (this.mode === "live") {
      const nowEpoch = Date.now() / 1000 + this.serverTimeOffset;
      const targetVt = nowEpoch - this.displayDelay;

      if (this.hasStarted && !this.isLivePaused) {
        // Initialize vt if uninitialized or 0
        if (!this.vt || this.vt === 0) {
          this.vt = this.bufferedEvents.length > 0 ? (this.bufferedEvents[0].t - 0.1) : targetVt;
        }

        // Advance clock smoothly towards targetVt at configured speed (never exceed targetVt)
        this.vt = Math.min(targetVt, this.vt + dt * this.speed);

        // Apply events in buffer whose t <= vt
        while (this.bufferedEvents.length > 0 && this.bufferedEvents[0].t <= this.vt) {
          const ev = this.bufferedEvents.shift();
          this._processEvent(ev, true);
          // If a milestone auto-paused, break immediately
          if (this.isLivePaused) break;
        }

        // Catchup button visibility management
        if (this.dom.btnLiveCatchUp && !this.isLivePaused) {
          const lag = targetVt - this.vt;
          if (lag <= 1.0) {
            this.dom.btnLiveCatchUp.classList.add("hidden");
          } else {
            this.dom.btnLiveCatchUp.classList.remove("hidden");
          }
        }
      } else if (this.hasStarted && this.isLivePaused) {
        // Paused in live mode: show catch up option if lagging
        if (this.dom.btnLiveCatchUp) {
          this.dom.btnLiveCatchUp.classList.remove("hidden");
        }
      }

      // Render topology: freeze when paused, pass reason
      const isPaused = !this.hasStarted || this.isLivePaused;
      this.topology.render(dt, isPaused, this.speed, this.currentPausedReason);
    } else if (this.mode === "replay") {
      if (this.hasStarted && this.isReplayPlaying) {
        // Advance virtual time by dt * speed
        this.vt += dt * this.speed;
        if (this.vt >= this.replayMaxTime) {
          this.vt = this.replayMaxTime;
          this.isReplayPlaying = false;
          this._updateReplayControlsUi();
        }

        // Advance events in O(1) amortized using replayEventIndex
        while (this.replayEventIndex < this.allEvents.length && this.allEvents[this.replayEventIndex].t <= this.vt) {
          const ev = this.allEvents[this.replayEventIndex];
          this._processEvent(ev, true);
          this.replayEventIndex++;
          // If a milestone auto-paused, stop processing further events this frame
          if (!this.isReplayPlaying) break;
        }
      }

      // Render topology: freeze when paused, scale particle speed, pass reason
      const isPaused = !this.hasStarted || !this.isReplayPlaying;
      this.topology.render(dt, isPaused, this.speed, this.currentPausedReason);
    }

    // Render Canvas Components
    this.chart.render(this.state, this.vt);
    this.matrix.render(this.state);

    // Update Live Stopwatch & Displays
    this._updateDomDisplays();

    requestAnimationFrame((t) => this._loop(t));
  }

  _processEvent(ev, spawnParticles) {
    applyEvent(this.state, ev);

    // Presenter Mode: Auto-pause at key moments to explain to professor
    if (this.autoPauseEnabled) {
      let milestone = null;
      if (ev.k === "ev") {
        if (ev.name === "FAULT_ON" && !this.pausedMilestones.has("fault")) {
          milestone = {
            id: "fault",
            title: "FAULT INJECTED (Link s1–s2: 20% Loss)",
            detail: "Netem fault is now active on the primary link. Packets leaving s1 will drop and explode with red bursts.",
          };
        } else if (ev.name === "REROUTE_COMPLETE" && !this.pausedMilestones.has("reroute_comp")) {
          milestone = {
            id: "reroute_comp",
            title: "REROUTE COMPLETE (Switched to Alternate Path)",
            detail: "New OpenFlow rules installed on s1 and s4. Data packets now safely route through switch s3.",
          };
        } else if (ev.name === "DONE" && ev.src === "receiver" && !this.pausedMilestones.has("done")) {
          milestone = {
            id: "done",
            title: "EXPERIMENT COMPLETED",
            detail: "All 4,000 packets processed. Performance summary, latency, and recovery statistics are now available.",
          };
        }
      } else if (ev.k === "loss" && this.state.tClean !== null && !this.pausedMilestones.has("clean")) {
        milestone = {
          id: "clean",
          title: "TRAFFIC RECOVERED (< 1% Loss)",
          detail: "Consecutive clean windows detected on the alternate path (< 1% loss). Recovery time stopwatch stopped.",
        };
      }

      // Enforce at least 0.8 seconds of simulation time between unpause and next milestone pause
      // so student and professor ALWAYS see smooth packet animation between phases
      const timeSinceResume = this.lastResumeVt !== null ? (this.vt - this.lastResumeVt) : 999;
      if (milestone && timeSinceResume >= 0.8) {
        this.triggerMilestonePause(milestone);
      }
    }

    if (spawnParticles) {
      if (ev.k === "pkt_sent") {
        let isLost = false;
        if (this.mode === "replay") {
          isLost = this.replayLostSeqs.has(ev.seq);
        } else {
          // Live mode: check lookahead gap sets or unreceived primary packets
          if (this.liveLostSeqs.has(ev.seq)) {
            isLost = true;
          } else if (this.state.faultActive && this.state.activePath === "primary") {
            if (!this.liveRecvSeqs.has(ev.seq)) {
              isLost = true;
            }
          }
        }
        this.topology.spawnPacket(ev.seq, ev.pt, isLost, this.state.activePath);
      } else if (ev.k === "ev") {
        this.feed.appendEvent(ev, this.state.t0);
        if (ev.name === "NACK_SENT") {
          const count = parseInt(ev.detail, 10) || 1;
          this.topology.spawnNack(count, this.state.activePath);
        } else if (ev.name === "REROUTE_TRIGGERED") {
          this.topology.triggerRerouteVisuals();
        }
      }
    }

    this.topology.updateTopologyState(this.state);
  }

  _updateDomDisplays() {
    const t0 = this.state.t0;

    // Header virtual clock
    if (this.dom.virtualClock) {
      const relSec = t0 ? Math.max(0, this.vt - t0) : (this.replayMinTime ? Math.max(0, this.vt - this.replayMinTime) : 0);
      this.dom.virtualClock.textContent = `t = +${relSec.toFixed(2)} s`;
    }

    // Phase Banner
    if (this.dom.phaseBanner) {
      const p = this.state.phase;
      this.dom.phaseBanner.className = `phase-badge phase-${p}`;
      const labels = {
        waiting: "WAITING",
        streaming: "STREAMING",
        fault: "FAULT INJECTED",
        rerouting: "REROUTING…",
        rerouted: "REROUTED (via s3)",
        recovered: "RECOVERED",
        finished: "FINISHED",
      };
      this.dom.phaseBanner.textContent = labels[p] || p.toUpperCase();
    }

    // Recovery Stopwatch
    if (this.dom.stopwatchVal) {
      if (this.state.tFault) {
        if (this.state.tClean) {
          const recSec = (this.state.tClean - this.state.tFault).toFixed(2);
          this.dom.stopwatchVal.textContent = `${recSec} s`;
          this.dom.stopwatchVal.classList.add("frozen");
        } else if (this.state.phase === "finished" && !this.state.tComplete) {
          this.dom.stopwatchVal.textContent = "Not recovered";
          this.dom.stopwatchVal.classList.remove("frozen");
        } else {
          const elapsed = Math.max(0, this.vt - this.state.tFault).toFixed(2);
          this.dom.stopwatchVal.textContent = `${elapsed} s`;
          this.dom.stopwatchVal.classList.remove("frozen");
        }
      } else {
        this.dom.stopwatchVal.textContent = "0.00 s";
        this.dom.stopwatchVal.classList.remove("frozen");
      }
    }

    // KPI Cards
    if (this.dom.kpiLoss) {
      this.dom.kpiLoss.textContent = `${this.state.curLossPct.toFixed(1)}%`;
      if (this.dom.kpiLossBar) {
        if (this.state.curLossPct > this.state.config.LOSS_THRESHOLD_PCT) {
          this.dom.kpiLossBar.className = "kpi-status-badge badge-lost";
          this.dom.kpiLossBar.textContent = "High Loss";
        } else if (this.state.curLossPct > this.state.config.CLEAN_LOSS_PCT) {
          this.dom.kpiLossBar.className = "kpi-status-badge badge-warn";
          this.dom.kpiLossBar.textContent = "Elevated";
        } else {
          this.dom.kpiLossBar.className = "kpi-status-badge badge-ok";
          this.dom.kpiLossBar.textContent = "Normal";
        }
      }
    }

    if (this.dom.kpiPath) {
      const isAlt = this.state.activePath === "alternate";
      this.dom.kpiPath.className = `kpi-path-badge ${isAlt ? "alternate" : "primary"}`;
      this.dom.kpiPath.textContent = isAlt ? "Alternate (s1-s3-s4)" : "Primary (s1-s2-s4)";
    }

    if (this.dom.kpiSent) this.dom.kpiSent.textContent = this.state.sentData;
    if (this.dom.kpiDelivered) {
      const delPct = this.state.totalPackets > 0 ? (100 * this.state.recvUniqueFirstPass / this.state.totalPackets).toFixed(1) : "0.0";
      this.dom.kpiDelivered.textContent = `${delPct}%`;
    }
    if (this.dom.kpiRetx) this.dom.kpiRetx.textContent = this.state.sentRetx;
    if (this.dom.kpiNacks) this.dom.kpiNacks.textContent = this.state.nacks;
    if (this.dom.kpiLatency) {
      this.dom.kpiLatency.textContent = this.state.rollingLatencyMs !== null ? `${this.state.rollingLatencyMs.toFixed(1)} ms` : "-- ms";
    }

    // Milestones
    this.feed.updateMilestones(this.state);

    // Scrubber in replay mode
    if (this.mode === "replay" && this.dom.timeScrubber && this.replayMaxTime > this.replayMinTime) {
      const span = this.replayMaxTime - this.replayMinTime;
      const progress = Math.max(0, Math.min(1, (this.vt - this.replayMinTime) / span));
      this.dom.timeScrubber.value = (progress * 100).toFixed(1);

      if (this.dom.scrubberTime) {
        const curSec = (this.vt - this.replayMinTime).toFixed(1);
        const totalSec = span.toFixed(1);
        this.dom.scrubberTime.textContent = `${curSec}s / ${totalSec}s`;
      }
    }
  }
}

// Bootstrap once DOM ready
window.addEventListener("DOMContentLoaded", () => {
  new DashboardApp();
});
