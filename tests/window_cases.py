"""Synthetic messages and scripts for the isolated parent/child loop."""
from dataclasses import dataclass
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import window_loop, MOUNTS, silence
from layout import require
from support import run, screen_args


@dataclass
class Case:
    steps: list
    script: bytes
    canvas: tuple = (3840, 2160)
    monitor: tuple = (2560, 1600)
    hold: bool = False
    mounts: tuple = ()


def parent(msg, w=0, l=0, *extra):
    return "parent", msg, w, l, *extra


def child(msg, x=0, y=0):
    return "child", msg, 0, x & 65535 | ((y & 65535) << 16)


def idle(ms=16, x=1280, y=720, *results):
    return "idle", ms, x, y, *results


def cases():
    scene = window_loop()
    off, on = parent(28), parent(28, 1)
    paint, enter, leave = child(15), child(512), child(0x2a3)
    alt, maximize = parent(0x104, 13, 0x20000001, "alt"), parent(0x112, 0xf030)
    toggle = parent(0x111, 1)
    down, up = parent(0x100, 13, 2), parent(0x101, 13, 0xc0000001)
    wheel = parent(0x20a, 120 << 16)
    back = parent(0x20a, 0xff880000)
    close, yes, icon = parent(16), parent(16, 0, 0, "yes"), parent(16, 0, 0, "iconic")
    quit_ = ("quit",)
    lost = idle(100, 5, 6, "lost", "ok", "ok")
    recover = idle(17, 7, 8, "recover", "ok", "ok")
    invalid = idle(19, 1, 2, "recover", "invalid", "ok")
    return {
        "fit": Case([idle(), alt, paint, idle(8), idle(24), alt, idle(13), idle(7), quit_], scene),
        "native": Case([idle(), maximize, idle(), paint, off, paint, idle(), on, idle(), quit_],
                       window_loop(ruler=True), monitor=(3840, 2160)),
        "exclusive": Case([idle(), idle(), off, idle(), paint, on, idle(), quit_],
                          window_loop(mode=-1), monitor=(3840, 2160)),
        "unmatched": Case([idle(), idle(), quit_], window_loop(mode=-1)),
        "retain": Case([idle(), off, idle(), paint, on, idle(), quit_], window_loop(1, revert=False)),
        "background": Case([idle(), wheel, down, off, idle(130), idle(37), on, idle(), quit_],
                           window_loop(1, background=-1, revert=False)),
        "boolean": Case([idle(), off, idle(), on, idle(), quit_], window_loop(background=True)),
        "overlay": Case([idle(), off, idle(), on, idle(), quit_], window_loop(1, overlay=True)),
        "hold": Case([idle(), off, idle(), on, idle(), quit_], scene, hold=True),
        "focus": Case([enter, enter, idle(), down, idle(), wheel, parent(6), idle(), back,
                       off, idle(250), paint, leave, on, idle(), enter, idle(8, -1, -1), up,
                       idle(17, 3840, 2160), quit_], scene),
        "keys": Case([down, up, parent(0x100, 0x11, 1), parent(0x100, 0x11, 0x40000002),
                      parent(0x100, 0x70, 0x40000003), parent(0x100, 0x41, 1), wheel,
                      wheel, back, idle(), idle(), parent(0x101, 0x11), idle(), off, on, quit_], scene),
        "ring": Case([parent(0x100, 0x7b, 70), idle(), down, idle(), child(0x202, 1, 2),
                      idle(), idle(), off, on, down, idle(), quit_], window_loop(pop=True)),
        "mouse_up": Case([enter, child(0x201, 200, 230), idle(), child(0x202, 200, 230),
                          child(0x204, 60, 70), child(0x205, -1, -2), idle(), leave, idle(), quit_], scene),
        "mouse_down": Case([idle(), enter, child(0x201, 100, 101), child(0x202, 400, 500),
                            child(0x204, -1, 0), idle(), child(0x205, 0, 0), idle(), quit_],
                           window_loop(1, click=True), canvas=(1920, 1080), monitor=(3840, 2160)),
        "projection": Case([enter, maximize, idle(), idle(1, 1365, 767), child(0x202, 1365, 767),
                            idle(9, 1366, 768), child(0x202, 1366, 768), idle(4, -1, -1), quit_],
                           scene, monitor=(1366, 768)),
        "odd": Case([maximize, idle(), parent(36), paint, idle(), toggle, idle(), quit_],
                    scene, canvas=(1280, 720), monitor=(2561, 1601)),
        "commands": Case([parent(15), parent(36), parent(0xa3, 2), parent(0xa3, 1), parent(0x111, 9),
                          parent(0x112, 0xf031), child(0x14), child(0x203), child(1), child(0x2a4),
                          toggle, toggle, idle(), parent(0x111, 0x10001), idle(), quit_], scene),
        "pending": Case([toggle, off, idle(), on, idle(), toggle, toggle, idle(), quit_], scene),
        "loss": Case([idle(), maximize, lost, down, wheel, lost, invalid, recover, idle(), quit_], scene),
        "failed_reset": Case([toggle, idle(18, 3, 4, "ok", "invalid", "ok"),
                              lost, recover, idle(), quit_], scene),
        "present": Case([idle(18, 7, 8, "ok", "ok", "lost"), lost, recover,
                         idle(50, 3, 4, "ok", "ok", "invalid"), idle(), quit_], scene),
        "close": Case([idle(), down, wheel, close, idle(), parent(0x111, 0x9c42),
                       yes, parent(2), quit_], window_loop(1)),
        "defer": Case([idle(), down, icon, close, idle(), idle(), close, idle(), quit_],
                      window_loop(prompt=False)),
        "posted": Case([parent(0x400), parent(2), quit_], scene),
        "exit": Case([idle(), idle(9)], window_loop(exit_after=True)),
        "exit_fit": Case([idle(), idle(10)], window_loop(1, exit_after=True)),
        "loading": Case([idle(10), idle(1250), paint, off, paint, idle(400), on, idle(22),
                         idle(30), idle(1000), idle(40), idle(45), quit_],
                        window_loop(sound=True), mounts=tuple(MOUNTS["audio_alias"])),
        "loose": Case([idle(3), idle(5000), idle(15), paint, idle(20), quit_],
                      window_loop(sound=True), mounts=(("--loose", "s/mono", silence()),)),
    }


def messages(steps):
    return "".join(" ".join(map(str, row)) + "\n" for row in steps).encode("ascii")


def predictions(model):
    observations = {}
    with TemporaryDirectory(prefix="window-probe-") as tmp:
        path = Path(tmp)/"window.hcb"
        for name, c in cases().items():
            path.write_bytes(c.script)
            args = ["pump", path, *screen_args((c.canvas, c.monitor))]
            if c.hold:
                args.append("--hold")
            for j, (kind, alias, data) in enumerate(c.mounts):
                source = Path(tmp)/f"bank{j}.bin"
                source.write_bytes(data)
                args.extend((kind, alias, source))
            try:
                rows = run(model, args, stdin=messages(c.steps))
            except ValueError as e:
                raise ValueError(f"{name}: {e}") from e
            require(len(rows) == len(c.steps), name+" window rows")
            observations[name] = rows
    return observations


def summary(outputs):
    def digest(value):
        return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    data = []
    for name, c in cases().items():
        rows = outputs[name]
        calls = [cmd for row in rows for cmd in row["calls"]]
        data.append(dict(case=name, canvas=list(c.canvas), monitor=list(c.monitor),
                         steps=len(rows), sweeps=sum(r["state"][4] for r in rows),
                         presents=sum(cmd[0] == "present" for cmd in calls),
                         resets=sum(cmd[0] == "reset" for cmd in calls), records=len(calls),
                         digest=digest(rows)))
    counts = {k: sum(r[k] for r in data) for k in ("steps", "sweeps", "presents", "resets", "records")}
    timeline = []
    scripts = cases()
    for name in ("fit", "native", "focus", "defer", "loss", "loading"):
        for i, (step, r) in enumerate(zip(scripts[name].steps, outputs[name])):
            visible = next((c[1:] for c in reversed(r["calls"]) if c[0] == "view"), [])
            events = [c for c in r["calls"] if c[0] in
                      ("present", "reset", "Sleep", "delay", "track", "poll", "sound")]
            timeline.append(dict(case=name, index=i+1, step=list(step), state=r["state"],
                                 modes=r["modes"], output=r["output"], view=visible, events=events,
                                 frame=r["variables"][0][1], close=r["variables"][1][0],
                                 sound=r["sound"]))
    return dict(per_image=counts, cases=data, timeline=timeline)
