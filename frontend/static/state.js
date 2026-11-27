// state.js — Pure reducer: events -> derived state (no DOM access)

export function createInitialState(config = {}, meta = {}) {
  const total = (meta && meta.total_packets) || (config && config.TOTAL_PACKETS) || 4000;
  return {
    config: {
      LOSS_THRESHOLD_PCT: 10.0,
      CLEAN_LOSS_PCT: 1.0,
      BAD_WINDOWS_REQUIRED: 2,
      REPORT_WINDOW_SEC: 0.5,
      SEND_RATE_PPS: 100,
      TOTAL_PACKETS: 4000,
      ...config,
    },
    meta: meta || {},
    totalPackets: total,
    t0: null,
    currentTime: 0,

    // Packet sequence state array:
    // 0: unsent, 1: sent, 2: delivered-first-pass, 3: lost, 4: recovered-by-retx
    seqState: new Uint8Array(total),
    sentTime: new Float64Array(total),

    // Counters
    sentData: 0,
    sentRetx: 0,
    recvUniqueFirstPass: 0,
    recvRetx: 0,
    duplicates: 0,
    nacks: 0,
    nackEvents: 0,
    gaps: 0,

    // Latency tracking
    recentLatencies: [],
    rollingLatencyMs: null,

    // Loss windows
    windows: [],
    curLossPct: 0.0,
    curBadCount: 0,

    // Milestones
    tFault: null,
    tFirstGap: null,
    tTrigger: null,
    tComplete: null,
    tClean: null,
    tDone: null,

    // Path & Phase state
    faultActive: false,
    activePath: "primary", // "primary" | "alternate"
    phase: "waiting", // waiting | streaming | fault | rerouting | rerouted | recovered | finished
    cleanStreak: 0,
  };
}

export function applyEvent(state, ev) {
  if (!ev) return state;

  state.currentTime = ev.t;

  switch (ev.k) {
    case "pkt_sent": {
      const seq = ev.seq;
      if (seq >= 0 && seq < state.totalPackets) {
        state.sentTime[seq] = ev.t;
        if (ev.pt === "RETX") {
          state.sentRetx++;
        } else {
          state.sentData++;
          if (state.seqState[seq] === 0) {
            state.seqState[seq] = 1; // sent
          }
        }
      }
      if (state.phase === "waiting") {
        state.phase = "streaming";
      }
      break;
    }

    case "pkt_recv": {
      const seq = ev.seq;
      const isRetx = ev.pt === "RETX";
      const ts = ev.ts || state.sentTime[seq];

      if (seq >= 0 && seq < state.totalPackets) {
        const cur = state.seqState[seq];
        if (cur === 2 || cur === 4) {
          state.duplicates++;
        } else if (isRetx) {
          state.seqState[seq] = 4; // recovered by retx
          state.recvRetx++;
        } else {
          state.seqState[seq] = 2; // delivered first pass
          state.recvUniqueFirstPass++;
        }

        // Rolling latency (first arrivals only)
        if (!isRetx && ts > 0) {
          const latMs = (ev.t - ts) * 1000.0;
          if (latMs >= 0 && latMs < 5000) {
            state.recentLatencies.push(latMs);
            if (state.recentLatencies.length > 100) {
              state.recentLatencies.shift();
            }
            const sum = state.recentLatencies.reduce((a, b) => a + b, 0);
            state.rollingLatencyMs = sum / state.recentLatencies.length;
          }
        }
      }
      break;
    }

    case "loss": {
      state.windows.push({
        ws: ev.ws,
        we: ev.we,
        exp: ev.exp,
        rcv: ev.rcv,
        pct: ev.pct,
        hi: ev.hi,
      });
      state.curLossPct = ev.pct;

      // Update clean milestone after reroute
      if (state.tComplete && ev.ws >= state.tComplete && state.tClean === null) {
        if (ev.pct <= state.config.CLEAN_LOSS_PCT) {
          state.cleanStreak++;
          if (state.cleanStreak >= 2) {
            // First of the consecutive clean windows
            state.tClean = state.windows[state.windows.length - 2].ws;
            if (state.phase === "rerouted" || state.phase === "rerouting") {
              state.phase = "recovered";
            }
          }
        } else {
          state.cleanStreak = 0;
        }
      }
      break;
    }

    case "ev": {
      const { src, name, detail } = ev;

      if (name === "START" && src === "sender") {
        state.t0 = ev.t;
        if (state.phase === "waiting") state.phase = "streaming";
      } else if (name === "FAULT_ON") {
        state.tFault = ev.t;
        state.faultActive = true;
        if (state.phase === "streaming" || state.phase === "waiting") {
          state.phase = "fault";
        }
      } else if (name === "FAULT_OFF") {
        state.faultActive = false;
      } else if (name === "GAP_DETECTED") {
        state.gaps++;
        if (state.tFault && !state.tFirstGap && ev.t >= state.tFault) {
          state.tFirstGap = ev.t;
        }
        // Mark gap range as lost in seqState if not yet delivered
        if (detail && detail.includes("-")) {
          const [startStr, endStr] = detail.split("-");
          const s = parseInt(startStr, 10);
          const e = parseInt(endStr, 10);
          for (let i = s; i <= e && i < state.totalPackets; i++) {
            if (state.seqState[i] === 1) state.seqState[i] = 3; // lost
          }
        }
      } else if (name === "NACK_SENT") {
        state.nackEvents++;
        const count = parseInt(detail, 10) || 1;
        state.nacks += count;
      } else if (name === "BAD_WINDOW") {
        state.curBadCount = parseInt(detail, 10) || 1;
      } else if (name === "LOSS_REPORT_RX") {
        const lossVal = parseFloat(detail) || 0;
        if (lossVal <= state.config.LOSS_THRESHOLD_PCT) {
          state.curBadCount = 0;
        }
      } else if (name === "REROUTE_TRIGGERED") {
        state.tTrigger = ev.t;
        state.phase = "rerouting";
      } else if (name === "REROUTE_COMPLETE") {
        state.tComplete = ev.t;
        state.activePath = "alternate";
        state.phase = "rerouted";
      } else if (name === "DONE") {
        state.tDone = ev.t;
        state.phase = "finished";
      }
      break;
    }
  }

  return state;
}

export function lossDecision(state, seq, currentVt) {
  if (seq < 0 || seq >= state.totalPackets) return false;
  const s = state.seqState[seq];
  if (s === 3) return true; // explicitly marked lost
  if (s === 1) {
    // In-flight: check if sent > 0.5s ago without arrival
    const tSent = state.sentTime[seq];
    if (tSent > 0 && (currentVt - tSent) > 0.5) {
      return true;
    }
  }
  return false;
}
