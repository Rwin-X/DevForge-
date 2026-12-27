"""HTML analysis report and CSV addressing table."""
import csv
import io
from html import escape

from .analysis import Report
from .engine import Sim
from .topology import Topology

STYLE = ("body{font-family:system-ui,sans-serif;margin:2rem;max-width:60rem}"
         "table{border-collapse:collapse;margin:0 0 1.5rem}td,th{border:1px solid;padding:.25rem .6rem;text-align:left}")


def _table(head, rows) -> str:
    def row(cells, tag):
        return "<tr>" + "".join(f"<{tag}>{escape(str(c))}</{tag}>" for c in cells) + "</tr>"
    return "<table>" + row(head, "th") + "".join(row(r, "td") for r in rows) + "</table>"


def html_report(report: Report, title: str = "Network analysis") -> str:
    matrix = [[source, *("-" if source == t else "yes" if report.matrix.get((source, t)) else "NO"
                         for t in report.hosts)] for source in report.hosts]
    parts = [f"<!doctype html><meta charset='utf-8'><title>{escape(title)}</title><style>{STYLE}</style>",
             f"<h1>{escape(title)}</h1><p>Educational simulation; verify against real equipment.</p>",
             "<h2>Findings</h2>",
             _table(("Severity", "Finding", "Why it matters", "How to fix"),
                    [(f.severity, f.title, f.why, f.fix) for f in report.findings] or [("-", "None", "-", "-")]),
             "<h2>Statistics</h2>", _table(("Item", "Value"), report.stats),
             "<h2>Subnets</h2>", _table(("Subnet", "Used", "Free"), report.subnets),
             "<h2>Reachability</h2>", _table(("From / to", *report.hosts), matrix)]
    return "".join(parts)


def addressing_csv(topology: Topology) -> str:
    sim = Sim(topology)
    for d in topology.devices.values():
        sim.ensure_lease(d.id)
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["Device", "Type", "Interface", "Address", "Gateway", "Status"])
    for d in topology.devices.values():
        for name, iface in d.config.interfaces.items():
            lease = sim.tables.get((d.id, "lease"), {}).get(name)
            addresses = [lease[0] if lease else "" if iface.dhcp else iface.ip, iface.ip6]
            for address in filter(None, addresses):
                safe = "'" + d.name if d.name[:1] in "=+-@" else d.name
                writer.writerow([safe, d.kind, name, address, (lease[1] if lease else d.config.gateway),
                                 "up" if sim.iface_up(d, name) else "down"])
    return out.getvalue()
