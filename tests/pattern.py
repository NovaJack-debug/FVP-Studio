"""Write a synthetic RGB test card as HZC1/NVSG, without image libraries."""
import argparse
from pathlib import Path
import struct
import zlib

MODES = {1080: 14, 1440: 16, 2160: 17}


def write_card(path, width, height, alpha):
    depth = 4 if alpha else 3
    size = width * height * depth
    header = struct.pack("<4sII4s4H20x", b"hzc1", size, 32, b"NVSG", 0x100, int(alpha), width, height)
    red = (b"\x00\xff" * ((width + 1) // 2))[:width]
    blue = bytes((x * 73 + (x >> 6)) & 255 for x in range(width))
    shifts = [bytes((x + i) & 255 for x in range(256)) for i in range(256)]
    row = bytearray(width * depth)
    row[2::depth] = red
    if alpha:
        row[3::depth] = b"\xff" * width
    compressor = zlib.compressobj()
    with path.open("xb") as stream:
        stream.write(header)
        for y in range(height):
            row[0::depth] = blue.translate(shifts[(y * 151 + (y >> 5)) & 255])
            row[1::depth] = (b"\xff" if y % 2 else b"\0") * width
            stream.write(compressor.compress(row))
        stream.write(compressor.flush())


def overlay_calls():
    return [
        ("GraphLoad", 22, "art/cut"), ("PrimSetSprt", 22, 22, 101, 99),
        ("PrimGroupIn", 22, 20), ("ColorSet", 35, 26, 148, 207, 255),
        ("PrimSetTile", 23, 35, 390, 210, 330, 130), ("PrimGroupIn", 23, 20),
        ("PrimGroupIn", 20, 0), ("PrimSetXY", 20, 2876, 1644),
    ]


def overlay_script(src):
    out = []
    for name, *args in overlay_calls():
        for arg in args:
            out.append(f'  str "{arg}"' if isinstance(arg, str) else f"  i16 {arg}")
        out.append(f"  sys {name}")
    extra = ".api ColorSet 5\n.api PrimSetTile 6\n.api PrimSetXY 3\n"
    return src.replace(".code", extra + ".code").replace(
        "  sys ThreadNext", "\n".join(out) + "\n  sys ThreadNext")


def write_cut(path):
    # Six tiles, including an extra column and row one pixel wide.
    raw = bytes.fromhex("236ad7ff236ad700") * (513 * 257 // 2) + bytes.fromhex("236ad7ff")
    header = struct.pack("<4sII4s4H20x", b"hzc1", len(raw), 32, b"NVSG", 0x100, 1, 513, 257)
    with path.open("xb") as out:
        out.write(header + zlib.compress(raw))


def write_mask(path, width, height):
    # Type 3, one alpha byte per pixel. Alternating 3 by 5 pixel rectangles.
    rows = [bytes((((x // 3 + k) & 1) * 255) for x in range(width)) for k in range(2)]
    raw = b"".join(rows[(y // 5) & 1] for y in range(height))
    header = struct.pack("<4sII4s4H20x", b"hzc1", len(raw), 32, b"NVSG", 0x100, 3, width, height)
    with path.open("xb") as out:
        out.write(header + zlib.compress(raw))


def second_frame(src, masked):
    # Allow the original picture to reach Present before reusing the scene.
    operations = ["  sys ThreadNext"] * 4
    if masked:
        src = src.replace(".code", ".api Dissolve 7\n.code")
        operations += ["  i16 5000", '  str "art/wipe"', *(["  nil"] * 5), "  sys Dissolve",
                       "  i8 21", "  i8 0", "  sys PrimSetDraw"]
    else:
        operations += ["  i8 21", "  i8 -1", "  i8 0", "  i8 0", "  sys PrimSetSprt"]
    return src.replace("  sys ThreadNext", "\n".join(operations) + "\n  sys ThreadNext")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="a new working directory")
    parser.add_argument("--height", type=int, choices=MODES, default=2160)
    parser.add_argument("--alpha", action="store_true")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--source-4k", action="store_true", help="half-size UHD image on a 1080p canvas")
    source.add_argument("--source-qhd", action="store_true", help="75% QHD image on a 1080p canvas")
    parser.add_argument("--depth", action="store_true", help="half scale through Z projection")
    group = parser.add_mutually_exclusive_group()
    for option in ("--overlay", "--history", "--mask"):
        group.add_argument(option, action="store_true")
    args = parser.parse_args()
    if args.overlay and args.height != 2160:
        parser.error("overlay coordinates require 2160p")
    if (args.source_4k or args.source_qhd) and args.height != 1080:
        parser.error("scaled images need a 1080p logical canvas")
    if args.depth and (not args.source_4k or args.history):
        parser.error("--depth needs --source-4k and a sprite-only or masked test")
    folder = args.output
    folder.mkdir(parents=True, exist_ok=False)
    (folder / "art").mkdir()
    image_h = 2160 if args.source_4k else 1440 if args.source_qhd else args.height
    write_card(folder / "art" / "check", image_h * 16 // 9, image_h, args.alpha)
    src = Path(__file__).with_name("pattern.fvas").read_text(encoding="ascii")
    src = src.replace(".mode 17 0", f".mode {MODES[args.height]} 0")
    if args.depth:
        src = src.replace(".code", ".api PrimSetOP 3\n.api PrimSetRS 3\n.api PrimSetZ 2\n.api V3DSet 3\n.code")
        # Recreate the neutral camera / 2000 depth branch with synthetic pixels.
        ops = ["  sys PrimSetSprt"]
        for name, values in (("PrimSetOP", (21, 1920, 1080)), ("PrimSetZ", (21, 2000)),
                             ("PrimSetRS", (21, 0, 1000)), ("V3DSet", (0, 0, 0))):
            ops.extend(f"  i16 {n}" for n in values)
            ops.append("  sys " + name)
        src = src.replace("  sys PrimSetSprt", "\n".join(ops))
    elif args.source_4k or args.source_qhd:
        scale = 500 if args.source_4k else 750
        src = src.replace(".code", ".api PrimSetRS 3\n.code")
        src = src.replace("  sys PrimSetSprt", f"  sys PrimSetSprt\n  i8 21\n  i8 0\n  i16 {scale}\n  sys PrimSetRS")
    if args.overlay:
        write_cut(folder / "art" / "cut")
        src = overlay_script(src)
    elif args.mask or args.history:
        if args.mask:
            write_mask(folder / "art" / "wipe", args.height * 16 // 9, args.height)
        src = second_frame(src, args.mask)
    (folder / "pattern.fvas").write_text(src, encoding="ascii", newline="\n")


if __name__ == "__main__":
    main()
