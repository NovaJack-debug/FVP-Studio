"""Drive messages, saves, slots and presentations through the same x86 stack."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from idle_cases import cases, predictions, summary
from idle_oracle import InteractiveReference
from layout import DB, json_text, read_json, require, select_games
from mixed_diff import TextureCheck, STRIDE
from render_diff import compare_calls
from support import DEFAULT_MODEL


def compare(image, name, case, expected, reference=InteractiveReference):
    ref = reference(image, case)
    texture = TextureCheck()
    for i,(step,model) in enumerate(zip(case.steps,expected,strict=True),1):
        label = f"{name} step {i} {step}"
        actual = ref.step(step)
        require(set(actual) | {"graph_updates"} == set(model), label + " keys")
        for key,value in actual.items():
            if key == "calls":
                compare_calls(value, model[key], label)
            else:
                require(value == model[key], f"{label} {key}: x86 {value} vs model {model[key]}")
        texture.frame(ref, model, label)
    require(ref.resumes == ref.saves.loads, name + " missing resume")
    return dict(resumes=ref.resumes,tiles=sum(texture.graph.values()),
                tile_bytes=(sum(texture.graph.values())-texture.graph["release"])*STRIDE,
                text_events=sum(texture.counts.values()),text_bytes=texture.checked)


def verify(pair):
    image,outputs = pair
    results = [compare(image,name,case,outputs[name]) for name,case in cases().items()]
    return image.profile["id"], {k:sum(r[k] for r in results) for k in results[0]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",type=Path,default=DEFAULT_MODEL)
    parser.add_argument("--also-model",type=Path)
    parser.add_argument("--write",action="store_true")
    parser.add_argument("--jobs",type=int,choices=range(1,8),default=1)
    parser.add_argument("folders",nargs="+")
    args = parser.parse_args()
    outputs = predictions(args.model.resolve())
    if args.also_model:
        require(outputs == predictions(args.also_model.resolve()), "different model traces")
    report = summary(outputs)
    profiles = []
    pairs = ((image,outputs) for _,image,_ in select_games(args.folders,all_seven=args.write))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for profile,checks in pool.map(verify,pairs):
            require(report.setdefault("checks",checks) == checks, "different image observations")
            profiles.append(profile)
            n = report["per_image"]
            print(f"{profile:10} {n['steps']} steps, {n['records']} calls, {n['presents']} presents, "
                  f"{checks['resumes']} resumes, {checks['text_bytes']} text bytes",flush=True)
    if args.write:
        report["verified_profiles"] = profiles
        (DB/"idle.json").write_text(json_text(report),encoding="utf-8",newline="\n")
    else:
        old = read_json("idle")
        require(all(old[k] == v for k,v in report.items()), "idle trace changed")
        require(set(profiles) <= set(old["verified_profiles"]), "unverified image")


if __name__ == "__main__":
    main()
