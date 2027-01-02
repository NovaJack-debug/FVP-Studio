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
#include "slot_file.hpp"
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
    static constexpr unsigned readBytes = 1u << 20;
    std::vector<Byte> readBits; // allocated on the first mark or system load
    Input input;
    Motion motion;
    Clock clock;
    std::uint32_t randomState = 1; // deterministic per-fixture CRT seed
    bool exitPrompt = false, exitOverlay = false, closePending = false;
    std::bitset<4096> graphs;
    std::array<unsigned, 4096> graphRevisions{};
    Images images;
    std::map<int,Size> declaredImages; // dimensions only, no GPU pixels
    Parts parts;
    Backlog backlog;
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

    void queueImage(int id, const Image& image) {
        display.queueGraph(image.type ? GraphAction::Bgra : GraphAction::Bgr, id,
                           graphRevisions[id], {image.width, image.height}, &image.pixels, {}, image.single);
    }

    Value markLiteral(Value value) {
        if (value.is(Tag::Literal) && value.bits < readBytes * 8) {
            if (readBits.empty()) readBits.resize(readBytes);
            auto& bits = readBits[value.bits >> 3];
            const Byte bit = Byte(1u << (value.bits & 7u));
            const bool first = !(bits & bit);
            bits |= bit;
            return Value::boolean(first);
        }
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

    Value invoke(const Native& fn, const Value* a, bool& pause, Values& values, bool allowMove,
                 unsigned resultHigh) {
        switch (fn.api) {
        case Api::Load: case Api::SaveCreate: case Api::SaveData: case Api::SaveWrite:
            if (fn.api == Api::SaveCreate && within(a[0],3,3))
                display.requests.push_back({Display::Capture::Thumbnail, display.thumbnail});
            return saves.request(fn.api, a, values, pause, display, images,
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
            gaiji.load(a, values, resources, platform.projectFolder, typeset.encoding);
            break;
        case Api::TextRepaint:
            // Vm supplies speed defaults and the caller's thread number.
            break;
        case Api::TextFontName:
            if (within(a[0], 0, display.fontCount - 1)) return values.makeString(typeset.fonts.names[a[0].bits]);
            break;
        case Api::TextFontSet:
            if (within(a[0], -5, display.fontCount - 1))
                display.selectedFont = typeset.fonts.select(a[0].integer());
            break;
        case Api::TextSuspendChr:
            if (within(a[0], 0, 31) && a[1].text())
                display.text[a[0].bits].suspendChars = typeset.encoding.pack(values.text(a[1]));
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
                if (fn.api == Api::Snow) s.configure(a, display.presentation.canvas, randomState, display.devicePrecision);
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
        case Api::InputGetEvent: return input.event(values, resultHigh);
        case Api::InputFlash: input.flash(); break;
        case Api::CursorChange: assignIf(input.shape, a[0], 0, 3); break;
        case Api::CursorShow: input.visible = !a[0].is(Tag::Nil); break;
        case Api::CursorMove: input.move(a, display.presentation.canvas, allowMove); break;
        case Api::Dissolve:
            if (within(a[0], 1, 300000) && a[1].text()) {
                MaskRef plane;
                if (resources.enabled())
                    plane = std::make_shared<TransitionMask>(
                        resources.load(values.text(a[1]), platform.projectFolder), display.presentation.canvas);
                display.queueMask(std::move(plane));
            }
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
            if (within(a[0], 0, 0)) return Value::boolean(std::exchange(closePending, false));
            if (within(a[0], 1, 2)) exitPrompt = a[0].bits == 1;
            if (within(a[0], 3, 4)) exitOverlay = a[0].bits == 3;
            break;
        case Api::PartsAssign: case Api::PartsLoad: case Api::PartsRGB: case Api::PartsSelect:
        case Api::PartsMotion: case Api::PartsMotionStop: case Api::PartsMotionTest:
        case Api::PartsMotionPause:
            if (fn.api == Api::PartsLoad && within(a[0], 0, 63)) {
                mountImage(parts.sheets, a[0].integer(), a[1], values, true);
                if (a[1].text() && parts.sheets.count(a[0].integer()))
                    parts.sheets.at(a[0].integer()).path = values.text(a[1]);
            }
            return parts.invoke(display, images, fn.api, a);
        case Api::PrimHit:
            return Value::boolean(within(a[0], 1, 4095) && hitTest(display, images, input,
                                  a[0].integer(), !a[1].is(Tag::Nil)));
        case Api::GraphRGB:
            if (within(a[0], 0, 4095)) {
                const auto it = images.find(a[0].integer());
                if (it != images.end() && !it->second.pixels.empty()) {
                    auto& image = it->second;
                    image.tint(a + 1);
                    display.queueGraph(GraphAction::Tint, it->first, graphRevisions[it->first],
                                       {image.width, image.height}, &image.pixels);
                }
                invalidateGraph(display, a[0].integer());
            }
            break;
        case Api::GraphLoad:
            if (within(a[0], 0, 4095)) {
                const int id = a[0].integer();
                if (a[1].is(Tag::Nil) && graphs[id] && (images.count(id) || declaredImages.count(id)))
                    display.queueGraph(GraphAction::Release, id, graphRevisions[id]);
                mountImage(images, id, a[1], values, false);
                auto card = images.find(id);
                if (a[1].is(Tag::Nil)) {
                    graphs.reset(id);
                    if (card != images.end()) card->second.pixels.clear();
                } else if (a[1].text()) {
                    if (card != images.end()) {
                        card->second.path = values.text(a[1]);
                        card->second.upload();
                    }
                    graphs.set(id);
                    ++graphRevisions[id];
                    if (card != images.end()) queueImage(id, card->second);
                    else if (const auto stub = declaredImages.find(id); stub != declaredImages.end())
                        display.queueGraph(GraphAction::Declared, id, graphRevisions[id], stub->second);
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
                display.requests.push_back({Display::Capture::Resize, display.thumbnail});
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

// One cooperative HCB context. Keep the raw words, even after the frame
// has returned. Active frames also have a decoded view for control flow.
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

    void stop(Values& values, unsigned id) {
        if (!state) return;
        values.stopThread(id);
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
            stack[sp].high = std::uint16_t(bp);
            stack[sp].bits = pc;
            pc = code.u32(operand);
            entering = true;
            return;
        case Op::Sys: nativeCall(vm, code.syscall(code.u16(operand))); return;
        case Op::Ret: case Op::Retv:
            leave(op == Op::Retv ? take() : result.withTag(Tag::Nil), values);
            return;
        case Op::Jmp: pc = code.u32(operand); return;
        case Op::Jz: {
            const auto condition = pop();
            if (condition.is(Tag::Nil)) pc = code.u32(operand);
            values.release(condition);
            return;
        }
        case Op::Nil: case Op::True:
            // Each of these instructions writes a single tag byte. Retain
            // the previous payload for the slot serializer, even below SP.
            check(sp < stack.size(), "operand stack full");
            stack[sp++].tag = op == Op::Nil ? Tag::Nil : Tag::True;
            return;
        case Op::I32: pushScalar({Tag::Int, code.u32(operand)}); return;
        case Op::I16: pushScalar(Value::integer(signed16(code.u16(operand)))); return;
        case Op::I8: pushScalar(Value::integer(signed8(code.bytes[operand]))); return;
        case Op::F32: pushScalar({Tag::Float, code.u32(operand)}); return;
        case Op::Str: pushScalar({Tag::Literal, operand + 1}); return;
        case Op::Global: case Op::Local: case Op::Gtable: case Op::Ltable:
        case Op::Setglobal: case Op::Setlocal: case Op::Setgtable: case Op::Setltable: {
            const bool global = op == Op::Global || op == Op::Gtable ||
                                op == Op::Setglobal || op == Op::Setgtable;
            Value& slot = global ? vm.globalSlot(signed16(code.u16(operand)))
                                 : localSlot(signed8(code.bytes[operand]));
            if (op == Op::Global || op == Op::Local) push(values.copy(slot));
            else if (op == Op::Setglobal || op == Op::Setlocal) values.put(slot, take());
            else if (op == Op::Gtable || op == Op::Ltable) push(values.getElement(slot, pop()));
            else {
                auto value = take();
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
            push(result);
            result.tag = Tag::Nil;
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
    void pushScalar(Value v) {
        check(sp < stack.size(), "operand stack full");
        stack[sp++].writeScalar(v);
    }
    void push(Value v) {
        check(sp < stack.size(), "operand stack full");
        stack[sp++] = v;
    }
    // A move to a global, local, table or return slot copies both words.
    // The inactive source is still serialized, without owning a second ref.
    Value take() {
        requireOperands(1);
        return stack[--sp];
    }
    Value pop() {
        requireOperands(1);
        // The unoccupied slot still has its original word. A managed
        // reference loses its tag so ownership cannot be released twice.
        auto& value = stack[--sp];
        const auto popped = value;
        if (value.managed()) value.tag = Tag::Nil;
        return popped;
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
        auto& raw = stack[sp];
        raw.tag = Tag(args);
        raw.aux = locals;
        frames[sp] = {args, locals, raw.high, raw.bits};
        isFrame.set(sp);
        bp = ++sp;
        for (unsigned i = 0; i < locals; ++i) stack[sp++].tag = Tag::Nil;
        entering = false;
    }
    void leave(Value v, Values& values) {
        values.put(result, v);
        check(bp > 0 && sp == floor(), "unbalanced return");
        const Frame f = frames[bp - 1];
        while (sp > bp) {
            auto& local = stack[--sp];
            values.release(local);
            if (local.managed()) local.tag = Tag::Nil;
        }
        isFrame.reset(--sp);
        bp = f.previous;
        for (unsigned i = 0; i < f.args; ++i) values.release(pop());
        pc = f.resume;
        if (sp == 0) {
            if (result.managed()) {
                values.release(result);
                result.tag = Tag::Nil;
            }
            state = 0;
            yielded = true;
        }
    }
    template<class Runtime> void nativeCall(Runtime& vm, const Native& native) {
        requireOperands(native.arity);
        vm.values.release(result);
        result.tag = Tag::Nil;
        const Value* args = stack.data() + (sp - native.arity);
        vm.lastNative = &native;
        if (native.arity && args[0].is(Tag::Int)) vm.lastIndex = args[0].integer();
        const auto returned = vm.invoke(native, args);
        if (returned.is(Tag::Nil) || returned.is(Tag::True)) result.tag = returned.tag;
        else result.writeScalar(returned);
        for (unsigned i = 0; i < native.arity; ++i) vm.values.release(pop());
    }
};
} // namespace fvp
