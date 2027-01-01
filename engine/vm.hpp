#pragma once
#include "slot_vm.hpp"
#include "load_fade.hpp"
#include "settings.hpp"

namespace fvp {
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
    unsigned mixerTicks = 0;
    bool settingsEnabled = false;
    slot::Bytes systemFile;

    explicit Vm(const Program& program)
        : code(program), values(program), globals(program.globals + program.transient) {
        check(code.emptyExtension(), "only empty HCB extension lists are modelled");
        start(0, program.entry);
    }
    Thread& active() { return threads[current]; }
    void startSettings(const slot::Bytes* previous) {
        if (previous) settings::File::read(*previous, code.transient).apply(code, globals, host);
        else settings::File::coldStart(host);
        settings::File::initializeWindow(host);
        settingsEnabled = true;
    }
    void writeSettings() {
        systemFile = settings::File::capture(code, globals, host);
    }
    // Engine::VolatileInt, RVA 0x37210. System variables start after
    // ordinary globals. For short synthetic declarations, read missing slots as nil.
    std::uint32_t systemInt(unsigned index) const {
        if (index >= code.transient) return 0;
        const auto& value = globals[code.globals + index];
        return value.is(Tag::Int) ? value.bits : 0;
    }
    int textSpeed(const TextState& t) const {
        if (t.speed >= 0) return t.speed;
        return Value{Tag::Int, systemInt(0) * 700u}.integer();
    }
    bool forceText() const { return (host.input.state & 2) || host.clock.pulse; }
    void finishFrame() { finishFrame(LoadTiming{}, [](const LoadFrame&) {}); }
    template<class Draw>
    void finishFrame(const LoadTiming& timing, Draw draw) {
        finishFrame(timing, draw, [](bool) {});
    }
    template<class Draw, class EndClock>
    void finishFrame(const LoadTiming& timing, Draw draw, EndClock clock) {
        auto& s = host.saves;
        s.reloads.clear();
        if (s.create) {
            auto state = std::make_unique<SaveState>(globals, code.globals, threads, values, host);
            s.capture(SnapshotCodec::encode(*state, s.labels, std::exchange(s.previewPixels, {})));
        }
        const auto before = s.writes;
        s.flush();
        if (settingsEnabled && s.writes != before) writeSettings();
        clock(s.writes != before);
        if (s.load) {
            const auto saved = s.restore();
            if (timing.enabled()) timing.play(false, host.input, host.sound, mixerTicks, draw);
            const auto fresh = SnapshotCodec::decode(*saved, code, host.display.thumbnail);
            const auto& state = *fresh;
            std::copy(state.globals.begin(), state.globals.end(), globals.begin());
            threads = state.threads;
            for (auto& t : threads) t.result.tag = Tag::True;
            values.restore(state.values);
            state.apply(host);
            for (int i = 0; i < 32; ++i) {
                auto& slot = host.display.text[i];
                // 0x43387D restores the embedded Graph before each repaint.
                // Empty saved slots instead release the current texture at 0x433C08.
                host.display.queueText(slot.allocated ? GraphAction::TextAllocate : GraphAction::Release, i);
                if (slot.allocated)
                    host.typeset.repaint(i, host.display, host.gaiji, textSpeed(slot), forceText());
            }
            if (timing.enabled()) timing.play(true, host.input, host.sound, mixerTicks, draw);
        }
    }
    void advance(int ticks, bool renderNext = false) {
        auto& layout = host.typeset;
        layout.beginEvents();
        for (int i = 0; i < 32; ++i) {
            auto& slot = host.display.text[i];
            int owner = layout.advance(i, host.display, textSpeed(slot), ticks, host.input, forceText());
            if (owner >= 0) threads.at(unsigned(owner)).state &= ~Thread::Printing;
        }
        // DrawPrimitive, RVA 0x38BE1, reads these again at draw time.
        // Take the values after the script sweep, not at PrimSetTile.
        host.display.systemColor = ((systemInt(5)&255) << 16) | ((systemInt(6)&255) << 8) |
                                   (systemInt(7)&255) | ((systemInt(8)&255) << 24);
        host.advance(ticks);
        if (!renderNext) host.movie.advance();
    }
    const Thread& active() const { return threads[current]; }
    void step() { values.useThread(current); active().step(*this); }
    Value& globalSlot(int index) {
        check(index >= 0 && unsigned(index) < globals.size(), "invalid global index");
        return globals[unsigned(index)];
    }
    void start(unsigned slot, Address address) {
        check(code.startsFunction(address), "ThreadStart expects a function entry");
        check(slot != current || !active().state, "self restart during a native call is unsupported");
        if (!slot) for (unsigned i = 0; i < threads.size(); ++i) threads[i].stop(values, i);
        auto& t = threads.at(slot);
        t.stop(values, slot);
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
                for (unsigned i = 0; i < threads.size(); ++i) threads[i].stop(values, i);
                exitRequested = true;
            } else threads[id].stop(values, id);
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
        const bool allowMove = systemInt(15) == 1;
        Value answer = host.invoke(fn, a, t.yielded, values, allowMove);
        auto& layout = host.typeset;
        if (fn.api == Api::TextRepaint) {
            layout.beginEvents();
            for (int i = 0; i < 32; ++i) {
                auto& slot = host.display.text[i];
                if (slot.allocated) layout.repaint(i, host.display, host.gaiji, textSpeed(slot), forceText());
            }
        } else if ((fn.api == Api::TextBuff || fn.api == Api::TextClear || fn.api == Api::TextPrint)
                   && within(a[0], 0, 31)) {
            const int id = a[0].integer();
            auto& slot = host.display.text[id];
            if (fn.api != Api::TextPrint) {
                if (slot.allocated) layout.clear(id, host.display, true);
            } else if (a[1].text()) {
                layout.beginEvents();
                layout.print(id, host.display, host.gaiji, values.text(a[1]), int(current),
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
    void runFrame(const Sample& s, Observe after, unsigned& remaining, bool renderNext = false,
                  bool poll = true) {
        check(s.ticks >= 0 && s.ticks <= 300000, "scheduler ticks outside model limits");
        if (poll) host.input.sample(s, host.display.presentation.canvas);
        mixerTicks = unsigned(s.ticks);
        host.sound.advance(mixerTicks, s.wakes);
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
        if (!renderNext) {
            host.display.dissolve.advance(host.exitOverlay ? 0 : host.clock.animationTicks);
            host.display.clearRequests();
        }
        host.input.wheel = 0;
        host.input.repeat = 0;
        if (!renderNext) finishFrame();
        current = 0;
    }
};
} // namespace fvp
