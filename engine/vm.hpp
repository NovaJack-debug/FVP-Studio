#pragma once
#include "controls.hpp"
#include "motion.hpp"
#include "parts.hpp"
#include "history.hpp"
#include "system.hpp"
#include "resources.hpp"
#include "gaiji.hpp"
#include "typeset.hpp"
#include "sound.hpp"
#include "lips.hpp"
#include "movie.hpp"
#include "save.hpp"
#include <bitset>
#include <set>
#include <utility>

namespace fvp {
// HCB call stores the last two fields at stack[sp]. Init writes the first
// two bytes and advances sp once. The header is at local[-1].
struct Frame {
    Byte args = 0, locals = 0;
    std::uint16_t previous = 0;
    Address resume = 0;
};
static_assert(sizeof(Frame) == 8);

struct Host {
    Display display;
    std::bitset<2048> flags;
    std::set<Address> readOffsets;
    Input input;
    Motion motion;
    Clock clock;
    std::uint32_t randomState = 1; // deterministic per-fixture CRT seed
    bool exitPrompt = false, exitOverlay = false;
    std::bitset<4096> graphs;
    std::array<unsigned, 4096> graphRevisions{};
    Images images;
    Parts parts;
    Backlog backlog;
    Fonts fonts;
    Platform platform;
    Resources resources;
    Gaiji gaiji;
    Typesetter typeset;
    SoundBank sound;
    Lips lips;
    Movie movie;
    Saves saves;

    void mountImage(Images& bank, int id, Value path, Values& values, bool sheet) {
        if (!resources.enabled()) return;
        if (path.is(Tag::Nil)) bank.erase(id);
        if (!path.text()) return;
        Image image(resources.load(values.text(path), platform.projectFolder));
        check((image.type == 2) == sheet, "wrong resource type for Graph/Parts");
        std::uint64_t bytes = image.source.size();
        for (const auto* current : {&images, &parts.sheets})
            for (const auto& item : *current)
                if (current != &bank || item.first != id) bytes += item.second.source.size();
        check(bytes <= (128u << 20), "mounted image budget exceeded");
        bank.insert_or_assign(id, std::move(image));
    }

    Value markLiteral(Value value) {
        if (value.is(Tag::Literal) && value.bits < 0x800000)
            return Value::boolean(readOffsets.insert(value.bits).second);
        return {};
    }

    void advance(int ticks) {
        clock.advance(ticks, exitOverlay, input.state);
        if (!exitOverlay) parts.advance(display, images, clock.animationTicks);
        motion.advance(display, exitOverlay, clock.animationTicks);
        lips.advance(display, exitOverlay, clock.animationTicks, sound);
        for (auto& s : display.snow)
            s.advance(clock.animationTicks, display.presentation.canvas, randomState);
    }

    Value invoke(const Native& fn, const Value* a, bool& pause, Values& values, bool allowMove) {
        switch (fn.api) {
        case Api::Load: case Api::SaveCreate: case Api::SaveData: case Api::SaveWrite:
            return saves.request(fn.api, a, values, pause, display.thumbnail, images,
                                 graphs, graphRevisions);
        case Api::Movie: return movie.start(a, values, sound);
        case Api::MovieState: return movie.state(a[0]);
        case Api::MovieStop: movie.stop(); break;
        case Api::LipAnim: case Api::LipSync:
            lips.invoke(display, exitOverlay, fn.api, a, sound);
            break;
        case Api::AudioLoad: case Api::AudioPlay: case Api::AudioSilentOn:
        case Api::AudioState: case Api::AudioStop: case Api::AudioType: case Api::AudioVol:
        case Api::SoundLoad: case Api::SoundPlay: case Api::SoundSilentOn:
        case Api::SoundStop: case Api::SoundType: case Api::SoundVol:
        case Api::SoundMasterVol: case Api::SoundTypeVol:
            return sound.invoke(fn, a, values, resources, platform.projectFolder, (input.state & 2) != 0);
        case Api::Debmess: platform.diagnostic(a, values); break;
        case Api::SysProjFolder:
            if (a[0].text()) platform.projectFolder = values.text(a[0]);
            break;
        case Api::ExitDialog:
            input.flash();
            ++platform.questions;
            if (platform.confirmExit) {
                ++platform.closePosts;
                pause = true;
            }
            break;
        case Api::HistoryGet: return backlog.read(a, values);
        case Api::HistorySet: backlog.write(a, values); break;
        case Api::GaijiLoad:
            gaiji.load(a, values, resources, platform.projectFolder);
            break;
        case Api::TextRepaint:
            // Vm supplies speed defaults and the caller's thread number.
            break;
        case Api::TextFontName:
            if (within(a[0], 0, display.fontCount - 1)) return values.makeString(fonts.names[a[0].bits]);
            break;
        case Api::TextFontSet:
            if (within(a[0], -5, display.fontCount - 1))
                display.selectedFont = fonts.select(a[0].integer());
            break;
        case Api::TextSuspendChr:
            if (within(a[0], 0, 31) && a[1].text())
                display.text[a[0].bits].suspendChars = packedCharacters(values.text(a[1]));
            break;
        case Api::MotionAlpha: case Api::MotionAlphaStop: case Api::MotionAlphaTest:
        case Api::MotionAnim: case Api::MotionAnimStop: case Api::MotionAnimTest:
        case Api::MotionMove: case Api::MotionMoveStop: case Api::MotionMoveTest:
        case Api::MotionMoveR: case Api::MotionMoveRStop: case Api::MotionMoveRTest:
        case Api::MotionMoveS2: case Api::MotionMoveS2Stop: case Api::MotionMoveS2Test:
        case Api::MotionMoveZ: case Api::MotionMoveZStop: case Api::MotionMoveZTest:
        case Api::MotionPause:
            return motion.invoke(display, fn.api, a);
        case Api::V3DMotion: case Api::V3DMotionPause: case Api::V3DMotionStop:
        case Api::V3DMotionTest:
            return motion.cameraCall(display, fn.api, a);
        case Api::TimerSet:
            if (within(a[0], 0, 15) && within(a[1], 1, 100000))
                clock.timers[a[0].bits] = {true, 0, a[1].integer()};
            break;
        case Api::TimerGet:
            if (within(a[0], 0, 15)) return clock.timers[a[0].bits].read(a[1]);
            break;
        case Api::TimerSuspend: clock.suspended = !a[0].is(Tag::True); break;
        case Api::IntToText: return intToText(a, values);
        case Api::Rand: return Value::integer(nextRandom(randomState));
        case Api::Snow: case Api::SnowStart: case Api::SnowStop:
            if (within(a[0], 0, 1)) {
                auto& s = display.snow[a[0].bits];
                if (fn.api == Api::Snow) s.configure(a, display.presentation.canvas, randomState);
                else s.running = fn.api == Api::SnowStart;
            }
            break;
        case Api::InputGetState: return {Tag::Int, input.state};
        case Api::InputGetRepeat: return {Tag::Int, input.repeat};
        case Api::InputGetUp: return {Tag::Int, input.up};
        case Api::InputGetDown: return {Tag::Int, input.down};
        case Api::InputGetWheel: return Value::integer(input.wheel);
        case Api::InputGetCursX: return Value::integer(input.x);
        case Api::InputGetCursY: return Value::integer(input.y);
        case Api::InputGetCursIn: return Value::boolean(input.inside);
        case Api::InputGetEvent: return input.event(values);
        case Api::InputFlash: input.flash(); break;
        case Api::CursorChange: assignIf(input.shape, a[0], 0, 3); break;
        case Api::CursorShow: input.visible = !a[0].is(Tag::Nil); break;
        case Api::CursorMove: input.move(a, display.presentation.canvas, allowMove); break;
        case Api::Dissolve:
            display.dissolve.start(a, display.presentation.canvas);
            break;
        case Api::DissolveWait:
            if (display.dissolve.kind && a[0].is(Tag::Nil)) return Value::boolean(true);
            if (display.dissolve.kind) pause = true;
            break;
        case Api::PrimGroupIn: case Api::PrimGroupOut:
        case Api::PrimGroupMove: case Api::PrimExitGroup:
            display.group(fn.api, a);
            break;
        case Api::V3DSet:
            for (int i = 0; i < 3; ++i)
                if (a[i].is(Tag::Int)) display.camera[i] = a[i].integer();
            break;
        case Api::ExitMode:
            if (within(a[0], 1, 2)) exitPrompt = a[0].bits == 1;
            if (within(a[0], 3, 4)) exitOverlay = a[0].bits == 3;
            break; // no pending OS close event in the synthetic host
        case Api::PartsAssign: case Api::PartsLoad: case Api::PartsRGB: case Api::PartsSelect:
        case Api::PartsMotion: case Api::PartsMotionStop: case Api::PartsMotionTest:
        case Api::PartsMotionPause:
            if (fn.api == Api::PartsLoad && within(a[0], 0, 63))
                mountImage(parts.sheets, a[0].integer(), a[1], values, true);
            return parts.invoke(display, images, fn.api, a);
        case Api::PrimHit:
            return Value::boolean(within(a[0], 1, 4095) && hitTest(display, images, input,
                                  a[0].integer(), !a[1].is(Tag::Nil)));
        case Api::GraphRGB:
            if (within(a[0], 0, 4095)) {
                const auto it = images.find(a[0].integer());
                if (it != images.end()) it->second.tint(a + 1);
                invalidateGraph(display, a[0].integer());
            }
            break;
        case Api::GraphLoad:
            if (within(a[0], 0, 4095)) {
                const int id = a[0].integer();
                mountImage(images, id, a[1], values, false);
                auto card = images.find(id);
                if (a[1].is(Tag::Nil)) {
                    graphs.reset(id);
                    if (card != images.end()) card->second.pixels.clear();
                } else if (a[1].text()) {
                    if (card != images.end()) card->second.upload();
                    graphs.set(id);
                    ++graphRevisions[id];
                    invalidateGraph(display, id);
                }
            }
            break;
        case Api::PrimSetAlpha: case Api::PrimSetBlend: case Api::PrimSetDraw:
        case Api::PrimSetNull: case Api::PrimSetOP: case Api::PrimSetRS:
        case Api::PrimSetRS2: case Api::PrimSetSnow: case Api::PrimSetSprt:
        case Api::PrimSetText: case Api::PrimSetTile: case Api::PrimSetUV:
        case Api::PrimSetWH: case Api::PrimSetXY: case Api::PrimSetZ:
            display.setPrimitive(fn.api, a);
            break;
        case Api::TextBuff: case Api::TextClear: case Api::TextColor: case Api::TextFont:
        case Api::TextFormat: case Api::TextFunction: case Api::TextOutSize:
        case Api::TextPause: case Api::TextPos: case Api::TextShadowDist:
        case Api::TextSize: case Api::TextSkip: case Api::TextSpace: case Api::TextSpeed:
            return display.setText(fn.api, a);
        case Api::TextFontCount: return Value::integer(display.fontCount);
        case Api::TextFontGet: return Value::integer(display.selectedFont);
        case Api::TextPrint:
            if (within(a[0], 0, 31) && a[1].text()) {
                const auto length = values.text(a[1]).size();
                check(length <= 511, "TextPrint exceeds original byte limit");
                display.text[a[0].bits].lastPrintBytes = int(length);
                return markLiteral(a[1]);
            }
            break;
        case Api::TextTest: return markLiteral(a[0]);
        case Api::WindowMode: return display.presentation.windowMode(a[0]);
        case Api::SaveThumbSize:
            if (within(a[0], 20, 200) && within(a[1], 15, 150)) {
                display.thumbnail = {a[0].integer(), a[1].integer()};
                display.thumbnailRequests.push_back(display.thumbnail);
            }
            break;
        case Api::ColorSet:
            display.colorSet(a);
            break;
        case Api::FlagSet:
            if (within(a[0], 0, 2047)) flags.set(a[0].bits, !a[1].is(Tag::Nil));
            break;
        case Api::FlagGet:
            return Value::boolean(within(a[0], 0, 2047) && flags.test(a[0].bits));
        case Api::FloatToInt:
            if (!a[0].is(Tag::Float)) return Value::integer(0);
            check(a[0].number() >= -2147483648.0 && a[0].number() < 2147483648.0,
                  "float outside signed 32-bit range");
            return Value::integer(std::int32_t(a[0].number()));
        case Api::ControlMask: input.mask = a[0].is(Tag::Nil); break;
        case Api::ControlPulse: clock.pulse = true; break;
        // Four names share a function with no side effects on these seven builds.
        case Api::BREAKPOINT: case Api::MenuMessSkip: case Api::SysAtSkipName:
        case Api::TitleMenu: break;
        default: throw std::runtime_error("unmodelled syscall " + std::string(fn.name));
        }
        return {};
    }
};

// One cooperative HCB context. A frame and a value share a logical index.
// Keeping them in separate arrays avoids type punning and native pointers.
struct Thread {
    enum : unsigned { Running = 1, Waiting = 2, Sleeping = 4, Printing = 8, Transition = 16 };
    std::array<Value, 256> stack{};
    std::array<Frame, 256> frames{};
    std::bitset<256> isFrame;
    Value result;
    Address pc = 0;
    unsigned sp = 0, bp = 0, state = 0;
    int wait = 0;
    bool yielded = false, entering = true;

    void stop(Values& values) {
        if (!state) return;
        for (unsigned i = 0; i < sp; ++i)
            if (!isFrame[i] && stack[i].managed()) values.put(stack[i], {});
        if (result.managed()) values.put(result, {});
        yielded = true;
        state = 0;
    }
    bool ready(int ticks, int dissolve) {
        if (state & Waiting) {
            wait -= ticks;
            if (wait <= 0) state &= ~Waiting;
        }
        if ((state & Transition) && dissolve <= 1) state &= ~Transition;
        if (state != Running) return false;
        yielded = false;
        return true;
    }

    template<class Runtime> void step(Runtime& vm) {
        const auto& code = vm.code;
        auto& values = vm.values;
        check(state == Running && !yielded, "thread is not runnable");
        check(pc < code.end && code.boundary[pc], "program counter outside code");
        vm.lastNative = nullptr;
        vm.lastIndex = -1;
        const Op op = Op(code.bytes[pc]);
        check(entering == (op == Op::Init), "expected a matching call and init");
        const Address operand = pc + 1;
        pc = code.next(pc);
        switch (op) {
        case Op::Nop: return;
        case Op::Init: enter(code.bytes[operand], code.bytes[operand + 1]); return;
        case Op::Call:
            check(sp < stack.size(), "no room for call frame");
            frames[sp] = {0, 0, std::uint16_t(bp), pc};
            pc = code.u32(operand);
            entering = true;
            return;
        case Op::Sys: nativeCall(vm, code.syscall(code.u16(operand))); return;
        case Op::Ret: case Op::Retv:
            leave(op == Op::Retv ? pop() : Value{}, values);
            return;
        case Op::Jmp: pc = code.u32(operand); return;
        case Op::Jz: {
            const auto condition = pop();
            if (condition.is(Tag::Nil)) pc = code.u32(operand);
            values.release(condition);
            return;
        }
        case Op::Nil: push({}); return;
        case Op::True: push(Value::boolean(true)); return;
        case Op::I32: push({Tag::Int, code.u32(operand)}); return;
        case Op::I16: push(Value::integer(signed16(code.u16(operand)))); return;
        case Op::I8: push(Value::integer(signed8(code.bytes[operand]))); return;
        case Op::F32: push({Tag::Float, code.u32(operand)}); return;
        case Op::Str: push({Tag::Literal, operand + 1}); return;
        case Op::Global: case Op::Local: case Op::Gtable: case Op::Ltable:
        case Op::Setglobal: case Op::Setlocal: case Op::Setgtable: case Op::Setltable: {
            const bool global = op == Op::Global || op == Op::Gtable ||
                                op == Op::Setglobal || op == Op::Setgtable;
            Value& slot = global ? vm.globalSlot(signed16(code.u16(operand)))
                                 : localSlot(signed8(code.bytes[operand]));
            if (op == Op::Global || op == Op::Local) push(values.copy(slot));
            else if (op == Op::Setglobal || op == Op::Setlocal) values.put(slot, pop());
            else if (op == Op::Gtable || op == Op::Ltable) push(values.getElement(slot, pop()));
            else {
                auto value = pop();
                auto key = pop();
                values.setElement(slot, key, value);
            }
            return;
        }
        case Op::Dup:
            requireOperands(1);
            push(values.copy(stack[sp - 1]));
            return;
        case Op::Result:
            push(std::exchange(result, Value{}));
            return;
        case Op::Neg: push(values.negate(pop())); return;
        default: {
            auto rhs = pop();
            auto lhs = pop();
            push(values.binary(op, lhs, rhs));
            return;
        }
        }
    }

private:
    unsigned floor() const { return bp && isFrame[bp - 1] ? bp + frames[bp - 1].locals : 0; }
    void requireOperands(unsigned count) const {
        check(sp >= floor() + count, "operand stack underflow");
    }
    void push(Value v) {
        check(sp < stack.size(), "operand stack full");
        stack[sp++] = v;
    }
    Value pop() {
        requireOperands(1);
        // Native pops and assignments leave plain integers in the inactive
        // slot. No reference to managed storage survives in this copy.
        auto& value = stack[--sp];
        if (value.is(Tag::Int)) return value;
        return std::exchange(value, Value{});
    }
    Value& localSlot(int index) {
        const Frame& f = frames[bp - 1];
        check((index >= 0 && index < f.locals) || (index <= -2 && index >= -1 - f.args),
              "invalid local/argument index");
        return stack[unsigned(int(bp) + index)];
    }
    void enter(Byte args, Byte locals) {
        requireOperands(args);
        check(sp + 1 + locals <= stack.size(), "frame exceeds stack");
        frames[sp].args = args;
        frames[sp].locals = locals;
        stack[sp] = {};
        isFrame.set(sp);
        bp = ++sp;
        for (unsigned i = 0; i < locals; ++i) push({});
        entering = false;
    }
    void leave(Value v, Values& values) {
        values.put(result, v);
        check(bp > 0 && sp == floor(), "unbalanced return");
        const Frame f = frames[bp - 1];
        while (sp > bp) values.release(std::exchange(stack[--sp], Value{}));
        isFrame.reset(--sp);
        bp = f.previous;
        for (unsigned i = 0; i < f.args; ++i) values.release(pop());
        pc = f.resume;
        if (sp == 0) {
            if (result.managed()) values.put(result, {});
            state = 0;
            yielded = true;
        }
    }
    template<class Runtime> void nativeCall(Runtime& vm, const Native& native) {
        requireOperands(native.arity);
        vm.values.put(result, {});
        const Value* args = stack.data() + (sp - native.arity);
        vm.lastNative = &native;
        if (native.arity && args[0].is(Tag::Int)) vm.lastIndex = args[0].integer();
        result = vm.invoke(native, args);
        for (unsigned i = 0; i < native.arity; ++i) vm.values.release(pop());
    }
};

// In-memory continuation. Captures the non-transient globals and all slots,
// never the directory itself. VM values share pool indices within a snapshot.
struct SaveState {
    std::vector<Value> globals;
    std::array<Thread, 32> threads;
    Values values;
    std::array<Timer, 16> timers;
    bool suspended;
    std::array<std::uint32_t, 256> palette;
    Backlog backlog;
    std::array<Primitive, 4096> primitives;
    Motion motion;
    Lips lips;
    std::array<int, 3> camera;
    int exitGroup;
    std::array<Snow, 2> snow;
    bool mask, cursor;
    std::size_t bytes;

    SaveState(const std::vector<Value>& vars, unsigned count, const std::array<Thread, 32>& tasks,
              const Values& v, const Host& host)
        : globals(vars.begin(), vars.begin() + count), threads(tasks), values(v),
          timers(host.clock.timers), suspended(host.clock.suspended), palette(host.display.palette),
          backlog(host.backlog), primitives(host.display.primitives), motion(host.motion),
          lips(host.lips), camera(host.display.camera), exitGroup(host.display.exitGroup),
          snow(host.display.snow), mask(host.input.mask), cursor(host.input.visible),
          bytes(sizeof(SaveState) + v.storage() + count * sizeof(Value)) {
        for (const auto& line : backlog.lines)
            for (const auto& text : line.fields) bytes += text.size();
        for (const auto& f : snow) bytes += f.flakes.size() * (sizeof(Flake)+sizeof(int));
        for (const auto* tracks : {&motion.alpha, &motion.move, &motion.angle, &motion.scale, &motion.depth})
            bytes += tracks->size() * (sizeof(Tween) + 64);
        for (const auto& item : motion.animations)
            bytes += item.second.frames.size() * sizeof(Animation::Frame) + sizeof(Animation) + 64;
    }

    void apply(Host& host) const {
        host.clock.timers = timers;
        host.clock.suspended = suspended;
        host.display.palette = palette;
        host.backlog = backlog;
        host.display.primitives = primitives;
        host.motion = motion;
        host.lips = lips;
        host.display.camera = camera;
        host.display.exitGroup = exitGroup;
        host.display.snow = snow;
        for (auto& field : host.display.snow)
            field.populate(host.display.presentation.canvas, host.randomState);
        host.display.dissolve.kind = 0;
        host.input.mask = mask;
        host.input.visible = cursor;
    }
};

struct Vm {
    const Program& code;
    Values values;
    Host host;
    std::vector<Value> globals;
    std::array<Thread, 32> threads{};
    unsigned current = 0, exitThread = 0;
    bool exitRequested = false;
    const Native* lastNative = nullptr;
    int lastIndex = -1;

    explicit Vm(const Program& program)
        : code(program), values(program), globals(program.globals + program.transient) {
        check(code.emptyExtension(), "only empty HCB extension lists are modelled");
        start(0, program.entry);
    }
    Thread& active() { return threads[current]; }
    int textSpeed(const TextState& t) const {
        if (t.speed >= 0) return t.speed;
        if (!code.transient || !globals[code.globals].is(Tag::Int)) return 0;
        return Value{Tag::Int, globals[code.globals].bits * 700u}.integer();
    }
    bool forceText() const { return (host.input.state & 2) || host.clock.pulse; }
    void finishFrame() {
        auto& s = host.saves;
        if (s.create) {
            std::size_t bytes = 0;
            std::set<const Snapshot*> seen;
            for (const auto* slots : {&s.files, &s.cache})
                for (const auto& item : *slots)
                    if (seen.insert(item.second.get()).second)
                        bytes += item.second->state->bytes + item.second->prefix.size();
            auto state = std::make_shared<SaveState>(globals, code.globals, threads, values, host);
            check(bytes + state->bytes <= (128u << 20), "virtual save memory budget exceeded");
            s.capture(host.display.thumbnail, std::move(state));
        }
        s.flush();
        if (s.load) {
            const auto saved = s.restore();
            const auto& state = *saved->state;
            std::copy(state.globals.begin(), state.globals.end(), globals.begin());
            threads = state.threads;
            for (auto& t : threads) t.result = Value::boolean(true);
            values.restore(state.values);
            state.apply(host);
        }
    }
    void advance(int ticks, bool renderNext = false) {
        auto& layout = host.typeset;
        layout.uploads.clear();
        for (int i = 0; i < 32; ++i) {
            auto& slot = host.display.text[i];
            int owner = layout.advance(i, slot, textSpeed(slot), ticks, host.input, forceText());
            if (owner >= 0) threads.at(unsigned(owner)).state &= ~Thread::Printing;
        }
        host.advance(ticks);
        if (!renderNext) host.movie.advance();
    }
    const Thread& active() const { return threads[current]; }
    void step() { active().step(*this); }
    Value& globalSlot(int index) {
        check(index >= 0 && unsigned(index) < globals.size(), "invalid global index");
        return globals[unsigned(index)];
    }
    void start(unsigned slot, Address address) {
        check(code.startsFunction(address), "ThreadStart expects a function entry");
        check(slot != current || !active().state, "self restart during a native call is unsupported");
        if (!slot) for (auto& t : threads) t.stop(values);
        auto& t = threads.at(slot);
        t.stop(values);
        const int previousWait = t.wait;
        const unsigned previousBase = t.bp;
        t = Thread{};
        t.state = Thread::Running;
        t.pc = address;
        t.wait = previousWait; // inactive storage survives Thread::Start
        t.bp = previousBase;   // Init replaces this on the first instruction
        t.sp = code.bytes[address + 1]; // declared arguments start as nil
    }
    Value invoke(const Native& fn, const Value* a) {
        host.resources.last = {};
        auto& t = active();
        switch (fn.api) {
        case Api::InputSetClick:
            // Registered with arity zero. The seven handlers inspect the
            // inactive slot at SP, without consuming an argument.
            if (t.sp < t.stack.size()) assignIf(host.input.clickOption, t.stack[t.sp], 0, 1);
            return {};
        case Api::ThreadStart:
            if (within(a[0], 0, 31) && a[1].is(Tag::Int)) start(a[0].bits, a[1].bits);
            return {};
        case Api::ThreadExit: {
            if (!a[0].is(Tag::Nil) && !within(a[0], 0, 31)) return {};
            const unsigned id = a[0].is(Tag::Nil) ? current : a[0].bits;
            if (!id) {
                for (auto& task : threads) task.stop(values);
                exitRequested = true;
            } else threads[id].stop(values);
            return {};
        }
        case Api::ThreadRaise:
            if (a[0].is(Tag::Int))
                for (auto& task : threads)
                    if ((task.state & Thread::Sleeping) && task.wait == a[0].integer())
                        task.state &= ~Thread::Sleeping;
            return {};
        case Api::ThreadWait: case Api::ThreadSleep: {
            const bool sleep = fn.api == Api::ThreadSleep;
            if (a[0].is(Tag::Int) && (sleep || a[0].integer() > 0)) {
                t.wait = a[0].integer();
                t.state |= sleep ? Thread::Sleeping : Thread::Waiting;
                t.yielded = true;
            }
            return {};
        }
        case Api::ThreadNext: t.yielded = true; return {};
        default: break;
        }
        if (fn.api == Api::ExitMode && within(a[0], 3, 3)) exitThread = current;
        const bool allowMove = code.transient > 15 && within(globals[code.globals + 15], 1, 1);
        Value answer = host.invoke(fn, a, t.yielded, values, allowMove);
        auto& layout = host.typeset;
        if (fn.api == Api::TextRepaint) {
            layout.uploads.clear();
            for (int i = 0; i < 32; ++i) {
                auto& slot = host.display.text[i];
                if (slot.allocated) layout.repaint(i, slot, host.gaiji, textSpeed(slot), forceText());
            }
        } else if ((fn.api == Api::TextBuff || fn.api == Api::TextClear || fn.api == Api::TextPrint)
                   && within(a[0], 0, 31)) {
            const int id = a[0].integer();
            auto& slot = host.display.text[id];
            if (fn.api != Api::TextPrint) {
                if (slot.allocated) layout.clear(id, slot, true);
            } else if (a[1].text()) {
                layout.uploads.clear();
                layout.print(id, slot, host.gaiji, values.text(a[1]), int(current),
                             textSpeed(slot), forceText());
                if (slot.pending) {
                    t.yielded = true;
                    t.state |= Thread::Printing;
                }
            }
        }
        if (fn.api == Api::DissolveWait && t.yielded) t.state |= Thread::Transition;
        return answer;
    }

    // The increasing index matters. A newly started or awakened higher slot
    // can run immediately. A lower slot waits until the next sweep.
    template<class Observe>
    void runFrame(const Sample& s, Observe after, unsigned& remaining, bool renderNext = false) {
        check(s.ticks >= 0 && s.ticks <= 300000, "scheduler ticks outside model limits");
        host.input.sample(s, host.display.presentation.canvas);
        host.sound.advance(unsigned(s.ticks));
        // Saved at sweep end with current = 32. A load sets the continuation
        // flag, so the next sweep starts at this cursor, before a full reset.
        const bool continuation = std::exchange(host.saves.resume, false);
        for (unsigned i = continuation ? 32 : 0; i < threads.size(); ++i) {
            if (host.exitOverlay && i != exitThread) continue;
            current = i;
            auto& t = active();
            if (!t.ready(s.ticks, host.display.dissolve.kind)) continue;
            while (!t.yielded) {
                check(remaining > 0, "scheduler step limit reached");
                --remaining;
                const auto before = t.pc;
                step();
                after(*this, before);
            }
        }
        advance(s.ticks, renderNext);
        // Drawing advances the transition between the two layer roots.
        if (!renderNext)
            host.display.dissolve.advance(host.exitOverlay ? 0 : host.clock.animationTicks);
        host.input.wheel = 0;
        host.input.repeat = 0;
        if (!renderNext) finishFrame();
        current = 0;
    }
};
} // namespace fvp
