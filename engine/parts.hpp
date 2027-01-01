#pragma once
#include "graph.hpp"

namespace fvp {
// The small multi-frame sheet has its own slot number. Selecting a frame
// copies into the associated Graph, so every sprite using that Graph sees it.
struct Part {
    int graph = 0, selected = 0;
    bool paused = false;
};

struct PartTrack {
    bool active = false;
    int slot = 0, frame = 0, elapsed = 0, duration = 0;
};

struct Parts {
    Images sheets;
    std::array<Part, 64> slots{};
    std::array<PartTrack, 8> tracks{};
    std::array<unsigned, 8> free{0,1,2,3,4,5,6,7};
    unsigned used = 0;

    int find(int slot) const {
        for (unsigned i = 0; i < tracks.size(); ++i)
            if (tracks[i].active && tracks[i].slot == slot) return int(i);
        return -1;
    }

    void stop(int slot) {
        int i = find(slot);
        if (i < 0) return;
        tracks[i].active = false;
        free[--used] = unsigned(i);
    }

    // MMX blends each channel, including alpha, from the two sheet frames.
    // The live destination is never fed back into the next interpolation.
    static std::uint32_t mix(std::uint32_t from, std::uint32_t to, unsigned alpha) {
        std::uint32_t out = 0;
        for (unsigned shift = 0; shift < 32; shift += 8) {
            auto a = (from >> shift) & 255, b = (to >> shift) & 255;
            out |= ((a * (255 - alpha) + b * alpha + 255) >> 8) << shift;
        }
        return out;
    }

    void paint(Display& display, Images& graphs, int id, int frame, int alpha = 255) {
        auto& slot = slots[id];
        auto src = sheets.find(id), dst = graphs.find(slot.graph);
        if (src == sheets.end() || dst == graphs.end()) return;
        const auto& s = src->second;
        auto& d = dst->second;
        if (s.pixels.empty() || frame >= s.frames || d.pixels.empty() || d.type != 1 ||
            s.width + s.x > d.width || s.height + s.y > d.height) return;
        if (alpha != 255) check(slot.selected < s.frames, "previous Parts frame unavailable");
        const int left = std::max(0, -s.x), top = std::max(0, -s.y);
        if (left >= s.width || top >= s.height) return;
        for (int y = top; y < s.height; ++y) {
            const auto row = std::size_t(y + s.y) * d.width;
            for (int x = left; x < s.width; ++x) {
                const auto index = [&](int n) { return (std::size_t(n) * s.height + y) * s.width + x; };
                auto pixel = s.pixels[index(frame)];
                if (alpha != 255) pixel = mix(s.pixels[index(slot.selected)], pixel, unsigned(alpha));
                d.pixels[row + (x + s.x)] = pixel;
            }
        }
        if (alpha == 255) slot.selected = frame;
        display.queueGraph(GraphAction::Parts, slot.graph, 0, {d.width, d.height}, &d.pixels,
                           {s.x+left, s.y+top, s.x+s.width, s.y+s.height});
        invalidateGraph(display, slot.graph);
    }

    void advance(Display& display, Images& graphs, int ticks) {
        for (auto& t : tracks) {
            if (!t.active || slots[t.slot].paused) continue;
            t.elapsed += ticks;
            if (ticks < 0 || t.elapsed >= t.duration) {
                paint(display, graphs, t.slot, t.frame);
                stop(t.slot);
            } else paint(display, graphs, t.slot, t.frame, t.elapsed * 255 / t.duration);
        }
    }

    Value invoke(Display& display, Images& graphs, Api api, const Value* a) {
        if (!within(a[0], 0, 63)) return {};
        const int id = a[0].integer();
        auto& slot = slots[id];
        auto it = sheets.find(id);
        switch (api) {
        case Api::PartsAssign:
            if (within(a[1], 0, 4095)) slot.graph = a[1].integer();
            stop(id);
            break;
        case Api::PartsLoad:
            if (a[1].is(Tag::Nil)) {
                if (it != sheets.end()) it->second.pixels.clear();
                slot.paused = false;
            } else if (a[1].text()) {
                check(it != sheets.end(), "missing type 2 NVSG sheet for PartsLoad");
                it->second.upload();
                slot.paused = false;
            }
            stop(id);
            break;
        case Api::PartsRGB:
            if (it != sheets.end()) it->second.tint(a+1);
            break;
        case Api::PartsSelect:
            if (within(a[1], 0, 255)) paint(display, graphs, id, a[1].integer());
            stop(id);
            break;
        case Api::PartsMotion:
            if (within(a[1], 0, 255) && within(a[2], 1, 300000)) {
                stop(id);
                if (used < tracks.size())
                    tracks[free[used++]] = {true, id, a[1].integer(), 0, a[2].integer()};
            }
            break;
        case Api::PartsMotionPause:
            if (within(a[1], 0, 1)) slot.paused = a[1].integer() != 0;
            break;
        case Api::PartsMotionStop:
            if (id) stop(id);
            break;
        case Api::PartsMotionTest:
            return Value::boolean(id && find(id) >= 0);
        default: throw std::runtime_error("unknown Parts operation");
        }
        return {};
    }
};
} // namespace fvp
