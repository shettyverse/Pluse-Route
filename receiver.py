#!/usr/bin/env python3
"""receiver.py — UDP receiver with gap detection, NACK, ACK, loss reports (Person B).

Behaviour (spec 3.6):
  - Bind DATA_PORT, track received seqs / next_expected / highest_seq.
  - Gap = seq below highest_seq not yet received. Log GAP_DETECTED once per range.
  - Every NACK_SCAN_INTERVAL_SEC: NACK gaps older than REORDER_WAIT_SEC and
    not NACKed in the last NACK_RETRY_SEC (batched, max NACK_MAX_SEQS).
  - Send cumulative ACK every ACK_INTERVAL_SEC (and immediately on FIN).
  - On FIN: learn total, treat all missing seqs as gaps, NACK until complete
    or RECEIVER_IDLE_TIMEOUT_SEC without packets.
  - --no-retx: never NACK (still ACK). Exit on FIN or idle timeout.
  - Loss report windows (every REPORT_WINDOW_SEC from first packet to FIN):
    only first-transmission DATA (type 1) counts, not RETX.

Output (spec 3.9): receiver_packets.csv, receiver_events.csv,
                    loss_reports.csv, receiver_summary.json
"""
import argparse
import json
import os
import socket
import struct
import threading
import time

import config
import udp_common as uc

_HDR_UNPACK = struct.Struct(config.HEADER_FMT).unpack_from


class Receiver:
    def __init__(self, bind, outdir, no_retx):
        self._no_retx = no_retx
        self._outdir = outdir
        os.makedirs(outdir, exist_ok=True)

        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._sock.settimeout(0.1)
        self._sock.bind((bind, config.DATA_PORT))

        try:
            self._ctrl_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        except OSError:
            self._ctrl_sock = None

        # State
        self._received = set()          # all seqs received (DATA or RETX)
        self._next_expected = 0         # lowest missing seq
        self._highest_seq = -1          # highest seq of any packet received
        self._highest_data_seq = -1     # highest seq of type-1 DATA only
        self._gaps = {}                 # seq -> [first_seen_mono, last_nack_mono]
        self._total = None              # learned from FIN
        self._fin_received = False
        self._first_packet = False
        self._ctrl_available = True     # controller socket available?

        # Loss-report windows (absolute boundaries from first packet)
        self._window_start = None       # time.time() of window start
        self._window_highest = -1       # highest DATA seq at window start
        self._window_received = 0       # type-1 DATA packets in current window

        # Stats
        self._first_pass = 0            # seqs first received as DATA
        self._retx_recv = 0             # seqs first received as RETX
        self._duplicates = 0
        self._unique_received = 0       # total unique seqs ever received
        self._last_packet_time = None   # time.time() of last packet

        self._start_time = None
        self._end_time = None
        self._sender_ip = None          # learned dynamically from incoming packets
        self._done = threading.Event()
        self._lock = threading.Lock()

        self._pkt_log = uc.CSVLogger(
            os.path.join(outdir, 'receiver_packets.csv'),
            ['recv_time', 'seq', 'pkt_type', 'send_time'])
        self._evt_log = uc.CSVLogger(
            os.path.join(outdir, 'receiver_events.csv'), ['time', 'event', 'detail'])
        self._report_log = uc.CSVLogger(
            os.path.join(outdir, 'loss_reports.csv'),
            ['window_start', 'window_end', 'expected', 'received', 'loss_pct', 'seq_high'])

    # ------------------------------------------------------------------ main
    def run(self):
        self._start_time = time.time()
        self._evt_log.log(self._start_time, 'START', '')

        threading.Thread(target=self._timer_loop, daemon=True).start()

        while not self._done.is_set():
            try:
                data, addr = self._sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            self._sender_ip = addr[0]
            seq, ts, ptype = _HDR_UNPACK(data)
            self._last_packet_time = time.time()

            if ptype == config.PKT_DATA:
                self._on_data(seq, ts)
            elif ptype == config.PKT_RETX:
                self._on_retx(seq, ts)
            elif ptype == config.PKT_FIN:
                self._on_fin(seq)

        self._end_time = time.time()
        self._evt_log.log(self._end_time, 'DONE', '')
        self._write_summary()

    # ---------------------------------------------------------- packet handlers
    def _on_data(self, seq, ts):
        if not self._first_packet:
            self._first_packet = True
            self._evt_log.log(time.time(), 'FIRST_PACKET', '')
            now = time.time()
            self._window_start = now
            self._window_highest = -1

        self._pkt_log.log(time.time(), seq, config.PKT_DATA, ts)
        with self._lock:
            # Check duplicate (already delivered or already buffered out-of-order)
            if seq < self._next_expected or seq in self._received:
                self._duplicates += 1
                return

            if seq == self._next_expected:
                self._next_expected += 1
                while self._next_expected in self._received:
                    self._received.discard(self._next_expected)
                    self._next_expected += 1
            else:
                self._received.add(seq)

            self._first_pass += 1
            self._unique_received += 1
            self._update_gaps(seq)
            if seq > self._highest_data_seq:
                self._highest_data_seq = seq
            self._window_received += 1

            if self._fin_received and self._total is not None and self._unique_received >= self._total:
                self._send_ack()
                self._done.set()

    def _on_retx(self, seq, ts):
        self._pkt_log.log(time.time(), seq, config.PKT_RETX, ts)
        with self._lock:
            # Check duplicate (already delivered or already buffered out-of-order)
            if seq < self._next_expected or seq in self._received:
                self._duplicates += 1
                return

            if seq == self._next_expected:
                self._next_expected += 1
                while self._next_expected in self._received:
                    self._received.discard(self._next_expected)
                    self._next_expected += 1
            else:
                self._received.add(seq)

            self._retx_recv += 1
            self._unique_received += 1
            self._update_gaps(seq)

            if self._fin_received and self._total is not None and self._unique_received >= self._total:
                self._send_ack()
                self._done.set()

    def _on_fin(self, seq):
        self._total = seq
        self._fin_received = True
        self._evt_log.log(time.time(), 'FIN_RECEIVED', '')
        self._send_ack()
        with self._lock:
            self._add_all_missing_as_gaps()
            if self._no_retx or (self._total is not None and self._unique_received >= self._total):
                self._done.set()

    def _update_gaps(self, seq):
        """Update gap tracking after receiving seq. Log GAP_DETECTED once per range."""
        if seq > self._highest_seq:
            gap_start = self._highest_seq + 1
            gap_end = seq - 1
            if gap_start <= gap_end:
                now_mono = time.monotonic()
                for s in range(gap_start, gap_end + 1):
                    self._gaps[s] = [now_mono, 0.0]
                detail = str(gap_start) if gap_start == gap_end else f'{gap_start}-{gap_end}'
                self._evt_log.log(time.time(), 'GAP_DETECTED', detail)
            self._highest_seq = seq
        self._gaps.pop(seq, None)

    def _add_all_missing_as_gaps(self):
        """After FIN: add every missing seq in 0..total-1 as a gap.

        Seqs below _next_expected have already been delivered (they were
        discarded from _received as next_expected advanced), so skip them.
        """
        now_mono = time.monotonic()
        for s in range(self._total):
            if s < self._next_expected or s in self._received or s in self._gaps:
                continue
            self._gaps[s] = [now_mono, 0.0]

    # ------------------------------------------------------------- timer
    def _timer_loop(self):
        ack_interval = config.ACK_INTERVAL_SEC
        nack_interval = config.NACK_SCAN_INTERVAL_SEC
        report_interval = config.REPORT_WINDOW_SEC

        ack_deadline = time.monotonic() + ack_interval
        nack_deadline = time.monotonic() + nack_interval
        report_deadline = None          # set once the first DATA packet arrives

        while not self._done.is_set():
            now_mono = time.monotonic()

            # Arm the loss-report clock on first packet (window_start is set
            # in _on_data the instant the first packet arrives).
            if report_deadline is None and self._first_packet:
                with self._lock:
                    if self._window_start is not None:
                        # Schedule first report one window after first-packet time.
                        # Convert wall-clock window_start to monotonic offset.
                        wall_offset = self._window_start - time.time()
                        report_deadline = (time.monotonic()
                                          + wall_offset
                                          + report_interval)

            if now_mono >= ack_deadline:
                self._send_ack()
                ack_deadline += ack_interval

            if now_mono >= nack_deadline:
                self._scan_nacks()
                nack_deadline += nack_interval

            if report_deadline is not None and now_mono >= report_deadline:
                self._send_loss_report()
                report_deadline += report_interval

            if self._last_packet_time is not None:
                if time.time() - self._last_packet_time > config.RECEIVER_IDLE_TIMEOUT_SEC:
                    self._done.set()
                    return

            deadlines = [ack_deadline, nack_deadline]
            if report_deadline is not None:
                deadlines.append(report_deadline)
            sleep_time = max(0.0, min(deadlines) - time.monotonic())
            time.sleep(min(sleep_time, 0.05))

    # ------------------------------------------------------------- feedback
    def _send_ack(self):
        cum_ack = self._next_expected - 1
        pkt = uc.pack_header(0, config.PKT_ACK) + uc.build_ack(cum_ack)
        target_ip = self._sender_ip if self._sender_ip else config.H1_IP
        try:
            self._sock.sendto(pkt, (target_ip, config.FEEDBACK_PORT))
        except OSError:
            pass

    def _scan_nacks(self):
        if self._no_retx:
            return
        now_mono = time.monotonic()
        to_nack = []
        with self._lock:
            for seq, (first_seen, last_nack) in list(self._gaps.items()):
                if (now_mono - first_seen > config.REORDER_WAIT_SEC and
                        now_mono - last_nack > config.NACK_RETRY_SEC):
                    to_nack.append(seq)
                    self._gaps[seq][1] = now_mono

        if not to_nack:
            return
        target_ip = self._sender_ip if self._sender_ip else config.H1_IP
        for i in range(0, len(to_nack), config.NACK_MAX_SEQS):
            batch = to_nack[i:i + config.NACK_MAX_SEQS]
            pkt = uc.pack_header(0, config.PKT_NACK) + uc.build_nack(batch)
            try:
                self._sock.sendto(pkt, (target_ip, config.FEEDBACK_PORT))
                self._evt_log.log(time.time(), 'NACK_SENT', str(len(batch)))
            except OSError:
                pass

    # --------------------------------------------------------- loss reports
    def _send_loss_report(self):
        with self._lock:
            if self._window_start is None or self._fin_received:
                return
            window_start = self._window_start
            highest_at_end = self._highest_data_seq
            received = self._window_received
            highest_at_start = self._window_highest
            stream_active = self._first_packet and not self._fin_received

            self._window_start += config.REPORT_WINDOW_SEC
            self._window_highest = highest_at_end
            self._window_received = 0

        window_end = window_start + config.REPORT_WINDOW_SEC

        if received == 0 and stream_active:
            expected = round(config.SEND_RATE_PPS * config.REPORT_WINDOW_SEC)
            loss_pct = 100.0
        else:
            expected = highest_at_end - highest_at_start
            if expected <= 0:
                loss_pct = 0.0
            else:
                loss_pct = max(0.0, 100.0 * (expected - received) / expected)

        self._report_log.log(window_start, window_end, expected, received,
                             loss_pct, highest_at_end)
        self._evt_log.log(time.time(), 'LOSS_REPORT_SENT', '')

        report = {
            'type': 'loss_report',
            'window_start': window_start,
            'window_end': window_end,
            'expected': expected,
            'received': received,
            'loss_pct': loss_pct,
            'seq_high': highest_at_end,
        }
        if self._ctrl_sock is not None:
            try:
                self._ctrl_sock.sendto(
                    json.dumps(report).encode('utf-8'),
                    config.CTRL_SOCKET)
            except OSError:
                if self._ctrl_available:
                    self._evt_log.log(time.time(), 'CTRL_SOCKET_UNAVAILABLE', '')
                    self._ctrl_available = False

    # ------------------------------------------------------------ summary
    def _write_summary(self):
        with self._lock:
            total = self._total if self._total is not None else 0
            unique = self._unique_received
            first_pass = self._first_pass
            retx = self._retx_recv
            dups = self._duplicates

        never = total - unique
        first_loss = 100.0 * (total - first_pass) / total if total > 0 else 0.0
        eff_loss = 100.0 * never / total if total > 0 else 0.0

        uc.write_json(os.path.join(self._outdir, 'receiver_summary.json'), {
            'total_expected': total,
            'unique_received': unique,
            'first_pass_received': first_pass,
            'retx_received': retx,
            'duplicates': dups,
            'never_delivered': never,
            'first_pass_loss_pct': first_loss,
            'effective_loss_pct': eff_loss,
            'start_time': self._start_time,
            'end_time': self._end_time,
            'retx_enabled': not self._no_retx,
        })
        self._pkt_log.close()
        self._evt_log.close()
        self._report_log.close()


def main():
    ap = argparse.ArgumentParser(description='UDP receiver with gap detection')
    ap.add_argument('--bind', required=True, help='bind IP address')
    ap.add_argument('--outdir', required=True, help='output directory')
    ap.add_argument('--no-retx', action='store_true', help='disable NACKs')
    args = ap.parse_args()

    receiver = Receiver(args.bind, args.outdir, args.no_retx)
    receiver.run()


if __name__ == '__main__':
    main()
