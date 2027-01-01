"""Player-independent settings checks. All file bytes originate in this test."""
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import settings_cycle, settings_count, sample, header, frame_text, FRAMES
from layout import require, read_json
from slot_cases import binary
from support import run

MODE = (1920, 1080)
ORIGIN = (-2000, 107)


@dataclass
class Run:
    code: bytes
    frames: list
    previous: bytes
    origin: tuple
    boot: dict
    trace: list
    saved: bytes
    closed: bytes


def experiment(model, code, frames, previous=b"", origin=(), save=False, catalog=None, gdi=False,
               references=False):
    with TemporaryDirectory(prefix="system-probe-") as tmp:
        path, old = Path(tmp)/"script.hcb", Path(tmp)/"old.bin"
        path.write_bytes(code)
        args = [path, "1920x1080"]
        if catalog is not None:
            names = Path(tmp)/"fonts.txt"
            names.write_bytes(catalog)
            args.extend(("--catalog", names))
        if gdi:
            args.append("--gdi")
        if previous:
            old.write_bytes(previous)
            args.extend(("--settings", old))
        else:
            args.append("--fresh")
        data = frame_text(frames).encode("ascii")
        detail = ["--references"] if references else []
        boot, = run(model, ["settings-boot", *args, *detail])
        if catalog is not None:
            detail.append("--text-pixels")
        trace = run(model, ["schedule", *args, *detail], stdin=data) if frames else []
        export = ["settings-export", *args]
        if origin:
            export += ["--origin", *origin]
        saved = binary(model, [*export, "--last-save"], data) if save else b""
        closed = binary(model, export, data)
        return Run(code, frames, previous, origin, boot, trace, saved, closed)


def predictions(model):
    runs = {}
    f = FRAMES["settings_cycle"]
    first = runs["cycle"] = experiment(model, settings_cycle(), f, origin=ORIGIN, save=True)
    for key, prior in (("from_save", first.saved), ("from_close", first.closed)):
        runs[key] = experiment(model, settings_cycle(), f, previous=prior)
    # An independent model file. The next fresh reference machine never
    # executed the program which wrote this value.
    distinct = experiment(model, settings_cycle(13579), f[:1], origin=ORIGIN, save=True)
    require(first.saved[:4] == distinct.saved[:4] and first.saved[8:] == distinct.saved[8:] and
            first.saved[4:8] != distinct.saved[4:8], "source marker changed other fields")
    runs["from_model"] = experiment(model, settings_cycle(), f, previous=distinct.saved)
    for key, mode in (("window",0), ("fit",1), ("exclusive",-1)):
        code = settings_count(1, 0, mode, 0)
        closed = runs[key] = experiment(model, code, [sample(3)], origin=(23,42))
        runs[key+"_boot"] = experiment(model, code, [], previous=closed.closed)
    for i, (key, counts) in enumerate(read_json("samples").items()):
        code = settings_count(counts["globals"], counts["volatile"], (0,1,-1)[i%3],
                              (7,5,-5,-4,-3,-2,-1)[i])
        first_run = runs[key] = experiment(model, code, [sample(17)], origin=(140-i,100+i))
        runs[key+"_boot"] = experiment(model, code, [], previous=first_run.closed)
    return runs


def inspect(model, payload, count):
    with TemporaryDirectory(prefix="system-read-") as tmp:
        path = Path(tmp)/"synthetic.bin"
        path.write_bytes(payload)
        result, = run(model, ["settings", path, count])
        require(result["bytes"] == len(payload) and result["round_trip"], "settings size")
        require(binary(model, ["settings-repack", path, count]) == payload, "settings repack")
    p = count*8
    require(result["sections"] == dict(system_globals=0, window=p, thumbnail=p+12,
            read_text=p+20, flags=p+20+2**20, font=p+276+2**20, end=len(payload)), "layout")
    return dict(result, sha256=sha256(payload).hexdigest())


def summary(model, experiments):
    tests, files = {}, {}
    for name, trial in experiments.items():
        h = header(trial.code)
        tests[name] = dict(globals=h.globals, system=h.volatile, boot=trial.boot,
                           instructions=sum("op" in step for step in trial.trace))
        if trial.saved:
            files[name+"_save"] = inspect(model, trial.saved, h.volatile)
        files[name] = inspect(model, trial.closed, h.volatile)
    markers = {}
    for key in ("from_save", "from_close", "from_model"):
        steps = [r for r in experiments[key].trace if "op" in r]
        require(next(r for r in steps if r.get("native") == "TextTest")["result"] == [0,0],
                "already-read text should yield nil")
        markers[key] = steps[-1]["globals"][0][1]
    require(markers == dict(from_save=777, from_close=999, from_model=13579), "wrong restart")
    last = [r for r in experiments["cycle"].trace if "op" in r][-1]["globals"]
    require(last[0] == [2,111] and last[2] == [2,999], "wrong rollback boundary")
    require(experiments["fit"].closed == experiments["exclusive"].closed and
            experiments["window"].closed != experiments["fit"].closed, "saved mode collapse")
    return dict(tests=tests, files=files, files_per_image=len(files), boot_tests=len(tests),
                bytes_per_image=sum(item["bytes"] for item in files.values()),
                instructions_per_image=sum(item["instructions"] for item in tests.values()),
                rollback=dict(ordinary=last[0][1], system=last[2][1]), restarts=markers)
