"""Offline fixtures for DirectSound cursor tests and the script/worker boundary."""
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, sample, frame_text, require
from silence import blank
from support import digest, run, trace


def start(write=0, play=0, reply="ok"):
    return ("start", play, write, reply)


def tick(play, write, reply="ok"):
    return ("tick", play, write, reply)


def cases():
    # frame count, rate, channels, comments, repeat. Cursor pairs use bytes.
    src = {
        "once": ((110250, 44100, 2, (), False),
                 [start(), tick(0, 8192), tick(8192, 16384), tick(16000, 24000),
                  tick(440996, 470000), tick(441000, 470000), tick(460000, 490000)]),
        "tags": ((110250, 44100, 2, ("LOOPSTART=22050", "LOOPEND=44100"), True),
                 [start(), tick(0, 8192), tick(1000, 9000)]),
        "edge": ((8192, 8000, 1, (), False),
                 [start(700000, 696000), tick(704000, 128), tick(0, 1024)]),
        "partial": ((1024, 44100, 2, (), False),
                    [start(700000, 690000), tick(704096, 128), tick(0, 1024)]),
        "drop": ((32768, 48000, 2, (), False),
                 [start(0, 0, "lost"), tick(0, 64, "busy"), tick(0, 64), tick(0, 64),
                  tick(131072, 137216), tick(176400, 186400), tick(300000, 310000)]),
        "mid_loss": ((110250, 44100, 2, (), False),
                     [start(), tick(0, 16384, "lost"), tick(1024, 17408, "busy"),
                      tick(4096, 20480), tick(16000, 24000)]),
        "wrapped": ((55296, 22050, 2, (), False),
                    [start(501552, 499000), tick(511000, 516000), tick(0, 4000), tick(18000, 24000)]),
        "none": ((16384, 22050, 1, (), True), [start(), tick(0, 600)]),
        "skipped": ((44100, 44100, 2, (), False),
                    [start(), tick(352796, 355000), tick(352800, 355004), tick(352804, 355008)]),
        "lowercase": ((65536, 48000, 2, ("loopstart=100", "loopend=200", "OTHER=1"), True),
                      [start(), tick(0, 1024)]),
        "duplicate": ((65536, 44100, 2, ("LOOPSTART=4096", "LOOPSTART=16384",
                                         "LOOPEND=32768", "LOOPEND=49152"), True),
                      [start(), tick(0, 1024)]),
        "open_end": ((65536, 44100, 2, ("LOOPSTART=16384",), True),
                     [start(), tick(0, 1024), tick(1024, 8192)]),
        "once_tags": ((65536, 44100, 2, ("LOOPSTART=16384", "LOOPEND=32768"), False),
                      [start(), tick(0, 1024), tick(1024, 8192)]),
    }
    return {k: (cfg, rows+[("stop",)]) for k, (cfg, rows) in src.items()}


def script(loop=False, replay=False):
    cfg = (32768, 44100, 2, ("LOOPSTART=16384", "LOOPEND=32768"), loop)
    mounts = [("--bin", "s", archive({"quiet": blank(*cfg[:-1])}))]
    f = Fixture().label("main").emit("init", 0, 0)
    f.call("AudioLoad", 0, "s/quiet").call("SoundPlay", 36, True if loop else None, 20)
    frames = [sample(1)]
    f.call("AudioState", 0)
    for i, (t, p, w) in enumerate(((10, 0, 8192), (10, 131068, 140000), (1, 131072, 145000),
                                   (5, 140000, 150000), (15, 150000, 160000))):
        frames.append(sample(t)+("Voice", 36, p, w, "ok"))
        f.call("ThreadNext").call("AudioState", 0)
        if i == 2:
            if replay:
                f.call("AudioPlay", 0, True)
            else:
                f.call("SoundStop", 36, 20)
    f.call("AudioStop", 0, 0).call("AudioLoad", 0, None).call("AudioState", 0)
    return f.emit("ret").finish(), dict(mounts=mounts, schedule=True, frames=frames), cfg+(36,)


def programs():
    return {"end": script(), "fade": script(True), "replay": script(False, True)}


def predictions(model):
    outputs = {}
    with TemporaryDirectory(prefix="fvp-stream-") as tmp:
        source = Path(tmp)/"静音.ogg"
        for name, (cfg, steps) in cases().items():
            source.write_bytes(blank(*cfg[:-1]))
            mode = "loop" if cfg[-1] else "once"
            outputs[name] = run(model, ["stream", source, mode], stdin=frame_text(steps).encode())
            require(len(outputs[name]) == len(steps), "stream row count")
    return outputs, {name: trace(model, data, **kw) for name, (data, kw, _) in programs().items()}


def summary(outputs, scripts):
    data, timeline, vm = [], [], []
    for name, (cfg, steps) in cases().items():
        rows = outputs[name]
        events = [c for r in rows for c in r["calls"]]
        decoded, filled = rows[-1]["totals"]
        require(filled == sum(c[1]+c[2] for c in events if c[0] == "unlock")
                and decoded == sum(c[1] for c in events if c[0] == "read")
                and filled-decoded == sum(c[2] for c in events if c[0] == "zero")
                and not any(r["nonzero"] for r in rows), "inconsistent stream transfers")
        data.append(dict(case=name, frames=cfg[0], rate=cfg[1], channels=cfg[2], loop=cfg[4],
                         tags=rows[0]["tags"], steps=len(rows), records=len(events), decoded=decoded,
                         filled=filled, seeks=sum(c[0] == "seek" for c in events), digest=digest(rows)))
        if name in ("once", "tags", "edge", "mid_loss", "wrapped"):
            for step, row in zip(steps, rows):
                timeline.append(dict(case=name, step=list(step), state=row["stream"], frame=row["frame"],
                                     status=row["status"], handle=row["handle"], calls=row["calls"]))
    for name, rows in scripts.items():
        states = [r["effect"][19] for r in rows if r.get("native") == "AudioState"]
        vm.append(dict(case=name, steps=sum("op" in r for r in rows), sweeps=sum("op" not in r for r in rows),
                       status=states, digest=digest(rows)))
    totals = {k: sum(r[k] for r in data) for k in ("steps", "records", "decoded", "filled", "seeks")}
    return dict(per_image=totals, cases=data, scripts=vm, timeline=timeline)
