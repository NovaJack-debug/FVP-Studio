#pragma once
#include "display.hpp"
#include <map>

namespace fvp {
// Positions, scales, angles and depths are captured as signed 16-bit values.
// Keep the product in 64 bits, and truncate toward zero after each division.
inline int interpolate(int from, int to, int t, int length, int curve) {
    check(t >= 0 && t < length, "invalid interpolation time");
    const auto delta = std::int64_t(to) - from;
    if (curve == 1) return from + int(delta * t / length);
    if (curve == 2) return from + int(delta * t * t / length / length);
    if (curve == 3) return to - int(delta * (length-t) * (length-t) / length / length);
    // Both time and distance split separately. The second half gets the remainder.
    const int half = length / 2;
    const int mid = from + int(delta / 2);
    const bool first = t <= half;
    check(!first || half > 0, "zero half-duration in native motion");
    if (t == half) return mid;
    const int mode = (curve == 4) == first ? 2 : 3;
    return first ? interpolate(from, mid, t, half, mode)
                 : interpolate(mid, to, t - half, length - half, mode);
}

struct Tween {
    using Point = std::array<int, 3>;
    Point from{}, to{};
    int duration = 0, curve = 0, elapsed = 0;
    bool resistSkip = false;

    // A negative update can complete the track immediately. The last syscall
    // argument suppresses that jump without freezing ordinary progress.
    bool advance(int delta) {
        if (delta < 0 && resistSkip) delta = -delta;
        elapsed += delta;
        if (delta < 0 || elapsed >= duration) {
            curve = 0;
            return false;
        }
        return true;
    }
    int value(unsigned axis = 0) const {
        if (!curve) return to[axis];
        if (curve == 6) return from[axis]; // MotionAlpha mode 1 holds, then steps
        return interpolate(from[axis], to[axis], elapsed, duration, curve);
    }
};

struct Animation {
    struct Frame { int target, duration; };
    std::vector<Frame> frames;
    unsigned at = 0;
    int remaining = 0;
    bool loop = false;

    bool advance(int delta, Primitive& p) {
        if (delta < 0) delta = -delta;
        while (delta >= remaining) {
            delta -= remaining;
            if (++at == frames.size()) {
                if (!loop) {
                    p.link0c = std::int16_t(frames.back().target);
                    return false;
                }
                at = 0;
            }
            remaining = frames[at].duration;
        }
        remaining -= delta;
        p.link0c = std::int16_t(frames[at].target);
        return true;
    }
};

// The native arrays maintain their own free lists. One track per primitive
// per channel is observable here. Slot numbers are private to the engine.
struct Motion {
    using Tracks = std::map<int, Tween>;
    Tracks alpha, move, angle, scale, depth;
    std::map<int, Animation> animations;
    Tween camera;
    bool cameraPaused = false;

    static int endpoint(Value v, int fallback) {
        return v.is(Tag::Int) ? signed16(v.bits) : fallback;
    }
    static int bounded(Value v, int fallback, int lo, int hi) {
        return within(v, lo, hi) ? v.integer() : fallback;
    }
    static bool eligible(Display& d, const Primitive& p, bool overlay) {
        if (overlay && !d.exitGroup) return false;
        if (!overlay && p.motionPaused) return false;
        int n = 0;
        for (int id = p.parent; id != -1; id = d.node(id).parent) {
            check(++n <= 4096, "motion parent cycle");
            if (overlay && id == d.exitGroup) return true;
            if (!overlay && d.node(id).motionPaused) return false;
        }
        return !overlay;
    }
    void stopCamera(Display& d) {
        if (camera.curve) d.camera = camera.to;
        camera.curve = 0;
    }
    Value cameraCall(Display& d, Api api, const Value* a) {
        if (api == Api::V3DMotionTest) return Value::boolean(camera.curve != 0);
        if (api == Api::V3DMotionPause) {
            if (a[0].is(Tag::Nil)) return Value::integer(int(cameraPaused));
            if (within(a[0], 0, 1)) cameraPaused = a[0].bits != 0;
        } else if (api == Api::V3DMotionStop) stopCamera(d);
        else if (within(a[3], 1, 300000) && within(a[4], 1, 5)) {
            // Missing arguments read the current camera before the old track
            // snaps to its destination. The new origin is captured afterwards.
            Tween::Point dest{};
            for (unsigned i = 0; i < 3; ++i)
                dest[i] = signed16(unsigned(endpoint(a[i], d.camera[i])));
            stopCamera(d);
            camera = {d.camera, dest, a[3].integer(), a[4].integer(), 0, !a[5].is(Tag::Nil)};
            for (auto& part : camera.from) part = signed16(unsigned(part));
        }
        return {};
    }

    Value invoke(Display& d, Api api, const Value* a) {
        if (api == Api::MotionPause && within(a[0], 0, 4095)) {
            auto& flag = d.node(a[0].integer()).motionPaused;
            if (a[1].is(Tag::Nil)) return Value::integer(flag);
            if (within(a[1], 0, 1)) flag = Byte(a[1].bits);
            return {};
        }
        if (!within(a[0], 1, 4095)) return {};
        const int id = a[0].integer();
        auto& p = d.node(id);
        switch (api) {
        case Api::MotionMoveStop: move.erase(id); return {};
        case Api::MotionMoveTest: return Value::boolean(move.count(id));
        case Api::MotionMoveRStop: angle.erase(id); return {};
        case Api::MotionMoveRTest: return Value::boolean(angle.count(id));
        case Api::MotionMoveS2Stop: scale.erase(id); return {};
        case Api::MotionMoveS2Test: return Value::boolean(scale.count(id));
        case Api::MotionMoveZStop: depth.erase(id); return {};
        case Api::MotionMoveZTest: return Value::boolean(depth.count(id));
        case Api::MotionAlphaStop: alpha.erase(id); return {};
        case Api::MotionAlphaTest: return Value::boolean(alpha.count(id));
        case Api::MotionAnimStop: animations.erase(id); return {};
        case Api::MotionAnimTest: return Value::boolean(animations.count(id));
        case Api::MotionAnim: {
            if (!within(a[1], 1, 4095) || !within(a[2], 1, 300000)) return {};
            const bool start = within(a[3], 0, 2);
            if (start) {
                animations.erase(id);
                if (animations.size() >= 32) return {};
            } else if (!animations.count(id)) return {};
            auto& anim = animations[id];
            const int duration = signed16(a[2].bits);
            check(duration > 0 && anim.frames.size() < 127, "animation outside signed field limits");
            if (start) {
                anim.loop = a[3].bits != 2;
                anim.remaining = duration;
            }
            anim.frames.push_back({a[1].integer(), duration});
            return {};
        }
        default: break;
        }
        const bool two = api == Api::MotionMove || api == Api::MotionMoveS2;
        const Value* tail = a + (two ? 5 : 3);
        if (!within(tail[0], 1, 300000)) return {};
        const bool fade = api == Api::MotionAlpha;
        if (!fade && !within(tail[1], 1, 5)) return {};
        Tween v;
        v.duration = tail[0].integer();
        v.resistSkip = !tail[2].is(Tag::Nil);
        if (fade) {
            v.curve = within(tail[1], 1, 1) ? 6 : 1;
            v.from[0] = bounded(a[1], p.alpha, 0, 255);
            v.to[0] = bounded(a[2], p.alpha, 0, 255);
            if (alpha.size() < 256 || alpha.count(id)) alpha[id] = v;
            return {};
        }
        v.curve = tail[1].integer();
        if (api == Api::MotionMove) {
            v.from = {endpoint(a[1], p.x), endpoint(a[2], p.y), 0};
            v.to = {endpoint(a[3], p.x), endpoint(a[4], p.y), 0};
            move[id] = v;
        } else if (api == Api::MotionMoveS2) {
            v.from = {bounded(a[1], p.scaleX, 100, 10000), bounded(a[3], p.scaleY, 100, 10000), 0};
            v.to = {bounded(a[2], p.scaleX, 100, 10000), bounded(a[4], p.scaleY, 100, 10000), 0};
            if (scale.size() < 512 || scale.count(id)) scale[id] = v;
        } else {
            const bool rotate = api == Api::MotionMoveR;
            auto& tracks = rotate ? angle : depth;
            const int current = rotate ? p.angle : p.z;
            v.from[0] = endpoint(a[1], current);
            v.to[0] = endpoint(a[2], current);
            if (tracks.size() < 512 || tracks.count(id)) tracks[id] = v;
        }
        return {};
    }

    template<class TracksT, class Apply>
    static void update(TracksT& tracks, Display& d, bool overlay, int delta, Apply apply) {
        for (auto it = tracks.begin(); it != tracks.end();) {
            Primitive& p = d.node(it->first);
            if (eligible(d, p, overlay)) {
                p.flags |= 0x40;
                if (!apply(p, it->second, delta)) {
                    it = tracks.erase(it);
                    continue;
                }
            }
            ++it;
        }
    }
    void advance(Display& d, bool overlay, int delta) {
        update(alpha, d, overlay, delta, [](Primitive& p, Tween& t, int dt) {
            bool active = t.advance(dt);
            p.alpha = Byte(t.value());
            return active;
        });
        update(animations, d, overlay, delta, [](Primitive& p, Animation& anim, int dt) {
            return anim.advance(dt, p);
        });
        update(move, d, overlay, delta, [](Primitive& p, Tween& t, int dt) {
            bool active = t.advance(dt);
            p.x = std::int16_t(t.value());
            p.y = std::int16_t(t.value(1));
            return active;
        });
        update(angle, d, overlay, delta, [](Primitive& p, Tween& t, int dt) {
            bool active = t.advance(dt);
            p.angle = std::int16_t(t.value());
            return active;
        });
        update(scale, d, overlay, delta, [](Primitive& p, Tween& t, int dt) {
            bool active = t.advance(dt);
            p.scaleX = std::int16_t(t.value());
            // The linear branch uses X0 as the base of both axes. On the
            // finishing tick it copies Y1 directly, like the other curves.
            const int offset = t.curve == 1 ? t.from[0] - t.from[1] : 0;
            p.scaleY = std::int16_t(t.value(1) + offset);
            return active;
        });
        update(depth, d, overlay, delta, [](Primitive& p, Tween& t, int dt) {
            bool active = t.advance(dt);
            p.z = std::int16_t(t.value());
            return active;
        });
        if (camera.curve && !cameraPaused && !overlay) {
            for (unsigned i = 1; i < d.primitives.size(); ++i)
                if (d.primitives[i].flags & 4) d.primitives[i].flags |= 0x40;
            camera.advance(delta);
            for (unsigned i = 0; i < 3; ++i) d.camera[i] = camera.value(i);
            // In the pinned builds curve 1 adds Y0 to the Z displacement.
            if (camera.curve == 1) d.camera[2] += camera.from[1] - camera.from[2];
        }
    }
};
} // namespace fvp
