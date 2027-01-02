"""Count seven-build x86 comparisons separately from milestone estimates."""
import argparse
from collections import Counter
from layout import ROOT, DB, json_text, read_json, require

FAMILIES = (
    ("图层与命中", ("Prim",)), ("动画和镜头", ("Motion", "V3D")),
    ("图像与转场", ("Graph", "Dissolve", "Color")), ("输入和计时", ("Control", "Input", "Cursor", "Timer")),
    ("文字和历史", ("Text", "Gaiji", "History")), ("线程", ("Thread",)),
    ("存档与读档", ("Save", "Load")), ("零件与雪花", ("Parts", "Snow")),
    ("音频和影片", ("Audio", "Sound", "Movie", "Lip")),
    ("数值与标志", ("Flag", "Float", "Int", "Rand")),
    ("窗口和系统", ("Window", "Exit", "Title", "Sys", "Menu", "Debmess", "BREAKPOINT")),
)


def counts(done, total):
    require(0 <= done <= total, "inconsistent coverage")
    return dict(done=done, remaining=total - done, total=total,
                percent=round(100 * done / total, 1) if total else None)


def report():
    verified = read_json("verification")
    names_report = read_json("declarations")
    pools = read_json("pools")
    threads = read_json("threads")
    pairs = read_json("thread_pairs")
    provenance = read_json("thread_routes")
    rotations,angles = read_json("rotation"),read_json("matrices")
    rot_gpu,preview_gpu = read_json("rotation_gpu"),read_json("preview_gpu")
    samples = read_json("samples")
    slots = read_json("slots")
    render = read_json("renderer")
    settings = read_json("settings")
    cells = read_json("system_cells")
    window = read_json("window")
    idle = read_json("idle")
    player,slider = read_json("player"),read_json("slider")
    sessions, session_gpu = read_json("sessions"),read_json("session_gpu")
    streams, signals = read_json("streams"), read_json("signals")
    voices = read_json("voices")
    films = read_json("films")
    film_gpu = read_json("film_gpu")
    wmv, wmv_gpu = read_json("wmv"), read_json("wmv_gpu")
    uhd, videos = read_json("wmv_uhd"), read_json("wmv_stream_gpu")
    fonts = read_json("fonts")
    catalog = read_json("catalog")
    pages = read_json("codepages")
    textures = read_json("textures")
    masks = read_json("masks")
    graphs = read_json("graph_render")
    reloads = read_json("reload")
    cycles = read_json("cycles")
    presenter = read_json("presenter")
    mixed = read_json("mixed")
    hardware = read_json("mixed_gpu")
    plate = read_json("plate")
    profiles = {p["id"] for p in read_json("profiles")}
    require(profiles == set(verified["verified_profiles"]) == set(samples), "incomplete profile set")
    require(profiles == set(catalog["profiles"]) == set(pages["verified_profiles"]) and
            all(r["included"]+len(r["skipped"]) == r["records"] for r in catalog["cases"].values()) and
            set(pages["script_checks"]) == set(pages["cases"]) and
            all(r["lead_count"] == sum(b+1-a for a,b in r["ranges"]) for r in pages["cases"].values()),
            "incomplete catalog or code page data")
    catalog_checks = {k: v+catalog["gdi"][k] for k,v in catalog["synthetic"]["totals"].items()}
    catalog_checks["callbacks"] = sum(r["records"] for r in catalog["cases"].values())
    page_checks = dict(pages=len(pages["cases"]), flags=256*len(pages["cases"]),
                       checks=sum(pages["script_checks"].values()),
                       steps=sum(x["steps"] for x in pages["cases"].values()))
    require(profiles == set(fonts["verified_profiles"]) == set(textures["verified_profiles"]) and
            sum(len(f["samples"]) for f in fonts["families"]) == fonts["per_image"]["glyphs"] and
            sum(len(f["scripts"]) for f in fonts["families"]) == fonts["per_image"]["scripts"],
            "incomplete font data")
    for trial in (textures["gdi"], textures["fixture"]):
        require(len(trial["timeline"]) == len(trial["gpu"]) == trial["per_image"]["frames"] == 8 and
                all(row["sharp_exact"] == row["duplicate_exact"] == row["aligned_exact"] == 3840*2160
                    for row in trial["gpu"]), "incomplete UHD text comparison")
    parts = list(mixed["cases"].values())
    require(set(mixed["verified_profiles"]) == profiles and len(parts)==7 and
            all(sum(t["total"][k] for t in parts) == v for k,v in mixed["per_image"].items()) and
            all(sum(t["text"].values())==t["total"]["text_events"] and
                len(t["timeline"])==t["total"]["sweeps"] for t in parts) and
            all(not any(t["differing"]) for t in hardware["cases"].values()) and
            hardware["frames"]==sum(t["frames"] for t in hardware["cases"].values()) and
            hardware["pixels_checked"]==len(hardware["cases"])*3840*2160, "mixed render evidence")
    require(all(t["back"] == [3840,2160] and sum(r["pixels"] for r in t["regions"].values())
                == plate["tested"] for t in plate["paths"].values()) and
            plate["paths"]["scaled"]["changed"] > 0 and not plate["paths"]["aligned"]["changed"],
            "missing resolution plate evidence")
    repeat = cycles["per_image"]
    trials = presenter["tests"]
    require(profiles == set(cycles["verified_profiles"]) and
            all(repeat[k] == trials["cycle"][k] for k in ("frames","resets")) and
            repeat["events"]["clear"] == repeat["events"]["release"] and
            sum(t["frames"] for t in trials.values()) == presenter["frames"] and
            all(not any(trials[k]["differing"]) for k in ("tiles_direct","tiles_aligned",
                "mask_direct","mask_aligned","fixture_align-2x","gdi_align-2x","reload_normal")),
            "incomplete presenter or reset runs")
    rows = list(reloads["cases"].values())
    totals = reloads["per_image"]
    require(profiles == set(reloads["verified_profiles"]) and
            len(rows) == 3 and sum(len(t["timeline"]) for t in rows) == totals["sweeps"] and
            sum(s["bytes"] for t in rows for s in t["slots"].values()) == totals["slot_bytes"] and
            all(sum(t[k] for t in rows) == totals[k] for k in ("presents","records","checked_bytes")),
            "incomplete slot texture comparisons")
    graph_frames = [row for case in graphs["cases"].values() for row in case["frames"]]
    colors = list(graphs["colors"].values())
    require(profiles == set(graphs["verified_profiles"]) and
            len(graph_frames)+1+sum(r["frames"] for r in colors) == graphs["per_image"]["frames"] and
            sum(r["records"] for r in graph_frames+colors+[graphs["ramp"]]) == graphs["per_image"]["records"] and
            sum(c["bytes"] for c in graphs["cases"].values())+graphs["ramp"]["bytes"] == graphs["per_image"]["bytes"] and
            graphs["alpha"]["pairs"] == 65536 and len(graphs["gpu"]["timeline"])*2 == graphs["gpu"]["frames"],
            "incomplete Graph/alpha measurements")
    require(profiles == set(masks["verified_profiles"]) and
            all(sum(row[k] for row in masks["cases"].values()) == count
                for k, count in masks["per_image"].items()) and
            len(masks["gpu"]["timeline"]) * len(masks["gpu"]["paths"]) == masks["gpu"]["frames"] and
            all(row["direct_exact"] == row["aligned_exact"] == 3840*2160
                for row in masks["gpu"]["timeline"]), "incomplete mask comparisons")
    require(set(names_report["verified_profiles"]) == profiles and
            all(sum(row[k] for row in names_report["cases"].values())==value
                for k,value in names_report["per_image"].items()), "incomplete name tables")
    routes = threads["static"]["samples"]
    thread_counts = threads["static"]["totals"]
    require(set(routes)==profiles and
            all(r["summary"]["sites"]==samples[k]["syscall_sites"]["ThreadStart"] and
                r["functions"]==samples[k]["functions"] and
                r["instructions"]==samples[k]["instructions"] for k,r in routes.items()) and
            all(sum(r["summary"][part][key] for r in routes.values())==thread_counts[part+"_"+key]
                for part in ("direct","with_threads") for key in ("functions","instructions")) and
            thread_counts["sites"]==sum(r["summary"]["sites"] for r in routes.values()) and
            thread_counts["entries"]==sum(r["summary"]["status"]["entry"] for r in routes.values()) and
            thread_counts["other"]==sum(len(r["other"]) for r in routes.values()),
            "incomplete thread graph")
    matched = pairs["totals"]
    compared = pairs["samples"]
    require(set(pairs["verified_profiles"])==profiles and
            set(compared)=={name for name,row in routes.items() if row["other"]} and
            all(sample["pair"]["before"]==routes[name]["summary"]["with_threads"] and
                sample["pair"]["after"]==sample["summary"]["with_threads"] and
                sample["summary"]["status"]=={"entry":routes[name]["summary"]["sites"]} and
                sample["evidence"]["markers"]["mapped"]=={"op":"init","delta":0}
                for name,sample in compared.items()) and
            sum(len(s["pair"]["fixes"]) for s in compared.values())==matched["fixed"]==thread_counts["other"] and
            matched["entries"]==thread_counts["sites"] and
            all(matched[key]==sum(compared.get(k,t)["summary"]["with_threads"][key]
                                  for k,t in routes.items()) for key in ("instructions","functions")) and
            matched["paired"]==sum(s["pair"]["instructions"] for s in compared.values()) and
            matched["controls"]==sum(s["pair"]["controls"][k] for s in compared.values()
                                     for k in ("call","jmp","jz")), "incomplete thread pairs")
    origins = provenance["totals"]
    sources = provenance["samples"]
    require(set(provenance["verified_profiles"])==set(sources)==profiles and
            sum(origins["reasons"].values())==origins["sites"]==thread_counts["sites"] and
            sum(len(v["groups"]) for v in sources.values())==origins["unreferenced_functions"] and
            sum(g["sites"] for v in sources.values() for g in v["groups"])==
            origins["reasons"]["unreferenced_function"] and
            sum(len(v["cuts"]) for v in sources.values())==origins["reasons"]["inside_reached_function"] and
            sum(len(v["shared"]) for v in sources.values())==origins["shared"] and
            all(sum(e["sites"] for e in v["routes"])==v["summary"]["reasons"]["reachable"]+
                sum(len(row["sources"])-1 for row in v["shared"]) for v in sources.values()),
            "incomplete thread routes")
    rot = rotations["cases"]
    require(set(rotations["verified_profiles"])==profiles==set(angles["verified_profiles"]) and
            set(rot)=={"14","17"} and angles["angles"]["entries"]==65536 and
            not angles["x86"]["replayed"]["different"] and
            all(q["frames"]==len(rotations["timeline"]) and
                q["system"]["actual"]==q["system"]["expected"] and
                q["thumbnails"]["writes"]==len(preview_gpu["series"]) for q in rot.values()) and
            rot_gpu["frames"]==2*len(rotations["timeline"]) and
            rot_gpu["captures"]["5"]==rot_gpu["captures"]["10"] and
            all(q["corrected_differences"]==0 for q in preview_gpu["series"]),
            "incomplete rotation or thumbnail results")
    rotation_summary = dict(frames=rot_gpu["frames"],pixels=rot_gpu["pixels"],
                            records=sum(q["records"] for q in rot.values()),
                            slot_bytes=sum(q["slot_bytes"] for q in rot.values()),
                            angles=angles["angles"]["entries"],preview_pixels=preview_gpu["compared_pixels"],
                            preview_changes=preview_gpu["differences"])
    pool_samples = list(pools["cases"].values())
    pool_files = [file for test in pool_samples for file in test["slots"]]
    require(set(pools["verified_profiles"]) == profiles and
            pools["per_image"] == dict(steps=sum(t["steps"] for t in pool_samples),
                                       sweeps=sum(t["frames"] for t in pool_samples),
                                       files=len(pool_files), bytes=sum(f["bytes"] for f in pool_files)),
            "incomplete pool traces")
    runs, gpu = sessions["cases"],session_gpu["cases"]
    summary, totals = sessions["per_image"],session_gpu["total"]
    require(set(sessions["verified_profiles"])==profiles and runs.keys()==gpu.keys() and
            summary["boots"]==len(runs) and
            all(summary[k]==sum(row[k] for row in runs.values()) for k in summary if k!="boots") and
            all(totals[k]==sum(row[k] for row in gpu.values()) for k in totals if k not in ("pixels","captures")) and
            all(row[k]==gpu[name][k] for name,row in runs.items() for k in ("bytes","steps","frames","sweeps")) and
            totals["captures"]==sum(len(row["pixels"]) for row in gpu.values()) and
            totals["pixels"]==totals["captures"]*3840*2160, "incomplete window sessions")
    screen = player["tests"]["slider"]
    require(set(slider["verified_profiles"]) == profiles and
            sum(t["records"] for t in slider["timeline"]) == slider["records"] and
            len(slider["timeline"]) == slider["steps"] == screen["steps"] and
            sum(t["presents"] for t in slider["timeline"]) == slider["frames"] == screen["frames"] and
            screen["captures"]["9"] == screen["captures"]["18"] and
            all(sum(t[k] for t in player["tests"].values())==value for k,value in player["total"].items()),
            "incomplete player verification")
    require(profiles == set(idle["verified_profiles"]) and
            idle["checks"]["resumes"] == idle["per_image"]["loads"] and
            all(sum(row["counts"][k] for row in idle["cases"].values()) == total
                for k,total in idle["per_image"].items()), "incomplete idle probes")
    require(profiles == set(window["verified_profiles"]) and
            all(sum(row[k] for row in window["cases"]) == total
                for k, total in window["per_image"].items()), "incomplete window probes")
    movie = films["per_image"]
    observed = films["checks"]
    sites = observed["sites"]
    require(profiles == set(films["verified_profiles"]) and
            all(sum(c["counts"][k] for c in films["cases"].values()) == n for k,n in movie.items()) and
            movie["pixels"] == observed["pixels"] >= movie["uhd"]*3840*2160 and
            movie["presents"] == sites["0x00422260"] == sites["0x0042C4B0"] and
            movie["samples"] == sites["0x00421C90"] and movie["textures"] == sites["0x00421F50"] and
            movie["completed"] == sites["0x004222D7"] and movie["seeks"] == sites["0x004222B7"] and
            movie["loads"] == observed["resumed"], "incomplete movie probes")
    film_data = film_gpu["cases"]
    require(set(film_data) == set(films["cases"])-{"device"} and
            all(sum(len(c[k]) if k=="captures" else c[k] for c in film_data.values())==n
                for k,n in film_gpu["total"].items()) and
            all(c["frames"]==films["cases"][name]["counts"]["presents"]==len(c["back"]) and
                c["pixels"]==sum(w*h for j,(w,h) in enumerate(c["back"],1) if str(j) in c["captures"])
                for name,c in film_data.items()) and
            all(film_data["align"]["captures"][i]==v for i,v in film_data["native"]["captures"].items()),
            "incomplete movie GPU probes")
    clock = wmv["native"]["per_image"]
    require(profiles == set(wmv["verified_profiles"]) == set(uhd["verified_profiles"]) and
            wmv["types"]["checked"] == 48 and wmv["wmv"] == wmv_gpu["wmv"] and
            len(wmv["centers"]) == len(wmv["wmv"]["starts"]) == 12 and
            all(len(c)==20 for c in wmv["centers"]) and
            clock["samples"] == sum(row["samples"] for row in wmv["decoded"].values()) and
            clock["overwritten"] == clock["samples"] - sum(row["uploads"] for row in wmv["decoded"].values()) and
            clock["presents"] == wmv_gpu["total"]["frames"] == sum(
                len(r["captures"]) for r in wmv_gpu["cases"].values()) and
            uhd["source"] == videos["uhd"]["source"] and
            uhd["native"]["pixels"] == uhd["native"]["samples"]*3840*2160 and
            uhd["native"]["presents"] == videos["uhd"]["native"]["frames"] and
            videos["uhd"]["native"]["captures"] == videos["uhd"]["align"]["captures"],
            "incomplete WMV tests")
    for v in videos.values():
        w,h=v["source"]["size"]
        require(v["source"]["bytes"] == w*h*3*len(v["source"]["starts"]) > (64<<20) and
                v["native"]["cache"] == 3*w*h*3 and v["native"]["video"]["seeks"]==1 and
                v["native"]["pixels"] == w*h*len(v["native"]["captures"]),
                "incomplete streaming movie test")
    mixer = voices["per_image"]
    events = voices["native"]["events"]
    require(profiles == set(voices["verified_profiles"]) and
            all(sum(row[k] for row in voices["cases"].values()) == total for k, total in mixer.items()) and
            mixer["filled"] == 176400*mixer["transfers"] == 176400*events["unlock"] and
            events["worker"] == events["close"] == events["join"] and
            max(row["peak"] for row in voices["cases"].values()) == 4, "incomplete voice probes")
    sound = signals["per_image"]
    native = signals["native"]
    require(profiles == set(signals["verified_profiles"]) and
            all(sum(row[k] for row in signals["cases"]) == total for k, total in sound.items()) and
            all(len(row["pcm_sha256"]) == 64 and row["nonzero"] > 0 for row in signals["cases"]) and
            sound["filled"] == sound["decoded"] + sound["padded"] == 176400*sound["unlocks"] and
            native["window_values"] == sum(map(int, native["blocks"]))//2 == 8160 and
            sum(native["blocks"].values()) == native["native_calls_rva"][str(0x13BF0)] and
            all(n > 0 for n in native["native_calls_rva"].values()), "incomplete PCM probes")
    require(profiles == set(streams["verified_profiles"]) and
            all(sum(row[k] for row in streams["cases"]) == total
                for k, total in streams["per_image"].items()) and
            all(n > 0 for n in streams["native_calls_rva"].values()), "incomplete stream probes")
    require(profiles == set(slots["verified_profiles"]) == set(render["verified_profiles"]),
            "incomplete slot or renderer verification")
    cases = list(cells["cases"].values())
    detail = cells["per_image"]
    access = cells["accesses"]
    require(profiles == set(cells["verified_profiles"]) == set(access) and
            detail["boots"] == len(cases) and detail["files"] == sum(len(c["files"]) for c in cases) and
            detail["integer_reads"] == 7*len(cases) and detail["copied_bytes"] == 56*detail["copies"] and
            all(detail[k] == sum(c[k] for c in cases) for k in ("steps","frames","copies","bytes")) and
            all(row["count"] == settings["files"][key]["system_globals"] and
                row["referenced"] <= row["count"] and not row["outside_globals"] for key,row in access.items()),
            "incomplete system cell verification")
    direct = {k:sum(a["totals"][k] for a in access.values()) for k in ("global","gtable","setglobal","setgtable")}
    direct.update({k:sum(a[k] for a in access.values()) for k in ("count","referenced")})
    require(profiles == set(settings["verified_profiles"]) and
            len(settings["tests"]) == settings["boot_tests"] and
            len(settings["files"]) == settings["files_per_image"] and
            sum(row["bytes"] for row in settings["files"].values()) == settings["bytes_per_image"],
            "incomplete system settings verification")
    require(len(slots["tests"]) == slots["checks"]["files"] and
            sum(s["bytes"] for s in slots["tests"].values()) == slots["bytes_per_image"],
            "inconsistent slot totals")
    names = {s["name"] for s in read_json("syscalls")}
    known = {n for n, steps in verified["syscall_steps"].items() if steps > 0}
    require(known <= names and known == set(read_json("semantics")["syscalls"]), "unverified semantics")
    require(verified["registrations_per_image"] == len(names), "registration count")
    require({o["name"] for o in read_json("opcodes")} == set(verified["opcode_steps"]), "opcode coverage")
    sites, by_game = Counter(), {}
    for key, sample in samples.items():
        local = Counter(sample["syscall_sites"])
        require(set(local) <= names and sum(local.values()) == sample["opcodes"]["sys"], "site count")
        sites.update(local)
        by_game[key] = counts(sum(local[k] for k in known), sum(local.values()))
    families = []
    processed = set()
    for label, prefix in FAMILIES:
        group = {n for n in names if n.startswith(prefix)}
        require(group and not group.intersection(processed), "ambiguous group")
        processed.update(group)
        families.append(dict(name=label, api=counts(len(group & known), len(group)),
                             sites=counts(sum(sites[n] for n in group & known), sum(sites[n] for n in group)),
                             covered=sorted(group & known), pending=sorted(group - known)))
    require(processed == names, "unassigned API")
    scope = read_json("scope")
    require(sum(row["weight"] for row in scope) == 100 and
            all(0 <= row["assessment"] <= 100 and row["weight"] > 0 for row in scope), "scope weights")
    estimate = (sum(row["weight"] * row["assessment"] for row in scope) + 50) // 100
    return dict(estimated_completion=estimate, scope=scope, opcodes=len(verified["opcode_steps"]),
                registered=len(names), api=counts(len(known), len(names)),
                sites=counts(sum(sites[n] for n in known), sum(sites.values())),
                name_tables=names_report["per_image"],name_cases=len(names_report["cases"]),
                pools=pools["per_image"],pool_cases=len(pool_samples),
                threads=thread_counts,thread_checks=threads["synthetic"]["per_image"],thread_pairs=matched,
                rotation=rotation_summary,thread_routes=origins,thread_boot=provenance["native"],
                functions=len(read_json("functions")), layouts=len(read_json("structures")),
                profiles=by_game, steps=verified["steps_per_image"] * len(profiles),
                slot_files=len(slots["tests"]), slot_bytes=slots["bytes_per_image"],
                settings_files=settings["files_per_image"], settings_bytes=settings["bytes_per_image"],
                settings_starts=settings["boot_tests"],system_cells=detail,system_sites=direct,
                live=player["total"], live_clock=player["clock"]["frames"],
                sessions=summary,session_gpu=totals,
                slider_records=slider["records"], slider_pixels=screen["compared"],
                idle_cases=len(idle["cases"]), idle_checks=idle["per_image"],
                window_cases=len(window["cases"]), window_checks=window["per_image"],
                font_families=len(fonts["families"]), font_checks=fonts["per_image"],
                catalog_checks=catalog_checks, page_checks=page_checks,
                texture_checks=textures["gdi"]["per_image"], texture_clips=len(textures["gdi"]["clip_cases"]),
                text_readbacks=sum(len(textures[t]["gpu"])*5 for t in ("fixture","gdi")),
                films=movie,film_gpu=film_gpu["total"],
                wmv_types=wmv["types"]["count"],wmv_clock=clock,wmv_uhd=uhd["native"],
                wmv_pixels=videos["uhd"]["native"]["pixels"]+videos["uhd"]["align"]["pixels"],
                voice_cases=len(voices["cases"]), voice_checks=mixer,
                signal_cases=len(signals["cases"]), signal_checks=sound, transforms=sum(native["blocks"].values()),
                stream_cases=len(streams["cases"]), stream_checks=streams["per_image"],
                stream_scripts=len(streams["scripts"]), stream_calls=sum(streams["native_calls_rva"].values()),
                mixed_checks=mixed["per_image"], mixed_frames=hardware["frames"],
                plate_pixels=plate["tested"], plate_delta={k:t["changed"] for k,t in plate["paths"].items()},
                cycle_checks=repeat, measured_frames=presenter["frames"],
                uhd_frames=presenter["uhd_backs"], bmp_frames=len(presenter["screenshots"]),
                reload_checks=reloads["per_image"],
                graph_checks=graphs["per_image"], graph_readbacks=graphs["gpu"]["frames"],
                alpha_pairs=graphs["alpha"]["pairs"],
                mask_checks=masks["per_image"], mask_readbacks=masks["gpu"]["frames"],
                render_records=render["records_per_image"] * len(profiles),
                families=families, pending_sites=dict(sorted(((n, sites[n]) for n in names - known),
                                                             key=lambda item: (-item[1], item[0]))))


def ratio(c):
    return f"{c['done']:,}/{c['total']:,}（{c['percent']:.1f}%）" if c["total"] else "无调用点"


def markdown(r):
    pct = r["estimated_completion"]
    rows = [
        "# 原版 FVP HD 引擎还原进度", "",
        "[研究首页](README.md) · [可执行模型](engine.md) · [实验记录](verification.md) · [机器可读进度](db/progress.json)",
        "", f"以脱离原 EXE、独立执行七作且能正确显示、输入和存读档为目标，**估计完成约 {pct}%，剩余约 {100-pct}%**。",
        "下表按模块列出已验证的范围和主要缺口。权重及阶段判断由研究者给出，调整依据在[范围表](db/scope.json)。总估计取加权平均并四舍五入。没有把 EXE 字节数或函数总数作为分母。",
        "", "## 工程估计", "", "| 模块 | 权重 | 模块估计 | 已做到 | 仍需完成 |",
        "| --- | ---: | ---: | --- | --- |",
        *(f"| {s['name']} | {s['weight']}% | {s['assessment']}% | {s['done']} | {s['todo']} |" for s in r["scope"]),
        "", "## 可复核的覆盖率", "",
        f"- 七个构建均核对了 {r['opcodes']} 条 VM 指令及 {r['registered']} 个原生注册名。共逐步对照 {r['steps']:,} 步。",
        f"- 已有行为测试的调用名为 **{ratio(r['api'])}**。包含 4 个共享空实现的名称。",
        f"- 这些名称对应七作脚本中的 **{ratio(r['sites'])}** 个静态调用点。循环、分支和参数会改变实际执行情况。",
        f"- [对应脚本核对](threads.md#对应脚本中的三个位置)逐条匹配 {r['thread_pairs']['paired']:,} 条指令和 {r['thread_pairs']['controls']:,} 处普通控制流。显式使用参考脚本后，{r['thread_pairs']['entries']} 处线程目标都指向函数头，静态可达 {r['thread_pairs']['functions']:,} 个函数。保留原始样本统计如下。",
        f"- [线程入口](threads.md)七作合计 {r['threads']['sites']} 处，{r['threads']['entries']} 处指向已确认函数。纳入这些入口后，主入口可沿静态路径找到的函数增加 {r['threads']['with_threads_functions']-r['threads']['direct_functions']} 个。每作另用自制脚本验证 {r['thread_checks']['starts']} 次实际启动。",
        f"- [启动调用的来源](routes.md)能从主入口追到 {r['thread_routes']['reasons']['reachable']} 处，其中 {r['thread_routes']['shared']} 处可由多个线程执行。另有 {r['thread_routes']['unreferenced_functions']} 个未找到入口引用的函数和一处被跳过的调用。每个 EXE 实测 {r['thread_boot']['boots']} 次初始化，共建立 {r['thread_boot']['initializations']} 个线程槽。",
        f"- [旋转与读档](rotation.md)每作核对 {r['rotation']['angles']:,} 个角度、{r['rotation']['frames']} 轮、{r['rotation']['records']:,} 条绘制记录和 {r['rotation']['slot_bytes']:,} 字节存档。两种构建各核对 {r['rotation']['pixels']:,} 个位图像素。缩略图 {r['rotation']['preview_pixels']:,} 个像素中，修正前有 {r['rotation']['preview_changes']:,} 个不同，修正后全部一致。",
        f"- [引用与栈](pools.md)每作 {r['pool_cases']} 组，逐项比较 {r['pools']['steps']:,} 步和 {r['pools']['sweeps']} 轮结束时的对象池与完整栈字，另比对 {r['pools']['files']} 份存档共 {r['pools']['bytes']:,} 字节。与指令测试有重叠。",
        f"- [追加名称表](declarations.md)每作 {r['name_cases']} 组，读取 {r['name_tables']['declared']} 条，核对 {r['name_tables']['steps']} 步脚本。已查明存储和查重顺序，记录的具体用途待查。",
        f"- 已索引 {r['functions']} 个 EXE 函数入口和 {r['layouts']} 份结构布局。未确认字段留空。",
        f"- 每作用 [{r['font_families']} 种 GDI 字体](text.md#系统字体与纹理上传)比较 {r['font_checks']['glyphs']} 组字形与 {r['font_checks']['scripts']} 段原创输入，逐点检查 {r['font_checks']['surface_pixels']:,} 个文本框像素。",
        f"- 每作另核对 [{r['catalog_checks']['callbacks']} 条字体回调](text.md#字体列表与重绘)、{r['catalog_checks']['selections']} 次字体选择和 {r['catalog_checks']['pixels']:,} 个文字像素。两套输入共 {r['catalog_checks']['steps']} 步。",
        f"- 在原版运行库中逐项比较 [{r['page_checks']['pages']} 种代码页输入](text.md#代码页与双字节字符)的 {r['page_checks']['flags']:,} 个前导标志。每作再通过脚本验证 {r['page_checks']['checks']} 次判定。",
        f"- 两组八帧文字实验各核对 {r['texture_checks']['snapshots']} 个快照和 {r['texture_clips']} 组裁剪。另由研究程序在 x86、x64 分别回读 [{r['text_readbacks']} 帧 D3D9 输出](text.md#旧坐标与高清输出)。",
        f"- [窗口启动与读档](sessions.md)每作重放 {r['sessions']['boots']} 次启动、{r['sessions']['steps']} 轮消息和 {r['sessions']['frames']} 次呈现，逐字节核对 {r['sessions']['files']} 份系统文件。独立播放器每架构核对 {r['session_gpu']['captures']} 张 4K 截图的 {r['session_gpu']['pixels']:,} 个像素。",
        f"- [可交互窗口](player.md)的脚本在七个 EXE 各核对 {r['slider_records']:,} 条记录。双架构各在隐藏 Win32 窗口投递 {r['live']['messages']} 条消息、呈现 {r['live']['frames']} 帧，另测 {r['live_clock']} 帧实时时钟。四个分隔位置比对 {r['slider_pixels']:,} 个像素。",
        f"- [读档与消息循环](idle.md)每作 {r['idle_cases']} 组、{r['idle_checks']['steps']} 轮，在同一调用栈内验证 {r['idle_checks']['writes']} 次写入、{r['idle_checks']['loads']} 次恢复和 {r['idle_checks']['presents']} 次画面提交。",
        f"- [影片与窗口](films.md)每个原版 EXE 对照 {r['films']['steps']} 轮、{r['films']['samples']} 次上传，含 {r['films']['uhd']} 次 4K 输入。独立播放器每种架构回读 {r['film_gpu']['captures']} 张图，逐行检查 {r['film_gpu']['pixels']:,} 个像素。",
        f"- [WMV 流式解码](wmv.md)每作检查 {r['wmv_types']} 组格式，以定时回调送入 {r['wmv_clock']['samples']} 张样本。另核对 {r['wmv_uhd']['samples']} 次完整 4K 上传。两种架构的独立播放器各检查 {r['wmv_pixels']:,} 个 4K 后缓冲像素。",
        f"- [多路声音](voices.md)每作 {r['voice_cases']} 段原创脚本、{r['voice_checks']['sweeps']} 轮、{r['voice_checks']['wakes']} 次唤醒，逐路核对 {r['voice_checks']['transfers']} 次写入的 {r['voice_checks']['filled']:,} 字节。四个工作线程按指定次序执行。",
        f"- 每作另跑 [{r['signal_cases']} 组非静音解码实验](signals.md)，逐字节核对 {r['signal_checks']['filled']:,} 字节，其中 {r['signal_checks']['nonzero']:,} 个非零样本。八种块长合计 {r['transforms']:,} 次逆变换。",
        f"- 每作另跑 [{r['stream_cases']} 组 Ogg 流式实验](streams.md)和 {r['stream_scripts']} 段脚本。游标实验逐段核对 {r['stream_checks']['filled']:,} 字节，连同脚本记录 {r['stream_calls']:,} 次相关函数调用。仅使用合成静音。",
        f"- 每作另跑 [{r['window_cases']} 组窗口实验](window.md)，共 {r['window_checks']['steps']} 轮消息循环，{r['window_checks']['sweeps']} 次脚本轮询、{r['window_checks']['presents']} 次呈现和 {r['window_checks']['resets']} 次设备重置尝试。与渲染器单项记录分开统计。",
        f"- 每作比对 [{r['slot_files']} 份原创存档](save.md)的全部 {r['slot_bytes']:,} 字节，另用替换变量检查原版读回。七作合计核过 [{r['render_records']:,} 条渲染记录](renderer.md)。",
        f"- 每作对照[图像和文字的更新顺序](mixed.md) {r['mixed_checks']['sweeps']} 轮，检查 {r['mixed_checks']['text_events']} 次文字操作和 {r['mixed_checks']['text_checked']:,} 字节的文字表面。另在两种架构各回读 {r['mixed_frames']} 帧 4K 图像。",
        f"- [单像素实验](plate.md)每条路径各检查 {r['plate_pixels']:,} 个位置。先画 1080p 再放大有 {r['plate_delta']['scaled']:,} 处不同，双倍绘制并校正采样后有 {r['plate_delta']['aligned']} 处不同。",
        f"- 每作在 [连续换图实验](presenter.md#连续换图与设备重置) 对照 {r['cycle_checks']['frames']:,} 帧、{r['cycle_checks']['resets']} 次重置和 {r['cycle_checks']['records']:,} 条记录，共 {r['cycle_checks']['bytes']:,} 字节的图块。",
        f"- [独立渲染器](presenter.md)在 x86、x64 各回读 {r['measured_frames']:,} 帧，含 {r['uhd_frames']} 帧 4K 后缓冲和上述连续换图的显卡重放。另各导出 {r['bmp_frames']} 张完整位图核对像素。",
        f"- 每作另测 [读档时的纹理](save.md#读档时的纹理) {r['reload_checks']['sweeps']} 轮、{r['reload_checks']['presents']} 次呈现和 {r['reload_checks']['records']:,} 条记录。核对 {r['reload_checks']['checked_bytes']:,} 字节的测试表面及 {r['reload_checks']['slot_bytes']:,} 字节的存档。",
        f"- 每作另测 [图像加载到绘制](graphics.md) {r['graph_checks']['frames']} 帧、{r['graph_checks']['records']:,} 条记录、{r['graph_checks']['bytes']:,} 字节纹理。每种架构另回读 {r['graph_readbacks']} 帧叠图和 {r['alpha_pairs']:,} 种透明度组合。",
        f"- 每作另测 [遮罩转场与缩略图](masks.md) {r['mask_checks']['frames']} 帧、{r['mask_checks']['records']:,} 条记录，核对 {r['mask_checks']['pixels']:,} 个透明度值和 {r['mask_checks']['bytes']:,} 字节的含填充表面。研究程序每种架构另回读 {r['mask_readbacks']} 帧。",
        f"- [系统变量](cells.md)七作合计直接引用 {r['system_sites']['referenced']:,} / {r['system_sites']['count']:,} 个，读 {r['system_sites']['global']:,} 处，写 {r['system_sites']['setglobal']:,} 处。每作另核对 {r['system_cells']['boots']} 次启动和 {r['system_cells']['copies']} 次内存复制，观察字符串与表编号在重启和读档后的取值。",
        f"- 每作另验证 {r['settings_starts']} 次启动和 [{r['settings_files']} 份系统文件](settings.md)，逐字节比较 {r['settings_bytes']:,} 字节。单独核对文件里的窗口选项和初始化后的实际值。",
        "", "有测试表示用原创夹具对照过特定行为。一个调用可以只覆盖部分参数或只还原到系统边界。例如 GraphLoad 的文件接口和图像槽可以分开验证。各模块仍需连起来运行。",
        "", "| 分类 | 行为覆盖 | 静态调用点 | 待还原的注册名 |", "| --- | ---: | ---: | --- |",
        *(f"| {g['name']} | {ratio(g['api'])} | {ratio(g['sites'])} | " +
          ("、".join(f"`{n}`" for n in g["pending"]) or "本组名称均有样例") + " |" for g in r["families"]),
        "", "## 按样本统计", "", "| 样本 | 已涉及的静态调用点 | 其余位置 |", "| --- | ---: | ---: |",
        *(f"| {k} | {ratio(v)} | {v['remaining']:,} |" for k, v in r["profiles"].items()),
        "", "## 下一步验证", "",
        "、".join(f"`{k}`（{v:,} 处）" for k, v in list(r["pending_sites"].items())[:10])
        or "全部注册名均有样例。下一步验证交互输入与显示联动、长段落、缺字回退、过场中断和失焦恢复。",
        "", "更新时先复核七个构建，再运行 `python tools/progress.py --write`。省略 `--write` 可检查进度表是否与数据库一致。", ""]
    return "\n".join(rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    data = report()
    for path, content in [(DB / "progress.json", json_text(data)), (ROOT / "progress.md", markdown(data))]:
        if args.write:
            path.write_text(content, encoding="utf-8", newline="\n")
        else:
            require(path.read_text(encoding="utf-8") == content, path.name + " is stale")
    print(f"Estimate ~{data['estimated_completion']}% | API {ratio(data['api'])} | sites {ratio(data['sites'])}")
