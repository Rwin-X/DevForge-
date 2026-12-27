"""Less common paths: odd configurations a learner can still create."""
import os
from dataclasses import replace

import pytest

from netcanvas.core import analysis, arrange, l2, net, project
from netcanvas.core.builder import build, configure
from netcanvas.core.engine import Packet, Sim
from netcanvas.core.fields import DEVICE_FIELDS
from netcanvas.core.models import Endpoint, Shape
from netcanvas.core.topology import TopologyError


def pc(ip, gateway="", **extra):
    return {"gateway": gateway, "if": {"Eth0": {"ip": ip}}, **extra}


def pair(**config):
    return build({"devices": [["A", "l2switch", 0, 0], ["B", "l2switch", 0, 0], ["P", "pc", 0, 0], ["Q", "pc", 0, 0]],
                  "links": [["A:Gi0/1", "B:Gi0/1"], ["P:Eth0", "A:Fa0/1"], ["Q:Eth0", "B:Fa0/1"]],
                  "config": {"P": pc("10.0.0.1/24"), "Q": pc("10.0.0.2/24"), **config}})


def codes(t):
    return {f.code for f in analysis.analyze(t, matrix=False).findings}


def test_link_findings():
    t = pair(A={"if": {"Gi0/1": {"mode": "trunk"}}}, P=pc("10.0.0.1/24", "10.0.0.99"))
    assert {"trunk-mismatch", "gw-unknown"} <= codes(t)
    t.links["l-1"].kind = "crossover"
    t.links["l-2"].up = False
    assert {"cable", "link-down"} <= codes(t)
    configure(t.devices["d-A"], {"if": {"Gi0/1": {"mode": "routed"}}})
    assert "trunk-mismatch" not in codes(t)


def test_large_flat_domain_and_progress():
    devices = [["H", "cloud", 0, 0]]
    switches = [[f"S{i}", "l2switch", i, 0] for i in range(3)]
    hosts = [[f"P{i}", "pc", i, 1] for i in range(60)]
    links = [["S0:Gi0/1", "S1:Gi0/1"], ["S1:Gi0/2", "S2:Gi0/1"]]
    links += [[f"P{i}:Eth0", f"S{i // 20}:Fa0/{i % 20 + 1}"] for i in range(60)]
    t = build({"devices": devices + switches + hosts, "links": links,
               "config": {f"P{i}": pc(f"10.0.0.{i + 1}/24") for i in range(60)}})
    assert {"big-domain", "flat"} <= codes(t)
    seen = []
    ids, matrix = analysis.reachability(t, limit=3, progress=seen.append)
    assert len(ids) == 3 and len(matrix) == 6 and seen


def test_shadow_by_network_and_gatewayless_static_target():
    t = build({"devices": [["R", "router", 0, 0], ["P", "pc", 0, 0]], "links": [["P:Eth0", "R:Gi0/0", "crossover"]],
               "config": {"R": {"acls": "[A]\ndeny ip 10.0.0.0/8 any\npermit ip host 10.1.1.1 any",
                                "routes": "172.16.0.0/16 via 10.0.0.9", "if": {"Gi0/0": {"ip": "10.0.0.254/24"}}},
                          "P": pc("10.0.0.1/24")}})
    assert "shadowed" in codes(t)


def test_paste_drawings():
    t = pair()
    t.put("shapes", "s", Shape("s", "line", [[0, 0], [1, 1]], group="g"))
    changes = arrange.paste_changes(t, arrange.copy_objects(t, [], ["s"]), 5)
    assert changes[0][2].points == [[5, 5], [6, 6]] and changes[0][2].group != "g"


def test_engine_edges():
    t = build({"devices": [["R1", "router", 0, 0], ["R2", "router", 0, 0], ["P", "pc", 0, 0]],
               "links": [["R1:Gi0/1", "R2:Gi0/1"], ["P:Eth0", "R1:Gi0/0", "crossover"]],
               "config": {"R1": {"ospf": True, "routes": "default via 10.0.1.2",
                                 "if": {"Gi0/0": {"ip": "10.0.0.1/24"}, "Gi0/1": {"ip": "10.0.1.1/24"}}},
                          "R2": {"ospf": True, "if": {"Gi0/1": {"ip": "10.0.1.2/24"}}},
                          "P": pc("10.0.0.5/24", "10.0.0.1")}})
    sim = Sim(t)
    assert any(str(e.network) == "0.0.0.0/0" for e in sim.routes("d-R2") if e.source == "ospf")
    sim.put("d-R1", "nat", ("udp", 5000), ("9.9.9.9", 5000, "10.0.1.1"))
    assert sim._nat_out(t.devices["d-R1"], Packet(1, "udp", "10.0.0.5", "8.8.8.8", sport=5000), "10.0.1.1").sport == 6000
    sim._reset()
    sim.receive("d-P", "Eth0", Packet(2, "icmp", "10.0.0.1", "8.8.8.8", kind="echo request"))
    assert sim.events[-1].title == "Not for me"
    assert str(sim._source_for("d-P", __import__("ipaddress").ip_address("10.0.0.5"))) == "10.0.0.5"
    assert sim.frame("d-R2", "Gi0/0", "ff:ff:ff:ff:ff:ff", Packet(3, "arp", "1.1.1.1", "1.1.1.2", kind="request",
                                                                  data={"mac": "02:00:00:00:00:02"})) == []
    assert not sim.run("dns", "d-P", "x").ok
    looped = sim.run("http", "d-P", "8.8.8.8")  # a routing loop must not look like a web reply
    assert not looped.ok and any(e.title == "TTL expired" for e in looped.events)


def test_dns_server_unreachable_and_relay_broken():
    t = build({"devices": [["P", "pc", 0, 0], ["R", "router", 0, 0]], "links": [["P:Eth0", "R:Gi0/0", "crossover"]],
               "config": {"P": pc("10.0.0.5/24", dns="8.8.8.8"), "R": {"if": {"Gi0/0": {"ip": "10.0.0.1/24"}}}}})
    assert "no default gateway" in str(Sim(t).run("dns", "d-P", "x").failure)
    configure(t.devices["d-P"], {"if": {"Eth0": {"dhcp": True}}})
    configure(t.devices["d-R"], {"if": {"Gi0/0": {"helper": "172.16.0.1"}}})
    assert not Sim(t).run("dhcp", "d-P").ok


def test_tag_rules():
    t = pair()
    switch = t.devices["d-A"]
    assert "tagged VLAN 9" in l2.arrive(t, switch, "Fa0/1", 9)[3]
    router = build({"devices": [["R", "router", 0, 0]]}).devices["d-R"]
    assert "no subinterface" in l2.arrive(t, router, "Gi0/0", 9)[3]
    configure(switch, {"if": {"Gi0/1": {"mode": "routed"}}})
    assert l2.send_tag(switch, "Gi0/1", 1) is False


@pytest.mark.parametrize("attr, text", [("pools", "a 10.0.0.0/24 2001:db8::1 2001:db8::2"),
                                        ("acls", "[A]\n\n# note\npermit ip any"),
                                        ("acls", "[A]\npermit ip host any")])
def test_more_rejected_values(attr, text):
    with pytest.raises(ValueError):
        DEVICE_FIELDS[attr].parse(text)


def test_small_guards(tmp_path, monkeypatch):
    assert DEVICE_FIELDS["routes"].parse("\n# comment\n") == []
    with pytest.raises(ValueError, match="prefix length"):
        net.parse_network("10.0.0.0")
    with pytest.raises(ValueError):
        net.vlan_id("x")
    t = pair()
    assert t.peer("d-A", "Fa0/9") is None
    with pytest.raises(TopologyError, match="does not fit"):
        t.validate_link(replace(t.links["l-0"], kind="fiber", a=Endpoint("d-A", "Gi0/2")))

    def broken(*args):
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", broken)
    with pytest.raises(OSError):
        project.write({}, tmp_path / "x.json")
    assert not list(tmp_path.iterdir())
