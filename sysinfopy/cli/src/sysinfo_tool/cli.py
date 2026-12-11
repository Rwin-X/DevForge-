"""Command-line interface for System Information. Needs only psutil, no Qt."""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

from .core.collect import SECTIONS, collect_section, section_keys
from .core.formatting import fmt_bytes, fmt_percent, fmt_rate, fmt_temp
from .core.live import LiveSampler
from .core.processes import snapshot_connections, snapshot_processes
from .core.report import TOOL_NAME, TOOL_VERSION, Report, Section

PROG = "sysinfo_cli"
COMMANDS = ("report", "list", "find", "watch", "processes", "connections")
GRAPHICS_NOTE = "Attached display details (resolution, refresh rate, DPI) are provided by the GUI edition."


# ---------------------------------------------------------------- helpers

def resolve_sections(names: list[str] | None) -> list[str]:
    """Map user input to section keys. Accepts exact keys, unique prefixes and 'all'."""
    keys = section_keys()
    if not names or any(n.lower() == "all" for n in names):
        return keys
    resolved: list[str] = []
    for name in names:
        wanted = name.lower()
        if wanted in keys:
            match = wanted
        else:
            candidates = [k for k in keys if k.startswith(wanted)]
            if len(candidates) != 1:
                raise ValueError(f"Unknown or ambiguous section '{name}'. Valid sections: {', '.join(keys)}")
            match = candidates[0]
        if match not in resolved:
            resolved.append(match)
    return resolved


def collect_sections(keys: list[str]) -> list[Section]:
    """Collect sections in parallel, keeping the requested order."""
    with ThreadPoolExecutor(max_workers=max(1, min(8, len(keys)))) as pool:
        sections = list(pool.map(lambda key: collect_section(key, None), keys))
    for section in sections:
        if section.key == "graphics":
            section.note(GRAPHICS_NOTE)
    return sections


def render_table(headers: list[str], rows: list[list], right: tuple[int, ...] = (), max_width: int | None = None) -> str:
    """Plain-text table. The last column is shortened when the terminal is narrow."""
    cells = [[str(c) for c in row] for row in rows]
    widths = [len(h) for h in headers]
    for row in cells:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    if max_width:
        total = sum(widths) + 2 * (len(widths) - 1)
        if total > max_width:
            widths[-1] = max(8, widths[-1] - (total - max_width))

    def fit(text: str, width: int) -> str:
        return text if len(text) <= width else text[: max(0, width - 3)] + "..."

    def line(values: list[str]) -> str:
        parts = []
        for i, value in enumerate(values):
            value = fit(value, widths[i])
            parts.append(value.rjust(widths[i]) if i in right else value.ljust(widths[i]))
        return "  ".join(parts).rstrip()

    return "\n".join([line(headers), line(["-" * w for w in widths])] + [line(r) for r in cells])


def terminal_width() -> int:
    return shutil.get_terminal_size((120, 24)).columns


def emit(text: str, output: str | None) -> None:
    if output:
        path = Path(output)
        path.write_text(text if text.endswith("\n") else text + "\n", encoding="utf-8")
        print(f"Wrote {path.stat().st_size} bytes to {path}", file=sys.stderr)
    else:
        sys.stdout.write(text if text.endswith("\n") else text + "\n")


def matches(row_values: list[str], query: str) -> bool:
    lowered = query.lower()
    return any(lowered in value.lower() for value in row_values)


# ---------------------------------------------------------------- commands

def cmd_list(_args) -> int:
    print(render_table(["SECTION", "DESCRIPTION"], [[k, t] for k, t, _ in SECTIONS]))
    print("\nExtra commands: watch, processes, connections, find")
    return 0


def cmd_report(args) -> int:
    keys = resolve_sections(args.section)
    report = Report(collect_sections(keys))
    fmt = "json" if args.json else args.format
    text = {"text": report.to_text, "json": report.to_json, "markdown": report.to_markdown}[fmt]()
    emit(text, args.output)
    failed = [s for s in report.sections if s.error]
    for section in failed:
        print(f"{section.title}: {section.error}", file=sys.stderr)
    return 1 if failed else 0


def cmd_find(args) -> int:
    keys = resolve_sections(args.section)
    hits = []
    for section in collect_sections(keys):
        for group in section.groups:
            for row in group.rows:
                if matches([row.label, row.value, group.title], args.query):
                    hits.append({"section": section.key, "group": group.title, "label": row.label, "value": row.value})
    if args.json:
        emit(json.dumps(hits, indent=2, ensure_ascii=False), args.output)
    else:
        lines = [f"{h['section']} / {h['group']} / {h['label']}: {h['value']}" for h in hits]
        emit("\n".join(lines) if lines else f"No match for '{args.query}'.", args.output)
    return 0 if hits else 1


WATCH_HEADERS = ["TIME", "CPU", "MEM", "SWAP", "DISK READ", "DISK WRITE", "NET DOWN", "NET UP", "BATTERY", "TEMP"]


def sample_row(sample) -> list[str]:
    battery = "none"
    if sample.battery_percent is not None:
        battery = f"{sample.battery_percent:.0f} %" + ("" if sample.battery_plugged is None else (" AC" if sample.battery_plugged else " BAT"))
    return [
        datetime.fromtimestamp(sample.timestamp).strftime("%H:%M:%S"),
        fmt_percent(sample.cpu_percent), fmt_percent(sample.mem_percent), fmt_percent(sample.swap_percent),
        fmt_rate(sample.disk_read_bps), fmt_rate(sample.disk_write_bps),
        fmt_rate(sample.net_down_bps), fmt_rate(sample.net_up_bps),
        battery, "n/a" if sample.temperature_c is None else fmt_temp(sample.temperature_c),
    ]


def cmd_watch(args) -> int:
    sampler = LiveSampler()
    sampler.sample()  # baseline for rates
    widths = [8, 7, 7, 7, 12, 12, 12, 12, 10, 8]
    if args.format == "table" and not args.no_header:
        print("  ".join(h.rjust(w) if i else h.ljust(w) for i, (h, w) in enumerate(zip(WATCH_HEADERS, widths))))
    count = 0
    try:
        while args.count == 0 or count < args.count:
            time.sleep(args.interval)
            sample = sampler.sample()
            if args.format == "jsonl":
                record = asdict(sample)
                record.pop("extra", None)
                record["time"] = datetime.fromtimestamp(record.pop("timestamp")).isoformat(timespec="seconds")
                print(json.dumps(record, ensure_ascii=False), flush=True)
            else:
                row = sample_row(sample)
                print("  ".join(v.rjust(w) if i else v.ljust(w) for i, (v, w) in enumerate(zip(row, widths))), flush=True)
            count += 1
    except KeyboardInterrupt:
        pass
    return 0


PROCESS_SORTS = {
    "cpu": (lambda r: r["cpu"], True), "mem": (lambda r: r["rss"], True),
    "pid": (lambda r: r["pid"], False), "name": (lambda r: r["name"].lower(), False),
}


def cmd_processes(args) -> int:
    snapshot_processes()  # primes per-process CPU counters
    time.sleep(args.sample)
    rows = snapshot_processes()
    if args.filter:
        rows = [r for r in rows if matches([str(r["pid"]), r["name"], r["user"], r["exe"]], args.filter)]
    key, descending = PROCESS_SORTS[args.sort]
    rows.sort(key=key, reverse=descending)
    total = len(rows)
    if args.limit:
        rows = rows[: args.limit]
    if args.format == "json":
        emit(json.dumps(rows, indent=2, ensure_ascii=False), args.output)
        return 0
    table = render_table(
        ["PID", "NAME", "USER", "CPU", "MEMORY", "MEM %", "THREADS", "STATE"],
        [[r["pid"], r["name"], r["user"], f"{r['cpu']:.1f} %", fmt_bytes(r["rss"]), f"{r['mem_percent']:.1f}",
          r["threads"], r["status"]] for r in rows],
        right=(0, 3, 4, 5, 6), max_width=terminal_width(),
    )
    emit(table + f"\n\nShowing {len(rows)} of {total} processes, sorted by {args.sort}.", args.output)
    return 0


def cmd_connections(args) -> int:
    rows, warning = snapshot_connections()
    if warning:
        print(warning, file=sys.stderr)
    if args.filter:
        rows = [r for r in rows if matches([r["local"], r["remote"], r["status"], r["process"], str(r["pid"]), r["proto"]], args.filter)]
    if args.format == "json":
        emit(json.dumps(rows, indent=2, ensure_ascii=False), args.output)
        return 0
    table = render_table(
        ["PROTO", "IP", "LOCAL", "REMOTE", "STATE", "PID", "PROCESS"],
        [[r["proto"], r["family"], r["local"], r["remote"], r["status"], r["pid"] or "", r["process"]] for r in rows],
        right=(5,), max_width=terminal_width(),
    )
    emit(table + f"\n\n{len(rows)} connections.", args.output)
    return 0


# ---------------------------------------------------------------- parser

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=PROG,
        description=f"{TOOL_NAME} {TOOL_VERSION}: detailed system, hardware and battery information. "
                    "Without a command the full report is printed.",
        epilog="Examples:\n"
               f"  {PROG} -s battery cpu\n"
               f"  {PROG} --json -o report.json\n"
               f"  {PROG} find serial\n"
               f"  {PROG} watch -i 2 -n 10\n"
               f"  {PROG} processes --sort mem --limit 10",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"{PROG} {TOOL_VERSION}")
    sub = parser.add_subparsers(dest="command", metavar="command")

    def common(p, *, sections=False, fmt=None):
        if sections:
            p.add_argument("-s", "--section", nargs="+", metavar="NAME", help="sections to include (default: all); prefixes allowed, e.g. bat")
        p.add_argument("-o", "--output", metavar="FILE", help="write to a file instead of the terminal")
        if fmt:
            p.add_argument("-f", "--format", choices=fmt[0], default=fmt[1], help=f"output format (default: {fmt[1]})")

    p = sub.add_parser("report", help="print the information report (default command)")
    common(p, sections=True, fmt=(("text", "json", "markdown"), "text"))
    p.add_argument("--json", action="store_true", help="shortcut for --format json")
    p.set_defaults(func=cmd_report)

    p = sub.add_parser("list", help="list the available sections")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("find", help="search all collected values; exit code 1 when nothing matches")
    p.add_argument("query", help="case-insensitive text to look for in group titles, labels and values")
    common(p, sections=True)
    p.add_argument("--json", action="store_true", help="print matches as JSON")
    p.set_defaults(func=cmd_find)

    p = sub.add_parser("watch", help="print live metrics at a fixed interval until interrupted")
    p.add_argument("-i", "--interval", type=float, default=1.0, help="seconds between samples (default: 1, minimum 0.2)")
    p.add_argument("-n", "--count", type=int, default=0, help="number of samples, 0 = until Ctrl+C (default: 0)")
    p.add_argument("-f", "--format", choices=("table", "jsonl"), default="table", help="table or JSON lines (default: table)")
    p.add_argument("--no-header", action="store_true", help="omit the table header")
    p.set_defaults(func=cmd_watch)

    p = sub.add_parser("processes", help="list processes")
    p.add_argument("--sort", choices=tuple(PROCESS_SORTS), default="cpu", help="sort key (default: cpu)")
    p.add_argument("--limit", type=int, default=20, help="maximum rows, 0 = all (default: 20)")
    p.add_argument("--filter", metavar="TEXT", help="keep rows containing TEXT in PID, name, user or path")
    p.add_argument("--sample", type=float, default=0.5, help="seconds used to measure CPU load (default: 0.5)")
    common(p, fmt=(("table", "json"), "table"))
    p.set_defaults(func=cmd_processes)

    p = sub.add_parser("connections", help="list TCP/UDP sockets with their processes")
    p.add_argument("--filter", metavar="TEXT", help="keep rows containing TEXT in address, state, PID or process")
    common(p, fmt=(("table", "json"), "table"))
    p.set_defaults(func=cmd_connections)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or (argv[0] not in COMMANDS and argv[0] not in ("-h", "--help", "--version")):
        argv.insert(0, "report")
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "watch":
        if args.interval < 0.2:
            parser.error("--interval must be at least 0.2 seconds")
        if args.count < 0:
            parser.error("--count must not be negative")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    try:
        return args.func(args)
    except ValueError as exc:
        print(f"{PROG}: error: {exc}", file=sys.stderr)
        return 2
    except OSError as exc:
        if isinstance(exc, BrokenPipeError):
            os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
            return 0
        print(f"{PROG}: error: {exc.strerror or exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130


if __name__ == "__main__":
    sys.exit(main())
