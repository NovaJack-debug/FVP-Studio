"""Observe only the fields that the C++ trace exports, in the same order."""
from fixtures import header, require
from controls_oracle import Controls
from oracle import Reference, ENGINE, MANAGER, THREAD, GLOBALS, TEXT, VIDEO
from save_oracle import NAMES as SAVES, SaveProbe


DIALOGS = {"Debmess", "SysProjFolder", "ExitDialog", "InputSetClick"}
LIPS = ENGINE + 0x683E74


def effect(r, name, i):
    if name in SAVES:
        return r.saves.effect()
    if name.startswith("Movie"):
        return r.movie.effect()
    if name in ("LipAnim", "LipSync"):
        tracks = [[r.read(LIPS+0x8C, "<H")[0], *r.read(LIPS+0x84, "<4H")]]
        for n in range(4):
            fields = r.read(LIPS+8+0x20*n, "<3Bx11h")
            prim = ENGINE + 0x61DD64 + 0x34*fields[4]
            tracks.append([*fields, *r.read(prim+6, "<B5xh")])
        return tracks
    if name.startswith(("Sound", "Audio")):
        return r.sound.effect(name, i)
    if name == "GaijiLoad":
        return r.text.gaiji()
    if name == "TextRepaint":
        return r.text.repaint()
    if name in DIALOGS:
        return r.system.effect(name)
    if name.startswith("Prim") and 0 <= i <= 4095:
        addr = ENGINE + 0x61DD64 + 0x34 * i
        return [*r.read(addr + 4, "<5B"), *r.read(addr + 12, "<h"),
                *r.read(addr + 18, "<12h"), *r.read(addr + 46, "<3h"),
                *r.read(addr + 10, "<h"), *r.read(addr + 14, "<2h"), *r.read(addr + 42, "<2h"),
                r.word(ENGINE + 0x651D64)]
    if name in ("GraphLoad", "GraphRGB") and 0 <= i <= 4095:
        if r.cards:
            return r.cards.effect(i)
        return list(r.read(ENGINE + 0x101064 + i * 0x51C + 0x508, "<B"))
    if name.startswith("Parts") and 0 <= i <= 63:
        return r.cards.parts_effect(i)
    if name == "ExitMode":
        return [*r.read(MANAGER + 0x81, "<B"), *r.read(ENGINE + 0x651D68, "<B")]
    if name in ("Dissolve", "DissolveWait"):
        return [*r.read(ENGINE + 0x101010, "<4i"), *r.read(ENGINE + 0x100FF0, "<4h")]
    if name == "V3DSet":
        return list(r.read(ENGINE + 0x6A65F0, "<3i"))
    if name in ("HistorySet", "HistoryGet"):
        count, current, data = r.read(ENGINE + 0x6A49C0, "<3I")
        a, b, num = r.read(data + 12*current, "<IIi")
        return [count, current, *(len(r.cstring(ptr)) if ptr else 0 for ptr in (a, b)), num]
    if name in ("TextFontSet", "TextFontName"):
        return [r.word(ENGINE + 0x6A66C4)]
    if name == "TextSuspendChr" and 0 <= i < 32:
        obj = TEXT + i * 0x648 + 0x5EC
        length, capacity = r.read(obj + 20, "<2I")
        require(length <= capacity < 256, "character buffer")
        words = r.read(obj + 4 if capacity < 8 else r.word(obj + 4), f"<{length}H")
        return [length, sum(n * w for n, w in enumerate(words, 1))]
    if name.startswith("Text") and 0 <= i < 32:
        addr = TEXT + i * 0x648
        return [*r.read(addr + 0x590, "<hBbBBBBIII"), r.read(addr + 0x5A5, "<B")[0],
                r.read(addr + 0x5A4, "<B")[0], r.read(addr + 0x5A6, "<B")[0],
                *r.read(addr + 0x5A8, "<5h"), r.read(addr + 0x5B4, "<h")[0],
                r.read(addr + 0x5D7, "<B")[0], r.read(addr + 0x5DA, "<B")[0],
                r.read(addr + 0x5E0, "<i")[0], *r.read(addr + 0x5E8, "<hh"),
                *r.read(addr + 0x5DC, "<hh"), r.read(addr + 0x5D9, "<B")[0], r.print_lengths[i]]
    if name == "WindowMode":
        return [r.word(VIDEO + 0x1FC), r.read(VIDEO + 0x201, "<B")[0],
                r.read(MANAGER + 0x80, "<B")[0]]
    if name == "SaveThumbSize":
        return list(r.read(VIDEO + 0x2C0, "<2i"))
    if name == "ColorSet" and 0 <= i < 256:
        return [r.word(ENGINE + 0x6A44C0 + i * 4)]
    if name in ("FlagGet", "FlagSet") and 0 <= i < 2048:
        return [(r.read(ENGINE + 0x6A48C0 + (i >> 3), "<B")[0] >> (i & 7)) & 1]
    if name in ("ControlMask", "ControlPulse"):
        return [r.read(MANAGER + 0x458, "<B")[0], r.read(ENGINE + 0xFD8, "<B")[0]]
    return r.controls.effect(name, i)


def begin_step(r, thread, h, fixture):
    at, sp, bp = r.read(thread + 0x81C, "<3I")
    require(4 <= at < h.end and sp <= 256 and bp <= 256 and (bp <= sp or fixture[at] == 1),
            "unexpected reference state")
    op = fixture[at]
    row = dict(at=at, op=op)
    if op == 3:
        call = h.calls[int.from_bytes(fixture[at + 1:at + 3], "little")]
        require(sp >= call["arity"], "syscall frame")
        first = thread + 8 + 8 * (sp - call["arity"])
        row["native"] = call["name"]
        row["index"] = (r.read(first + 4, "<i")[0] if call["arity"]
                        and r.slot(first)[0] == 2 else -1)
    return row


def end_step(r, thread, h, row):
    pc, sp, bp = r.read(thread + 0x81C, "<3I")
    require(sp <= 256 and bp <= sp, "invalid reference stack")
    stack = [list(r.slot(thread + 8 + i * 8)) for i in range(sp)]
    parent = bp
    while parent:
        frame = r.read(thread + 8 * parent, "<BBHI")
        stack[parent - 1] = [7, *frame]
        require(frame[2] < parent, "invalid frame chain")
        parent = frame[2]
    row.update(pc=pc, sp=sp, bp=bp, stack=stack,
               result=list(r.slot(thread + 0x814)),
               globals=[list(r.slot(GLOBALS + 8 * i)) for i in
                        range(min(8, h.globals + h.volatile))])
    row["yield"] = r.read(thread + 0x810, "<B")[0]
    if row["op"] == 3:
        row["effect"] = effect(r, row["native"], row["index"])
        if r.mounted and r.mounted.last:
            row["resource"], r.mounted.last = r.mounted.last, None
        if row["native"] in ("TextPrint", "TextRepaint"):
            row["text"] = r.text.snapshot()


def native_trace(image, fixture, available=(), limit=20000, frames=None, cards=None, schedule=False,
                 confirm=False, mounts=None, movies=None, slot_check=None, startup=None, stream=None,
                 reference=Reference, voices=None):
    """Internal tests pass original synthetic programs from fixtures.py only."""
    h = header(fixture)
    r = reference(image)
    r.display(h.mode, available)
    r.load_fixture(fixture, h)
    r.init_layers()
    if any(c["name"] in DIALOGS for c in h.calls):
        from system_oracle import SystemProbe
        r.system = SystemProbe(r, confirm)
    r.cards = None
    r.mounted = None
    if mounts:
        from resources_oracle import ResourceProbe
        r.mounted = ResourceProbe(r, mounts)
    saves = any(c["name"] in SAVES for c in h.calls)
    if cards or mounts or saves:
        from graph_oracle import GraphProbe
        r.cards = GraphProbe(r, cards or {}, bool(mounts))
    else:
        r.graph_source()
    parts = any(c["name"].startswith("Parts") for c in h.calls)
    moving = any(c["name"].startswith(("Motion", "V3DMotion", "Snow", "Lip")) for c in h.calls)
    # Snapshot serializers include the complete free lists even for scripts
    # with no active animation. Run the native pool constructors in that case.
    r.controls = Controls(r, parts or moving or saves)
    if saves:
        from fixtures import save_resume
        r.saves = SaveProbe(r, fixture == save_resume())
    if saves or any(c["name"].startswith("Lip") for c in h.calls):
        r.controls.invoke(0x424060, LIPS)
    if voices:
        from voices_oracle import SharedBank
        require(schedule and not stream, "use only one stream probe")
        r.sound = SharedBank(r, image, voices)
    elif stream:
        from stream_oracle import SilentStream
        require(schedule, "use scheduled stream probes")
        r.sound = SilentStream(image, *stream[:-1], host=r, slot=stream[-1])
    elif saves or any(c["name"].startswith(("Sound", "Audio", "Lip", "Movie")) for c in h.calls):
        from sound_oracle import SoundProbe
        r.sound = SoundProbe(r)
    if saves or any(c["name"].startswith("Movie") for c in h.calls):
        from movie_oracle import MovieProbe
        r.movie = MovieProbe(r, movies)
    if any(c["name"] in ("GaijiLoad", "TextRepaint", "TextPrint") for c in h.calls):
        from text_oracle import TextProbe
        r.text = TextProbe(r)
    if parts or saves:
        from graph_oracle import PARTS, TRACKS
        require(r.cards, "Parts fixtures require test cards")
        r.controls.invoke(0x4227D0, TRACKS)
        for i in range(64):
            r.controls.invoke(0x441C50, PARTS + i * 0x34)
    if saves or any(c["name"].startswith("History") for c in h.calls):
        r.controls.invoke(0x442BE0, ENGINE + 0x6A49C0)
    if any(c["name"] == "TextSuspendChr" for c in h.calls):
        for i in range(32):
            r.pack(TEXT + i * 0x648 + 0x5EC + 24, "<I", 7)
    samples = iter(frames or ())
    r.start_thread(h.entry)
    if startup:
        startup(r)
    if schedule:
        yield from scheduled(r, h, fixture, frames, limit, slot_check, bool(voices))
        return
    r.resume()
    for _ in range(limit):
        row = begin_step(r, THREAD, h, fixture)
        heavy = row.get("native", "").startswith(("Graph", "Parts", "Snow", "Gaiji", "Text", "Sound", "Audio"))
        r.step(8000000 if heavy or row.get("native") in SAVES else 50000)
        end_step(r, THREAD, h, row)
        yield row
        if row["yield"] and not row["sp"]:
            require(next(samples, None) is None, "unused input sample")
            return
        if row["yield"]:
            if frames is not None:
                r.controls.tick(next(samples))
            r.resume()
    raise ValueError("reference instruction budget reached")


def scheduled(r, h, fixture, frames, limit, slot_check=None, voices=False):
    """Run the actual 32-slot sweep. Observe the interpreter before/after dispatch."""
    from oracle import STEP, AFTER, ESI, EBX, ESP, STACK, UC_HOOK_CODE
    for i in range(1, 32):
        r.controls.invoke(0x4454E0, THREAD + i * 0xB28, ENGINE)
    pending = None

    def observe(cpu, pc, size, _):
        nonlocal pending, limit
        slot = r.word(ENGINE + 0x6A66D0)
        thread = THREAD + slot * 0xB28
        require(slot < 32 and cpu.reg_read(ESI) == thread, "unexpected scheduler thread")
        if pc == STEP:
            limit -= 1
            require(limit >= 0 and pending is None, "invalid scheduler step")
            pending = begin_step(r, thread, h, fixture)
        else:
            end_step(r, thread, h, pending)
            state, wait = r.read(thread + 0x808, "<Ii")
            pending.update(thread=slot, frame=frame, state=state, wait=wait)
            if hasattr(r, "record_references"):
                r.record_references(pending)
            output.append(pending)
            pending = None

    for site in (STEP, AFTER):
        r.cpu.hook_add(UC_HOOK_CODE, observe, begin=site, end=site)
    # The following text loop shares this PC with our end-of-sweep stop.
    # Once Unicorn has translated the loop, enforce the boundary explicitly.
    def sweep_end(cpu, pc, size, _):
        if sweeping:
            cpu.emu_stop()
    r.cpu.hook_add(UC_HOOK_CODE, sweep_end, begin=0x43F699, end=0x43F699)
    for frame, sample in enumerate(frames, 1):
        streaming = hasattr(getattr(r, "sound", None), "dispatch")
        fields = 10 + sample[9]*3
        r.controls.poll(sample[:fields] if streaming else sample)
        if hasattr(r, "sound"):
            if streaming:
                if voices:
                    r.sound.frame = frame
                r.sound.dispatch(sample[fields:])
            r.sound.advance(sample[0])
        output = []
        r.regs([(ESI, ENGINE), (ESP, STACK), (EBX, 0)])
        sweeping = True
        resume = hasattr(r, "saves") and r.read(ENGINE+0xFD9, "<B")[0]
        r.run(0x43F61C if resume else 0x43F63B, 0x43F699, r.sound.run_limit if streaming else 5000000)
        sweeping = False
        if streaming:
            r.sound.dispatch()
        require(pending is None and r.cpu.reg_read(ESP) == STACK, "scheduler state")
        yield from output
        r.controls.advance(sample[0])
        if hasattr(r, "saves"):
            r.saves.finish()
            if slot_check:
                slot_check(frame, r.saves)
        threads = []
        for i in range(32):
            t = THREAD + i * 0xB28
            state, wait = r.read(t + 0x808, "<Ii")
            if state:
                threads.append([i, state, wait, *r.read(t + 0x81C, "<3I")])
        summary = dict(frame=frame, ticks=sample[0], exit=r.read(MANAGER + 0x6A6B94, "<B")[0],
                       threads=threads, transition=[r.word(ENGINE + 0x101010),
                                                   r.read(ENGINE + 0x10101C, "<i")[0]])
        if hasattr(r, "text"):
            summary["text"] = r.text.snapshot()
        if hasattr(r, "saves"):
            summary["save"] = r.saves.effect()
            if r.saves.reloads:
                summary["reloads"] = r.saves.reloads
        if hasattr(r, "record_references"):
            r.record_references(summary)
        if voices:
            summary["voices"] = r.sound.snapshot()
        yield summary
