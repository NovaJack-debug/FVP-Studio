"""Original HCB programs for independently clocked, memory-only voices."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from fixtures import Fixture, archive, sample, frame_text, require, silence
from silence import build
from slot_cases import binary
from support import digest, trace

CHUNK = 176400
RING = 4*CHUNK
TAGGED = (68765, 44100, 2, ("LOOPSTART=1024", "LOOPEND=65536"), 1024, -4)
MONO = (78019, 44100, 1, (), 1024, -8)
SHORT = (35066, 22050, 1, (), 512, -4)


class Program:
    def __init__(self):
        self.data, self.sources, self.frames = {}, {}, [sample(1)]
        self.f = Fixture().label("main").emit("init", 0, 0)

    def play(self, slot, name, spec, loop=True, fade=0):
        if name not in self.data:
            self.data[name] = build(*spec) if spec else silence()
        if spec and spec not in self.sources.setdefault(slot, []):
            self.sources[slot].append(spec)
        self.f.call("SoundLoad", slot, "s/"+name).call("SoundPlay", slot, True if loop else None, fade)

    def next(self, ticks=10, *wakes):
        item = sample(ticks)
        for slot, play, write, outcome in wakes:
            item += ("Voice", slot, play, write, outcome)
        self.frames.append(item)
        self.f.call("ThreadNext")

    def end(self):
        self.next()
        for slot in self.sources:
            self.f.call("SoundStop", slot, 0).call("SoundLoad", slot, None)
        program = self.f.emit("ret").finish()
        opts = dict(mounts=[("--bin", "s", archive(self.data))], frames=self.frames, schedule=True)
        return program, opts, self.sources


def retained():
    p = Program()
    p.play(36, "marked", TAGGED)
    p.play(37, "fresh", MONO)
    p.next()
    p.play(36, "fresh", MONO)
    p.next()
    p.play(36, "left", (70400, 44100, 1, ("LOOPSTART=4096",), 1024, -4))
    p.next()
    p.play(36, "right", (75600, 44100, 1, ("LOOPEND=58000",), 1024, -4))
    p.next()
    p.f.call("AudioLoad", 0, None)
    p.next()
    p.play(36, "wave", None)
    p.next()
    p.play(36, "short", SHORT)
    p.next()
    p.play(36, "zero", (78019, 44100, 1, ("LOOPSTART=0", "LOOPEND=0"), 1024, -8))
    p.next()
    p.play(36, "fresh", MONO)
    return p.end()


def replay():
    p = Program()
    p.play(36, "marked", TAGGED, fade=30)
    p.play(37, "brief", SHORT, loop=False)
    p.f.call("AudioState", 0).call("AudioState", 1)
    for i in range(9):
        p.next(10, (37, i*36000, i*36000+4096, "ok"), (36, i*36000, i*36000+8192, "ok"))
        p.f.call("AudioState", 0).call("AudioState", 1)
        if i == 3:
            p.f.call("AudioPlay", 1, True)
    return p.end()


def isolation():
    p = Program()
    p.play(36, "a", TAGGED)
    p.play(37, "b", SHORT)
    p.play(38, "c", MONO, loop=False)
    p.f.call("AudioType", 1, 4).call("AudioVol", 1, 60, 30)
    for i in range(7):
        pos = i*32000
        wakes = [(37, pos, pos+4096, "ok"), (38, pos, pos+8192, "ok")]
        if i < 4:
            wakes.insert(1, (36, pos, pos+8192, ("lost", "busy", "ok", "ok")[i]))
        if i == 1:
            wakes.append((37, pos+4000, pos+8096, "ok"))
        p.next(10, *wakes)
        if i == 0:
            p.f.call("SoundMasterVol", 80)
        elif i == 1:
            p.f.call("SoundTypeVol", 4, 90).call("AudioStop", 0, 20)
        elif i == 3:
            p.f.call("SoundPlay", 37, True, 0)
        elif i == 4:
            p.f.call("SoundLoad", 36, None)
        p.f.call("AudioState", 0).call("AudioState", 1).call("AudioState", 2)
    return p.end()


def replace():
    # With 220,504 bytes, two successful locks cross EOF at a nonzero play
    # cursor. Replace the decoder twice in one scheduler sweep.
    p = Program()
    original = (110252, 44100, 1, ("LOOPSTART=3000", "LOOPEND=28542"), 1024, -4)
    p.play(36, "a", original, loop=False)
    p.play(255, "b", MONO)
    p.next(10, (36, 4000, 8192, "ok"))
    p.next()
    p.play(36, "c", MONO, loop=False)
    p.play(36, "b", MONO)
    p.next(10, (36, 220508, 224604, "ok"), (255, 11028, 22056, "ok"))
    p.f.call("AudioState", 0)
    p.next()
    p.play(36, "a", original, loop=False)
    p.next(10, (36, 5600, 9600, "ok"))
    p.next()
    p.f.call("AudioPlay", 0, True)
    p.next(10, (36, 225000, 229096, "ok"))
    p.f.call("AudioState", 0)
    return p.end()


def continuous():
    p = Program()
    sounds = {
        2: (433217, 8000, 1, (), 2048, -8),
        36: (392017, 44100, 2, ("LOOPSTART=1024", "LOOPEND=385003"), 2048, -4, 0, True, True),
        39: (322819, 22050, 1, (), 1024, -1),
        255: (417361, 48000, 2, (), 1024, -4, 4096, False, True),
    }
    for slot, spec in sounds.items():
        p.play(slot, "s"+str(slot), spec)
    # Each half-second we poll all four rings with the same clock. Use exact
    # PCM-byte units and vary dispatch order. No scheduler time is slept.
    for j in range(1, 81):
        wakes = []
        for slot, (_, rate, channels, *_) in sounds.items():
            cursor = (j*rate*channels)%RING
            wakes.append((slot, cursor, (cursor+8192)%RING, "ok"))
        p.next(500, *(wakes if j%2 else reversed(wakes)))
        if j%8 == 0:
            p.f.call("AudioState", 0).call("AudioState", 3)
    return p.end()


@lru_cache(maxsize=1)
def cases():
    return {f.__name__: f() for f in (retained, replay, isolation, replace, continuous)}


def predict(model, item):
    script, opts, _ = item
    rows = trace(model, script, voices=True, **opts)
    with TemporaryDirectory(prefix="fvp-voices-") as temp:
        program, bank = Path(temp)/"voices.hcb", Path(temp)/"sources.bin"
        program.write_bytes(script)
        ((option, name, raw),) = opts["mounts"]
        bank.write_bytes(raw)
        pcm = binary(model, ["schedule", program, "--voice-pcm", option, name, bank],
                     frame_text(opts["frames"]).encode("ascii"))
    return rows, pcm


def predictions(model):
    return {key: predict(model, item) for key, item in cases().items()}


def blocks(pcm):
    require(len(pcm)%(CHUNK+8) == 0, "partial voice block")
    for i in range(0, len(pcm), CHUNK+8):
        frame, slot = struct.unpack_from("<II", pcm, i)
        yield frame, slot, pcm[i+8:i+8+CHUNK]


def summary(outputs):
    items = {}
    for name, (_, opts, sources) in cases().items():
        trace_rows, pcm = outputs[name]
        sweeps = [r["voices"] for r in trace_rows if "voices" in r]
        require(len(sweeps) == len(opts["frames"]) and not sweeps[-1], "unfinished voice script")
        per_slot = Counter()
        order = []
        for frame, slot, data in blocks(pcm):
            require(slot in sources and 1 <= frame <= len(sweeps), "unregistered transfer")
            per_slot[slot] += 1
            order.append((frame, slot))
        require(all(a[0] <= b[0] for a, b in zip(order, order[1:])), "frame order")
        active = [sum(v[7] for v in snapshot) for snapshot in sweeps]
        count = len(order)
        items[name] = dict(slots={str(k): per_slot[k] for k in sorted(sources)},
                           sweeps=len(sweeps), steps=len(trace_rows)-len(sweeps),
                           wakes=sum(row.count("Voice") for row in opts["frames"]),
                           transfers=count, filled=count*CHUNK, peak=max(active),
                           same_sweep=count-len(set(order)), states=sum(map(len, sweeps)),
                           digest=digest(trace_rows), capture_sha256=sha256(pcm).hexdigest())
        if name == "retained":
            items[name]["marks"] = [[[s[0], s[1], *s[-2:]] for s in row] for row in sweeps]
        if name == "continuous":
            items[name]["clock_ms"] = sum(f[0] for f in opts["frames"][1:-1])
            items[name]["final"] = sweeps[-2]
    total = {k: sum(v[k] for v in items.values()) for k in
             ("sweeps", "steps", "wakes", "transfers", "filled", "same_sweep", "states")}
    return dict(per_image=total, cases=items)


def independent(model, item):
    """Play each continuous source as a standalone worker, using its own wakes."""
    _, opts, specs = item
    result = {}
    with TemporaryDirectory(prefix="fvp-voices-alone-") as temp:
        source = Path(temp)/"voice.ogg"
        for slot, (spec,) in specs.items():
            source.write_bytes(build(*spec))
            actions = [("start", 0, 0, "ok")]
            for sample_row in opts["frames"]:
                for i in range(10+3*sample_row[9], len(sample_row), 5):
                    if sample_row[i+1] == slot:
                        actions.append(("tick", *sample_row[i+2:i+5]))
            actions.append(("stop",))
            result[slot] = binary(model, ["stream", source, "loop", "--pcm"], frame_text(actions).encode())
    return result
