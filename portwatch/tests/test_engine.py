import json
import os
import socket

from portwatch.core.engine import Conn, new_keys, snapshot, summarize, to_csv, to_json


def _listener(host):
    srv = socket.socket()
    srv.bind((host, 0))
    srv.listen()
    return srv, srv.getsockname()[1]


def test_snapshot_sees_loopback_listener():
    srv, port = _listener("127.0.0.1")
    try:
        conns = snapshot()
    finally:
        srv.close()
    mine = [c for c in conns if c.lport == port and c.status == "LISTEN"]
    assert mine and mine[0].pid == os.getpid() and not mine[0].exposed


def test_wildcard_listener_is_exposed():
    srv, port = _listener("0.0.0.0")
    try:
        conns = snapshot()
    finally:
        srv.close()
    assert any(c.lport == port and c.exposed for c in conns)


def test_risk_flag_only_when_exposed():
    assert Conn("tcp", "0.0.0.0", 3389, "", 0, "LISTEN", 1, "x").risk == "exposed RDP"
    assert Conn("tcp", "127.0.0.1", 3389, "", 0, "LISTEN", 1, "x").risk == ""


def test_new_keys_and_summary():
    a = Conn("tcp", "0.0.0.0", 80, "", 0, "LISTEN", 1, "a")
    b = Conn("tcp", "1.1.1.1", 5000, "2.2.2.2", 443, "ESTABLISHED", 2, "b")
    assert new_keys(None, [a, b]) == set()
    assert new_keys({a.key}, [a, b]) == {b.key}
    assert summarize([a, b]) == {"total": 2, "listening": 1, "exposed": 1, "flagged": 0}


def test_export_formats():
    a = Conn("tcp", "0.0.0.0", 23, "", 0, "LISTEN", 1, "telnetd")
    assert json.loads(to_json([a]))[0]["risk"] == "exposed Telnet"
    assert to_csv([a]).splitlines()[0].endswith("exposed,risk")
