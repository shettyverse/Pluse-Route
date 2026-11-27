#!/usr/bin/env python3
"""udp_common.py — shared packet helpers for the UDP loss-recovery app (Person B).

All functions import constants from config.py; nothing is hard-coded.
"""
import csv
import json
import struct
import threading
import time

import config

HEADER_SIZE = struct.calcsize(config.HEADER_FMT)  # 13 bytes


def pack_header(seq, ptype, ts=None):
    """Pack a 13-byte header: uint32 seq, double timestamp, uint8 ptype."""
    if ts is None:
        ts = time.time()
    return struct.pack(config.HEADER_FMT, seq, ts, ptype)


def unpack_header(data):
    """Unpack header -> (seq, ts, ptype, body). Body is the remaining bytes."""
    seq, ts, ptype = struct.unpack(config.HEADER_FMT, data[:HEADER_SIZE])
    return seq, ts, ptype, data[HEADER_SIZE:]


def build_nack(seqs):
    """Build NACK body: !H count then count x !I missing seqs."""
    return struct.pack('!H', len(seqs)) + b''.join(
        struct.pack('!I', s) for s in seqs)


def parse_nack(body):
    """Parse NACK body -> list of missing seqs."""
    count = struct.unpack('!H', body[:2])[0]
    return [struct.unpack('!I', body[i:i + 4])[0]
            for i in range(2, 2 + 4 * count, 4)]


def build_ack(cum_ack):
    """Build ACK body: !I cum_ack. 0xFFFFFFFF means 'none yet'."""
    return struct.pack('!I', 0xFFFFFFFF if cum_ack < 0 else (cum_ack & 0xFFFFFFFF))


def parse_ack(body):
    """Parse ACK body -> cum_ack. Returns -1 if body is 0xFFFFFFFF ('none yet')."""
    ack = struct.unpack('!I', body[:4])[0]
    return -1 if ack == 0xFFFFFFFF else ack


def build_fin(total):
    """FIN packet: header with seq=total, ptype=PKT_FIN, no body."""
    return pack_header(total, config.PKT_FIN)


def build_data(seq, ptype):
    """Build a DATA or RETX packet: header + PAYLOAD_SIZE bytes of padding.

    Uses time.time() as the send timestamp.  Pass ptype=PKT_DATA for original
    transmissions, PKT_RETX for retransmissions.
    """
    return pack_header(seq, ptype) + b'\x00' * config.PAYLOAD_SIZE


def write_json(path, d):
    """Write dict as JSON to path."""
    with open(path, 'w') as f:
        json.dump(d, f)


class CSVLogger:
    """Thread-safe CSV logger. Flushes after every row (runner polls files)."""

    def __init__(self, path, header):
        self._fp = open(path, 'w', newline='')
        self._w = csv.writer(self._fp)
        self._w.writerow(header)
        self._fp.flush()
        self._lock = threading.Lock()

    def log(self, *row):
        """Write one row and flush immediately."""
        with self._lock:
            self._w.writerow(row)
            self._fp.flush()

    def close(self):
        """Close the underlying file."""
        with self._lock:
            self._fp.close()
