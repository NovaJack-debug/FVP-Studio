#pragma once
#include "sound.hpp"
#include "motion.hpp"

namespace fvp {
// Each of the four records animates a primitive reference. A shared
// DirectSound status bit drives the sequence, not the sample amplitude.
struct Lips {
    struct Track {
        int state = 0, phase = 0, audio = 0, id = 0, node = 0, ticks = 0;
        std::array<int, 4> references{}, durations{};

        void advance(Display& d, bool overlay, int delta, const SoundBank& sound) {
            if (state != 2) return;
            auto& p = d.node(node);
            if (!Motion::eligible(d, p, overlay)) return;
            p.flags |= 0x40;
            if (delta < 0 || !(sound.channels[36+audio].pcm.status & 1)) {
                phase = ticks = 0;
            } else {
                // A stopped channel sets ticks to zero. Restarting then
                // advances immediately even when the next delta is zero.
                check(ticks >= 0, "negative lip interval");
                while (delta >= ticks) {
                    delta -= ticks;
                    phase = (phase + 1) & 3;
                    ticks = durations[phase];
                    check(ticks > 0, "non-positive truncated lip interval");
                }
                ticks -= delta;
            }
            p.link0c = std::int16_t(references[phase]);
        }
    };
    std::array<Track, 4> tracks{};
    std::array<int, 4> order{0,1,2,3};
    unsigned count = 0;

    void invoke(Display& d, bool overlay, Api api, const Value* a, const SoundBank& bank) {
        if (!within(a[0], 1, 4095)) return;
        const int node = a[0].integer();
        const bool cancel = a[1].is(Tag::Nil);
        if (api == Api::LipAnim && !cancel &&
            (!within(a[1], 0, 3) || !within(a[2], 1, 4095) || !within(a[3], 1, 300000)
             || !within(a[4], 1, 4095) || !within(a[5], 1, 300000))) return;
        for (auto& t : tracks) {
            if (!t.state || t.node != node) continue;
            if (api == Api::LipSync) {
                if (cancel) t.advance(d, overlay, -1, bank);
                t.state = cancel ? 1 : 2;
                return;
            }
            t.advance(d, overlay, -1, bank);
            t.state = 0;
            order[--count] = t.id;
            break;
        }
        if (cancel || api == Api::LipSync || count == tracks.size()) return;
        const int id = order[count++];
        auto& t = tracks[id];
        t.state = 1;
        t.phase = 0;
        t.audio = a[1].integer();
        t.id = id;
        t.node = node;
        const int extra = within(a[6], 1, 4095) && within(a[7], 1, 300000) ? 6 : 2;
        t.references = {a[2].integer(), a[4].integer(), a[extra].integer(), a[4].integer()};
        t.durations = {signed16(a[3].bits), signed16(a[5].bits),
                       signed16(a[extra+1].bits), signed16(a[5].bits)};
        t.ticks = t.durations[0];
    }
    void advance(Display& d, bool overlay, int ticks, const SoundBank& bank) {
        for (auto& t : tracks) t.advance(d, overlay, ticks, bank);
    }
};
} // namespace fvp
