import ipaddress

import pytest

from netcanvas.core import analysis, arrange, console, lessons, net, project, report, tools
from netcanvas.core.builder import build, configure
from netcanvas.core.catalog import DEVICE_TYPES, copper_for
from netcanvas.core.engine import Sim, tables_at
from netcanvas.core.fields import DEVICE_FIELDS, IFACE_FIELDS, check_interface_name
from netcanvas.core.models import Endpoint, Shape
from netcanvas.core.recovery import Recovery
from netcanvas.core.topology import DOWN, UP, WRONG_CABLE, TopologyError

TEMPLATES = lessons.load_templates()


def pc(ip, gateway="", **extra):
    return {"gateway": gateway, "if": {"Eth0": {"ip": ip}}, **extra}


def lan(n=2, **config):
    devices = [[f"PC{i}", "pc", i * 100, 0] for i in range(1, n + 1)] + [["SW1", "l2switch", 0, 200]]
    links = [[f"PC{i}:Eth0", f"SW1:Fa0/{i}"] for i in range(1, n + 1)]
    base = {f"PC{i}": pc(f"10.0.0.{i}/24") for i in range(1, n + 1)}
    return build({"devices": devices, "links": links, "config": {**base, **config}})


def codes(topology):
    return {f.code for f in analysis.analyze(topology).findings}


# ---- model and file format
def test_ports_names_and_copper_rule():
    for kind in DEVICE_TYPES.values():
        assert len({p.name for p in kind.ports}) == len(kind.ports)
    t = lan()
    assert t.next_name("pc") == "PC3"
    for bad in ("pc2", "has space", ""):
        with pytest.raises(TopologyError):
            t.check_name(bad, "d-PC1")
    assert t.find("pc1").id == "d-PC1"
    assert copper_for("pc", "pc") == "crossover" and copper_for("router", "l2switch") == "straight"


def test_link_rules_and_status():
    t = lan()
    for a, b in ((("d-PC1", "Eth0"), ("d-SW1", "Fa0/9")), (("d-SW1", "Fa0/8"), ("d-SW1", "Fa0/9")),
                 (("d-SW1", "Fa0/8"), ("d-PC9", "Eth0")), (("d-SW1", "Fa0/99"), ("d-PC2", "Eth0"))):
        with pytest.raises(TopologyError):
            t.create_link(Endpoint(*a), Endpoint(*b))
    assert t.link_status("l-0") == UP
    t.links["l-0"].kind = "crossover"
    assert t.link_status("l-0") == WRONG_CABLE
    t.links["l-0"].up = False
    assert t.link_status("l-0") == DOWN
    t.remove_device("d-SW1")
    assert not t.links and t.free_ports("d-PC1") == ["Eth0"]


def test_wireless_and_length_limits():
    t = build({"devices": [["P", "phone", 0, 0], ["L", "laptop", 0, 0], ["AP", "ap", 0, 0]]})
    with pytest.raises(TopologyError, match="access point"):
        t.create_link(Endpoint("d-P", "Wlan0"), Endpoint("d-L", "Wlan0"))
    assert t.create_link(Endpoint("d-P", "Wlan0"), Endpoint("d-AP", "Radio1")).kind == "wireless"
    link = lan().links["l-0"]
    link.length_m = 500
    with pytest.raises(TopologyError, match="limited to 100"):
        lan().validate_link(link)


@pytest.mark.parametrize("attr, value", [("ip", "10.0.0.1"), ("ip", "10.0.0.300/24"), ("ip", "::1/64"),
                                         ("ip", "10.0.0.1/40"), ("ip", "224.0.0.1/4"), ("mac", "01:00:00:00:00:01"),
                                         ("mac", "12"), ("vlan", "5000"), ("allowed", "20-10"), ("mode", "x"),
                                         ("ip6", "10.0.0.1/24")])
def test_bad_interface_values_are_explained(attr, value):
    with pytest.raises(ValueError):
        IFACE_FIELDS[attr].parse(value)


@pytest.mark.parametrize("attr, value", [
    ("priority", "100"), ("priority", "x"), ("routes", "10.0.0.1/24 via 1.1.1.1"), ("routes", "junk"),
    ("routes", "10.0.0.0/24 via 2001:db8::1"), ("acls", "permit ip any any"), ("acls", "[A]\nallow ip any any"),
    ("acls", "[A]\npermit ip host"), ("acls", "[A]\npermit ip any any eq 80"), ("acls", "[A]\npermit tcp any any eq 0"),
    ("acls", "[A]\npermit tcp any"), ("pools", "a 10.0.0.0/24 10.0.1.1 10.0.1.2"), ("pools", "a"),
    ("records", "only"), ("gateway", "2001:db8::1")])
def test_bad_device_values_are_explained(attr, value):
    with pytest.raises(ValueError):
        DEVICE_FIELDS[attr].parse(value)


def test_good_values_round_trip():
    text = "[A]\ndeny tcp host 10.0.0.1 10.0.0.0/8 eq 80\npermit ip any any"
    field = DEVICE_FIELDS["acls"]
    assert field.parse(field.format(field.parse(text))) == field.parse(text)
    assert DEVICE_FIELDS["routes"].parse("default via 2001:db8::1")[0].network == "::/0"
    assert net.vlan_set("1,3-5,") == {1, 3, 4, 5}
    assert IFACE_FIELDS["ip"].warn("10.0.0.0/24") and IFACE_FIELDS["ip"].warn("10.0.0.255/24")
    for kind, name in (("router", "Gi0/0.10"), ("l2switch", "Vlan5")):
        check_interface_name(kind, name)
    with pytest.raises(ValueError):
        check_interface_name("pc", "Vlan5")


def test_project_round_trip_and_migration(tmp_path):
    t = build(TEMPLATES["Small office"])
    t.put("shapes", "s", Shape("s", "rect", [[0, 0], [10, 10]]))
    path = tmp_path / "a.netcanvas.json"
    project.write(project.to_dict(t), path)
    loaded = project.load(path)
    assert project.to_dict(loaded) == project.to_dict(t)
    old = {"format": "netcanvas", "version": 1, "links": [],
           "devices": [{"id": "a", "kind": "pc", "name": "PC1", "x": 1, "y": 2}]}
    assert project.from_dict(old).devices["a"].config.interfaces == {}


@pytest.mark.parametrize("change, expected", [
    (lambda d: d.update(format="x"), "not a NetCanvas"), (lambda d: d.update(version=9), "Unsupported"),
    (lambda d: d.pop("links"), "missing 'links'"), (lambda d: d["devices"][0].update(x="1"), "wrong type"),
    (lambda d: d["devices"][0].update(x=float("nan")), "finite"),
    (lambda d: d["devices"][0].update(x=10 ** 400), "finite"),
    (lambda d: d["devices"][0].update(kind="toaster"), "Unknown device"),
    (lambda d: d["devices"].append(dict(d["devices"][0])), "Duplicate device"),
    (lambda d: d["devices"][0].pop("name"), "missing 'name'"), (lambda d: d["devices"].append(5), "object"),
    (lambda d: d["devices"][0]["config"]["interfaces"]["Eth0"].update(ip="bad"), "prefix"),
    (lambda d: d["links"][0].update(length_m=500), "limited to 100"),
    (lambda d: d["links"][0]["a"].update(port="Eth9"), "no port"),
    (lambda d: d["shapes"].append({"id": "s", "kind": "blob", "points": []}), "Unknown drawing"),
    (lambda d: d["shapes"].append({"id": "s", "kind": "rect", "points": [[1, 2]]}), "too few"),
    (lambda d: d["shapes"].extend([{"id": "s", "kind": "text", "points": [[1, 2]]}] * 2), "Duplicate drawing")])
def test_bad_files_are_explained(change, expected):
    data = project.to_dict(lan())
    change(data)
    with pytest.raises(project.ProjectError, match=expected):
        project.from_dict(data)


def test_unreadable_files_and_recovery(tmp_path, monkeypatch):
    bad = tmp_path / "bad.json"
    bad.write_bytes(b"\xff\xfe{")
    for path in (bad, tmp_path / "missing.json"):
        with pytest.raises(project.ProjectError):
            project.load(path)
    monkeypatch.setattr(project, "MAX_BYTES", 1)
    with pytest.raises(project.ProjectError, match="too large"):
        project.load(bad)
    monkeypatch.undo()
    recovery = Recovery(tmp_path / "r")
    assert recovery.pending() is None
    recovery.save(project.to_dict(lan()))
    assert len(recovery.pending().devices) == 3
    recovery.path.write_text("{")
    assert recovery.pending() is None and recovery.path.with_suffix(".damaged").exists()
    recovery.clear()


# ---- simulation
@pytest.mark.parametrize("name", list(TEMPLATES))
def test_templates_work(name):
    result = analysis.analyze(build(TEMPLATES[name]))
    expected_ok = all(result.matrix.values())
    assert expected_ok or name == "DMZ"
    assert not [f for f in result.findings if f.severity == "error"]


def test_dmz_policy():
    t = build(TEMPLATES["DMZ"])
    sim = Sim(t)
    assert sim.run("http", "d-Outside", "192.0.2.10").ok
    assert not sim.run("ping", "d-Outside", "192.0.2.10").ok
    assert not sim.run("ping", "d-Web", "PC1").ok
    assert sim.run("http", "d-PC1", "Web").ok


def test_arp_learning_and_step_tables():
    sim = Sim(lan())
    result = sim.run("ping", "d-PC1", "10.0.0.2")
    assert result.ok and result.events[0].layers["ARP"]["Operation"] == "request"
    assert not tables_at(result, -1) and tables_at(result, len(result.events) - 1) == result.tables
    again = sim.run("ping", "d-PC1", "PC2")
    assert again.ok and "ARP" not in again.events[0].layers


def test_ttl_changes_are_marked_at_each_hop():
    sim = Sim(build(TEMPLATES["Router-on-a-stick"]))
    result = sim.run("ping", "d-PC1", "PC2")
    assert any("IPv4.TTL" in e.changed for e in result.events)
    assert any("Ethernet.802.1Q VLAN" in e.changed for e in result.events)


@pytest.mark.parametrize("config, text", [
    ({"SW1": {"if": {"Fa0/2": {"vlan": 20}}}}, "Nothing answered"),
    ({"PC2": {"if": {"Eth0": {"enabled": False}}}}, "Interface"),
    ({"PC1": {"if": {"Eth0": {"enabled": False}}}}, "disabled"),
    ({"PC1": {"if": {"Eth0": {"ip": ""}}}}, "No IP address")])
def test_failures_name_the_cause(config, text):
    t = lan()
    for name, settings in config.items():
        configure(t.devices[f"d-{name}"], settings)
    result = Sim(t).run("ping", "d-PC1", "10.0.0.2")
    assert not result.ok and text in str(result.failure) and result.failure.fix


def test_gateway_failures_and_empty_target():
    sim = Sim(lan())
    assert "no default gateway" in str(sim.run("ping", "d-PC1", "8.8.8.8").failure)
    assert "No target" in str(sim.run("ping", "d-PC1", "").failure)
    assert "DNS server" in str(sim.run("ping", "d-PC1", "nowhere.lab").failure)
    assert not sim.run("dhcp", "d-PC1").ok


def test_dns_http_and_dhcp_errors():
    t = lan(3, PC3=pc("10.0.0.3/24"))
    assert "not running a DNS" in str(Sim(build({"devices": [["A", "pc", 0, 0], ["B", "pc", 0, 0]],
        "links": [["A:Eth0", "B:Eth0"]], "config": {"A": pc("10.0.0.1/24", dns="10.0.0.2"),
                                                  "B": pc("10.0.0.2/24")}})).run("dns", "d-A", "x").failure)
    assert "refused" in str(Sim(t).run("http", "d-PC1", "PC2").failure)
    configure(t.devices["d-PC1"], {"if": {"Eth0": {"dhcp": True}}})
    assert "No DHCP server" in str(Sim(t).run("dhcp", "d-PC1").failure)


def test_broadcast_storm_and_spanning_tree():
    spec = {"devices": [["PC1", "pc", 0, 0], ["A", "l2switch", 0, 0], ["B", "l2switch", 0, 0],
                        ["C", "l2switch", 0, 0]],
            "links": [["PC1:Eth0", "A:Fa0/1"], ["A:Gi0/1", "B:Gi0/1"], ["B:Gi0/2", "C:Gi0/1"], ["C:Gi0/2", "A:Gi0/2"]],
            "config": {"PC1": pc("10.0.0.1/24"), "A": {"priority": 4096}}}
    t = build(spec)
    sim = Sim(t)
    assert len(sim.blocked) == 1
    assert "Nothing answered" in str(sim.run("ping", "d-PC1", "10.0.0.9").failure)
    assert "Root bridge: A" in console.execute(sim, "d-B", "show spanning-tree")[0]
    for name in "ABC":
        configure(t.devices[f"d-{name}"], {"stp": False})
    assert "storm" in str(Sim(t).run("ping", "d-PC1", "10.0.0.9").failure)
    assert "loop-l2" in codes(t)


def test_ospf_replaces_static_routes():
    lesson = next(l for l in lessons.load_lessons() if l["id"] == "l04")
    t = lessons.start(lesson)
    for name in ("R1", "R2"):
        configure(t.devices[f"d-{name}"], {"ospf": True})
    sim = Sim(t)
    assert sim.run("ping", "d-PC1", "PC2").ok
    assert any(e.source == "ospf" for e in sim.routes("d-R1"))


def test_static_nat_and_console():
    t = build(TEMPLATES["Home LAN"])
    configure(t.devices["d-R1"], {"static_nat": "192.168.1.20 203.0.113.9"})
    configure(t.devices["d-Internet1"], {"routes": "203.0.113.9/32 via 203.0.113.2"})
    sim = Sim(t)
    assert sim.run("ping", "d-Printer1", "203.0.113.1").ok
    for command, needle in (("ping 192.168.1.20", "Reply"), ("help", "tracert"), ("ipconfig /all", "MAC"),
                            ("show ip route", "0.0.0.0/0"), ("show ip nat translations", "static"),
                            ("show ip dhcp binding", "empty"), ("show access-lists", "empty"), ("bogus", "Unknown")):
        assert needle in console.execute(sim, "d-R1", command)[0]
    assert "192.168.1" in console.execute(sim, "d-PC1", "ipconfig /renew")[0]
    assert "Fa0/1" in console.execute(sim, "d-SW1", "show mac address-table")[0]
    assert "VLAN 1" in console.execute(sim, "d-SW1", "show vlan")[0]
    assert console.execute(sim, "d-PC1", "")[0] == ""


# ---- analysis
def test_addressing_findings():
    t = lan(4, PC2=pc("10.0.0.1/24"), PC3=pc("10.0.0.0/16"), PC4=pc("10.0.0.4/24", "10.9.9.9"))
    for name in ("PC1", "PC2"):
        configure(t.devices[f"d-{name}"], {"if": {"Eth0": {"mac": "02:00:00:00:00:01"}}})
    found = codes(t)
    assert {"dup-ip", "dup-mac", "overlap", "mask", "reserved", "gw-outside", "servers"} - found == {"servers"}


def test_layer2_security_and_design_findings():
    t = build({"devices": [["A", "l2switch", 0, 0], ["B", "l2switch", 0, 0], ["C", "l2switch", 0, 0],
                           ["S", "server", 0, 0], ["P", "pc", 0, 0], ["Q", "pc", 0, 0], ["I", "cloud", 0, 0]],
               "links": [["A:Gi0/1", "B:Gi0/1"], ["B:Gi0/2", "C:Gi0/1"], ["S:Eth0", "A:Fa0/1"],
                         ["P:Eth0", "A:Fa0/2"], ["I:Eth0", "A:Fa0/3"]],
               "config": {"A": {"if": {"Gi0/1": {"mode": "trunk", "native": 5}, "Vlan1": {"ip": "10.0.0.250/24"}}},
                          "B": {"if": {"Gi0/1": {"mode": "trunk"}, "Gi0/2": {"vlan": 7}}},
                          "S": pc("10.0.0.2/24"), "P": pc("10.0.0.3/24"),
                          "I": {"acls": "[X]\npermit ip any any\ndeny tcp any any eq 80",
                                "if": {"Eth0": {"ip": "10.0.0.1/24"}}}}})
    expected = {"native-mismatch", "vlan-mismatch", "isolated", "no-firewall", "any-any", "shadowed",
                "mgmt-vlan", "servers", "gw-missing", "spof-device", "spof-link"}
    assert expected <= codes(t)


def test_routing_loop_bottleneck_and_report():
    loop = lessons.start(next(l for l in lessons.load_lessons() if l["id"] == "c3"))
    assert "loop-l3" in codes(loop)
    t = build({"devices": [["A", "l2switch", 0, 0], ["B", "l2switch", 0, 0], ["P", "pc", 0, 0], ["=Q", "pc", 0, 0]],
               "links": [["A:Gi0/1", "B:Gi0/1"], ["P:Eth0", "A:Fa0/1"], ["=Q:Eth0", "B:Fa0/1"]],
               "config": {"P": pc("10.0.0.1/24"), "=Q": pc("10.0.0.2/24")}})
    t.links["l-0"].bandwidth_mbps = 10
    result = analysis.analyze(t)
    assert "bottleneck" in {f.code for f in result.findings}
    assert "<h2>Findings</h2>" in report.html_report(result)
    assert "'=Q" in report.addressing_csv(t)
    assert analysis.path_between(t, "d-P", "d-=Q")[-1] == "Ping: success"
    t.links["l-0"].up = False
    assert "no working" in analysis.path_between(t, "d-P", "d-=Q")[0]


def test_collision_domains():
    hub = build({"devices": [["H", "hub", 0, 0], ["A", "pc", 0, 0], ["B", "pc", 0, 0]],
                 "links": [["A:Eth0", "H:Port1"], ["B:Eth0", "H:Port2"]]})
    assert analysis.collision_domains(hub) == 1 and analysis.collision_domains(lan()) == 2


# ---- tools, arranging, lessons
def test_tools():
    info = dict(tools.subnet_info("192.168.1.70/26"))
    assert info["Network"] == "192.168.1.64/26" and info["Usable hosts"] == "62"
    assert dict(tools.subnet_info("2001:db8::1/64"))["Addresses"] == "2^64"
    plan = tools.vlsm("192.168.1.0/24", [("b", 2), ("a", 100)])
    assert [p[2] for p in plan] == ["192.168.1.0/25", "192.168.1.128/30"]
    nets = [ipaddress.ip_network(p[2]) for p in plan]
    assert not nets[0].overlaps(nets[1])
    assert dict(tools.convert("10.1", "Decimal"))["Binary"] == "00001010.00000001"
    assert tools.parse_needs("a 5") == [("a", 5)]
    for call in (lambda: tools.subnet_info("x"), lambda: tools.vlsm("x", []), lambda: tools.parse_needs(""),
                 lambda: tools.parse_needs("a b"), lambda: tools.vlsm("10.0.0.0/30", [("a", 100)]),
                 lambda: tools.vlsm("10.0.0.0/8", [("a", 0)]), lambda: tools.convert("999.1", "Decimal")):
        with pytest.raises(ValueError):
            call()


def test_arrange():
    boxes = {1: (0, 0, 10, 10), 2: (50, 20, 10, 10), 3: (60, 90, 10, 10)}
    for mode in ("left", "right", "top", "bottom", "center", "middle"):
        assert len(arrange.align(boxes, mode)) == 3
    assert arrange.align({1: boxes[1]}, "left") == {} and arrange.distribute({1: boxes[1]}, "x") == {}
    assert arrange.distribute(boxes, "x")[2] == (-20, 0)
    t = lan()
    clip = arrange.copy_objects(t, list(t.devices), [])
    changes = arrange.paste_changes(t, clip, 10)
    for collection, key, obj in changes:
        t.put(collection, key, obj)
    assert len(t.devices) == 6 and len(t.links) == 4


@pytest.mark.parametrize("lesson", lessons.load_lessons(), ids=lambda l: l["id"])
def test_every_lesson_fails_first_and_is_solvable(lesson):
    t = lessons.start(lesson)
    assert not all(ok for _, ok, _ in lessons.check(lesson, t))
    solution = lesson["solution"]
    for index in solution.get("remove_links", []):
        t.put("links", f"l-{index}", None)
    for a, b in solution.get("links", []):
        t.add_link(t.create_link(*(Endpoint(f"d-{n}", p) for n, p in (a.split(":"), b.split(":")))))
    for name, settings in solution.get("config", {}).items():
        configure(t.devices[f"d-{name}"], settings)
    assert [r for r in lessons.check(lesson, t) if not r[1]] == []


def test_lesson_files_progress_and_missing_devices(tmp_path):
    (tmp_path / "bad.json").write_text("{")
    with pytest.raises(lessons.LessonError):
        lessons.load_lessons(tmp_path)
    (tmp_path / "bad.json").write_text('[{"id": "x"}]')
    with pytest.raises(lessons.LessonError, match="required"):
        lessons.load_lessons(tmp_path)
    check = {"checks": [{"type": "ping", "from": "Nobody", "to": "x"}, {"type": "device", "kind": "pc", "count": 1},
                        {"type": "field", "device": "PC1", "port": "Eth0", "attr": "vlan", "value": 2}]}
    assert [ok for _, ok, _ in lessons.check(check, lan())] == [False, True, False]
    progress = lessons.Progress(tmp_path / "p" / "progress.json")
    progress.complete("l00")
    assert lessons.Progress(progress.path).done == {"l00"}
    assert lessons.load_glossary()["TTL"]


# ---- remaining branches
def test_model_guards():
    t = lan()
    with pytest.raises(TopologyError):
        t.create_device("toaster", 0, 0)
    for change in ({"kind": "toaster"}, {"id": "d-PC1"}, {"x": float("inf")}):
        device = t.create_device("pc", 0, 0)
        for key, value in change.items():
            setattr(device, key, value)
        with pytest.raises(TopologyError):
            t.add_device(device)
    with pytest.raises(TopologyError):
        t.add_link(t.links["l-0"])
    with pytest.raises(TopologyError):
        t.create_link(Endpoint("d-SW1", "Fa0/9"), Endpoint("d-PC1", "Eth0"), "string")
    link = t.links["l-0"]
    link.kind = "string"
    with pytest.raises(TopologyError):
        t.validate_link(link)
    link.kind, link.bandwidth_mbps = "straight", 0
    with pytest.raises(TopologyError, match="out of range"):
        t.validate_link(link)
    with pytest.raises(project.ProjectError, match="wrong type|missing"):
        project.from_dict({"format": "netcanvas", "version": 2, "devices": 5, "links": []})
    built = build({"devices": [["A", "pc", 0, 0]], "shapes": [{"kind": "text", "points": [[0, 0]], "text": "x"}]})
    assert built.shapes["s-0"].layer == "annotations"


@pytest.mark.parametrize("settings, text", [
    ({"PC1": {"gateway": "10.0.9.1"}}, "gateway is not inside"),
    ({"SW1": {"if": {"Fa0/1": {"mode": "trunk", "allowed": "5"}}}}, "not allowed"),
    ({"SW1": {"if": {"Fa0/2": {"enabled": False}}}}, "owns")])
def test_more_failure_explanations(settings, text):
    t = lan()
    for name, value in settings.items():
        configure(t.devices[f"d-{name}"], value)
    target = "8.8.8.8" if "PC1" in settings else "10.0.0.2"
    assert text in str(Sim(t).run("ping", "d-PC1", target).failure)


def test_cable_and_link_down_explanations():
    for change, text in (("crossover", "wrong type"), (None, "down")):
        t = lan()
        if change:
            t.links["l-0"].kind = change
        else:
            t.links["l-0"].up = False
        assert text in str(Sim(t).run("ping", "d-PC1", "10.0.0.2").failure)


def test_outbound_acl_implicit_deny_and_undefined_list():
    t = lessons.start(next(l for l in lessons.load_lessons() if l["id"] == "l09"))
    configure(t.devices["d-R1"], {"acls": "[OUT]\npermit udp any any", "if": {"Gi0/1": {"acl_out": "OUT"}}})
    assert "Outbound ACL" in str(Sim(t).run("ping", "d-PC1", "10.0.0.5").failure)
    configure(t.devices["d-R1"], {"if": {"Gi0/1": {"acl_out": "NOPE"}}})
    assert Sim(t).run("ping", "d-PC1", "10.0.0.5").ok
    assert "OUT:" in console.execute(Sim(t), "d-R1", "show access-lists")[0]


def test_dhcp_reuses_and_exhausts_leases():
    t = build({"devices": [["S", "server", 0, 0], ["SW", "l2switch", 0, 0], ["A", "pc", 0, 0], ["B", "pc", 0, 0]],
               "links": [["S:Eth0", "SW:Fa0/1"], ["A:Eth0", "SW:Fa0/2"], ["B:Eth0", "SW:Fa0/3"]],
               "config": {"S": pc("10.0.0.1/24", pools="p 10.0.0.0/24 10.0.0.9 10.0.0.9", records="a.lab 10.0.0.1"),
                          "A": {"if": {"Eth0": {"dhcp": True}}}, "B": {"if": {"Eth0": {"dhcp": True}}}}})
    sim = Sim(t)
    assert sim.run("dhcp", "d-A").ok and sim.run("dhcp", "d-A").ok
    assert "no free address" in str(sim.run("dhcp", "d-B").failure)
    assert "10.0.0.9" in console.execute(sim, "d-S", "show ip dhcp binding")[0]
    assert "no DNS server" in str(sim.run("dns", "d-A", "a.lab").failure)
    configure(t.devices["d-S"], {"pools": "p 10.0.0.0/24 10.0.0.9 10.0.0.20 10.0.0.1 10.0.0.1"})
    sim = Sim(t)
    assert sim.run("ping", "d-A", "a.lab").ok
    assert "no record" in str(sim.run("dns", "d-A", "b.lab").failure)
    assert sim.run("http", "d-A", "a.lab").ok is False


def test_console_tables_and_trace_failure():
    t = build(TEMPLATES["Router-on-a-stick"])
    sim = Sim(t)
    assert sim.run("traceroute", "d-PC1", "PC2").ok
    assert not sim.run("traceroute", "d-PC1", "10.9.9.9").ok
    for command, needle in (("show vlan", "Trunk"), ("arp -a", "192.168"), ("show spanning-tree", "Root"),
                            ("nslookup x", "DNS"), ("curl PC2", "refused"), ("tracert PC2", "Tracing")):
        device = "d-SW1" if command.startswith("show") else "d-PC1"
        assert needle in console.execute(sim, device, command)[0]
