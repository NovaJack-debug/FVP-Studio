#pragma once
#include "display.hpp"
#include <memory>

namespace fvp::render {
// DirectShow RGB24 samples have a four-byte aligned stride. The source
// row order is preserved during upload. The draw quad reverses V.
struct MovieFrame {
    Size size{};
    unsigned caps = 0, generation = 0;
    bool ready = false, upload = false;
    std::shared_ptr<const std::vector<Byte>> samples{};
    std::size_t offset = 0;

    unsigned sourcePitch() const {
        check(size.width > 0 && size.height > 0 && size.width <= 4096 && size.height <= 4096,
              "movie dimensions outside model limits");
        return (unsigned(size.width)*3+3) & ~3u;
    }
    std::size_t sampleBytes() const { return std::size_t(sourcePitch())*size.height; }
    const Byte* source() const {
        check(samples && offset <= samples->size() && sampleBytes() <= samples->size()-offset,
              "missing RGB24 movie frame");
        return samples->data()+offset;
    }
    // Compare raw input with an independently pitched guest lock. The x86
    // test sink leaves twelve bytes of 0xcc padding at the end of every row.
    std::uint32_t sampleSum() const {
        if (!samples) return patternSum();
        const auto* p = source();
        const auto stride = sourcePitch();
        std::uint32_t sum = 0, index = 0;
        for (int y=0; y<size.height; ++y) {
            const auto* line = p + std::size_t(y)*stride;
            for (int x=0; x<size.width; ++x) {
                for (int j=0; j<3; ++j) sum += (++index)*line[3*x+j];
                sum += (++index)*255u;
            }
            for (int j=0; j<12; ++j) sum += (++index)*0xccu;
        }
        return sum;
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
