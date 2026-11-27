// results.js — Results slide-in panel, count-up animations & comparison modal

export class ResultsManager {
  constructor(panelElement, contentElement, compareModal, compareBody) {
    this.panel = panelElement;
    this.content = contentElement;
    this.compareModal = compareModal;
    this.compareBody = compareBody;
    this.currentRunId = null;
  }

  showResults(metrics, runId, state) {
    this.currentRunId = runId;
    if (!this.panel || !this.content) return;

    const m = metrics || {};
    const recTime = m.recovery_time_s !== undefined && m.recovery_time_s !== null ? `${Number(m.recovery_time_s).toFixed(2)} s` : (state && state.tClean && state.tFault ? `${(state.tClean - state.tFault).toFixed(2)} s` : "—");
    const detLat = m.detection_latency_s !== undefined && m.detection_latency_s !== null ? `${Number(m.detection_latency_s).toFixed(2)} s` : "—";
    const decLat = m.reroute_decision_latency_s !== undefined && m.reroute_decision_latency_s !== null ? `${Number(m.reroute_decision_latency_s).toFixed(2)} s` : "—";
    const appLat = m.reroute_apply_latency_s !== undefined && m.reroute_apply_latency_s !== null ? `${Number(m.reroute_apply_latency_s).toFixed(3)} s` : "—";

    const lossBefore = m.loss_before_recovery_pct !== undefined && m.loss_before_recovery_pct !== null ? Number(m.loss_before_recovery_pct).toFixed(1) : (m.fault_loss_pct || 20).toFixed(1);
    const lossAfter = m.loss_after_recovery_pct !== undefined && m.loss_after_recovery_pct !== null ? Number(m.loss_after_recovery_pct).toFixed(1) : "0.0";

    const effLoss = m.effective_loss_pct !== undefined && m.effective_loss_pct !== null ? Number(m.effective_loss_pct).toFixed(1) : "0.0";
    const firstLoss = m.first_pass_loss_pct !== undefined && m.first_pass_loss_pct !== null ? Number(m.first_pass_loss_pct).toFixed(1) : "—";

    const retx = m.retransmissions !== undefined ? m.retransmissions : (state ? state.sentRetx : 0);
    const dups = m.duplicates !== undefined ? m.duplicates : (state ? state.duplicates : 0);
    const meanLat = m.mean_latency_ms !== undefined && m.mean_latency_ms !== null ? `${Number(m.mean_latency_ms).toFixed(1)} ms` : "—";
    const p95Lat = m.p95_latency_ms !== undefined && m.p95_latency_ms !== null ? `${Number(m.p95_latency_ms).toFixed(1)} ms` : "—";

    this.content.innerHTML = `
      <div class="res-headline-card">
        <span class="res-hl-title">Total Recovery Time</span>
        <div class="res-hl-val" id="hlRecTime">${recTime}</div>
        <span class="kpi-subtext">from fault injection to confirmed clean traffic</span>
      </div>

      <div class="res-metrics-grid">
        <div class="res-metric-item">
          <span class="res-metric-label">Detection Latency</span>
          <div class="res-metric-val">${detLat}</div>
        </div>
        <div class="res-metric-item">
          <span class="res-metric-label">Reroute Decision</span>
          <div class="res-metric-val">${decLat}</div>
        </div>
        <div class="res-metric-item">
          <span class="res-metric-label">Apply (Barriers)</span>
          <div class="res-metric-val">${appLat}</div>
        </div>
        <div class="res-metric-item">
          <span class="res-metric-label">Mean Latency</span>
          <div class="res-metric-val">${meanLat} <small style="color:var(--muted)">p95: ${p95Lat}</small></div>
        </div>
      </div>

      <div class="res-bars-card">
        <span class="res-hl-title">Loss Recovery Impact</span>
        <div class="res-bar-row">
          <div class="res-bar-label">
            <span>Before Reroute</span>
            <strong>${lossBefore}%</strong>
          </div>
          <div class="res-bar-track">
            <div class="res-bar-fill fill-before" style="width: ${Math.min(100, lossBefore)}%"></div>
          </div>
        </div>
        <div class="res-bar-row">
          <div class="res-bar-label">
            <span>After Recovery</span>
            <strong style="color:var(--ok)">${lossAfter}%</strong>
          </div>
          <div class="res-bar-track">
            <div class="res-bar-fill fill-after" style="width: ${Math.min(100, Math.max(2, lossAfter))}%"></div>
          </div>
        </div>
        <div class="res-bar-row" style="margin-top:6px;">
          <div class="res-bar-label">
            <span>Final Effective Loss (with RETX)</span>
            <strong>${effLoss}% (1st pass: ${firstLoss}%)</strong>
          </div>
        </div>
      </div>

      <div class="res-metrics-grid">
        <div class="res-metric-item">
          <span class="res-metric-label">Retransmissions</span>
          <div class="res-metric-val text-retx">${retx}</div>
        </div>
        <div class="res-metric-item">
          <span class="res-metric-label">Duplicates</span>
          <div class="res-metric-val">${dups}</div>
        </div>
      </div>

      <!-- Server Plot image with lightbox -->
      <div class="res-plot-card" id="resPlotCard">
        <span class="res-hl-title" style="display:block; margin-bottom:8px;">Loss Over Time Plot</span>
        <img id="resPlotImg" src="/runs/${runId}/loss_over_time.png" alt="Loss plot"
          onerror="this.parentElement.style.display='none'">
        <small style="color:var(--muted); margin-top:4px; display:block;">Click image to enlarge</small>
      </div>
    `;

    // Attach lightbox click
    const imgEl = this.content.querySelector("#resPlotImg");
    if (imgEl) {
      imgEl.addEventListener("click", () => {
        const lb = document.getElementById("lightboxModal");
        const lbImg = document.getElementById("lightboxImg");
        if (lb && lbImg) {
          lbImg.src = imgEl.src;
          lb.classList.remove("hidden");
        }
      });
    }

    this.panel.classList.add("open");
  }

  closeResults() {
    if (this.panel) this.panel.classList.remove("open");
  }

  async openCompareModal() {
    if (!this.compareModal || !this.compareBody) return;
    this.compareModal.classList.remove("hidden");
    this.compareBody.innerHTML = "<p style='color:var(--muted)'>Loading benchmark comparisons...</p>";

    try {
      const resp = await fetch("/api/compare");
      const data = await resp.json();

      if (!data || data.length === 0) {
        this.compareBody.innerHTML = `
          <div style="text-align:center; padding: 40px; color: var(--muted);">
            <h3>No comparison data available</h3>
            <p style="margin-top:8px;">Run multiple trials or execute <code>run_experiment.py --matrix</code> to see comparative benchmarks.</p>
          </div>
        `;
        return;
      }

      this._renderCompareCharts(data);
    } catch (e) {
      this.compareBody.innerHTML = `<p style="color:var(--lost)">Error loading comparison data: ${e.message}</p>`;
    }
  }

  _renderCompareCharts(rows) {
    let html = `
      <div style="display:flex; flex-direction:column; gap:20px;">
        <div class="res-bars-card">
          <span class="res-hl-title">Recovery Time by Mode (Seconds)</span>
          <div style="display:flex; flex-direction:column; gap:8px; margin-top:10px;">
    `;

    for (const r of rows) {
      const mode = r.mode || "run";
      const loss = r.fault_loss_pct || "?";
      const recTime = r.recovery_time_s ? parseFloat(r.recovery_time_s) : null;
      const recStr = recTime !== null ? `${recTime.toFixed(2)}s` : "No Recovery";
      const barPct = recTime ? Math.min(100, (recTime / 5.0) * 100) : 0;

      html += `
        <div class="res-bar-row">
          <div class="res-bar-label">
            <span>${r.run_id || mode} (Loss ${loss}%)</span>
            <strong>${recStr}</strong>
          </div>
          <div class="res-bar-track">
            <div class="res-bar-fill fill-after" style="width: ${barPct}%;"></div>
          </div>
        </div>
      `;
    }

    html += `
          </div>
        </div>
      </div>
    `;

    this.compareBody.innerHTML = html;
  }
}
