"""Folder scanning, duplicates, format conversion and journaled batch actions."""
import csv, hashlib, json, os, shutil, subprocess, zipfile
from datetime import datetime
from pathlib import Path
from . import engine

CATEGORIES = {"Images": "png jpg jpeg webp bmp gif tif tiff ico svg", "Video": "mp4 mkv avi mov webm",
    "Audio": "mp3 wav flac ogg m4a", "Documents": "pdf doc docx txt md odt ppt pptx",
    "Data": "csv json xlsx xml yaml yml", "Archives": "zip rar 7z gz tar",
    "Code": "py js ts c cpp h go sh html css dart"}
IMAGE_IN = {"png", "jpg", "jpeg", "webp", "bmp", "gif", "tif", "tiff", "ico"}
VIDEO, AUDIO = set(CATEGORIES["Video"].split()), set(CATEGORIES["Audio"].split())
TARGETS = ("png", "jpg", "webp", "pdf", "ico", "bmp", "tiff", "json", "csv", "mp4", "mkv", "mp3", "wav", "flac")

def ext(path):
    return Path(path).suffix.lower().lstrip(".")

def category(path):
    return next((c for c, e in CATEGORIES.items() if ext(path) in e.split()), "Other")

def scan(root, recursive=False):
    """Return [(path, size, mtime)], skipping hidden entries and symlinks."""
    out = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if recursive and not d.startswith(".")]
        for n in names:
            p = Path(folder, n)
            if not n.startswith(".") and not p.is_symlink():
                st = p.stat()
                out.append((p, st.st_size, st.st_mtime))
    return sorted(out)

def duplicates(entries, check=lambda: None):
    """Extra copies only: the first file of each identical group is not returned."""
    sizes, seen, extra = {}, set(), set()
    for p, size, _ in entries:
        sizes.setdefault(size, []).append(p)
    for group in (g for g in sizes.values() if len(g) > 1):
        for p in group:
            check()
            with p.open("rb") as fh:
                digest = hashlib.file_digest(fh, "sha256").hexdigest()
            (extra if digest in seen else seen).add(p if digest in seen else digest)
    return extra

def convert(src, dst):
    a, b = ext(src), ext(dst)
    if (a in VIDEO and b in VIDEO | AUDIO) or (a in AUDIO and b in AUDIO):
        tool = shutil.which("ffmpeg")
        if not tool:
            raise RuntimeError("ffmpeg was not found in PATH")
        done = subprocess.run([tool, "-nostdin", "-v", "error", "-y", "-i", str(src), str(dst)],
                              capture_output=True, text=True, errors="replace", timeout=3600)
        if done.returncode:
            raise RuntimeError(done.stderr.strip()[-200:])
    elif a in IMAGE_IN and b not in ("json", "csv"):
        from PIL import Image, ImageOps
        with Image.open(src) as raw:
            img = ImageOps.exif_transpose(raw)
            if b in ("jpg", "pdf", "bmp"):
                rgba = img.convert("RGBA")
                img = Image.new("RGB", rgba.size, "white")
                img.paste(rgba, mask=rgba.getchannel("A"))
            img.save(dst)
    elif (a, b) == ("csv", "json"):
        with open(src, newline="", encoding="utf-8-sig") as fh:
            rows = list(csv.DictReader(fh))
        dst.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    elif (a, b) == ("json", "csv"):
        rows = json.loads(src.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
            raise ValueError("JSON must be a non-empty list of objects")
        with open(dst, "w", newline="", encoding="utf-8-sig") as fh:
            writer = csv.DictWriter(fh, list(dict.fromkeys(k for r in rows for k in r)))
            writer.writeheader()
            writer.writerows(rows)
    else:
        raise ValueError(f"Cannot convert {a or 'no extension'} to {b}")

def apply(action, paths, root, arg="", check=lambda: None):
    """action: convert, extension, rename, organize, trash, zip. Returns log lines."""
    root, log, batch = Path(root), [], []
    history = engine.load("journal.json", [])
    def record(kind, src, dst):
        batch.append([kind, str(src), str(dst), []])
        engine.save("journal.json", history + [batch])
        log.append(f"OK    {action}: {src.name} -> {dst.name}")
    if action == "zip":
        dst = engine.unique(root / "archive.zip")
        with zipfile.ZipFile(dst, "x", zipfile.ZIP_DEFLATED) as z:
            for p in paths:
                check()
                z.write(p, os.path.relpath(p, root))
        record("zip", root, dst)
        return log
    for n, src in enumerate(paths, 1):
        check()
        try:
            kind = "move"
            if action == "convert":
                if ext(src) == arg:
                    continue
                kind, dst = "copy", src.with_suffix("." + arg)
            elif action == "extension":
                dst = src.with_suffix("." + arg.strip(". "))
            elif action == "rename":
                date = datetime.fromtimestamp(src.stat().st_mtime).strftime("%Y-%m-%d")
                name = arg.format(name=src.stem, ext=src.suffix, date=date, n=n)
                if Path(name).name != name:
                    raise ValueError("Template must be a file name, not a path")
                dst = src.with_name(name)
            elif action == "organize":
                dst = root / category(src) / src.name
            else:
                dst = root / ".autoflow_trash" / src.name
            if dst == src:
                continue
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst = engine.unique(dst)
            if kind == "copy":
                try:
                    convert(src, dst)
                except Exception:
                    dst.unlink(missing_ok=True)
                    raise
            else:
                shutil.move(src, dst)
            record(kind, src, dst)
        except Exception as exc:
            log.append(f"FAIL  {src.name}: {exc}")
    return log
