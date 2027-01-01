#pragma once
#include "program.hpp"
#include <algorithm>
#include <cstdint>
#include <cstring>
#include <vector>

namespace fvp::render {
// Top-down little-endian BGRA/XRGB. Padding and the unused high byte of the
// back buffer must not affect either the hash or a binary capture.
struct SurfaceView {
    const Byte* data;
    std::size_t pitch;
    Size size;
    const Byte* row(int y) const { return data+std::size_t(y)*pitch; }

    void checkExtent() const {
        check(data && size.width > 0 && size.height > 0 &&
              size.width <= 8192 && size.height <= 8192 &&
              pitch >= 4u*unsigned(size.width), "short readback surface");
    }
    std::uint32_t checksum() const {
        checkExtent();
        std::uint32_t state = 2166136261u;
        for (int y=0; y<size.height; ++y) {
            const auto* p = row(y);
            for (int x=0; x<size.width; ++x, p+=4)
                for (int k=0; k<3; ++k) state = (state ^ p[k])*16777619u;
        }
        return state;
    }
    unsigned differences(const SurfaceView& other) const {
        checkExtent();
        other.checkExtent();
        check(size.width == other.size.width && size.height == other.size.height, "readback size mismatch");
        unsigned count = 0;
        for (int y=0; y<size.height; ++y) {
            const auto* a = row(y);
            const auto* b = other.row(y);
            for (int x=0; x<size.width; ++x, a+=4, b+=4)
                count += a[0] != b[0] || a[1] != b[1] || a[2] != b[2];
        }
        return count;
    }
    std::vector<Byte> snapshot(bool header = false) const {
        checkExtent();
        const unsigned w = unsigned(size.width), h = unsigned(size.height);
        const unsigned pixels = 4*w*h, offset = header ? 54 : 0;
        std::vector<Byte> result(pixels+offset);
        if (header) {
            auto put = [&](int at, std::uint32_t n) {
                for (unsigned i = 0; i < 4; ++i) result[at+i] = Byte(n >> (8*i));
            };
            result[0] = 'B'; result[1] = 'M';
            put(2, pixels+54);
            put(10, 54);
            put(14, 40);
            put(18, w);
            put(22, 0u-h);
            result[26] = 1;
            result[28] = 32;
            put(34, pixels);
        }
        for (unsigned y=0; y<h; ++y) {
            auto* dst = result.data()+offset+4*y*w;
            std::memcpy(dst, row(int(y)), 4*w);
            for (unsigned x=0; x<w; ++x) dst[4*x+3] = 255;
        }
        return result;
    }
};
} // namespace fvp::render
