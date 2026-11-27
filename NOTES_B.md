# NOTES_B — Person B (UDP application)

## What was built
- `udp_common.py` — packet pack/unpack helpers, CSVLogger, write_json (spec 5.1)
- `sender.py` — paced UDP sender with NACK-based retransmission (spec 5.2)
- `receiver.py` — UDP receiver with gap detection, NACK, ACK, loss reports (spec 5.2)
- `test_standalone.py` — Mininet standalone test (spec 5.3)

## Design decisions / assumptions
- **Pacing**: `time.monotonic()` with absolute deadline accumulation — no drift.
  `time.time()` used for all header timestamps and CSV logs.
- **Buffer**: dict of `seq -> payload_bytes` (200 bytes each, ~800 KB for 4000 packets).
  ACK frees all seqs <= cum_ack; NACK retransmits from buffer if still present.
- **RTO (tail-loss safety)**: 0.3 s without any ACK/NACK progress → retransmit lowest
  un-acked seq as RETX. Checked in both the pacing loop and the FIN loop.
- **FIN**: seq = total count (valid data seqs are 0..total-1). Re-sent every
  FIN_RESEND_SEC (0.2 s). Sender exits when cum_ack >= total-1 or FIN_TIMEOUT_SEC
  (5 s) after first FIN.
- **--no-retx sender**: ignores NACKs entirely, sends FIN 5 times 0.1 s apart, exits.
- **Receiver gap tracking**: dict `seq -> [first_seen_monotonic, last_nack_monotonic]`.
  GAP_DETECTED logged once per contiguous gap range discovered (when highest_seq advances).
- **NACK batching**: gaps older than REORDER_WAIT_SEC (0.02 s) and not NACKed in the
  last NACK_RETRY_SEC (0.2 s), batched max NACK_MAX_SEQS (200) per packet.
- **Cumulative ACK**: sent every ACK_INTERVAL_SEC (0.1 s) and immediately on FIN.
  cum_ack = next_expected - 1; 0xFFFFFFFF (-1 as unsigned) means none yet.
- **Loss report windows**: absolute boundaries anchored to first_packet_time, each
  REPORT_WINDOW_SEC (0.5 s) wide. Only type-1 DATA packets counted (not RETX).
  expected = highest_data_seq_at_end - highest_data_seq_at_start (initial -1).
  Special case: received==0 + stream active → expected=round(rate*window), loss=100%.
- **--no-retx receiver**: never sends NACKs, still sends ACKs, exits on FIN or
  idle timeout (RECEIVER_IDLE_TIMEOUT_SEC = 3.0 s).
- **Ctrl socket**: created once at init; if unavailable, CTRL_SOCKET_UNAVAILABLE
  logged once and reports are written to CSV only.

## Known limitations
- Buffer is unbounded (dict grows to at most TOTAL_PACKETS entries).
- NACK scan iterates all gaps each interval — O(gaps) per scan, bounded by window size.
- No fail-back: reroute is one-way per run (by design, spec 3.3).
- test_standalone.py uses a fixed 15-second wait after sender start; adjust if
  TOTAL_PACKETS / SEND_RATE_PPS changes significantly.
- Summaries use time.time() (epoch floats) for start/end times per spec 3.9.

## For the integrator (Person A)
- Both programs create --outdir if missing (os.makedirs exist_ok=True).
- CLI matches spec 3.10 exactly.
- All CSV/JSON files use exact column names and event strings from spec 3.9.
- test_standalone.py requires sudo (Mininet) and runs without any controller.
