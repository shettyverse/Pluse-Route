#!/usr/bin/env python3
"""run_experiment.py — Orchestrates one or many experiment runs.

Must be run as root (Mininet requires it).

Single run example:
    sudo python3 run_experiment.py --loss 20 --mode full --trials 1

Matrix run (loss 5/10/20 × 4 modes × 3 trials):
    sudo python3 run_experiment.py --matrix
"""

import argparse
import csv
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime

import config
import topology
import fault

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

MODES = ["full", "no_reroute", "no_retx", "none"]
MATRIX_LOSSES = [5, 10, 20]
MATRIX_TRIALS = 3
RYU_MANAGER = os.environ.get("RYU_MANAGER", "ryu-manager")

# Duration budget: stream time + headroom
def _timeout_sec(rate_pps: int, count: int) -> float:
    return (count / rate_pps) + 60


# ---------------------------------------------------------------------------
# Helper: write run_meta.json
# ---------------------------------------------------------------------------

def _write_meta(outdir: str, run_id: str, mode: str, loss_pct: float,
                retx: bool, reroute: bool, count: int, rate: int) -> None:
    meta = {
        "run_id": run_id,
        "mode": mode,
        "fault_loss_pct": loss_pct,
        "retx_enabled": retx,
        "reroute_enabled": reroute,
        "total_packets": count,
        "rate_pps": rate,
        "window_sec": config.REPORT_WINDOW_SEC,
    }
    with open(os.path.join(outdir, "run_meta.json"), "w") as f:
        json.dump(meta, f, indent=2)


# ---------------------------------------------------------------------------
# Helper: wait for READY in controller_log.csv
# ---------------------------------------------------------------------------

def _wait_for_ready(outdir: str, timeout: float = 30.0) -> bool:
    """Poll controller_log.csv until a READY event appears or timeout."""
    csv_path = os.path.join(outdir, "controller_log.csv")
    deadline = time.time() + timeout
    while time.time() < deadline:
        if os.path.exists(csv_path):
            with open(csv_path, newline="") as f:
                for row in csv.DictReader(f):
                    if row.get("event") == "READY":
                        return True
        time.sleep(0.5)
    return False


# ---------------------------------------------------------------------------
# Core single-run function
# ---------------------------------------------------------------------------

def run_one(loss_pct: float, mode: str, trial: int,
            rate: int = config.SEND_RATE_PPS,
            count: int = config.TOTAL_PACKETS) -> str:
    """Execute one experiment run.  Returns the run output directory path."""

    # --- Mode flags ---
    retx_enabled   = (mode not in ("no_retx", "none"))
    reroute_enabled = (mode not in ("no_reroute", "none"))

    # --- Create output directory ---
    ts      = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_id  = f"run_{ts}_loss{int(loss_pct)}_{mode}_t{trial}"
    outdir  = os.path.join(config.RESULTS_DIR, run_id)
    os.makedirs(outdir, exist_ok=True)

    _write_meta(outdir, run_id, mode, loss_pct, retx_enabled, reroute_enabled,
                count, rate)

    print(f"\n{'='*60}")
    print(f"[run] Starting  run_id={run_id}")
    print(f"[run]  loss={loss_pct}%  mode={mode}  retx={retx_enabled}"
          f"  reroute={reroute_enabled}  outdir={outdir}")
    print(f"{'='*60}")

    ryu_proc = None
    net      = None

    try:
        # ------------------------------------------------------------------ #
        # Step 1 – Start Ryu controller
        # ------------------------------------------------------------------ #
        ryu_env = os.environ.copy()
        ryu_env["RUN_OUTDIR"]       = outdir
        ryu_env["REROUTE_ENABLED"]  = "1" if reroute_enabled else "0"

        ryu_log_path = os.path.join(outdir, "ryu.log")
        ryu_log_file = open(ryu_log_path, "w")

        controller_script = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "controller.py")
        ryu_proc = subprocess.Popen(
            [RYU_MANAGER, "--ofp-tcp-listen-port", str(config.OF_CONTROLLER_PORT),
             controller_script],
            env=ryu_env,
            stdout=ryu_log_file,
            stderr=ryu_log_file,
        )
        print(f"[run] Ryu started (pid={ryu_proc.pid}), log={ryu_log_path}")

        # ------------------------------------------------------------------ #
        # Step 2 – Build Mininet topology
        # ------------------------------------------------------------------ #
        print("[run] Building Mininet topology …")
        net = topology.build_net()
        h1, h2 = net.get("h1"), net.get("h2")

        # ------------------------------------------------------------------ #
        # Step 3 – Wait for controller READY, then sanity-ping
        # ------------------------------------------------------------------ #
        print("[run] Waiting for controller READY (up to 30 s) …")
        if not _wait_for_ready(outdir, timeout=30):
            raise RuntimeError(
                "Controller did not log READY within 30 s.  "
                "Check ryu.log for errors."
            )
        print("[run] Controller is READY.")

        ping_out = h1.cmd("ping -c 2 -W 2 " + config.H2_IP)
        if "2 received" not in ping_out and "1 received" not in ping_out:
            raise RuntimeError(
                f"Ping h1→h2 failed after READY.\nping output:\n{ping_out}"
            )
        print("[run] Ping h1→h2 OK.")

        # ------------------------------------------------------------------ #
        # Step 4 – Start receiver (h2), then sender (h1)
        # ------------------------------------------------------------------ #
        py = sys.executable   # same python3 that is running this script

        rx_cmd  = [py, "receiver.py", "--bind", config.H2_IP, "--outdir", outdir]
        if not retx_enabled:
            rx_cmd.append("--no-retx")

        tx_args = ["--dst", config.H2_IP, "--outdir", outdir,
                   "--rate", str(rate), "--count", str(count)]
        if not retx_enabled:
            tx_args.append("--no-retx")
        tx_cmd  = [py, "sender.py"] + tx_args

        rx_proc = h2.popen(rx_cmd)
        time.sleep(0.3)   # brief pause so receiver is bound before sender fires
        tx_proc = h1.popen(tx_cmd)

        sender_start = time.time()
        print(f"[run] Sender started at {sender_start:.2f}")

        # ------------------------------------------------------------------ #
        # Step 5 – Inject fault after FAULT_START_SEC
        # ------------------------------------------------------------------ #
        time.sleep(config.FAULT_START_SEC)
        print(f"[run] Injecting fault ({loss_pct}% loss on {config.FAULT_IFACE}) …")
        fault.fault_on(net, loss_pct=loss_pct, outdir=outdir)

        # ------------------------------------------------------------------ #
        # Step 6 – Wait for sender and receiver to exit
        # ------------------------------------------------------------------ #
        timeout = _timeout_sec(rate, count)
        deadline = time.time() + timeout
        print(f"[run] Waiting for sender/receiver to finish (deadline in {timeout:.0f} s) …")

        tx_done = rx_done = False
        while time.time() < deadline:
            if not tx_done and tx_proc.poll() is not None:
                tx_done = True
                print(f"[run] Sender exited (rc={tx_proc.returncode})")
            if not rx_done and rx_proc.poll() is not None:
                rx_done = True
                print(f"[run] Receiver exited (rc={rx_proc.returncode})")
            if tx_done and rx_done:
                break
            time.sleep(1)

        if not tx_done:
            print("[run] WARNING: sender timed out; terminating.")
            tx_proc.terminate()
        if not rx_done:
            print("[run] WARNING: receiver timed out; terminating.")
            rx_proc.terminate()

        # Give processes a moment to flush their logs
        time.sleep(0.5)

    finally:
        # ------------------------------------------------------------------ #
        # Step 7 – Cleanup (always runs)
        # ------------------------------------------------------------------ #
        try:
            if net:
                fault.fault_off(net, outdir=outdir)
        except Exception as e:
            print(f"[run] fault_off error (ignored): {e}")

        try:
            if net:
                net.stop()
                print("[run] Mininet stopped.")
        except Exception as e:
            print(f"[run] net.stop() error (ignored): {e}")

        if ryu_proc and ryu_proc.poll() is None:
            print("[run] Terminating Ryu …")
            ryu_proc.send_signal(signal.SIGINT)
            try:
                ryu_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                ryu_proc.kill()
            print("[run] Ryu terminated.")

        try:
            ryu_log_file.close()
        except Exception:
            pass

        # Mininet residual cleanup
        os.system("sudo mn -c > /dev/null 2>&1")
        print("[run] mn -c cleanup done.")

    # ------------------------------------------------------------------------ #
    # Step 8 – Run analysis
    # ------------------------------------------------------------------------ #
    print(f"[run] Running analyze.py on {outdir} …")
    analyze_result = subprocess.run(
        [sys.executable, "analyze.py", "--run", outdir],
        capture_output=True, text=True
    )
    if analyze_result.returncode != 0:
        print(f"[run] WARNING: analyze.py returned {analyze_result.returncode}")
        print(analyze_result.stderr)
    else:
        print("[run] Analysis complete.")

    print(f"[run] Done.  Results in: {outdir}\n")
    return outdir


# ---------------------------------------------------------------------------
# Matrix run
# ---------------------------------------------------------------------------

def run_matrix(rate: int = config.SEND_RATE_PPS,
               count: int = config.TOTAL_PACKETS) -> None:
    """Run the full test matrix: losses × modes × trials."""
    failed = []
    for loss in MATRIX_LOSSES:
        for mode in MODES:
            for trial in range(1, MATRIX_TRIALS + 1):
                try:
                    run_one(loss, mode, trial, rate=rate, count=count)
                except Exception as exc:
                    msg = f"loss={loss} mode={mode} trial={trial}: {exc}"
                    print(f"[matrix] ERROR — {msg}")
                    failed.append(msg)
                # Brief pause between runs to let OVS / ports settle
                time.sleep(3)

    if failed:
        print("\n[matrix] The following runs failed:")
        for f in failed:
            print(f"  {f}")
    else:
        print("\n[matrix] All runs completed successfully.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Run UDP SDN experiments.")
    p.add_argument("--loss",   type=float, default=config.FAULT_LOSS_PCT,
                   help="Loss percentage to inject (default %(default)s)")
    p.add_argument("--mode",   choices=MODES, default="full",
                   help="Experiment mode (default %(default)s)")
    p.add_argument("--trials", type=int, default=1,
                   help="Number of trials for this loss/mode (default %(default)s)")
    p.add_argument("--matrix", action="store_true",
                   help="Run the full loss×mode×3-trial matrix (overrides other flags)")
    p.add_argument("--rate",   type=int, default=config.SEND_RATE_PPS,
                   help="Packets per second (default %(default)s)")
    p.add_argument("--count",  type=int, default=config.TOTAL_PACKETS,
                   help="Total packets to send (default %(default)s)")
    return p


def main() -> None:
    args = _parser().parse_args()

    if os.geteuid() != 0:
        sys.exit("Error: run_experiment.py must be run as root (sudo).")

    os.makedirs(config.RESULTS_DIR, exist_ok=True)

    if args.matrix:
        run_matrix(rate=args.rate, count=args.count)
    else:
        for trial in range(1, args.trials + 1):
            run_one(args.loss, args.mode, trial, rate=args.rate, count=args.count)

        # After all trials for a single loss/mode, offer a compare plot
        if args.trials > 1:
            subprocess.run(
                [sys.executable, "analyze.py", "--compare", config.RESULTS_DIR]
            )


if __name__ == "__main__":
    main()
