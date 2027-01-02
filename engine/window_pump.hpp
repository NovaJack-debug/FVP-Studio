#pragma once
#include "device.hpp"
#include "scene_assets.hpp"
#include "vm.hpp"

namespace fvp {
// One iteration of the pinned player's outer loop. Posted messages, held keys,
// timing, accelerator hits and device replies are controlled by the caller.
// No system calls are necessary when inputs and device replies are supplied.
struct WindowPump {
    using U32 = render::U32;
    static constexpr U32 parent = 101, child = 102;
    struct Step {
        enum Kind { Idle, Parent, Child, Quit } kind = Idle;
        U32 msg = 0, w = 0, l = 0, test = 0, reset = 0, present = 0;
        int elapsed = 0, x = 0, y = 0, saved = 0, baseline = 0;
        bool alt = false, yes = false, iconic = false;
    };
    // A native host can supply an actual clock and consume plans while the
    // corresponding images, text and in-memory save request are still live.
    struct Bridge {
        enum Phase { Initial, Draw, Reload };
        enum Clock { Start, Written, Finish };
        virtual ~Bridge() = default;
        virtual void submit(const render::Plan&, Host&, Phase) = 0;
        virtual void reset(const render::DeviceCycle&, Host&) = 0;
        virtual int time(Clock, int fallback) = 0;
        virtual bool doubled() const = 0;
        virtual bool uhdPreview() const { return false; }
    };
    Bridge* bridge;
    Vm vm;
    render::DeviceCycle device;
    render::Request request{};
    render::Builder renderer;
    bool skipClock = false;
    bool active = true, allowed = true, hold, over = false;
    int delta = 0, startup = 0, end = 0;
    Size bounds{};
    unsigned remaining = 100000;
    std::vector<render::Command> draw, tail;
    std::vector<TextureUpdate> updates;
    void recordUpdates(const render::Plan& plan, std::size_t index) {
        if (!plan.describeUpdates) return;
        for (auto edit : plan.graphUpdates) {
            edit.before += index;
            updates.push_back(std::move(edit));
        }
    }
    std::size_t drawIndex = 0, tailIndex = 0;

    WindowPump(const WindowPump&) = delete;
    WindowPump& operator=(const WindowPump&) = delete;
    WindowPump(const Program& p, Size canvas, Size monitor, bool lock, Bridge* sink = nullptr)
        : bridge(sink), vm(p), device(canvas, monitor), renderer(request), hold(lock) {
        request.canvas = canvas;
        request.monitor = monitor;
        request.mode = 0;
        request.traceReleases = true;
        request.traceMoviePixels = !bridge;
        request.uhdPreview = bridge && bridge->uhdPreview();
        const auto& initial = renderer.initialize();
        vm.host.display.devicePrecision = true;
        vm.host.display.graphCapture = bridge ? GraphCapture::Pixels : GraphCapture::Layout;
        if (bridge) bridge->submit(initial, vm.host, Bridge::Initial);
        vm.host.exitPrompt = device.screen.option80 = true;
        vm.host.display.presentation = device.screen;
        vm.host.input.client = canvas;
    }
    // Inject only the caller's system data. Set fonts before boot. The original
    // window starts at mode 0, then 0x4444B6 copies the saved request before
    // 0x4444C4 applies it, prior to the first pass through the message loop.
    struct Startup {
        bool fresh = false, previous = false, exporting = false, lastSave = false;
        slot::Bytes file;
        bool enabled() const { return fresh || previous || exporting; }
    };
    void begin(const Startup& init, bool fit = false) {
        check(!init.lastSave || init.exporting, "--last-save requires --settings-export");
        if (init.enabled()) vm.startSettings(init.previous ? &init.file : nullptr);
        auto& display = vm.host.display;
        device.screen = display.presentation;
        startup = device.screen.request;
        if (fit) display.presentation.request = device.screen.request = 1;
        if (device.screen.request != device.active) {
            check(device.reset(0), "initial window mode");
            resetComplete();
        }
        vm.host.input.client = device.window.output;
    }
    const slot::Bytes& finish(bool lastSave) {
        if (vm.settingsEnabled && !lastSave) {
            // A message can change the request between the last sweep and quit.
            vm.host.display.presentation = device.screen;
            vm.writeSettings();
        }
        check(!lastSave || !vm.systemFile.empty(), "no successful save in sequence");
        return vm.systemFile;
    }
    void resetComplete() {
        vm.host.display.dissolve.kind = 0;
        if (bridge) bridge->reset(device, vm.host);
    }
    void paint(int elapsed, U32 result) {
        auto& h = vm.host;
        request.movie = h.movie.sample();
        auto window = device.window;
        if (bridge && bridge->doubled()) {
            // Rendering may use a larger back buffer than the child window.
            // All input and window queries stay in the actual client space.
            window.mode = 1;
            window.output = {3840,2160};
            window.offset = {};
        }
        request.mode = window.mode;
        request.presentResult = result;
        request.ticks = elapsed;
        drawIndex = device.calls.size();
        const auto& frame = renderer.drawOn(h.display, window, device.targets,
                                            device.serial, sceneBindings(h));
        device.serial = renderer.serial();
        // The original polls events after EndScene, before Present. The draw
        // list already captured the previous ready flag. WM_PAINT also polls.
        h.movie.advance();
        if (bridge) bridge->submit(frame,h,Bridge::Draw);
        else {
            draw = frame.calls;
            recordUpdates(frame, drawIndex);
        }
    }
    void idle(const Step& s) {
        if (!allowed) {
            device.event("Sleep", {10});
            return;
        }
        auto& h = vm.host;
        auto& input = h.input;
        if (device.begin(s.test, s.reset)) {
            if (s.test == device.needsReset) resetComplete();
            h.display.presentation = device.screen;
            device.event("sound", {U32(delta)});
            const bool resume = h.saves.resume;
            if (!resume) {
                device.event("poll", {});
                device.event("clock", {0});
            }
            int base = resume ? s.baseline : 0;
            if (bridge) base = bridge->time(Bridge::Start, base);
            const Sample sample{delta, input.raw, input.repeat, input.wheel, s.x, s.y,
                                over, device.window.output, {}};
            auto lookups = h.resources.lookups;
            vm.runFrame(sample, [](const Vm&, Address) {}, remaining, true, !resume);
            device.screen = h.display.presentation;
            paint(h.exitOverlay ? 0 : h.clock.animationTicks, s.present);
            const bool loading = h.saves.load;
            vm.finishFrame(LoadTiming{}, [](const LoadFrame&) {}, [&](bool wrote) {
                // Saving resets the baseline before the second clock read.
                // Resource resolution suppresses that read, even on cache hits.
                if (wrote) {
                    base = bridge ? bridge->time(Bridge::Written, s.saved) : s.saved;
                    device.event("clock", {U32(base)});
                }
                if (!skipClock && h.resources.lookups == lookups) {
                    const int elapsed = bridge ? bridge->time(Bridge::Finish, s.elapsed) : s.elapsed;
                    delta = elapsed - base;
                    device.event("clock", {U32(elapsed)});
                }
                lookups = h.resources.lookups;
            });
            // Load runs after the clock. Its resource reads affect the next
            // sweep, even when messages or extra paints intervene.
            skipClock = h.resources.lookups != lookups;
            if (loading) {
                delta = 0;
                tailIndex = device.calls.size();
                const auto& restored = renderer.reload(h.display);
                if (bridge) bridge->submit(restored,h,Bridge::Reload);
                else {
                    tail = restored.calls;
                    recordUpdates(restored, tailIndex + draw.size());
                }
                device.serial = renderer.serial();
            }
            if (device.screen.request != device.active && device.reset(s.reset)) resetComplete();
        }
        if (vm.exitRequested) {
            end = 2;
            if (!device.window.mode) device.event("GetWindowPlacement", {parent});
        } else device.event("iconic", {U32(s.iconic)});
    }
    void destroy() {
        device.event("ShowWindow", {parent, 0});
        device.event("ChangeDisplaySettingsA", {0, 0});
        device.event("DestroyWindow", {parent});
        device.event("InvalidateRect", {0, 0, 1});
    }
    void top(const Step& s) {
        auto& h = vm.host;
        auto& in = h.input;
        switch (s.msg) {
        case 2:
            device.event("PostQuitMessage", {0});
            return;
        case 15:
            device.event("BeginPaint", {parent});
            device.event("CreateSolidBrush", {0});
            device.event("GetClientRect", {parent});
            device.event("FillRect", {});
            device.event("DeleteObject", {105});
            device.event("EndPaint", {parent});
            return;
        case 16:
            if (!h.exitPrompt) {
                device.event("iconic", {U32(s.iconic)});
                if (s.iconic) device.event("OpenIcon", {parent});
                h.closePending = true;
            } else {
                device.event("prompt", {s.yes ? 6u : 7u});
                in.flash();
                if (s.yes) {
                    device.event("PostMessageA", {parent, 0x400, 0, 0});
                    startup = device.window.mode;
                    destroy();
                }
            }
            return;
        case 0x1c: {
            if (device.window.mode && device.screen.option80 && !s.w) {
                device.screen.request = 0;
                if (device.active && device.reset(0)) resetComplete();
            }
            active = s.w != 0;
            if (!h.exitOverlay && !hold) {
                if (active) allowed = true;
                else if (!vm.systemInt(18)) allowed = false;
            }
            in.flash();
            return;
        }
        case 0x24:
            // Fixed synthetic metrics for border X, Y and caption height.
            device.event("metric", {7, 8});
            device.event("metric", {8, 9});
            device.event("metric", {4, 23});
            bounds = {device.screen.canvas.width+16, device.screen.canvas.height+41};
            return;
        case 0xa3:
            if (s.w == 2) return;
            break;
        case 0x100: case 0x101:
            in.process({0, int(s.w), Value{Tag::Int, s.l}.integer(),
                        s.msg == 0x100 ? Event::KeyDown : Event::KeyUp}, device.screen.canvas);
            return;
        case 0x111:
            if ((s.w & 0xffff) == 1) device.screen.request = device.window.mode ? 0 : 1;
            if ((s.w & 0xffff) == 0x9c42) device.event("PostMessageA", {parent, 16, 0, 0});
            return;
        case 0x112:
            if (s.w != 0xf030) break;
            device.screen.request = 1;
            return;
        case 0x20a:
            in.wheel = Value{Tag::Int, U32(in.wheel) + U32(signed16(s.w >> 16))}.integer();
            return;
        case 0x400:
            destroy();
            return;
        }
        device.event("default", {parent, s.msg});
    }
    void view(const Step& s) {
        switch (s.msg) {
        case 15:
            device.event("BeginPaint", {child});
            paint(0, 0);
            device.event("sound", {U32(delta)});
            vm.host.sound.advance(unsigned(delta));
            device.event("EndPaint", {child});
            return;
        case 0x14: return;
        case 0x200:
            if (!over) device.event("track", {2});
            over = true;
            return;
        case 0x2a3:
            over = false;
            return;
        case 0x201: case 0x202: case 0x204: case 0x205: {
            auto& input = vm.host.input;
            input.client = device.window.output;
            const auto source = s.msg == 0x201 ? Event::LeftDown : s.msg == 0x202 ? Event::LeftUp
                              : s.msg == 0x204 ? Event::RightDown : Event::RightUp;
            // The two halves of lParam are zero-extended in this procedure.
            input.process({0, int(s.l & 0xffff), int(s.l >> 16), source}, device.screen.canvas);
            return;
        }
        }
        device.event("default", {child, s.msg});
    }
    void step(const Step& s) {
        check(!end, "step after window loop exit");
        device.calls.clear();
        device.run = false;
        draw.clear();
        tail.clear();
        updates.clear();
        device.event("peek", {s.kind != Step::Idle});
        if (s.kind == Step::Idle) {
            idle(s);
            // Only replay has a supplied wall interval. Interactive playback
            // uses the monotonic window clock, independent of VM pause/speed.
            vm.host.movie.elapse(std::int64_t(s.elapsed)*media::Clip::ticksPerMs);
            return;
        }
        if (s.kind == Step::Quit) { end = 1; return; }
        device.event("accelerator", {U32(s.alt)});
        if (s.alt) {
            Step command;
            command.msg = 0x111;
            command.w = 0x10001;
            device.event("dispatch", {parent, command.msg});
            top(command);
        } else device.event("translate", {});
        // DispatchMessage is outside the TranslateMessage conditional.
        device.event("dispatch", {s.kind == Step::Parent ? parent : child, s.msg});
        if (s.kind == Step::Parent) top(s);
        else view(s);
    }
};
} // namespace fvp
