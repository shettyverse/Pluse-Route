#!/usr/bin/env python3
"""controller.py — Ryu SDN controller for the UDP loss-recovery project (Person C).

Implements the shared contract:
  - 3.3  flow-path table: primary rules + safe alternate rules at startup;
        a reroute overwrites only the two ingress decisions (s1 and s4).
  - 3.7  loss-report intake on CTRL_SOCKET (Unix datagram socket, JSON).
  - 3.8  consecutive-bad-window decision logic, barrier confirmation,
        controller_log.csv with the exact event strings from 3.9.

Run (see 3.10):
    RUN_OUTDIR=DIR REROUTE_ENABLED=1 ryu-manager --ofp-tcp-listen-port 6653 controller.py

Environment variables (3.8):
    RUN_OUTDIR        folder for controller_log.csv (default: .)
    REROUTE_ENABLED   1 = reroute when loss stays high (default); 0 = never reroute
"""
import csv
import json
import os
import threading
import time

from ryu.base import app_manager
from ryu.controller import ofp_event
from ryu.controller.handler import (
    set_ev_cls,
    CONFIG_DISPATCHER,
    MAIN_DISPATCHER,
    DEAD_DISPATCHER,
)
from ryu.lib import hub
from ryu.ofproto import ofproto_v1_3

import config

try:
    _socket = hub.socket            # eventlet green socket; recv() yields to the hub
except AttributeError:              # ryu build without hub.socket
    from eventlet.green import socket as _socket


class LossReportController(app_manager.RyuApp):
    """Installs static paths, monitors loss reports, reroutes once if needed."""

    OFP_VERSIONS = [ofproto_v1_3.OFP_VERSION]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.lock = threading.Lock()
        self.datapaths = {}           # dpid -> Datapath
        self.rules_installed = False
        self.rerouted = False         # at most one reroute per run
        self.bad_count = 0            # consecutive bad-window counter
        self.reroute_enabled = os.environ.get("REROUTE_ENABLED", "1") == "1"
        self.outdir = os.environ.get("RUN_OUTDIR", ".")
        os.makedirs(self.outdir, exist_ok=True)
        self.log_fp = open(os.path.join(self.outdir, "controller_log.csv"),
                           "w", newline="")
        self.csv = csv.writer(self.log_fp)
        self.csv.writerow(["time", "event", "detail"])
        self.log_fp.flush()
        self._barrier_wait = set()    # dpids whose OFPBarrierReply is still pending
        self._awaiting_complete = False
        self._log("CONTROLLER_START", "")

    # ------------------------------------------------------------------ log
    def _log(self, event, detail):
        """Append one row; flushed immediately (the runner polls for READY)."""
        with self.lock:
            self.csv.writerow([str(time.time()), event, detail])
            self.log_fp.flush()

    # ------------------------------------------------------ switch tracking
    @set_ev_cls(ofp_event.EventOFPStateChange, [CONFIG_DISPATCHER, DEAD_DISPATCHER])
    def _state_change_handler(self, ev):
        dp = ev.datapath
        if ev.state == CONFIG_DISPATCHER:
            with self.lock:
                first = dp.id not in self.datapaths
                self.datapaths[dp.id] = dp
            if first:
                self._log("SWITCH_CONNECTED", str(dp.id))
            self._maybe_install_rules()
        elif ev.state == DEAD_DISPATCHER:
            with self.lock:
                self.datapaths.pop(dp.id, None)

    def _maybe_install_rules(self):
        """Install the startup flow table once all four switches are connected."""
        with self.lock:
            if self.rules_installed or any(d not in self.datapaths
                                           for d in (1, 2, 3, 4)):
                return
            self.rules_installed = True
        self._install_startup_rules()
        self._log("READY", "")

    # ---------------------------------------------------------------- flows
    def _send_flow_mod(self, dp, in_port, out_port, dst_ip):
        """Add/replace one static forwarding rule (spec 3.3 / hint 446).

        Re-adding the same match+priority overwrites the existing rule,
        which is exactly how the reroute works.
        """
        parser = dp.ofparser
        match = parser.OFPMatch(eth_type=0x0800, in_port=in_port,
                                ipv4_dst=dst_ip)
        actions = [parser.OFPActionOutput(out_port)]
        inst = [parser.OFPInstructionActions(dp.ofproto.OFPIT_APPLY_ACTIONS,
                                             actions)]
        mod = parser.OFPFlowMod(datapath=dp, priority=100, match=match,
                                instructions=inst,
                                command=dp.ofproto.OFPFC_ADD)
        dp.send_msg(mod)

    def _install_startup_rules(self):
        """Primary path (both directions) + every alternate-path rule that
        cannot affect primary traffic (the s3 rules and the s4 in_port=2 /
        s1 in_port=3 rules). Only the two reroute rules are withheld."""
        for dpid, in_port, out_port in config.PRIMARY_FWD:
            self._send_flow_mod(self.datapaths[dpid], in_port, out_port,
                                 config.H2_IP)
        for dpid, in_port, out_port in config.PRIMARY_REV:
            self._send_flow_mod(self.datapaths[dpid], in_port, out_port,
                                 config.H1_IP)
        safe_alt = [(dp, ip, op, config.H2_IP)
                    for dp, ip, op in config.ALT_FWD if not (dp == 1 and ip == 1)]
        safe_alt += [(dp, ip, op, config.H1_IP)
                     for dp, ip, op in config.ALT_REV if not (dp == 4 and ip == 3)]
        for dpid, in_port, out_port, dst_ip in safe_alt:
            self._send_flow_mod(self.datapaths[dpid], in_port, out_port, dst_ip)

    def _do_reroute(self):
        """Overwrite the two ingress decisions, then confirm with barriers."""
        with self.lock:
            dp1 = self.datapaths.get(1)
            dp4 = self.datapaths.get(4)
        if dp1 is None or dp4 is None:
            return  # cannot happen: rules are only installed with all 4 switches
        with self.lock:
            self._barrier_wait = {1, 4}
            self._awaiting_complete = True
        self._log("REROUTE_TRIGGERED", "")
        self._send_flow_mod(dp1, 1, 3, config.H2_IP)
        self._send_flow_mod(dp4, 3, 2, config.H1_IP)
        dp1.send_msg(dp1.ofparser.OFPBarrierRequest(dp1))
        dp4.send_msg(dp4.ofparser.OFPBarrierRequest(dp4))

    @set_ev_cls(ofp_event.EventOFPBarrierReply, MAIN_DISPATCHER)
    def _barrier_reply_handler(self, ev):
        with self.lock:
            self._barrier_wait.discard(ev.datapath.id)
            done = self._awaiting_complete and not self._barrier_wait
            if done:
                self._awaiting_complete = False
        if done:
            self._log("REROUTE_COMPLETE", "")

    # --------------------------------------------------------- loss reports
    def start(self):
        super().start()
        hub.spawn(self._report_loop)   # green thread; this app owns the socket

    def _report_loop(self):
        path = config.CTRL_SOCKET
        if os.path.exists(path):       # remove a stale socket file
            os.unlink(path)
        sock = _socket.socket(_socket.AF_UNIX, _socket.SOCK_DGRAM)
        try:
            sock.bind(path)
            os.chmod(path, 0o666)
            while True:
                data = sock.recv(4096)  # blocks, but yields to the event loop
                try:
                    msg = json.loads(data.decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    continue            # malformed JSON: ignore, keep running
                if not isinstance(msg, dict):
                    continue
                try:
                    self._handle_report(msg)
                except Exception:
                    continue            # bad field etc.: never crash
        finally:
            sock.close()

    def _handle_report(self, msg):
        if msg.get("type") != "loss_report":
            return
        try:
            loss_pct = float(msg["loss_pct"])
        except (KeyError, TypeError, ValueError):
            return
        self._log("LOSS_REPORT_RX", str(loss_pct))

        reroute_now = False
        skipped = False

        with self.lock:
            if loss_pct > config.LOSS_THRESHOLD_PCT:
                self.bad_count += 1
                count = self.bad_count
            else:
                self.bad_count = 0
                count = 0

            if count >= config.BAD_WINDOWS_REQUIRED:
                if self.reroute_enabled:
                    if not self.rerouted:      # reroute at most once per run
                        self.rerouted = True
                        reroute_now = True
                elif count == config.BAD_WINDOWS_REQUIRED:
                    # REROUTE_ENABLED=0: log once per bad-window episode.
                    skipped = True

        if count > 0:
            self._log("BAD_WINDOW", str(count))
        if skipped:
            self._log("REROUTE_SKIPPED", "")
        if reroute_now:
            self._do_reroute()
