#!/usr/bin/env python3
"""server.py — Python stdlib HTTP + SSE server for the Live SDN / UDP Loss-Recovery Dashboard.

Features:
- Live tailing of results/<run_dir> CSV and JSON files (every 100ms)
- Normalized event generation and sequential event ID indexing
- Server-Sent Events (SSE) streaming at /api/stream
- Replay JSON endpoint at /api/events
- Static file serving (HTML, CSS, JS, run artifacts) with path-traversal protection
- Python 3 standard library only (no external dependencies)
"""

import argparse
import csv
import io
import json
import os
import posixpath
import select
import subprocess
import sys
import threading
import time
import urllib.parse
from http.server import HTTPServer, SimpleHTTPRequestHandler, ThreadingHTTPServer

# Default search directories for results
DEFAULT_RESULT_PATHS = ["../backend/results", "../results", "./results", "results"]

# Configuration defaults matching config.py
DEFAULT_CONFIG = {
    "H1_IP": "10.0.0.1",
    "H2_IP": "10.0.0.2",
    "DATA_PORT": 5000,
    "FEEDBACK_PORT": 5001,
    "OF_CONTROLLER_PORT": 6653,
    "CTRL_SOCKET": "/tmp/sdn_loss_report.sock",
    "HEADER_FMT": "!IdB",
    "PKT_DATA": 1,
    "PKT_RETX": 2,
    "PKT_NACK": 3,
    "PKT_ACK": 4,
    "PKT_FIN": 5,
    "PAYLOAD_SIZE": 200,
    "SEND_RATE_PPS": 100,
    "TOTAL_PACKETS": 4000,
    "ACK_INTERVAL_SEC": 0.1,
    "NACK_SCAN_INTERVAL_SEC": 0.05,
    "REORDER_WAIT_SEC": 0.02,
    "NACK_RETRY_SEC": 0.2,
    "NACK_MAX_SEQS": 200,
    "FIN_RESEND_SEC": 0.2,
    "FIN_TIMEOUT_SEC": 5.0,
    "RECEIVER_IDLE_TIMEOUT_SEC": 3.0,
    "REPORT_WINDOW_SEC": 0.5,
    "LOSS_THRESHOLD_PCT": 10.0,
    "BAD_WINDOWS_REQUIRED": 2,
    "CLEAN_LOSS_PCT": 1.0,
    "FAULT_START_SEC": 10,
    "FAULT_LOSS_PCT": 20,
    "FAULT_IFACE": "s1-eth2",
}


def load_backend_config():
    """Try to import constants from config.py in parent directories."""
    conf = dict(DEFAULT_CONFIG)
    for p in ["../backend", "..", "."]:
        abs_p = os.path.abspath(p)
        cfg_file = os.path.join(abs_p, "config.py")
        if os.path.exists(cfg_file):
            try:
                sys.path.insert(0, abs_p)
                import config as b_cfg  # type: ignore

                for k in DEFAULT_CONFIG:
                    if hasattr(b_cfg, k):
                        conf[k] = getattr(b_cfg, k)
                break
            except Exception:
                pass
    return conf


class RunTailer:
    """Tails one experiment run directory and produces normalized event objects."""

    def __init__(self, run_dir):
        self.run_dir = run_dir
        self.run_id = os.path.basename(run_dir)
        self.lock = threading.Lock()
        self.events = []  # list of dicts with key 'i'
        self.next_id = 0
        self.meta = None
        self.metrics = None
        self.finished = False

        # File reading state: file_name -> (byte_offset, leftover_str, header_skipped)
        self.file_states = {}

        # Initial check
        self._poll_files()

    def _poll_files(self):
        with self.lock:
            if not os.path.exists(self.run_dir):
                return

            # Check metadata
            if self.meta is None:
                meta_path = os.path.join(self.run_dir, "run_meta.json")
                if os.path.exists(meta_path):
                    try:
                        with open(meta_path, "r", encoding="utf-8") as f:
                            self.meta = json.load(f)
                    except Exception:
                        pass

            # Check metrics
            if self.metrics is None:
                metrics_path = os.path.join(self.run_dir, "metrics.json")
                if os.path.exists(metrics_path):
                    try:
                        with open(metrics_path, "r", encoding="utf-8") as f:
                            self.metrics = json.load(f)
                    except Exception:
                        pass

            # Read new lines from CSV files
            new_events = []

            # 1. sender_packets.csv: time,seq,pkt_type
            new_events.extend(self._read_csv_lines(
                "sender_packets.csv",
                lambda row: {
                    "t": float(row[0]),
                    "k": "pkt_sent",
                    "seq": int(row[1]),
                    "pt": "RETX" if row[2] == "2" else "DATA",
                } if len(row) >= 3 else None
            ))

            # 2. receiver_packets.csv: recv_time,seq,pkt_type,send_time
            new_events.extend(self._read_csv_lines(
                "receiver_packets.csv",
                lambda row: {
                    "t": float(row[0]),
                    "k": "pkt_recv",
                    "seq": int(row[1]),
                    "pt": "RETX" if row[2] == "2" else "DATA",
                    "ts": float(row[3]),
                } if len(row) >= 4 else None
            ))

            # 3. loss_reports.csv: window_start,window_end,expected,received,loss_pct,seq_high
            new_events.extend(self._read_csv_lines(
                "loss_reports.csv",
                lambda row: {
                    "t": float(row[1]),
                    "k": "loss",
                    "ws": float(row[0]),
                    "we": float(row[1]),
                    "exp": int(float(row[2])),
                    "rcv": int(float(row[3])),
                    "pct": float(row[4]),
                    "hi": int(float(row[5])),
                } if len(row) >= 6 else None
            ))

            # 4. Event files
            event_sources = [
                ("sender_events.csv", "sender"),
                ("receiver_events.csv", "receiver"),
                ("controller_log.csv", "controller"),
                ("fault_log.csv", "fault"),
            ]
            for fname, src in event_sources:
                new_events.extend(self._read_csv_lines(
                    fname,
                    lambda row, s=src: {
                        "t": float(row[0]),
                        "k": "ev",
                        "src": s,
                        "name": row[1],
                        "detail": row[2] if len(row) > 2 else "",
                    } if len(row) >= 2 else None
                ))

            if new_events:
                # Sort new events chronologically by t
                new_events.sort(key=lambda ev: ev["t"])
                for ev in new_events:
                    ev["i"] = self.next_id
                    self.next_id += 1
                    self.events.append(ev)

            # Check if finished
            if not self.finished:
                if self.metrics is not None:
                    self.finished = True
                else:
                    s_done = any(e.get("k") == "ev" and e.get("src") == "sender" and e.get("name") == "DONE" for e in self.events)
                    r_done = any(e.get("k") == "ev" and e.get("src") == "receiver" and e.get("name") == "DONE" for e in self.events)
                    if s_done and r_done:
                        self.finished = True

    def _read_csv_lines(self, filename, parser_fn):
        filepath = os.path.join(self.run_dir, filename)
        if not os.path.exists(filepath):
            return []

        offset, leftover, header_skipped = self.file_states.get(filename, (0, b"", False))
        if not isinstance(leftover, bytes):
            leftover = b""

        try:
            file_size = os.path.getsize(filepath)
            if file_size <= offset:
                return []

            with open(filepath, "rb") as f:
                f.seek(offset)
                chunk = f.read()

            if not chunk:
                return []

            data = leftover + chunk
            raw_lines = data.split(b"\n")
            if not data.endswith(b"\n"):
                new_leftover = raw_lines.pop()
            else:
                new_leftover = b""
                if raw_lines and raw_lines[-1] == b"":
                    raw_lines.pop()

            parsed_events = []
            for raw_line in raw_lines:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                if not header_skipped:
                    header_skipped = True
                    continue
                try:
                    row = next(csv.reader([line]))
                    ev = parser_fn(row)
                    if ev is not None:
                        # Validate timestamp is reasonable epoch time
                        if ev.get("t", 0) > 1e8:
                            parsed_events.append(ev)
                except Exception:
                    continue

            new_offset = offset + len(chunk) - len(new_leftover)
            self.file_states[filename] = (new_offset, new_leftover, header_skipped)
            return parsed_events

        except Exception:
            return []

    def poll(self):
        self._poll_files()

    def get_events_after(self, after_id):
        with self.lock:
            if after_id < 0:
                return list(self.events), self.next_id, self.finished
            start_idx = len(self.events)
            for idx, ev in enumerate(self.events):
                if ev["i"] > after_id:
                    start_idx = idx
                    break
            return self.events[start_idx:], self.next_id, self.finished


class DashboardManager:
    """Monitors runs, maintains active tailers, and handles run list."""

    def __init__(self, results_dir, allow_run=False):
        self.results_dir = os.path.abspath(results_dir)
        self.allow_run = allow_run
        self.tailers = {}  # run_id -> RunTailer
        self.lock = threading.Lock()
        self.config_data = load_backend_config()

        self.stop_event = threading.Event()
        self.thread = threading.Thread(target=self._poll_loop, daemon=True)
        self.thread.start()

    def _poll_loop(self):
        while not self.stop_event.is_set():
            try:
                self._poll_all()
            except Exception:
                pass
            time.sleep(0.1)

    def _poll_all(self):
        with self.lock:
            active_tailers = list(self.tailers.values())
        for tailer in active_tailers:
            tailer.poll()

    def get_latest_run_id(self):
        runs = self.list_runs()
        if runs:
            return runs[0]["id"]
        return None

    def list_runs(self):
        if not os.path.isdir(self.results_dir):
            return []
        items = []
        try:
            for entry in os.scandir(self.results_dir):
                if entry.is_dir() and entry.name.startswith("run_"):
                    run_path = entry.path
                    meta = None
                    meta_p = os.path.join(run_path, "run_meta.json")
                    if os.path.exists(meta_p):
                        try:
                            with open(meta_p, "r", encoding="utf-8") as f:
                                meta = json.load(f)
                        except Exception:
                            pass

                    has_metrics = os.path.exists(os.path.join(run_path, "metrics.json"))
                    s_events = os.path.exists(os.path.join(run_path, "sender_events.csv"))
                    r_events = os.path.exists(os.path.join(run_path, "receiver_events.csv"))

                    status = "running"
                    if has_metrics:
                        status = "finished"
                    elif s_events and r_events:
                        try:
                            with open(os.path.join(run_path, "sender_events.csv"), "r") as sf, \
                                 open(os.path.join(run_path, "receiver_events.csv"), "r") as rf:
                                if "DONE" in sf.read() and "DONE" in rf.read():
                                    status = "finished"
                        except Exception:
                            pass

                    mtime = entry.stat().st_mtime
                    items.append({
                        "id": entry.name,
                        "mtime": mtime,
                        "meta": meta,
                        "status": status,
                        "has_metrics": has_metrics,
                    })
        except Exception:
            pass

        items.sort(key=lambda x: x["id"], reverse=True)
        return items

    def get_tailer(self, run_id):
        with self.lock:
            if run_id not in self.tailers:
                run_path = os.path.join(self.results_dir, run_id)
                self.tailers[run_id] = RunTailer(run_path)
            return self.tailers[run_id]


class DashboardRequestHandler(SimpleHTTPRequestHandler):
    """Custom HTTP handler serving dashboard static assets and API routes."""

    manager: DashboardManager = None  # type: ignore

    def __init__(self, *args, **kwargs):
        self.static_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
        super().__init__(*args, directory=self.static_dir, **kwargs)

    def log_message(self, format, *args):
        if args and str(args[0]).startswith("GET /static") and "200" in str(args[1]):
            return
        super().log_message(format, *args)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        query = urllib.parse.parse_qs(parsed.query)

        if path == "/api/config":
            return self._serve_json(self.manager.config_data)

        if path == "/api/runs":
            runs = self.manager.list_runs()
            return self._serve_json(runs)

        if path == "/api/events":
            run_id = query.get("run", [None])[0]
            if not run_id or run_id == "latest":
                run_id = self.manager.get_latest_run_id()

            if not run_id:
                return self._serve_json({"events": [], "next": 0, "finished": True})

            after_id = int(query.get("after", [-1])[0])
            if after_id == -1:
                run_path = os.path.join(self.manager.results_dir, run_id)
                tailer = RunTailer(run_path)
                with self.manager.lock:
                    self.manager.tailers[run_id] = tailer
            else:
                tailer = self.manager.get_tailer(run_id)
            tailer.poll()
            evs, next_id, finished = tailer.get_events_after(after_id)
            return self._serve_json({
                "run_id": run_id,
                "meta": tailer.meta,
                "events": evs,
                "next": next_id,
                "finished": finished,
            })

        if path == "/api/stream":
            return self._handle_sse_stream(query)

        if path == "/api/compare":
            return self._handle_compare()

        if path.startswith("/runs/"):
            return self._serve_run_file(path)

        if path == "/" or path == "":
            self.path = "/index.html"
            return super().do_GET()

        return super().do_GET()

    def end_headers(self):
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        self.send_header("Pragma", "no-cache")
        self.send_header("Expires", "0")
        super().end_headers()

    def _serve_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_run_file(self, req_path):
        parts = req_path.strip("/").split("/")
        if len(parts) < 3:
            self.send_error(404, "File not found")
            return

        run_id = parts[1]
        subpath = "/".join(parts[2:])

        run_dir = os.path.join(self.manager.results_dir, run_id)
        target_file = os.path.abspath(os.path.join(run_dir, subpath))

        if not target_file.startswith(os.path.abspath(run_dir) + os.sep) and target_file != os.path.abspath(run_dir):
            self.send_error(403, "Access denied")
            return

        if not os.path.exists(target_file) or os.path.isdir(target_file):
            self.send_error(404, "File not found")
            return

        ext = os.path.splitext(target_file)[1].lower()
        mime_types = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".json": "application/json",
            ".csv": "text/csv",
            ".txt": "text/plain",
        }
        content_type = mime_types.get(ext, "application/octet-stream")

        try:
            with open(target_file, "rb") as f:
                content = f.read()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except Exception as e:
            self.send_error(500, f"Error reading file: {e}")

    def _handle_compare(self):
        comp_csv = os.path.join(self.manager.results_dir, "comparison.csv")
        if os.path.exists(comp_csv):
            try:
                rows = []
                with open(comp_csv, "r", encoding="utf-8") as f:
                    for row in csv.DictReader(f):
                        rows.append(row)
                return self._serve_json(rows)
            except Exception:
                pass

        aggregated = []
        for run in self.manager.list_runs():
            rpath = os.path.join(self.manager.results_dir, run["id"], "metrics.json")
            if os.path.exists(rpath):
                try:
                    with open(rpath, "r", encoding="utf-8") as f:
                        aggregated.append(json.load(f))
                except Exception:
                    pass
        return self._serve_json(aggregated)

    def _handle_sse_stream(self, query):
        requested_run = query.get("run", ["latest"])[0]
        follow_latest = (requested_run == "latest")

        target_run_id = self.manager.get_latest_run_id() if follow_latest else requested_run
        if not target_run_id:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "keep-alive")
            self.end_headers()
            self._write_sse("ping", {})
            return

        after_id = int(query.get("after", [-1])[0])

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        tailer = self.manager.get_tailer(target_run_id)

        tailer.poll()
        self._write_sse("meta", {"id": target_run_id, "meta": tailer.meta})

        metrics_sent = False
        last_ping = time.time()

        try:
            while True:
                time.sleep(0.1)
                tailer.poll()

                if follow_latest:
                    latest_id = self.manager.get_latest_run_id()
                    if latest_id and latest_id != target_run_id:
                        self._write_sse("newrun", {"id": latest_id})
                        break

                evs, next_id, finished = tailer.get_events_after(after_id)
                if evs:
                    chunk_size = 2000
                    for c_start in range(0, len(evs), chunk_size):
                        chunk = evs[c_start:c_start + chunk_size]
                        last_chunk_id = chunk[-1]["i"]
                        self._write_sse("batch", {
                            "events": chunk,
                            "next": last_chunk_id,
                            "server_time": time.time(),
                            "finished": finished if (c_start + chunk_size >= len(evs)) else False,
                        })
                    after_id = next_id - 1

                if not metrics_sent and tailer.metrics is not None:
                    self._write_sse("metrics", tailer.metrics)
                    metrics_sent = True

                if time.time() - last_ping > 15.0:
                    self._write_sse("ping", {})
                    last_ping = time.time()

        except (BrokenPipeError, ConnectionResetError):
            pass

    def _write_sse(self, event_name, data):
        payload = f"event: {event_name}\ndata: {json.dumps(data)}\n\n"
        self.wfile.write(payload.encode("utf-8"))
        self.wfile.flush()

    def do_POST(self):
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/api/start" and self.manager.allow_run:
            content_length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(content_length).decode("utf-8")
            try:
                params = json.loads(body)
                loss = float(params.get("loss", 20))
                mode = str(params.get("mode", "full"))

                exp_script = None
                for candidate in ["../backend/run_experiment.py", "../run_experiment.py"]:
                    if os.path.exists(candidate):
                        exp_script = os.path.abspath(candidate)
                        break

                if not exp_script:
                    return self._serve_json({"error": "run_experiment.py not found"}, 500)

                cmd = ["sudo", sys.executable, exp_script, "--loss", str(loss), "--mode", mode, "--trials", "1"]
                subprocess.Popen(cmd)
                return self._serve_json({"status": "started", "cmd": " ".join(cmd)})
            except Exception as e:
                return self._serve_json({"error": str(e)}, 400)

        self.send_error(404, "Endpoint not found")


def resolve_results_dir(cli_results):
    if cli_results:
        return os.path.abspath(cli_results)
    for p in DEFAULT_RESULT_PATHS:
        if os.path.isdir(p):
            return os.path.abspath(p)
    fallback = os.path.abspath("../backend/results")
    os.makedirs(fallback, exist_ok=True)
    return fallback


def main():
    parser = argparse.ArgumentParser(description="SDN Loss Recovery Dashboard Server")
    parser.add_argument("--results", default=None, help="Path to results directory")
    parser.add_argument("--port", type=int, default=8080, help="HTTP port (default: 8080)")
    parser.add_argument("--host", default="0.0.0.0", help="HTTP host (default: 0.0.0.0)")
    parser.add_argument("--allow-run", action="store_true", help="Allow triggering experiments from UI")
    args = parser.parse_args()

    results_path = resolve_results_dir(args.results)
    os.makedirs(results_path, exist_ok=True)

    manager = DashboardManager(results_path, allow_run=args.allow_run)
    DashboardRequestHandler.manager = manager

    server_address = (args.host, args.port)
    httpd = ThreadingHTTPServer(server_address, DashboardRequestHandler)

    url = f"http://{'localhost' if args.host == '0.0.0.0' else args.host}:{args.port}"
    print(f"Live Dashboard running at {url}")
    print(f"Monitoring results from: {results_path}")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down dashboard server...")
    finally:
        manager.stop_event.set()
        httpd.server_close()


if __name__ == "__main__":
    main()
