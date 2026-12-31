#pragma once
#include "controls.hpp"
#include "sound.hpp"

namespace fvp {
// A load has its own primitive and timer. The ordinary dissolve and all
// script clocks stay still while the engine presents these extra frames.
struct LoadFrame {
    static constexpr int duration = 600;
    int kind = 0, elapsed = 0, ticks = 0, alpha = -1;
    explicit LoadFrame(bool incoming) : kind(incoming ? 2 : 3) {}

    bool active() const { return kind >= 2; }
    void advance(int delta) {
        check(active() && delta >= -1 && delta <= 300000, "invalid load tick");
        ticks = delta;
        elapsed += ticks;
        if (ticks < 0 || elapsed >= duration) kind = kind == 3 ? 1 : 0;
        switch (kind) {
        case 3: alpha = elapsed * 255 / duration; break;
        case 2: alpha = 255 - elapsed * 255 / duration; break;
        case 1: alpha = 255; break;
        default: alpha = -1; // no geometry on the last incoming presentation
        }
    }
};
struct LoadTiming {
    std::array<std::vector<int>, 2> phases;
    bool enabled() const { return !phases[0].empty(); }

    // First delta is zero. Thereafter the caller supplies the duration of
    // the previous presentation. -1 supplies the skip input to that poll.
    template<class Draw>
    void play(bool incoming, Input& input, SoundBank& sound, unsigned mixerTicks, Draw draw) const {
        const auto& samples = phases[incoming ? 1 : 0];
        check(!samples.empty() && samples.size() <= 256 && samples.front() <= 0,
              "load phase must begin at zero or skip");
        if (!incoming) for (auto& c : sound.channels) c.stop(LoadFrame::duration);
        LoadFrame frame(incoming);
        for (const auto delta : samples) {
            check(delta >= -1 && delta <= 300000, "invalid load sample");
            input.raw = (input.raw & ~2u) | (delta < 0 ? 2u : 0u);
            input.pollButtons();
            frame.advance((input.state & 2) ? -1 : std::max(delta, 0));
            draw(frame);
            // The sound manager reads the main loop's cached delta, even
            // when the measured presentation time changes on every pass.
            sound.advance(mixerTicks);
        }
        check(!frame.active(), "incomplete load phase");
        if (!incoming) for (auto& c : sound.channels) c.stop(0);
    }
};
} // namespace fvp
