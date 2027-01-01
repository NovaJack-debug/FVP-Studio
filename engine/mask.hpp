#pragma once
#include "program.hpp"
#include <algorithm>
#include <array>
#include <memory>

namespace fvp {
// A transition file contains a single byte per logical pixel. No color or
// pivot is taken from the graphic. The previous scene supplies all RGB.
struct TransitionMask {
    Size size;
    std::vector<Byte> alpha;

    // Video::LoadMask, RVA 0x2CBD0. Ignore bytes beyond the first plane as
    // the original does. Reject a short read before touching the payload.
    TransitionMask(std::vector<Byte> raw, Size canvas) : size(canvas) {
        const auto word = [&](unsigned i) { return unsigned(raw[i]) | unsigned(raw[i+1]) << 8; };
        check(raw.size() >= 32 && std::equal(raw.begin(), raw.begin()+4, "NVSG") && word(6) == 3,
              "transition requires NVSG type 3");
        check(size.width > 0 && size.height > 0 && size.width <= 4096 && size.height <= 4096 &&
              word(8) == unsigned(size.width) && word(10) == unsigned(size.height),
              "type-3 mask must match canvas");
        const auto n = std::size_t(size.width)*size.height;
        check(raw.size() >= 32+n, "short transition mask");
        alpha.assign(raw.begin()+32, raw.begin()+32+n);
    }

    // RVA 0x2E950. The 2x adapter samples the nearest source at the
    // destination center. The native path is the identity transformation.
    void apply(Byte* data, std::size_t bytes, unsigned pitch, Size dest) const {
        check(data && dest.width >= 1 && dest.height >= 1 && dest.width <= 4096 &&
              dest.height <= 4096 && pitch >= unsigned(4*dest.width) && pitch % 4 == 0 &&
              bytes/pitch >= unsigned(dest.height), "short mask surface");
        std::array<unsigned,4096> cols;
        for (int x = 0; x < dest.width; ++x)
            cols[x] = unsigned(((2*x+1)*size.width)/(2*dest.width));
        for (int y = 0; y < dest.height; ++y) {
            const int sy = ((2*y+1)*size.height)/(2*dest.height);
            const auto* source = alpha.data()+sy*size.width;
            auto* row = data+std::size_t(y)*pitch;
            for (int x = 0; x < dest.width; ++x) row[x*4+3] = source[cols[x]];
        }
        // RVA 0x2E992 writes the same red word repeatedly just below the
        // native rectangle. Never write it into active or unavailable pixels.
        if (size.width == dest.width && size.height == dest.height &&
            bytes-std::size_t(dest.height)*pitch >= 4) {
            auto* tail = data+std::size_t(dest.height)*pitch;
            tail[0] = tail[1] = 0;
            tail[2] = tail[3] = 255;
        }
    }

    std::array<std::uint32_t,4> summary() const {
        std::uint32_t sum = 0, weighted = 0, index = 0;
        for (auto value : alpha) {
            sum += value;
            weighted += ++index * value;
        }
        return {unsigned(size.width), unsigned(size.height), sum, weighted};
    }
};
using MaskRef = std::shared_ptr<const TransitionMask>;
} // namespace fvp
