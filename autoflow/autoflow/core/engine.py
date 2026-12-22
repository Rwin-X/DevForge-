"""Rule engine: plan, execute and undo file operations. No Qt imports."""
import fnmatch, json, os, shlex, shutil, subprocess, time, zipfile
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path

ACTIONS = ("move", "copy", "rename", "zip", "trash", "run")
PARTIAL = (".part", ".crdownload", ".tmp")
HOME = Path.home() / ".autoflow"

@dataclass
class Rule:
    pattern: str = "*.pdf"      # several globs separated by ';'
    action: str = "move"
    target: str = "Documents"   # folder, rename template or command
    older_days: float = 0
    min_mb: float = 0

    def matches(self, path: Path) -> bool:
        st = path.stat()
        name = path.name.lower()
        globs = [g.strip().lower() for g in self.pattern.split(";") if g.strip()]
        return (any(fnmatch.fnmatch(name, g) for g in globs)
                and time.time() - st.st_mtime >= self.older_days * 86400
                and st.st_size >= self.min_mb * 1024 * 1024)

def load(name, default):
    try:
        return json.loads((HOME / name).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default

def save(name, data):
    HOME.mkdir(exist_ok=True)
    tmp = HOME / (name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    tmp.replace(HOME / name)

def save_config(source, rules):
    save("config.json", {"source": source, "rules": [asdict(r) for r in rules]})

def load_config():
    cfg = load("config.json", {})
    return cfg.get("source", ""), [Rule(**r) for r in cfg.get("rules", [])] or [Rule()]

def unique(path: Path) -> Path:
    candidate, i = path, 1
    while candidate.exists():
        candidate = path.with_name(f"{path.stem} ({i}){path.suffix}")
        i += 1
    return candidate

def _key(path: Path, rule: Rule) -> str:
    st = path.stat()
    return f"{path}|{st.st_mtime_ns}|{st.st_size}|{rule.pattern}|{rule.action}|{rule.target}"

def plan(source: str, rules, settle=0):
    """Return [(file, rule, destination)]. The first matching rule wins."""
    root = Path(source).expanduser()
    if not source or not root.is_dir():
        raise ValueError("Select an existing source folder")
    done, ops = set(load("done.json", [])), []
    for f in sorted(root.iterdir()):
        if (not f.is_file() or f.is_symlink() or f.name.startswith(".")
                or f.suffix.lower() in PARTIAL or time.time() - f.stat().st_mtime < settle):
            continue
        rule = next((r for r in rules if r.matches(f)), None)
        if rule is None or _key(f, rule) in done:
            continue
        if rule.action in ("move", "copy", "run", "rename") and not rule.target.strip():
            raise ValueError(f"Rule '{rule.pattern}' needs a target")
        folder = root / Path(rule.target).expanduser()
        if rule.action in ("move", "copy"):
            dst = folder / f.name
        elif rule.action == "zip":
            dst = (folder if rule.target else root) / (f.name + ".zip")
        elif rule.action == "trash":
            dst = root / ".autoflow_trash" / f.name
        elif rule.action == "rename":
            date = datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d")
            new = rule.target.format(name=f.stem, ext=f.suffix, date=date)
            if Path(new).name != new:
                raise ValueError("Rename template must be a file name, not a path")
            if new == f.name:
                continue
            dst = root / new
        else:
            dst = None
        if dst is not None and dst.parent == root and dst.name == f.name:
            continue
        ops.append((f, rule, dst))
    return ops

def execute(source, rules, settle=0):
    log, batch, done = [], [], load("done.json", [])
    history = load("journal.json", [])
    for src, rule, dst in plan(source, rules, settle):
        try:
            key, act = _key(src, rule), rule.action
            if dst is not None:
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst = unique(dst)
            if act == "copy":
                shutil.copy2(src, dst)
            elif act == "zip":
                with zipfile.ZipFile(dst, "x", zipfile.ZIP_DEFLATED) as z:
                    z.write(src, src.name)
            elif act == "run":
                args = shlex.split(rule.target, posix=os.name != "nt")
                subprocess.run([a.replace("{file}", str(src)) for a in args],
                               check=True, capture_output=True, timeout=300)
            else:
                shutil.move(src, dst)
            marks = [key] if act in ("copy", "zip", "run") else []
            if act in ("copy", "zip", "rename"):   # never process our own output
                marks.append(_key(dst, rule))
            if marks:
                done += marks
                save("done.json", done)
            if dst is not None:
                batch.append([act, str(src), str(dst), marks])
                save("journal.json", history + [batch])
            log.append(f"OK    {act:6} {src.name} -> {dst or rule.target}")
        except Exception as exc:           # one bad file must not stop the batch
            log.append(f"FAIL  {src.name}: {exc}")
    return log

def undo():
    history, log, failed = load("journal.json", []), [], []
    if not history:
        return ["Nothing to undo"]
    done = set(load("done.json", []))
    for act, src, dst, marks in reversed(history.pop()):
        try:
            if act in ("copy", "zip"):
                Path(dst).unlink()
            else:
                shutil.move(dst, unique(Path(src)))
            done -= set(marks)
            log.append(f"UNDO  {Path(dst).name}")
        except OSError as exc:
            failed.insert(0, [act, src, dst, marks])
            log.append(f"FAIL  {exc}")
    save("done.json", sorted(done))
    save("journal.json", history + ([failed] if failed else []))
    return log
