"""Login-event parsing and statistics for sshd logs or CSV (time,ip,user,result)."""
import csv, re, statistics
from collections import Counter, deque
from datetime import datetime, timedelta
from typing import NamedTuple

# The user name is attacker-controlled: match greedily and anchor at the end of the line.
SSH = re.compile(r"sshd(?:-session)?(?:\[\d+\])?: (?:message repeated (\d+) times: \[ )?(Failed|Accepted) \S+ for "
                 r"(?:invalid user )?(.*) from (\S+) port \d+(?: ssh2)?(?::.*)?\]?$")

class Event(NamedTuple):
    time: datetime
    ip: str
    user: str
    ok: bool

def stamp(line, now):
    if line[:4].isdigit():
        return datetime.fromisoformat(line.split()[0]).replace(tzinfo=None)
    text = " ".join(line.split()[:3])        # syslog has no year: assume the latest past one
    t = datetime.strptime(f"{now.year} {text}", "%Y %b %d %H:%M:%S")
    return t.replace(year=now.year - 1) if t > now + timedelta(days=1) else t

def load(path, check=lambda: None):
    events, skipped, now = [], 0, datetime.now()
    with open(path, encoding="utf-8-sig", errors="replace", newline="") as fh:
        is_csv = str(path).lower().endswith(".csv")
        for n, row in enumerate(csv.DictReader(fh) if is_csv else fh):
            if n % 10000 == 0:
                check()
            try:
                if is_csv:
                    events.append(Event(datetime.fromisoformat(row["time"]).replace(tzinfo=None), row["ip"],
                                        row["user"], row["result"].strip().lower() in ("ok", "success", "accepted")))
                elif m := SSH.search(row.rstrip()):
                    e = Event(stamp(row, now), m[4], m[3], m[2] == "Accepted")
                    events += [e] * min(int(m[1] or 1), 1000)
            except (ValueError, KeyError, TypeError, AttributeError):
                skipped += 1
    if not events:
        raise ValueError("No login events found")
    events.sort(key=lambda e: e.time)
    return events, skipped

def robust_z(values):
    """Median/MAD z-score; a few huge attackers cannot hide themselves by inflating the spread."""
    med = statistics.median(values)
    dev = [abs(v - med) for v in values]
    scale = statistics.median(dev) / 0.6745 or statistics.fmean(dev) * 1.2533
    return [(v - med) / scale if scale else 0.0 for v in values]

def peak(times, window=timedelta(minutes=10)):
    q, best = deque(), 0
    for t in times:
        q.append(t)
        while t - q[0] > window:
            q.popleft()
        best = max(best, len(q))
    return best

def analyze(events, burst=10):
    by_ip = {}
    for e in events:
        by_ip.setdefault(e.ip, []).append(e)
    fails = [sum(not e.ok for e in ev) for ev in by_ip.values()]
    sources = []
    for (ip, ev), failed, z in zip(by_ip.items(), fails, robust_z(fails)):
        bad = [e for e in ev if not e.ok]
        users = Counter(e.user for e in bad)
        flags, recent, breach = [], deque(), False
        for e in ev:
            while recent and e.time - recent[0] > timedelta(hours=1):
                recent.popleft()
            if not e.ok:
                recent.append(e.time)
            elif len(recent) >= 5:
                breach = True
        if breach:
            flags.append("SUCCESS AFTER FAILURES")
        if peak([e.time for e in bad]) >= burst:
            flags.append("BURST")
        if len(users) >= 8 and failed / len(users) <= 3:
            flags.append("SPRAY")
        gaps = [(b.time - a.time).total_seconds() for a, b in zip(bad, bad[1:])]
        cv = statistics.pstdev(gaps) / statistics.fmean(gaps) if len(gaps) >= 9 and sum(gaps) else None
        if cv is not None and cv < 0.2:
            flags.append("REGULAR TIMING")
        if z > 3.5 and failed >= 5:
            flags.append("OUTLIER")
        priority = "High" if breach else "Medium" if flags else "-"
        sources.append({"ip": ip, "priority": priority, "attempts": len(ev), "failed": failed,
                        "users": len(users), "z": round(z, 1), "cv": "-" if cv is None else round(cv, 2),
                        "flags": ", ".join(flags), "top": users.most_common(8)})
    order = {"High": 0, "Medium": 1, "-": 2}
    sources.sort(key=lambda s: (order[s["priority"]], -s["failed"]))
    first, last = events[0].time, events[-1].time
    daily = last - first > timedelta(days=14)
    fmt, step = ("%Y-%m-%d", timedelta(days=1)) if daily else ("%m-%d %H:00", timedelta(hours=1))
    counts = Counter(e.time.strftime(fmt) for e in events if not e.ok)
    series, t = [], first.replace(minute=0, second=0, microsecond=0, **({"hour": 0} if daily else {}))
    while t <= last and len(series) < 5000:
        series.append((t.strftime(fmt), counts[t.strftime(fmt)]))
        t += step
    spikes = [z > 3.5 for z in robust_z([c for _, c in series])]
    return {"sources": sources, "series": series, "spikes": spikes, "events": len(events),
            "failed": sum(fails), "unit": "day" if daily else "hour"}

def export_csv(path, sources):
    keys = ["ip", "priority", "attempts", "failed", "users", "z", "cv", "flags"]
    def safe(v):   # block spreadsheet formula injection
        return "'" + v if isinstance(v, str) and v[:1] in "=+-@\t\r" and v != "-" else v
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(keys)
        w.writerows([safe(s[k]) for k in keys] for s in sources)
