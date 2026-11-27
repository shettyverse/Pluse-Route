#!/usr/bin/env python3
"""analyze.py — Compute metrics and produce plots for one or all runs.

Single run:
    python3 analyze.py --run results/<run_dir>

Comparison over all runs:
    python3 analyze.py --compare results/
"""

import argparse
import csv
import json
import os
import sys
from collections import defaultdict

import config

# Optional: pandas for convenience; fall back to plain csv if absent.
try:
    import pandas as pd
    HAS_PANDAS = True
except ImportError:
    HAS_PANDAS = False

try:
    os.environ.setdefault("MPLCONFIGDIR", "/tmp/matplotlib_cache")
    import matplotlib
    matplotlib.use("Agg")   # no display needed; avoids Tk errors
    import matplotlib.pyplot as plt
    HAS_MPL = True
except ImportError:
    HAS_MPL = False
    print("[analyze] WARNING: matplotlib not found; plots will not be generated.")


# ---------------------------------------------------------------------------
# Helpers: reading CSV / JSON logs
# ---------------------------------------------------------------------------

def _read_csv(path: str) -> list:
    """Return list of dicts from a CSV; empty list if file missing."""
    if not os.path.exists(path):
        return []
    with open(path, newline="") as f:
        return list(csv.DictReader(f))


def _read_json(path: str) -> dict:
    """Return dict from JSON file; empty dict if missing."""
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        return json.load(f)


def _float(val, default=None):
    """Safe float cast."""
    try:
        return float(val)
    except (TypeError, ValueError):
        return default


def _event_time(events: list, name: str, after: float = 0.0):
    """First event row matching name with time > after.  Returns float or None."""
    for row in events:
        t = _float(row.get("time"))
        if t is None:
            continue
        if row.get("event") == name and t > after:
            return t
    return None


# ---------------------------------------------------------------------------
# Phase labelling for loss_timeline.csv
# ---------------------------------------------------------------------------

def _phase(window_start: float, t_fault, t_clean) -> str:
    if t_fault is None or window_start < t_fault:
        return "pre_fault"
    if t_clean is not None and window_start >= t_clean:
        return "after_reroute"
    return "fault_unrecovered"


# ---------------------------------------------------------------------------
# Single-run analysis
# ---------------------------------------------------------------------------

def analyze_run(run_dir: str) -> dict:
    """Analyze one run directory.  Writes output files and returns metrics dict."""

    # ---- Load all logs ---- #
    sender_pkts   = _read_csv(os.path.join(run_dir, "sender_packets.csv"))
    sender_evts   = _read_csv(os.path.join(run_dir, "sender_events.csv"))
    recv_pkts     = _read_csv(os.path.join(run_dir, "receiver_packets.csv"))
    recv_evts     = _read_csv(os.path.join(run_dir, "receiver_events.csv"))
    loss_rpts     = _read_csv(os.path.join(run_dir, "loss_reports.csv"))
    ctrl_evts     = _read_csv(os.path.join(run_dir, "controller_log.csv"))
    fault_evts    = _read_csv(os.path.join(run_dir, "fault_log.csv"))
    run_meta      = _read_json(os.path.join(run_dir, "run_meta.json"))
    sender_sum    = _read_json(os.path.join(run_dir, "sender_summary.json"))
    recv_sum      = _read_json(os.path.join(run_dir, "receiver_summary.json"))

    # ---- Key timestamps ---- #
    t_fault = _event_time(fault_evts, "FAULT_ON")
    t_first_gap = _event_time(recv_evts, "GAP_DETECTED",
                              after=(t_fault if t_fault else 0))
    t_reroute_triggered = _event_time(ctrl_evts, "REROUTE_TRIGGERED")
    t_reroute_complete  = _event_time(ctrl_evts, "REROUTE_COMPLETE")

    # t_clean: first window_start of two consecutive windows with loss_pct <= CLEAN_LOSS_PCT
    # after t_reroute_complete (or end of run if no reroute).
    t_clean = None
    if loss_rpts:
        # Find the first pair of consecutive windows with loss <= CLEAN after reroute
        after_reroute_anchor = t_reroute_complete if t_reroute_complete else None
        streak = 0
        first_clean_ws = None
        for row in loss_rpts:
            ws  = _float(row.get("window_start"))
            lp  = _float(row.get("loss_pct"), default=100.0)
            if ws is None:
                continue
            if after_reroute_anchor and ws < after_reroute_anchor:
                streak = 0
                first_clean_ws = None
                continue
            if lp <= config.CLEAN_LOSS_PCT:
                streak += 1
                if streak == 1:
                    first_clean_ws = ws
                if streak >= 2:
                    t_clean = first_clean_ws
                    break
            else:
                streak = 0
                first_clean_ws = None

    # ---- Loss per phase ---- #
    def _mean_loss_between(t_start, t_end):
        """Mean loss_pct of windows whose start falls in [t_start, t_end)."""
        vals = []
        for row in loss_rpts:
            ws = _float(row.get("window_start"))
            lp = _float(row.get("loss_pct"))
            if ws is None or lp is None:
                continue
            lo = t_start if t_start is not None else -1e18
            hi = t_end   if t_end   is not None else  1e18
            if lo <= ws < hi:
                vals.append(lp)
        return (sum(vals) / len(vals)) if vals else None

    t_run_end = _event_time(recv_evts, "DONE")
    loss_pre_fault_pct         = _mean_loss_between(None, t_fault)
    loss_before_recovery_pct   = _mean_loss_between(
        t_fault, t_reroute_complete if t_reroute_complete else t_run_end
    )
    loss_after_recovery_pct    = _mean_loss_between(t_clean, t_run_end)

    # ---- Latencies / recovery time ---- #
    def _diff(a, b):
        return round(a - b, 6) if (a is not None and b is not None) else None

    detection_latency_s         = _diff(t_first_gap, t_fault)
    reroute_decision_latency_s  = _diff(t_reroute_triggered, t_fault)
    reroute_apply_latency_s     = _diff(t_reroute_complete, t_reroute_triggered)
    recovery_time_s             = _diff(t_clean, t_fault)

    # ---- Per-packet latency (recv_time - send_time, first arrival per seq) ---- #
    mean_latency_ms = None
    p95_latency_ms  = None
    if recv_pkts:
        seen = {}   # seq -> recv_time for first-arrival only
        for row in recv_pkts:
            seq      = row.get("seq")
            recv_t   = _float(row.get("recv_time"))
            send_t   = _float(row.get("send_time"))
            if seq is None or recv_t is None or send_t is None:
                continue
            if seq not in seen:
                seen[seq] = (recv_t - send_t) * 1000   # convert to ms
        if seen:
            lats = sorted(seen.values())
            mean_latency_ms = round(sum(lats) / len(lats), 3)
            p95_idx = int(len(lats) * 0.95)
            p95_latency_ms  = round(lats[p95_idx], 3)

    # ---- Build metrics dict ---- #
    metrics = {
        "run_id":    run_meta.get("run_id"),
        "mode":      run_meta.get("mode"),
        "fault_loss_pct": run_meta.get("fault_loss_pct"),

        "t_fault":               t_fault,
        "t_first_gap":           t_first_gap,
        "t_reroute_triggered":   t_reroute_triggered,
        "t_reroute_complete":    t_reroute_complete,
        "t_clean":               t_clean,

        "detection_latency_s":          detection_latency_s,
        "reroute_decision_latency_s":   reroute_decision_latency_s,
        "reroute_apply_latency_s":      reroute_apply_latency_s,
        "recovery_time_s":              recovery_time_s,

        "loss_pre_fault_pct":         loss_pre_fault_pct,
        "loss_before_recovery_pct":   loss_before_recovery_pct,
        "loss_after_recovery_pct":    loss_after_recovery_pct,

        "effective_loss_pct":    recv_sum.get("effective_loss_pct"),
        "first_pass_loss_pct":   recv_sum.get("first_pass_loss_pct"),
        "retransmissions":       sender_sum.get("retransmissions"),
        "duplicates":            recv_sum.get("duplicates"),

        "mean_latency_ms":  mean_latency_ms,
        "p95_latency_ms":   p95_latency_ms,
    }

    # ---- Write metrics.json ---- #
    metrics_path = os.path.join(run_dir, "metrics.json")
    with open(metrics_path, "w") as f:
        json.dump(metrics, f, indent=2)
    print(f"[analyze] metrics.json written to {metrics_path}")

    # ---- Write loss_timeline.csv ---- #
    timeline_path = os.path.join(run_dir, "loss_timeline.csv")
    with open(timeline_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["window_start", "window_end", "loss_pct", "phase"])
        for row in loss_rpts:
            ws = _float(row.get("window_start"))
            we = _float(row.get("window_end"))
            lp = _float(row.get("loss_pct"))
            if ws is None:
                continue
            w.writerow([ws, we, lp, _phase(ws, t_fault, t_clean)])
    print(f"[analyze] loss_timeline.csv written to {timeline_path}")

    # ---- Plot: loss over time ---- #
    if HAS_MPL:
        _plot_loss_over_time(run_dir, loss_rpts, metrics, run_meta)

    return metrics


# ---------------------------------------------------------------------------
# Plot helpers
# ---------------------------------------------------------------------------

def _plot_loss_over_time(run_dir: str, loss_rpts: list,
                         metrics: dict, run_meta: dict) -> None:
    """Line plot of loss_pct per window vs time-since-run-start."""
    if not loss_rpts:
        print("[analyze] No loss report data; skipping plot.")
        return

    t0 = _float(loss_rpts[0].get("window_start"))
    if t0 is None:
        return

    times = []
    losses = []
    for row in loss_rpts:
        ws = _float(row.get("window_start"))
        lp = _float(row.get("loss_pct"))
        if ws is not None and lp is not None:
            times.append(ws - t0)
            losses.append(lp)

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(times, losses, color="steelblue", linewidth=1.5, label="Loss %")
    ax.fill_between(times, 0, losses, alpha=0.2, color="steelblue")

    # Vertical marker lines for key events
    vlines = [
        ("t_fault",             "r",  "Fault ON"),
        ("t_first_gap",         "m",  "First gap"),
        ("t_reroute_triggered", "darkorange", "Reroute triggered"),
        ("t_reroute_complete",  "g",  "Reroute complete"),
        ("t_clean",             "limegreen", "Clean"),
    ]
    for key, color, label in vlines:
        t_val = metrics.get(key)
        if t_val is not None:
            ax.axvline(x=t_val - t0, color=color, linestyle="--",
                       linewidth=1.2, label=label)

    # Threshold line
    ax.axhline(y=config.LOSS_THRESHOLD_PCT, color="gray", linestyle=":",
               linewidth=1, label=f"Threshold ({config.LOSS_THRESHOLD_PCT}%)")

    ax.set_xlabel("Time since first window start (s)")
    ax.set_ylabel("Loss (%)")
    title = (f"Loss over time — mode={run_meta.get('mode', '?')}"
             f"  fault={run_meta.get('fault_loss_pct', '?')}%")
    ax.set_title(title)
    ax.legend(loc="upper right", fontsize=8)
    ax.set_ylim(bottom=0)
    ax.grid(True, alpha=0.3)

    plt.tight_layout()
    plot_path = os.path.join(run_dir, "loss_over_time.png")
    plt.savefig(plot_path, dpi=150)
    plt.close(fig)
    print(f"[analyze] loss_over_time.png written to {plot_path}")


# ---------------------------------------------------------------------------
# Compare mode
# ---------------------------------------------------------------------------

def _load_all_metrics(results_dir: str) -> list:
    """Walk results_dir and collect every metrics.json."""
    all_m = []
    for entry in sorted(os.scandir(results_dir), key=lambda e: e.name):
        if not entry.is_dir():
            continue
        mp = os.path.join(entry.path, "metrics.json")
        if os.path.exists(mp):
            all_m.append(_read_json(mp))
    return all_m


def analyze_compare(results_dir: str) -> None:
    """Compare all runs: produce comparison.csv and bar charts."""
    all_m = _load_all_metrics(results_dir)
    if not all_m:
        print("[analyze] No metrics.json files found under", results_dir)
        return

    # Write comparison.csv
    keys = list(all_m[0].keys())
    comp_path = os.path.join(results_dir, "comparison.csv")
    with open(comp_path, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys, extrasaction="ignore")
        w.writeheader()
        w.writerows(all_m)
    print(f"[analyze] comparison.csv written to {comp_path}")

    if not HAS_MPL:
        return

    # ---- Bar chart 1: mean recovery_time_s per loss level ---- #
    _bar_chart_recovery(all_m, results_dir)

    # ---- Bar chart 2: loss before vs after recovery, per mode ---- #
    _bar_chart_loss_compare(all_m, results_dir)

    # ---- Bar chart 3: effective loss with vs without retransmission ---- #
    _bar_chart_effective_loss(all_m, results_dir)


def _group(all_m: list, group_key: str, value_key: str):
    """Group metrics by group_key and collect (mean, std) of value_key per group."""
    import statistics
    groups = defaultdict(list)
    for m in all_m:
        g = m.get(group_key)
        v = m.get(value_key)
        if g is not None and v is not None:
            groups[g].append(float(v))
    labels, means, stds = [], [], []
    for g in sorted(groups, key=lambda x: str(x)):
        vals = groups[g]
        labels.append(str(g))
        means.append(statistics.mean(vals))
        stds.append(statistics.stdev(vals) if len(vals) > 1 else 0.0)
    return labels, means, stds


def _bar_chart_recovery(all_m: list, results_dir: str) -> None:
    labels, means, stds = _group(all_m, "fault_loss_pct", "recovery_time_s")
    if not labels:
        return
    fig, ax = plt.subplots()
    ax.bar(labels, means, yerr=stds, capsize=5, color="cornflowerblue")
    ax.set_xlabel("Injected loss (%)")
    ax.set_ylabel("Mean recovery time (s)")
    ax.set_title("Mean recovery time vs injected loss level")
    plt.tight_layout()
    p = os.path.join(results_dir, "compare_recovery_time.png")
    plt.savefig(p, dpi=150)
    plt.close(fig)
    print(f"[analyze] compare_recovery_time.png written to {p}")


def _bar_chart_loss_compare(all_m: list, results_dir: str) -> None:
    modes = sorted({m.get("mode") for m in all_m if m.get("mode")})
    x = range(len(modes))
    before_means, before_stds = [], []
    after_means,  after_stds  = [], []
    for mode in modes:
        vals_b = [float(m["loss_before_recovery_pct"])
                  for m in all_m if m.get("mode") == mode
                  and m.get("loss_before_recovery_pct") is not None]
        vals_a = [float(m["loss_after_recovery_pct"])
                  for m in all_m if m.get("mode") == mode
                  and m.get("loss_after_recovery_pct") is not None]
        import statistics
        before_means.append(statistics.mean(vals_b) if vals_b else 0)
        before_stds.append(statistics.stdev(vals_b) if len(vals_b) > 1 else 0)
        after_means.append(statistics.mean(vals_a) if vals_a else 0)
        after_stds.append(statistics.stdev(vals_a) if len(vals_a) > 1 else 0)

    w = 0.35
    fig, ax = plt.subplots()
    xs = list(range(len(modes)))
    ax.bar([i - w/2 for i in xs], before_means, width=w, yerr=before_stds,
           capsize=4, label="Before recovery", color="tomato")
    ax.bar([i + w/2 for i in xs], after_means,  width=w, yerr=after_stds,
           capsize=4, label="After recovery",  color="mediumseagreen")
    ax.set_xticks(xs)
    ax.set_xticklabels(modes)
    ax.set_ylabel("Mean loss (%)")
    ax.set_title("Loss before vs after recovery by mode")
    ax.legend()
    plt.tight_layout()
    p = os.path.join(results_dir, "compare_loss_before_after.png")
    plt.savefig(p, dpi=150)
    plt.close(fig)
    print(f"[analyze] compare_loss_before_after.png written to {p}")


def _bar_chart_effective_loss(all_m: list, results_dir: str) -> None:
    """Effective loss with retx (full/no_reroute) vs without (no_retx/none)."""
    import statistics
    with_retx    = [float(m["effective_loss_pct"]) for m in all_m
                    if m.get("mode") in ("full", "no_reroute")
                    and m.get("effective_loss_pct") is not None]
    without_retx = [float(m["effective_loss_pct"]) for m in all_m
                    if m.get("mode") in ("no_retx", "none")
                    and m.get("effective_loss_pct") is not None]

    groups  = ["With retx", "Without retx"]
    means   = [statistics.mean(with_retx)    if with_retx    else 0,
               statistics.mean(without_retx) if without_retx else 0]
    stds    = [statistics.stdev(with_retx)    if len(with_retx)    > 1 else 0,
               statistics.stdev(without_retx) if len(without_retx) > 1 else 0]

    fig, ax = plt.subplots()
    ax.bar(groups, means, yerr=stds, capsize=5, color=["steelblue", "salmon"])
    ax.set_ylabel("Effective loss (%)")
    ax.set_title("Effective loss: retransmission enabled vs disabled")
    plt.tight_layout()
    p = os.path.join(results_dir, "compare_effective_loss.png")
    plt.savefig(p, dpi=150)
    plt.close(fig)
    print(f"[analyze] compare_effective_loss.png written to {p}")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Analyze experiment results.")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--run",     metavar="RUN_DIR",
                   help="Analyze a single run directory.")
    g.add_argument("--compare", metavar="RESULTS_DIR",
                   help="Compare all runs under a results directory.")
    return p


def main() -> None:
    args = _parser().parse_args()
    if args.run:
        if not os.path.isdir(args.run):
            sys.exit(f"Error: {args.run!r} is not a directory.")
        metrics = analyze_run(args.run)
        print("[analyze] Key metrics:")
        for k in ("recovery_time_s", "detection_latency_s",
                  "reroute_decision_latency_s", "reroute_apply_latency_s",
                  "effective_loss_pct", "first_pass_loss_pct"):
            print(f"  {k:35s} = {metrics.get(k)}")
    else:
        if not os.path.isdir(args.compare):
            sys.exit(f"Error: {args.compare!r} is not a directory.")
        analyze_compare(args.compare)


if __name__ == "__main__":
    main()
