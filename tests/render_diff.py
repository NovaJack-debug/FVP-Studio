"""Compare normalized D3D9 requests with the local, pinned engine routines."""
import argparse
from pathlib import Path
from struct import pack
from concurrent.futures import ProcessPoolExecutor

from render_cases import HD, UHD, PANEL, probes, layer_cases, sequences, predictions, summary
from support import DEFAULT_MODEL
from layout import DB, json_text, read_json, require, select_games
from render_oracle import RenderReference
from device_oracle import DeviceReference
from calibration_oracle import CalibrationReference
from render_cases import calibration
from device_cases import CASES, device_results, device_summary


def compare(actual, model, name):
    require(actual.get("load") == model.get("load"), f"{name} load presentation mismatch")
    for key in ("mode", "matched", "output", "views", "success"):
        require(actual[key] == model[key], f"{name} {key}: {actual[key]} vs {model[key]}")
    return compare_calls(actual["calls"], model["calls"], name)


def compare_calls(left, right, name):
    require(len(left) == len(right), f"{name} record count {len(left)} vs {len(right)}")
    for i, (a, b) in enumerate(zip(left, right)):
        label = f"{name} #{i} {a[0]}"
        if a == b and a[0] not in ("draw", "solid"):
            continue
        require(a[0] == b[0] and a[0] in ("draw", "solid"), f"{label}: {a} != {b}")
        require(len(a) == len(b) == 5, label + " vertex count")
        for v, w in zip(a[1:], b[1:]):
            require(len(v) == len(w) and v[2:5] == w[2:5], label + " z, rhw or diffuse")
            for u1, u2 in zip(v[5:], w[5:]):
                require(pack("<f", u1) == pack("<f", u2), label + " UV")
            for x1, x2 in zip(v[:2], w[:2]):
                require(pack("<f",x1)==pack("<f",x2), f"{label} XY {x1} vs {x2}")
    return 0.


def verify(task):
    p,image,sample_card,outputs,responses = task
    sites = {e["at"] for fn in read_json("functions") for e in fn["edges"]
             if e["kind"] == "indirect_call"}
    machine = RenderReference(image)
    alignment = CalibrationReference(image)
    alignment.verify(sample_card)
    machine.sites.update(alignment.sites)
    errors = []
    for name, t in probes():
        errors.append(compare(machine.frame(**t), outputs[name], name))
    for name, code, size, slots, extra in layer_cases():
        sample = RenderReference(image)
        observed = sample.layers(code, size, PANEL, slots, **extra)
        for address, entry in sample.sites.items():
            require(machine.sites.setdefault(address, entry) == entry, "inconsistent COM call")
        errors.append(compare(observed, outputs[name], name))
    for group, code, size, slots, frames, mode, extra in sequences():
        sample = RenderReference(image)
        params = extra.copy()
        monitor = params.pop("monitor", PANEL)
        actual = list(sample.sequence(code, size, monitor, slots, frames, mode, **params))
        require(len(actual) == len(frames), "sequence frame count")
        for index, frame in enumerate(actual, 1):
            name = f"{group}_{index}"
            errors.append(compare(frame, outputs[name], name))
        for address, entry in sample.sites.items():
            require(machine.sites.setdefault(address, entry) == entry, "inconsistent COM call")
    for name, (canvas, monitor, steps) in CASES.items():
        device = DeviceReference(image, canvas, monitor)
        for i, step in enumerate(steps):
            actual = device.tick(*step)
            require(actual == responses[name][i], f"{p['id']} device {name} step {i+1}")
        for address, entry in device.sites.items():
            require(machine.sites.setdefault(address, entry) == entry, "inconsistent device site")
    for dims, kind in ((HD, 3), ((3840, 1080), 3), (UHD, 2)):
        RenderReference(image).rejected_mask(UHD, dims, kind)
    require(machine.sites.keys() <= sites, "unindexed call site")
    calls = [machine.sites[key] for key in sorted(machine.sites)]
    return p["id"],calls,max(errors)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    parser.add_argument("folders", nargs="+")
    args = parser.parse_args()
    outputs = predictions(args.model.resolve())
    if args.also_model:
        other = predictions(args.also_model.resolve())
        require(outputs.keys()==other.keys(),"different model scenes")
        for key,value in outputs.items():
            compare(value,other[key],key)
    report = summary(outputs)
    sample_card, report["calibration"] = calibration(args.model.resolve())
    responses = device_results(args.model.resolve())
    report["device_checks"] = device_summary(responses)
    profiles = []
    max_xy = 0.
    def tasks():
        for p,image,_ in select_games(args.folders,all_seven=args.write):
            yield p,image,sample_card,outputs,responses
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name,calls,error in pool.map(verify,tasks()):
            report["rejected_masks_per_image"] = 3
            max_xy = max(max_xy,error)
            require(report.setdefault("callsites",calls)==calls,"inconsistent renderer sites")
            profiles.append(name)
            print(f"{name:10} {len(outputs)} scenes, {len(calls)} sites, "
                  f"{report['records_per_image']:,} records, "
                  f"max position difference {error:.10g} px",flush=True)
    report["xy_tolerance_px"] = 0.
    report["max_xy_error_px"] = max_xy
    if args.write:
        report["verified_profiles"] = profiles
        (DB / "renderer.json").write_text(json_text(report), encoding="utf-8", newline="\n")
    else:
        stored = read_json("renderer")
        require(all(stored[k] == v for k, v in report.items()), "stale renderer report")
        require(set(profiles) <= set(stored["verified_profiles"]), "unlisted image")
    print("Verified", len(profiles) * report["records_per_image"], "normalized renderer records")


if __name__ == "__main__":
    main()
