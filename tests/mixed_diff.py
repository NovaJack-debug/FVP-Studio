"""Differential test of interleaved texture writes and the original frame loop."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from graph_diff import compare, compare_updates, operations, STRIDE
from layout import DB, json_text, read_json, require, select_games
from mask_oracle import MountedMask
from mixed_oracle import MixedRender
from resources_oracle import ResourceProbe
from support import DEFAULT_MODEL, digest
import mixed_cases as mx
import mask_cases as m


def source(image, mode, save, family):
    canvas = mx.g.CANVAS[mode]
    mounts = [("--bin","art",mx.assets(mode,save))]
    r = MixedRender(image,mounts,family)
    if not save:
        # A separate address range allows the full UHD plane, CPU text boxes,
        # raster workspace and resource directory to coexist in the same VM.
        files = ResourceProbe(r, mounts, limit=0x800000 if mode == 17 else 0x400000,
                              scratch=0xF000000)
        alpha = m.plane(canvas,"hard")
        pitch = 4*canvas[0]+20
        MountedMask(r,canvas,[],m.seeded(pitch,canvas[1]),
                    [(alpha,m.expected(alpha,canvas,canvas))],pitch,files)
    return r


def little_endian(edit):
    argb = bytes.fromhex(edit["argb"])
    result = bytearray(len(argb))
    for i in range(4):
        result[i::4] = argb[3-i::4]
    return bytes(result)


class TextureCheck:
    def __init__(self):
        self.surfaces = {}
        self.counts = Counter()
        self.graph = Counter()
        self.checked = self.copied = self.total = 0

    def text(self, edit, observed, frame):
        op = edit["action"]
        slot, handle = edit["slot"]-4096, edit["first"]
        w,h = edit["surface"]
        label = f"frame {frame} text {slot} {op} handle {handle}"
        kind = {"text_alloc":"clear","text_clear":"clear",
                "text_publish":"publish","release":"release"}[op]
        box = None if kind == "release" else tuple(edit.get("patch", [0,0,w,h]))
        require(observed[:5] == (kind,edit["before"],slot,handle,box),
                f"{label} event {observed[:5]}")
        self.counts[op] += 1
        if op == "text_alloc":
            require(slot not in self.surfaces, f"{label} missing release")
            self.surfaces[slot] = (handle, w, h, bytearray((bytes(w*4)+b"\xcc"*28)*h))
        ident,tw,th,target = self.surfaces[slot]
        require((ident,tw,th) == (handle,w,h), f"{label} stale binding")
        if kind == "release":
            require(observed[-1] is None, f"{label} bytes after release")
            del self.surfaces[slot]
            return
        x,y,x1,y1 = box
        width = 4*(x1-x)
        data = little_endian(edit) if kind == "publish" else bytes(w*h*4)
        if kind == "publish":
            self.copied += len(data)
        require(len(data) == width*(y1-y), f"{label} data length")
        require(data == observed[-1], f"{label} pixel mismatch")
        self.total += len(data)
        pitch = 4*w+28
        for i in range(y,y1):
            j,k = pitch*i+4*x,width*(i-y)
            target[j:j+width] = data[k:k+width]

    def frame(self, r, row, frame):
        g = r.graph
        edits, order = [], []
        n = tiles = 0
        for entry in row.get("graph_updates", []):
            if entry["slot"] >= 4096:
                self.text(entry, g.text_events[n], frame)
                order.append(("text", n))
                n += 1
            else:
                edits.append(entry)
                for _ in operations([entry]):
                    order.append(("graph", tiles))
                    tiles += 1
        require(order == g.order and n == len(g.text_events), f"interleaved update order {frame}")
        compare_updates(g.events, {"graph_updates":edits}, frame, self.graph)
        g.order.clear()
        g.text_events.clear()
        require(g.locked is None and len(self.surfaces) == len(g.textures), "text lifetime")
        for slot,desc in g.textures.values():
            ident,tw,th,expected = self.surfaces[slot]
            require((ident,tw,th) == (desc["id"],desc["tw"],desc["th"]), "resident text handle")
            actual = r.cpu.mem_read(desc["address"],len(expected))
            require(actual == expected, f"text rows and padding, frame {frame} slot {slot}")
            self.checked += len(actual)
        return dict(events=n, tiles=tiles, calls=len(row["calls"]), live=len(g.textures),
                    resident=[s[0] for _,s in sorted(self.surfaces.items())])


def verify(image, case, rows):
    name,mode,save,family = case
    r = source(image,mode,save,family)
    records = r.sequence(mx.scene(mode,save),mx.g.CANVAS[mode],mx.g.client(mode),[],
                         mx.timeline(mode,save),mode=int(mode!=17),
                         load_samples=mx.FULL if save else None)
    check = TextureCheck()
    timeline = []
    for i,(observed,row) in enumerate(zip(records,rows,strict=True),1):
        require(compare(observed,row,name) == 0, f"{name} vertex mismatch")
        timeline.append(check.frame(r,row,i))
    reads = r.finish()
    require(len(reads) == (3 if save else 5), "unexpected BIN read count")
    require(sorted(check.surfaces) == [1,4] and check.counts["text_alloc"] == check.counts["release"]+2,
            "unbalanced text bindings")
    mask_bytes = 0
    if not save:
        require(len(r.mounted_mask.finish()) == 1, "mask count")
        mask_bytes = len(r.mounted_mask.seed)
    calls = [call[0] for row in rows for call in row["calls"]]
    total = dict(sweeps=len(timeline),presents=calls.count("present"),records=len(calls),
                 text_events=sum(check.counts.values()),text_rows=r.graph.rows,
                 text_copies=check.copied,text_writes=check.total,text_checked=check.checked,
                 graph_checked=(sum(check.graph.values())-check.graph["release"])*STRIDE,
                 mask_checked=mask_bytes)
    return dict(total=total,canvas=list(mx.g.CANVAS[mode]),font=family,post_table=mode==17,
                save=save,timeline=timeline,text=dict(sorted(check.counts.items())),
                image=dict(sorted(check.graph.items())),data_digest=digest(rows))


def cases(system):
    return [(*args,None) for args in mx.CASES]+(
        [("gdi_hd",14,False,mx.FAMILY), ("gdi_load",17,True,mx.FAMILY)] if system else [])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--system",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--strict",action="store_true")
    parser.add_argument("folders",nargs="+")
    args = parser.parse_args()
    require(not args.write or (args.also_model and args.system), "need both model builds and GDI")
    runs = cases(args.system)
    rows = {key:mx.execute(args.model.resolve(),*params) for key,*params in runs}
    if args.also_model:
        for key,*params in runs:
            require(rows[key] == mx.execute(args.also_model.resolve(),*params), f"{key} CPU builds")
    def check(pair):
        key,image = pair
        tests = {case[0]:verify(image,case,rows[case[0]]) for case in runs}
        totals = Counter()
        for data in tests.values():
            totals.update(data["total"])
        print(f"{key:10} {totals['sweeps']} sweeps, {totals['records']} records, "
              f"{totals['text_events']} text operations, {totals['text_checked']} surface bytes",flush=True)
        return key,dict(cases=tests,per_image=dict(totals))
    profiles,results = [],{}
    pairs = ((p["id"],image) for p,image,_ in select_games(args.folders,all_seven=args.write))
    with ThreadPoolExecutor(max_workers=args.jobs) as pool:
        for key,data in pool.map(check,pairs):
            require(not results or results == data, "different EXE behavior")
            profiles.append(key)
            results = data
    if args.strict:
        saved = read_json("mixed")
        require(set(profiles) <= set(saved["verified_profiles"]) and
                all(saved["cases"][k] == v for k,v in results["cases"].items()), "mixed report changed")
    if args.write:
        results["verified_profiles"] = profiles
        (DB/"mixed.json").write_text(json_text(results),encoding="utf-8",newline="\n")


if __name__ == "__main__":
    main()
