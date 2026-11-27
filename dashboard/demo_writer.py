#!/usr/bin/env python3
"""demo_writer.py — Generates a contract-correct test run for the live dashboard.

Can run in real-time (live streaming simulation), compressed time (--speed N),
or instant mode (--instant) for replay testing. Requires no Mininet or root access.
"""

import argparse
import csv
import json
import os
import random
import sys
import time
from datetime import datetime

# Default search directories for results
DEFAULT_RESULT_PATHS = ["../backend/results", "../results", "./results", "results"]


def resolve_results_dir(cli_results):
    if cli_results:
        return os.path.abspath(cli_results)
    for p in DEFAULT_RESULT_PATHS:
        if os.path.isdir(p):
            return os.path.abspath(p)
    fallback = os.path.abspath("../backend/results")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def run_demo(results_dir, loss_pct=20.0, mode="full", speed=1.0, instant=False):
    retx_enabled = (mode in ("full", "no_reroute"))
    reroute_enabled = (mode in ("full", "no_retx"))

    now_dt = datetime.now()
    run_id = f"run_{now_dt.strftime('%Y%m%d_%H%M%S')}_loss{int(loss_pct)}_{mode}_t1_demo"
    run_dir = os.path.join(results_dir, run_id)
    os.makedirs(run_dir, exist_ok=True)

    print(f"[demo_writer] Generating {run_id}")
    print(f"[demo_writer] Output: {run_dir}")
    print(f"[demo_writer] Parameters: loss={loss_pct}%, mode={mode}, speed={speed}x, instant={instant}")

    total_packets = 4000
    rate_pps = 100
    window_sec = 0.5
    fault_start_sec = 10.0
    bad_windows_required = 2
    loss_threshold_pct = 10.0
    clean_loss_pct = 1.0

    # 1. Write run_meta.json
    meta = {
        "run_id": run_id,
        "mode": mode,
        "fault_loss_pct": loss_pct,
        "retx_enabled": retx_enabled,
        "reroute_enabled": reroute_enabled,
        "total_packets": total_packets,
        "rate_pps": rate_pps,
        "window_sec": window_sec,
    }
    with open(os.path.join(run_dir, "run_meta.json"), "w", encoding="utf-8") as f:
        json.dump(meta, f, indent=2)

    # Open CSV files for appending
    f_spkt = open(os.path.join(run_dir, "sender_packets.csv"), "w", newline="", encoding="utf-8")
    f_rpkt = open(os.path.join(run_dir, "receiver_packets.csv"), "w", newline="", encoding="utf-8")
    f_sevt = open(os.path.join(run_dir, "sender_events.csv"), "w", newline="", encoding="utf-8")
    f_revt = open(os.path.join(run_dir, "receiver_events.csv"), "w", newline="", encoding="utf-8")
    f_ctrl = open(os.path.join(run_dir, "controller_log.csv"), "w", newline="", encoding="utf-8")
    f_flt = open(os.path.join(run_dir, "fault_log.csv"), "w", newline="", encoding="utf-8")
    f_loss = open(os.path.join(run_dir, "loss_reports.csv"), "w", newline="", encoding="utf-8")

    w_spkt = csv.writer(f_spkt)
    w_rpkt = csv.writer(f_rpkt)
    w_sevt = csv.writer(f_sevt)
    w_revt = csv.writer(f_revt)
    w_ctrl = csv.writer(f_ctrl)
    w_flt = csv.writer(f_flt)
    w_loss = csv.writer(f_loss)

    # Headers
    w_spkt.writerow(["time", "seq", "pkt_type"])
    w_rpkt.writerow(["recv_time", "seq", "pkt_type", "send_time"])
    w_sevt.writerow(["time", "event", "detail"])
    w_revt.writerow(["time", "event", "detail"])
    w_ctrl.writerow(["time", "event", "detail"])
    w_flt.writerow(["time", "event", "detail"])
    w_loss.writerow(["window_start", "window_end", "expected", "received", "loss_pct", "seq_high"])

    for f in (f_spkt, f_rpkt, f_sevt, f_revt, f_ctrl, f_flt, f_loss):
        f.flush()

    # Time tracking
    start_wall = time.time()
    t0 = start_wall + 1.0  # sender start time

    # Controller startup before t0
    w_ctrl.writerow([f"{t0 - 0.8:.6f}", "CONTROLLER_START", ""])
    for dpid in (1, 2, 3, 4):
        w_ctrl.writerow([f"{t0 - 0.6 + dpid * 0.1:.6f}", "SWITCH_CONNECTED", str(dpid)])
    w_ctrl.writerow([f"{t0 - 0.1:.6f}", "READY", ""])
    f_ctrl.flush()

    # Simulation State
    t_fault = t0 + fault_start_sec
    t_reroute_triggered = None
    t_reroute_complete = None
    t_clean = None
    first_gap_logged = False
    rerouted = False
    bad_window_count = 0

    pending_nacks = {}  # seq -> first_seen_time
    delivered_seqs = set()
    total_data_sent = 0
    total_retx_sent = 0
    total_nacks_sent = 0
    first_pass_delivered = 0

    cur_window_start = t0
    cur_window_highest_start = -1
    cur_window_data_received = 0
    cur_window_highest_data = -1

    # Main stream loop: 4000 packets at 100 pps = 40 seconds
    interval = 1.0 / rate_pps
    stream_duration = total_packets / rate_pps

    w_sevt.writerow([f"{t0:.6f}", "START", ""])
    w_revt.writerow([f"{t0 + 0.002:.6f}", "START", ""])
    w_revt.writerow([f"{t0 + 0.004:.6f}", "FIRST_PACKET", ""])
    f_sevt.flush()
    f_revt.flush()

    # Schedule fault injection
    fault_active = False

    def sleep_until(sim_time):
        if instant:
            return
        wall_needed = start_wall + (sim_time - t0) / speed
        now = time.time()
        delay = wall_needed - now
        if delay > 0:
            time.sleep(delay)

    seq = 0
    last_nack_scan = t0
    last_window_boundary = t0

    random.seed(42)  # reproducible simulation

    while seq < total_packets or pending_nacks:
        sim_t = t0 + seq * interval if seq < total_packets else t0 + stream_duration + 0.5
        sleep_until(sim_t)

        # 1. Fault check
        if not fault_active and sim_t >= t_fault:
            fault_active = True
            w_flt.writerow([f"{sim_t:.6f}", "FAULT_ON", str(int(loss_pct))])
            f_flt.flush()

        # 2. Reroute check
        if fault_active and reroute_enabled and not rerouted:
            if bad_window_count >= bad_windows_required:
                rerouted = True
                t_reroute_triggered = sim_t
                w_ctrl.writerow([f"{t_reroute_triggered:.6f}", "REROUTE_TRIGGERED", ""])
                t_reroute_complete = sim_t + 0.015
                w_ctrl.writerow([f"{t_reroute_complete:.6f}", "REROUTE_COMPLETE", ""])
                f_ctrl.flush()

        # 3. Send DATA packet
        if seq < total_packets:
            p_time = sim_t
            w_spkt.writerow([f"{p_time:.6f}", seq, 1])
            total_data_sent += 1
            cur_window_highest_data = seq

            # Determine loss: if fault active and not rerouted
            is_lost = False
            if fault_active and not rerouted:
                if random.random() < (loss_pct / 100.0):
                    is_lost = True

            if is_lost:
                if seq not in pending_nacks and seq not in delivered_seqs:
                    pending_nacks[seq] = p_time
                if not first_gap_logged and sim_t >= t_fault:
                    first_gap_logged = True
                    w_revt.writerow([f"{p_time + 0.01:.6f}", "GAP_DETECTED", f"{seq}-{seq + 2}"])
                    f_revt.flush()
            else:
                recv_time = p_time + 0.002 + random.uniform(0.0, 0.002)
                w_rpkt.writerow([f"{recv_time:.6f}", seq, 1, f"{p_time:.6f}"])
                delivered_seqs.add(seq)
                first_pass_delivered += 1
                cur_window_data_received += 1
                pending_nacks.pop(seq, None)

            seq += 1

        # 4. NACK and Retransmission processing every 0.05s
        if sim_t - last_nack_scan >= 0.05 and retx_enabled:
            last_nack_scan = sim_t
            # Gaps older than 20 ms
            ready_gaps = [s for s, t_seen in pending_nacks.items() if (sim_t - t_seen) >= 0.02]
            if ready_gaps:
                batch = ready_gaps[:200]
                w_revt.writerow([f"{sim_t:.6f}", "NACK_SENT", str(len(batch))])
                f_revt.flush()
                total_nacks_sent += len(batch)

                # Sender answers with RETX ~3 ms later
                retx_time = sim_t + 0.003
                for rseq in batch:
                    w_spkt.writerow([f"{retx_time:.6f}", rseq, 2])
                    total_retx_sent += 1

                    # RETX packet arrival (can be lost if fault active and primary path)
                    retx_lost = (fault_active and not rerouted and (random.random() < loss_pct / 100.0))
                    if not retx_lost:
                        recv_r = retx_time + 0.002
                        w_rpkt.writerow([f"{recv_r:.6f}", rseq, 2, f"{retx_time:.6f}"])
                        delivered_seqs.add(rseq)
                        pending_nacks.pop(rseq, None)
                    else:
                        # Re-schedule gap time for next NACK retry
                        pending_nacks[rseq] = retx_time

                f_spkt.flush()
                f_rpkt.flush()

        # 5. Window Loss Report every 0.5s
        if sim_t - last_window_boundary >= window_sec:
            w_end = cur_window_start + window_sec
            exp = (cur_window_highest_data - cur_window_highest_start) if cur_window_highest_data >= 0 else 0
            if exp <= 0:
                exp = round(rate_pps * window_sec) if seq < total_packets else 0
            rcv = cur_window_data_received
            win_loss = max(0.0, 100.0 * (exp - rcv) / exp) if exp > 0 else 0.0

            w_loss.writerow([f"{cur_window_start:.6f}", f"{w_end:.6f}", exp, rcv, f"{win_loss:.1f}", cur_window_highest_data])
            w_revt.writerow([f"{w_end + 0.001:.6f}", "LOSS_REPORT_SENT", ""])
            w_ctrl.writerow([f"{w_end + 0.002:.6f}", "LOSS_REPORT_RX", f"{win_loss:.1f}"])

            if win_loss > loss_threshold_pct:
                bad_window_count += 1
                w_ctrl.writerow([f"{w_end + 0.003:.6f}", "BAD_WINDOW", str(bad_window_count)])
                if not reroute_enabled and bad_window_count == bad_windows_required:
                    w_ctrl.writerow([f"{w_end + 0.004:.6f}", "REROUTE_SKIPPED", ""])
            else:
                bad_window_count = 0

            # Clean window check after reroute
            if rerouted and t_reroute_complete and w_end > t_reroute_complete:
                if win_loss <= clean_loss_pct and t_clean is None:
                    t_clean = cur_window_start

            f_loss.flush()
            f_revt.flush()
            f_ctrl.flush()

            cur_window_highest_start = cur_window_highest_data
            cur_window_start = w_end
            cur_window_data_received = 0
            last_window_boundary = sim_t

    # Stream end
    t_end = t0 + stream_duration + 0.5
    sleep_until(t_end)

    w_sevt.writerow([f"{t_end:.6f}", "FIN_SENT", ""])
    w_revt.writerow([f"{t_end + 0.005:.6f}", "FIN_RECEIVED", ""])
    w_sevt.writerow([f"{t_end + 0.1:.6f}", "DONE", ""])
    w_revt.writerow([f"{t_end + 0.1:.6f}", "DONE", ""])
    w_flt.writerow([f"{t_end + 0.1:.6f}", "FAULT_OFF", ""])

    for f in (f_spkt, f_rpkt, f_sevt, f_revt, f_ctrl, f_flt, f_loss):
        f.flush()
        f.close()

    # Write summaries
    unique_rec = len(delivered_seqs)
    never_del = total_packets - unique_rec
    eff_loss = (100.0 * never_del / total_packets) if total_packets > 0 else 0.0
    first_loss = (100.0 * (total_packets - first_pass_delivered) / total_packets) if total_packets > 0 else 0.0

    s_summary = {
        "packets_sent": total_data_sent + total_retx_sent,
        "retransmissions": total_retx_sent,
        "nacks_received": total_nacks_sent,
        "start_time": t0,
        "end_time": t_end + 0.1,
        "retx_enabled": retx_enabled,
    }
    with open(os.path.join(run_dir, "sender_summary.json"), "w", encoding="utf-8") as f:
        json.dump(s_summary, f, indent=2)

    r_summary = {
        "total_expected": total_packets,
        "unique_received": unique_rec,
        "first_pass_received": first_pass_delivered,
        "retx_received": unique_rec - first_pass_delivered,
        "duplicates": 0,
        "never_delivered": never_del,
        "first_pass_loss_pct": round(first_loss, 2),
        "effective_loss_pct": round(eff_loss, 2),
        "start_time": t0,
        "end_time": t_end + 0.1,
        "retx_enabled": retx_enabled,
    }
    with open(os.path.join(run_dir, "receiver_summary.json"), "w", encoding="utf-8") as f:
        json.dump(r_summary, f, indent=2)

    # Generate metrics.json via analyze.py if available, or generate synthetic metrics
    analyze_script = None
    for candidate in ["../backend/analyze.py", "../analyze.py"]:
        if os.path.exists(candidate):
            analyze_script = os.path.abspath(candidate)
            break

    analyzed = False
    if analyze_script:
        try:
            import subprocess
            res = subprocess.run([sys.executable, analyze_script, "--run", run_dir], capture_output=True, text=True)
            if res.returncode == 0:
                analyzed = True
                print("[demo_writer] analyze.py ran successfully.")
        except Exception:
            pass

    if not analyzed:
        # Generate contract-compliant metrics.json directly
        t_first_gap = t_fault + 0.01 if first_gap_logged else None
        recovery_time = (t_clean - t_fault) if (t_clean and t_fault) else None
        det_lat = (t_first_gap - t_fault) if (t_first_gap and t_fault) else None
        dec_lat = (t_reroute_triggered - t_fault) if (t_reroute_triggered and t_fault) else None
        app_lat = (t_reroute_complete - t_reroute_triggered) if (t_reroute_complete and t_reroute_triggered) else None

        metrics = {
            "run_id": run_id,
            "mode": mode,
            "fault_loss_pct": loss_pct,
            "t_fault": t_fault,
            "t_first_gap": t_first_gap,
            "t_reroute_triggered": t_reroute_triggered,
            "t_reroute_complete": t_reroute_complete,
            "t_clean": t_clean,
            "detection_latency_s": round(det_lat, 4) if det_lat else None,
            "reroute_decision_latency_s": round(dec_lat, 4) if dec_lat else None,
            "reroute_apply_latency_s": round(app_lat, 4) if app_lat else None,
            "recovery_time_s": round(recovery_time, 4) if recovery_time else None,
            "loss_pre_fault_pct": 0.0,
            "loss_before_recovery_pct": round(loss_pct, 1) if fault_active else 0.0,
            "loss_after_recovery_pct": 0.0 if rerouted else (round(loss_pct, 1) if fault_active else 0.0),
            "effective_loss_pct": round(eff_loss, 2),
            "first_pass_loss_pct": round(first_loss, 2),
            "retransmissions": total_retx_sent,
            "duplicates": 0,
            "mean_latency_ms": 2.1,
            "p95_latency_ms": 3.4,
        }
        with open(os.path.join(run_dir, "metrics.json"), "w", encoding="utf-8") as f:
            json.dump(metrics, f, indent=2)
        print("[demo_writer] metrics.json generated directly.")

    print(f"[demo_writer] Finished demo run: {run_id}")
    return run_id


def main():
    parser = argparse.ArgumentParser(description="SDN Dashboard Demo Writer")
    parser.add_argument("--results", default=None, help="Directory to save run results")
    parser.add_argument("--loss", type=float, default=20.0, help="Injected loss percentage (default: 20)")
    parser.add_argument("--mode", choices=["full", "no_reroute", "no_retx", "none"], default="full", help="Experiment mode")
    parser.add_argument("--speed", type=float, default=1.0, help="Simulation speed multiplier")
    parser.add_argument("--instant", action="store_true", help="Write all files instantly without delay")
    args = parser.parse_args()

    results_dir = resolve_results_dir(args.results)
    run_demo(results_dir, loss_pct=args.loss, mode=args.mode, speed=args.speed, instant=args.instant)


if __name__ == "__main__":
    main()
