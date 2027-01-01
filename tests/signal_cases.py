"""Non-musical measurement packets. No device, playback, or external inputs."""
from array import array
from hashlib import sha256
from itertools import product
from pathlib import Path
from tempfile import TemporaryDirectory

from fixtures import frame_text, require
from silence import build
from slot_cases import binary
from stream_cases import cases as base_cases, start, tick
from support import digest, run


def cases():
    result = {}

    def add(name, n, hz=44100, channels=2, block=1024, scale=-4, large=0, coupled=False,
            paired=False, tags=(), loop=False, rows=None):
        cfg = n, hz, channels, tags, loop
        params = block, scale, large, coupled, paired
        result[name] = cfg, params, (rows or [start()])+[("stop",)]

    add("mono_round", 4359, channels=1)
    for k in range(6, 14):
        add(f"n{1<<k}", 5*(1<<k)+17, block=1<<k)
    for level in (-8, -4, -1, 0, 1):
        add(f"gain{level}", 28967, hz=48000, scale=level)
    for large, coupled, paired in product((0, 2048), (False, True), (False, True)):
        add(f"map{int(bool(large))}{int(coupled)}{int(paired)}", 21873, block=256,
            large=large, coupled=coupled, paired=paired)
    add("cross", 68453, tags=("LOOPSTART=1229", "LOOPEND=35342"), loop=True,
        rows=[start(700000, 696000), tick(704000, 128), tick(0, 1024)])
    add("mono_repeat", 32768, 22050, 1, 512, loop=True,
        rows=[start(), tick(0, 8192), tick(4096, 16384)])
    for key, (cfg, steps) in base_cases().items():
        if key in ("once", "tags", "edge", "partial", "drop", "mid_loss", "wrapped", "open_end"):
            result[key] = cfg, (1024, -4, 0, False, False), steps
    return result


def measure(model, source, case):
    cfg, params, steps = case
    source.write_bytes(build(*cfg[:-1], *params))
    mode = "loop" if cfg[-1] else "once"
    args = ["stream", source, mode]
    commands = frame_text(steps).encode()
    rows = run(model, args, stdin=commands)
    pcm = binary(model, args+["--pcm"], commands)
    require(len(rows) == len(steps), "missing steps")
    return rows, pcm


def predictions(model):
    with TemporaryDirectory(prefix="fvp-signal-") as tmp:
        return {name: measure(model, Path(tmp)/"测量.ogg", case) for name, case in cases().items()}


def summary(outputs):
    items = []
    for name, (cfg, params, steps) in cases().items():
        rows, pcm = outputs[name]
        values = array("h", pcm)
        events = [call for row in rows for call in row["calls"]]
        decoded, filled = rows[-1]["totals"]
        locks = [c[1:] for c in events if c[0] == "unlock"]
        zeroed = sum(c[2] for c in events if c[0] == "zero")
        nonzero = rows[-1]["nonzero"]
        require(len(pcm) == filled == sum(a+b for a, b in locks) == 176400*len(locks)
                and decoded == sum(c[1] for c in events if c[0] == "read")
                and decoded+zeroed == filled and nonzero > 0
                and nonzero == len(values)-values.count(0), f"inconsistent transfers in {name}")
        items.append(dict(case=name, frames=cfg[0], rate=cfg[1], channels=cfg[2], loop=cfg[4],
                          tags=rows[0]["tags"], block=params[0], exponent=params[1], large=params[2],
                          coupled=params[3], paired=params[4], steps=len(steps), records=len(events),
                          unlocks=len(locks), split=sum(b != 0 for _, b in locks),
                          seeks=sum(c[0] == "seek" for c in events), decoded=decoded, filled=filled,
                          padded=zeroed, nonzero=nonzero, minimum=min(values), maximum=max(values),
                          low=values.count(-32768), high=values.count(32767),
                          digest=digest(rows), pcm_sha256=sha256(pcm).hexdigest()))
    totals = {k: sum(r[k] for r in items) for k in
              ("steps", "records", "unlocks", "split", "seeks", "decoded", "filled", "padded",
               "nonzero", "low", "high")}
    return dict(per_image=totals, cases=items)
