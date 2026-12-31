"""Synthetic renderer inputs, independent of the optional x86 emulator."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fixtures import (Fixture, layer_demo, layer_mix, layer_depth, layer_overlay, projected_card, history, fades,
                      transition, moving_card, snow_layer, stage, movie_layer, movie_stage, window_stage,
                      save_stage, load_layers, FRAMES, frame_text)
from support import run, digest

HD, QHD, UHD = (1920, 1080), (2560, 1440), (3840, 2160)
PANEL = (2560, 1600)


def probes():
    for name, size in (("hd", HD), ("qhd", QHD), ("uhd", UHD)):
        for mode, word in enumerate(("window", "fit", "exclusive")):
            yield name + "_" + word, dict(canvas=size, monitor=size, mode=mode, sprite=dict(size=size))
        yield name + "_tiles", dict(canvas=size, monitor=size, sprite=dict(size=size, single=False))
        yield name + "_preview", dict(canvas=size, monitor=size, preview=True,
                                     sprite=dict(size=size, single=False))
    for name, size, output in (("panel", UHD, PANEL), ("wide", UHD, (3440, 1440)),
                               ("portrait", UHD, (1080, 1920)), ("down", UHD, HD),
                               ("up", HD, UHD), ("tall", (1920, 1200), UHD),
                               ("odd", (1921, 1081), (1365, 769))):
        yield name, dict(canvas=size, monitor=output, sprite=dict(size=size))
    for name, size in (("576", (1024, 576)), ("577", (1024, 577)), ("584", (1024, 584)),
                       ("narrow", (768, 1024)), ("odd", (1921, 1081))):
        yield "preview_" + name, dict(canvas=size, monitor=HD, preview=True)
    yield "square_only", dict(canvas=QHD, monitor=HD, preview=True, square=True,
                              sprite=dict(size=(641, 200)))
    yield "no_exclusive_match", dict(canvas=UHD, monitor=HD, mode=2)
    yield "panel_tiles", dict(canvas=UHD, monitor=PANEL, sprite=dict(size=UHD, single=False))
    yield "lost", dict(canvas=UHD, monitor=UHD, mode=2, present_result=0x88760868)
    yield "invalid_call", dict(canvas=HD, monitor=QHD, present_result=0x8876086C)
    yield "max_tiles", dict(canvas=UHD, monitor=UHD, sprite=dict(size=(4096, 4096), single=False))
    for name, attrs in (
            ("crop", dict(crop=(242, 194, 234, 302), alpha=132)),
            ("negative_crop", dict(crop=(-100, -60, 250, 226))),
            ("padded", dict(crop=(765, 402, 26, 130))),
            ("outside", dict(crop=(1024, 0, 2, 1))),
            ("hidden", dict(alpha=0)), ("add", dict(blend=1, alpha=60)),
            ("angle", dict(angle=900, op=(201, -12), scale=(1500, 600))),
            ("pivot", dict(angle=1500, scale=(1200, 750))),
            ("flip", dict(angle=3599, scale=(1000, 1200)))):
        image = dict(size=(767, 462), single=False, origin=(15, -23), pivot=(80, 90),
                     xy=(350, 23), parent=(14, 71), **attrs)
        yield name, dict(canvas=UHD, monitor=UHD, mode=0, sprite=image)


def layers():
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("WindowMode", 1).call("PrimSetTile", 1, 2, 200, 120, 5, 5).call("PrimGroupIn", 1, 0)
    yield "center_fit", f.call("ThreadNext").emit("ret").finish(), UHD, [], dict(
        center_zero=True, mode=1)
    yield "center_overlay", layer_overlay(), UHD, [(21, UHD), (22, (513, 257))], dict(
        center_zero=True, preview=True)
    yield "center_movie", movie_layer(), UHD, [], dict(center_zero=True, movie=dict(size=UHD))
    yield "center_snow", snow_layer(), UHD, [(555, (128, 64))], dict(ticks=55, center_zero=True)
    yield "center_mask", transition("art/wipe", True, 0), (640, 480), [], dict(
        center_zero=True, ticks=500, mask=(640, 480))
    yield "center_history", history(), UHD, [], dict(center_zero=True)
    for t in (0, 55, 350, 1700):
        yield f"snow_uhd_{t}", snow_layer(), UHD, [(555, (128, 64))], dict(ticks=t)
    yield "snow_off", snow_layer(14, False), HD, [(555, (128, 64))]
    yield "snow_flat", snow_layer(14, flat=True), HD, [(555, (128, 64))], dict(ticks=30)
    for t in (0, 249, 250, 500, 999, 1000):
        yield f"moving_{t}", moving_card(), UHD, [(9, (512, 320))], dict(ticks=t)
    yield "hcb_card", layer_demo(), UHD, [(21, UHD)]
    yield "hcb_cg_depth", projected_card(), HD, [(21, UHD)]
    yield "hcb_cg_half", projected_card(500, False), HD, [(21, UHD)]
    yield "hcb_cg_qhd", projected_card(750, False), HD, [(21, QHD)]
    for name, size, changes in (
            ("vis", UHD, ((200, 113),)),
            ("stars", UHD, ((96, 72), (160, 90), (160, 90), (201, 150))),
            ("max", HD, ((20, 15), (200, 150))),
            ("restore", UHD, ((200, 113), (20, 15), (96, 72)))):
        f = Fixture(mode=17 if size == UHD else 14).label("main").emit("init", 0, 0)
        for dims in changes:
            f.call("SaveThumbSize", *dims)
        yield "hcb_preview_" + name, f.call("ThreadNext").emit("ret").finish(), size, [], dict(preview=True)
    yield "hcb_overlay", layer_overlay(), UHD, [(21, UHD), (22, (513, 257))]
    yield "hcb_mix", layer_mix(), HD, [(7, (720, 520)), (12, (115, 139)), (4099, (800, 180))]
    yield "hcb_depth", layer_depth(), HD, [(9, (128, 192))]
    f = Fixture().label("main").emit("init", 0, 0)
    for i in (1, 2, 3, 4):
        f.call("PrimSetTile", i, 2, 11 * i, 42, 5, 5).call("PrimGroupIn", i, 5)
    f.call("PrimGroupIn", 5, 0).call("PrimSetXY", 5, 22, -5)
    f.call("PrimGroupMove", 4, 1).call("PrimSetDraw", 3, 0)
    f.call("PrimSetAlpha", 4, 113).call("PrimSetBlend", 4, 1)
    from copy import deepcopy
    yield "hcb_order", deepcopy(f).call("ThreadNext").emit("ret").finish(), HD, []
    f.call("PrimSetNull", 5)
    yield "hcb_detach", f.call("ThreadNext").emit("ret").finish(), HD, []
    yield "history", history(), UHD, []
    yield "history_transform", history(True), UHD, []
    yield "movie_empty", movie_layer(), UHD, []
    for name, size, caps, kind in (
            ("native", UHD, 0, "plain"), ("rounded", UHD, 2, "plain"),
            ("square", (2048, 900), 34, "plain"), ("conditional", HD, 258, "plain"),
            ("hd", HD, 0, "plain"), ("stretch", HD, 2, "stretch"),
            ("transform", (781, 487), 2, "transform"), ("hidden", HD, 2, "hidden")):
        yield "movie_"+name, movie_layer(kind), UHD, [], dict(movie=dict(size=size, caps=caps))
    for w in (5, 6, 7, 8, 9, 127):
        yield f"movie_rgb_{w}", movie_layer(), UHD, [], dict(
            movie=dict(size=(w, -7 if w == 7 else 7), caps=2, upload=True))
    yield "movie_pending", movie_layer(), UHD, [], dict(movie=dict(size=HD, ready=False))
    yield "fade_rect", fades(), HD, [], dict(ticks=500)
    for t in (0, 500, 1000):
        yield f"fade_in_{t}", transition(None), UHD, [], dict(ticks=t)
        yield f"fade_out_{t}", transition(1), UHD, [], dict(ticks=t)
    for t in (0, 500, 750, 1000):
        yield f"mask_soft_{t}", transition("art/wipe", True, 0), (640, 480), [], dict(
            ticks=t, mask=(640, 480))
    # After capturing a populated previous frame, display only the mask quad.
    f = Fixture(mode=17).label("main").emit("init", 0, 0)
    f.call("Dissolve", 1000, "art/wipe", None, None, None, None, None)
    yield "mask_test", f.call("ThreadNext").emit("ret").finish(), UHD, [], dict(ticks=500, mask=UHD)


def layer_cases():
    for name, data, size, slots, *extra in layers():
        yield name, data, size, slots, (extra[0] if extra else {})


def sequences():
    yield "save", save_stage(), UHD, [], FRAMES["save_stage"], 1, {}
    full = [(*row[:6], *UHD, *row[8:]) for row in FRAMES["save_stage"]]
    yield "save_uhd", save_stage(), UHD, [], full, 1, {"monitor": UHD}
    steady = ((0,200,200,200), (0,200,200,200))
    for name, panel, samples in (
        ("load_uhd", UHD, steady),
        ("load_fit", PANEL, steady),
        ("load_uneven", UHD, ((0,1,98,200,300,1), (0,300,299,111))),
        ("load_skip", UHD, ((-1,), (0,200,-1))),
        ("load_hold", PANEL, ((0,0,300,-1), (-1,))),
        ("load_layers", UHD, steady),
    ):
        frames = full if panel == UHD else FRAMES["save_stage"]
        script = load_layers if name == "load_layers" else save_stage
        yield name, script(), UHD, [], frames[:8 if name == "load_uhd" else 4], 1, dict(
            monitor=panel, load_samples=samples)
    yield "window", window_stage(), UHD, [(1, (399, 150))], FRAMES["window_stage"], 0, {}
    yield "stage", stage(), UHD, [(8, (400, 170))], FRAMES["stage"], 1, {}
    yield "film", movie_stage(), UHD, [], FRAMES["movie_stage"], 1, dict(
        movie=dict(size=HD, caps=2), events={"clip": "102"})


def movie_args(extra):
    if not extra.get("movie"):
        return []
    spec = extra["movie"]
    w, h = spec["size"]
    args = [f"movie={w}x{abs(h)}", "caps="+str(spec.get("caps", 0))]
    if not spec.get("ready", True):
        args.append("movie-pending")
    if spec.get("upload"):
        args.append("movie-sample")
    for path, events in extra.get("events", {}).items():
        args.extend(("--movie-events", path, events))
    return args


def request_line(t):
    a = t.get("sprite") or {}
    flags = int("crop" in a) | 2 * int("op" in a)
    fields = (*t["canvas"], *t["monitor"], t.get("mode", 1), t.get("square", False),
              t.get("preview", False), t.get("present_result", 0), *a.get("size", (0, 0)),
              a.get("single", True), *a.get("origin", (0, 0)), *a.get("pivot", (0, 0)),
              *a.get("parent", (0, 0)), *a.get("xy", (0, 0)), flags, *a.get("crop", (0, 0, 0, 0)),
              *a.get("op", (0, 0)), a.get("angle", 0), *a.get("scale", (1000, 1000)),
              a.get("alpha", 255), a.get("blend", 0))
    return " ".join(str(int(n)) for n in fields)


def predictions(model):
    todo = dict(probes())
    batch = "\n".join(request_line(p) for p in todo.values()) + "\n"
    result = subprocess.run([model, "render-batch"], input=batch.encode("ascii"), capture_output=True,
                            timeout=45, check=True)
    outputs = dict(zip(todo, map(json.loads, result.stdout.splitlines()), strict=True))
    with TemporaryDirectory(prefix="fvp-layers-") as temp:
        for name, data, _, inputs, extra in layer_cases():
            script = Path(temp) / (name + ".hcb")
            script.write_bytes(data)
            args = [f"{i}={w}x{h}" for i, (w, h) in inputs if i < 4096]
            if "ticks" in extra:
                args.append("ticks=" + str(extra["ticks"]))
            if "mask" in extra:
                args.append("mask=%dx%d" % extra["mask"])
            if extra.get("preview"):
                args.append("preview")
            if extra.get("center_zero"):
                args.append("center-zero")
            args.extend(movie_args(extra))
            outputs[name], = run(model, ["scene", script, "2560x1600", "studio", *args])
        for group, data, _, slots, frames, _, extra in sequences():
            script = Path(temp) / (group + ".hcb")
            script.write_bytes(data)
            args = [f"{i}={w}x{h}" for i, (w, h) in slots]
            args.extend(movie_args(extra))
            output = "%dx%d" % extra.get("monitor", PANEL)
            if "load_samples" in extra:
                args.append("load-loop=" + "/".join(
                    ",".join("s" if n < 0 else str(n) for n in phase) for phase in extra["load_samples"]))
            results = run(model, ["sequence", script, output, "studio", *args],
                          stdin=frame_text(frames).encode("ascii"))
            if len(results) != len(frames):
                raise ValueError("sequence frame count")
            outputs.update({f"{group}_{i}": result for i, result in enumerate(results, 1)})
    return outputs


def calibration(model):
    sample, = run(model, ["calibrate"])
    return sample, dict(blue_values=len(sample["offsets"]), records=len(sample["calls"]),
                        signature=digest(sample))


def summary(outputs):
    totals = Counter()
    tests = {}
    for name, frame in outputs.items():
        counts = Counter(row[0] for row in frame["calls"])
        totals.update(counts)
        # Portable regression digest: quantize projected positions to 1/64 px.
        # The native differential test compares vertices directly, not by digest.
        rows = []
        for row in frame["calls"]:
            if row[0] in ("draw", "solid"):
                row = [row[0], *[[round(v[0] * 64), round(v[1] * 64), *v[2:]] for v in row[1:]]]
            rows.append(row)
        signature = json.dumps(dict(frame, calls=rows), separators=(",", ":"), sort_keys=True)
        tests[name] = dict(records=len(rows), draws=counts["draw"] + counts["solid"],
                           output=frame["output"], signature=sha256(signature.encode("ascii")).hexdigest())
        if "load" in frame:
            tests[name]["load"] = frame["load"]
    return dict(tests=tests, records_per_image=sum(totals.values()), commands=dict(sorted(totals.items())))
