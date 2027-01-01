#pragma once
#include <algorithm>
#include <cstdint>

namespace fvp::render {
// A reference for texel-aligned 8-bit textures on a single measured D3D9 HAL.
// Keep the rule explicit: no claim about the internal precision of other GPUs.
enum class Opacity { Nearest, Measured };

inline unsigned modulatedAlpha(unsigned texture, unsigned diffuse, Opacity rule) {
    const unsigned product = texture*diffuse;
    if (rule == Opacity::Nearest) return (product+127)/255;
    const unsigned level = (product*4096)/(255*255);
    return (level*255+2047)/4096;
}

// SRCALPHA with either INVSRCALPHA or ONE. RGB targets ignore the X channel.
inline std::uint32_t blendRgb(std::uint32_t dst, std::uint32_t src, unsigned opacity,
                              bool additive, Opacity rule) {
    const unsigned a = modulatedAlpha(src>>24, opacity, rule);
    std::uint32_t out = 0;
    for (int shift = 0; shift < 24; shift += 8) {
        const unsigned s = (src>>shift)&255, d = (dst>>shift)&255;
        const unsigned value = (s*a + d*(additive ? 255 : 255-a) + 127)/255;
        out |= std::min(value,255u) << shift;
    }
    return out;
}
} // namespace fvp::render
