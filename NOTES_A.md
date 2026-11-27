# NOTES_A.md — Person A (Integrator) Assumptions, Deviations & Known Limitations

## Assumptions

1. **Ryu binary path**: `ryu-manager` is on `$PATH` by default.
   Override with `export RYU_MANAGER=/path/to/ryu-manager` before running.

2. **Root required**: `run_experiment.py` and `topology.py` require `sudo`.
   `analyze.py` and `fault.py` (as library) do not.

3. **`controller.py` location**: `run_experiment.py` resolves `controller.py`
   relative to its own `__file__`, so all project files must be in the same
   directory (or on `PYTHONPATH`).

4. **`fault.py` as pure library**: The spec says it should be "usable as a
   script in the Mininet CLI context where practical". The `__main__` block
   only prints a usage hint because the only useful Mininet CLI access is via
   `py fault.fault_on(net, ...)` (interactive). A standalone non-Mininet
   interface would require a running network object, so this is impractical.

5. **tc netem availability**: Assumes the Linux kernel's `netem` module is
   loaded (`lsmod | grep sch_netem`). On bare Ubuntu 20.04/22.04 it is loaded
   by default.

6. **`mn -c` cleanup**: `run_experiment.py` calls `os.system("sudo mn -c")`
   after every run. This is intentional—it clears OVS bridges even if Mininet
   didn't stop cleanly. It will also kill any other Mininet instance running
   concurrently on the same machine.

7. **analyze.py import errors**: If matplotlib or pandas are not installed,
   `analyze.py` degrades gracefully—it still writes `metrics.json` and
   `loss_timeline.csv`; only the PNG plots are skipped.

8. **Window start for `t_clean`**: The spec says t_clean is "the start of the
   first report window after t_reroute_complete with loss_pct ≤ CLEAN_LOSS_PCT
   followed by another such window". Implemented as: first window_start where
   a run of 2 consecutive ≤ CLEAN_LOSS_PCT windows begins, ignoring all
   windows that started before t_reroute_complete.

9. **Receiver "DONE" event**: Used as `t_run_end` for computing
   `loss_after_recovery_pct`. If the receiver does not log DONE, the end of
   the loss_reports list is used implicitly.

10. **Parallel runs**: `run_matrix` runs trials sequentially (never parallel)
    to avoid Mininet/OVS port conflicts. A 3-second sleep is added between
    runs for OVS settling.

## Deviations from spec

- None. The spec is followed exactly for all file names, event strings, CSV
  column names, JSON keys, CLI flags, and constants.

## Known limitations / future work

- **No retry on Ryu startup failure**: If Ryu crashes on start (e.g. port in
  use), the experiment fails with an error message. Retry logic could be added.
  Workaround: run `sudo fuser -k 6653/tcp` before starting.

- **`--compare` auto-run**: `run_experiment.py` only calls `--compare` when
  `--trials > 1` for a single loss/mode run. After `--matrix`, it does not
  auto-run compare. Run `python3 analyze.py --compare results/` manually.

- **Frontend placeholder**: The frontend described at the end of the spec is
  not implemented here. The machine-readable outputs (metrics.json,
  loss_timeline.csv, PNGs) are ready for it.

- **`fault.py` `replace` approach**: Uses `tc qdisc add` first and falls back
  to `tc qdisc change` if the qdisc already exists. The alternative is always
  using `change` which requires a prior `add`; the chosen approach is safer.

- **h1-eth0 port numbering**: Mininet uses `port1=0` for `h1` in `addLink`,
  so the host interface is `h1-eth0`. The spec explicitly lists this as
  `h1-eth0`. The switch side of the link is `s1 port 1` (Mininet
  auto-numbers from 1 for switch ports).

## Integration & Debugging Log (Person B & C Integration)

1. **`0xFFFFFFFF` ("none yet") ACK bug in `sender.py` / `udp_common.py`**:
   - Issue: When receiver sent initial cumulative ACK `0xFFFFFFFF` (-1) before first packet arrival, sender interpreted `cum_ack` as integer 4294967295. This prematurely wiped the retransmission buffer and stopped retransmissions.
   - Fix: `parse_ack()` maps `0xFFFFFFFF` to `-1`, and `sender.py` guards `_on_ack()` against `cum_ack < 0 or cum_ack == 0xFFFFFFFF`.

2. **Duplicate counting & out-of-order tracking in `receiver.py`**:
   - Issue: Out-of-order duplicate arrivals and duplicate retransmissions below `next_expected` were erroneously counted as new packets (`unique_received` exceeded `total_expected`).
   - Fix: Unified duplicate detection to `seq < next_expected or seq in received`.

3. **Loss report timer firing in `receiver.py`**:
   - Issue: `report_deadline` was never scheduled, preventing periodic loss reporting.
   - Fix: Armed `report_deadline` upon first DATA packet arrival, and stopped reports after FIN.

4. **Network unreachable handling on feedback**:
   - Issue: Receiver timer thread crashed when sending initial ACK to unrouted IP before receiving sender IP.
   - Fix: Wrapped feedback `sendto` in `try...except OSError`, and dynamically learned sender IP from incoming datagrams.

5. **Controller barrier race condition**:
   - Issue: `_barrier_wait` was armed after sending barrier messages, risking missed barrier replies.
   - Fix: Armed barrier tracking before dispatching OpenFlow barrier requests.

6. **Missing `build_data()` in `udp_common.py` & `sys` import in `test_standalone.py`**:
   - Added `build_data(seq, ptype)` to match §5.1, and imported `sys` in `test_standalone.py`.
