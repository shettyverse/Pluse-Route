# NOTES_C — Person C (SDN controller)

## What was built
- `controller.py` — Ryu app (OpenFlow 1.3) implementing spec 3.3 / 3.7 / 3.8,
  with the exact log events and CSV columns from 3.9.
- `fake_reporter.py` — the CLI from spec 6.2 for testing the controller
  without the UDP app.

## Design decisions / assumptions
- Switch registration happens on `EventOFPStateChange` in `CONFIG_DISPATCHER`;
  `SWITCH_CONNECTED` is logged once per dpid. Flow rules are installed only
  when dpids 1–4 are all present; `READY` is logged right after the flow-mods
  are queued.
- The Unix datagram socket (`CTRL_SOCKET`) is created with
  `ryu.lib.hub.socket` (an eventlet green socket) so `recv()` yields
  cooperatively to the Ryu event loop; falls back to `eventlet.green.socket`
  if `hub.socket` does not exist. A stale socket file is removed first, then
  `chmod 0o666` (spec 3.7).
- A window is **bad** only when `loss_pct > LOSS_THRESHOLD_PCT` (strictly
  greater). The consecutive counter resets on any good window.
- `REROUTE_SKIPPED` is logged once per bad-window episode — the moment the
  consecutive count reaches `BAD_WINDOWS_REQUIRED`. Further consecutive bad
  windows do not re-log it. With `REROUTE_ENABLED=1` the reroute itself fires
  exactly once per run (`rerouted` flag).
- Barrier confirmation is tracked as the set {1, 4}; `REROUTE_COMPLETE` is
  logged when both `OFPBarrierReply` messages arrive. Barrier requests are
  queued after the flow-mods on the same send queue (FIFO), so the barrier
  guarantees the new rules are installed before `REROUTE_COMPLETE`.
- `loss_pct` is written to the CSV as the received value (after float
  conversion). All event strings match spec 3.9 exactly.

## Known limitations
- No fail-back: reroute is one-way per run (by design, spec 3.3).
- If a switch disconnects and reconnects mid-run it loses its flows; the
  controller does not re-install them (`rules_installed` stays set). This does
  not happen in the normal `run_experiment.py` flow.
- `REROUTE_COMPLETE` relies on the barrier replies arriving; there is no
  timeout. Over the OpenFlow/TCP connection this is reliable, but a dropped
  connection would leave the log without `REROUTE_COMPLETE`.
- Malformed JSON, or a report missing/invalid `loss_pct`, is silently dropped
  (no `LOSS_REPORT_RX` row) — the crash-safety requirement from 6.4.
- The controller never installs a table-miss rule; unmatched packets (e.g.
  ARP) are dropped. This is correct because static ARP is configured on the
  hosts (spec 3.2).

## For the integrator (Person A)
- `controller.py` imports `config.py` from the same folder — keep that file
  unchanged (spec 3.4).
- Start it exactly as in spec 3.10:
  `RUN_OUTDIR=DIR REROUTE_ENABLED=1 ryu-manager --ofp-tcp-listen-port 6653 controller.py`
- The runner polls `controller_log.csv` for `READY`; the file is flushed after
  every row, so polling works.
- Env vars: `RUN_OUTDIR` (default `.`), `REROUTE_ENABLED` (default `1`).
- To verify the reroute took effect, check
  `sudo ovs-ofctl -O OpenFlow13 dump-flows s1` — the `in_port=1,ip,nw_dst=10.0.0.2`
  rule must now output port 3, and `dump-flows s3` counters must increase.
