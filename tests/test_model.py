"""Offline regression suite. No commercial software or optional packages needed."""
from pathlib import Path
import struct
import sys
import unittest

from fixtures import ROOT, Fixture, demo, header, read_json, numeric, control, NAMES
from support import DEFAULT_MODEL, SCREENS, LIMITS, cases, digest, run, screen_args, summary, trace
from glyphs import glyph_cases, predictions
from hcb import analyse, bind
from generate import generate, generate_layout
from read import lift, pseudocode, query

MODEL = Path(sys.argv.pop(1)).resolve() if len(sys.argv) > 1 and not sys.argv[1].startswith("-") else DEFAULT_MODEL


class OfflineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.traces = {name: trace(MODEL, data, screens) for name, data, screens in cases()}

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
        f = Fixture().label("main").emit("init", 0, 0).call("AudioPlay", 0, 0).emit("ret")
        trace(MODEL, f.finish(), expected_error="unmodelled syscall")
        f = Fixture().label("main").emit("init", 0, 0).push(8).push(0).emit("div").emit("retv")
        trace(MODEL, f.finish(), expected_error="integer division")
        bad = bytearray(demo())
        struct.pack_into("<I", bad, header(bad).end, 5)
        trace(MODEL, bad, expected_error="invalid entry")


if __name__ == "__main__":
    unittest.main()
