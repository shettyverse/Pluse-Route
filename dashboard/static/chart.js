// chart.js — Live loss chart (Canvas step-line with phase bands & milestone markers)

export class LossChartRenderer {
  constructor(canvasElement, tooltipElement) {
    this.canvas = canvasElement;
    this.tooltip = tooltipElement;
    this.ctx = canvasElement.getContext("2d");

    this.padding = { top: 20, right: 25, bottom: 25, left: 40 };
    this.hoverPoint = null;

    this._setupEvents();
  }

  _setupEvents() {
    this.canvas.addEventListener("mousemove", (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;
      this.hoverPoint = { x: mouseX, y: mouseY };
    });

    this.canvas.addEventListener("mouseleave", () => {
      this.hoverPoint = null;
      if (this.tooltip) this.tooltip.classList.add("hidden");
    });
  }

  render(state, currentVt) {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = rect.width || 400;
    const h = rect.height || 220;

    if (this.canvas.width !== Math.floor(w * dpr) || this.canvas.height !== Math.floor(h * dpr)) {
      this.canvas.width = Math.floor(w * dpr);
      this.canvas.height = Math.floor(h * dpr);
    }

    this.ctx.save();
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.ctx.clearRect(0, 0, w, h);

    const pad = this.padding;
    const plotW = w - pad.left - pad.right;
    const plotH = h - pad.top - pad.bottom;

    const t0 = state.t0 || (state.windows[0] && state.windows[0].ws) || 0;
    const totalDuration = (state.totalPackets / (state.config.SEND_RATE_PPS || 100)) + 5.0;

    // Y scale max: at least 30%, grows if max loss is higher
    let maxLoss = 30.0;
    for (const win of state.windows) {
      if (win.pct > maxLoss) maxLoss = Math.ceil(win.pct / 10) * 10;
    }

    const toX = (t) => pad.left + Math.max(0, Math.min(1, (t - t0) / totalDuration)) * plotW;
    const toY = (pct) => pad.top + plotH - (Math.max(0, pct) / maxLoss) * plotH;

    // 1. Background Phase Tint Bands
    if (state.tFault) {
      const xFault = toX(state.tFault);
      const xEndFault = state.tComplete ? toX(state.tComplete) : (currentVt > state.tFault ? toX(currentVt) : xFault);
      if (xEndFault > xFault) {
        this.ctx.fillStyle = "rgba(255, 77, 109, 0.08)";
        this.ctx.fillRect(xFault, pad.top, xEndFault - xFault, plotH);
      }

      if (state.tComplete) {
        const xComp = toX(state.tComplete);
        const xEndClean = currentVt > state.tComplete ? toX(currentVt) : xComp;
        if (xEndClean > xComp) {
          this.ctx.fillStyle = "rgba(46, 229, 157, 0.08)";
          this.ctx.fillRect(xComp, pad.top, xEndClean - xComp, plotH);
        }
      }
    }

    // 2. Grid & Axis Lines
    this.ctx.strokeStyle = "rgba(138, 148, 184, 0.15)";
    this.ctx.lineWidth = 1;
    this.ctx.beginPath();
    // Y-ticks
    for (const val of [10, 20, 30]) {
      if (val < maxLoss) {
        const y = toY(val);
        this.ctx.moveTo(pad.left, y);
        this.ctx.lineTo(w - pad.right, y);
      }
    }
    this.ctx.stroke();

    // 3. Threshold Lines
    // 10% Threshold line (Red)
    const yThresh = toY(state.config.LOSS_THRESHOLD_PCT);
    this.ctx.strokeStyle = "rgba(255, 77, 109, 0.6)";
    this.ctx.setLineDash([4, 4]);
    this.ctx.beginPath();
    this.ctx.moveTo(pad.left, yThresh);
    this.ctx.lineTo(w - pad.right, yThresh);
    this.ctx.stroke();

    // 1% Clean line (Green)
    const yClean = toY(state.config.CLEAN_LOSS_PCT);
    this.ctx.strokeStyle = "rgba(46, 229, 157, 0.6)";
    this.ctx.beginPath();
    this.ctx.moveTo(pad.left, yClean);
    this.ctx.lineTo(w - pad.right, yClean);
    this.ctx.stroke();
    this.ctx.setLineDash([]);

    // Y Axis labels
    this.ctx.fillStyle = "rgba(138, 148, 184, 0.7)";
    this.ctx.font = "10px sans-serif";
    this.ctx.textAlign = "right";
    this.ctx.fillText(`${state.config.LOSS_THRESHOLD_PCT}%`, pad.left - 6, yThresh + 3);
    this.ctx.fillText(`${state.config.CLEAN_LOSS_PCT}%`, pad.left - 6, yClean + 3);
    this.ctx.fillText("0%", pad.left - 6, toY(0) + 3);

    // X Axis ticks
    this.ctx.textAlign = "center";
    for (let sec = 0; sec <= totalDuration; sec += 10) {
      const x = toX(t0 + sec);
      this.ctx.fillText(`+${sec}s`, x, h - 8);
    }

    // 4. Step-line Loss Path
    if (state.windows.length > 0 && t0 > 0) {
      this.ctx.beginPath();
      let first = true;
      let lastX = pad.left;
      let lastY = toY(0);

      for (const win of state.windows) {
        const xStart = toX(win.ws);
        const xEnd = toX(win.we);
        const y = toY(win.pct);

        if (first) {
          this.ctx.moveTo(xStart, y);
          first = false;
        } else {
          this.ctx.lineTo(xStart, y);
        }
        this.ctx.lineTo(xEnd, y);
        lastX = xEnd;
        lastY = y;
      }

      this.ctx.strokeStyle = "#4cc9f0";
      this.ctx.lineWidth = 2;
      this.ctx.stroke();

      // Soft gradient under the curve
      this.ctx.lineTo(lastX, toY(0));
      this.ctx.lineTo(pad.left, toY(0));
      this.ctx.closePath();
      const grad = this.ctx.createLinearGradient(0, pad.top, 0, pad.top + plotH);
      grad.addColorStop(0, "rgba(76, 201, 240, 0.25)");
      grad.addColorStop(1, "rgba(76, 201, 240, 0.0)");
      this.ctx.fillStyle = grad;
      this.ctx.fill();
    }

    // 5. Vertical Milestone Markers
    const markers = [
      { t: state.tFault, label: "Fault", color: "var(--lost)" },
      { t: state.tFirstGap, label: "Gap", color: "var(--warn)" },
      { t: state.tTrigger, label: "Triggered", color: "var(--ctrl)" },
      { t: state.tComplete, label: "Rerouted", color: "var(--ok)" },
      { t: state.tClean, label: "Clean", color: "var(--ok)" },
    ];

    for (const m of markers) {
      if (m.t && t0 > 0) {
        const mx = toX(m.t);
        this.ctx.strokeStyle = m.color;
        this.ctx.lineWidth = 1.5;
        this.ctx.setLineDash([3, 3]);
        this.ctx.beginPath();
        this.ctx.moveTo(mx, pad.top);
        this.ctx.lineTo(mx, pad.top + plotH);
        this.ctx.stroke();
        this.ctx.setLineDash([]);

        // Small pop-in label
        this.ctx.fillStyle = m.color;
        this.ctx.font = "bold 9px sans-serif";
        this.ctx.textAlign = "center";
        this.ctx.fillText(m.label, mx, pad.top - 4);
      }
    }

    // 6. Tooltip on Hover
    if (this.hoverPoint && this.tooltip && state.windows.length > 0 && t0 > 0) {
      const mouseT = t0 + ((this.hoverPoint.x - pad.left) / plotW) * totalDuration;
      const hoveredWin = state.windows.find((w) => mouseT >= w.ws && mouseT <= w.we);

      if (hoveredWin) {
        const relTime = (hoveredWin.ws - t0).toFixed(1);
        this.tooltip.innerHTML = `
          <strong>Window +${relTime}s</strong><br>
          Loss: <span style="color: ${hoveredWin.pct > 10 ? 'var(--lost)' : 'var(--ok)'}">${hoveredWin.pct.toFixed(1)}%</span><br>
          Recv/Exp: ${hoveredWin.rcv}/${hoveredWin.exp}
        `;
        this.tooltip.style.left = `${this.hoverPoint.x + 12}px`;
        this.tooltip.style.top = `${this.hoverPoint.y - 30}px`;
        this.tooltip.classList.remove("hidden");
      } else {
        this.tooltip.classList.add("hidden");
      }
    }

    this.ctx.restore();
  }
}
