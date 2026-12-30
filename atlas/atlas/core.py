"""Plain Markdown files in one folder. No database, no lock-in."""
import math
import os
import re
from pathlib import Path

LINK = re.compile(r"\[\[([^\[\]|\n]+)(\|[^\[\]\n]+)?\]\]")
TAG = re.compile(r"(?<!\S)#([^\W\d][\w\u200c/-]*)")
RESERVED = {"con", "prn", "aux", "nul", *(f"{p}{i}" for p in ("com", "lpt") for i in range(1, 10))}


def clean(name):
    name = name.strip()
    if (not name or name[0] == "." or name[-1] == "." or re.search(r'[<>:"/\\|?*\[\]\x00-\x1f]', name)
            or name.split(".")[0].lower() in RESERVED):
        raise ValueError(f"Invalid note name: {name!r}")
    return name


class Vault:
    def __init__(self, folder):
        self.folder = Path(folder)
        self.folder.mkdir(parents=True, exist_ok=True)

    def path(self, name):
        return self.folder / f"{clean(name)}.md"

    def names(self):
        return sorted((p.stem for p in self.folder.glob("*.md") if p.is_file()), key=str.casefold)

    def find(self, name):
        key = name.strip().casefold()
        return next((n for n in self.names() if n.casefold() == key), None)

    def read(self, name, errors="strict"):
        return self.path(name).read_text(encoding="utf-8-sig", errors=errors)

    def write(self, name, text):
        target = self.path(name)
        temp = target.with_suffix(".tmp")
        temp.write_text(text, encoding="utf-8")
        os.replace(temp, target)

    def create(self, name):
        found = self.find(name)
        if not found:
            found = clean(name)
            self.write(found, f"# {found}\n\n")
        return found

    def delete(self, name):
        self.path(name).unlink()

    def rename(self, old, new):
        """Rename a note and rewrite every [[link]] that points to it."""
        new, clash = clean(new), self.find(new)
        if clash and clash != old:
            raise ValueError(f"A note named {clash!r} already exists")
        self.path(old).rename(self.path(new))

        def swap(match):
            if match[1].strip().casefold() != old.casefold():
                return match[0]
            return f"[[{new}{match[2] or ''}]]"

        for name in self.names():
            try:
                text = self.read(name)
            except UnicodeDecodeError:
                continue
            changed = LINK.sub(swap, text)
            if changed != text:
                self.write(name, changed)
        return new

    def index(self):
        """{name: (text, linked names casefolded)}"""
        result = {}
        for name in self.names():
            text = self.read(name, errors="ignore")
            result[name] = text, {m[1].strip().casefold() for m in LINK.finditer(text)}
        return result

    def backlinks(self, target):
        return [n for n, (_, links) in self.index().items() if target.casefold() in links and n != target]

    def search(self, query):
        query = query.strip().casefold()
        if query.startswith("#"):
            return [n for n, (text, _) in self.index().items()
                    if query[1:] in (t.casefold() for t in TAG.findall(text))]
        return [n for n, (text, _) in self.index().items() if query in n.casefold() or query in text.casefold()]

    def graph(self, limit=150):
        index = self.index()
        names = list(index)[:limit]
        lookup = {n.casefold(): i for i, n in enumerate(names)}
        edges = {tuple(sorted((i, lookup[t]))) for i, n in enumerate(names) for t in index[n][1]
                 if t in lookup and lookup[t] != i}
        return names, sorted(edges)


def layout(count, edges, steps=120):
    """Small force-directed layout; returns points inside the unit square."""
    pos = [[math.cos(i * 2.4) * (i + 1) ** 0.5, math.sin(i * 2.4) * (i + 1) ** 0.5] for i in range(count)]
    for step in range(steps):
        force = [[-0.05 * x, -0.05 * y] for x, y in pos]
        for i in range(count):
            for j in range(i + 1, count):
                dx, dy = pos[i][0] - pos[j][0], pos[i][1] - pos[j][1]
                push = 1 / max(dx * dx + dy * dy, 0.01)
                for k, d in enumerate((dx, dy)):
                    force[i][k] += d * push
                    force[j][k] -= d * push
        for i, j in edges:
            for k in (0, 1):
                pull = (pos[j][k] - pos[i][k]) * 0.1
                force[i][k] += pull
                force[j][k] -= pull
        cap = 0.5 * (1 - step / steps) + 0.01
        for p, f in zip(pos, force):
            size = math.hypot(*f) or 1
            for k in (0, 1):
                p[k] += f[k] / size * min(size, cap)
    if not pos:
        return []
    lows = [min(p[k] for p in pos) for k in (0, 1)]
    spans = [max(p[k] for p in pos) - lows[k] for k in (0, 1)]
    return [tuple((p[k] - lows[k]) / spans[k] if spans[k] else 0.5 for k in (0, 1)) for p in pos]
