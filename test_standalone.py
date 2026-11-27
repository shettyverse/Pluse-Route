#!/usr/bin/env python3
"""test_standalone.py — test the UDP app without the SDN controller (Person B).

Builds a 2-host, 1-switch Mininet network (OVS standalone), applies tc netem
loss, runs receiver and sender, prints summaries.

Run: sudo python3 test_standalone.py [--loss 20] [--no-retx]
"""
import argparse
import json
import os
import sys
import time

from mininet.net import Mininet
from mininet.node import OVSSwitch
from mininet.log import setLogLevel

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config


def main():
    ap = argparse.ArgumentParser(description='Standalone UDP app test')
    ap.add_argument('--loss', type=float, default=config.FAULT_LOSS_PCT)
    ap.add_argument('--no-retx', action='store_true')
    args = ap.parse_args()

    setLogLevel('info')
    outdir = '/tmp/udp_test'
    os.makedirs(outdir, exist_ok=True)

    net = Mininet(switch=OVSSwitch, controller=None, build=False)
    h1 = net.addHost('h1', ip=config.H1_IP + '/24')
    h2 = net.addHost('h2', ip=config.H2_IP + '/24')
    s1 = net.addSwitch('s1', dpid='0000000000000001', failMode='standalone')
    net.addLink(h1, s1)
    net.addLink(h2, s1)
    net.start()

    # Apply netem loss on the h1-s1 link (h1-eth0 side)
    s1.cmd(f'tc qdisc add dev s1-eth1 root netem loss {args.loss}%')

    retx_flag = '--no-retx' if args.no_retx else ''
    p2 = h2.popen(f'python3 receiver.py --bind {config.H2_IP} --outdir {outdir} {retx_flag}')
    time.sleep(0.5)
    p1 = h1.popen(f'python3 sender.py --dst {config.H2_IP} --outdir {outdir} {retx_flag}')

    duration = config.TOTAL_PACKETS / config.SEND_RATE_PPS + 15
    deadline = time.time() + duration
    while time.time() < deadline:
        if p1.poll() is not None and p2.poll() is not None:
            break
        time.sleep(0.5)

    for name in ('sender_summary.json', 'receiver_summary.json'):
        path = os.path.join(outdir, name)
        if os.path.exists(path):
            with open(path) as f:
                print(f'\n=== {name} ===')
                for k, v in json.load(f).items():
                    print(f'  {k}: {v}')

    if os.path.exists(os.path.join(outdir, 'receiver_summary.json')):
        with open(os.path.join(outdir, 'receiver_summary.json')) as f:
            rs = json.load(f)
        eff = rs['effective_loss_pct']
        print(f'\nEffective loss: {eff:.1f}% (injected: {args.loss}%)')
        if args.no_retx:
            print(f'Expected ~{args.loss}%, got {eff:.1f}%')
        else:
            print(f'Expected ~0%, got {eff:.1f}%')

    net.stop()


if __name__ == '__main__':
    main()
