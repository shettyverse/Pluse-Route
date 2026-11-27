// matrix.js — 4000-cell packet matrix canvas (80 cols x 50 rows)

export class PacketMatrixRenderer {
  constructor(canvasElement, tooltipElement) {
    this.canvas = canvasElement;
    this.tooltip = tooltipElement;
    this.ctx = canvasElement.getContext("2d");

    this.cols = 80;
    this.rows = 50;
    this.hoverSeq = null;

    this._setupEvents();
  }

  _setupEvents() {
    this.canvas.addEventListener("mousemove", (e) => {
      const rect = this.canvas.getBoundingClientRect();
      const mouseX = e.clientX - rect.left;
      const mouseY = e.clientY - rect.top;

      const cellW = rect.width / this.cols;
      const cellH = rect.height / this.rows;

      const col = Math.floor(mouseX / cellW);
      const row = Math.floor(mouseY / cellH);

      if (col >= 0 && col < this.cols && row >= 0 && row < this.rows) {
        this.hoverSeq = row * this.cols + col;
        this.hoverPos = { x: mouseX, y: mouseY };
      } else {
        this.hoverSeq = null;
      }
    });

    this.canvas.addEventListener("mouseleave", () => {
      this.hoverSeq = null;
      if (this.tooltip) this.tooltip.classList.add("hidden");
    });
  }

  render(state) {
    const rect = this.canvas.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const w = rect.width || 360;
    const h = rect.height || 220;

    if (this.canvas.width !== Math.floor(w * dpr) || this.canvas.height !== Math.floor(h * dpr)) {
      this.canvas.width = Math.floor(w * dpr);
      this.canvas.height = Math.floor(h * dpr);
    }

    this.ctx.save();
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    this.ctx.clearRect(0, 0, w, h);

    const cellW = (w - 2) / this.cols;
    const cellH = (h - 2) / this.rows;
    const pad = 0.5;

    const colors = [
      "#18224a", // 0: unsent
      "rgba(76, 201, 240, 0.45)", // 1: sent / in-flight
      "#2ee59d", // 2: delivered first pass
      "#ff4d6d", // 3: lost
      "#ffb703", // 4: recovered by retx
    ];

    const statusNames = ["Unsent", "In-flight", "Delivered (1st pass)", "Lost", "Recovered by RETX"];

    const total = Math.min(state.totalPackets, this.cols * this.rows);

    for (let seq = 0; seq < total; seq++) {
      const col = seq % this.cols;
      const row = Math.floor(seq / this.cols);

      const st = state.seqState[seq] || 0;
      this.ctx.fillStyle = colors[st];

      const x = 1 + col * cellW;
      const y = 1 + row * cellH;

      this.ctx.fillRect(x + pad, y + pad, Math.max(1, cellW - pad * 2), Math.max(1, cellH - pad * 2));
    }

    // Hover Tooltip
    if (this.hoverSeq !== null && this.hoverSeq < total && this.tooltip) {
      const st = state.seqState[this.hoverSeq] || 0;
      const tSent = state.sentTime[this.hoverSeq];
      const relSent = (tSent > 0 && state.t0) ? `+${(tSent - state.t0).toFixed(2)}s` : "--";

      this.tooltip.innerHTML = `
        <strong>Packet #${this.hoverSeq}</strong><br>
        Status: <span style="color: ${colors[st]}">${statusNames[st]}</span><br>
        Sent: ${relSent}
      `;
      this.tooltip.style.left = `${this.hoverPos.x + 10}px`;
      this.tooltip.style.top = `${this.hoverPos.y - 35}px`;
      this.tooltip.classList.remove("hidden");
    }

    this.ctx.restore();
  }
}
