"""Compare real GDI metrics, classified masks, ARGB glyphs and full HCB text buffers."""
import argparse
from itertools import zip_longest
from pathlib import Path

from font_cases import FAMILIES, PROBES, predictions, programs, summary, totals
from support import DEFAULT_MODEL
from layout import DB, json_text, read_json, require, select_games
from win_source import WinSource
from raster_oracle import RASTER, MASK
from oracle import Reference, EAX, ECX, ESP, STACK
from controls_oracle import Controls, RETURN
from native_trace import native_trace
from text_oracle import TextProbe


class GdiReference:
    def __init__(self, image, provider):
        r = self.r = Reference(image)
        r.controls = Controls(r, False)
        r.text = TextProbe(r)
        self.source = r.text.source
        self.source.provider = provider
        self.style = RASTER+0x8000

    def record(self, word, size, edge, shadow):
        r, s = self.r, self.style
        r.pack(s+12, "<6IB", 0xFF235889, 0xFFFFFFFF, 0x80000000, edge, size, shadow, 1)
        r.controls.invoke(0x432770, RASTER, s, word, 0)
        measure = r.cpu.reg_read(EAX)
        r.pack(STACK, "<3I", RETURN, s, word)
        r.regs([(ESP, STACK), (ECX, RASTER)])
        r.run(0x4328F0, RETURN, 20000000)
        require(r.cpu.reg_read(ESP) == STACK+12 and r.cpu.reg_read(EAX) == RASTER+0x2C, "raster result")
        w, h = r.read(RASTER+0x662C, "<II")
        require(0 < w <= 96 and h == size, "glyph extent")
        height = self.source.fonts[self.source.serial]
        shape = list(r.read(RASTER+0x666C, "<IIiih"))
        if not self.source.provider.get(height, word, 1)[2]:
            # The engine stores an empty glyph as one unlit dummy pixel.
            require(shape[:2] == [1, 1], "blank glyph")
            shape[:2] = [0, 0]
        shape.append(r.word(RASTER+0x66E0))
        raw = bytes(r.cpu.mem_read(MASK, 384*272))
        cells = [raw.count(i) for i in range(4)]
        require(sum(cells) == len(raw), "unexpected mask label")
        pixels = [value for y in range(h) for value in r.read(RASTER+0x2C+y*384, f"<{w}I")]
        text = raw.translate(bytes.maketrans(bytes(range(4)), b"0123")).decode("ascii")
        return dict(word=word, request=-height, geometry=shape, measure=measure, size=[w, h],
                    classes=cells, mask=text, pixels=pixels)


def compare(image, family, rows, scripts):
    provider = WinSource(family)
    ref = GdiReference(image, provider)
    for j, (args, row) in enumerate(zip(PROBES, rows)):
        expected = ref.record(*args)
        for key in expected:
            require(expected[key] == row[key], f"{family} glyph {j} {key} differs")

    ref.source.workspace.close()

    def startup(r):
        r.text.source.provider = provider
        r.text.detail = True

    for name, data in programs().items():
        native = native_trace(image, data, startup=startup)
        for i, (x86, model) in enumerate(zip_longest(native, scripts[name]), 1):
            require(x86 == model, f"{family} {name} step {i} differs")
    require(provider.faces == {(rows[0]["face"], rows[0]["charset"])}, "different selected face")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--also-model", type=Path)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--strict", action="store_true", help="also require the recorded local font results")
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    outputs, families, profiles = {}, [], []
    for f in FAMILIES:
        outputs[f] = predictions(args.model.resolve(), f)
        if args.also_model:
            require(outputs[f] == predictions(args.also_model.resolve(), f), f"{f} model builds disagree")
        families.append(summary(f, *outputs[f]))
    report = dict(per_image=totals(families), families=families)
    for p, image, _ in select_games(args.folders, all_seven=args.write):
        for f in FAMILIES:
            compare(image, f, *outputs[f])
        profiles.append(p["id"])
        n = report["per_image"]
        print(f"{p['id']:10} {n['glyphs']} glyphs, {n['mask_bytes']} mask bytes, "
              f"{n['glyph_pixels']} pixels, {n['scripts']} scripts, {n['surface_pixels']} text pixels", flush=True)
    if args.strict:
        stored = read_json("fonts")
        require(set(profiles) <= set(stored["verified_profiles"]) and
                all(stored[k] == v for k, v in report.items()), "different recorded font results")
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"fonts.json").write_text(json_text(report), encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
