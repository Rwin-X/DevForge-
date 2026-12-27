"""Lessons and challenges are JSON data. Checks run against the real network state."""
import json
from pathlib import Path

from . import project
from .analysis import analyze
from .builder import build
from .engine import Sim
from .topology import Topology

DATA = Path(__file__).resolve().parent.parent / "data"


class LessonError(ValueError):
    pass


def _read(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise LessonError(f"Cannot read {path.name}: {error}") from error


def load_lessons(*folders) -> list[dict]:
    lessons = []
    for folder in folders or (DATA / "lessons",):
        for path in sorted(Path(folder).glob("*.json")):
            for item in _read(path):
                if not {"id", "title", "text", "task", "network", "checks"} <= item.keys():
                    raise LessonError(f"{path.name}: a lesson is missing required keys.")
                lessons.append(item)
    return sorted(lessons, key=lambda l: (l.get("kind") == "challenge", l.get("level", 0), l["id"]))


def load_templates() -> dict[str, dict]:
    return {t["name"]: t["network"] for p in sorted((DATA / "templates").glob("*.json")) for t in [_read(p)]}


def load_glossary() -> dict:
    return _read(DATA / "glossary.json")


def check(lesson: dict, topology: Topology) -> list[tuple[str, bool, str]]:
    """Return (description, passed, detail) for every requirement."""
    return [_check(c, topology) for c in lesson["checks"]]


def _check(c: dict, t: Topology):
    kind = c["type"]
    if kind == "device":
        count = sum(d.kind == c["kind"] for d in t.devices.values())
        return f"At least {c['count']} {c['kind']}", count >= c["count"], f"found {count}"
    if kind == "no_finding":
        hits = [f.title for f in analyze(t, matrix=False).findings if f.code == c["code"]]
        return c.get("label", f"No '{c['code']}' problem"), not hits, hits[0] if hits else ""
    names = [c[k] for k in ("from", "device", "a", "b") if k in c]
    missing = [n for n in names if t.find(n) is None]
    if missing:
        return c.get("label", kind), False, f"Device {missing[0]} is missing."
    if kind == "link":
        a, b = t.find(c["a"]).id, t.find(c["b"]).id
        ok = any({l.a.device_id, l.b.device_id} == {a, b} and t.port_up(l.a.device_id, l.a.port)
                 for l in t.links.values())
        return f"{c['a']} has a working link to {c['b']}", ok, "" if ok else "No working link."
    if kind == "field":
        device = t.find(c["device"])
        owner = device.config.interfaces.get(c["port"]) if "port" in c else device.config
        actual = getattr(owner, c["attr"], None)
        where = f"{c['device']} {c.get('port', '')}".strip()
        return f"{where}: {c['attr']} is {c['value']}", actual == c["value"], f"currently {actual}"
    sim = Sim(t)
    source = t.find(c.get("from") or c.get("device")).id
    result = sim.run(kind, source, c.get("to", ""))
    expected = c.get("expect", True)
    label = c.get("label") or (f"{c.get('from') or c.get('device')}: {kind} {c.get('to', '')}".strip()
                               + ("" if expected else " must be blocked"))
    return label, result.ok == expected, "" if result.ok else str(result.failure)


class Progress:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.done: set[str] = set()
        try:
            self.done = set(json.loads(self.path.read_text(encoding="utf-8"))["done"])
        except (OSError, ValueError, KeyError, TypeError):
            pass

    def complete(self, lesson_id: str) -> None:
        self.done.add(lesson_id)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        project.write_text(json.dumps({"done": sorted(self.done)}), self.path)


def start(lesson: dict) -> Topology:
    return build(lesson["network"])
