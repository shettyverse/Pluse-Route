"""config.py — SHARED CONTRACT. Owned by Person A. Save unchanged."""

# ---- Addressing ----
H1_IP, H2_IP = "10.0.0.1", "10.0.0.2"
H1_MAC, H2_MAC = "00:00:00:00:00:01", "00:00:00:00:00:02"
H1_IFACE, H2_IFACE = "h1-eth0", "h2-eth0"

# ---- UDP ports ----
DATA_PORT = 5000       # receiver (h2) listens here for DATA/RETX/FIN
FEEDBACK_PORT = 5001   # sender (h1) listens here for ACK/NACK

# ---- Control plane ----
OF_CONTROLLER_IP = "127.0.0.1"
OF_CONTROLLER_PORT = 6653
# Receiver -> controller loss reports go through this Unix datagram socket.
# (Mininet hosts only have a private *network* namespace; the filesystem is shared,
#  so a Unix socket in /tmp works from inside h2 to the Ryu process.)
CTRL_SOCKET = "/tmp/sdn_loss_report.sock"

# ---- Switch ports (fixed by topology.py) ----
PORTS = {
    1: {"h1": 1, "s2": 2, "s3": 3},
    2: {"s1": 1, "s4": 2},
    3: {"s1": 1, "s4": 2},
    4: {"s2": 1, "s3": 2, "h2": 3},
}
# (dpid, in_port, out_port)
PRIMARY_FWD = [(1, 1, 2), (2, 1, 2), (4, 1, 3)]   # h1 -> h2
PRIMARY_REV = [(4, 3, 1), (2, 2, 1), (1, 2, 1)]   # h2 -> h1
ALT_FWD     = [(1, 1, 3), (3, 1, 2), (4, 2, 3)]
ALT_REV     = [(4, 3, 2), (3, 2, 1), (1, 3, 1)]

# ---- Packet format (see 3.5) ----
HEADER_FMT = "!IdB"            # seq (uint32), send timestamp (double), type (uint8)
PKT_DATA, PKT_RETX, PKT_NACK, PKT_ACK, PKT_FIN = 1, 2, 3, 4, 5
PAYLOAD_SIZE = 200             # bytes of padding in DATA/RETX packets

# ---- Application behaviour ----
SEND_RATE_PPS = 100
TOTAL_PACKETS = 4000           # 40 s of traffic at 100 pps
ACK_INTERVAL_SEC = 0.1         # receiver sends cumulative ACK this often
NACK_SCAN_INTERVAL_SEC = 0.05  # receiver scans for gaps this often
REORDER_WAIT_SEC = 0.02        # a gap must be this old before it is NACKed
NACK_RETRY_SEC = 0.2           # re-NACK the same seq no more often than this
NACK_MAX_SEQS = 200            # max sequence numbers in one NACK packet
FIN_RESEND_SEC = 0.2           # sender resends FIN this often until finished
FIN_TIMEOUT_SEC = 5.0          # sender gives up this long after the first FIN
RECEIVER_IDLE_TIMEOUT_SEC = 3.0

# ---- Monitoring / rerouting ----
REPORT_WINDOW_SEC = 0.5        # receiver loss-report window
LOSS_THRESHOLD_PCT = 10.0      # window loss above this is a "bad window"
BAD_WINDOWS_REQUIRED = 2       # consecutive bad windows before reroute
CLEAN_LOSS_PCT = 1.0           # window counts as "clean" at or below this

# ---- Fault injection ----
FAULT_START_SEC = 10           # after the sender starts
FAULT_LOSS_PCT = 20
FAULT_IFACE = "s1-eth2"        # primary link, h1->h2 direction

# ---- Results ----
RESULTS_DIR = "results"
