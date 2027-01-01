"""Small helpers shared by the offline and optional x86 verification suites."""
from collections import Counter
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fixtures import (FRAMES, CARDS, MOUNTS, MOVIES, SCHEDULES, ROOT, NAMES, CASES, window, require,
                      read_json, frame_text)

DEFAULT_MODEL = ROOT / "build" / ("fvp-model.exe" if os.name == "nt" else "fvp-model")
SCREENS = (
    (14, ()), (14, ((3840, 2160),)), (14, ((1920, 1080), (3840, 2160))),
    (14, ((1920, 1200), (3840, 2160), (1920, 1080))),
    (15, ((1920, 1080), (1920, 1200))), (16, ((2560, 1440), (3840, 2160))),
    (17, ((3840, 2160), (640, 480))), (255, ((640, 480),)))
LIMITS = ((0, 0), (8, 8), (1023, 1024), (1024, 1024), (1025, 16), (8, 1025),
          (1920, 1080), (3840, 2160))


def cases():
    for generate in CASES:
        yield generate.__name__, generate(), ()
    yield "window_matched", window(), ((3840, 2160), (1920, 1080))


def run(model, args, expected_error=None, stdin=None):
    result = subprocess.run([str(model), *map(str, args)], input=stdin, capture_output=True, timeout=30)
    if expected_error:
        require(result.returncode != 0 and expected_error in result.stderr.decode("utf-8", "replace"),
                f"expected error {expected_error!r}, got {result.stderr[:120]}")
        return []
    require(result.returncode == 0, f"unexpected failure: {result.stderr[:160]}")
    return list(map(json.loads, result.stdout.splitlines()))


def screen_args(available):
    return [f"{w}x{h}" for w, h in available]


def options(name):
    return dict(frames=FRAMES.get(name), cards=CARDS.get(name), schedule=name in SCHEDULES,
                confirm=name == "dialog_yes", mounts=MOUNTS.get(name), movies=MOVIES.get(name))


def trace(model, data, available=(), expected_error=None, frames=None, cards=None, schedule=False,
          confirm=False, mounts=None, movies=None, font=None, text_pixels=False, hd_text=False,
          catalog=None, gdi=False, system_fonts=None, codepage=None, references=False, voices=False):
    with TemporaryDirectory(prefix="fvp-model-") as tmp:
        script = Path(tmp) / "原创测试.hcb"
        script.write_bytes(data)
        args = screen_args(available)
        if voices:
            args.append("--voices")
        if references:
            args.append("--references")
        if font:
            args.extend(("--font", font))
        if codepage is not None:
            args.extend(("--codepage", str(codepage)))
        if catalog is not None:
            path = Path(tmp) / "字体.txt"
            path.write_bytes(catalog)
            args.extend(("--catalog", path))
        if system_fonts is not None:
            args.extend(("--system-fonts", str(system_fonts)))
        if gdi:
            args.append("--gdi")
        if text_pixels:
            args.append("--text-pixels")
        if hd_text:
            args.append("--hd-text")
        if confirm:
            args.append("--confirm-exit")
        for movie, events in (movies or {}).items():
            args.extend(("--movie-events", movie, events))
        for i, (option, key, raw) in enumerate(mounts or ()):
            path = Path(tmp) / f"资源-{i}.bin"
            path.write_bytes(raw)
            args.extend((option, key, path))
        for slot, raw in (cards or {}).items():
            path = Path(tmp) / f"测试卡-{slot}.nvsg"
            path.write_bytes(raw)
            args.extend(("--nvsg", slot, path))
        if frames is None:
            return run(model, ["trace", script, *args], expected_error)
        rows = frame_text(frames)
        return run(model, ["schedule" if schedule else "frames", script, *args],
                   expected_error, rows.encode("ascii"))


def digest(obj):
    raw = json.dumps(obj, ensure_ascii=True, sort_keys=True, separators=(",", ":"))
    return sha256(raw.encode("ascii")).hexdigest()


def summary(traces):
    ops, api = Counter(), Counter()
    tests = {}
    for name, rows in traces.items():
        ops.update(row["op"] for row in rows if "op" in row)
        api.update(row["native"] for row in rows if "native" in row)
        count = sum("op" in row for row in rows)
        tests[name] = dict(steps=count, trace_sha256=digest(rows))
        if count < len(rows):
            tests[name]["sweeps"] = len(rows) - count
    require(sorted(ops) == list(range(40)), "missing opcode coverage")
    return dict(tests=tests, steps_per_image=sum(ops.values()),
                opcode_steps={NAMES[i]: ops[i] for i in sorted(ops)},
                syscall_steps=dict(sorted(api.items())))


def reference_stats(model, folders):
    for folder in folders:
        for profile in read_json("profiles"):
            path = Path(folder) / profile["hcb"]
            if not path.is_file():
                continue
            actual, = run(model, ["inspect", path])
            stats = read_json("samples")[profile["id"]]
            for key in ("mode", "entry", "globals", "volatile", "instructions", "functions", "tail_bytes"):
                require(actual[key] == stats[key], f"inspect mismatch: {profile['id']} {key}")
            imports = {r["script_id"]: r for r in read_json("syscalls") if r["script_id"] is not None}
            require(len(actual["imports"]) == len(imports), "wrong link count")
            for i, native in enumerate(actual["imports"]):
                require(native["id"] == i, "script id")
                for key in ("name", "arity", "handler_rva"):
                    require(native[key] == imports[i][key], "linking mismatch")
