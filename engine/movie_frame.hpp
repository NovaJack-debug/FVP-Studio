#pragma once
#include "display.hpp"

namespace fvp::render {
// DirectShow RGB24 samples have a four-byte aligned stride. The source
// row order is preserved during upload. The draw quad reverses V.
struct MovieFrame {
    Size size{};
    unsigned caps = 0, generation = 0;
    bool ready = false, upload = false;

    unsigned sourcePitch() const {
        check(size.width > 0 && size.height > 0 && size.width <= 4096 && size.height <= 4096,
              "movie dimensions outside model limits");
        return (unsigned(size.width)*3+3) & ~3u;
    }
    void copy(const Byte* source, std::size_t bytes, Byte* target, std::size_t space,
              unsigned pitch) const {
        const auto stride = sourcePitch();
        const auto w = unsigned(size.width), h = unsigned(size.height);
        check(source && bytes >= std::size_t(stride)*h, "movie sample length");
        check(target && pitch >= w*4 && space >= w*4
              && h-1 <= (space-w*4)/pitch, "movie destination pitch");
        for (unsigned y = 0; y < h; ++y) {
            const Byte* in = source + std::size_t(y)*stride;
            Byte* out = target + std::size_t(y)*pitch;
            for (unsigned x = 0; x < w; ++x) {
                out[4*x] = in[3*x];
                out[4*x+1] = in[3*x+1];
                out[4*x+2] = in[3*x+2];
                out[4*x+3] = 255;
            }
        }
    }
    // A deterministic miniature sample used only by the trace verifier.
    // Supply a nontrivial source stride and an independent destination pitch.
    std::uint32_t patternSum() const {
        const unsigned stride = sourcePitch(), pitch = unsigned(size.width)*4+12;
        check(std::size_t(stride)*size.height <= (1u << 20), "movie sample probe limit");
        std::vector<Byte> input(stride*size.height);
        std::vector<Byte> target(pitch*size.height, 0xcc);
        for (unsigned i = 0; i < input.size(); ++i) input[i] = Byte(i*37+11);
        copy(input.data(), input.size(), target.data(), target.size(), pitch);
        std::uint32_t sum = 0;
        for (unsigned i = 0; i < target.size(); ++i) sum += (i+1)*target[i];
        return sum;
    }
};
} // namespace fvp::render
