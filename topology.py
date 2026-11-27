#!/usr/bin/env python3
"""topology.py — diamond topology. Run: sudo python3 topology.py"""
from mininet.net import Mininet
from mininet.node import RemoteController, OVSSwitch
from mininet.cli import CLI
from mininet.log import setLogLevel
import config


def build_net(controller_ip=config.OF_CONTROLLER_IP,
              controller_port=config.OF_CONTROLLER_PORT):
    net = Mininet(controller=None, switch=OVSSwitch, autoSetMacs=False, build=False)
    net.addController("c0", controller=RemoteController,
                      ip=controller_ip, port=controller_port)
    h1 = net.addHost("h1", ip=config.H1_IP + "/24", mac=config.H1_MAC)
    h2 = net.addHost("h2", ip=config.H2_IP + "/24", mac=config.H2_MAC)
    s1, s2, s3, s4 = [
        net.addSwitch(f"s{i}", dpid=f"{i:016x}", protocols="OpenFlow13")
        for i in (1, 2, 3, 4)
    ]
    net.addLink(h1, s1, port1=0, port2=1)
    net.addLink(s1, s2, port1=2, port2=1)   # primary
    net.addLink(s2, s4, port1=2, port2=1)   # primary
    net.addLink(s1, s3, port1=3, port2=1)   # alternate
    net.addLink(s3, s4, port1=2, port2=2)   # alternate
    net.addLink(s4, h2, port1=3, port2=0)
    net.start()
    # static ARP so the controller never sees ARP and never floods
    h1.cmd(f"ip neigh replace {config.H2_IP} lladdr {config.H2_MAC} "
           f"dev {config.H1_IFACE} nud permanent")
    h2.cmd(f"ip neigh replace {config.H1_IP} lladdr {config.H1_MAC} "
           f"dev {config.H2_IFACE} nud permanent")
    for h in (h1, h2):
        h.cmd("sysctl -w net.ipv6.conf.all.disable_ipv6=1")
    return net


if __name__ == "__main__":
    setLogLevel("info")
    net = build_net()
    CLI(net)
    net.stop()
