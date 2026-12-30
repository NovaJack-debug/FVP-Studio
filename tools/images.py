"""Count NVSG header dimensions per archive family. Never extract assets."""
import argparse
from collections import Counter
from pathlib import Path
import re
import struct
from layout import DB, json_text, read_json, require, select_games


def dimensions(path):
    """Matches inspect.mjs, with the NVSG type field and no member names."""
    length = path.stat().st_size
    with path.open("rb", buffering=0) as stream:
        count, names = struct.unpack("<II", stream.read(8))
        base = 8 + count * 12 + names
        require(0 < count <= 300000 and count <= names <= 33554432 and base <= length, "BIN header")
        index = stream.read(count * 12)
        require(len(index) == count * 12, "short BIN index")
        for label, pos, size in struct.iter_unpack("<III", index):
            require(label < names and base <= pos <= length - size, "BIN range")
            if size < 44:
                continue
            stream.seek(pos)
            hdr = stream.read(44)
            if hdr[:4] != b"hzc1" or hdr[12:16] != b"NVSG":
                continue
            kind, w, h = struct.unpack_from("<3H", hdr, 18)
            header_length = struct.unpack_from("<I", hdr, 8)[0]
            require(w and h and 32 <= header_length <= size - 12, "NVSG header")
            yield kind, w, h


def inventory(folder):
    cells = {name: Counter() for name in ("vis", "bs", "bg", "sd", "graph")}
    masks = Counter()
    for item in folder.iterdir():
        group = re.fullmatch(r"graph(?:_(bg|bs|vis|sd)[0-9]*)?\.bin", item.name.lower())
        if not group or not item.is_file():
            continue
        for kind, w, h in dimensions(item):
            cells[group[1] or "graph"][w, h] += 1
            if kind == 3:
                masks[f"{w}x{h}"] += 1
    def describe(sizes):
        w, h = min(sizes, key=lambda k: (-sizes[k], k))
        return dict(entries=sum(sizes.values()), uhd=sizes[3840, 2160],
                    most_common=[w, h, sizes[w, h]],
                    over_2048=sum(n for dims, n in sizes.items() if max(dims) > 2048),
                    over_4096=sum(n for dims, n in sizes.items() if max(dims) > 4096))
    require(all(cells[k] for k in ("graph", "vis", "bs", "bg")), "missing image archive family")
    return dict(archives={k: describe(v) for k, v in cells.items() if v},
                type3=dict(sorted(masks.items())))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folders", nargs="+", type=Path)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    rows = {}
    for p, _, _ in select_games(args.folders, all_seven=args.write):
        root, = [f for f in args.folders if (f / p["exe"]).is_file() and (f / p["hcb"]).is_file()]
        result = rows[p["id"]] = inventory(root)
        vis = result["archives"]["vis"]
        print(p["id"], "vis 3840x2160", vis["uhd"], "/", vis["entries"], "type 3", result["type3"])
    if args.write:
        (DB / "images.json").write_text(json_text(rows), encoding="utf-8", newline="\n")
    else:
        stored = read_json("images")
        require(all(row == stored[name] for name, row in rows.items()), "different local archive counts")


if __name__ == "__main__":
    main()
