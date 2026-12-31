#pragma once
#include "renderer.hpp"
#include <string>

namespace fvp::render {
// The externally visible part of Engine::Tick before and after a sweep.
// No D3D driver is needed. Inputs stand for results of the two device calls.
struct DeviceCycle {
    static constexpr U32 lost = 0x88760868, needsReset = 0x88760869, invalid = 0x8876086c;
    static constexpr U32 driver = 0x88760827, videoMemory = 0x8876017c;
    struct Event { const char* name; std::vector<U32> args; };
    std::vector<Event> calls;
    Presentation screen;
    Plan window;
    Size monitor;
    int active = 0;
    bool run = false;
    U32 transition = 0, fault = 0;
    // 1,2 are the two system-memory readbacks. Initial default-pool
    // resources 3..5 are main, history and auxiliary in that order.
    std::array<U32, 3> targets{3,4,5};
    U32 serial = 5;

    DeviceCycle(Size canvas, Size desktop) : monitor(desktop) {
        check(canvas.width >= 8 && canvas.height >= 8 && canvas.width <= 4096 && canvas.height <= 4096,
              "canvas dimensions must be 8..4096");
        check(desktop.width > 0 && desktop.height > 0 && desktop.width <= 32768 && desktop.height <= 32768,
              "unsupported monitor dimensions");
        screen.select(canvas, {monitor});
        window.matched = screen.matched;
        setWindow(window, canvas, monitor, 0);
    }
    static U32 result(std::string_view name) {
        if (name == "ok") return 0;
        if (name == "lost") return lost;
        if (name == "recover") return needsReset;
        if (name == "invalid") return invalid;
        if (name == "driver") return driver;
        if (name == "memory") return videoMemory;
        throw std::runtime_error("unknown device response");
    }
    void request(std::string_view name) {
        if (name == "keep") return;
        if (name == "exclusive") screen.windowMode(Value::integer(-1));
        else if (name == "fit") screen.windowMode(Value::integer(1));
        else if (name == "window") screen.windowMode(Value::integer(0));
        else throw std::runtime_error("unknown device mode");
    }
    void event(const char* name, std::initializer_list<U32> args) {
        calls.push_back({name, args});
    }
    bool reset(U32 hr) {
        const int mode = screen.request;
        if (mode != active && mode != window.mode) {
            setWindow(window, screen.canvas, monitor, mode);
            event("window", {U32(window.offset.x), U32(window.offset.y),
                             U32(window.output.width), U32(window.output.height)});
        }
        for (auto& id : targets) {
            if (!id) continue;
            event("release", {id, 1}); // surface
            event("release", {id, 0}); // texture
            id = 0;
        }
        const Size output = mode == 2 ? screen.canvas : window.output;
        event("reset", {U32(output.width), U32(output.height), mode == 2 ? 21u : 0u, U32(mode != 2)});
        if (hr) {
            if (hr == invalid) event("delay", {100});
            if (hr == driver || hr == videoMemory) fault = hr;
            return false;
        }
        const Size tex = backing(screen.canvas, false);
        for (auto& id : targets) {
            id = ++serial;
            event("alloc", {id, U32(tex.width), U32(tex.height), 1, 0});
        }
        active = mode;
        transition = 0;
        return true;
    }
    bool begin(U32 state, U32 hr) {
        check(!fault, "device cycle after exception");
        event("test", {state});
        run = false;
        if (state == driver) { fault = driver; return false; }
        if (state == lost) { event("delay", {10}); return false; }
        if (state == needsReset && !reset(hr)) return false;
        run = true;
        return true;
    }
    void tick(std::string_view test, std::string_view option, std::string_view reply, int effect) {
        check(effect >= 0 && effect <= 6, "invalid transition");
        transition = U32(effect);
        calls.clear();
        const U32 hr = result(reply);
        if (!begin(result(test), hr)) return;
        request(option);
        if (screen.request != active) reset(hr);
    }
};
} // namespace fvp::render
