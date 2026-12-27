"""Versioned JSON project format (version 2; version 1 files are upgraded on load)."""
import json
import math
import os
import tempfile
from dataclasses import MISSING, asdict, fields, is_dataclass
from pathlib import Path
from typing import get_args, get_origin, get_type_hints

from .fields import check_config
from .models import Device, Layer, Link, Shape
from .topology import LAYERS, SHAPE_KINDS, Topology

FORMAT, VERSION = "netcanvas", 2
MAX_BYTES = 20 * 1024 * 1024


class ProjectError(ValueError):
    pass


def to_dict(topology: Topology) -> dict:
    return {"format": FORMAT, "version": VERSION,
            "layers": {k: asdict(v) for k, v in topology.layers.items()},
            **{name: [asdict(o) for o in getattr(topology, name).values()]
               for name in ("devices", "links", "shapes")}}


def parse(tp, value, where: str):
    """Build a value of type tp from JSON data, naming the exact place of any problem."""
    origin = get_origin(tp)
    if is_dataclass(tp):
        if not isinstance(value, dict):
            raise ProjectError(f"{where} must be an object.")
        hints, out = get_type_hints(tp), {}
        for f in fields(tp):
            if f.name in value:
                out[f.name] = parse(hints[f.name], value[f.name], f"{where}.{f.name}")
            elif f.default is MISSING and f.default_factory is MISSING:
                raise ProjectError(f"{where} is missing '{f.name}'.")
        return tp(**out)
    if origin is list and isinstance(value, list):
        return [parse(get_args(tp)[0], v, f"{where}[{i}]") for i, v in enumerate(value)]
    if origin is dict and isinstance(value, dict):
        return {k: parse(get_args(tp)[1], v, f"{where}.{k}") for k, v in value.items()}
    if tp is float and type(value) in (int, float):
        if abs(value) <= 1e12 and math.isfinite(value):
            return float(value)
        raise ProjectError(f"{where} must be a finite number.")
    if tp in (int, str, bool) and type(value) is tp:
        return value
    raise ProjectError(f"{where} has the wrong type.")


def from_dict(data) -> Topology:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ProjectError("This is not a NetCanvas project.")
    if data.get("version") not in (1, VERSION):
        raise ProjectError(f"Unsupported project version {data.get('version')!r}; expected {VERSION}.")
    topology = Topology()
    where = "project"
    try:
        for name, cls in (("devices", Device), ("links", Link), ("shapes", Shape)):
            raw_list = data.get(name, [] if name == "shapes" else None)
            if not isinstance(raw_list, list):
                raise ProjectError(f"project is missing '{name}'.")
            for i, raw in enumerate(raw_list):
                where = f"{name}[{i}]"
                item = parse(cls, raw, where)
                if name == "devices":
                    topology.add_device(item)
                    check_config(item.kind, item.config)
                elif name == "links":
                    topology.add_link(item)
                else:
                    _check_shape(topology, item)
                    topology.put("shapes", item.id, item)
        for name, raw in dict(data.get("layers", {})).items():
            if name in LAYERS:
                topology.layers[name] = parse(Layer, raw, f"layers.{name}")
    except ProjectError:
        raise
    except (ValueError, TypeError, OverflowError) as error:
        raise ProjectError(f"{where}: {error}") from error
    return topology


def _check_shape(topology, shape: Shape) -> None:
    if shape.kind not in SHAPE_KINDS:
        raise ProjectError(f"Unknown drawing type '{shape.kind}'.")
    if shape.id in topology.shapes:
        raise ProjectError(f"Duplicate drawing id '{shape.id}'.")
    needed = 1 if shape.kind in ("text", "note", "pen") else 2
    if len(shape.points) < needed or any(len(p) != 2 for p in shape.points):
        raise ProjectError("A drawing has too few or malformed points.")


def write_text(text: str, path: str | Path) -> None:
    """Atomic write, so a crash never leaves a half-written file."""
    path = Path(path)
    handle, temp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)
        os.replace(temp, path)
    finally:
        if os.path.exists(temp):
            os.unlink(temp)


def write(data: dict, path: str | Path) -> None:
    write_text(json.dumps(data, indent=1), path)


def load(path: str | Path) -> Topology:
    path = Path(path)
    try:
        if path.stat().st_size > MAX_BYTES:
            raise ProjectError("The file is too large to be a NetCanvas project.")
        data = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise ProjectError(f"Cannot read the file: {error.strerror}.") from error
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as error:
        raise ProjectError("The file is not valid JSON.") from error
    return from_dict(data)
