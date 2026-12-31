"""File-level tests from original synthetic scripts only. No existing saves."""
from hashlib import sha256
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from fixtures import (save_catalog, save_pending, save_resume, save_scene, save_switch,
                      save_voices, save_styled, save_threads, save_overwrite, save_typing,
                      save_tracks, save_images, save_media, save_words, save_stage,
                      frame_text, FRAMES, header, require, read_json)
from support import options, run

# The frame is the observation point, including copies and delayed writes.
CASES = {
    save_resume: ("20x15", [(1,7)]),
    save_pending: ("96x72", [(2,8), (3,0)]),
    save_switch: ("200x150", [(1,1), (2,2), (3,4), (5,3)]),
    save_scene: ("31x27", [(1,23)]),
    save_tracks: ("160x90", [(1,42)]),
    save_catalog: ("23x15", [(1,0), (2,999), (4,9)]),
    save_images: ("200x113", [(1,54)]),
    save_media: ("96x72", [(1,55)]),
    save_words: ("96x72", [(1,56)]),
    save_voices: ("96x72", [(1,57)]),
    save_styled: ("96x72", [(1,58)]),
    save_threads: ("96x72", [(1,59)]),
    save_overwrite: ("96x72", [(1,60), (2,60)]),
    save_typing: ("96x72", [(1,61)]),
    save_stage: ("160x90", [(2,62)]),
}
MARKER = 777


def binary(model, args, data=None):
    result = subprocess.run([str(model), *map(str,args)], input=data, capture_output=True, timeout=30)
    require(result.returncode == 0, f"binary command failed {result.stderr[:160]!r}")
    return result.stdout


def emit(model, case, frame, slot, script=None):
    name = case.__name__
    with TemporaryDirectory(prefix="slot-model-") as temp:
        folder = Path(temp)
        data = folder / "sample.hcb"
        data.write_bytes(case() if script is None else script)
        args = ["slot-export", data, slot]
        opts = options(name)
        for i, (mode, path, raw) in enumerate(opts.get("mounts") or ()):
            item = folder / f"entry{i}.bin"
            item.write_bytes(raw)
            args.extend((mode, path, item))
        for index, raw in (opts.get("cards") or {}).items():
            card = folder / f"sheet{index}.nvsg"
            card.write_bytes(raw)
            args.extend(("--nvsg", index, card))
        for key, sequence in (opts.get("movies") or {}).items():
            args.extend(("--movie-events", key, sequence))
        return binary(model, args, frame_text(FRAMES[name][:frame]).encode("ascii"))


def inspect(model, payload, thumb, count):
    with TemporaryDirectory(prefix="slot-scan-") as temp:
        path = Path(temp) / "fixture.bin"
        path.write_bytes(payload)
        row, = run(model, ["slot", path, thumb, count])
        require(row["round_trip"] and row["bytes"] == len(payload), "round trip size")
        require(binary(model, ["slot-repack", path, thumb, count]) == payload, "different repacked bytes")
    positions = row["positions"]
    fields = read_json("save_layout")
    require(list(positions) == [x["key"] for x in fields] and positions["end"] == len(payload),
            "section order")
    offsets = list(positions.values())
    for field, start, end in zip(fields, offsets, offsets[1:]):
        if field["fixed"]:
            require(end-start == field["sample_length"], f"fixed slot field {field['key']}")
    return row


def predictions(model):
    payloads, details = {}, {}
    for case, (thumb, points) in CASES.items():
        count = header(case()).globals
        for frame, slot in points:
            key = f"{case.__name__}:{frame}:{slot}"
            raw = emit(model, case, frame, slot)
            row = inspect(model, raw, thumb, count)
            payloads[key] = raw
            details[key] = dict(row, sha256=sha256(raw).hexdigest())
    variant = emit(model, save_resume, 1, 7, save_resume(MARKER))
    original = payloads["save_resume:1:7"]
    start = details["save_resume:1:7"]["positions"]["globals"] + 4
    require(original[:start] == variant[:start] and original[start+4:] == variant[start+4:] and
            int.from_bytes(variant[start:start+4], "little") == MARKER, "unexpected marker placement")
    return payloads, details, variant
