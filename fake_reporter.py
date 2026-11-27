#!/usr/bin/env python3
"""fake_reporter.py — send fake loss reports to the controller (Person C testing).

Sends JSON loss reports (spec 3.7) to CTRL_SOCKET so controller.py can be
tested without the UDP application.

Usage:
    python3 fake_reporter.py --loss 30 --count 6 --interval 0.5
    python3 fake_reporter.py --loss 30 --count 6 --interval 0.5 \
        --then-loss 0 --then-count 4
"""
import argparse
import json
import os
import socket
import time

import config


def main():
    ap = argparse.ArgumentParser(description="Send fake loss reports to the "
                                             "SDN controller.")
    ap.add_argument("--loss", type=float, required=True,
                    help="loss_pct for the first phase")
    ap.add_argument("--count", type=int, required=True,
                    help="number of reports in the first phase")
    ap.add_argument("--interval", type=float, default=config.REPORT_WINDOW_SEC,
                    help="seconds between reports (default: REPORT_WINDOW_SEC)")
    ap.add_argument("--then-loss", type=float, default=None,
                    help="loss_pct for an optional second phase")
    ap.add_argument("--then-count", type=int, default=0,
                    help="number of reports in the second phase (default: 0)")
    args = ap.parse_args()

    if not os.path.exists(config.CTRL_SOCKET):
        print(f"ERROR: {config.CTRL_SOCKET} not found — is the controller "
              f"running?")
        return 1

    sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    expected = round(config.SEND_RATE_PPS * config.REPORT_WINDOW_SEC)

    phases = [(args.loss, args.count)]
    if args.then_loss is not None and args.then_count > 0:
        phases.append((args.then_loss, args.then_count))

    t = time.time()
    seq_high = 0

    try:
        for loss_pct, count in phases:
            for _ in range(count):
                received = round(expected * (1.0 - loss_pct / 100.0))
                report = {
                    "type": "loss_report",
                    "window_start": t,
                    "window_end": t + args.interval,
                    "expected": expected,
                    "received": received,
                    "loss_pct": loss_pct,
                    "seq_high": seq_high,
                }
                sock.sendto(json.dumps(report).encode("utf-8"),
                            config.CTRL_SOCKET)
                print(json.dumps(report))
                seq_high += expected
                t += args.interval
                time.sleep(args.interval)
    finally:
        sock.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
