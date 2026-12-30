#pragma once
#include "display.hpp"

namespace fvp {
// A synthetic sample at a yield boundary. The OS message pump, focus changes,
// native input devices and wall clock are explicitly outside this model.
struct Event {
    int kind = 0, x = 0, y = 0;
};

struct Sample {
    int ticks = 0;
    std::uint32_t raw = 0, repeat = 0;
    int wheel = 0, x = 0, y = 0;
    bool focused = false;
    Size client{};
    std::vector<Event> events;
};

struct Input {
    bool mask = false, inside = false, visible = false;
    std::uint32_t raw = 0, previous = 0, down = 0, up = 0, state = 0, repeat = 0;
    int wheel = 0, x = 0, y = 0;
    int shape = 0, moveX = 0, moveY = 0;
    unsigned moves = 0, head = 0, tail = 0;
    std::array<Event, 64> ring{};
    Size client{};

    // IMUL keeps the low word of the 32x32 product. IDIV truncates toward zero.
    static int project(int point, int to, int from) {
        check(to > 0 && from > 0, "invalid input extent");
        Value product{Tag::Int, std::uint32_t(point) * std::uint32_t(to)};
        return product.integer() / from;
    }
    void sample(const Sample& s, Size canvas) {
        client = s.client;
        previous = state;
        raw = state = s.raw;
        if (raw & 0x90) state |= 4;
        if (raw & 0x60) state |= 8;
        if (!mask) state &= ~2u;
        down = state & ~previous;
        up = previous & ~state;
        repeat = s.repeat;
        wheel = s.wheel;
        const int px = project(s.x, canvas.width, client.width);
        const int py = project(s.y, canvas.height, client.height);
        inside = s.focused && px >= 0 && px < canvas.width && py >= 0 && py < canvas.height;
        x = signed16(std::uint32_t(px));
        y = signed16(std::uint32_t(py));
        for (const auto& item : s.events) {
            const unsigned next = (tail + 1) & 63;
            check(next != head, "synthetic event queue overflow");
            ring[tail] = item;
            tail = next;
        }
    }
    void flash() {
        head = tail = 0;
        raw = repeat = state = down = up = 0;
    }
    Value event(Values& values) {
        if (head == tail) return {};
        const auto& e = ring[head];
        head = (head + 1) & 63;
        return values.eventTable(e.kind, e.x, e.y);
    }
    void move(const Value* a, Size canvas, bool enabled) {
        if (!enabled && a[2].is(Tag::Nil)) return;
        if (!a[0].is(Tag::Int) || !a[1].is(Tag::Int)) return;
        moveX = project(a[0].integer(), client.width, canvas.width);
        moveY = project(a[1].integer(), client.height, canvas.height);
        ++moves; // a request to the OS, not an immediate cursor poll
    }
};

struct Timer {
    bool active = false;
    int elapsed = 0, duration = 0;

    void tick(int ticks) {
        if (!active) return;
        elapsed += ticks;
        if (elapsed > duration) {
            elapsed = duration;
            active = false;
        }
    }
    Value read(Value units) const {
        if (!within(units, 1, 10000)) return Value::integer(active ? elapsed : 0);
        return Value::integer(active ? elapsed * units.integer() / duration : units.integer());
    }
};

struct Clock {
    std::array<Timer, 16> timers{};
    bool suspended = false, pulse = false;
    int animationTicks = 0;

    void advance(int ticks, bool overlay, std::uint32_t buttons) {
        check(ticks >= 0 && ticks <= 300000, "unsupported frame delta");
        if (!suspended && !overlay) for (auto& t : timers) t.tick(ticks);
        animationTicks = ((buttons & 2) || pulse) ? -ticks : ticks;
        pulse = false;
    }
};

inline Value intToText(const Value* a, Values& values) {
    if (!a[0].is(Tag::Int)) return {};
    auto s = std::to_string(a[0].integer());
    if (within(a[1], 1, 10) && a[1].bits > s.size())
        s.insert(s.front() == '-' ? 1 : 0, a[1].bits - s.size(), '0');
    return values.makeString(std::move(s));
}
} // namespace fvp
