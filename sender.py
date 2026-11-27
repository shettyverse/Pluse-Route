#!/usr/bin/env python3
"""sender.py — paced UDP sender with NACK-based retransmission (Person B).

Behaviour (spec 3.6):
  - Send TOTAL_PACKETS DATA packets at SEND_RATE_PPS (monotonic-clock paced).
  - Buffer every unacked packet; on NACK retransmit as RETX; on ACK free seqs <= cum_ack.
  - After last DATA: send FIN, re-send every FIN_RESEND_SEC. If no progress for
    RTO (0.3 s), retransmit the lowest un-acked seq (tail-loss safety).
  - Finish when cum_ack == total-1 or FIN_TIMEOUT_SEC after the first FIN.
  - --no-retx: ignore NACKs, send FIN 5 times 0.1 s apart, exit.

Output (spec 3.9): sender_packets.csv, sender_events.csv, sender_summary.json
"""
import argparse
import os
import socket
import struct
import threading
import time

import config
import udp_common as uc

# Pre-compute struct packer for the header (single format, faster than struct.pack each time)
_HDR_PACK = struct.Struct(config.HEADER_FMT).pack


class Sender:
    def __init__(self, dst, outdir, rate, count, no_retx):
        self.dst = dst
        self._outdir = outdir
        self._rate = rate
        self.count = count
        self.no_retx = no_retx
        os.makedirs(outdir, exist_ok=True)

        self._data_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._fb_sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._fb_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self._fb_sock.settimeout(0.1)
        self._fb_sock.bind(('0.0.0.0', config.FEEDBACK_PORT))

        # Pre-build all DATA packets once — avoids per-packet struct.pack + time.time()
        self._data_pkts = [None] * count
        base_ts = time.time()
        for i in range(count):
            self._data_pkts[i] = _HDR_PACK(i, base_ts + i / rate, config.PKT_DATA) + \
                                 b'\x00' * config.PAYLOAD_SIZE
        self._buffer = {}          # seq -> payload bytes (unacked only)
        self._cum_ack = -1         # highest seq with all <= it acked
        self._nacks_received = 0
        self._retransmissions = 0
        self._packets_sent = 0
        self._last_progress = 0.0  # monotonic time of last ACK/NACK
        self._done = threading.Event()
        self._lock = threading.Lock()

        self._start_time = None
        self._end_time = None

        self._pkt_log = uc.CSVLogger(
            os.path.join(outdir, 'sender_packets.csv'), ['time', 'seq', 'pkt_type'])
        self._evt_log = uc.CSVLogger(
            os.path.join(outdir, 'sender_events.csv'), ['time', 'event', 'detail'])

    # ------------------------------------------------------------------ main
    def run(self):
        self._start_time = time.time()
        self._last_progress = time.monotonic()
        self._evt_log.log(time.time(), 'START', '')

        threading.Thread(target=self._feedback_loop, daemon=True).start()

        self._pace_and_send()
        self._send_fin_and_wait()

        self._end_time = time.time()
        self._evt_log.log(self._end_time, 'DONE', '')
        self._write_summary()

    # ------------------------------------------------------------- send DATA
    def _pace_and_send(self):
        interval = 1.0 / self._rate
        next_send = time.monotonic()

        for seq in range(self.count):
            self._data_sock.sendto(self._data_pkts[seq], (self.dst, config.DATA_PORT))
            self._buffer[seq] = self._data_pkts[seq]
            self._packets_sent += 1
            self._pkt_log.log(time.time(), seq, config.PKT_DATA)

            next_send += interval
            delay = next_send - time.monotonic()
            if delay > 0:
                time.sleep(delay)

            self._check_rto()

    # ---------------------------------------------------------------- FIN
    def _send_fin_and_wait(self):
        fin_pkt = uc.build_fin(self.count)

        if self.no_retx:
            # --no-retx: send FIN 5 times 0.1 s apart, then exit
            for _ in range(5):
                self._data_sock.sendto(fin_pkt, (self.dst, config.DATA_PORT))
                time.sleep(0.1)
            self._evt_log.log(time.time(), 'FIN_SENT', '')
            return

        # Normal mode: send FIN, re-send every FIN_RESEND_SEC
        self._data_sock.sendto(fin_pkt, (self.dst, config.DATA_PORT))
        self._evt_log.log(time.time(), 'FIN_SENT', '')
        fin_time = time.time()

        while not self._done.is_set():
            with self._lock:
                fully_acked = self._cum_ack >= self.count - 1
            if fully_acked:
                break
            if time.time() - fin_time > config.FIN_TIMEOUT_SEC:
                break
            self._data_sock.sendto(fin_pkt, (self.dst, config.DATA_PORT))
            self._check_rto()
            time.sleep(config.FIN_RESEND_SEC)

        self._done.set()

    # ------------------------------------------------------------ feedback
    def _feedback_loop(self):
        while not self._done.is_set():
            try:
                data, _ = self._fb_sock.recvfrom(4096)
            except socket.timeout:
                continue
            except OSError:
                break

            try:
                seq, ts, ptype, body = uc.unpack_header(data)
            except struct.error:
                continue

            if ptype == config.PKT_NACK:
                if self.no_retx:
                    continue
                missing = uc.parse_nack(body)
                self._on_nack(missing)
            elif ptype == config.PKT_ACK:
                cum_ack = uc.parse_ack(body)
                self._on_ack(cum_ack)

    def _on_ack(self, cum_ack):
        with self._lock:
            self._last_progress = time.monotonic()
            if cum_ack < 0 or cum_ack == 0xFFFFFFFF:
                return
            for s in list(self._buffer):
                if s <= cum_ack:
                    del self._buffer[s]
            if cum_ack > self._cum_ack:
                self._cum_ack = cum_ack

    def _on_nack(self, missing):
        self._nacks_received += 1
        with self._lock:
            self._last_progress = time.monotonic()
            for s in missing:
                if s in self._buffer:
                    # Build RETX in-place: copy DATA packet, change type byte at offset 12
                    pkt = bytearray(self._data_pkts[s])
                    pkt[12] = config.PKT_RETX
                    self._data_sock.sendto(pkt, (self.dst, config.DATA_PORT))
                    self._retransmissions += 1
                    self._pkt_log.log(time.time(), s, config.PKT_RETX)

    # ---------------------------------------------------------------- RTO
    def _check_rto(self):
        """Tail-loss safety: if no progress for 0.3 s, retransmit lowest un-acked."""
        now = time.monotonic()
        with self._lock:
            if now - self._last_progress < 0.3:
                return
            lowest = self._cum_ack + 1
            if lowest >= self.count or lowest not in self._buffer:
                return
            payload = self._buffer[lowest]
            self._last_progress = now

        pkt = bytearray(self._data_pkts[lowest])
        pkt[12] = config.PKT_RETX
        self._data_sock.sendto(pkt, (self.dst, config.DATA_PORT))
        with self._lock:
            self._retransmissions += 1
        self._pkt_log.log(time.time(), lowest, config.PKT_RETX)

    # ------------------------------------------------------------ summary
    def _write_summary(self):
        uc.write_json(os.path.join(self._outdir, 'sender_summary.json'), {
            'packets_sent': self._packets_sent,
            'retransmissions': self._retransmissions,
            'nacks_received': self._nacks_received,
            'start_time': self._start_time,
            'end_time': self._end_time,
            'retx_enabled': not self.no_retx,
        })
        self._pkt_log.close()
        self._evt_log.close()


def main():
    ap = argparse.ArgumentParser(description='UDP sender with retransmission')
    ap.add_argument('--dst', required=True, help='destination IP')
    ap.add_argument('--outdir', required=True, help='output directory')
    ap.add_argument('--rate', type=int, default=config.SEND_RATE_PPS)
    ap.add_argument('--count', type=int, default=config.TOTAL_PACKETS)
    ap.add_argument('--no-retx', action='store_true', help='disable retransmission')
    args = ap.parse_args()

    sender = Sender(args.dst, args.outdir, args.rate, args.count, args.no_retx)
    sender.run()


if __name__ == '__main__':
    main()
