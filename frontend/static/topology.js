// topology.js — SVG Diamond Network + Canvas Particle Animation Layer

export class TopologyRenderer {
  constructor(svgElement, canvasElement) {
    this.svg = svgElement;
    this.canvas = canvasElement;
    this.ctx = canvasElement.getContext("2d");

    // Coordinates exact per spec
    this.nodes = {
      h1: { x: 70, y: 235, label: "h1 · 10.0.0.1", sub: "Sender" },
      s1: { x: 250, y: 235, label: "s1" },
      s2: { x: 500, y: 125, label: "s2", sub: "primary" },
      s3: { x: 500, y: 345, label: "s3", sub: "alternate" },
      s4: { x: 750, y: 235, label: "s4" },
      h2: { x: 930, y: 235, label: "h2 · 10.0.0.2", sub: "Receiver" },
      ctrl: { x: 500, y: 40, label: "Ryu Controller" },
    };

    // Particle pool & animation effects
    this.particles = [];
    this.effects = [];
    this.maxParticles = 500;

    // Canvas scaling
    this.width = 1000;
    this.height = 440;
    this._handleResize();

    // Render static SVG elements
    this._renderSvg();
  }

  _handleResize() {
    const dpr = window.devicePixelRatio || 1;
    this.canvas.width = this.width * dpr;
    this.canvas.height = this.height * dpr;
    this.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  _renderSvg() {
    const { h1, s1, s2, s3, s4, h2, ctrl } = this.nodes;
    this.svg.innerHTML = `
      <defs>
        <filter id="glow-cyan" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="3" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
        <filter id="glow-green" x="-20%" y="-20%" width="140%" height="140%">
          <feGaussianBlur stdDeviation="3" result="blur" />
          <feMerge>
            <feMergeNode in="blur" />
            <feMergeNode in="SourceGraphic" />
          </feMerge>
        </filter>
      </defs>

      <!-- Links -->
      <g id="links-group">
        <!-- Control-plane lines -->
        <path id="link-ctrl-s1" class="topo-ctrl-link" fill="none" d="M ${ctrl.x} ${ctrl.y + 20} Q 360 120 ${s1.x} ${s1.y - 25}" />
        <path id="link-ctrl-s4" class="topo-ctrl-link" fill="none" d="M ${ctrl.x} ${ctrl.y + 20} Q 640 120 ${s4.x} ${s4.y - 25}" />
        <path id="link-h2-ctrl" class="topo-ctrl-link" fill="none" d="M ${h2.x} ${h2.y - 25} C 880 80, 680 40, ${ctrl.x + 60} ${ctrl.y}" />

        <!-- Data links -->
        <line id="link-h1-s1" class="topo-link" x1="${h1.x + 50}" y1="${h1.y}" x2="${s1.x - 25}" y2="${s1.y}" />
        <line id="link-s1-s2" class="topo-link active-primary" x1="${s1.x + 18}" y1="${s1.y - 18}" x2="${s2.x - 22}" y2="${s2.y + 12}" />
        <line id="link-s2-s4" class="topo-link active-primary" x1="${s2.x + 22}" y1="${s2.y + 12}" x2="${s4.x - 18}" y2="${s4.y - 18}" />
        <line id="link-s1-s3" class="topo-link dimmed" x1="${s1.x + 18}" y1="${s1.y + 18}" x2="${s3.x - 22}" y2="${s3.y - 12}" />
        <line id="link-s3-s4" class="topo-link dimmed" x1="${s3.x + 22}" y1="${s3.y - 12}" x2="${s4.x - 18}" y2="${s4.y + 18}" />
        <line id="link-s4-h2" class="topo-link" x1="${s4.x + 25}" y1="${s4.y}" x2="${h2.x - 50}" y2="${h2.y}" />
      </g>

      <!-- Path Labels & Fault Badge -->
      <text x="500" y="105" class="topo-text-sub">PRIMARY PATH (s2)</text>
      <text x="500" y="380" class="topo-text-sub">ALTERNATE PATH (s3)</text>
      <g id="fault-badge" class="hidden" transform="translate(320, 195)">
        <circle r="12" fill="rgba(255, 77, 109, 0.25)" stroke="var(--lost)" stroke-width="1.5" />
        <text y="4" class="topo-badge-fault">⚡ 20%</text>
      </g>

      <!-- Nodes -->
      <g id="nodes-group">
        <!-- h1 -->
        <g id="node-h1">
          <rect x="${h1.x - 50}" y="${h1.y - 25}" width="100" height="50" rx="8" class="topo-node-host" />
          <text x="${h1.x}" y="${h1.y - 4}" class="topo-text-main">h1</text>
          <text x="${h1.x}" y="${h1.y + 14}" class="topo-text-sub">10.0.0.1 · Sender</text>
        </g>

        <!-- s1 -->
        <g id="node-s1">
          <circle cx="${s1.x}" cy="${s1.y}" r="25" class="topo-node-switch active" />
          <text x="${s1.x}" y="${s1.y + 5}" class="topo-text-main">s1</text>
        </g>

        <!-- s2 -->
        <g id="node-s2">
          <circle cx="${s2.x}" cy="${s2.y}" r="25" class="topo-node-switch active" />
          <text x="${s2.x}" y="${s2.y + 5}" class="topo-text-main">s2</text>
        </g>

        <!-- s3 -->
        <g id="node-s3">
          <circle cx="${s3.x}" cy="${s3.y}" r="25" class="topo-node-switch" />
          <text x="${s3.x}" y="${s3.y + 5}" class="topo-text-main">s3</text>
        </g>

        <!-- s4 -->
        <g id="node-s4">
          <circle cx="${s4.x}" cy="${s4.y}" r="25" class="topo-node-switch active" />
          <text x="${s4.x}" y="${s4.y + 5}" class="topo-text-main">s4</text>
        </g>

        <!-- h2 -->
        <g id="node-h2">
          <rect x="${h2.x - 50}" y="${h2.y - 25}" width="100" height="50" rx="8" class="topo-node-host" />
          <text x="${h2.x}" y="${h2.y - 4}" class="topo-text-main">h2</text>
          <text x="${h2.x}" y="${h2.y + 14}" class="topo-text-sub">10.0.0.2 · Receiver</text>
        </g>

        <!-- Controller -->
        <g id="node-ctrl">
          <rect x="${ctrl.x - 80}" y="${ctrl.y - 20}" width="160" height="40" rx="10" class="topo-node-ctrl" />
          <text x="${ctrl.x}" y="${ctrl.y + 5}" class="topo-text-main">Ryu Controller</text>
          <!-- Controller Gauge Ring -->
          <circle id="ctrl-gauge-bg" cx="${ctrl.x + 65}" cy="${ctrl.y}" r="12" fill="none" stroke="rgba(255,255,255,0.15)" stroke-width="3" />
          <circle id="ctrl-gauge-bar" cx="${ctrl.x + 65}" cy="${ctrl.y}" r="12" fill="none" stroke="var(--ok)" stroke-width="3"
            stroke-dasharray="75.4" stroke-dashoffset="75.4" transform="rotate(-90 ${ctrl.x + 65} ${ctrl.y})" />
          <text id="ctrl-bad-pips" x="${ctrl.x - 65}" y="${ctrl.y + 4}" font-size="10" fill="var(--muted)" font-family="var(--font-mono)">0/2</text>
        </g>
      </g>
    `;
  }

  spawnPacket(seq, pt, isLost, activePath = "primary") {
    if (this.particles.length >= this.maxParticles) {
      this.particles.shift(); // drop oldest
    }

    const pathPoints = this._getPathPoints(activePath, false);
    this.particles.push({
      type: pt || "DATA", // DATA | RETX
      seq,
      isLost: !!isLost,
      points: pathPoints,
      progress: 0.0,
      speed: 1.45, // end-to-end duration ~0.7s at 1x
      alive: true,
      burst: null,
    });
  }

  spawnNack(count, activePath = "primary") {
    if (this.particles.length >= this.maxParticles) {
      this.particles.shift();
    }
    const pathPoints = this._getPathPoints(activePath, true);
    this.particles.push({
      type: "NACK",
      count: count || 1,
      points: pathPoints,
      progress: 0.0,
      speed: 1.7,
      alive: true,
    });
  }

  triggerRerouteVisuals() {
    // Shockwave ripple effect from controller
    const ctrl = this.nodes.ctrl;
    this.effects.push({
      type: "shockwave",
      x: ctrl.x,
      y: ctrl.y,
      radius: 10,
      maxRadius: 360,
      color: "var(--ctrl)",
      alpha: 1.0,
    });

    // Animate flow mod pulses to s1 and s4
    this.effects.push({
      type: "pulseLine",
      p1: { x: ctrl.x, y: ctrl.y },
      p2: { x: this.nodes.s1.x, y: this.nodes.s1.y },
      color: "var(--ctrl)",
      progress: 0,
    });
    this.effects.push({
      type: "pulseLine",
      p1: { x: ctrl.x, y: ctrl.y },
      p2: { x: this.nodes.s4.x, y: this.nodes.s4.y },
      color: "var(--ctrl)",
      progress: 0,
    });
  }

  updateTopologyState(state) {
    const isAlt = state.activePath === "alternate";
    const lPrimary1 = this.svg.querySelector("#link-s1-s2");
    const lPrimary2 = this.svg.querySelector("#link-s2-s4");
    const lAlt1 = this.svg.querySelector("#link-s1-s3");
    const lAlt2 = this.svg.querySelector("#link-s3-s4");
    const s2Node = this.svg.querySelector("#node-s2 circle");
    const s3Node = this.svg.querySelector("#node-s3 circle");
    const faultBadge = this.svg.querySelector("#fault-badge");

    // Primary vs Alternate links
    if (isAlt) {
      if (lPrimary1) lPrimary1.className.baseVal = "topo-link dimmed";
      if (lPrimary2) lPrimary2.className.baseVal = "topo-link dimmed";
      if (lAlt1) lAlt1.className.baseVal = "topo-link active-alt";
      if (lAlt2) lAlt2.className.baseVal = "topo-link active-alt";
      if (s2Node) s2Node.className.baseVal = "topo-node-switch";
      if (s3Node) s3Node.className.baseVal = "topo-node-switch active";
    } else {
      if (lPrimary1) lPrimary1.className.baseVal = state.faultActive ? "topo-link active-primary fault-active" : "topo-link active-primary";
      if (lPrimary2) lPrimary2.className.baseVal = "topo-link active-primary";
      if (lAlt1) lAlt1.className.baseVal = "topo-link dimmed";
      if (lAlt2) lAlt2.className.baseVal = "topo-link dimmed";
      if (s2Node) s2Node.className.baseVal = "topo-node-switch active";
      if (s3Node) s3Node.className.baseVal = "topo-node-switch";
    }

    // Fault badge
    if (faultBadge) {
      if (state.faultActive && !isAlt) {
        faultBadge.classList.remove("hidden");
      } else {
        faultBadge.classList.add("hidden");
      }
    }

    // Controller Gauge
    const gaugeBar = this.svg.querySelector("#ctrl-gauge-bar");
    const pipsText = this.svg.querySelector("#ctrl-bad-pips");
    if (gaugeBar) {
      const circ = 2 * Math.PI * 12; // ~75.4
      const pct = Math.min(100, Math.max(0, state.curLossPct));
      const offset = circ * (1 - pct / 100);
      gaugeBar.style.strokeDashoffset = offset;
      gaugeBar.style.stroke = pct > state.config.LOSS_THRESHOLD_PCT ? "var(--lost)" : "var(--ok)";
    }
    if (pipsText) {
      pipsText.textContent = `${state.curBadCount}/${state.config.BAD_WINDOWS_REQUIRED}`;
      pipsText.style.fill = state.curBadCount > 0 ? "var(--lost)" : "var(--muted)";
    }
  }

  _getPathPoints(activePath, reverse = false) {
    const { h1, s1, s2, s3, s4, h2 } = this.nodes;
    const mid = activePath === "alternate" ? s3 : s2;
    const pts = [
      { x: h1.x, y: h1.y },
      { x: s1.x, y: s1.y },
      { x: mid.x, y: mid.y },
      { x: s4.x, y: s4.y },
      { x: h2.x, y: h2.y },
    ];
    return reverse ? pts.reverse() : pts;
  }

  _getPosOnPath(points, progress) {
    const segments = points.length - 1;
    const current = Math.max(0, Math.min(1, progress)) * segments;
    const segIdx = Math.min(segments - 1, Math.floor(current));
    const segT = current - segIdx;

    const pA = points[segIdx];
    const pB = points[segIdx + 1];
    return {
      x: pA.x + (pB.x - pA.x) * segT,
      y: pA.y + (pB.y - pA.y) * segT,
      segIdx,
    };
  }

  render(dt, isPaused = false, speedMultiplier = 1.0, pausedReason = null) {
    this.ctx.clearRect(0, 0, this.width, this.height);

    const effectiveDt = isPaused ? 0 : dt * Math.max(0.25, Math.min(3.0, speedMultiplier || 1.0));

    // 1. Render active effects (shockwaves, pulses)
    for (let i = this.effects.length - 1; i >= 0; i--) {
      const fx = this.effects[i];
      if (fx.type === "shockwave") {
        fx.radius += effectiveDt * 320;
        fx.alpha -= effectiveDt * 1.4;
        if (fx.alpha <= 0 || fx.radius >= fx.maxRadius) {
          this.effects.splice(i, 1);
          continue;
        }
        this.ctx.beginPath();
        this.ctx.arc(fx.x, fx.y, fx.radius, 0, Math.PI * 2);
        this.ctx.strokeStyle = fx.color || "#5b8cff";
        this.ctx.lineWidth = 3;
        this.ctx.globalAlpha = Math.max(0, fx.alpha);
        this.ctx.stroke();
        this.ctx.globalAlpha = 1.0;
      } else if (fx.type === "deliveryPulse") {
        fx.radius += effectiveDt * 45;
        fx.alpha -= effectiveDt * 2.5;
        if (fx.alpha <= 0) {
          this.effects.splice(i, 1);
          continue;
        }
        this.ctx.beginPath();
        this.ctx.arc(fx.x, fx.y, fx.radius, 0, Math.PI * 2);
        this.ctx.strokeStyle = "#2ee59d";
        this.ctx.lineWidth = 2;
        this.ctx.globalAlpha = Math.max(0, fx.alpha);
        this.ctx.stroke();
        this.ctx.globalAlpha = 1.0;
      }
    }

    // 2. Render particles
    for (let i = this.particles.length - 1; i >= 0; i--) {
      const p = this.particles[i];
      if (!p.alive) {
        this.particles.splice(i, 1);
        continue;
      }

      p.progress += effectiveDt * p.speed;

      // Handle packet loss burst on primary link (between s1 and s2: segIdx 1, ~0.32 along total path)
      if (p.isLost && p.progress >= 0.32 && !p.burst) {
        const dropPos = this._getPosOnPath(p.points, 0.32);
        p.burst = {
          x: dropPos.x,
          y: dropPos.y,
          timer: 0.45,
          frags: Array.from({ length: 6 }, () => ({
            vx: (Math.random() - 0.5) * 80,
            vy: (Math.random() - 0.5) * 80,
          })),
        };
      }

      if (p.burst) {
        p.burst.timer -= effectiveDt;
        const bx = p.burst.x;
        const by = p.burst.y;

        this.ctx.save();
        this.ctx.shadowColor = "#ff4d6d";
        this.ctx.shadowBlur = 10;
        this.ctx.strokeStyle = "#ff4d6d";
        this.ctx.lineWidth = 2.5;

        // Draw ✕ icon
        this.ctx.beginPath();
        this.ctx.moveTo(bx - 7, by - 7);
        this.ctx.lineTo(bx + 7, by + 7);
        this.ctx.moveTo(bx + 7, by - 7);
        this.ctx.lineTo(bx - 7, by + 7);
        this.ctx.stroke();

        // Label for the professor to see dropped sequence
        this.ctx.fillStyle = "#ff4d6d";
        this.ctx.font = "bold 11px monospace";
        this.ctx.textAlign = "center";
        this.ctx.fillText(`✕ DROP #${p.seq}`, bx, by - 12);

        // Burst fragments
        const elapsed = 0.45 - p.burst.timer;
        this.ctx.fillStyle = "#ff4d6d";
        for (const f of p.burst.frags) {
          const fx = bx + f.vx * elapsed;
          const fy = by + f.vy * elapsed;
          this.ctx.fillRect(fx - 1.5, fy - 1.5, 3, 3);
        }
        this.ctx.restore();

        if (p.burst.timer <= 0) {
          p.alive = false;
        }
        continue;
      }

      // Check arrival
      if (p.progress >= 1.0) {
        p.alive = false;
        if (p.type !== "NACK") {
          // Delivery pulse at h2
          this.effects.push({
            type: "deliveryPulse",
            x: this.nodes.h2.x,
            y: this.nodes.h2.y,
            radius: 8,
            alpha: 1.0,
          });
        }
        continue;
      }

      // Compute particle position
      const pos = this._getPosOnPath(p.points, p.progress);

      this.ctx.save();
      if (p.isLost && p.progress >= 0.24) {
        // Red glow as packet enters the lossy link before bursting
        this.ctx.fillStyle = "#ff4d6d";
        this.ctx.shadowColor = "#ff4d6d";
        this.ctx.shadowBlur = 10;
        this.ctx.beginPath();
        this.ctx.arc(pos.x, pos.y, 5, 0, Math.PI * 2);
        this.ctx.fill();
      } else if (p.type === "DATA") {
        // Cyan circle
        this.ctx.fillStyle = "#4cc9f0";
        this.ctx.shadowColor = "#4cc9f0";
        this.ctx.shadowBlur = 8;
        this.ctx.beginPath();
        this.ctx.arc(pos.x, pos.y, 4.5, 0, Math.PI * 2);
        this.ctx.fill();
      } else if (p.type === "RETX") {
        // Amber diamond
        this.ctx.fillStyle = "#ffb703";
        this.ctx.shadowColor = "#ffb703";
        this.ctx.shadowBlur = 9;
        this.ctx.beginPath();
        this.ctx.moveTo(pos.x, pos.y - 5.5);
        this.ctx.lineTo(pos.x + 5.5, pos.y);
        this.ctx.lineTo(pos.x, pos.y + 5.5);
        this.ctx.lineTo(pos.x - 5.5, pos.y);
        this.ctx.closePath();
        this.ctx.fill();
      } else if (p.type === "NACK") {
        // Purple reverse packet
        this.ctx.fillStyle = "#b388ff";
        this.ctx.shadowColor = "#b388ff";
        this.ctx.shadowBlur = 8;
        this.ctx.beginPath();
        this.ctx.arc(pos.x, pos.y, Math.min(8, 3.5 + (p.count || 1) * 0.2), 0, Math.PI * 2);
        this.ctx.fill();
      }
      this.ctx.restore();
    }

    // 3. Frozen banner overlay on canvas when paused
    if (isPaused) {
      this.ctx.save();
      const text = pausedReason ? `⏸ ${pausedReason}` : "⏸ VIEW FROZEN / PAUSED";
      this.ctx.font = "bold 11px sans-serif";
      const textWidth = this.ctx.measureText(text).width;
      const boxWidth = Math.max(170, textWidth + 30);

      this.ctx.fillStyle = "rgba(18, 26, 51, 0.92)";
      this.ctx.strokeStyle = pausedReason ? "var(--lost)" : "rgba(255, 183, 3, 0.7)";
      this.ctx.lineWidth = 1.5;
      this.ctx.beginPath();
      if (this.ctx.roundRect) {
        this.ctx.roundRect(this.width / 2 - boxWidth / 2, 12, boxWidth, 28, 6);
      } else {
        this.ctx.rect(this.width / 2 - boxWidth / 2, 12, boxWidth, 28);
      }
      this.ctx.fill();
      this.ctx.stroke();

      this.ctx.fillStyle = pausedReason ? "#ff4d6d" : "#ffb703";
      this.ctx.textAlign = "center";
      this.ctx.fillText(text, this.width / 2, 30);
      this.ctx.restore();
    }
  }

  clearParticles() {
    this.particles = [];
    this.effects = [];
    this.ctx.clearRect(0, 0, this.width, this.height);
  }
}
