from netmon.core.connection import Connection
from netmon.core.monitor import fetch_connections, matches_query, summarize


def _conn(**overrides) -> Connection:
    base = dict(
        key="k1",
        protocol="TCP",
        local_addr="127.0.0.1",
        local_port=8000,
        remote_addr="93.184.216.34",
        remote_port=443,
        status="ESTABLISHED",
        pid=1234,
        process_name="firefox",
        family="IPv4",
    )
    base.update(overrides)
    return Connection(**base)


def test_local_and_remote_formatting():
    c = _conn()
    assert c.local == "127.0.0.1:8000"
    assert c.remote == "93.184.216.34:443"


def test_remote_dash_when_no_remote_port():
    c = _conn(remote_addr="", remote_port=0)
    assert c.remote == "-"


def test_pid_display_dash_when_none():
    c = _conn(pid=None)
    assert c.pid_display == "-"


def test_summarize_counts():
    rows = [
        _conn(key="a", protocol="TCP", status="LISTEN", pid=1),
        _conn(key="b", protocol="TCP", status="ESTABLISHED", pid=2),
        _conn(key="c", protocol="UDP", status="-", pid=None),
    ]
    s = summarize(rows)
    assert s.total == 3
    assert s.tcp == 2
    assert s.udp == 1
    assert s.listening == 1
    assert s.established == 1
    assert s.unresolved_pids == 1


def test_matches_query_empty_matches_everything():
    c = _conn()
    assert matches_query(c, "")


def test_matches_query_by_process_name():
    c = _conn(process_name="nginx")
    assert matches_query(c, "ngi")
    assert not matches_query(c, "chrome")


def test_matches_query_by_port():
    c = _conn(local_port=5432)
    assert matches_query(c, "5432")


def test_matches_query_by_status_case_insensitive():
    c = _conn(status="LISTEN")
    assert matches_query(c, "listen")


def test_fetch_connections_returns_list_of_connection():
    # Smoke test against the real OS - just needs to not raise and to
    # return well-formed rows. Content is non-deterministic by nature.
    rows = fetch_connections()
    assert isinstance(rows, list)
    for row in rows[:5]:
        assert isinstance(row, Connection)
        assert row.protocol in ("TCP", "UDP", "?")
