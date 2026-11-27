#!/usr/bin/env python3
"""fault.py — Fault injection via tc netem on the primary link interface.

Can be used as a library (imported by run_experiment.py) or as a standalone
script inside the Mininet CLI.

Usage as script (from Mininet CLI):
    py fault.fault_on(net, loss_pct=20, outdir="/tmp/ftest")
    py fault.fault_off(net, outdir="/tmp/ftest")
"""
import csv
import os
import time

import config


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------

def _log(outdir: str, event: str, detail: str = "") -> None:
    """Append one row to fault_log.csv in outdir. Creates file/header if needed."""
    os.makedirs(outdir, exist_ok=True)
    path = os.path.join(outdir, "fault_log.csv")
    write_header = not os.path.exists(path)
    with open(path, "a", newline="") as f:
        w = csv.writer(f)
        if write_header:
            w.writerow(["time", "event", "detail"])
        w.writerow([time.time(), event, detail])
        f.flush()


def _run_tc(net, cmd: str) -> str:
    """Run a tc command on s1 and return the output."""
    s1 = net.get("s1")
    return s1.cmd(cmd)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def fault_on(net, loss_pct: float = config.FAULT_LOSS_PCT, outdir: str = ".") -> None:
    """Inject packet loss on FAULT_IFACE using tc netem.

    Uses 'change' if a qdisc already exists, otherwise 'add'.
    Logs FAULT_ON immediately after the tc command returns.
    """
    iface = config.FAULT_IFACE

    # Try 'add' first; if a qdisc exists, fall back to 'change'.
    result = _run_tc(net, f"tc qdisc add dev {iface} root netem loss {loss_pct}%")
    if "RTNETLINK answers: File exists" in result or "already exists" in result:
        _run_tc(net, f"tc qdisc change dev {iface} root netem loss {loss_pct}%")

    # Timestamp is logged AFTER the tc command returns (spec §4.1)
    _log(outdir, "FAULT_ON", str(loss_pct))
    print(f"[fault] FAULT_ON  iface={iface}  loss={loss_pct}%")


def fault_off(net, outdir: str = ".") -> None:
    """Remove the tc qdisc from FAULT_IFACE. Ignores errors if none present.

    Logs FAULT_OFF immediately after the tc command returns.
    """
    iface = config.FAULT_IFACE
    _run_tc(net, f"tc qdisc del dev {iface} root")   # ignore error output

    _log(outdir, "FAULT_OFF", "")
    print(f"[fault] FAULT_OFF iface={iface}")


# ---------------------------------------------------------------------------
# Standalone test helper (run from project root, not Mininet CLI)
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    import argparse
    import sys

    print("fault.py is a library.  Import it from run_experiment.py or use it")
    print("inside the Mininet CLI: py fault.fault_on(net, 20, '/tmp/ftest')")
    sys.exit(0)
