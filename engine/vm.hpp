#pragma once
#include "display.hpp"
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
    bool inputMask = false, pulse = false;
    bool exitPrompt = false, exitOverlay = false;
    std::bitset<4096> graphs;

    Value markLiteral(Value value) {
        if (value.is(Tag::Literal) && value.bits < 0x800000)
            return Value::boolean(readOffsets.insert(value.bits).second);
        return {};
    }

    Value invoke(const Native& fn, const Value* a, bool& pause, const Values& values) {
        switch (fn.api) {
        case Api::Dissolve:
            display.dissolve.start(a, display.presentation.canvas);
            break;
        case Api::DissolveWait:
            if (display.dissolve.kind && a[0].is(Tag::Nil)) return Value::boolean(true);
            if (display.dissolve.kind) pause = true; // no rescheduling of this wait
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
        case Api::GraphLoad:
            if (within(a[0], 0, 4095)) {
                const auto id = a[0].bits;
                if (a[1].is(Tag::Nil)) graphs.reset(id);
                else if (a[1].text()) {
                    // Metadata only. A separate draw request supplies synthetic dimensions.
                    graphs.set(id);
                    for (unsigned i = 1; i < display.primitives.size(); ++i) {
                        auto& p = display.primitives[i];
                        if (p.kind == 4 && p.resource == int(id)) p.flags |= 0x40;
                    }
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
        case Api::ControlMask: inputMask = a[0].is(Tag::Nil); break;
        case Api::ControlPulse: pulse = true; break;
        case Api::ThreadNext: pause = true; break;
        // Four names share a function with no side effects on these seven builds.
        case Api::BREAKPOINT: case Api::MenuMessSkip: case Api::SysAtSkipName:
        case Api::TitleMenu: break;
        default: throw std::runtime_error("unmodelled syscall " + std::string(fn.name));
        }
        return {};
    }
};

// Single-thread reference model. A frame and a value share a logical index.
// Keeping them in separate arrays avoids type punning and native pointers.
struct Vm {
    const Program& code;
    Values values;
    Host host;
    std::vector<Value> globals;
    std::array<Value, 256> stack{};
    std::array<Frame, 256> frames{};
    std::bitset<256> isFrame;
    Value result;
    Address pc;
    unsigned sp = 0, bp = 0;
    bool yielded = false, stopped = false, entering = true;
    const Native* lastNative = nullptr;
    int lastIndex = -1;

    explicit Vm(const Program& program)
        : code(program), values(program), globals(program.globals + program.transient),
          pc(program.entry) {
        check(code.emptyExtension(), "only empty HCB extension lists are modelled");
        // A freshly started thread receives nil for each declared parameter.
        sp = code.bytes[pc + 1];
    }

    void step() {
        check(!stopped && !yielded, "thread is not runnable");
        check(pc < code.end && code.boundary[pc], "program counter outside code");
        lastNative = nullptr;
        lastIndex = -1;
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
        case Op::Sys: nativeCall(code.syscall(code.u16(operand))); return;
        case Op::Ret: case Op::Retv:
            leave(op == Op::Retv ? pop() : Value{});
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
            Value& slot = global ? globalSlot(signed16(code.u16(operand)))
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
    unsigned floor() const { return bp ? bp + frames[bp - 1].locals : 0; }
    void requireOperands(unsigned count) const {
        check(sp >= floor() + count, "operand stack underflow");
    }
    void push(Value v) {
        check(sp < stack.size(), "operand stack full");
        stack[sp++] = v;
    }
    Value pop() {
        requireOperands(1);
        return std::exchange(stack[--sp], Value{});
    }
    Value& globalSlot(int index) {
        check(index >= 0 && unsigned(index) < globals.size(), "invalid global index");
        return globals[unsigned(index)];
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
        isFrame.set(sp);
        bp = ++sp;
        for (unsigned i = 0; i < locals; ++i) push({});
        entering = false;
    }
    void leave(Value v) {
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
            stopped = yielded = true;
        }
    }
    void nativeCall(const Native& native) {
        requireOperands(native.arity);
        values.put(result, {});
        const Value* args = stack.data() + (sp - native.arity);
        lastNative = &native;
        if (native.arity && args[0].is(Tag::Int)) lastIndex = args[0].integer();
        result = host.invoke(native, args, yielded, values);
        for (unsigned i = 0; i < native.arity; ++i) values.release(pop());
    }
};
} // namespace fvp
