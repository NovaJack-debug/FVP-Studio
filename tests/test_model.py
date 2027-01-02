"""Offline regression suite. No commercial software or optional packages needed."""
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory
import unittest
import zlib

from fixtures import (ROOT, Fixture, demo, header, read_json, numeric, control, NAMES,
                      CARDS, card, sample, compressed, archive, stripes, MOUNTS, resource_layer, asset_pack)
from support import DEFAULT_MODEL, SCREENS, LIMITS, cases, digest, options, run, screen_args, summary, trace
from glyphs import glyph_cases, predictions
from hcb import analyse, bind
from generate import generate, generate_layout
from read import lift, pseudocode, query
import render_cases as rc
import matrix_cases as mx
from hardware_report import validate as validate_hardware
from device_cases import CASES as DEVICE_CASES, device_results, device_summary
import progress
import slot_cases
import settings_cases
import cell_cases as cells
import system_access
import window_cases
import session_cases as sessions
import film_cases as films
import movie_types
import timed_movies
import idle_cases
import declaration_cases as names
import pool_cases as pools
import thread_cases as routes
import pair_cases as pairs
import stream_cases
import signal_cases
import voice_cases
import fixtures
import font_cases
import catalog_cases
import codepage_cases
import text_stage
import mask_cases as mc
import graph_cases as gcases
import reload_cases as reloads
import cycle_cases as cycles
import mixed_cases as mixed
import plate_cases as plate
import slider_cases as slider

MODEL = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else DEFAULT_MODEL


class OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.traces = {name: trace(MODEL, data, screens, **options(name))
                      for name, data, screens in cases()}

    def test_generated_tables(self):
        self.assertEqual((ROOT / "engine/generated.hpp").read_text(encoding="utf-8"), generate())
        self.assertEqual((ROOT / "engine/layout.hpp").read_text(encoding="utf-8"), generate_layout())
        reg = read_json("syscalls")
        self.assertEqual(len(reg), 149)
        self.assertEqual(len({r["handler_rva"] for r in reg}), 146)
        self.assertEqual([r["name"] for r in reg if r["script_id"] is None], ["BREAKPOINT"])
        self.assertEqual([x["name"] for x in read_json("opcodes")], NAMES)
        self.assertEqual([p["id"] for p in read_json("profiles")],
                         read_json("verification")["verified_profiles"])

    def test_report_tracks_verification(self):
        data = progress.report()
        self.assertEqual(data, read_json("progress"))
        self.assertEqual(progress.markdown(data), (ROOT / "progress.md").read_text(encoding="utf-8"))
        self.assertEqual(sum(g["api"]["total"] for g in data["families"]), 149)
        self.assertEqual(data["sites"]["total"], 41850)
        self.assertEqual(sum(data["pending_sites"].values()), data["sites"]["remaining"])

    def rows(self, name, native):
        return [row for row in self.traces[name] if row.get("native") == native]

    def test_save_layout(self):
        fields = read_json("save_layout")
        self.assertEqual(len(fields), 32)
        self.assertEqual(fields[-1]["key"], "end")
        self.assertEqual(fields[-1]["sample_offset"], 487781)
        for a, b in zip(fields, fields[1:]):
            self.assertEqual(a["sample_offset"] + a["sample_length"], b["sample_offset"])
        lengths = {s["key"]: s["sample_length"] for s in fields}
        self.assertEqual(lengths["threads"], 32 * 2845)
        self.assertEqual(lengths["primitives"], 4096 * 52)
        self.assertEqual(lengths["thumbnail"], 20 * 15 * 4)

    def test_save_catalog(self):
        rows = self.rows("save_catalog", "SaveData")
        self.assertEqual([r["result"][1] for r in rows[5:11]], [2004, 2, 29, 0, 16, 37])
        self.assertEqual(rows[11]["effect"][17:21], [4095, 23, 15, 220602122])
        frames = [r["save"] for r in self.traces["save_catalog"] if "save" in r]
        self.assertEqual(frames[0][15:17], [1406, 98871502])
        self.assertEqual(frames[1][5:9], [1, 1000, 1, 1000])  # copied to slot 999
        self.assertEqual(frames[-1][5:9], [0, 0, 0, 0])  # self-copy and missing source
        self.assertEqual(self.traces["save_catalog"][-2]["globals"], [[1,0]] * 4)
        self.assertTrue(all(not r["yield"] for r in self.rows("save_limits", "Load")))
        self.assertTrue(all(r["effect"][:4] == [0]*4 for r in self.rows("save_limits", "Load")))

    def test_save_pending_and_replacement(self):
        frames = [r["save"] for r in self.traces["save_pending"] if "save" in r]
        self.assertEqual(frames[0][:5], [0,0,1,0,8])
        self.assertEqual(frames[2][5:9], [3, 1010, 2, 10])
        self.assertEqual(frames[2][17:21], [123,96,72,4250224192])
        self.assertEqual(frames[3][5:9], [2, 10, 2, 10])
        switched = [r["save"] for r in self.traces["save_switch"] if "save" in r]
        self.assertEqual(switched[2][9:15], [1, 65, 5, 1592, 0, 0])
        self.assertEqual(switched[-1][17:20], [3,200,150])
        self.assertEqual(switched[-1][-3:], [3,1,0])
        self.assertEqual(self.rows("save_switch", "SaveData")[-1]["globals"][:2], [[1,0],[1,0]])

    def test_saved_thread_and_pools(self):
        rows = self.traces["save_resume"]
        frames = [r for r in rows if "save" in r]
        self.assertEqual([r["save"][-1] for r in frames], [0,1,0,0,0,0])
        self.assertEqual(frames[0]["threads"], frames[1]["threads"])
        self.assertEqual(frames[1]["threads"], frames[2]["threads"])
        self.assertFalse(any("op" in r and r["frame"] == 3 for r in rows))
        load = self.rows("save_resume", "Load")[0]
        resumed = self.rows("save_resume", "TimerGet")[0]
        self.assertEqual(load["globals"][0], [2,222])
        self.assertEqual(resumed["globals"], [[2,111],[6,0],[1,0],[2,9],[2,42],[2,2]])
        self.assertEqual(resumed["result"], [2,10])
        self.assertEqual([r for r in rows if r.get("thread") == 1][-1]["globals"][0], [2,333])

    def test_saved_scene(self):
        layers = self.rows("save_scene", "PrimSetDraw")
        self.assertEqual([r["effect"][7:9] for r in layers], [[21,42],[34,68],[47,94],[121,242]])
        self.assertEqual([r["effect"][3] for r in layers], [255,222,189,0])
        self.assertEqual(layers[-1]["globals"][:3], [[1,0],[2,42],[1,0]])
        self.assertEqual(self.rows("save_scene", "V3DMotionTest")[0]["effect"][:3], [59,96,122])
        self.assertEqual(self.rows("save_scene", "ControlPulse")[0]["effect"], [0,1])
        colors = self.rows("save_scene", "ColorSet")
        self.assertEqual(colors[0]["effect"], colors[2]["effect"])
        self.assertNotEqual(colors[1]["effect"], colors[2]["effect"])

    def test_restored_assets(self):
        report = read_json("slots")["checks"]["reloads"]
        for key, requests in report.items():
            name, frame = key.split(":")
            summary, = [v for v in self.traces[name] if "save" in v and v["frame"] == int(frame)]
            self.assertEqual(summary["reloads"], requests)
        self.assertEqual([x[1] for x in report["save_images:2"]], [220,96,711])
        self.assertEqual([x[1] for x in report["save_words:2"]], [50,175])
        self.assertEqual([x[1] for x in report["save_media:2"]], [86,290])
        voices = self.rows("save_voices", "AudioState")
        self.assertEqual([v["result"][0] for v in voices], [1,0,0,1])
        self.assertEqual([voices[i]["effect"][18] for i in (0,3)], [600,600])
        self.assertEqual(self.rows("save_media", "MovieState")[0]["effect"][5:8], [2,2,1])
        self.assertEqual(self.rows("save_images", "PartsMotionTest")[0]["result"], [1,0])

    def test_restored_text(self):
        frames = [v for v in self.traces["save_words"] if "save" in v]
        self.assertEqual(frames[0]["text"]["slots"], frames[1]["text"]["slots"])
        self.assertEqual(frames[1]["text"]["uploads"], [[3,0,0,24,12],[3,0,0,160,76]])
        self.assertEqual(frames[1]["text"]["slots"][0][13:15], [335544320,2550136832])
        styled = [v for v in self.traces["save_styled"] if "save" in v]
        self.assertEqual([row[11] for row in styled[1]["text"]["slots"]], [2,1])
        self.assertNotEqual(styled[0]["text"]["slots"][0][1:3], styled[1]["text"]["slots"][0][1:3])
        typing = [v for v in self.traces["save_typing"] if "save" in v]
        self.assertEqual([v["text"]["slots"][0][4] for v in typing[:3]], [1,0,0])
        self.assertEqual(typing[0]["text"]["uploads"], [[2,0,0,13,16]])
        self.assertEqual(typing[1]["text"]["uploads"], [[2,0,0,160,96]])
        self.assertEqual(typing[-1]["threads"][0][:2], [8,9])

    def test_sound_alias_and_status(self):
        st = self.rows("audio_alias", "AudioState")
        self.assertEqual([r["result"][0] for r in st], [0,1,1,0,1,0,0,0])
        self.assertEqual(st[1]["effect"][19:], [1, -903, 160, 8000, 1, 16])
        self.assertEqual(st[4]["effect"][19:], [3, -949, 1764, 44100, 2, 16])
        self.assertEqual(st[2]["effect"][5], 1)  # SilentOn does not stop an active buffer
        self.assertEqual(st[-1]["effect"][2], 1)  # unknown format, request retained
        self.assertFalse(any("resource" in r for r in self.rows("audio_alias", "AudioLoad")))
        self.assertEqual(self.rows("audio_alias", "SoundPlay")[0]["effect"][0], 36)
        self.assertTrue(all(not r["effect"] for r in self.rows("sound_bounds", "SoundPlay")[:-1]))

    def test_sound_fade_and_level(self):
        levels = [r["effect"][20] for r in self.rows("sound_levels", "SoundVol")]
        self.assertEqual(len(levels), 606)
        self.assertEqual([levels[i] for i in [0,1,10,50,100]], [-10000,-6000,-3000,-903,0])
        self.assertEqual(levels[2*101+99:2*101+101], [-10000,-6000])
        fades = [r["effect"] for r in self.rows("sound_fades", "AudioState")]
        self.assertEqual([f[13] for f in fades], [1]*6+[2]*5+[1]*2+[0]*2)
        self.assertEqual(fades[10][19:21], [3,-10000])
        self.assertEqual(fades[13][17:20], [300000,300000,0])
        self.assertTrue(all("resource" not in r for r in self.rows("sound_skip", "ThreadNext")))
        self.assertEqual([r["effect"][7] for r in self.rows("sound_skip", "AudioPlay")], [1,0,1,0,0])
        self.assertEqual(self.rows("sound_groups", "SoundMasterVol")[0]["effect"][11], 10)

    def test_sound_invalid_wave(self):
        f = Fixture().label("main").emit("init", 0, 0).call("SoundLoad", 0, "bad")
        data = f.call("SoundPlay", 0, None, 0).emit("ret").finish()
        for raw, error in [(b"RIFF"+bytes(4)+b"WAVE", "RIFF extent"),
                           (b"RIFF\x0c\0\0\0WAVEfmt "+bytes([255])*4, "WAVE chunk extent")]:
            trace(MODEL, data, mounts=[("--loose", "bad", raw)], expected_error=error)

    def test_lip_references(self):
        rows = [r["effect"] for r in self.rows("lip_cycle", "LipSync") if r["index"] == 7]
        self.assertEqual([v[1][-1] for v in rows[:4]], [10,11,12,11])
        self.assertEqual([v[2][-1] for v in rows[:3]], [10,11,10])
        self.assertEqual([r[1] for r in rows[4:7]], [rows[4][1]]*3)  # paused
        self.assertEqual([v[1][5] for v in rows[9:13]], [4,0,0,2])
        pool = [r["effect"] for r in self.rows("lip_pool", "LipAnim")]
        self.assertEqual(pool[3], pool[4])
        self.assertEqual([v[0][0] for v in pool[5:10]], [3,2,3,3,4])

    def test_movie_status_and_loop(self):
        states = self.rows("movie_cycle", "MovieState")
        flags = [r["result"][0] for r in states]
        self.assertEqual(flags[::2], [0,0,0,1,1,1,0,1,1,1,0])
        self.assertEqual(flags[1::2], [1,0,0,0,0,1,0,0,0,0,1])
        self.assertEqual(states[-1]["effect"][5:11], [2,2,2,3,2,-10000])
        self.assertEqual(self.rows("movie_cycle", "Movie")[0]["effect"][10], -676)
        self.assertEqual([r["result"][0] for r in self.rows("movie_fail", "Movie")], [0,0,0,0,1,0,0])
        trace(MODEL, demo(), movies={"fixture": "4"}, expected_error="invalid movie event")

    def test_elapsed_is_inclusive_and_suspend_is_typed(self):
        rows = [r for r in self.rows("timers", "TimerGet") if r["index"] == 0][-54:]
        self.assertEqual(rows[0]["effect"], [1, 1, 1, 0])
        self.assertEqual(rows[18]["effect"], [0, 1, 1, 0])
        self.assertEqual(rows[18]["result"], [2, 0])
        self.assertEqual(rows[21]["result"], [2, 33])
        self.assertEqual([r["effect"] for r in self.rows("timers", "TimerSuspend")], [[1],[1],[0]])

    def test_coordinates_and_events(self):
        data = [r["effect"] for r in self.rows("input_frames", "InputGetCursIn")]
        self.assertEqual([row[6:9] for row in data[:4]],
                         [[1,1919,1079], [1,0,0], [0,-1,540], [0,960,540]])
        self.assertEqual(data[0][:6], [146,0,150,0,150,3])
        self.assertEqual(data[1][:6], [162,150,40,16,174,128])
        self.assertEqual(self.rows("event_ring", "InputGetEvent")[-1]["effect"][-2:], [16,16])
        self.assertEqual(self.traces["occupied_table"][-1]["globals"][2:],
                         [[2,25],[2,111],[2,0xffffff9d],[0,0],[0,0],[0,0]])
        self.assertEqual(self.traces["table_growth"][-1]["result"], [2,106])

    def test_input_producers(self):
        state = [r["result"][1] for r in self.rows("key_map", "InputGetState")]
        self.assertEqual(len(state), 256)
        self.assertEqual(sum(bool(k) for k in state), 22)
        self.assertEqual([state[i] for i in (16,17,13,27,9,112,123)], [1,2,132,72,1<<25,1<<13,1<<24])
        events = self.rows("input_messages", "InputGetEvent")
        self.assertEqual([r["result"][0] for r in events[10:74]], [6]*63+[0])
        self.assertEqual([r["result"][1] for r in self.rows("input_messages", "InputGetState")][:3],
                         [135,134,40])
        choices = self.rows("click_option", "InputSetClick")
        self.assertEqual([r["effect"][0] for r in choices[:6]], [0,1,1,1,1,0])
        self.assertEqual([r["effect"][0] for r in choices[-2:]], [1,0])

    def test_dialog_responses(self):
        for confirmed, suffix in enumerate(("no", "yes")):
            row, = self.rows("dialog_" + suffix, "ExitDialog")
            self.assertEqual(row["effect"], [1, confirmed] + [0]*7)
            self.assertEqual(row["yield"], confirmed)
        msg = self.rows("messages", "Debmess")
        self.assertEqual(msg[-1]["effect"], [13,6,5,1541,7,2803])
        self.assertEqual(self.rows("messages", "SysProjFolder")[2]["effect"], [3,590])

    def test_asset_lookup_and_cache(self):
        loads = self.rows("resources", "GraphLoad")
        self.assertEqual([row["resource"][0] for row in loads[:-1]], [0,1,1,1,1,0])
        self.assertEqual([row["resource"][4] for row in loads[:-1]], [0,1,2,2,2,2])
        self.assertEqual(loads[0]["effect"], loads[-2]["effect"])
        self.assertEqual(loads[1]["effect"][2:8], [262,34,-3,7,2,-1])
        self.assertEqual(loads[1]["resource"][3], 32 + 262*34*4)
        self.assertEqual(loads[-1]["effect"], [0])
        self.assertEqual(self.rows("resources", "PartsLoad")[0]["resource"][3], 32+10*4*3*4)
        self.assertEqual([r["resource"][0] for r in self.rows("alternate", "GraphLoad")], [2,2,2])
        changed = self.rows("switch_folder", "GraphLoad")
        self.assertEqual([r["effect"][2:4] for r in changed], [[3,4], [4,3]])
        self.assertEqual([r["resource"][4] for r in self.rows("index_cache", "GraphLoad")],
                         [*range(1,17), 16, 16, 16])
        with TemporaryDirectory(prefix="fvp-assets-") as tmp:
            script, package = Path(tmp) / "layers.hcb", Path(tmp) / "art.bin"
            script.write_bytes(resource_layer())
            package.write_bytes(asset_pack())
            row, = run(MODEL, ["scene", script, "1920x1080", "--bin", "art", package])
            draws = [c for c in row["calls"] if c[0] == "draw"]
            self.assertEqual(draws[0][1][:2], [496.5,206.5])
            self.assertEqual(draws[1][2][:2], [758.5,206.5])

    def test_compressed_cards(self):
        script = resource_layer()
        for raw in (stripes(262,34), card(3,7,0), card(256,133), stripes(551,177,0)):
            expected = trace(MODEL, script, cards={12:raw})
            for level, strategy in ((0,0), (9,zlib.Z_FIXED), (1,0), (6,0), (5,zlib.Z_HUFFMAN_ONLY)):
                with self.subTest(size=len(raw), level=level, strategy=strategy):
                    self.assertEqual(trace(MODEL, script, cards={12:compressed(raw,level,strategy)}), expected)

    def test_asset_guards(self):
        raw = compressed(stripes(16,8))
        damaged = raw[:-1] + bytes([raw[-1]^1])
        script = resource_layer()
        tests = ((damaged, "zlib checksum"), (raw[:8] + b"\xff"*4 + raw[12:], "header range"),
                 (raw[:4] + b"\xff"*4 + raw[8:], "pixel budget"), (raw[:44], "unsupported zlib"))
        for bad, message in tests:
            trace(MODEL, script, cards={12:bad}, expected_error=message)
        mount = [("--bin","art",archive({"absent":raw}))]
        trace(MODEL, script, mounts=mount, expected_error="member absent")
        trace(MODEL, script, mounts=mount*2, expected_error="duplicate resource")
        trace(MODEL, script, mounts=mount, cards={12:raw}, expected_error="cannot mix")
        trace(MODEL, script, mounts=[("--loose","art/apple",CARDS["parts_select"][1])],
              expected_error="wrong resource type")
        for data, message in [(bytes(8),"index limits"), (asset_pack()[:-1],"member range"),
                              (asset_pack()[:8]+b"\xff"*4+asset_pack()[12:],"member name")]:
            trace(MODEL, script, mounts=[("--bin","art",data)], expected_error=message)
        f = Fixture().label("main").emit("init",0,0)
        for i in range(17):
            f.call("GraphLoad", 1, f"pack{i}/item")
        trace(MODEL, f.emit("ret").finish(), mounts=MOUNTS["index_cache"], expected_error="cache full")

    def test_numeric_utilities(self):
        self.assertEqual([r["result"][1] for r in self.rows("conversion", "Rand")[:3]],
                         [41, 18467, 6334])
        self.assertTrue(all(r["globals"][0] == [1,0] for r in self.traces["conversion"]
                            if r["op"] == NAMES.index("setglobal")))

    def test_interpolation_quirks(self):
        rows = [r["effect"] for r in self.rows("motion_curves", "MotionAlphaTest")]
        self.assertEqual([r[2] for r in rows[15:20]], [220,91,349,243,243])
        self.assertEqual(rows[15][7], -412)
        self.assertEqual(rows[35][6:8], [2704,177])
        self.assertEqual(rows[35][-6:], [0]*6)
        eye = [r["effect"] for r in self.rows("camera_curves", "V3DMotionTest")]
        self.assertEqual(eye[0][:3], [337,-197,-197])
        self.assertEqual(eye[5][:3], [-304,471,1555])

    def test_graph_upload_and_transparent_hits(self):
        self.assertEqual("".join(str(r["result"][0]) for r in self.rows("hit_sprite", "PrimHit")),
                         "0011010100010100")
        rows = [r["effect"] for r in self.rows("rgb", "GraphLoad")]
        self.assertEqual(rows[0], rows[1])
        self.assertEqual(rows[3], rows[4])
        self.assertEqual(rows[2], [0])
        self.assertEqual(rows[3][1:8], [1,25,9,-5,4,73,-66])

    def test_parts_slots_and_frames(self):
        rows = [r["effect"] for r in self.rows("parts_select", "PartsSelect")]
        self.assertEqual([r[1] for r in rows[1:7]], [0,1,2,2,2,2])
        self.assertEqual(rows[3][-2:], [1596849385, 539783649])
        rows = [r["effect"] for r in self.rows("parts_motion", "PartsMotionTest")]
        self.assertEqual([r[8] for r in rows], [0,1,4,4,6,7,9,0,0,3,0])
        self.assertEqual(rows[2][-2:], rows[3][-2:])
        self.assertEqual(rows[7][:6], [14,0,0,1,3,0])
        pool = self.rows("parts_pool", "PartsMotionTest")
        self.assertEqual(pool[0]["result"][0], 0)
        self.assertEqual([r["effect"][6] for r in pool[:10]], [*range(8), -1, -1])

    def test_snow_depth_and_rng(self):
        first = self.rows("snow_motion", "Snow")[0]["effect"]
        self.assertEqual(first[0][-4:], [42,46,103,0x8124F618])
        frames = [r["effect"] for r in self.rows("snow_motion", "SnowStart")]
        self.assertEqual([p[-1] for p in frames[1][1:]], [3,4,1,2,0])
        self.assertEqual(frames[5], frames[6])
        large = self.rows("snow_limit", "SnowStop")[0]["effect"][1:]
        self.assertEqual(sorted(p[-1] for p in large), list(range(1024)))
        self.assertEqual([large[p[-1]][1] for p in large], sorted((p[1] for p in large), reverse=True))

    def test_thread_sweeps(self):
        steps = self.traces["thread_order"]
        order = [list(dict.fromkeys(r["thread"] for r in steps if r["frame"] == i and "op" in r))
                 for i in (1,2,3,4,5)]
        self.assertEqual(order, [[0,3,31],[1,3],[0],[],[0]])
        self.assertEqual(self.traces["thread_cancel"][-1]["exit"], 1)
        self.assertEqual(self.traces["thread_replace"][-2]["threads"], [])
        fades = [r["transition"] for r in self.traces["thread_transition"] if "threads" in r]
        self.assertEqual(fades[:4], [[2,3],[2,7],[0,10],[1,-2]])

    def test_history_and_fonts(self):
        self.assertEqual(self.traces["backlog"][-1]["result"], [2,4])
        self.assertEqual(self.traces["backlog"][-1]["globals"][:3], [[1,0],[1,0],[2,15]])
        self.assertEqual(self.traces["packed_characters"][-2]["effect"], [2,0x8140 + 2*0xe145])
        picked = [r["result"][1] for r in self.rows("font_selection", "TextFontGet")]
        self.assertEqual(picked[:8], [7,7,7,2,2,0,3,2])

    def test_bounded_samples(self):
        f = Fixture().label("main").emit("init", 0, 0).call("ThreadNext").emit("ret").finish()
        trace(MODEL, f, frames=[], expected_error="missing or long")
        trace(MODEL, f, frames=[sample(1),sample(2)], expected_error="unused frame")
        trace(MODEL, f, frames=[sample(1, client=(0,99))], expected_error="invalid frame")
        trace(MODEL, f, frames=[sample(300001)], expected_error="frame delta")
        trace(MODEL, f, frames=[sample(1, events=[(256,1,2)])], expected_error="invalid frame event")
        trace(MODEL, f, frames=[], schedule=True, expected_error="empty schedule")
        trace(MODEL, f, cards={1:card(2,2)[:-1]}, expected_error="NVSG pixel length")
        trace(MODEL, f, cards={1:card(2,2,2)}, expected_error="unsupported NVSG")
        trace(MODEL, f, cards={64:CARDS["parts_select"][1]}, expected_error="invalid or duplicate")
        trace(MODEL, f, cards={1:CARDS["parts_select"][1][:-1]}, expected_error="NVSG pixel length")
        bad = Fixture().label("main").emit("init",0,0).call("ThreadStart",1,5).emit("ret").finish()
        trace(MODEL, bad, frames=[sample(1)], schedule=True, expected_error="function entry")

    def test_against_verified_traces(self):
        report = read_json("verification")
        for k, v in summary(self.traces).items():
            self.assertEqual(v, report[k], k)

    def test_function_index(self):
        self.assertEqual(query("0x445180"), query("Op::ge"))
        self.assertEqual(query("0x3bfa0"), query("PrimSetXY"))
        self.assertEqual(query("Thread.pc")[0]["offset"], 0x81C)
        self.assertEqual(query("Engine.imports")[0]["offset"], 0x6A66E8)
        self.assertEqual(len(query("MenuMessSkip")[0]["names"]), 4)
        calls = query("Engine::RegisterBuiltins")[0]["edges"]
        self.assertEqual([e["at"] for e in calls if e.get("to") == 0x387D0],
                         [x["call_rva"] for x in read_json("syscalls")])
        semantics = read_json("semantics")
        self.assertEqual(set(semantics["opcodes"]), set(NAMES))
        self.assertEqual(set(semantics["syscalls"]), set(read_json("verification")["syscall_steps"]))
        for group in semantics.values():
            for entry in group.values():
                self.assertTrue((ROOT / entry["source"]).is_file())

    def test_lift(self):
        program = demo()
        ir = lift(program)
        self.assertIn("engine.PrimSetXY(7, 960, 540)", pseudocode(ir))
        self.assertIn("add(arg[0], arg[1])", pseudocode(lift(program, ir["end"])))
        self.assertEqual(len(ir["blocks"][0]["successors"]), 2)
        redacted = Fixture().label("main").emit("init", 0, 0).push("private").emit("retv").finish()
        self.assertNotIn("private", str(lift(redacted)))
        self.assertNotIn("private", pseudocode(lift(redacted)))
        with self.assertRaises(ValueError):
            lift(program, 5)
        with self.assertRaises(ValueError):
            query("not_a_symbol")

    def test_sample_stats(self):
        samples = read_json("samples")
        self.assertEqual(sum(row["instructions"] for row in samples.values()), 6018404)
        self.assertEqual(sum(row["functions"] for row in samples.values()), 38006)
        self.assertEqual(sum(row["opcodes"]["sys"] for row in samples.values()), 41850)
        for stats in samples.values():
            self.assertEqual(sum(stats["opcodes"].values()), stats["instructions"])
            self.assertEqual(sum(stats["syscall_sites"].values()), stats["opcodes"]["sys"])
            self.assertEqual(stats["declared"], 148)
            self.assertEqual(stats["mode"], 14)
            self.assertEqual(stats["opcodes"]["init"], stats["functions"])

    def test_mode_bytes(self):
        modes = read_json("modes")
        rows = run(MODEL, ["modes"])
        self.assertEqual(len(rows), 256)
        for i in range(256):
            selected = modes[i] if i < 16 else modes[0]
            self.assertEqual(rows[i], [i, selected["width"], selected["height"]])
        self.assertEqual(rows[16], [16, 640, 480])

    def test_glyph_composition(self):
        results = predictions(MODEL, glyph_cases())
        self.assertEqual(digest(results), read_json("verification")["glyph_sha256"])
        self.assertEqual(results[0], results[1])
        self.assertEqual(results[0]["glyph"], [0x7f7f7f7f])
        self.assertEqual(results[2]["pixels"], [0x67312587])
        self.assertEqual(results[3]["pixels"], [0xffffffff])
        for mask in ("1100" * 4, "0011" * 4):
            self.assertEqual(run(MODEL, ["glyph", mask]), [{"argb": 0x7f7f7f7f, "alpha": 127}])
        run(MODEL, ["glyph", "4" * 16], "mask indices")
        run(MODEL, ["glyph", "1"], "16 mask")

    def test_display_enumeration(self):
        for raw, available in SCREENS:
            output, = run(MODEL, ["display", hex(raw), *screen_args(available)])
            size = tuple(output["canvas"])
            self.assertEqual(output["matched"], size in available)
            self.assertEqual(output["examined"], (available.index(size) + 1
                                                   if size in available else len(available)))
            self.assertEqual(output["fullscreen_request"], [*size, 21] if size in available else None)
        run(MODEL, ["display", 256], "mode out of range")
        run(MODEL, ["display", 0, "invalid"], "expected WIDTHxHEIGHT")

    def test_demo_and_reordering(self):
        h = header(demo())
        self.assertEqual(bind(h.calls, read_json("syscalls"))[0]["name"], "TextSize")
        self.assertEqual(h.mode, 16)
        self.assertEqual(self.traces["demo"][-1]["result"], [2, 1500])
        sizes = [row["effect"] for row in self.traces["demo"] if row.get("native") == "TextSize"]
        self.assertEqual([(v[1], v[3]) for v in sizes], [(42, 18), (42, 18)])
        analysis = analyse(demo(), graph=True)
        self.assertEqual(analysis["functions"], 2)
        self.assertEqual(analysis["direct_call_graph"][0]["sys"]["TextSize"], 2)
        self.assertEqual(self.traces["control"][-1]["result"], [2, 0xFFFF8080])
        self.assertEqual(self.traces["entry_args"][-1]["result"], [1, 0])

    def test_relations_by_byte(self):
        ops = read_json("opcodes")
        self.assertEqual((ops[37]["name"], ops[37]["studio_100"]), ("ge", "le"))
        self.assertEqual((ops[39]["name"], ops[39]["studio_100"]), ("le", "ge"))
        for opcode, wanted in ((37, [0, 1, 1]), (39, [1, 1, 0])):
            f = Fixture().label("main").emit("init", 0, 0)
            for lhs in range(3):
                f.push(lhs).push(1).emit(NAMES[opcode]).emit("setglobal", lhs)
            got = trace(MODEL, f.emit("ret").finish())[-1]["globals"]
            self.assertEqual([v[0] for v in got[:3]], wanted)

    def test_text_and_table_edges(self):
        self.assertEqual(self.traces["tables"][23]["stack"][-1], [0, 0])
        self.assertEqual(self.traces["tables"][-1]["result"], [2, 888])
        prints = [row for row in self.traces["textflow"] if row.get("native") == "TextPrint"]
        self.assertEqual([r["result"][0] for r in prints], [1, 0, 0, 1])
        self.assertEqual([r["effect"][-1] for r in prints], [5, 5, 3, 5])
        for w, h in LIMITS:
            script = Fixture().label("main").emit("init", 0, 0).call("TextBuff", 1, w, h)
            expected = "TextBuff exceeds" if max(w, h) > 1024 else None
            trace(MODEL, script.emit("ret").finish(), expected_error=expected)

    def test_external_characters(self):
        variants = [r["effect"] for r in self.rows("gaiji", "GaijiLoad")]
        self.assertEqual([len(v) for v in variants], [0,0,0,1,2,2,3,3,4,4,5,5])
        self.assertEqual(variants[3][0][3:8], [12,16,9,1,-2])
        self.assertEqual(variants[7][0][3:8], [12,4,7,0,0])
        self.assertEqual(variants[-1][0][3:8], [12,32,32,-3,4])
        self.assertEqual([v[:2] for v in variants[-1]], [[0,3],[0,3],[1,3],[2,2],[3,12]])
        rows = self.rows("gaiji_print", "TextPrint")
        self.assertEqual([r["text"]["slots"][0][14] for r in rows],
                         [1744830464,1291845632,1543503872,2214592512,1577058304,1509949440])
        script = Fixture().label("main").emit("init",0,0).call("GaijiLoad", "A", 12, "g/a")
        trace(MODEL, script.emit("ret").finish(), mounts=[("--loose","g/a",card(4,3))],
              expected_error="requires NVSG type 4")

    def test_text_repaint_and_wrapping(self):
        y = lambda name: [r["text"]["slots"][0][2] for r in self.rows(name, "TextPrint")]
        self.assertEqual(y("textflow"), [16,48,96,160])
        self.assertEqual(y("ruby_lines"), [58,36,90])
        self.assertEqual(y("text_clips"), [36,18,58,0,0,18])
        redraw = self.rows("repaint", "TextRepaint")
        self.assertEqual(redraw[0]["effect"], [])
        self.assertEqual([s[0] for s in redraw[-1]["effect"]], [0,13,31])
        self.assertEqual(redraw[-1]["effect"][1][5], 1)
        rows = self.rows("layout_lines", "TextRepaint")
        self.assertEqual([r["text"]["slots"][0][2] for r in rows], [54,68,14])
        self.assertEqual(rows[0]["text"]["uploads"][-1], [1,0,0,58,124])
        self.assertEqual(rows[0]["text"]["slots"][0][13:15], [3687049216,4112589891])
        edges = self.rows("text_edges", "TextPrint")
        self.assertEqual([r["text"]["slots"][0][14] for r in edges],
                         [1212906043,1564520949,2797208839,140555121,1856900091])

    def test_text_schedule(self):
        wait = [r for r in self.traces["text_wait"] if "threads" in r]
        self.assertEqual([r["text"]["uploads"][0][3] for r in wait[:4]], [4,2,1,5])
        self.assertEqual([r["text"]["slots"][0][8:10] for r in wait[3:6]],
                         [[1,100],[1,10],[2,10]])
        self.assertTrue(all(not r["text"]["uploads"] for r in wait[6:10]))
        self.assertEqual([r["threads"][0][1] for r in wait[:12]], [9]*11+[1])
        self.assertFalse(wait[12]["threads"])
        pulse = [r for r in self.traces["text_pulse"] if "threads" in r]
        self.assertEqual([r["text"]["uploads"] for r in pulse[:4]],
                         [[],[],[[0,0,0,7,16]],[[0,0,0,32,16]]])
        self.assertEqual(pulse[6]["text"]["uploads"], [[0,0,0,40,16]])

    def test_bad_inputs_are_rejected(self):
        bad = bytearray(demo())
        bad[4] = 254
        trace(MODEL, bad, expected_error="unsupported opcode")
        with self.assertRaises(ValueError):
            analyse(bad)
        trace(MODEL, demo().replace(b"TextSize", b"FakeName"), expected_error="unknown native")
        bad = bytearray(demo())
        bad[header(bad).call_table + 2] = 5
        trace(MODEL, bad, expected_error="wrong arity")
        with self.assertRaises(ValueError):
            analyse(bad)
        bad = bytearray(control())
        struct.pack_into("<I", bad, 0, len(bad) + 1)
        trace(MODEL, bad, expected_error="bad metadata")
        trace(MODEL, numeric()[:-2], expected_error="extension")
        f = Fixture().label("main").emit("init", 0, 0).emit("add").emit("ret")
        trace(MODEL, f.finish(), expected_error="underflow")
        f = Fixture().label("main").emit("init", 0, 0).emit("local", -1).emit("retv")
        trace(MODEL, f.finish(), expected_error="invalid local")
        f = Fixture().label("main").emit("init", 0, 0).call("AudioLoad", 0, "s/mono")
        trace(MODEL, f.call("AudioPlay", 0, 0).emit("ret").finish(), expected_error="mounted resource")
        f = Fixture().label("main").emit("init", 0, 0).push(8).push(0).emit("div").emit("retv")
        trace(MODEL, f.finish(), expected_error="integer division")
        bad = bytearray(demo())
        struct.pack_into("<I", bad, header(bad).end, 5)
        trace(MODEL, bad, expected_error="invalid entry")


class ThreadGraphTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.graphs = routes.estimates(MODEL)

    def test_scheduler_oracle(self):
        checked = read_json("threads")["synthetic"]
        self.assertEqual({k: v["report"] for k,v in self.graphs.items()}, checked["cases"])
        self.assertEqual(sum(len(c["starts"]) for c in checked["cases"].values()),
                         checked["per_image"]["starts"])

    def test_reachability(self):
        tree = self.graphs["tree"]["graph"]
        self.assertEqual(tree["summary"]["reach"], dict(direct=1,thread=2,unreached=1))
        self.assertEqual(tree["summary"]["direct"]["functions"], 3)
        self.assertEqual(tree["summary"]["with_threads"]["functions"], 6)
        self.assertEqual([s["slot"] for s in tree["sites"]], [9,2,31,21])

    def test_clock_and_entry_parameters(self):
        tree = self.graphs["tree"]
        self.assertEqual(tree["report"]["starts"], [[9,29,1],[2,67,0],[31,79,2]])
        self.assertEqual([(r["frame"], r["thread"]) for r in tree["rows"] if r.get("op") == 1],
                         [(1,0),(1,0),(1,0),(1,9),(1,31),(2,2)])
        self.assertEqual(tree["rows"][-2]["globals"][:4], [[2,9],[2,2],[2,31],[2,12]])

    def test_barriers(self):
        for key, kind, value in (("replace","ThreadStart",[2,11]), ("cancel","ThreadExit",[0,0])):
            c = self.graphs[key]
            self.assertEqual(c["report"]["paths"][0]["barriers"], {kind:1})
            self.assertEqual(c["rows"][-2]["globals"][0], value)
        reset = self.graphs["reset"]["rows"]
        last = next(r for r in reversed(reset) if "globals" in r)
        self.assertEqual(last["globals"][:2], [[0,0],[2,81]])
        self.assertEqual(reset[-1]["threads"], [])

    def test_matched_continuation(self):
        c = self.graphs["tree"]
        self.assertEqual(c["report"]["paths"][0],
                         dict(site=14,status="path",at=22,steps=9,calls=2,branches=0))
        self.assertEqual(routes.first_yield(c["data"],header(c["data"]),c["graph"],14,budget=1)
                         ["status"], "limit")
        self.assertEqual(self.graphs["loop"]["report"]["paths"][0]["status"], "stopped")
        with self.assertRaisesRegex(ValueError, "expected a ThreadStart"):
            routes.first_yield(c["data"],header(c["data"]),c["graph"],4)

    def test_dynamic_and_joined(self):
        for k,kind,slot in (("dynamic","dynamic",7), ("left","merged",3), ("right","merged",4)):
            c = self.graphs[k]
            self.assertEqual(c["graph"]["summary"]["status"], {kind:1})
            self.assertEqual(c["report"]["starts"][0][0], slot)
            self.assertNotIn("address(fn_", pseudocode(lift(c["data"])))

    def test_thread_argument_types(self):
        self.assertEqual(self.graphs["widths"]["graph"]["summary"]["status"],
                         {"entry":3, "ignored":4})
        self.assertEqual(len(self.graphs["widths"]["report"]["starts"]), 3)

    def test_non_entry_metadata_only(self):
        g = self.graphs["shape"]["graph"]
        self.assertEqual(g["summary"]["status"], {"instruction":1,"interior":1,"outside":2})
        self.assertEqual(g["sites"][1]["container"],"str")
        self.assertEqual(g["sites"][1]["delta"],4)
        self.assertFalse(self.graphs["shape"]["rows"])
        self.assertNotIn("shape",str(g))

    def test_lift_separates_thread_calls(self):
        c = self.graphs["tree"]
        ir = lift(c["data"])
        self.assertIn("engine.ThreadStart(9, address(fn_00001D))", pseudocode(ir))
        row, = [r for b in ir["blocks"] for r in b["instructions"] if "thread" in r]
        self.assertEqual(row["thread"], c["graph"]["sites"][0])
        self.assertEqual(analyse(demo(),threads=True)["thread_graph"]["sites"], [])


class ThreadRouteTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import route_cases as cases
        cls.cases=cases
        cls.examples=cases.predictions(MODEL)
        cls.db=read_json("thread_routes")

    def test_slot_initialization(self):
        self.assertEqual({k:v["report"] for k,v in self.examples.items()},self.db["cases"])
        actual=self.db["native"]
        self.assertEqual(actual["initializations"],32*actual["boots"])
        self.assertEqual(actual["observed"],[[0,9,31]])
        self.assertEqual(actual["steps"],sum(v["steps"] for v in self.db["cases"].values()))
        self.assertEqual(actual["frames"],sum(v["frames"] for v in self.db["cases"].values()))
        self.assertEqual([call["at"] for call in actual["direct"]],[0x37C57,0x40F6C])
        self.assertEqual((actual["requests"],actual["starts"]),(55,51))
        self.assertEqual(set(self.db["cases"]["all_slots"]["summary"]["slots"]),set(map(str,range(32))))

    def test_provenance_with_common_helper(self):
        from thread_routes import explain,scan
        test=self.examples["shared"]
        report=scan(test["data"])
        reached=[s for s in report["sites"] if len(s["sources"])>1]
        self.assertEqual(len(reached),1)
        site=reached[0]
        self.assertEqual(site["sources"],[0,9,31])
        self.assertEqual(self.cases.observed(test["rows"])[site["at"]],site["sources"])
        row=explain(test["data"],site["at"])
        self.assertEqual([item["kind"] for item in row["witnesses"]["31"]],["main","ThreadStart","call"])
        self.assertEqual(row["slot"],2)
        self.assertEqual(row["witnesses"]["0"][-1]["function"],row["owner"])
        self.assertFalse(row["same_slot"])
        with self.assertRaisesRegex(ValueError,"ThreadStart"):
            explain(test["data"],5)

    def test_route_classes_and_cycles(self):
        from thread_routes import scan
        dormant=scan(self.examples["dormant"]["data"])
        self.assertEqual(dormant["summary"]["reasons"],{"no_path_to_function":2})
        self.assertEqual(dormant["sites"][0]["incoming"]["literal"],1)
        self.assertEqual(dormant["sites"][1]["incoming"]["call"],1)
        shared=scan(self.examples["shared"]["data"])
        self.assertEqual(shared["summary"]["reasons"],
                         dict(unreferenced_function=1,inside_reached_function=1,reachable=3))
        self.assertEqual(scan(self.examples["join_static"]["data"])["sites"][0]["incoming"]["jump"],1)
        cycle=scan(self.examples["cycle_static"]["data"])
        self.assertEqual(cycle["summary"]["same_slot"],2)
        self.assertEqual(cycle["sites"][1]["sources"],[0,31])
        self.assertEqual(scan(self.examples["dynamic"]["data"])["sites"][0]["status"],"dynamic")

    def test_alignment_and_cli(self):
        from pair_cases import sample_pair
        from thread_routes import scan
        import json,subprocess
        data,ref,clean,_,_=sample_pair("inside")
        self.assertEqual(self.cases.model_routes(MODEL,data,ref),scan(clean))
        with TemporaryDirectory() as tmp:
            path=Path(tmp)/"stub.hcb"
            path.write_bytes(self.examples["shared"]["data"])
            command=[sys.executable,"-B","-S",ROOT/"tools/read.py","thread-routes",path]
            summary=json.loads(subprocess.check_output([*command,"--summary"]))
            self.assertEqual(summary,self.db["cases"]["shared"]["summary"])
            witness=json.loads(subprocess.check_output([*command,"--at","0x69"]))
            self.assertEqual(witness["sources"],[0,9,31])

    def test_seven_origins(self):
        total=self.db["totals"]
        self.assertEqual(total["reasons"],dict(reachable=491,unreferenced_function=106,
                                              inside_reached_function=1))
        self.assertEqual((total["shared"],total["same_slot"],total["unreferenced_functions"]),(22,0,56))
        samples=self.db["samples"]
        self.assertEqual(len(samples),7)
        for name,info in samples.items():
            shared=info["shared"]
            self.assertEqual(sum(s["sources"]==[0,1] and s["slot"]==15 for s in shared),3)
            self.assertEqual(sum(s["sources"]==[0,9] and s["slot"]==5 for s in shared),int(name=="hoshi"))
            example=info["example"]
            self.assertEqual(set(map(str,example["sources"])),set(example["witnesses"]))
            self.assertEqual(sum(r["sites"] for r in info["groups"]),
                             info["summary"]["reasons"]["unreferenced_function"])
        cut,=samples["iroseka"]["cuts"]
        self.assertEqual(cut["at"],0x7E653)
        self.assertEqual(cut["last_reached_before"],dict(at=0x7E46B,op="jmp",to=0x7E740))


class ThreadPairTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = read_json("thread_pairs")
        cls.cases = pairs.predictions(MODEL)

    def test_mapped_schedules(self):
        self.assertEqual({name:c["report"] for name,c in self.cases.items()},self.db["cases"])
        for name,n in (("nil",1),("inside",2),("valid",1)):
            c = self.cases[name]
            self.assertEqual([r for r in c["rows"] if "op" in r][-1]["globals"][:3],[[2,n],[2,5],[2,47]])
            self.assertEqual([r[0] for r in self.db["native"]["starts"][name]],[5]+[9]*n)

    def test_pair_redaction_and_offsets(self):
        data,ref,clean,at,_ = pairs.sample_pair("inside")
        report,corrected = pairs.compare(data,ref)
        self.assertEqual(corrected,clean)
        self.assertNotIn("short",str(report))
        self.assertNotIn("xxx",str(report))
        self.assertNotIn("newnew",str(report))
        self.assertEqual([f["mapped"] for f in report["fixes"]],[at["worker"]]*2)
        self.assertNotEqual(report["fixes"][0]["reference"],at["worker"])
        self.assertGreater(report["controls"]["moved"],0)
        self.assertEqual(report["changed_strings"],3)
        allowed = {f["push"]+i for f in report["fixes"] for i in range(1,5)}
        self.assertTrue(all(x==y or i in allowed for i,(x,y) in enumerate(zip(data,corrected,strict=True))))
        self.assertIn(f"address(fn_{at['worker']:06X})",pseudocode(lift(corrected)))
        second,unchanged = pairs.compare(corrected,ref)
        self.assertEqual((second["fixes"],unchanged),([],clean))

    def test_static_pair_totals(self):
        self.assertEqual(len(set(self.db["verified_profiles"])),7)
        self.assertEqual(self.db["totals"],dict(fixed=3,entries=598,functions=17071,instructions=5555626,
                                                paired=2165098,controls=386047))
        for name,target,gain in (("astral",0x21ADF0,58),("finale",0x17717E,79)):
            report=self.db["samples"][name]
            pair=report["pair"]
            self.assertEqual(report["summary"]["status"],{"entry":pair["starts"]})
            self.assertEqual(pair["after"]["instructions"]-pair["before"]["instructions"],gain)
            self.assertEqual({(f["slot"],f["args"],f["locals"],f["mapped"]) for f in pair["fixes"]},
                             {(9,0,1,target)})
            self.assertEqual(report["changed_bytes"],3*len(pair["fixes"]))

    def test_alternate_offsets_do_not_transfer(self):
        for name,op,delta in (("astral","nil",0),("finale","call",3)):
            evidence=self.db["samples"][name]["evidence"]
            self.assertEqual(evidence["markers"]["reference"],dict(op=op,delta=delta))
            self.assertEqual(evidence["markers"]["mapped"],dict(op="init",delta=0))
            root,rotate,wait=evidence["nodes"]
            self.assertEqual(root["at"],self.db["samples"][name]["pair"]["fixes"][0]["mapped"])
            self.assertEqual(rotate["api"],dict(MotionMoveR=1,MotionMoveRTest=1))
            self.assertEqual(wait["api"],dict(ThreadNext=1))

    def test_discovery_and_cancel(self):
        cases=self.db["native"]["discovery"]
        self.assertEqual([c["first"] for c in cases],[None,"z.HCB","a.hcb"])
        self.assertEqual({c["pattern"] for c in cases},{"*.hcb"})
        self.assertEqual([c["loaded"] for c in cases],[0,1,1])
        cancelled=self.db["native"]["cancelled"]
        self.assertEqual(cancelled["nil"]["starts"],[[9,41,4]])
        self.assertEqual(cancelled["inside"]["starts"],[[9,36,0]]*2)

    def reject(self,data,ref,message):
        with self.assertRaisesRegex(ValueError,message):
            pairs.compare(data,ref)
        with TemporaryDirectory() as tmp:
            source,other=pairs.write_pair(Path(tmp),data,ref)
            run(MODEL,["thread-map",source,other],expected_error=message)
            self.assertEqual(source.read_bytes(),data)
            self.assertEqual(other.read_bytes(),ref)

    def test_valid_target_conflict(self):
        _,ref,clean,at,_=pairs.sample_pair("inside")
        data=bytearray(clean)
        struct.pack_into("<I",data,at["push1"]+1,at["other"])
        self.reject(bytes(data),ref,"conflicting valid thread")

    def test_wrong_reference(self):
        data,ref,_,at,_=pairs.sample_pair("nil")
        self.reject(ref,data,"unconfirmed thread pair")
        self.reject(data,data,"unconfirmed thread pair")
        self.reject(data,pairs.sample_pair("inside")[1],"instruction count")
        for label in ("branch","jump"):
            changed=bytearray(data)
            struct.pack_into("<I",changed,at[label]+1,at["worker"])
            self.reject(bytes(changed),ref,"different control flow")

    def test_dynamic_or_joined(self):
        for data,message in ((routes.dynamic(),"unsupported thread source"),
                             (routes.branches(False),"unconfirmed thread pair")):
            self.reject(data,data,message)

    def test_non_address_operand(self):
        data,ref,_,at,_=pairs.sample_pair("inside")
        changed=bytearray(data)
        changed[at["main"]+4]=1
        self.reject(bytes(changed),ref,"different operand")
        changed=bytearray(data)
        changed[at["main"]+3]=NAMES.index("f32")
        self.reject(bytes(changed),ref,"different opcode")

    def test_header_mismatch(self):
        data,ref,_,at,_=pairs.sample_pair("nil")
        changed=bytearray(data)
        changed[header(data).end+8]=0
        self.reject(bytes(changed),ref,"different script header")
        changed=bytearray(data)
        struct.pack_into("<I",changed,header(data).end,at["worker"])
        self.reject(bytes(changed),ref,"different entry")

    def test_cli_requires_reference(self):
        with TemporaryDirectory() as tmp:
            main,reference=pairs.write_pair(Path(tmp),*pairs.sample_pair("nil")[:2])
            run(MODEL,["thread-map",main],expected_error="expected script")
            run(MODEL,["schedule",main,"--thread-reference"],stdin=b"",expected_error="expected one")
            options=["--thread-reference",reference]
            run(MODEL,["schedule",main,*options,*options],stdin=b"",expected_error="expected one")


class PoolTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = {k: pools.prediction(MODEL, c) for k,c in pools.cases().items()}

    def rows(self, name):
        return self.runs[name][0]

    def test_all_opcodes_and_references(self):
        report = read_json("pools")
        self.assertEqual(report["cases"], {k:v[2] for k,v in self.runs.items()})
        self.assertEqual({r["op"] for rows,_,_ in self.runs.values() for r in rows if "op" in r},
                         set(range(40)))

    def test_postorder_return_and_stale_deltas(self):
        snapshots = [r["references"] for r in self.rows("chain") if "op" not in r]
        free = snapshots[1]
        self.assertEqual(free["tables"]["order"], [[0,2],[2,0]])
        self.assertEqual(free["tables"]["ledger"], [[0,0,1],[0,1,1]])
        self.assertEqual(free["tables"]["used"], 0)
        self.assertEqual(free["strings"]["refs"], [])
        self.assertEqual(free["strings"]["ledger"], [[0,0,1]])
        self.assertEqual(self.rows("chain")[-2]["globals"][3:6], [[6,2],[6,1],[6,0]])
        self.assertEqual(self.rows("deep")[-2]["globals"][3:], [[6,i] for i in range(63,58,-1)])

    def test_shared_child_and_return(self):
        self.assertEqual(self.rows("siblings")[-2]["globals"][:5], [[6,i] for i in (2,1,0,3,4)])
        self.assertEqual(self.rows("siblings")[-2]["globals"][6], [1,0])
        self.assertEqual(self.rows("diamond")[-2]["globals"][6], [2,81])
        self.assertEqual(self.rows("diamond")[-1]["references"]["tables"]["used"], 0)
        self.assertEqual(self.rows("returned")[-2]["globals"][:2], [[6,0],[1,0]])

    def test_cycle_needs_explicit_unlink(self):
        self.assertEqual(self.rows("link")[-1]["references"]["tables"]["used"], 3)
        self.assertEqual(self.rows("unlink")[-1]["references"]["tables"]["used"], 1)
        self.assertEqual(self.rows("unlink")[-2]["globals"][2], [6,0])

    def test_noninteger_key(self):
        self.assertEqual(self.rows("mixed_keys")[-2]["globals"][:6], [[0,0]]*4 + [[2,100],[0,0]])
        self.assertEqual(self.rows("mixed_keys")[-1]["references"]["strings"]["used"], 1)

    def test_event_destination_uses_frame_word(self):
        self.assertEqual(self.rows("event")[-2]["globals"][3:6], [[2,25],[2,111],[2,(-99)&0xffffffff]])
        fields = self.rows("event_frame")[-2]["globals"]
        self.assertEqual(fields[3:], [[6,3],[2,50],[2,51],[2,25],[0,0]])
        self.assertIn([3,0x20206,3], self.rows("event_frame")[-1]["references"]["globals"])

    def test_growth_and_predicate_words(self):
        capacities = {t[1] for r in self.rows("grow") for t in r["references"]["tables"]["objects"]}
        self.assertEqual(capacities, {16,32,48,64,80})
        self.assertIn([1,1,65], self.rows("grow")[-1]["references"]["globals"])
        self.assertEqual(self.rows("grow")[-2]["globals"][1], [1,0])

    def test_cross_thread_and_stop(self):
        self.assertIn([9,0,-1], self.rows("wake")[-1]["references"]["tables"]["ledger"])
        self.assertEqual(self.rows("stop")[-1]["references"]["tables"]["ledger"], [[0,0,2]])
        self.assertEqual(self.rows("stop")[-2]["globals"][4], [1,0])

    def test_load_keep_inactive_frame(self):
        self.assertEqual(set(self.runs["resume"][1]), {(1,77),(5,78)})
        self.assertEqual(self.rows("resume")[-2]["globals"][4:6], [[1,0],[6,0]])
        self.assertIn([11,0,0x200,0], self.rows("resume")[-1]["references"]["words"])


class DeclarationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.inputs = names.cases()
        cls.observed = names.observations(MODEL)
        cls.report = read_json("declarations")

    def test_records(self):
        self.assertEqual(names.summary(self.observed),self.report["cases"])
        self.assertEqual(self.report["verified_profiles"],read_json("verification")["verified_profiles"])
        for key,inputs in self.inputs.items():
            raw = names.fixture(inputs)
            parsed = header(raw).declarations
            self.assertEqual(parsed,self.observed[key]["info"])
            if inputs:
                self.assertEqual(analyse(raw)["declarations"],parsed)
            for pair,data in zip(inputs,parsed["records"],strict=True):
                at,length,tag,word = data
                self.assertEqual((word,tag,raw[at:at+length].decode("ascii")),pair)

    def test_duplicates_and_order(self):
        self.assertEqual(self.observed["order"]["info"]["order"],[2,1,3,0])
        self.assertEqual(self.observed["same"]["info"]["order"],[2,0])
        self.assertEqual(self.observed["insert"]["info"]["order"],list(reversed(range(33))))
        self.assertEqual(self.report["checks"]["grow"]["capacities"],[32,64,96])
        self.assertEqual(self.report["checks"]["grow"]["copied"],(32+64)*4)
        for key,info in self.report["checks"].items():
            self.assertEqual(info["released"],self.report["cases"][key]["unique"])

    def test_independent_of_syscalls(self):
        first = self.observed["empty"]["trace"]
        self.assertEqual(first[-1]["globals"][1],[2,20])
        for record in self.observed.values():
            self.assertEqual(record["trace"],first)
        raw = names.fixture(self.inputs["native"])
        self.assertEqual([e["name"] for e in header(raw).calls],["WindowMode"])
        self.assertEqual([v[2:] for v in header(raw).declarations["records"]],
                         [[0,0],[-128,4],[127,4294967295]])

    def test_table_boundaries(self):
        body = names.fixture([])[:-2]
        for suffix in (b"",b"\0",b"\xff\xff",b"\x01\x00",b"\0\0!",b"\1"+b"\0"*7,
                       b"\1"+b"\0"*6+b"\x04a\0b\0"):
            with self.assertRaises(ValueError):
                header(body+suffix)
            trace(MODEL,body+suffix,expected_error="extension")


class SlotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data, cls.rows, cls.alternate = slot_cases.predictions(MODEL)
        cls.key = "save_resume:1:7"
        cls.payload = cls.data[cls.key]
        cls.fields = cls.rows[cls.key]["positions"]

    def test_slot_round_trips(self):
        report = read_json("slots")
        self.assertEqual(report["verified_profiles"], read_json("verification")["verified_profiles"])
        self.assertEqual(report["tests"], self.rows)
        self.assertEqual(sum(map(len,self.data.values())), report["bytes_per_image"])
        self.assertEqual(report["checks"]["files"], len(self.data))
        self.assertEqual(report["checks"]["file_operations"]["save_overwrite"],
                         [[1,60,1], [1,60,0], [5,60,1], [3,60,1]])
        for entry in read_json("save_layout"):
            self.assertEqual(self.fields[entry["key"]], entry["sample_offset"])

    def test_slot_marker_and_ledgers(self):
        # Same data in two images except for a single integer written by a script.
        offset = self.fields["globals"] + 4
        self.assertEqual(struct.unpack_from("<I", self.payload, offset)[0], 111)
        self.assertEqual(struct.unpack_from("<I", self.alternate, offset)[0], 777)
        self.assertEqual(self.payload[:offset], self.alternate[:offset])
        self.assertEqual(self.payload[offset+4:], self.alternate[offset+4:])
        key = "save_threads:1:59"
        raw = self.data[key]
        start = self.rows[key]["positions"]["threads"]
        def ledger(task):
            p = start + task*2845 + 2077
            return struct.unpack_from("<3h", raw, p), struct.unpack_from("<2h", raw, p+256)
        self.assertEqual(ledger(0), ((1,0,0),(1,0)))
        self.assertEqual(ledger(6), ((1,1,0),(1,1)))
        self.assertEqual(ledger(31), ((0,0,1),(0,0)))
        self.assertEqual([t[0] for t in self.rows[key]["threads"]], [0,6,31])
        self.assertEqual(self.rows[key]["threads"][1][3:5], [6,5])

    def test_slot_objects(self):
        entries = self.rows
        self.assertEqual(entries["save_tracks:1:42"]["tracks"], [0,1,1,1,1,1,1,0,0])
        images = entries["save_images:1:54"]
        self.assertEqual([images[k] for k in ("graphs","parts")], [2,1])
        self.assertEqual(images["tracks"][0], 1)
        self.assertEqual(entries["save_styled:1:58"]["text"], 2)
        self.assertEqual(entries["save_words:1:56"]["gaiji"], 1)
        self.assertEqual(entries["save_media:1:55"]["movie"], 1)
        self.assertEqual(entries["save_voices:1:57"]["sounds"], 6)
        self.assertEqual(entries["save_stage:2:62"]["thumb"], [160,90])

    def test_opaque_fields_and_no_evaluation(self):
        # Only the structural codec sees this data. It must not follow a PC,
        # access a primitive's class word, or discard bytes above the stack.
        raw = bytearray(self.payload)
        at = self.fields["threads"]
        struct.pack_into("<I", raw, at+2065, 0xffffffff)
        raw[at+80:at+88] = b"inactive"
        raw[self.fields["primitives"]:self.fields["primitives"]+4] = b"test"
        result = slot_cases.inspect(MODEL, raw, "20x15", 5)
        self.assertEqual(result["threads"][0][2], 0xffffffff)
        self.assertEqual(result["positions"], self.fields)
        self.assertNotIn("Before", str(result))
        self.assertNotIn("inactive", str(result))

    def test_truncated_and_mismatched_slots(self):
        def changed(at, fmt, value):
            raw = bytearray(self.payload)
            struct.pack_into(fmt, raw, at, value)
            return raw
        with TemporaryDirectory() as d:
            f = Path(d) / "fixture.bin"
            def reject(data, reason, size="20x15", globals_=5):
                f.write_bytes(data)
                run(MODEL, ["slot", f, size, globals_], reason)
            reject(self.payload[:-1], "truncated")
            reject(self.payload + b"!", "trailing")
            reject(self.payload, "thumbnail dimensions", "19x15")
            reject(self.payload, "slot", "21x15")
            reject(self.payload, "invalid saved stack", globals_=4)
            reject(changed(7,"<H",0xffff), "collection too large")
            reject(changed(self.fields["cursor"],"<I",33), "slot cursor")
            reject(changed(self.fields["gaiji"],"<I",0xffffffff), "collection too large")
            reject(changed(self.fields["strings"]+10,"<B",1), "string terminator")
            reject(changed(self.fields["tables"]+4,"<I",1 << 29), "collection too large")
            reject(changed(self.fields["threads"]+2069,"<I",257), "saved stack")


class SettingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials = settings_cases.predictions(MODEL)
        cls.report = settings_cases.summary(MODEL, cls.trials)

    def test_settings_report(self):
        expected = read_json("settings")
        for k, v in self.report.items():
            self.assertEqual(v, expected[k], k)
        self.assertEqual(expected["verified_profiles"], read_json("verification")["verified_profiles"])
        self.assertEqual(expected["rollback"], {"ordinary":111, "system":999})
        self.assertEqual(expected["restarts"], {"from_save":777, "from_close":999, "from_model":13579})
        for key, sample in read_json("samples").items():
            self.assertEqual(expected["files"][key]["sections"]["window"], 8*sample["volatile"])

    def test_loaded_option_reset_and_geometry(self):
        before = self.report["files"]["cycle_save"]
        self.assertEqual([before[k] for k in ("window_option","exit_prompt","cursor")], [0,0,3])
        boot = self.trials["from_save"].boot
        self.assertEqual([boot[k] for k in ("option","exit","cursor")], [1,1,1])
        self.assertEqual(boot["normal_rect"], [-2000,107,-66,1240])
        self.assertEqual(boot["thumbnail"], [160,90])
        self.assertEqual([self.trials[k+"_boot"].boot["mode"] for k in ("window","fit","exclusive")],
                         [0,1,1])
        self.assertEqual(self.report["files"]["cycle"]["read_count"], 2)
        self.assertEqual(self.report["files"]["cycle_save"]["read_count"], 1)

    def test_font_name_and_top_read_bit(self):
        data = bytearray(self.trials["cycle"].saved)
        offsets = self.report["files"]["cycle_save"]["sections"]
        data[offsets["flags"]-1] |= 0x80
        struct.pack_into("<I", data, offsets["font"], 3)
        self.assertEqual(settings_cases.inspect(MODEL, data, 6)["read_count"], 2)
        with TemporaryDirectory() as tmp:
            script, prior = Path(tmp)/"test.hcb", Path(tmp)/"data.bin"
            script.write_bytes(self.trials["cycle"].code)
            def restart():
                prior.write_bytes(data)
                return run(MODEL, ["settings-boot", script, "--settings", prior])[0]["font"]
            self.assertEqual(restart(), 6)  # stored name Face6 wins over index 3
            data[-6:-1] = b"Face4"
            self.assertEqual(restart(), 4)
            struct.pack_into("<I", data, offsets["font"], 0xffffffff)
            self.assertEqual(restart(), 2)  # built-in default is absent from the synthetic list

    def test_settings_validation(self):
        with TemporaryDirectory() as tmp:
            path, script = Path(tmp)/"file.bin", Path(tmp)/"case.hcb"
            trial = self.trials["cycle"]
            script.write_bytes(trial.code)
            for data, message in ((trial.saved[:-1], "truncated"), (trial.saved+b"x", "trailing"),
                                  (trial.saved[:-1]+b"x", "terminator")):
                path.write_bytes(data)
                run(MODEL, ["settings", path, 6], expected_error=message)
            modified = bytearray(trial.saved)
            modified[0] = 6
            path.write_bytes(modified)
            self.assertEqual(slot_cases.binary(MODEL, ["settings-repack", path, 6]), modified)
            run(MODEL, ["settings-boot", script, "--settings", path], expected_error="non-scalar")
            run(MODEL, ["settings", path, 32768], expected_error="collection too large")
            run(MODEL, ["settings-export", script, "--last-save"], expected_error="no successful",
                stdin=b"")


class SystemCellTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trials, slot = cells.trials(MODEL)
        cls.report = cells.report(MODEL,cls.trials,slot)

    def test_replay(self):
        expected = read_json("system_cells")
        for key, values in self.report.items():
            self.assertEqual(values,expected[key],key)
        self.assertEqual(expected["verified_profiles"],read_json("verification")["verified_profiles"])
        self.assertEqual(len(expected["sites"]),8)
        self.assertEqual(set(expected["accesses"]),set(expected["verified_profiles"]))

    def test_new_pool_reuses_number(self):
        for n in (0,2,7):
            warm = self.trials[f"warm_{n}"]
            self.assertEqual(warm.boot["system_integers"], [117,0,0,0,0,0,0])
            self.assertEqual(warm.boot["references"]["tables"]["objects"], [])
            self.assertEqual(warm.boot["references"]["strings"]["objects"], [])
            self.assertEqual(warm.trace[-2]["globals"][:5],
                             [[0,0],[1,0],[1,0],[2,47+n],[0,0]])

    def test_literal_in_current_program(self):
        for n in (0,2,7):
            warm, changed = self.trials[f"warm_{n}"], self.trials[f"changed_{n}"]
            self.assertEqual(warm.closed,changed.closed)
            self.assertNotEqual(warm.code,changed.code)
            self.assertEqual(warm.trace[-2]["globals"][5], [1,0])
            self.assertEqual(changed.trace[-2]["globals"][5], [0,0])

    def test_slot_changes_object_not_system_index(self):
        slot = self.trials["slot"]
        self.assertEqual(self.report["cases"]["slot"]["table"],[[2,21],[2,47],[2,62]])
        self.assertEqual(struct.unpack_from("<II",slot.saved,24),(6,0))
        self.assertEqual(struct.unpack_from("<II",slot.closed,24),(6,1))

    def test_out_of_range_cells(self):
        with TemporaryDirectory() as tmp:
            file, code = Path(tmp)/"settings.bin", Path(tmp)/"script.hcb"
            code.write_bytes(cells.script())
            for tag,word,msg in ((4,1,"system literal"), (4,0xffffffff,"system literal"),
                                 (5,128,"string pool"), (6,256,"table pool"), (7,0,"unknown system")):
                raw = bytearray(self.trials["cold_0"].closed)
                struct.pack_into("<II",raw,0,tag,word)
                file.write_bytes(raw)
                self.assertEqual(slot_cases.binary(MODEL,["settings-repack",file,7]),raw)
                run(MODEL,["settings-boot",code,"--settings",file],expected_error=msg)

    def test_valid_limits_and_padding(self):
        raw = bytearray(self.trials["cold_0"].closed)
        struct.pack_into("<II",raw,0,0x0BADCA02,0xFFFFFFFD)
        struct.pack_into("<IIII",raw,16,5,127,6,255)
        probe = settings_cases.experiment(MODEL,cells.script(),[],raw,references=True)
        self.assertEqual(probe.closed,raw)
        self.assertEqual(probe.boot["system_integers"],[0xFFFFFFFD,0,0,0,0,0,0])

    def test_unbacked_table_write(self):
        with TemporaryDirectory() as tmp:
            f = Fixture(counts=(0,7)).label("main").emit("init",0,0)
            data = f.push(0).push(1).emit("setgtable",0).emit("ret").finish()
            raw = bytearray(self.trials["cold_0"].closed)
            raw[:56] = bytes(56)
            struct.pack_into("<II",raw,0,6,0)
            file, code = Path(tmp)/"settings.bin", Path(tmp)/"script.hcb"
            file.write_bytes(raw)
            code.write_bytes(data)
            run(MODEL,["schedule",code,"--settings",file],expected_error="no live pool entry",
                stdin=fixtures.frame_text([sample(8)]).encode("ascii"))

    def test_direct_sites(self):
        code = cells.slot_script()
        all_cells = system_access.scan(code,include_all=True)
        self.assertEqual((all_cells["count"],all_cells["referenced"],all_cells["outside_globals"]),
                         (7,2,0))
        row = system_access.scan(code,index=3)
        self.assertEqual((row["absolute"],row["gtable"],row["setglobal"]),(27,3,2))
        for site in row["sites"]:
            self.assertEqual(NAMES[code[site["pc"]]],site["op"])
        self.assertEqual(system_access.scan(code)["cells"],[all_cells["cells"][n] for n in (0,5,6)])
        self.assertRaisesRegex(ValueError,"outside declaration",system_access.scan,code,index=7)

    def test_read_all_four_access_forms(self):
        f = Fixture(counts=(3,1)).label("main").emit("init",0,0)
        f.push(0).push(1).emit("setgtable",3).push(0).emit("gtable",3).emit("setglobal",3)
        data = f.emit("global",3).emit("setglobal",0).emit("ret").finish()
        row = system_access.scan(data)
        self.assertEqual(row["totals"],dict.fromkeys(("global","gtable","setglobal","setgtable"),1))
        self.assertEqual(row["cells"][0]["role"],"text_speed")


class VoiceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = voice_cases.predictions(MODEL)
        cls.snapshots = {key: [{v[0]: v for v in row["voices"]} for row in rows if "voices" in row]
                         for key, (rows, _) in cls.out.items()}

    def test_voice_report(self):
        evidence = read_json("voices")
        self.assertEqual(evidence["verified_profiles"], read_json("verification")["verified_profiles"])
        for key, value in voice_cases.summary(self.out).items():
            self.assertEqual(evidence[key], value)
        events = evidence["native"]["events"]
        self.assertEqual(events["worker"], events["join"])
        self.assertEqual(events["worker"], events["close"])
        self.assertEqual(events["unlock"], 158)
        self.assertEqual(evidence["per_image"]["filled"], events["unlock"]*voice_cases.CHUNK)

    def test_persistent_loop_tags(self):
        frames = self.snapshots["retained"]
        self.assertEqual([r[36][-2:] if 36 in r else None for r in frames],
                         [[1024, 65536], [1024, 65536], [4096, 65536], [4096, 58000],
                          None, None, [4096, 58000], [0, 0], [0, 0], None])
        self.assertTrue(all(r[37][-2:] == [0, 0] for r in frames[:-1]))
        self.assertEqual(frames[1][36][1], 23688)
        self.assertEqual(frames[1][37][1], 10181)
        self.assertEqual(frames[6][36][1], 26260)  # shorter source reaches EOF before retained end

    def test_explicit_zero_and_same_data(self):
        blocks = {(f, s): b for f, s, b in voice_cases.blocks(self.out["retained"][1])}
        fresh, inherited = blocks[1, 37], blocks[2, 36]
        self.assertTrue(fresh[:65536*2] == inherited[:65536*2])
        self.assertTrue(fresh[65536*2:] != inherited[65536*2:])
        self.assertTrue(inherited[65536*2:] == fresh[1024*2:(1024+88200-65536)*2])
        self.assertTrue(fresh == blocks[8, 36] == blocks[9, 36])

    def test_one_shot_replay(self):
        frames = self.snapshots["replay"]
        self.assertEqual(frames[3][37][2:9], [0, 0, 1, 0, 70132, 1, 0])
        self.assertEqual(frames[4][37][2:9], [2, 176400, 0, 0, 70132, 1, 3])
        self.assertEqual(frames[7][37][2:9], [2, 0, 0, 0, 70132, 1, 3])
        self.assertTrue(all(row[36][8] == 3 for row in frames[:-1]))

    def test_short_read_latch(self):
        frames = self.snapshots["replace"]
        self.assertEqual(frames[1][36][4:7], [1, 4000, 220504])
        self.assertEqual(frames[5][36][4:7], [1, 5600, 220504])
        self.assertEqual(frames[7][36][4:9], [0, 5600, 220504, 1, 3])

    def test_repeated_write_same_slot(self):
        changes = [b for f, slot, b in voice_cases.blocks(self.out["replace"][1]) if f == 3 and slot == 36]
        self.assertEqual(len(changes), 2)
        self.assertTrue(changes[0][156038:] == bytes(176400-156038))
        self.assertTrue(any(changes[1][156038:]))
        self.assertTrue(changes[0][:28542*2] == changes[1][:28542*2])

    def test_stop_and_recovery(self):
        rows = self.snapshots["isolation"]
        self.assertEqual([r[36][2] for r in rows[:4]], [2, 1, 1, 2])
        self.assertEqual([r[36][7] for r in rows[:5]], [1, 1, 1, 1, 0])
        self.assertEqual(rows[4][36][11], -10000)
        self.assertTrue(all(r[37][7:9] == [1, 3] for r in rows[:-1]))
        self.assertEqual(rows[6][38][7:9], [1, 0])
        self.assertEqual([s for f, s, _ in voice_cases.blocks(self.out["isolation"][1]) if f == 3],
                         [37, 38, 37])

    def test_independent_workers(self):
        alone = voice_cases.independent(MODEL, voice_cases.cases()["continuous"])
        together = {slot: bytearray() for slot in alone}
        for _, slot, block in voice_cases.blocks(self.out["continuous"][1]):
            together[slot].extend(block)
        self.assertEqual(set(alone), {2, 36, 39, 255})
        self.assertTrue(all(together[s] == alone[s] for s in alone))
        self.assertEqual({s: len(b)//voice_cases.CHUNK for s, b in together.items()},
                         {2: 7, 36: 44, 39: 14, 255: 47})

    def test_all_voices_released(self):
        for name, rows in self.snapshots.items():
            self.assertEqual(rows[-1], {}, name)
            self.assertTrue(all(len(row) <= 4 for row in rows))

    def test_voice_output_options(self):
        with TemporaryDirectory() as temp:
            hcb = Path(temp)/"fixture.hcb"
            hcb.write_bytes(Fixture().label("main").emit("init", 0, 0).emit("ret").finish())
            run(MODEL, ["trace", hcb, "--voices"], "expected one schedule voice mode")
            run(MODEL, ["schedule", hcb, "--voices", "--voice-pcm"], "expected one schedule voice mode")
            run(MODEL, ["schedule", hcb, "--voice-pcm", "--references"], "cannot include references")
            self.assertEqual(slot_cases.binary(MODEL, ["schedule", hcb, "--voice-pcm"],
                                               fixtures.frame_text([sample(1)]).encode()), b"")


class SignalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.out = signal_cases.predictions(MODEL)
        cls.evidence = read_json("signals")

    def test_signal_report(self):
        for key, actual in signal_cases.summary(self.out).items():
            self.assertEqual(self.evidence[key], actual)
        self.assertEqual(self.evidence["verified_profiles"], read_json("verification")["verified_profiles"])
        self.assertEqual(len(self.out), 32)

    def test_native_path(self):
        native = self.evidence["native"]
        self.assertEqual(native["window_values"], sum(1 << k for k in range(5, 13)))
        self.assertEqual(set(map(int, native["blocks"])), {1 << k for k in range(6, 14)})
        calls = {int(k): n for k, n in native["native_calls_rva"].items()}
        self.assertEqual(len(calls), 15)
        self.assertTrue(all(n > 0 for n in calls.values()))
        self.assertLessEqual(calls.keys(), {r["rva"] for r in read_json("core")})
        for rva in (0x13BF0, 0x12460, 0x13990):
            self.assertEqual(calls[rva], sum(native["blocks"].values()))
        self.assertEqual(calls[0x15E70]+calls[0x15FE0], calls[0x171B0])

    def test_mono_round(self):
        rows, pcm = self.out["mono_round"]
        self.assertEqual(self.evidence["native"]["rounding"],
                         dict(case="mono_round", rva=0x8112, samples=4359, index=3236,
                              before=628.5001220703125, after=629))
        self.assertEqual(rows[-1]["nonzero"], 4348)
        self.assertEqual(struct.unpack_from("<5h", pcm, 3235*2), (1102, 629, 94, -313, -504))
        self.assertEqual(pcm[4359*2:], bytes(176400-4359*2))

    def test_block_sizes(self):
        for k in range(6, 14):
            rows, pcm = self.out[f"n{1<<k}"]
            end = (5*(1<<k)+17)*4
            self.assertEqual(rows[-1]["totals"], [end, 176400])
            self.assertEqual(pcm[end:], bytes(176400-end))
            self.assertNotEqual(pcm[:end:4], pcm[2:end:4])

    def test_signed_range(self):
        hot = signal_cases.array("h", self.out["gain1"][1])
        self.assertEqual((hot.count(-32768), hot.count(32767)), (2718, 2445))
        weak = signal_cases.array("h", self.out["gain-8"][1])
        self.assertEqual((min(weak), max(weak)), (-217, 217))

    def test_channel_order_and_modes(self):
        for switch in (0, 1):
            for coupled in (0, 1):
                k = f"map{switch}{coupled}"
                # Same coefficients conveyed via separate or interleaved residue.
                self.assertEqual(self.out[k+"0"], self.out[k+"1"])
                self.assertNotEqual(self.out[k+"0"][1], self.out[f"map{switch}{1-coupled}0"][1])
                self.assertNotEqual(self.out[k+"0"][1], self.out[f"map{1-switch}{coupled}0"][1])

    def test_split_lock_loop(self):
        rows, pcm = self.out["cross"]
        self.assertIn(["unlock", 5600, 170800], rows[0]["calls"])
        once = self.out["once"][1]
        prefix, body = once[:1229*4], once[1229*4:35342*4]
        self.assertEqual(pcm, (prefix + body*4)[:len(pcm)])

    def test_loop_endpoint_and_offset(self):
        once = self.out["once"][1]
        self.assertEqual(self.out["tags"][1], once[:44100*4]+once[22050*4:44100*4]*4)
        self.assertEqual(self.out["open_end"][1], (once[:65536*4]+once[16384*4:65536*4]*2)[:529200])

    def test_multiple_rewinds(self):
        rows, pcm = self.out["mono_repeat"]
        self.assertEqual(pcm, (pcm[:65536]*9)[:len(pcm)])
        self.assertEqual(sum(call[0] == "seek" for r in rows for call in r["calls"]), 9)

    def test_lost_does_not_advance(self):
        rows, pcm = self.out["mid_loss"]
        self.assertEqual([r["totals"][1] for r in rows], [176400, 176400, 176400, 352800, 529200, 529200])
        self.assertEqual(pcm, self.out["once"][1][:len(pcm)])
        rows, pcm = self.out["drop"]
        self.assertTrue(all(r["totals"] == [0, 0] for r in rows[:5]))
        self.assertEqual(pcm, self.out["once"][1][:131072]+bytes(176400-131072))

    def test_pcm_guardrails(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"测量.ogg"
            path.write_bytes(signal_cases.build(4359, 44100, 1, ()))
            args = ["stream", path, "once"]
            run(MODEL, [*args, "--raw"], "expected --pcm", b"start 0 0 ok")
            run(MODEL, [*args, "--pcm"], "already stopped", b"start 0 0 ok\nstop\nstop")
            run(MODEL, [*args, "--pcm"], "invalid sound cursor", b"start 1 0 ok")

    def test_fixture_inputs(self):
        for kw in (dict(block=4095), dict(large=64), dict(paired=True), dict(coupled=True), dict(scale=4)):
            with self.assertRaises(ValueError):
                signal_cases.build(4097, 44100, 1, (), **kw)


class StreamTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows, cls.scripts = stream_cases.predictions(MODEL)

    def test_stream_report(self):
        evidence = read_json("streams")
        self.assertEqual(evidence["verified_profiles"], read_json("verification")["verified_profiles"])
        for k, expected in stream_cases.summary(self.rows, self.scripts).items():
            self.assertEqual(evidence[k], expected)
        hits = evidence["native_calls_rva"]
        self.assertEqual(len(hits), 19)
        self.assertTrue(all(n > 0 for n in hits.values()))
        self.assertLessEqual(set(map(int, hits)), {r["rva"] for r in read_json("core")})

    def test_stream_end_and_join(self):
        rows = self.rows["once"]
        self.assertEqual(rows[2]["stream"], [2, 529200, 1, 8192, 441000])
        self.assertEqual(rows[2]["totals"], [441000, 529200])
        self.assertEqual([r["status"] for r in rows], [3]*5+[0]*3)
        self.assertEqual([r["handle"] for r in rows], [1]*7+[0])
        self.assertEqual(rows[-2]["calls"], [["wait", 10]])
        self.assertEqual(rows[-1]["calls"], [["stop"], ["signal"], ["join", 5000], ["close"]])
        self.assertEqual(self.rows["skipped"][1]["calls"], [["wait", 10], ["cursor", 352796, 355000]])
        self.assertIn(["lock", 176400, 176400, 0], self.rows["skipped"][2]["calls"])

    def test_stream_loop_units(self):
        tags = self.rows["tags"][1]
        self.assertEqual([c[1] for c in tags["calls"] if c[0] == "seek"], [22050, 22050])
        self.assertEqual(tags["frame"], 44100)
        self.assertEqual(self.rows["lowercase"][0]["tags"], [0, 0])
        self.assertEqual(self.rows["duplicate"][0]["tags"], [16384, 49152])
        self.assertEqual(self.rows["none"][0]["frame"], 6280)
        self.assertEqual(self.rows["open_end"][1]["frame"], 39048)
        self.assertEqual(self.rows["once_tags"][1]["frame"], 65536)

    def test_stream_split_and_short_read(self):
        r = self.rows["edge"][0]
        self.assertEqual(r["stream"], [2, 170800, 1, 696000, 716384])
        self.assertEqual(r["calls"][6:10], [["read", 5600], ["read", 10784],
                                           ["zero", 10784, 160016], ["unlock", 5600, 170800]])
        self.assertEqual(self.rows["edge"][2]["status"], 0)
        self.assertEqual(self.rows["partial"][0]["calls"][6:9],
                         [["read", 4096], ["zero", 704096, 1504], ["zero", 0, 170800]])
        self.assertEqual(self.rows["wrapped"][1]["stream"][-1], 722736)

    def test_stream_recovery(self):
        rows = self.rows["mid_loss"]
        self.assertEqual([r["stream"][0] for r in rows[:4]], [2, 1, 1, 2])
        self.assertEqual(rows[2]["calls"], [["wait", 10], ["restore", 0x88780096]])
        self.assertEqual(rows[3]["calls"][1:3], [["restore", 0], ["cursor", 4096, 20480]])
        self.assertEqual(self.rows["drop"][4]["totals"], [0, 0])
        self.assertEqual(self.rows["drop"][5]["totals"], [131072, 176400])

    def test_stream_scheduler(self):
        states = {k: [r["effect"] for r in rows if r.get("native") == "AudioState"]
                  for k, rows in self.scripts.items()}
        self.assertTrue(all(row[0] == 36 and row[12] == 2 for rows in states.values() for row in rows[:-1]))
        self.assertEqual([s[19] for s in states["end"]], [3, 3, 3, 0, 0, 0, 0])
        self.assertEqual([s[19] for s in states["fade"]], [3, 3, 3, 3, 3, 0, 0])
        self.assertEqual([s[19] for s in states["replay"]], [3, 3, 3, 0, 3, 3, 0])
        self.assertEqual([s[20] for s in states["fade"][:6]], [-10000, -903, 0, 0, -374, -10000])
        self.assertTrue(all(rows[-1][-6:] == [0]*6 for rows in states.values()))

    def test_stream_guardrails(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"voice.ogg"
            path.write_bytes(stream_cases.blank(4096))
            for lines, error in [(b"", "empty stream"), (b"tick 0 0 ok", "expected stream"),
                                 (b"stop", "expected start"), (b"start 0 2 ok", "invalid sound cursor"),
                                 (b"start 0 705600 ok", "invalid sound cursor"),
                                 (b"start 0 0 ok\nstop\nstop", "already stopped"),
                                 (b"start 0 0 none", "stream response")]:
                run(MODEL, ["stream", path, "once"], error, lines)
            for tags, error in [(("LOOPSTART=4096",), "invalid Vorbis loop"),
                                (("LOOPEND=1024", "LOOPSTART=1024"), "invalid Vorbis loop"),
                                (("LOOPSTART=-1",), "invalid loop point")]:
                path.write_bytes(stream_cases.blank(4096, tags=tags))
                run(MODEL, ["stream", path, "loop"], error, b"start 0 0 ok")
            data, opts, _ = stream_cases.script()
            opts["frames"][0] += ("Voice", 36, 0, 0, "ok")
            trace(MODEL, data, expected_error="expected a streaming voice", **opts)


class WindowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = window_cases.predictions(MODEL)

    def test_window_report(self):
        from fixtures import window_header
        self.assertEqual((ROOT/"tests"/"window_stage.hpp").read_text(encoding="ascii"), window_header())
        expected = read_json("window")
        for k, v in window_cases.summary(self.rows).items():
            self.assertEqual(v, expected[k], k)
        self.assertEqual(expected["verified_profiles"], read_json("verification")["verified_profiles"])
        hw = read_json("hardware")["probe"]["uhd-window"]["frames"]
        frames, mode, resets = [], 0, 0
        for row in self.rows["native"]:
            for cmd in row["calls"]:
                if cmd[0] == "present":
                    frames.append([row["variables"][0][1], mode, resets])
                if cmd[0] == "reset":
                    resets += 1
                    mode = row["modes"][0]
        self.assertEqual(frames, [f[:3] for f in hw])

    def test_modes_committed_after_present(self):
        rows = self.rows["fit"]
        self.assertEqual(rows[1]["calls"], [["peek",1], ["accelerator",1], ["dispatch",101,273],
                                           ["dispatch",101,260], ["default",101,260]])
        self.assertEqual(rows[2]["modes"][:3], [0,1,0])
        names = [cmd[0] for cmd in rows[3]["calls"]]
        self.assertLess(names.index("present"), names.index("reset"))
        self.assertEqual(rows[3]["output"], [2560,1440,0,80])
        self.assertIn(["view",3840,2160], rows[4]["calls"])
        self.assertIn(["view",2560,1440], rows[4]["calls"])
        self.assertIn(["present",1], rows[4]["calls"])
        self.assertEqual(self.rows["native"][2]["output"], [3840,2160,0,0])
        self.assertEqual(self.rows["exclusive"][0]["modes"][:3], [2,2,2])
        self.assertEqual(self.rows["unmatched"][0]["modes"][:3], [0,0,0])
        self.assertEqual(self.rows["odd"][2]["bounds"], [1296,761]*2)
        self.assertEqual(self.rows["commands"][11]["modes"][:3], [0,1,0])

    def test_activation_and_paint(self):
        rows = self.rows["focus"]
        self.assertIn(["track",2], rows[0]["calls"])
        self.assertNotIn(["track",2], rows[1]["calls"])
        self.assertEqual(rows[9]["state"][:4], [0,0,0,1])
        self.assertFalse(rows[9]["queue"])
        self.assertEqual(rows[9]["input"][6], -120)
        self.assertEqual(rows[10]["calls"], [["peek",0],["Sleep",10]])
        self.assertIn(["present",0], rows[11]["calls"])
        self.assertNotIn(["poll"], rows[11]["calls"])
        self.assertEqual(rows[11]["variables"], rows[9]["variables"])
        self.assertEqual(rows[12]["state"][3], 0)
        self.assertEqual(rows[13]["state"][:2], [1,1])
        for case in ("background", "overlay", "hold"):
            self.assertIn([0,1], [r["state"][:2] for r in self.rows[case]])
        self.assertEqual(self.rows["boolean"][1]["state"][:2], [0,0])
        self.assertEqual(self.rows["retain"][1]["modes"][:3], [1,1,1])
        self.assertEqual(self.rows["exclusive"][2]["modes"][:3], [0,0,0])

    def test_ring_and_projection(self):
        self.assertEqual(len(self.rows["ring"][0]["queue"]), 63)
        self.assertEqual(self.rows["ring"][2]["input"][-2:], [1,0])
        self.assertEqual(self.rows["mouse_down"][2]["queue"], [[4,1,50,50]])
        self.assertEqual(self.rows["mouse_up"][5]["queue"][-1], [5,0,-1,-2])
        self.assertEqual(self.rows["keys"][9]["variables"][2], [2,120])
        self.assertEqual(self.rows["keys"][10]["variables"][2], [2,0])

    def test_close_is_consumed_once(self):
        rows = self.rows["defer"]
        self.assertIn(["OpenIcon",101], rows[2]["calls"])
        self.assertEqual(rows[3]["modes"][6], 1)
        self.assertEqual([rows[i]["variables"][1][0] for i in (4,5,7)], [1,0,1])
        self.assertEqual([rows[i]["variables"][7][0] for i in (4,5,7)], [0,0,0])
        self.assertEqual(rows[4]["modes"][6], 0)
        self.assertEqual(self.rows["close"][6]["modes"][3], 1)
        self.assertEqual(rows[-1]["state"][-1], 1)
        self.assertEqual(self.rows["exit"][-1]["state"][-1], 2)
        self.assertIn(["GetWindowPlacement",101], self.rows["exit"][-1]["calls"])
        self.assertNotIn(["GetWindowPlacement",101], self.rows["exit_fit"][-1]["calls"])

    def test_clock_and_loading(self):
        rows = self.rows["loading"]
        self.assertEqual(rows[1]["state"][5], 10)
        self.assertNotIn(["clock",1250], rows[1]["calls"])
        self.assertEqual(rows[1]["sound"], [1,3,-10000])
        self.assertEqual(rows[4]["sound"], [1,3,-2096])
        self.assertEqual(rows[1]["variables"], rows[4]["variables"])
        self.assertEqual(rows[9]["state"][5], 30)
        self.assertEqual(rows[9]["sound"], [2,3,-10000])
        self.assertEqual(rows[10]["variables"][6], [2,72])
        self.assertEqual(self.rows["loose"][1]["state"][5], 3)

    def test_delayed_recovery(self):
        rows = self.rows["loss"]
        self.assertIn(["delay",10], rows[2]["calls"])
        self.assertEqual(rows[6]["targets"], [0,0,0])
        self.assertIn(["delay",100], rows[6]["calls"])
        self.assertEqual(rows[7]["variables"][2], [2,120])
        self.assertEqual(rows[7]["targets"], [6,7,8])
        self.assertEqual(self.rows["failed_reset"][1]["modes"][:3], [0,1,1])
        self.assertNotIn(["copy",3,[],4,[],1], self.rows["present"][0]["calls"])

    def test_window_guardrails(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"window.hcb"
            path.write_bytes(window_cases.window_loop())
            for sample, error in [(b"", "empty window"), (b"quit\nidle 0 0 0\n", "after window"),
                                  (b"parent 256 256 0", "invalid key"), (b"idle -1 0 0", "expected idle"),
                                  (b"child 0x200 0 0 alt", "invalid message option"),
                                  (b"parent 1 0 4294967296", "invalid message word"),
                                  (b"idle 4 5 6 ok driver lost", "unsupported window device"),
                                  (b"idle 1 0 0 recover invalid ok\nchild 15 0 0", "without render targets")]:
                run(MODEL, ["pump",path,"1920x1080","2560x1440"], error, stdin=sample)


class IdleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = idle_cases.predictions(MODEL)

    def test_reference(self):
        data = read_json("idle")
        for key,value in idle_cases.summary(self.rows).items():
            self.assertEqual(data[key],value,key)
        self.assertEqual(data["verified_profiles"], read_json("verification")["verified_profiles"])

    def test_resume_input_and_clock(self):
        rows = self.rows["resume"]
        for i in (5,6,7):
            self.assertEqual(rows[i]["queue"], [[7,0,0,0]])
        self.assertEqual(rows[5]["input"][5:7], [128,120])
        self.assertEqual(rows[6]["input"][:10], [128,0,0,0,0,0,0,1,9,10])
        self.assertEqual(rows[7]["input"][8:10], [212,213])
        self.assertEqual(rows[7]["variables"][4], [2,132])
        self.assertEqual([self.rows[n][6]["state"][5] for n in ("resume","baseline","stack")],
                         [55,47,26])
        self.assertNotIn(["poll"],rows[6]["calls"])
        self.assertEqual([c for c in rows[6]["calls"] if c[0]=="clock"], [["clock",55]])

    def test_clock_order(self):
        def read(name,i):
            r = self.rows[name][i]
            return r["state"][5], [c[1] for c in r["calls"] if c[0]=="clock"]
        self.assertEqual(read("resume",2), (20,[0,2,22]))
        self.assertEqual(read("defer",2), (30,[0,30]))
        self.assertEqual(read("defer",4), (7,[0,33,40]))
        self.assertEqual(read("resource",2), (14,[0,8]))
        self.assertEqual(read("graphic",3), (0,[0]))
        self.assertEqual(read("graphic",7), (0,[]))
        self.assertEqual(read("graphic",8), (66,[0,66]))

    def test_repaint_and_reset(self):
        r = self.rows["switch"]
        self.assertEqual([r[i]["targets"][0] for i in (1,4,5,14)], [3,13,13,22])
        self.assertEqual(r[5]["checkpoint"],[1,1,1,1])
        for row in r[6:14]:
            self.assertEqual(row["checkpoint"],[1,1,1,1])
            self.assertEqual(row["graph_updates"],[])
        self.assertEqual(r[14]["checkpoint"],[1,1,0,0])
        d = self.rows["device"]
        self.assertEqual(d[3]["state"][4:6],[0,13])
        self.assertEqual(d[4]["targets"],[9,10,11])
        self.assertIn(["present",0],d[5]["calls"])

    def test_thumbnail_release_order(self):
        r = self.rows["resume"][2]
        index = r["calls"].index(["read",9,2])
        self.assertEqual(r["calls"][index+1:index+10],
                         [["release",2,1]] + [["release",h,s] for h in (9,8,7,6) for s in (1,0)])

    def test_invalid_timing(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"timer.hcb"
            path.write_bytes(idle_cases.scene())
            for term in ("0 2","-1 0","1 -1","2 0","1"):
                run(MODEL,["pump",path,"640x480","960x720"],"expected time",
                    stdin=("idle 1 0 0 time "+term).encode())


class SessionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.runs = sessions.trials(MODEL)
        cls.report = sessions.report(cls.runs)

    def test_original_sessions(self):
        results = read_json("sessions")
        for key,values in self.report.items():
            self.assertEqual(values, results[key],key)
        self.assertEqual(results["verified_profiles"],read_json("verification")["verified_profiles"])

    def test_mode_switch_before_first_sweep(self):
        fit = self.runs["focus_fit"]
        self.assertEqual(fit.initial["startup"],dict(mode=1,option=1,exit=1,cursor=1,font=2,
                                                     thumbnail=[96,72]))
        self.assertEqual(fit.initial["calls"][0],["window",0,80,2560,1440])
        self.assertEqual(fit.initial["calls"][7],["reset",2560,1440,0,1])
        self.assertEqual(fit.rows[0]["modes"][:4],[1,1,1,1])
        self.assertEqual(fit.rows[0]["targets"],[6,7,8])
        window = self.runs["focus_window"]
        self.assertEqual(window.initial["calls"],[])
        self.assertEqual(window.rows[0]["targets"],[3,4,5])

    def test_system_color_integer_and_byte(self):
        def first(name):
            return self.report["cases"]["focus_"+name]["colors"][0]
        self.assertEqual(first("fit"),0xff2ac484)
        self.assertEqual(first("allow"),first("fit"))
        self.assertEqual(first("typed"),0xff000000)

    def test_background_gate(self):
        for name,allowed in (("fit",0),("window",0),("allow",1),("typed",0)):
            rows = self.runs["focus_"+name].rows
            self.assertEqual(rows[3]["state"][4],allowed)
            self.assertEqual(rows[3]["variables"][0],[2,1+allowed])
            self.assertEqual(rows[5]["state"][4],1)
            self.assertEqual(rows[3]["modes"][:3],[0,0,0])

    def test_quit_between_request_and_reset(self):
        pending = self.runs["pending"]
        self.assertEqual(pending.rows[-1]["modes"][:4],[1,0,1,1])
        self.assertEqual(pending.closed[256],0)
        self.assertEqual(self.runs["accepted"].closed[256],1)
        self.assertEqual(self.runs["exit"].rows[-1]["state"][-1],2)

    def test_save_before_first_draw(self):
        trial = self.runs["reload"]
        names = [c[0] for c in trial.rows[0]["calls"]]
        self.assertLess(names.index("read"),names.index("begin"))
        self.assertEqual(trial.rows[2]["checkpoint"][:3],[1,1,1])
        self.assertEqual(trial.saved[44],42)
        self.assertEqual(trial.closed[44],224)
        self.assertEqual(self.runs["next"].previous,trial.closed)

    def test_slot_restores_position_only(self):
        def tile(row):
            return [c for c in row["calls"] if c[0]=="solid"][-1][1]
        rows = self.runs["reload"].rows
        x,y,_,_,color = tile(rows[0])
        self.assertEqual((x,y,color),(215.5,131.5,0xff2ac484))
        self.assertEqual(tile(rows[2])[:2],[23.5,39.5])
        self.assertEqual(tile(rows[3])[:2],[x,y])
        self.assertEqual(tile(rows[3])[-1],0xffe05930)

    def test_offline_hardware_summary(self):
        gpu = read_json("session_gpu")
        count = gpu["total"]
        self.assertEqual(set(gpu["cases"]),set(self.runs))
        for key in ("bytes","steps","sweeps","frames"):
            self.assertEqual(count[key],self.report["per_image"][key])
        self.assertEqual(count["pixels"],count["captures"]*3840*2160)
        reads = gpu["cases"]
        self.assertEqual(reads["reload"]["pixels"]["1"],reads["native"]["pixels"]["1"])
        self.assertEqual(reads["reload"]["pixels"]["4"],reads["next"]["pixels"]["1"])

    def test_window_settings_validation(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"scene.hcb"
            path.write_bytes(sessions.scene())
            invalid = Path(tmp)/"truncated.bin"
            invalid.write_bytes(self.runs["fit"].closed[:-20])
            for options,msg in ((["--fresh","--settings",invalid],"one startup"),
                                (["--settings",invalid],"truncated"),
                                (["--settings"],"missing settings"),
                                (["--last-save"],"requires"),
                                (["--settings-export","--last-save"],"no successful")):
                run(MODEL,["pump",path,"1920x1080","2560x1600",*options],
                    expected_error=msg,stdin=b"quit\n")
            run(MODEL,["play",path,"--replay=2560x1600","--settings-export","--bmp=1"],
                expected_error="BMP or settings",stdin=b"quit\n")


class FilmTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = films.predictions(MODEL)
        cls.gpu = read_json("film_gpu")
        cls.ref = read_json("films")

    def test_exe_traces(self):
        report = films.summary(self.data)
        for k,v in report.items():
            self.assertEqual(v,self.ref[k])
        self.assertEqual(len(set(self.ref["verified_profiles"])),7)
        n = report["per_image"]
        seen = self.ref["checks"]
        self.assertEqual(n["pixels"],seen["pixels"])
        self.assertEqual(n["samples"],seen["sites"]["0x00421C90"])
        self.assertEqual(n["textures"],seen["sites"]["0x00421F50"])
        self.assertEqual(n["completed"],seen["sites"]["0x004222D7"])
        self.assertEqual(n["seeks"],seen["sites"]["0x004222B7"])
        self.assertEqual((n["uhd"],n["loads"]),(6,1))

    def test_gpu_profiles(self):
        profiles = self.gpu["cases"]
        self.assertEqual(set(profiles),set(self.data)-{"device"})
        for key,g in profiles.items():
            n = self.ref["cases"][key]["counts"]
            self.assertEqual([g["frames"],g["steps"],g["resets"]],[n["presents"],n["steps"],n["resets"]])
            self.assertEqual(len(g["back"]),g["frames"])
            self.assertEqual(sum(w*h for j,(w,h) in enumerate(g["back"],1) if str(j) in g["captures"]),
                             g["pixels"])
        self.assertEqual(self.gpu["total"]["captures"],sum(len(g["captures"]) for g in profiles.values()))
        self.assertEqual(self.gpu["total"]["pixels"],sum(g["pixels"] for g in profiles.values()))
        self.assertEqual(profiles["align"]["back"],[list(films.UHD)]*7)
        self.assertEqual(profiles["native"]["back"][3:5],[[2560,1440]]*2)
        for n,sha in profiles["native"]["captures"].items():
            self.assertEqual(profiles["align"]["captures"][n],sha)
        self.assertEqual(len(set(profiles["align"]["captures"].values())),3)

    def test_pending_first_sample(self):
        a,b,c,d = self.data["hold"][:4]
        self.assertEqual([r["film"][0] for r in (a,b,c,d)],[0,1,1,1])
        self.assertEqual([["texture",6] in r["calls"] for r in (a,b,c,d)],[False,False,True,True])
        self.assertEqual([r["variables"][0][0] for r in (a,b,c,d)],[0,0,0,1])
        self.assertIn(["movie_pixels",6,31,17,96,405996946],b["calls"])
        quad, = [e for e in c["calls"] if e[0]=="draw"]
        self.assertEqual([pt[-1] for pt in quad[1:]],[1,1,0,0])

    def test_background_paints(self):
        previous,sleep,paint,_,resume = self.data["hold"][4:9]
        self.assertEqual(sleep["film"],previous["film"])
        self.assertEqual(sleep["state"][4],0)
        self.assertEqual(paint["state"][4],0)
        self.assertEqual(paint["film"][:4],[1,0,0,1])
        self.assertEqual(paint["film"][7:9],[1,0])
        self.assertEqual(paint["variables"][1],[0,0])
        self.assertIn(["texture",6],paint["calls"])
        self.assertEqual(resume["variables"][1],[1,0])

    def test_restart_and_replacement(self):
        rows = self.data["replace"]
        self.assertEqual(rows[3]["film"][:7],[0,0,0,0,2,1,1])
        self.assertEqual(rows[4]["film"][4:],[3,2,1,0,0,-665,1])
        self.assertIn(["movie_texture",7,42,13,22,1],rows[4]["calls"])
        self.assertEqual(rows[7]["film"][7:],[1,1,-665,0])
        self.assertEqual(rows[9]["film"][:7],[0,0,0,0,3,2,2])
        self.assertEqual(rows[-1]["film"][4:7],[4,3,2])

    def test_slot_reopens_graph(self):
        rows = self.data["restore"]
        self.assertEqual(rows[3]["checkpoint"][:3],[1,1,1])
        self.assertEqual(rows[3]["film"][:7],[0,1,1,1,2,2,1])
        self.assertIn(["movie_texture",11,31,17,22,1],rows[4]["calls"])
        self.assertNotIn(["texture",11],rows[4]["calls"])
        self.assertIn(["texture",11],rows[5]["calls"])
        self.assertEqual(rows[5]["checkpoint"][:3],[1,1,0])

    def test_reset_keeps_surface(self):
        rows = self.data["device"]
        self.assertEqual(rows[0]["film"],rows[1]["film"])
        self.assertFalse(any(c[0]=="present" for c in rows[1]["calls"]))
        self.assertEqual(sum(c[0]=="reset" for r in rows for c in r["calls"]),2)
        self.assertEqual(sum(c[0]=="movie_texture" for r in rows for c in r["calls"]),1)
        self.assertTrue(all(["texture",6] in r["calls"] for r in rows[2:8]))

    def test_automatic_sequence(self):
        rows = self.data["automatic"]
        self.assertEqual([r["film"][-1] for r in rows],[1,2,3,0,0,0,1,1,2,3,0,1,1])
        self.assertEqual(rows[-1]["film"][7:9],[2,2])
        with TemporaryDirectory() as tmp:
            script,opts = films.prepare(Path(tmp),films.cases()["automatic"])
            steps = fixtures.frame_text([sample(10,client=(640,480))]*5).encode("ascii")
            plans = run(MODEL,["sequence",script,"960x760","studio",*opts],stdin=steps)
            keys = ("texture","movie_texture","movie_pixels")
            keep = lambda r: [c for c in r["calls"] if c[0] in keys]
            self.assertEqual(list(map(keep,plans)),[keep(rows[j]) for j in (0,1,2,3,6)])
            single, = run(MODEL,["scene",script,"960x760","studio",*opts])
            self.assertEqual(keep(plans[0]),keep(single))

    def test_bad_movie_inputs(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)
            script,opts = films.prepare(path,films.cases()["automatic"])
            file = path/"clip.bgr"
            pump = ["pump",script,"640x480","960x760"]
            def bad(args,message):
                run(MODEL,[*pump,*args],expected_error=message,
                    stdin=films.messages([films.idle()]*4))
            bad(["--movie-rgb","clip"],"expected --movie-rgb")
            bad(["--movie-events","clip","1"],"matching RGB24")
            bad([*opts,"--movie-events","x","0"],"matching RGB24")
            bad([*opts,*opts],"duplicate movie")
            bad([*opts,"--movie-events","clip","1111"],"exceeds RGB24")
            bad(["--movie-rgb","clip","31x16",file],"complete RGB24")
            run(MODEL,["trace",script,*opts],expected_error="require a renderer")
            run(MODEL,["scene",script,"960x760","studio","movie=32x15",*opts],
                expected_error="single movie source")
            file.write_bytes(b"x"*(4*10001))
            bad(["--movie-rgb","clip","1x1",file],"complete RGB24")
            file.write_bytes(b"")
            bad(opts,"unsupported input length")


class TimedMovieTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db=read_json("wmv")
        cls.gpu=read_json("wmv_gpu")
        cls.cases=timed_movies.cases()
        cls.rows={name:timed_movies.predict(MODEL,*test) for name,test in cls.cases.items()}

    def test_media_types(self):
        outputs=movie_types.predictions(MODEL)
        self.assertEqual(movie_types.summary(outputs),self.db["types"])
        self.assertEqual([k for k,v in outputs.items() if v==0],["rgb24"])
        self.assertEqual(outputs["null"],0x80004003)
        self.assertEqual(outputs["unknown"],0x80070057)
        for i in range(48):
            self.assertEqual(outputs[f"field_{i}"],0x80004005 if i<32 else 0x80070057)

    def test_invalid_guid_input(self):
        for data,error in [(b"","expected a movie type"),(b"0"*95,"16-byte GUIDs"),
                           (b"G0"*48,"invalid GUID bytes")]:
            run(MODEL,["movie-types"],stdin=data,expected_error=error)

    def test_media_dispatch(self):
        life=self.db["native"]["lifecycle"]
        self.assertEqual(life["slots"],{"check":[176,0x21EE0],"format":[144,0x21F50],"sample":[172,0x21C90]})
        self.assertEqual(life["status"],dict(missing="0x80004003",unbound="0x8000FFFF",
                                              format="0x00000000",sample="0x00000000"))
        self.assertEqual(life["hits"]["check"],self.db["types"]["count"]+1)
        for stage in ("create","base","close","texture_release","destroy"):
            self.assertEqual(life["hits"][stage],1)

    def test_timed_traces(self):
        for name,(_case,draws) in self.cases.items():
            report=timed_movies.summary(draws,self.rows[name])
            self.assertEqual(report,self.db["raw"][name])
            for key in ("steps","samples","uploads","clock","visible","seeks","ends"):
                self.assertEqual(report[key],self.db["decoded"][name][key])
        self.assertEqual(len(set(self.db["verified_profiles"])),7)

    def test_completion_and_seek(self):
        pace=self.rows["pace"]
        self.assertEqual(pace[-4]["film"][:4],[1,1,0,1])
        self.assertEqual(pace[-3]["film"][:4],[1,0,0,1])
        self.assertEqual(pace[-3]["film"][-1],12)
        skip=self.rows["skip"]
        self.assertEqual(skip[9]["film"][7:],[1,1,0,0])
        self.assertEqual(skip[10]["film"][-1],1)
        self.assertEqual([r["film"][-1] for r in skip[:7]],[1,1,1,4,4,4,9])

    def test_overwritten_samples(self):
        expected=[None,0,0,3,8,8,11,0,0,0,1,1,2]
        self.assertEqual([d.visible for d in self.cases["skip"][1]],expected)
        seen=self.db["native"]["per_image"]
        self.assertEqual((seen["samples"],seen["overwritten"]),(27,8))
        self.assertEqual(sum(c[0]=="movie_pixels" for row in self.rows.values()
                             for r in row for c in r["calls"]),seen["samples"]-seen["overwritten"])

    def test_delayed_first_sample(self):
        case,_=self.cases["pace"]
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),case)
            Path(opts[-1]).write_text(" ".join(str(t+400000) for t in timed_movies.TIMES),encoding="ascii")
            rows=run(MODEL,["pump",script,"640x480","960x760",*opts],stdin=films.messages(case.steps))
            self.assertEqual([r["film"][-1] for r in rows[:3]],[0,1,1])
            self.assertEqual([["texture",6] in r["calls"] for r in rows[:3]],[False,False,True])

    def test_variable_timestamps(self):
        case,_=self.cases["pace"]
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),case)
            Path(opts[-1]).write_text("0 100 200 400000 400001 500000 600000 700000 800000 "
                                     "900000 1000000 1100000 1200000",encoding="ascii")
            rows=run(MODEL,["pump",script,"640x480","960x760",*opts],stdin=films.messages(case.steps))
            self.assertEqual([r["film"][-1] for r in rows[:6]],[1,4,4,10,10,11])
            self.assertEqual(rows[-1]["film"][7],1)

    def test_reject_bad_timestamps(self):
        case,_=self.cases["pace"]
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),case)
            cmd=["pump",script,"640x480","960x760"]
            for data,msg in [("3","increasing"),("0 0","increasing"),("5 2","increasing"),
                             ("2 3","do not match"),("0 864000000001","increasing"),
                             ("x","invalid movie timestamp"),("-1 2","increasing")]:
                Path(opts[-1]).write_text(data,encoding="ascii")
                run(MODEL,[*cmd,*opts],stdin=b"",expected_error=msg)
            opts=timed_movies.prepare(Path(tmp),case)[1]
            run(MODEL,[*cmd,*opts,*opts[-3:]],stdin=b"",expected_error="duplicate")
            run(MODEL,[*cmd,*opts,"--movie-events","clip","1"],stdin=b"",expected_error="timestamps or events")
            run(MODEL,[*cmd,*opts[-3:]],stdin=b"",expected_error="do not match")

    def test_movie_times_without_source(self):
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),self.cases["pace"][0])
            for cmd in ("scene","sequence"):
                run(MODEL,[cmd,script,"640x480",*opts[-3:]],stdin=b"",expected_error="do not match")

    def test_movie_sequence_clock(self):
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),self.cases["pace"][0])
            ticks=[90,10,90,50,175,0,75,800]
            data="".join(f"{n} 0 0 0 0 0 640 480 1 0\n" for n in ticks).encode()
            rows=run(MODEL,["sequence",script,"640x480",*opts],stdin=data)
            # The movie opens during the first tick. The 90 ms preceding
            # that opening must not count towards the video clock.
            def updates(items):
                return [next((c[-1] for c in r["calls"] if c[0]=="movie_pixels"),None) for r in items]
            self.assertEqual([v is not None for v in updates(rows)],
                             [True,False,True,False,True,False,True,True])
            reference=[x for x in updates(self.rows["pace"]) if x is not None]
            self.assertEqual([v for v in updates(rows) if v is not None],
                             [reference[i] for i in (0,1,3,4,11)])

    def test_clocked_save_restore(self):
        with TemporaryDirectory() as tmp:
            script,opts=timed_movies.prepare(Path(tmp),self.cases["pace"][0])
            restore=films.cases()["restore"]
            script.write_bytes(restore.script)
            steps=[films.idle(100) if s[0]=="idle" else s for s in restore.steps]
            rows=run(MODEL,["pump",script,"640x480","960x760",*opts],stdin=films.messages(steps))
            self.assertEqual([row["film"][-1] for row in rows],[1,2,3,0,2,2,3,4,4,5,5])
            self.assertEqual(rows[3]["film"][:7],[0,1,1,1,2,2,1])
            self.assertEqual(rows[-1]["variables"][2],[2,7])

    def test_uhd_video(self):
        data=read_json("wmv_uhd")
        gpu=read_json("wmv_stream_gpu")["uhd"]
        self.assertEqual(len(set(data["verified_profiles"])),7)
        self.assertEqual(data["source"],gpu["source"])
        self.assertEqual(data["native"],dict(presents=9,samples=7,textures=1,seeks=1,pixels=3840*2160*7))
        self.assertEqual(data["playback"]["visible"],[None,0,1,2,3,4,5,5,0])
        self.assertEqual(gpu["native"]["captures"],gpu["align"]["captures"])
        self.assertEqual(gpu["native"]["pixels"]+gpu["align"]["pixels"],3840*2160*18)

    def test_stream_storage(self):
        for mode,report in read_json("wmv_stream_gpu").items():
            source=report["source"]
            w,h=source["size"]
            n=len(source["starts"])
            self.assertEqual(source["bytes"],w*h*3*n)
            self.assertEqual(source["duration"],n*1000000)
            self.assertGreater(source["bytes"],64<<20)
            self.assertEqual(report["interrupt"]["frames"],11)
            for kind in (("native","align") if mode=="uhd" else ("native",)):
                series=report[kind]
                self.assertEqual(series["video"],dict(received=n+1,overwritten=0,complete=1,seeks=1))
                self.assertEqual(series["cache"],w*h*3*3)
                self.assertEqual(series["frames"],n+3)
                self.assertEqual(series["pixels"],len(series["captures"])*w*h)

    def test_wmv_probe_records(self):
        self.assertEqual(self.gpu["wmv"],self.db["wmv"])
        n=self.db["native"]["per_image"]
        self.assertEqual(n["pixels"],n["samples"]*160*96)
        self.assertEqual(self.gpu["total"]["frames"],n["presents"])
        self.assertEqual(self.gpu["total"]["pixels"],n["presents"]*640*480)
        for name,g in self.gpu["cases"].items():
            expected=self.db["decoded"][name]
            self.assertEqual(len(g["captures"]),expected["frames"])
            self.assertEqual(g["video"]["received"],expected["samples"])
            self.assertEqual(g["video"]["overwritten"],expected["samples"]-expected["uploads"])
            self.assertEqual(len(set(g["captures"])),len(set(expected["visible"])))
        self.assertEqual(self.gpu["live"],dict(complete=1,received=12,seeks=0))

    def test_binary_options(self):
        run(MODEL,["wmv","unused","--rgb=0"],expected_error="one-based")
        run(MODEL,["wmv","unused","--bad"],expected_error="expected --rgb")
        if sys.platform=="win32":
            with TemporaryDirectory() as tmp:
                wrong=Path(tmp)/"clip.wmv"
                wrong.write_bytes(b"plain text"*5)
                run(MODEL,["wmv",wrong],expected_error="WMV/ASF header")


class PlayerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.chart = slider.trial()
        cls.data = read_json("slider")
        cls.player = read_json("player")
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.hcb"
            p.write_bytes(cls.chart.script)
            p.with_suffix(".bin").write_bytes(cls.chart.mounts[0][2])
            args = ["pump",p,"1920x1080","2560x1600","--bin","art",p.with_suffix(".bin"),
                    "--graph-pixels"]
            cls.rows = run(MODEL,args,stdin=slider.messages(cls.chart.steps))

    def test_slider(self):
        self.assertEqual(digest(self.rows),self.data["digest"])
        self.assertEqual(self.data["verified_profiles"],read_json("verification")["verified_profiles"])
        self.assertEqual(sum(len(r["calls"]) for r in self.rows),self.data["records"])
        self.assertEqual(self.data["checks"]["resumes"],1)
        self.assertEqual(self.rows[-1]["state"][-1],2)

    def test_keys_and_pointer(self):
        at = lambda i:self.rows[i-1]["variables"][0][1]
        self.assertEqual([at(k) for k in [2,4,8,12,16,17,25,32,38]],
                         [1408,96,1824,1792,432,256,288,256,1687])
        self.assertEqual(self.rows[37]["input"][8:10],[1687,840])
        self.assertEqual(self.rows[31]["checkpoint"],[1,1,1,1])
        self.assertEqual(self.rows[33]["checkpoint"],[1,1,0,0])

    def test_slider_draws(self):
        full = self.rows[7]["calls"]
        half = self.rows[3]["calls"]
        draws = lambda seq: sum(c[0]=="draw" for c in seq)
        self.assertEqual(draws(full)-draws(half),42)
        self.assertEqual(len(self.rows[0]["graph_updates"]),0)
        self.assertEqual([c["size"] for c in self.rows[1]["graph_updates"] if c["action"]=="bgr"],
                         [[768,768],[1536,1536],[736,72],[1472,144]])

    def test_replay_structure(self):
        gpu = self.player
        self.assertEqual(set(gpu["tests"]),set(idle_cases.cases())|{"slider"})
        for key,value in gpu["total"].items():
            self.assertEqual(sum(t[key] for t in gpu["tests"].values()),value)
        chart = gpu["tests"]["slider"]
        self.assertEqual(chart["steps"],len(self.chart.steps))
        self.assertEqual(chart["frames"],self.data["frames"])
        self.assertEqual(chart["paints"],2)
        self.assertEqual(chart["resets"],2)

    def test_gpu_evidence(self):
        chart = self.player["tests"]["slider"]
        self.assertEqual(chart["captures"]["9"],chart["captures"]["18"])
        self.assertNotEqual(chart["captures"]["2"],chart["captures"]["4"])
        self.assertEqual(chart["compared"],4*read_json("plate")["tested"])
        self.assertEqual(chart["rgb"][12],chart["rgb"][16])
        self.assertEqual(chart["rgb"][17],chart["rgb"][10])
        self.assertGreater(chart["layers"][17],0)
        self.assertEqual(self.player["clock"]["rgb"],read_json("plate")["paths"]["aligned"]["back_rgb32"])

    def test_coarse_reference(self):
        raw = plate.grating()
        small = slider.half(raw,*plate.STRIP[2:])
        self.assertEqual(len(small)*4,len(raw))
        self.assertEqual(small[1:3*160:3],bytes([123])*160)

    def test_invalid_player_options_before_window_creation(self):
        with TemporaryDirectory() as tmp:
            p = Path(tmp)/"test.hcb"
            p.write_bytes(idle_cases.scene())
            for args,reason in [(["--hidden=0"],"expected 1..10000"),
                                (["--hidden=1","--replay=640x480"],"choose one hidden mode"),
                                (["--replay=9999x1080"],"replay monitor too large"),
                                (["--bmp=2"],"--bmp needs"),(["align-2x"],"needs 1080p"),
                                (["--movie-events"],"expected --movie-events")]:
                run(MODEL,["play",p,*args],reason)


class GraphFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = gcases.sequence(MODEL,14)
        cls.stats = read_json("graph_render")

    def test_script_sources(self):
        self.assertEqual((ROOT/"tests/graph_stage.hpp").read_text(encoding="ascii"), gcases.native_header())
        self.assertEqual(self.stats["verified_profiles"], read_json("verification")["verified_profiles"])
        self.assertEqual(len(self.rows), len(gcases.TICKS))

    def test_operation_order_and_revisions(self):
        expected = [
            ["bgr","bgra"], [], ["tint"], ["parts","parts"], ["parts"], ["parts"], ["parts"],
            ["release","bgra"], ["release","bgr"], ["release"], ["bgr","release","bgra"],
            ["tint","tint","tint"], [], ["release","release"]]
        resident = {}
        targets = self.stats["cases"]["hd"]["frames"]
        for row, actions, info in zip(self.rows,expected,targets,strict=True):
            edits = row.get("graph_updates", [])
            self.assertEqual([v["action"] for v in edits], actions)
            self.assertEqual(len(row["calls"]), info["records"])
            self.assertEqual(sum(c[0]=="draw" for c in row["calls"]), info["draws"])
            for op in edits:
                slot,act = op["slot"],op["action"]
                binding = op["first"],op["revision"],op["size"]
                if act in ("bgr","bgra"):
                    self.assertNotIn(slot,resident)
                    resident[slot] = binding
                    self.assertEqual(row["calls"][op["before"]-1][0], "alloc")
                elif act == "release":
                    self.assertEqual(resident.pop(slot),binding)
                    self.assertNotIn("sums",op)
                    continue
                else:
                    self.assertEqual(resident[slot],binding)
                w,h = op["size"]
                data = op["argb"]
                self.assertEqual(len(data),w*h*8)
                values = [int(data[i:i+8],16) for i in range(0,len(data),8)]
                self.assertEqual(op["sums"], [sum(values)&0xffffffff,
                                  sum(i*v for i,v in enumerate(values,1))&0xffffffff])
            self.assertEqual(sum(((w+255)//256)*((h+255)//256) for _,_,(w,h) in resident.values()),info["live"])
        self.assertFalse(resident)
        self.assertEqual([op["slot"] for op in self.rows[0]["graph_updates"]], [21,3])
        self.assertEqual([(op["before"],op["first"]) for op in self.rows[10]["graph_updates"]],
                         [(1,22),(1,22),(5,23)])

    def test_four_tile_patch(self):
        glass = self.rows[0]["graph_updates"][1]["argb"]
        previous = self.rows[2]["graph_updates"][0]["argb"]
        self.assertNotEqual(glass,previous)
        for row in self.rows[3:7]:
            for op in row["graph_updates"]:
                self.assertEqual(op["patch"],[254,252,262,259])
                current = op["argb"]
                self.assertEqual(len(previous),len(current))
                touched = set()
                for y in range(259):
                    i = y*262*8
                    length = 262 if y < 252 else 254
                    self.assertTrue(previous[i:i+8*length] == current[i:i+8*length])
                    if y >= 252:
                        for x in range(254,262):
                            j = i+8*x
                            if previous[j:j+8] != current[j:j+8]:
                                touched.add((x//256,y//256))
                self.assertEqual(len(touched),4)
                previous = current
        self.assertEqual(glass, self.rows[7]["graph_updates"][-1]["argb"])

    def test_geometry_and_detail_levels(self):
        adapted = gcases.sequence(MODEL,14,"--graph-updates","align-2x")
        direct = gcases.sequence(MODEL,17,"--graph-updates")
        small = gcases.sequence(MODEL,0,None)
        for row, aligned, native, compact in zip(self.rows,adapted,direct,small, strict=True):
            self.assertNotIn("graph_updates", compact)
            self.assertEqual([{k:v for k,v in op.items() if k != "argb"}
                              for op in row.get("graph_updates",[])],aligned.get("graph_updates",[]))
            draws = lambda frame: [c for c in frame["calls"] if c[0] == "draw"]
            self.assertEqual(draws(aligned)[:-1], draws(native))
            self.assertEqual([edit.get("sums") for edit in native.get("graph_updates",[])],
                             [edit.get("sums") for edit in aligned.get("graph_updates",[])])

    def test_system_variable_color(self):
        for base, mode in ((11,14),(37,17)):
            rows = gcases.color_rows(MODEL,base,mode)
            self.assertEqual(gcases.color_summary(rows), self.stats["colors"][str(base)])
        f = Fixture(mode=14,counts=(2,0)).label("main").emit("init",0,0)
        f.call("PrimSetTile",2,-1,1,2,3,4).call("PrimGroupIn",2,0)
        data = f.call("ThreadNext").emit("ret").finish()
        step, = gcases.sequence(MODEL,14,None,script=data,samples=[sample(1)])
        self.assertEqual([c[1][4] for c in step["calls"] if c[0] == "solid"], [0])

    def test_alpha_sweep(self):
        row = gcases.ramp_prediction(MODEL)
        draws = [c for c in row["calls"] if c[0] == "draw"]
        self.assertEqual(len(row["calls"]), self.stats["ramp"]["records"])
        self.assertEqual([d[1][4]>>24 for d in draws], list(range(1,256)))
        self.assertEqual([d[1][1] for d in draws], [i-.5 for i in range(1,256)])
        measured = bytes(gcases.modulate(x,y) for y in range(256) for x in range(256))
        self.assertEqual(gcases.alpha_summary(measured),self.stats["alpha"])
        self.assertEqual(measured[173*256+129],87)
        self.assertEqual((173*129+127)//255,88)

    def test_hardware_patches(self):
        measured = self.stats["gpu"]
        rows = measured["timeline"]
        self.assertEqual(len(rows),len(gcases.TICKS))
        self.assertEqual(measured["frames"],2*len(rows))
        self.assertTrue(all(r["exact"] == 3840*2160 and r["max_error"] == 0 for r in rows))
        self.assertEqual(sum(r["nearest_diff"] for r in rows),52608)
        self.assertEqual(len({r["patch"] for r in rows[3:7]}),4)
        self.assertEqual(rows[7]["rgb32"],rows[10]["rgb32"])
        self.assertTrue(all(len(bytes.fromhex(x)) == 48*20*3 for x in measured["rgb24"]))


class MixedFrameTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = mixed.execute(MODEL)
        cls.updates = [r.get("graph_updates",[]) for r in cls.rows]

    def test_simultaneous_allocations(self):
        self.assertEqual([(e["action"],e["slot"]) for e in self.updates[0]],
                         [("text_alloc",4100),("text_clear",4100),("bgra",3),
                          ("text_publish",4100),("text_alloc",4097),("text_clear",4097),
                          ("text_publish",4097)])
        self.assertEqual([e["first"] for e in self.updates[0]],[9,9,10,9,14,14,14])
        operations = [e for e in self.updates[3] if e["slot"]==4097]
        self.assertEqual([e["action"] for e in operations],
                         ["release","text_alloc","text_clear","text_publish"]*2)
        self.assertEqual([e["size"] for e in operations[1::4]],[[230,51],[125,60]])
        self.assertEqual(operations[4]["first"],operations[1]["first"])
        self.assertNotEqual(operations[3]["argb"],operations[7]["argb"])

    def test_dirty_rectangles(self):
        regions = [e["patch"] for group in self.updates[4:8] for e in group if "patch" in e]
        self.assertEqual(regions,[[0,0,1,16],[1,0,4,16],[4,0,13,16],[13,0,16,16]])
        for group in self.updates:
            for edit in group:
                if edit["action"] != "text_publish":
                    continue
                l,t,r,b = edit["patch"]
                self.assertEqual(len(edit["argb"]),8*(r-l)*(b-t))
        self.assertEqual(self.updates[-2:],[[],[]])

    def test_mixed_at_2x(self):
        adapted = mixed.execute(MODEL,adapter="align-2x")
        for a,b in zip(self.rows,adapted,strict=True):
            for old,new in zip(a.get("graph_updates",[]),b.get("graph_updates",[]),strict=True):
                if old["slot"] < 4096:
                    self.assertEqual(old,new)
                    continue
                for k in ("slot","first","action","before","revision"):
                    self.assertEqual(old[k],new[k])
                for k in ("size","surface","patch"):
                    if k in old:
                        self.assertEqual([2*x for x in old[k]],new[k])
                if "argb" in old:
                    self.assertEqual(4*len(old["argb"]),len(new["argb"]))
                if old["action"]=="text_alloc":
                    self.assertEqual(b["calls"][new["before"]-1],
                                     ["alloc",new["first"],*new["surface"],0,1])

    def test_reload_releases_unsaved_slot(self):
        for timing in (None, mixed.FULL):
            rows = mixed.execute(MODEL,save=True,timing=timing,adapter="align-2x")
            changes = rows[2]["graph_updates"]
            actions = [(e["slot"]-4096,e["action"]) for e in changes if e["slot"]>=4096]
            self.assertEqual([v for v in actions if v[0]==2],
                             [(2,"text_alloc"),(2,"text_clear"),(2,"text_publish"),(2,"release")])
            self.assertEqual([i for i,op in actions if op=="text_alloc"],[4,2,1,4])
            self.assertEqual([e["size"] for e in changes if e["action"]=="text_alloc"][-2:],
                             [[186,74],[482,174]])
            self.assertEqual([e["patch"] for e in changes if e["action"]=="text_publish"][-1],
                             [0,0,482,174])

    def test_mixed_reference_profiles(self):
        data = read_json("mixed")
        self.assertEqual(data["verified_profiles"],read_json("verification")["verified_profiles"])
        for name,mode,save in mixed.CASES:
            rows = self.rows if name=="hd" else mixed.execute(MODEL,mode,save)
            case = data["cases"][name]
            self.assertEqual(digest(rows),case["data_digest"])
            self.assertEqual([len(r["calls"]) for r in rows],[r["calls"] for r in case["timeline"]])
            self.assertEqual(case["text"]["text_alloc"]-case["text"]["release"],2)

    def test_plate_metrics(self):
        db = read_json("plate")
        self.assertEqual(db["tested"],plate.SIDE**2+plate.STRIP[2]*plate.STRIP[3])
        checks = db["paths"]
        self.assertEqual([checks[key]["changed"] for key in ("scaled","fit","aligned")],
                         [1487873,1375732,0])
        for key,info in checks.items():
            self.assertEqual(sum(e["changed"] for e in info["regions"].values()),info["changed"])
            self.assertEqual(sum(e["pixels"] for e in info["regions"].values()),db["tested"])
            self.assertEqual(info["back"],[3840,2160])
        self.assertEqual(checks["aligned"]["green_range"],[20,225])
        self.assertEqual(checks["scaled"]["green_range"],[122,122])
        self.assertEqual(plate.grating()[:6],bytes([35,20,10,210,225,72]))

    def test_mixed_gpu_checks(self):
        report = read_json("mixed_gpu")
        self.assertEqual(report["frames"],84)
        self.assertEqual(report["pixels_checked"],6*3840*2160)
        for case in report["cases"].values():
            self.assertEqual(case["differing"],[0]*case["frames"])
            self.assertEqual(case["scene"],case["back"])
            self.assertEqual(case["final_textures"],7)
        for tag in ("aligned","direct"):
            a,b = (report["cases"][tag+"_"+k] for k in ("instant","load"))
            self.assertNotEqual(a["frames"],b["frames"])
            self.assertEqual(a["uploads"],b["uploads"])
            self.assertEqual(a["final_bgra_sha256"],b["final_bgra_sha256"])


class PresentationTests(unittest.TestCase):
    def test_cycle_trace(self):
        stats = read_json("cycles")
        self.assertEqual(stats["verified_profiles"],read_json("verification")["verified_profiles"])
        rows = cycles.predictions(MODEL)
        observed = cycles.summary(rows)
        self.assertEqual(observed,{key:stats["per_image"][key] for key in observed})
        self.assertEqual(observed["frames"],cycles.STEPS)
        self.assertEqual(observed["resets"],2*cycles.ROUNDS)
        self.assertEqual(observed["peak"],3)

    def test_cycle_readbacks(self):
        measured = read_json("presenter")["tests"]["cycle"]
        self.assertEqual(measured["frames"],cycles.STEPS)
        self.assertEqual(measured["resets"],32)
        self.assertEqual(measured["final_textures"],5)
        self.assertEqual(measured["peak_bytes"]-measured["final_bytes"],3*256*256*4)
        for phase in range(5):
            self.assertEqual(measured["samples"][f"0:{phase}"],cycles.expected(phase))

    def test_frame_reports(self):
        stats = read_json("presenter")
        frames = stats["tests"]
        self.assertEqual(sum(t["frames"] for t in frames.values()),stats["frames"])
        self.assertEqual(len(stats["screenshots"]),6)
        for name,key in (("tiles","graph_render"),("mask","masks")):
            baseline = [r["rgb32"] for r in read_json(key)["gpu"]["timeline"]]
            for method in ("direct","aligned"):
                item = frames[name+"_"+method]
                self.assertEqual(item["scene"],baseline)
                self.assertEqual(item["back"],baseline)
                self.assertEqual(item["differing"],[0]*len(baseline))
        for kind in ("gdi","fixture"):
            source = read_json("textures")[kind]
            high = [r["sharp_rgb32"] for r in source["timeline"]]
            self.assertEqual(frames[kind+"_align-2x"]["back"],high)
            self.assertEqual(frames[kind+"_fit-2x"]["scene"],high)
            self.assertEqual(frames[kind+"_fit-2x"]["differing"],
                             [r["legacy_delta"] for r in source["gpu"]])

    def test_real_preview_and_window(self):
        results = read_json("presenter")["tests"]
        for key,case in read_json("reload")["cases"].items():
            rows = results["reload_"+key]
            self.assertEqual(len(set(rows["previews"])),3)
            self.assertEqual(rows["frames"],case["presents"])
            self.assertEqual(rows["scene"],rows["back"])
        window = results["window"]
        self.assertEqual(window["resets"],4)
        self.assertEqual(window["scene"][-1],window["scene"][-2])
        self.assertNotEqual(window["back"][-1],window["back"][-2])
        self.assertEqual(window["differing"][-2:],[None,0])

    def test_capture_validation_without_device(self):
        with TemporaryDirectory() as tmp:
            source = Path(tmp)/"test.hcb"
            source.write_bytes(gcases.ramp())
            cmd = ["scene",source,"640x480"]
            for args, message in [
                (["--bmp=0"],"1-based presentation"),
                (["--bmp=1"],"--bmp needs"),
                (["--d3d9","--graph-updates"],"renderer output or graph trace"),
                (["--d3d9","3=256x1"],"mounted pixels"),
                (["--d3d9","mask=640x480"],"mounted pixels"),
                (["--d3d9","movie=17x8"],"movie-sample")]:
                run(MODEL,cmd+args,expected_error=message)


class ReloadTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.stats = read_json("reload")
        cls.cases = {n:reloads.run_case(MODEL,m,t,d) for n,m,t,d in reloads.CASES}

    def test_native_reports_and_snapshots(self):
        self.assertEqual(self.stats["verified_profiles"], read_json("verification")["verified_profiles"])
        for name, mode, _, discard in reloads.CASES:
            payloads = reloads.snapshots(MODEL,mode,discard)
            expected = self.stats["cases"][name]
            actual = reloads.report(self.cases[name],payloads)
            self.assertEqual(actual,{k:expected[k] for k in actual})
            self.assertEqual(expected["counts"]["clear"],expected["counts"]["release"])

    def test_newer_bindings_retained(self):
        for name, rows in self.cases.items():
            edits = rows[4]["graph_updates"]
            swap = next(t for t in edits if t["slot"] == 27)
            self.assertIn(["texture",swap["first"]],rows[6]["calls"])
            self.assertEqual(rows[6]["graph_updates"][0]["slot"],27)
            edits = [t for t in rows[6]["graph_updates"] if t["action"] == "parts"]
            self.assertEqual([t["slot"] for t in edits],[12,12])
            self.assertEqual(self.stats["cases"][name]["parts_after_load"],
                             [12, 0 if name == "discard" else 2, 0, 0])
        self.assertNotEqual(self.cases["normal"][6]["graph_updates"][-1]["sums"],
                            self.cases["discard"][6]["graph_updates"][-1]["sums"])

    def test_load_order(self):
        for name, rows in self.cases.items():
            frame = rows[4]
            entries = frame["graph_updates"]
            last = entries[-1]
            self.assertEqual((last["action"],last["slot"]),("parts",12))
            if name == "instant":
                self.assertEqual(last["before"],len(frame["calls"]))
                self.assertNotIn("load",frame)
            else:
                fade = frame["load"]
                self.assertEqual(len(fade),8 if name == "normal" else 2)
                self.assertEqual(fade[len(fade)//2][0],last["before"])
                self.assertEqual(frame["calls"][last["before"]],["begin"])
            self.assertEqual([t["slot"] for t in entries if t["action"] == "tint"],[3,12])

    def test_single_thumbnail(self):
        for rows in self.cases.values():
            for i in (2,4,8):
                stage = next(t for t in rows[i]["graph_updates"]
                             if t["slot"] == 22 and t["action"] != "release")
                self.assertEqual(stage["size"], [96,72])
                self.assertEqual(stage["surface"], [128,128])
                self.assertEqual(stage["action"],"blank" if i==4 else "thumbnail")
                self.assertEqual(stage["argb"] == "00000000"*96*72,i==4)
                self.assertIn(["alloc", stage["first"],128,128,0,1], rows[i]["calls"])
            a,b = (e["argb"] for row in rows for e in row.get("graph_updates", [])
                   if e["action"] == "thumbnail")
            self.assertEqual(a,b)


class MaskTests(unittest.TestCase):
    def test_captured_mask_patches(self):
        data = read_json("masks")
        self.assertEqual(data["verified_profiles"], read_json("verification")["verified_profiles"])
        gpu = data["gpu"]
        self.assertEqual(gpu["region"], list(mc.PATCH))
        self.assertEqual(len(gpu["timeline"]), len(mc.TICKS))
        self.assertEqual(gpu["frames"], len(mc.TICKS)*4)
        self.assertEqual(gpu["back_pixels"], gpu["frames"]*3840*2160)
        self.assertTrue(all(len(bytes.fromhex(raw)) == 48*20*3 for raw in gpu["rgb24"]))
        for i, row in enumerate(gpu["timeline"]):
            self.assertEqual(row["elapsed"], sum(mc.TICKS[i-i%9+1:i+1]))
            self.assertEqual(row["frame"], i+1)
            expected = mc.reference_patch(i+1, row["elapsed"])
            self.assertEqual(set(row["crops"]), set(gpu["paths"]))
            for route, key in row["crops"].items():
                actual = gpu["rgb24"][key]
                if route in ("direct", "aligned") or i%9 == 8:
                    self.assertEqual(actual, expected)
                elif i%9 < 7:
                    self.assertNotEqual(actual, expected)

    def test_mask_stage_header(self):
        self.assertEqual((ROOT/"tests/mask_stage.hpp").read_text(encoding="ascii"),
                         mc.native_header())

    def test_stride_and_centers(self):
        src = 17, 9
        data = mc.plane(src, "soft")
        raw = mc.header(src)+data
        for dest in (src, (1,1), (34,18), (23,11), (6,7), (1,4096), (4096,1)):
            target = mc.expected(data, src, dest)
            self.assertEqual(mc.surface(MODEL, raw+b"EXTRA", src, dest), target)
            self.assertEqual(mc.surface(MODEL, compressed(raw), src, dest), target)
        # Include every possible threshold value instead of just two colors.
        raw = mc.header((16,16)) + bytes(range(256))
        self.assertEqual(mc.surface(MODEL, raw, (16,16), (32,32)),
                         mc.expected(raw[32:], (16,16), (32,32)))

    def test_bad_mask(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"bad.nvsg"
            raw = mc.header((17,9)) + bytes(153)
            for asset, error in ((raw[:-1], "short transition mask"), (raw[:31], "NVSG type 3"),
                                 (b"XXXX"+raw[4:], "NVSG type 3"), (mc.header((17,9),2), "NVSG type 3"),
                                 (mc.header((9,17))+bytes(153), "must match canvas")):
                path.write_bytes(asset)
                run(MODEL, ["mask-surface", path, "17x9", "17x9"], error)
            path.write_bytes(raw)
            run(MODEL, ["mask-surface", path, "17x9", "4097x1"], "mask surface too large")
        for data, error in ((mc.header((1,1))+bytes(1), "must match canvas"),
                            (mc.header(mc.SMALL)+b"!", "short transition mask")):
            data = archive({"check": mc.card(mc.background(mc.SMALL)), "hard": compressed(data)})
            mc.sequence(MODEL, 0, asset=data, error=error)

    def test_two_captures_same_sweep(self):
        src = mc.SMALL
        rows = mc.sequence(MODEL, 0, script=mc.stage(0, True), frames=mc.timeline(src)[:4])
        self.assertEqual(rows[1]["mask_planes"], [mc.stats(src, k) for k in mc.NAMES])
        self.assertEqual(rows[1]["calls"][:6],
                         [["read", 6, 1], ["mask", 1, *src], ["upload", 1, 8]]*2)
        self.assertFalse(any("mask_planes" in row for row in (rows[0], *rows[2:])))
        self.assertNotIn(["render", 15, 1], rows[1]["calls"])

    def test_mask_thumbnail_dispatch_order(self):
        rows = mc.sequence(MODEL, 0, script=mc.mixed(), frames=mc.timeline(mc.SMALL)[:4])
        calls = rows[1]["calls"]
        self.assertEqual([(i,c) for i,c in enumerate(calls) if c[0] == "read"],
                         [(0, ["read",6,1]), (34, ["read",13,9]), (35, ["read",6,1])])
        self.assertEqual(calls[1:3], calls[36:38])
        self.assertEqual(calls[38:40], [["alloc",14,128,128,0,2], ["begin"]])
        self.assertEqual(rows[1]["views"][-1], [128,96])
        self.assertNotIn("mask_planes", rows[2])

    def test_mounted_graph_and_mask_timing(self):
        rows = mc.sequence(MODEL)
        self.assertEqual(len(rows), 19)
        for i, row in enumerate(rows):
            calls = row["calls"]
            step = i % 9
            self.assertEqual(sum(c[0] == "draw" for c in calls),
                             136 if not step else 1+int(step < 8))
            if step == 1:
                self.assertEqual(row["mask_planes"], [mc.stats(mc.HD, mc.NAMES[i//9])])
                self.assertEqual(calls[:3], [["read", 6, 1], ["mask", 1, *mc.HD], ["upload", 1, 8]])
            else:
                self.assertNotIn("mask_planes", row)
                self.assertNotIn("mask", [c[0] for c in calls])
            if 1 <= step < 8:
                hard = i < 9
                time = sum(mc.TICKS[i-step+1:i+1])
                progress = time*(255 if hard else 510)//1000
                self.assertEqual(["render", 15, 1] in calls, hard)
                self.assertIn(["stage", 0, 4, 7 if progress <= 255 else 10], calls)
                self.assertIn(["stage", 0, 6, int(progress > 255)], calls)
                quad = next(c for c in calls if c[0] == "draw")
                self.assertEqual(quad[1][4] >> 24, abs(255-progress))

    def test_hd_mask_matches_direct_uhd_scene(self):
        direct = mc.sequence(MODEL, 17)
        adapted = mc.sequence(MODEL, 14, ("align-2x",))
        raw = mc.sequence(MODEL, 14, ("fit-2x",))
        for a, b, c in zip(adapted, direct, raw, strict=True):
            self.assertEqual(a["views"][:2], b["views"][:2])
            self.assertEqual(a.get("mask_planes"), c.get("mask_planes"))
            if "mask_planes" in a:
                self.assertEqual(a["calls"][1], ["mask", 1, *mc.UHD, *mc.HD])
                self.assertEqual(b["calls"][1], ["mask", 1, *mc.UHD])
            def draws(row):
                return [v for v in row["calls"] if v[0] == "draw"]
            self.assertEqual(draws(a)[:-1], draws(b))
            self.assertEqual(draws(c)[:-1], draws(b))
            self.assertNotEqual(draws(a)[-1], draws(c)[-1])
        self.assertIn(["alloc", 1, 4096, 4096, 0, 2], adapted[0]["calls"])


class RotationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import rotation_cases as rt
        cls.rt = rt
        cls.data = read_json("rotation")
        cls.runs = {mode:rt.execute(MODEL,mode,pixels=False) for mode in (14,17)}

    def test_resume_advances_without_dispatch(self):
        rows=self.runs[14]
        self.assertEqual(self.rt.timeline_data(rows),self.data["timeline"])
        self.assertEqual([i for i,r in enumerate(rows,1) if "after_load" in r],[9])
        saved = rows[3]["watch"]
        self.assertEqual((saved["angle"],saved["rotation"]["elapsed"]),(900,100))
        self.assertEqual(saved,rows[8]["after_load"])
        self.assertEqual(saved["threads"],rows[9]["watch"]["threads"])
        self.assertEqual([t["id"] for t in rows[8]["watch"]["threads"]],[0])
        self.assertEqual([t["id"] for t in saved["threads"]],[0,9])
        self.assertEqual(saved["threads"][1]["bp"],11)
        self.assertNotEqual(saved["threads"][0]["pc"],rows[10]["watch"]["threads"][0]["pc"])
        for a,b in zip(rows[4:7],rows[9:12],strict=True):
            for key in ("angle","position","pivot","rotation","scale"):
                self.assertEqual(a["watch"][key],b["watch"][key])
        self.assertEqual([r["watch"]["angle"] for r in rows[9:13]],[1053,1314,1431,1800])

    def test_rotating_worker_finishes(self):
        for rows in self.runs.values():
            self.assertEqual([(r["watch"]["rotation"] or {}).get("curve") for r in rows[12:21]],
                             [None,4,4,4,4,None,3,3,None])
            self.assertEqual([r["watch"]["angle"] for r in rows[16:21]],[-554,-900,-297,-81,0])
            self.assertEqual([len(r["watch"]["threads"]) for r in rows[20:23]],[2,1,1])
            self.assertEqual(rows[-1]["graph_updates"][-1]["action"],"release")

    def test_both_layout_repairs(self):
        for mode,expected in self.runs.items():
            for style in self.rt.STYLES:
                with self.subTest(mode=mode,style=style):
                    self.assertEqual(expected,self.rt.execute(MODEL,mode,style,pixels=False))

    def test_watched_layers_and_slots(self):
        from hashlib import sha256
        for mode,rows in self.runs.items():
            data=self.data["cases"][str(mode)]
            self.assertEqual(len(rows),data["frames"])
            self.assertEqual(sum(len(r["calls"]) for r in rows),data["records"])
            self.assertEqual(digest([r["watch"] for r in rows]),data["draw_states_sha256"])
            slot=self.rt.export_slot(MODEL,mode)
            self.assertEqual((len(slot),sha256(slot).hexdigest()),(data["slot_bytes"],data["slot_sha256"]))
            self.assertEqual(data["system"]["actual"],data["system"]["expected"])
            self.assertEqual(data["system"]["different"],{})
        self.assertEqual(self.data["verified_profiles"],read_json("renderer")["verified_profiles"])

    def test_gpu_captures(self):
        import base64
        gpu=read_json("rotation_gpu")
        shots=gpu["captures"]
        self.assertEqual((gpu["frames"],gpu["full_images"],gpu["pixels"]),(48,14,116121600))
        self.assertEqual(shots["5"],shots["10"])
        self.assertEqual(gpu["back_rgb32"][4:7],gpu["back_rgb32"][9:12])
        self.assertNotEqual(shots["4"]["sha256"],shots["10"]["sha256"])
        for shot in shots.values():
            png=base64.b64decode(shot["sample"],validate=True)
            self.assertEqual(png[:8],b"\x89PNG\r\n\x1a\n")
            self.assertEqual(struct.unpack_from(">II",png,16),(192,128))

    def test_watch_options_and_bounds(self):
        with TemporaryDirectory() as tmp:
            p=Path(tmp)/"demo.hcb"
            p.write_bytes(Fixture().label("main").emit("init",0,0).call("ThreadNext").emit("ret").finish())
            cmd=["scene",p,"3840x2160"]
            plain,=run(MODEL,cmd)
            for k in (0,4095):
                observed,=run(MODEL,[*cmd,f"--watch-layer={k}"])
                self.assertEqual(observed.pop("watch")["id"],k)
                self.assertEqual(plain,observed)
            for args,reason in [
                (["--watch-layer=4096"],"layer index out of bounds"),
                (["--watch-layer=0","--watch-layer=9"],"choose one layer"),
                (["--watch-layer=5","--d3d9"],"requires JSON"),
                (["--uhd-preview"],"2x output"),
                (["--preview-bmp=0"],"1-based preview"),
                (["--preview-bmp=1"],"needs --d3d9"),
                (["--d3d9","--bmp=2","--preview-bmp=1"],"choose one picture")]:
                run(MODEL,[*cmd,*args],expected_error=reason)


class PreviewTests(unittest.TestCase):
    def test_three_downsampling_paths(self):
        import preview_cases as pc
        old,cured,direct = pc.plans(MODEL,14),pc.plans(MODEL,14,True),pc.plans(MODEL,17)
        def passes(row):
            end = next(i for i,c in enumerate(row["calls"]) if c[0]=="read")
            ops=row["calls"][:end]
            alloc = [c[2:4] for c in ops if c[0]=="alloc" and c[-1]==0]
            views = [c[1:] for c in ops if c[0]=="view"][:4]
            uses = [c[1] for c in ops if c[0]=="texture" and c[1]]
            ids = [c[1] for c in ops if c[0]=="target" and c[1]]
            self.assertEqual(views,row["views"][2:])
            self.assertEqual(len(alloc),4)
            return alloc,views,ids.index(uses[-1]),[c for c in ops if c[0]=="draw"]
        for items in (old,cured,direct):
            self.assertEqual([row["watch"]["angle"] for row in items[:-1]],
                             [n%3600 for n in pc.ANGLES])
        for index,(w,h) in enumerate(pc.SIZES,1):
            original=passes(old[index])
            fixed=passes(cured[index])
            self.assertEqual(fixed,passes(direct[index]))
            self.assertEqual(fixed[0][:3],[[2048,2048],[1024,1024],[512,512]])
            self.assertEqual(fixed[1],[[1920,1080],[960,540],[480,270],[w,h]])
            self.assertEqual((original[2],fixed[2]),(2 if h>=135 else 1,1))

    def test_preview_series_and_gpu(self):
        import preview_cases as pc
        ref = read_json("rotation")
        for data in ref["cases"].values():
            series=data["thumbnails"]
            self.assertEqual(series["sizes"],[list(s) for s in pc.SIZES])
            self.assertEqual((series["frames"],series["writes"]),(9,8))
        data = read_json("preview_gpu")
        self.assertEqual((data["captures"],data["compared_pixels"],data["differences"]),(27,139524,1818))
        self.assertEqual(data["ways"]["logical"]["back"],data["ways"]["corrected"]["back"])
        self.assertEqual(data["ways"]["corrected"]["back"],data["ways"]["direct"]["back"])
        resets = data["player"]
        self.assertEqual(resets["14_window"]["first_rgb32"],resets["17_fit"]["first_rgb32"])
        self.assertEqual(resets["14_fit"]["first_rgb32"],resets["17_window"]["first_rgb32"])
        self.assertNotEqual(resets["14_fit"]["first_rgb32"],resets["14_window"]["first_rgb32"])
        self.assertEqual([r["input_angle"] for r in data["series"]],list(pc.ANGLES))
        self.assertEqual([r["source_angle"] for r in data["series"]],[n%3600 for n in pc.ANGLES])
        self.assertEqual(sum(r["logical_differences"] for r in data["series"]),data["differences"])
        self.assertEqual(sum(r["corrected_differences"] for r in data["series"]),0)
        self.assertEqual([data["series"][0][k+"_checksum"] for k in ("logical","native")],
                         read_json("rotation_gpu")["preview_rgb32"])


class MatrixTests(unittest.TestCase):
    def test_full_rotation_table(self):
        saved = read_json("matrices")
        table = mx.rotation_table()
        self.assertEqual(mx.signatures(table), saved["angles"])
        self.assertEqual(len(table), 65536*12)
        self.assertEqual(saved["x86"]["rotations_different"],0)
        self.assertEqual(mx.TRIPLE.unpack_from(table,32768*12),(0,1,0))
        self.assertAlmostEqual(mx.TRIPLE.unpack_from(table,(32768+900)*12)[0],0.7853981634,6)
        self.assertAlmostEqual(mx.TRIPLE.unpack_from(table,(32768+1800)*12)[2],1,6)

    def test_vector_order(self):
        from hashlib import sha256
        saved = read_json("matrices")
        hashes = [sha256(),sha256()]
        count = changed = 0
        for point in mx.point_set():
            for a,b in mx.projected(point):
                hashes[0].update(mx.F32.pack(a))
                hashes[1].update(mx.F32.pack(b))
                count += 1
                changed += a!=b
        self.assertEqual(count,50000)
        self.assertEqual(changed,3559)
        for index,key in enumerate(("x86","x64")):
            data = saved[key]
            self.assertEqual(count,data["coordinates"])
            self.assertEqual(hashes[index].hexdigest(),data["native_xy_sha256"])
            self.assertEqual(hashes[0].hexdigest(),data["portable_xy_sha256"])
            self.assertEqual(data["differences_x_then_translation"],changed if index else 0)
            self.assertEqual(data["differences_x_then_y"],0 if index else changed)

    def test_library_replay(self):
        saved = read_json("matrices")
        self.assertEqual(saved["verified_profiles"],read_json("renderer")["verified_profiles"])
        data = saved["x86"]["replayed"]
        self.assertEqual(data["different"],{})
        self.assertEqual(data["expected"],data["actual"])
        self.assertEqual(data["operations"],dict(M=76,R=22,S=22,T=32,V=124))
        self.assertEqual(data["bytes"],11712)
        self.assertEqual(data["peak"],0)


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.frames = rc.predictions(MODEL)

    def calls(self, name, *events):
        return [op for op in self.frames[name]["calls"] if op[0] in events]

    def test_all_signatures(self):
        recorded = read_json("renderer")
        for key, value in rc.summary(self.frames).items():
            self.assertEqual(value, recorded[key], key)
        self.assertEqual(recorded["verified_profiles"], read_json("verification")["verified_profiles"])
        self.assertEqual((recorded["max_xy_error_px"],recorded["xy_tolerance_px"]),(0,0))
        schema = read_json("render_trace")
        self.assertEqual(set(schema["arguments"]), set(recorded["commands"]))
        for frame in self.frames.values():
            self.assertIn(str(frame["mode"]), schema["mode"])
            for key in ("output", "views"):
                self.assertEqual(len(frame[key]), len(schema[key]))
            for op, *args in frame["calls"]:
                self.assertEqual(len(args), len(schema["arguments"][op]), op)
                if op in schema["vertices"]:
                    self.assertTrue(all(len(v) == len(schema["vertices"][op]) for v in args))
                if op == "copy":
                    self.assertTrue(all(len(v) in (0, len(schema["rect"])) for v in args[1:4:2]))

    def test_call_sites(self):
        sites = read_json("renderer")["callsites"]
        edges = {e["at"] for fn in read_json("functions") for e in fn["edges"]
                 if e["kind"] == "indirect_call"}
        self.assertEqual(len({s["rva"] for s in sites}), len(sites))
        self.assertTrue(all(c["rva"] in edges and c["offset"] % 4 == 0 for c in sites))
        self.assertEqual(query("0x42c5aa")[0]["method"], "StretchRect")
        self.assertEqual({o["rva"] for o in query("IDirect3DDevice9::Present")}, {0x2c872, 0x2c87d})
        self.assertEqual(query("IDirect3DDevice9::TestCooperativeLevel")[0]["rva"], 0x2f2fd)
        self.assertEqual(query("Video.sceneViewport")[0]["offset"], 0x20c)
        self.assertEqual(query("Graph")[0]["size"], 0x51c)
        for name, count in (("DrawPrimitive", 7), ("DrawDissolve", 6)):
            cases, = [edge["cases"] for edge in query(name)[0]["edges"] if "cases" in edge]
            self.assertEqual(len(cases), count)

    def test_startup_alignment(self):
        test, summary = rc.calibration(MODEL)
        self.assertEqual(summary, read_json("renderer")["calibration"])
        self.assertEqual(test["surfaces"], [1, 1, 3])
        self.assertEqual(test["locks"], [1, 1])
        self.assertEqual(test["pixels"], [0xffffffff if i == 5 else 0xff000000 for i in range(16)])
        self.assertEqual(test["calls"][-4:], [["read", 3, 1], ["end"], ["target", 0], ["view",640,480]])
        self.assertEqual(test["offsets"], [0] * 255 + [-.5])
        self.assertEqual(test["after_clear"], 0)
        raw = read_json("hardware")["device"]["calibration"]
        self.assertEqual(raw[0][2:], [0x8876086c, 255, 0, -.5])
        self.assertEqual(raw[1][2:], raw[0][2:])
        self.assertEqual(raw[3][2:], [0, 0, 255, 0])
        self.assertEqual(self.calls("center_fit", "draw")[-1][4][:2], [2560.5, 1440.5])
        for key, ordinary in (("center_movie", "movie_native"), ("center_snow", "snow_uhd_55"),
                              ("center_history", "history"), ("center_mask", "mask_soft_500")):
            altered = self.calls(key, "draw", "solid")
            baseline = self.calls(ordinary, "draw", "solid")
            self.assertTrue(altered)
            for left, right in zip(altered, baseline, strict=True):
                for a, b in zip(left[1:], right[1:], strict=True):
                    self.assertEqual(a[2:], b[2:])
                    self.assertAlmostEqual(a[0]-b[0], .5, delta=.00025)
                    self.assertAlmostEqual(a[1]-b[1], .5, delta=.00025)

    def test_device_schedule(self):
        states = device_results(MODEL)
        self.assertEqual(device_summary(states), read_json("renderer")["device_checks"])
        schema = read_json("render_trace")["device_cycle"]
        self.assertEqual(sum(map(len, states.values())), 23)
        for key, rows in states.items():
            for step, row in zip(DEVICE_CASES[key][2], rows):
                self.assertEqual(len(step), len(schema["input"]))
                self.assertEqual(row["system"], [1, 2])
                for field in ("system", "modes", "targets"):
                    self.assertEqual(len(row[field]), len(schema[field]))
                for op, *args in row["calls"]:
                    self.assertEqual(len(args), len(schema["arguments"][op]))
        lost = states["lost"]
        self.assertEqual([r["run"] for r in lost], [1, 0, 0, 1, 1])
        self.assertEqual(lost[1]["calls"], [["test", 0x88760868], ["delay", 10]])
        self.assertEqual(lost[3]["calls"][1:7],
                         [["release", i, surface] for i in range(3, 6) for surface in (1, 0)])
        self.assertEqual(lost[3]["targets"], [6, 7, 8])
        retry = states["retry"]
        self.assertEqual(retry[0]["modes"], [0, 1, 1])
        self.assertEqual(retry[0]["calls"][-1], ["delay", 100])
        self.assertEqual([r["transition"] for r in retry], [4, 4, 4, 0, 5, 0])
        self.assertEqual([r["targets"] for r in retry[:3]], [[0, 0, 0]] * 3)
        self.assertEqual(retry[3]["modes"], [1, 1, 1])
        self.assertFalse(any(c[0] == "release" for r in retry[1:4] for c in r["calls"]))
        self.assertEqual([c[1:3] for c in states["forced"][0]["calls"] if c[0] == "reset"],
                         [[1920, 1080], [2560, 1440]])
        for name, hr in (("driver_test", 0x88760827), ("driver_reset", 0x88760827),
                         ("allocation", 0x8876017c)):
            self.assertEqual(states[name][-1]["fault"], hr)

    def test_switching(self):
        probe = read_json("hardware")["probe"]
        count = 0
        for i, mode in enumerate((0, 0, 1, 1, 0, 0, 1, 0), 1):
            key = f"window_{i}"
            plan = self.frames[key]
            self.assertEqual(plan["mode"], mode)
            self.assertEqual(plan["output"], [2560, 1440, 0, 80] if mode else [3840, 2160, 0, 0])
            self.assertEqual([x[1] for x in self.calls(key, "texture")][:2], [6, 7])
            reset = i in (3, 5, 7, 8)
            self.assertEqual(len(self.calls(key, "reset")), int(reset))
            if reset:
                count += 1
                first = 5 + 3 * count
                self.assertEqual(self.calls(key, "alloc"),
                                 [["alloc", n, 4096, 4096, 1, 0] for n in range(first, first+3)])
            width, height, resets, scene, back, rgb = probe["uhd-reset"]["frames"][i-1]
            self.assertEqual([width, height, resets, scene], plan["output"][:2] + [count, 8294400])
            self.assertEqual(rgb, int(probe["uhd-to-panel" if mode else "uhd-tiles"]["back_rgb32"], 16))
            if not mode:
                self.assertEqual(back, 8294400)

    def test_movie_surfaces(self):
        for name, size in (("native", [3840,2160]), ("rounded", [4096,4096]),
                           ("square", [2048,2048]), ("conditional", [1920,1080])):
            allocation, = self.calls("movie_"+name, "movie_texture")
            self.assertEqual(allocation[2:], size+[22,1])
        for name in ("movie_empty","movie_hidden","movie_pending"):
            self.assertFalse(self.calls(name, "draw"))
        for name in ("movie_rounded", "movie_stretch"):
            quad, = self.calls(name, "draw")
            self.assertEqual(quad[1][5:], [0,2160/4096])
            self.assertEqual(quad[4][5:], [3840/4096,0])
            self.assertEqual(quad[4][:2], [3839.5,2159.5])
        self.assertEqual(self.calls("movie_hd", "draw")[0][4][:2], [1919.5,1079.5])
        for w, stride in ((5,16),(6,20),(7,24),(8,24),(9,28),(127,384)):
            sample, = self.calls(f"movie_rgb_{w}", "movie_pixels")
            self.assertEqual(sample[2:5], [w,7,stride])
            self.assertGreater(sample[5], 0)
        self.assertEqual(self.calls("movie_rgb_9", "movie_pixels")[0][5], 9749922)

    def test_scripted_preview_and_restore(self):
        from fixtures import stage_header
        self.assertEqual((ROOT/"tests"/"save_stage.hpp").read_text(encoding="ascii"), stage_header())
        for stem, output in (("save", [2560,1440]), ("save_uhd", [3840,2160])):
            frames = [self.frames[f"{stem}_{i}"] for i in range(1,9)]
            solids = [[row for row in f["calls"] if row[0] == "solid"] for f in frames]
            self.assertEqual([int(s[0][1][0]+.5) for s in solids], [3100,3200,31,3260,3300,3400,3600,3600])
            self.assertEqual([len(s) for s in solids], [2,2,1,2,2,2,2,2])
            self.assertEqual(solids[3][1][4][:2], [3839.5,2159.5])
            ops = frames[1]["calls"]
            capture = ops[:ops.index(["begin"])]
            self.assertEqual([x[1:] for x in capture if x[0] == "view"],
                             [[1920,1080],[960,540],[480,270],[160,90],output])
            self.assertEqual(capture[-4:], [["target",0],["view",*output],["texture",0],["read",13,9]])
            self.assertEqual([r[1] for r in capture if r[0] == "texture"], [6,10,11,11,0])
            self.assertEqual(ops[ops.index(["begin"])+2], ["view",3840,2160])

    def test_load_phases(self):
        for group in ("load_uhd", "load_fit", "load_layers"):
            row = self.frames[group + "_3"]
            self.assertEqual([step[1:] for step in row["load"]], [
                [0,3,0,0,50], [200,3,200,85,50], [200,3,400,170,50], [200,1,600,255,50],
                [0,2,0,255,50], [200,2,200,170,50], [200,2,400,85,50], [200,0,600,-1,50]])
            self.assertEqual(len(self.calls(group + "_3", "present")), 9)
            for offset, *_ in row["load"]:
                self.assertEqual(row["calls"][offset], ["begin"])
        for n in (1, 2, 4, 5, 6, 7, 8):
            self.assertEqual(self.frames[f"load_uhd_{n}"], self.frames[f"save_uhd_{n}"])
        self.assertEqual([r[4] for r in self.frames["load_uneven_3"]["load"]],
                         [0,0,42,127,254,255,255,128,1,-1])
        self.assertEqual([r[3] for r in self.frames["load_skip_3"]["load"]], [-1,0,200,199])
        self.assertEqual([r[2] for r in self.frames["load_hold_3"]["load"]], [3,3,3,1,0])

    def test_load_order(self):
        row = self.frames["load_layers_3"]
        starts = [item[0] for item in row["load"]] + [len(row["calls"])]
        for i, (a, b) in enumerate(zip(starts, starts[1:])):
            solids = [c[1] for c in row["calls"][a:b] if c[0] == "solid"]
            # The ordinary 50/1000 ms dissolve holds, then disappears on restore.
            if i < 4:
                self.assertEqual(solids[0][:2], [30.5,17.5])
                self.assertEqual(solids[1][4] >> 24, 12)
                self.assertEqual(solids[-1][:2], [18.5,22.5])
            else:
                self.assertEqual(solids[0][:2], [3199.5,1849.5])
                self.assertEqual(solids[1][:2], [3838.5,-.5])
                self.assertEqual(solids[-1][:2], [134.5,74.5])
            if i < 7:
                self.assertEqual(solids[2][:2], [-.5,-.5])
                self.assertEqual(solids[2][4], row["load"][i][4] << 24)
            else:
                self.assertEqual(len(solids), 3)

    def test_movie_stage(self):
        frames = [f"film_{i}" for i in range(1,9)]
        self.assertEqual([len(self.calls(k,"draw")) for k in frames], [1,2,2,2,1,1,2,2])
        self.assertEqual([k for k in frames if self.calls(k,"movie_texture")], ["film_1","film_6"])
        self.assertEqual(self.calls("film_3", "draw")[0][4][:2], [1919.5,1079.5])
        self.assertEqual(self.calls("film_4", "draw")[0][4][:2], [3839.5,2159.5])
        self.assertEqual(self.calls("film_8", "draw")[0][4][4] >> 24, 120)

    def test_native_and_fit(self):
        self.assertEqual(self.frames["panel_tiles"]["output"], [2560, 1440, 0, 80])
        self.assertEqual(self.frames["no_exclusive_match"]["mode"], 0)
        self.assertEqual(self.frames["uhd_exclusive"]["mode"], 2)
        tiled = self.calls("hcb_card", "draw")
        self.assertEqual(len(tiled), 135)
        self.assertEqual(tiled[-1][-1], [3839.5, 2159.5, .5, 1, 0xffffffff, 1, 112/256])
        copies = self.calls("hcb_card", "copy", "present")
        self.assertEqual(copies, [["copy", 3, [0,0,3840,2160], 0, [0,0,3840,2160], 1],
                                  ["present", 0], ["copy", 3, [], 4, [], 1]])
        fit = self.calls("panel_tiles", "draw")
        self.assertEqual(fit[:-1], tiled)
        self.assertEqual(fit[-1][-1], [2560,1440,.5,1,0xffffffff,3840/4096,2160/4096])
        self.assertEqual(len(self.calls("max_tiles", "draw")), 256)
        for case in ("lost", "invalid_call"):
            self.assertFalse(self.frames[case]["success"])
            self.assertEqual(self.frames[case]["calls"][-1][0], "present")

    def test_continuous_frames_and_snow(self):
        # The actor is paused in the fourth sweep. Its position freezes,
        # but the cursor still follows each new 2560x1440 input sample.
        self.assertEqual(self.calls("stage_3", "draw"), self.calls("stage_4", "draw"))
        self.assertEqual(self.calls("stage_4", "solid")[0][1][:2], [1308.5,764.5])
        self.assertEqual(self.calls("stage_7", "draw")[0][1][:2], [3319.5,1599.5])
        self.assertEqual([len(self.calls(f"stage_{i}", "alloc")) for i in range(1,10)],
                         [10] + [0]*8)
        self.assertEqual(len(self.calls("stage_9", "solid")), 1)
        self.assertEqual(len(self.calls("snow_off", "draw")), 0)
        self.assertEqual([r[1][4] >> 24 for r in self.calls("snow_uhd_0", "draw")],
                         [48,77,87,83,50])

    def test_preview_restores_target(self):
        f = self.frames["uhd_preview"]
        self.assertEqual(f["views"], [[3840,2160],[3840,2160],[1920,1080],[960,540],[480,270],[96,72]])
        self.assertEqual(self.calls("uhd_preview", "view")[-3:],
                         [["view",96,72],["view",3840,2160],["view",3840,2160]])
        self.assertEqual(self.calls("uhd_preview", "texture")[-5:],
                         [["texture",6],["texture",144],["texture",145],["texture",145],["texture",0]])
        self.assertEqual(self.calls("uhd_preview", "read"), [["read",147,2]])

    def test_half_scale_cg(self):
        # A UHD Graph in a 1080p script. Match the exact Studio pixel-centre transform.
        frame = self.frames["hcb_cg_depth"]
        self.assertEqual(frame, self.frames["hcb_cg_half"])
        self.assertEqual(frame["output"], [1920, 1080, 0, 0])
        half = self.calls("hcb_cg_depth", "draw")
        self.assertEqual(len(half), 135)
        self.assertEqual(frame["views"][0], [1920, 1080])
        for small, full in zip(half, self.calls("hcb_card", "draw"), strict=True):
            for a, b in zip(small[1:], full[1:], strict=True):
                self.assertEqual([(n + .5) * 2 - .5 for n in a[:2]] + a[2:], b)
        qhd = self.calls("hcb_cg_qhd", "draw")
        self.assertEqual(len(qhd), 60)
        for small, full in zip(qhd, self.calls("qhd_tiles", "draw"), strict=True):
            for a, b in zip(small[1:], full[1:], strict=True):
                self.assertEqual([(n + .5) * 4 / 3 - .5 for n in a[:2]] + a[2:], b)
        hw = read_json("hardware")["player"]
        self.assertEqual(hw["cg-composed"]["frame_15"]["scene_rgb32"],
                         hw["uhd-tiles"]["frame_15"]["scene_rgb32"])
        self.assertEqual(hw["cg-panel"]["frame_2"]["back_rgb32"],
                         hw["uhd-to-panel"]["frame_2"]["back_rgb32"])

    def test_archive_summary(self):
        data = read_json("images")
        self.assertEqual(set(data), set(read_json("verification")["verified_profiles"]))
        vis = [v["archives"]["vis"] for v in data.values()]
        self.assertEqual(sum(a["entries"] for a in vis), 4541)
        self.assertEqual(sum(a["uhd"] for a in vis), 4538)
        self.assertEqual(sum(v["type3"]["1920x1080"] for v in data.values()), 373)
        self.assertTrue(all(list(v["type3"]) == ["1920x1080"] for v in data.values()))
        cg = read_json("cg_path")
        self.assertEqual(set(cg), set(data))
        for row in cg.values():
            self.assertEqual(row["pivot_pixels"], [1920, 1080])
            self.assertIn(row["thumbnail_literals"], [[[200, 113]], [[160, 90]]])
            self.assertEqual(row["depth_literal"], 2000)
            self.assertIn(1000, row["scale_literals"])
            for name in ("GraphLoad", "PrimSetSprt"):
                self.assertEqual(row["direct_paths"][name][0], row["hcb_offset"])

    def test_custom_thumbnail(self):
        for case, dims, destination in (("vis", [200, 113], 6), ("stars", [160, 90], 6),
                                        ("max", [200, 150], 7), ("restore", [96, 72], 8)):
            name = "hcb_preview_" + case
            frame = self.frames[name]
            self.assertEqual(frame["views"][-1], dims)
            self.assertEqual(self.calls(name, "read"), [["read", destination + 4, destination]])
            self.assertEqual(self.calls(name, "view")[-2:], [["view", *frame["views"][0]]] * 2)
            # 200x150 is taller than the one-eighth 240x135 image at 1080p.
            source = destination + (3 if case == "max" else 2)
            self.assertEqual(self.calls(name, "texture")[-2], ["texture", source])

    def test_layer_order_and_geometry(self):
        order = self.calls("hcb_order", "solid")
        self.assertEqual([r[1][0] for r in order], [32.5, 65.5, 43.5])
        self.assertEqual(order[1][1][4] >> 24, 113)
        self.assertFalse(self.calls("hcb_detach", "solid"))
        self.assertFalse(self.calls("hidden", "draw"))
        self.assertFalse(self.calls("outside", "draw"))
        self.assertEqual(self.calls("hcb_mix", "solid")[0][1][4], 0x4b78d237)
        layers = self.calls("hcb_overlay", "draw", "solid")
        self.assertEqual(len(layers), 142)
        self.assertEqual(layers[135][1][:2], [2976.5,1742.5])
        self.assertEqual(layers[-2][-1][5:], [1/256,1/256])
        self.assertEqual(layers[-1][1], [3265.5,1853.5,.5,1,0xff1a94cf])

    def test_history_and_masks(self):
        for case in ("history", "history_transform"):
            self.assertEqual(self.calls(case, "texture"), [["texture",4],["texture",0]])
            self.assertEqual(self.calls(case, "draw")[0][-1][5:], [3840/4096,2160/4096])
        self.assertEqual(self.calls("mask_test", "read", "mask", "upload"),
                         [["read",3,1],["mask",1,3840,2160],["upload",1,5]])
        self.assertEqual(self.calls("mask_test", "draw")[0][1][4], 0x80ffffff)
        self.assertEqual(self.calls("fade_rect", "solid")[0][1], [36.5,-.5,.5,1,0x80000000])
        self.assertEqual(self.calls("fade_out_500", "solid")[1][1][4], 0x7f000000)
        self.assertEqual(self.calls("fade_in_500", "solid")[1][1][4], 0x80000000)
        self.assertEqual(len(self.calls("fade_in_1000", "solid")), 2)
        self.assertEqual(len(self.calls("fade_out_1000", "solid")), 3)
        self.assertIn(["stage",0,4,10], self.calls("mask_soft_750", "stage"))
        self.assertFalse(self.calls("mask_soft_1000", "draw"))

    def test_studio_extension_and_input_guards(self):
        with TemporaryDirectory(prefix="fvp-scene-") as tmp:
            script = Path(tmp) / "scene.hcb"
            script.write_bytes(rc.layer_demo())
            args = ["scene", script, "2560x1600"]
            old, = run(MODEL, [*args, "21=3840x2160"])
            extended, = run(MODEL, [*args, "studio", "21=3840x2160"])
            self.assertEqual(old["views"][0], [640,480])
            self.assertEqual(extended, self.frames["hcb_card"])
            run(MODEL, args, "provide SLOT")
            run(MODEL, [*args,"21=64x64","21=1x2"], "duplicate")
            run(MODEL, [*args,"4096=12x12"], "invalid or duplicate")
            script.write_bytes(rc.transition("art/wipe"))
            run(MODEL, [*args,"studio","mask=1920x1080"], "mask must match")
            run(MODEL, [*args,"studio","mask=3840x2160","ticks=300001"], "frame delta")
        for size in ("4097x2160", "7x32"):
            run(MODEL, ["render",size,"3840x2160"], "canvas dimensions")
        run(MODEL, ["render","1920x1080","1x65536"], "monitor dimensions")
        run(MODEL, ["render","3840x2160","2560x1600","image=5000x5000"], "tile grid")

    def test_recorded_hardware_matrix(self):
        hardware = read_json("hardware")
        validate_hardware(hardware)
        gpu = hardware["probe"]
        self.assertEqual(gpu["uhd-mask"]["scene_rgb32"], gpu["uhd-mask-soft"]["back_rgb32"])
        self.assertEqual(gpu["uhd-history"]["back_rgb32"], gpu["uhd-tiles"]["scene_rgb32"])
        self.assertEqual(gpu["uhd-preview"]["preview_reads"], 1)
        self.assertLess(gpu["hd-to-uhd"]["back_stripes"], 8294400 // 2)
        players = hardware["player"]
        for k in ("uhd-overlay", "uhd-mask", "uhd-history", "uhd-to-panel"):
            self.assertEqual(gpu[k]["back_rgb32"], players[k]["frame_15"]["back_rgb32"])
        self.assertEqual(players["uhd-mask-passthrough"]["frame_15"], players["uhd-mask"]["frame_15"])


class CatalogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json("catalog")
        cls.raw = catalog_cases.predictions(MODEL)
        cls.pages = codepage_cases.predictions(MODEL)

    def test_enumeration_order_and_filter(self):
        self.assertEqual(sorted(self.data["profiles"].values()), [128]*2+[134]*5)
        for cs in (128, 134):
            for name, row in catalog_cases.lists(MODEL, cs).items():
                recorded = self.data["cases"][name]
                self.assertEqual(row["charset"], cs)
                self.assertEqual(row["records"], recorded["records"])
                self.assertEqual(row["accepted"], [i for i in range(row["records"])
                                                   if i not in recorded["skipped"]])
                self.assertEqual(len(row["accepted"]), recorded["included"])
                self.assertEqual(row["lookup"], recorded["lookup"])
                self.assertEqual(row["growth"], recorded["growth"])
        cases = self.data["cases"]
        self.assertEqual(cases["mixed"]["skipped"], [0, 1, 2, 3, 5, 6, 7, 8])
        self.assertEqual(cases["aliases"]["lookup"], [2, 2, 5, 1, 3])
        self.assertEqual(cases["wide"]["growth"][-4:], [94, 141, 211, 316])
        for row in cases.values():
            self.assertEqual(row["calls"].get("0x43B20", 0), row["records"])
            self.assertEqual(row["calls"].get("0x43AB0", 0), row["included"])
            self.assertEqual(row["calls"]["0x43C70"], 1)

    def test_repaint_and_selector_width(self):
        result = catalog_cases.summary(self.raw)
        self.assertEqual(self.data["synthetic"], result)
        cases = result["cases"]
        self.assertEqual(cases["empty"]["faces"][:2],
                         [[[1, 0, -3], [1, 1, -2]], [[1, 0, -4], [1, 1, -2]]])
        faces = cases["wide"]["faces"]
        self.assertEqual([f[0][-1] for f in faces], [127,128,250,251,252,253,254,255,256,256])
        self.assertEqual([f[1][-1] for f in faces], [127,-2,-2,-5,-4,-3,-2,5,0,0])
        self.assertEqual(cases["mixed"]["faces"][0], [[1,0,0],[1,1,1]])
        self.assertEqual(cases["mixed"]["faces"][1], [[1,0,1],[1,1,1]])
        self.assertEqual(self.data["gdi"], catalog_cases.totals(
            {k: v for k, v in self.raw.items() if k != "wide"}))

    def test_font_persistence(self):
        reopened = catalog_cases.restart_summary(catalog_cases.restarts(MODEL))
        self.assertEqual(reopened, self.data["restarts"])
        self.assertEqual([v["start"] for v in reopened.values()], [0, 0, 1, 0])
        self.assertEqual([v["body"] for v in reopened.values()], [1, 0, -1, -1])
        self.assertEqual([v["ruby"] for v in reopened.values()], [-2]*4)

    def test_raster_lifecycle(self):
        ws = self.data["workspace"]
        layouts = {s["name"]: s["size"] for s in read_json("structures")}
        self.assertEqual(ws["object_bytes"], layouts["FontRaster"])
        self.assertEqual(ws["header"], [40,384,-272,1,8,0,0,0,0,2,2,0,16777215])
        self.assertEqual(ws["growth"], [144,712])
        self.assertEqual(ws["calls"], ["CreateCompatibleDC", "CreateDIBSection", "SelectObject",
                                       "SetTextColor", "SetBkMode", "SelectObject", "DeleteObject", "DeleteDC"])
        self.assertEqual(layouts["MultibyteInfo"], 0x220)

    def test_code_page_boundaries(self):
        results = codepage_cases.summary(self.pages)
        recorded = read_json("codepages")
        self.assertEqual(results, recorded["cases"])
        self.assertEqual(set(recorded["verified_profiles"]), set(self.data["profiles"]))
        self.assertEqual(sum(recorded["script_checks"].values()), 354)
        for cp, (table, _) in self.pages.items():
            self.assertEqual((table["requested"], len(table["lead"])), (cp, 256))
            self.assertEqual(set(table["lead"]) - {0, 1}, set())
        self.assertEqual(results["932"]["ranges"], [[129,159],[224,252]])
        self.assertEqual(results["936"]["ranges"], [[129,254]])
        self.assertEqual(results["1361"]["ranges"], [[129,211],[216,222],[224,249]])
        self.assertEqual(results["65001"]["effective"], 0)
        self.assertEqual(results["65001"]["words"], list(codepage_cases.PAIRS))
        self.assertEqual([len(results[str(c)]["words"]) for c in codepage_cases.PAGES],
                         [19,12,12,12,18,24,24])

    def test_page_independent_of_catalog(self):
        script = codepage_cases.script()
        for cp in (932, 936):
            rows = trace(MODEL, script, codepage=cp, catalog=b"", mounts=MOUNTS["gaiji"], text_pixels=True)
            for row in rows:
                if "text" in row:
                    self.assertIn("faces", row["text"])
                    del row["text"]["faces"]
            self.assertEqual(rows, self.pages[cp][1])
        self.assertNotEqual(self.pages[932][1], self.pages[936][1])

    def test_catalog_validation(self):
        f = catalog_cases.empty()
        for data, message in [(b"4 0 414 -", "length"), (b"4 0 gg -", "field"),
                              (b"4 0 00 -", "field"), (b"4 256 41 -", "record"),
                              (b"4 128 " + b"11"*32 + b" -", "length"),
                              (b"4 128 41 -\n"*4097, "limit"), (b"4 128 41", "expected type")]:
            trace(MODEL, f, catalog=data, expected_error=message)
        trace(MODEL, f, gdi=True, expected_error="requires a catalog")
        trace(MODEL, f, codepage=999, expected_error="unverified code page")
        run(MODEL, ["font-list", "1"], expected_error="128 or 134")
        run(MODEL, ["codepage", "65535"], expected_error="unverified code page")
        bad = Fixture().label("main").emit("init", 0, 0).call("TextSuspendChr", 0, "XX").emit("ret")
        data = bad.finish().replace(b"XX", b"A\xa1")
        trace(MODEL, data, codepage=932)
        trace(MODEL, data, codepage=936, expected_error="truncated synthetic character")


class FontTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = read_json("textures")
        cls.rows = text_stage.predictions(MODEL, None)
        cls.fixture = cls.data["fixture"]
        cls.frames = text_stage.frames(cls.rows)

    def test_original_header_and_schedule(self):
        self.assertEqual((ROOT/"tests/font_stage.hpp").read_text(encoding="ascii"), fixtures.font_header())
        self.assertEqual(text_stage.summarize(self.rows),
                         {k:self.fixture[k] for k in ("digest","timeline")})
        calls = self.fixture["calls"]
        checks = text_stage.check_history(self.rows, calls)
        self.assertEqual(checks, {k:self.fixture["per_image"][k] for k in checks})
        self.assertEqual(self.fixture["per_image"]["ruby"], 4)
        self.assertEqual(self.fixture["per_image"]["glyphs"], 20)

    def test_gdi_report(self):
        d = read_json("fonts")
        self.assertEqual(tuple(f["requested"] for f in d["families"]), font_cases.FAMILIES)
        self.assertEqual(d["per_image"], font_cases.totals(d["families"]))
        for f in d["families"]:
            self.assertEqual([s["word"] for s in f["samples"]], [q[0] for q in font_cases.PROBES])
            for s in f["samples"]:
                size, edge, shadow = s["style"]
                self.assertEqual(s["request"], -((4*size-2*edge-shadow)*95//100))
                self.assertEqual(sum(s["classes"]), 384*272)
                self.assertEqual(s["measure"], s["width"])
                self.assertEqual(s["width"], (s["geometry"][4]+2*edge+shadow+3)//4)
        self.assertEqual([f["scripts"][1]["states"][0][2] for f in d["families"][:2]], [2,1])

    def test_published_columns(self):
        first = text_stage.snapshots(self.rows)[0]["text"]
        self.assertTrue(any(first["surfaces"][0][-1]))
        self.assertFalse(any(first["layers"][0]["sharp"]))
        layers = [r["text"]["layers"][0] for r in self.frames]
        for q,n in zip(layers, (8,21,47)):
            self.assertTrue(q["visible"] and q["detail"] and q["different"])
            self.assertFalse(any(v for i,v in enumerate(q["base"]) if i % 241 >= n))
            self.assertFalse(any(v for i,v in enumerate(q["sharp"]) if i % 482 >= 2*n))
        self.assertEqual(layers[3], layers[4])
        for k in ("base","sharp"):
            self.assertFalse(any(layers[5][k]))
        self.assertTrue(layers[6]["detail"])
        self.assertFalse(any(layers[6]["sharp"][:2*49*482]))
        self.assertEqual(layers[6],layers[7])

    def test_clipped_rows(self):
        for key in ("gdi","fixture"):
            for q in self.data[key]["clip_cases"]:
                x,y,w,h = q["rect"]
                nx = max(0,min(241,x+w)-max(0,x))
                ny = max(0,min(87,y+h)-max(0,y))
                self.assertEqual(q["pixels"], nx*ny)
                self.assertEqual(q["lines"], ny if nx else 0)
            self.assertEqual(len(self.data[key]["clip_cases"]),12)

    def test_2x_plans_and_pixel_patch(self):
        self.assertEqual(text_stage.verify_plans(MODEL,self.rows),self.fixture["plans"])
        patch = self.fixture["patch"]
        self.assertTrue(patch["aligned_same"])
        text_stage.verify_patch(self.frames[3]["text"]["layers"][0], dict(patch, aligned=patch["sharp"]))
        self.assertNotIn("patch",self.data["gdi"])
        for name in ("gdi","fixture"):
            case = self.data[name]
            for i,(t,g) in enumerate(zip(case["timeline"],case["gpu"],strict=True)):
                self.assertEqual(g["sharp_exact"],text_stage.UHD)
                self.assertEqual(g["aligned_exact"],text_stage.UHD)
                for delta in (t["duplicate_delta"],g["legacy_delta"],g["linear_delta"]):
                    self.assertEqual(delta > 0, i != 5)

    def test_2x_projects_after_camera_and_parent_transforms(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"mixed.hcb"
            for hcb,args,count in ((fixtures.layer_mix(), ["7=768x512","12=300x510"],10),
                                   (fixtures.projected_card(), ["21=3840x2160"],135)):
                path.write_bytes(hcb)
                cmd = ["scene",path,"3840x2160",*args]
                source, = run(MODEL,cmd)
                hd, = run(MODEL,[*cmd,"align-2x"])
                def quads(plan):
                    return [q for q in plan["calls"] if q[0] in ("solid","draw")]
                self.assertEqual(len(quads(hd)),count+1)
                for a,b in zip(quads(source),quads(hd)[:-1],strict=True):
                    self.assertEqual(a[0],b[0])
                    for x,y in zip(a[1:],b[1:]):
                        self.assertEqual(x[2:],y[2:])
                        for v,w in zip(x[:2],y[:2]):
                            self.assertAlmostEqual(2*v+.5,w,delta=1/1024)
                managed = [q[2:4] for q in hd["calls"] if q[0]=="alloc" and q[-1]==1]
                if count == 135:
                    self.assertEqual(managed,[[256,256]]*135)
                else:
                    self.assertEqual(managed.count([2048,512]),1)
                    self.assertEqual(hd["hd_layers"],[[3,19,1600,360,0,0,0]])
            path.write_bytes(fixtures.transition("art/wipe",True,14))
            plan, = run(MODEL,["scene",path,"3840x2160","fit-2x","mask=1920x1080"])
            self.assertIn(["mask",1,3840,2160,1920,1080], plan["calls"])

    def test_2x_input_limits(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp)/"stage.hcb"
            path.write_bytes(fixtures.font_stage())
            for opts,error in ((["1920x1080","fit-2x"],"2x pass needs"),
                               (["3840x2160","center-zero","align-2x"],"2x pass needs"),
                               (["3840x2160","fit-2x","align-2x"],"choose one"),
                               (["3840x2160","font=One","font=Two"],"expected one font family")):
                run(MODEL,["scene",path,*opts],error)
            run(MODEL,["settings-boot",path,"--hd-text"],"text snapshots require")
            run(MODEL,["trace",path,"--font"],"expected a single")
        script = Fixture().label("main").emit("init",0,0).call("TextBuff",1,1024,512)
        trace(MODEL,script.call("TextPrint",1,"S").emit("ret").finish(),text_pixels=True,
              expected_error="text snapshot pixel limit")

    def test_external_and_saved_text(self):
        for f in (fixtures.gaiji_print,fixtures.save_words,fixtures.save_typing,fixtures.save_styled):
            raw = trace(MODEL,f(),**options(f.__name__))
            hd = trace(MODEL,f(),hd_text=True,**options(f.__name__))
            layers = [row["text"].pop("layers") for row in hd if "text" in row]
            self.assertEqual(raw,hd)
            self.assertTrue(any(q["detail"] for q in layers[-1]))
            if f == fixtures.gaiji_print:
                self.assertEqual([q[0]["detail"] for q in layers],[126,221,264,328,528,824])
            elif f == fixtures.save_styled:
                self.assertEqual([q["slot"] for q in layers[-1]],[4,9])
                self.assertEqual(layers[-1][1],layers[2][1])

    def test_text_trace_summary(self):
        compact = trace(MODEL,fixtures.font_stage(),hd_text=True,**text_stage.OPTS)
        for detailed,short in zip(text_stage.snapshots(self.rows),text_stage.snapshots(compact),strict=True):
            t = short["text"]
            self.assertNotIn("surfaces",t)
            self.assertEqual(t["layers"][0],{k:v for k,v in detailed["text"]["layers"][0].items()
                                             if k not in ("base","sharp")})

    @unittest.skipUnless(sys.platform == "win32","GDI requires Windows")
    def test_gdi_measurement(self):
        # Windows can substitute a different family. Compare within this run.
        records = run(MODEL,["font","MS PGothic"],stdin=b"73 24 0 0\n87 24 0 0\n32 24 0 0\n")
        self.assertEqual(len(records),3)
        self.assertTrue(records[0]["face"])
        self.assertEqual(records[-1]["classes"],[384*272,0,0,0])
        for r in records:
            self.assertEqual(r["size"],[r["measure"],24])
        run(MODEL,["font","A"*32],"ASCII font family",stdin=b"73 24 0 0\n")
        run(MODEL,["font","Arial"],"invalid font probe",stdin=b"73 0 0 0\n")
        run(MODEL,["font","Arial"],"invalid font probe",stdin=b"73 8 12 12\n")
        run(MODEL,["font","Arial"],"empty font probe",stdin=b"\n")


if __name__ == "__main__":
    unittest.main()
