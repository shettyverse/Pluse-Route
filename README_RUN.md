# UDP Packet Loss Detection & Recovery with SDN Rerouting — Run Guide

## 1. Prerequisites

| Component | Install |
|---|---|
| Python 3 | `sudo apt install python3` |
| Mininet 2.3+ | `sudo apt install mininet` |
| Open vSwitch | `sudo apt install openvswitch-switch` |
| Ryu SDN | `pip install ryu eventlet==0.30.2` (or use a Python 3.9 venv; see below) |
| matplotlib | `pip install matplotlib` |
| pandas (optional) | `pip install pandas` |

### Ryu on Python 3.10+
If `ryu-manager` crashes on import, create a 3.9 venv:
```bash
python3.9 -m venv ryuenv
source ryuenv/bin/activate
pip install ryu eventlet==0.30.2
export RYU_MANAGER="$(which ryu-manager)"
```

## 2. File layout

```
project/
  config.py            shared constants (do not edit)
  topology.py          Mininet diamond topology
  fault.py             tc netem loss injection
  run_experiment.py    experiment runner
  analyze.py           metrics + plots
  udp_common.py        (Person B) shared packet helpers
  sender.py            (Person B) UDP sender
  receiver.py          (Person B) UDP receiver
  controller.py        (Person C) Ryu OpenFlow 1.3 controller
  fake_reporter.py     (Person C) test the controller without the UDP app
  results/             created at runtime
```

## 3. Quick start — one full run

```bash
# Terminal 1 (inside project/):
sudo python3 run_experiment.py --loss 20 --mode full --trials 1
```

This single command:
1. Creates `results/run_<timestamp>_loss20_full_t1/`
2. Starts Ryu controller
3. Builds the Mininet diamond topology
4. Waits for the controller to install flows (READY)
5. Starts receiver on h2, sender on h1
6. Injects 20% packet loss at t=10 s
7. Waits for transfer to complete
8. Cleans up (fault off, Mininet stop, Ryu kill, `mn -c`)
9. Runs `analyze.py` automatically

## 4. Other run modes

| Command | What it tests |
|---|---|
| `--mode full` | Retransmission + reroute (default) |
| `--mode no_reroute` | Retransmission only (controller monitors but does not reroute) |
| `--mode no_retx` | Reroute only (no retransmission) |
| `--mode none` | Baseline — loss only, neither mechanism |
| `--matrix` | All combinations: loss {5,10,20} × 4 modes × 3 trials |

```bash
# Full matrix (takes ~30 min):
sudo python3 run_experiment.py --matrix

# Custom rate / count:
sudo python3 run_experiment.py --loss 10 --mode full --trials 3 --rate 50 --count 2000
```

## 5. Testing individual components

### Topology alone (needs a controller)
```bash
# Terminal 1 — start controller:
RUN_OUTDIR=/tmp/ttest ryu-manager --ofp-tcp-listen-port 6653 controller.py

# Terminal 2 — start topology:
sudo python3 topology.py
# In Mininet CLI:
mininet> h1 ping -c 3 h2
mininet> exit
```

### Fault injection alone (from Mininet CLI)
```python
# Inside Mininet CLI after `sudo python3 topology.py`:
mininet> py import fault; fault.fault_on(net, 20, '/tmp/ftest')
# verify:
mininet> sh tc qdisc show dev s1-eth2
mininet> py fault.fault_off(net, '/tmp/ftest')
```

### UDP app alone (no controller needed)
```bash
# B's standalone test:
sudo python3 test_standalone.py --loss 20
```

### Controller alone (no Mininet or UDP app needed)
```bash
# Terminal 1:
RUN_OUTDIR=/tmp/ctest ryu-manager --ofp-tcp-listen-port 6653 controller.py
# Terminal 2 (after topology is running):
python3 fake_reporter.py --loss 30 --count 6 --interval 0.5 --then-loss 0 --then-count 4
```

## 6. Results folder layout

After a run, `results/run_<id>/` contains:

| File | Contents |
|---|---|
| `run_meta.json` | Run parameters |
| `sender_packets.csv` | `time,seq,pkt_type` — every DATA/RETX sent |
| `sender_events.csv` | `time,event,detail` — START, FIN_SENT, DONE |
| `sender_summary.json` | Aggregate sender stats |
| `receiver_packets.csv` | `recv_time,seq,pkt_type,send_time` — every packet received |
| `receiver_events.csv` | `time,event,detail` — GAP_DETECTED, NACK_SENT, … |
| `receiver_summary.json` | Aggregate receiver stats |
| `loss_reports.csv` | `window_start,window_end,expected,received,loss_pct,seq_high` |
| `controller_log.csv` | `time,event,detail` — READY, REROUTE_TRIGGERED, … |
| `fault_log.csv` | `time,event,detail` — FAULT_ON, FAULT_OFF |
| `ryu.log` | Raw Ryu stdout/stderr |
| `metrics.json` | **All computed metrics** (recovery time, latencies, loss pcts) |
| `loss_timeline.csv` | `window_start,window_end,loss_pct,phase` |
| `loss_over_time.png` | Loss timeline plot with event markers |

All times are Unix epoch floats (`time.time()`), so they can be compared across files.

## 7. Analysis

```bash
# Single run:
python3 analyze.py --run results/<run_dir>

# Compare all runs:
python3 analyze.py --compare results/
```

`--compare` produces `results/comparison.csv` and three bar charts:
- `compare_recovery_time.png` — mean recovery time per loss level
- `compare_loss_before_after.png` — loss before vs after recovery per mode
- `compare_effective_loss.png` — effective loss with vs without retransmission

## 8. Troubleshooting

| Symptom | Check |
|---|---|
| Controller never logs READY | `cat results/<run>/ryu.log` for import errors |
| h1 can't ping h2 | `sudo ovs-ofctl -O OpenFlow13 dump-flows s1` — flows present? |
| NACKs never arrive | Primary reverse rules on s4/s2/s1 installed? (`dump-flows s4`) |
| Controller no loss reports | Is `/tmp/sdn_loss_report.sock` present? Did receiver log `CTRL_SOCKET_UNAVAILABLE`? |
| Reroute but still losing | Check s1 in_port=1 rule has out_port=3 now |
| Leftover Mininet | `sudo mn -c` |

## 9. Environment variables

| Variable | Default | Effect |
|---|---|---|
| `RYU_MANAGER` | `ryu-manager` | Path to ryu-manager binary |
| `RUN_OUTDIR` | `.` | Controller log output dir |
| `REROUTE_ENABLED` | `1` | Set to `0` to disable rerouting |

## 10. Machine-readable outputs (for the frontend)

The planned frontend reads:
- `metrics.json` — all scalar metrics for a run
- `loss_timeline.csv` — time-series loss data with phase labels
- `loss_over_time.png` — rendered plot
- `comparison.csv` — aggregated stats across runs

All CSV and JSON files use standard formats, no special encoding.
