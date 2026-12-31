"""Cross-check local synthetic observations. Do not publish raw input folders.

Supply the JSONL from each probe architecture, followed by the directories
created by studio_probe.py prepare. Only the whitelisted counters, dimensions,
RGB checksums and known profile identifiers can enter the public report.
"""
import argparse
import json
from pathlib import Path
import re
from studio_probe import results
from layout import DB, json_text, read_json, require

PROFILES = [r["id"] for r in read_json("profiles")]
GPU_CASES = ("hd", "qhd", "uhd", "uhd-tiles", "uhd-preview", "uhd-overlay",
             "uhd-to-panel", "uhd-to-hd", "hd-to-uhd", "uhd-history", "uhd-mask", "uhd-mask-soft",
             "uhd-reset", "uhd-slot", "uhd-load", "movie-uhd", "movie-padded", "composed-qhd", "aligned-qhd",
             "composed-uhd", "aligned-uhd", "uhd-window")


def numbers(item):
    require(isinstance(item, list) and len(item) == 2 and
            all(type(n) is int and 0 < n < 65536 for n in item), "invalid dimensions")
    return item


def rgb(value):
    require(value is None or re.fullmatch(r"[0-9a-f]{8}", value), "unexpected RGB checksum")
    return value


def calibration(rows):
    require(isinstance(rows, list) and len(rows) == 4, "missing calibration controls")
    for i, row in enumerate(rows):
        require(isinstance(row, list) and len(row) == 6 and all(type(n) is int for n in row[:5]),
                "unexpected calibration fields")
        destination, shift, hr, blue, neighbor, offset = row
        require([destination, shift] == [1 + i // 2, i % 2] and 0 <= hr < 2**32 and
                0 <= blue <= 255 and 0 <= neighbor <= 255 and
                offset == (-.5 if blue == 255 else 0), "unexpected calibration result")
        if destination == 2:
            require(hr == 0 and [blue, neighbor] == ([0, 255] if shift else [255, 0]),
                    "system memory reference failed")
    return rows


def gpu_results(path):
    header, *rows = map(json.loads, path.read_text("utf-8-sig").splitlines())
    caps = {}
    for flag in ("hal", "windowed", "d3dx31", "uhd_mode"):
        require(type(header[flag]) is bool, "invalid capability")
        caps[flag] = header[flag]
    for key in ("desktop", "max_texture"):
        caps[key] = numbers(header[key])
    require(caps["windowed"] and caps["hal"], "requires windowed HAL")
    caps["calibration"] = calibration(header["calibration"])
    cases = {}
    for row in rows:
        key = row["case"]
        require(key in GPU_CASES and key not in cases, "unexpected GPU case")
        item = cases[key] = {k: numbers(row[k]) for k in ("texture", "scene", "back")}
        if key in ("uhd-slot", "uhd-load"):
            require(len(row["frames"]) == 8 and all(type(n) is int and 0 <= n < 2**32
                    for n in row["frames"]), "slot frame checksums")
            require(row["thumbnail"] == [0x37c4d2, 0, 14400] and row["slot_bytes"] == 544150,
                    "save did not contain the previous scene")
            for field in ("frames", "thumbnail", "slot_bytes"):
                item[field] = row[field]
        if key == "uhd-load":
            require(len(row["fades"]) == 8 and all(type(n) is int and 0 <= n < 2**32
                    for n in row["fades"]), "load frame checksums")
            item["fades"] = row["fades"]
        if key in ("uhd-reset", "uhd-window"):
            count = 8 if key == "uhd-reset" else 5
            require(len(row["frames"]) == count and all(len(f) == 6 and all(
                type(n) is int and 0 <= n < 2**32 for n in f) for f in row["frames"]), "reset data")
            item["frames"] = row["frames"]
        if key.startswith("movie-"):
            item["movie_texture"] = numbers(row["movie_texture"])
            require(row["movie_format"] == 22, "expected X8R8G8B8")
            item["movie_format"] = 22
        for k in ("format", "draws", "views", "preview_reads", "mask_reads", "presents",
                  "scene_exact", "back_exact", "back_stripes", "seam_errors", "edge_errors"):
            require(type(row[k]) is int and 0 <= row[k] <= 16777216, "invalid measurement")
            item[k] = row[k]
        for k in ("scene_rgb32", "back_rgb32"):
            require(rgb(row[k]) is not None, "missing RGB checksum")
            item[k] = row[k]
        w, h = item["scene"]
        require(item["scene_exact"] == w * h, "GPU scene differed")
        if key.startswith("composed-"):
            require(item["scene"] == item["back"] and item["back_exact"] < w * h, "alignment control")
        elif item["scene"] == item["back"]:
            require(item["back_exact"] == w * h and item["back_rgb32"] == item["scene_rgb32"],
                    "GPU output differed")
        else:
            require(item["back_stripes"] * 2 < item["back"][0] * item["back"][1], "scale control")
    require(set(cases) == set(GPU_CASES), "incomplete GPU results")
    return caps, cases


def label(r):
    if r["image"] != r["canvas"]:
        if r["image"] == [2560, 1440]:
            require(r["fit"] and r["scene"] == r["image"] and r["canvas"] == [1920, 1080],
                    "unexpected QHD composition")
            if r["mask"]:
                require(r["repair"] and r["align"], "expected both repairs")
                return "aligned-qhd-mask"
            return "aligned-qhd" if r["align"] else "composed-qhd"
        require(r["image"] == [3840, 2160] and r["canvas"] == [1920, 1080],
                "unexpected half-scale source")
        if r["depth"]:
            return "cg-depth-hd" if r["scene"] == r["canvas"] else "cg-depth-composed"
        if r["mask"]:
            require(r["repair"] and not r["fit"], "unexpected CG mask test")
            return "cg-mask-repaired"
        if r["fit"]:
            return "cg-panel-adapter" if r["align"] else "cg-panel"
        return "cg-hd" if r["scene"] == r["canvas"] else "cg-composed"
    if r["canvas"] != r["scene"]:
        if not r["mask"]:
            return "compose"
        return ("compose-" + str(r["scene"][1]) + ("-panel" if r["fit"] else "") +
                ("-repaired" if r["repair"] else "-baseline"))
    if r["align"] and not r["mask"] and r["canvas"] == [3840, 2160]:
        return "uhd-adapter"
    if r["mask"]:
        return "uhd-mask-passthrough" if r["repair"] else "uhd-mask"
    if r["history"]:
        return "uhd-history"
    if r["overlay"]:
        return "uhd-overlay"
    if r["alpha"]:
        return "uhd-rgba"
    if r["fit"]:
        return "uhd-to-panel"
    return {1080: "hd", 1440: "qhd", 2160: "uhd-tiles"}[r["canvas"][1]]


def collect(x86, x64, roots):
    caps, cases = gpu_results(x86)
    require((caps, cases) == gpu_results(x64), "32-bit / 64-bit GPU results differ")
    players, runs = {}, 0
    for folder in roots:
        files = sorted((folder.resolve() / "live").glob("*/test.json"))
        require(files, "empty test run")
        for path in files:
            row = results(path.parent)
            name, profile = label(row), row["profile"]
            require(profile in PROFILES and row["display"] == caps["desktop"], "unexpected environment")
            runs += 1
            group = players.setdefault(name, dict(profiles=[], runs=0, rgb_profiles=[]))
            group["runs"] += 1
            if profile not in group["profiles"]:
                group["profiles"].append(profile)
            # A repeated run can add checksums to an earlier count-only result.
            has_rgb = all(f["scene_rgb32"] and f["back_rgb32"] for f in row["frames"])
            if has_rgb and profile not in group["rgb_profiles"]:
                group["rgb_profiles"].append(profile)
            for k in ("image", "canvas", "scene", "texture"):
                require(group.setdefault(k, numbers(row[k])) == row[k], f"{name}: different {k}")
            for frame in row["frames"]:
                n = frame["frame"]
                counters = dict(draws=frame["draws"], back=numbers(frame["output"]),
                                scene_exact=frame["scene_exact"], back_exact=frame["back_exact"],
                                back_stripes=frame["back_stripes"], edge_errors=frame["edges"],
                                seam_errors=frame["seams"])
                if "reference_exact" in frame:
                    for key in ("reference_exact", "scene_quadrants", "back_quadrants"):
                        counters[key] = frame[key]
                ref = group.setdefault("frame_" + str(n), {})
                if has_rgb:
                    for k in ("scene_rgb32", "back_rgb32"):
                        counters[k] = rgb(frame[k])
                for key, value in counters.items():
                    require(ref.setdefault(key, value) == value, f"{name}: different {key} at frame {n}")
                if name.startswith("cg-"):
                    if name in ("cg-hd", "cg-depth-hd") or (n == 15 and row["mask"]):
                        continue
                    gpu = cases["uhd-tiles"]
                    for k in ("scene", "texture"):
                        require(group[k] == gpu[k], f"{name}: different {k}")
                    for k in ("scene_exact", "scene_rgb32"):
                        require(counters[k] == gpu[k], f"{name}: UHD scene differed")
                    if name.startswith("cg-panel"):
                        panel = cases["uhd-to-panel"]
                        require(counters["back"] == panel["back"] and
                                counters["back_rgb32"] == panel["back_rgb32"], "CG panel differed")
                    continue
                if name == "aligned-qhd-mask" and n == 15:
                    require(counters["scene_rgb32"] == counters["back_rgb32"] and
                            counters["reference_exact"] == 3686400, "mask final pass")
                    continue
                if row["scene"] != row["canvas"] and not name.endswith("qhd") and name != "aligned-qhd-mask":
                    continue  # 1.00 can compose a 1080p script at higher resolution.
                case = {"uhd-rgba": "uhd-tiles", "uhd-mask-passthrough": "uhd-mask",
                        "uhd-adapter": "uhd-tiles", "aligned-qhd-mask": "aligned-qhd"}.get(name, name)
                if n == 2 and (row["mask"] or row["history"]) and row["scene"] == row["canvas"]:
                    case = "uhd-tiles"
                gpu = cases[case]
                for k in ("scene", "texture"):
                    require(group[k] == gpu[k], f"{case}: different {k}")
                for k in ("back", "scene_exact", "back_exact", "edge_errors", "seam_errors",
                          "back_stripes", "scene_rgb32", "back_rgb32"):
                    if k in counters:
                        require(counters[k] == gpu[k], f"{case}: different {k}")
    for entry in players.values():
        for k in ("profiles", "rgb_profiles"):
            entry[k].sort(key=PROFILES.index)
    return dict(device=caps, probe_architectures=["x86", "x64"], probe=cases,
                player_runs=runs, player=dict(sorted(players.items())))


def validate(report):
    calibration(report["device"]["calibration"])
    pump = report["probe"]["uhd-window"]
    frames = pump["frames"]
    require(pump["scene"] == pump["back"] == [3840,2160] and pump["presents"] == 5 and
            pump["draws"] == 10 and pump["views"] == 10 and
            [f[:3] for f in frames] == [[1,0,0], [2,0,0], [2,1,1], [2,0,2], [3,0,2]] and
            all(f[3:5] == [8294400,8294400] for f in frames) and
            frames[1][5] == frames[2][5] == frames[3][5] and len({f[5] for f in frames}) == 3 and
            frames[-1][5] == int(pump["back_rgb32"],16), "window activation or repaint changed pixels")
    tests = report["player"]
    slot = report["probe"]["uhd-slot"]
    require(slot["scene"] == slot["back"] == [3840,2160] and slot["presents"] == 8 and
            slot["draws"] == 19 and slot["preview_reads"] == 1 and slot["views"] == 21 and
            slot["scene_exact"] == slot["back_exact"] == 8294400 and
            slot["thumbnail"] == [0x37c4d2, 0, 14400] and slot["slot_bytes"] == 544150 and
            len(set(slot["frames"])) == 7 and slot["frames"][-1] == slot["frames"][-2] ==
            int(slot["back_rgb32"], 16), "slot replay mismatch")
    load = report["probe"]["uhd-load"]
    fades = load["fades"]
    require(load["frames"] == slot["frames"] and load["thumbnail"] == slot["thumbnail"] and
            load["draws"] == 38 and load["presents"] == 16 and load["views"] == 37 and
            load["preview_reads"] == 1 and load["slot_bytes"] == slot["slot_bytes"] and
            load["back"] == load["scene"] == [3840,2160] and
            load["scene_exact"] == load["back_exact"] == 8294400 and
            fades[0] == slot["frames"][2] and fades[-1] == slot["frames"][1] and
            len(set(fades)) == 7 and fades[3] == fades[4], "load fade replay mismatch")
    reset = report["probe"]["uhd-reset"]
    require(reset["draws"] == 1083 and reset["presents"] == 8 and len(reset["frames"]) == 8,
            "reset cycle count")
    for frame, count in zip(reset["frames"], (0,0,1,1,2,2,3,4)):
        single = report["probe"]["uhd-to-panel" if count % 2 else "uhd-tiles"]
        require(frame == [*single["back"], count, 8294400, single["back_exact"],
                          int(single["back_rgb32"], 16)], "reset pixel regression")
    for name in ("movie-uhd", "movie-padded"):
        item = report["probe"][name]
        require(item["movie_texture"] in ([[4096,4096]] if name == "movie-padded"
                                          else [[3840,2160],[4096,4096]]), "movie backing")
        require(item["scene"] == item["back"] == [3840,2160] and item["movie_format"] == 22
                and item["scene_exact"] == item["back_exact"] == 8294400
                and item["back_rgb32"] == item["scene_rgb32"] == report["probe"]["uhd"]["scene_rgb32"]
                and item["draws"] == 1 and not item["seam_errors"] and not item["edge_errors"],
                "movie probe differed from the original RGB test pattern")
    for case in ("cg-hd", "cg-composed", "cg-mask-repaired"):
        require(tests[case]["rgb_profiles"] == PROFILES, "incomplete CG test")
    require(tests["cg-hd"]["frame_2"]["back_stripes"] == 0 and
            tests["cg-hd"]["frame_2"]["scene_rgb32"] != tests["cg-composed"]["frame_2"]["scene_rgb32"],
            "missing downscale control")
    require(tests["cg-composed"]["frame_2"] == tests["cg-mask-repaired"]["frame_2"] and
            tests["cg-mask-repaired"]["frame_15"]["reference_exact"] == 8294400, "CG mask changed")
    require("cg-panel" in tests, "missing panel test")
    for suffix in ("hd", "composed"):
        require(tests["cg-" + suffix] == tests["cg-depth-" + suffix],
                "projection and direct scale differed")
    for old, new in (("cg-panel", "cg-panel-adapter"), ("uhd-tiles", "uhd-adapter")):
        for f in ("frame_2", "frame_15"):
            require(tests[old][f] == tests[new][f], "adapter changed a passthrough result")
    for key, count in (("qhd", 3686400), ("uhd", 8294400)):
        for mode in ("composed", "aligned"):
            case = mode + "-" + key
            gpu = report["probe"][case]
            require(gpu["scene_exact"] == count and (gpu["back_exact"] == count) == (mode == "aligned"),
                    "final quad pixel count")
            if key == "qhd":
                for n in ("frame_2", "frame_15"):
                    sample = tests[case][n]
                    require(all(sample[k] == gpu[k] for k in ("scene_rgb32", "back_rgb32", "back_exact")),
                            "live alignment control")
    both = tests["aligned-qhd-mask"]["frame_15"]
    require(both["reference_exact"] == 3686400 and both["scene_rgb32"] == both["back_rgb32"],
            "combined repairs")
    for case in ("uhd-tiles", "uhd-to-panel", "uhd-overlay", "uhd-history",
                 "uhd-mask", "uhd-mask-passthrough"):
        r = tests[case]
        require(r["profiles"] == PROFILES, "incomplete seven-build set")
        for frame in ("frame_2", "frame_15"):
            require(r[frame]["scene_exact"] == 8294400, "native scene mismatch")
            if case != "uhd-to-panel" or r[frame]["back"] == [3840, 2160]:
                require(r[frame]["back_exact"] == 8294400, "native buffer mismatch")
    for height, pixels in ((1440, 3686400), (2160, 8294400)):
        for flag in ("baseline", "repaired"):
            item = tests[f"compose-{height}-{flag}"]
            require(item["profiles"] == PROFILES, "incomplete legacy test")
            matches = item["frame_15"]["reference_exact"]
            require((matches == pixels) == (flag == "repaired"), "mask control failed")
        prefix = f"compose-{height}-"
        require(tests[prefix+"baseline"]["frame_2"] == tests[prefix+"repaired"]["frame_2"],
                "pre-mask frame changed")
    require(report["player_runs"] == sum(x["runs"] for x in tests.values()), "run count")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("x86", type=Path)
    parser.add_argument("x64", type=Path)
    parser.add_argument("folders", type=Path, nargs="*")
    parser.add_argument("--refresh-probe", action="store_true",
                        help="keep the verified player matrix and require all its GPU controls to match")
    parser.add_argument("--write", action="store_true", help="requires full seven-profile matrix")
    args = parser.parse_args()
    if args.refresh_probe:
        require(not args.folders, "unexpected player inputs for probe-only verification")
        data = read_json("hardware")
        caps, cases = gpu_results(args.x86)
        require((caps, cases) == gpu_results(args.x64), "different probe architectures")
        require(all(caps[k] == v for k, v in data["device"].items()) and
                all(cases[k] == v for k,v in data["probe"].items()),
                "device or existing GPU controls changed, use the full player matrix")
        data["device"] = caps
        data["probe"] = cases
        validate(data)
    else:
        require(args.folders, "expected player folders or --refresh-probe")
        data = collect(args.x86, args.x64, args.folders)
    if args.write:
        validate(data)
        (DB / "hardware.json").write_text(json_text(data), encoding="utf-8", newline="\n")
    print(f"{len(data['probe'])} matched x86/x64 probe cases, {data['player_runs']} player runs")
    for name, row in data["player"].items():
        last = row["frame_15"]
        print(f"{name:30} {len(row['profiles'])} builds, "
              f"{last.get('reference_exact', last['scene_exact']):,} matching scene pixels")


if __name__ == "__main__":
    main()
