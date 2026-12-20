"""UE 5.8.4 Live Link for Maya | shared protocol, strict profile validation and coordinate conversion."""

import hashlib
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
VERSION = 1
MAX_PROPS = 32


def module(name):
    spec = importlib.util.spec_from_file_location("gemview_" + name, ROOT / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wire = module("transport")


def profile(path=None):
    path = Path(path or ROOT / "profile.json")
    cfg = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    limits = {"subjects": (16, ("root", "subject")), "props": (MAX_PROPS, ("node", "actor"))}
    if not isinstance(cfg, dict) or cfg.keys() - limits.keys():
        raise ValueError("profile.json must contain only subjects and props")
    for key, (limit, fields) in limits.items():
        rows = cfg.setdefault(key, [])
        if not isinstance(rows, list) or len(rows) > limit:
            raise ValueError(f"{key} must be a list with at most {limit} entries")
        seen = set()
        for row in rows:
            if not isinstance(row, dict) or row.keys() != set(fields):
                raise ValueError(f"{key} requires {fields}")
            for field, val in row.items():
                if (
                    not isinstance(val, str)
                    or not val.strip()
                    or len(val.encode()) > 160
                    or val != val.strip()
                ):
                    raise ValueError(f"Invalid {field}")
                pair = (field, val.casefold())
                if field in ("root", "node") and (
                    not val.startswith("|")
                    or any(token in val for token in ("*", "?", "[", "]", "||", "."))
                    or val.endswith("|")
                ):
                    raise ValueError("Use the full Maya DAG path for " + field)
                if pair in seen:
                    raise ValueError(f"Duplicate {field}: {val}")
                seen.add(pair)
    return cfg


def signature(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()[:16]


def vector(obj, n, limit=1e7):
    if (
        not isinstance(obj, (list, tuple))
        or len(obj) != n
        or not all(type(v) in (int, float) and -limit < v < limit for v in obj)
    ):
        raise ValueError("Invalid pose")
    return list(obj)


def transform(m, zup=False):
    # Rigid transforms only. Maya +X forward, +Y up (or +Z for Z-up).
    m = vector(m, 16)

    def mapped(i):
        x, y, z = m[i : i + 3]
        return [x, -y, z] if zup else [x, z, y]

    return mapped(12) + wire.angles(mapped(0), mapped(8 if zup else 4))


def camera(m, zup, horizontal_fov, panel_aspect, editor_aspect):
    p, f, up = wire.camera_axes(vector(m, 16), zup)
    fov = wire.fit_fov(horizontal_fov, panel_aspect, editor_aspect)
    if not 5 <= fov <= 170:
        raise ValueError("Camera FOV out of range")
    return p + wire.angles(f, up) + [fov]


def near(a, b):
    return len(a) == len(b) and all(
        abs((x - y + 180) % 360 - 180 if 3 <= i < 6 else x - y) < 0.003
        for i, (x, y) in enumerate(zip(a, b))
    )


def tick_at(frame, fps, rate):
    vector([frame, fps], 2)
    if not 1 <= fps <= 240 or not rate.numerator or not rate.denominator:
        raise ValueError("Invalid frame rate")
    return round(frame * rate.numerator / (rate.denominator * fps))


def validate(pkt, cfg):
    if pkt.get("version") != VERSION or pkt.get("profile") != signature(cfg):
        raise ValueError("Profile mismatch. Restart both scripts.")
    if pkt.get("camera") is not None:
        cam = vector(pkt["camera"], 7)
        if not 5 <= cam[6] <= 170 or type(pkt.get("slot")) is not int or pkt["slot"] not in (0, 1):
            raise ValueError("Invalid camera")
    poses = pkt.get("props", [])
    if not isinstance(poses, list) or (poses and len(poses) != len(cfg["props"])):
        raise ValueError("Invalid prop count")
    for pose in poses:
        vector(pose, 6)
    if pkt.get("sequence"):
        vector([pkt.get("frame"), pkt.get("fps")], 2)
        if not 1 <= pkt["fps"] <= 240:
            raise ValueError("Invalid fps")
