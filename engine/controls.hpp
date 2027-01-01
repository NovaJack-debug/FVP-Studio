#pragma once
#include "display.hpp"
#include "stream.hpp"

namespace fvp {
// A synthetic sample at a yield boundary. WindowPump can also produce samples.
// No host device or clock is queried.
struct Event {
    int kind = 0, x = 0, y = 0;
    enum Source { Injected, KeyDown, KeyUp, LeftDown, LeftUp, RightDown, RightUp };
    Source source = Injected;
    bool inside = false;
};

struct Sample {
    int ticks = 0;
    std::uint32_t raw = 0, repeat = 0;
    int wheel = 0, x = 0, y = 0;
    bool pointerOver = false;
    Size client{};
    std::vector<Event> events;
    std::vector<audio::Stream::Wake> wakes{};
};

struct Input {
    bool mask = true, inside = false, visible = false;
    std::uint32_t raw = 0, previous = 0, down = 0, up = 0, state = 0, repeat = 0;
    int wheel = 0, x = 0, y = 0;
    int shape = 0, moveX = 0, moveY = 0, clickOption = 0;
    unsigned moves = 0, head = 0, tail = 0;
    std::array<Event, 64> ring{};
    Size client{};

    // IMUL keeps the low 32 bits of the product. IDIV truncates toward zero.
    static int project(int point, int to, int from) {
        check(to > 0 && from > 0, "invalid input extent");
        Value product{Tag::Int, std::uint32_t(point) * std::uint32_t(to)};
        return product.integer() / from;
    }
    static int mapping(int key) {
        if (key >= 0x70 && key <= 0x7b) return 13 + key - 0x70;
        switch (key) {
        case 0x10: return 0;
        case 0x11: return 1;
        case 0x1b: return 6;
        case 0x0d: return 7;
        case 0x20: return 8;
        case 0x26: return 9;
        case 0x28: return 10;
        case 0x25: return 11;
        case 0x27: return 12;
        case 0x09: return 25;
        default: return -1;
        }
    }
    bool enqueue(Event e) {
        const auto next = (tail + 1) & 63;
        if (next == head) return false;
        ring[tail] = e;
        tail = next;
        return true;
    }
    void process(const Event& e, Size canvas) {
        if (e.source == Event::Injected) {
            check(enqueue(e), "synthetic event queue overflow");
        } else if (e.source == Event::KeyDown || e.source == Event::KeyUp) {
            const int k = mapping(e.x);
            if (k < 0) return;
            if (e.source == Event::KeyUp) raw &= ~(1u << k);
            else {
                if ((e.y & 0x40000000) == 0) raw |= 1u << k;
                repeat |= 1u << k;
                if (k >= 2) for (int i = 0; i < (e.y & 0xffff); ++i)
                    if (!enqueue({k,0,0})) break;
            }
        } else {
            const bool downEvent = e.source == Event::LeftDown || e.source == Event::RightDown;
            const int k = e.source == Event::LeftDown || e.source == Event::LeftUp ? 4 : 5;
            if (downEvent) raw |= 1u << k;
            else raw &= ~(1u << k);
            if (int(downEvent) == clickOption) {
                const int u = project(e.x, canvas.width, client.width);
                const int v = project(e.y, canvas.height, client.height);
                enqueue({k, signed16(unsigned(u)), signed16(unsigned(v)), Event::Injected,
                         u >= 0 && u < canvas.width && v >= 0 && v < canvas.height});
            }
        }
    }
    void pollButtons() {
        previous = state;
        state = raw;
        if (raw & 0x90) state |= 4;
        if (raw & 0x60) state |= 8;
        if (!mask) state &= ~2u;
        down = state & ~previous;
        up = previous & ~state;
    }
    void sample(const Sample& s, Size canvas) {
        client = s.client;
        raw = s.raw;
        repeat = s.repeat;
        for (const auto& item : s.events) process(item, canvas);
        pollButtons();
        wheel = s.wheel;
        const int px = project(s.x, canvas.width, client.width);
        const int py = project(s.y, canvas.height, client.height);
        inside = s.pointerOver && px >= 0 && px < canvas.width && py >= 0 && py < canvas.height;
        x = signed16(std::uint32_t(px));
        y = signed16(std::uint32_t(py));
    }
    void flash() {
        head = tail = 0;
        raw = repeat = state = down = up = 0;
    }
    Value event(Values& values, unsigned target) {
        if (head == tail) return {};
        const auto& e = ring[head];
        head = (head + 1) & 63;
        return values.eventTable(e.kind, e.x, e.y, target);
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
