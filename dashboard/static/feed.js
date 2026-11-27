// feed.js — Milestone bar + Event feed

export class FeedRenderer {
  constructor(feedContainer, milestoneElements) {
    this.feedList = feedContainer;
    this.mEls = milestoneElements; // { mFault, mGap, mTrigger, mComplete, mClean }
    this.filterNoisy = true;
    this.maxRows = 300;
    this.renderedEventIds = new Set();
  }

  setFilterNoisy(val) {
    this.filterNoisy = val;
    // Re-evaluate visibility of existing rows
    const rows = this.feedList.querySelectorAll(".feed-item");
    rows.forEach((r) => {
      const isNoisy = r.dataset.noisy === "true";
      if (isNoisy) {
        r.classList.toggle("hidden", this.filterNoisy);
      }
    });
  }

  updateMilestones(state) {
    const t0 = state.t0 || 0;
    const { mFault, mGap, mTrigger, mComplete, mClean } = this.mEls;

    // 1. Fault
    if (state.tFault) {
      mFault.chip.classList.add("reached");
      mFault.time.textContent = `+${(state.tFault - t0).toFixed(2)}s`;
    } else {
      mFault.chip.classList.remove("reached");
      mFault.time.textContent = "--";
    }

    // 2. First Gap
    if (state.tFirstGap && state.tFault) {
      mGap.chip.classList.add("reached");
      mGap.time.textContent = `+${(state.tFirstGap - t0).toFixed(2)}s`;
      const detLat = (state.tFirstGap - state.tFault).toFixed(2);
      mGap.delta.textContent = `+${detLat}s (det)`;
    } else {
      mGap.chip.classList.remove("reached");
      mGap.time.textContent = "--";
      mGap.delta.textContent = "";
    }

    // 3. Trigger
    if (state.tTrigger && state.tFault) {
      mTrigger.chip.classList.add("reached");
      mTrigger.time.textContent = `+${(state.tTrigger - t0).toFixed(2)}s`;
      const decLat = (state.tTrigger - state.tFault).toFixed(2);
      mTrigger.delta.textContent = `+${decLat}s (dec)`;
    } else {
      mTrigger.chip.classList.remove("reached");
      mTrigger.time.textContent = "--";
      mTrigger.delta.textContent = "";
    }

    // 4. Complete
    if (state.tComplete && state.tTrigger) {
      mComplete.chip.classList.add("reached");
      mComplete.time.textContent = `+${(state.tComplete - t0).toFixed(2)}s`;
      const appLat = (state.tComplete - state.tTrigger).toFixed(3);
      mComplete.delta.textContent = `+${appLat}s (apply)`;
    } else {
      mComplete.chip.classList.remove("reached");
      mComplete.time.textContent = "--";
      mComplete.delta.textContent = "";
    }

    // 5. Clean
    if (state.tClean && state.tFault) {
      mClean.chip.classList.add("reached", "clean");
      mClean.time.textContent = `+${(state.tClean - t0).toFixed(2)}s`;
      const recTime = (state.tClean - state.tFault).toFixed(2);
      mClean.delta.textContent = `Rec: ${recTime}s`;
    } else {
      mClean.chip.classList.remove("reached", "clean");
      mClean.time.textContent = "--";
      mClean.delta.textContent = "";
    }
  }

  appendEvent(ev, t0) {
    if (!this.feedList || this.renderedEventIds.has(ev.i)) return;
    this.renderedEventIds.add(ev.i);

    const isNoisy = ["LOSS_REPORT_RX", "LOSS_REPORT_SENT", "NACK_SENT", "BAD_WINDOW"].includes(ev.name);
    const isImportant = ["FAULT_ON", "GAP_DETECTED", "REROUTE_TRIGGERED", "REROUTE_COMPLETE", "DONE"].includes(ev.name);

    const row = document.createElement("div");
    row.className = `feed-item ${isImportant ? "important" : ""} ${ev.name === "FAULT_ON" ? "fault" : ""}`;
    row.dataset.noisy = isNoisy ? "true" : "false";

    if (isNoisy && this.filterNoisy) {
      row.classList.add("hidden");
    }

    const relTime = t0 ? `+${Math.max(0, ev.t - t0).toFixed(2)}s` : `${ev.t.toFixed(1)}s`;
    const srcClass = `badge-${ev.src || "sender"}`;

    row.innerHTML = `
      <span class="feed-time">${relTime}</span>
      <span class="feed-badge ${srcClass}">${ev.src || "ev"}</span>
      <span class="feed-event-name">${ev.name}</span>
      <span class="feed-detail">${ev.detail ? escapeHtml(ev.detail) : ""}</span>
    `;

    // Newest on top
    this.feedList.insertBefore(row, this.feedList.firstChild);

    // Cap DOM nodes to maxRows
    while (this.feedList.children.length > this.maxRows) {
      this.feedList.removeChild(this.feedList.lastChild);
    }
  }

  clear() {
    this.renderedEventIds.clear();
    if (this.feedList) this.feedList.innerHTML = "";
  }
}

function escapeHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}
