#pragma once
#include "program.hpp"
#include <array>

// Two isolated original CPU stages. No fonts, OS rasterizer or GPU resources.
namespace fvp::glyph {
using Pixel = std::uint32_t; // ARGB in a little-endian 32-bit word
using Palette = std::array<Pixel, 4>;
constexpr int glyphStride = 96, glyphRows = 68, maskStride = 384, maskRows = 272;
struct Glyph {
    int width, height;
    std::array<Pixel, glyphStride * glyphRows> pixels{};
};

inline Pixel averageBlock(const Byte* mask, int stride, const Palette& palette) {
    std::array<unsigned, 4> sum{};
    for (int y = 0; y < 4; ++y) {
        for (int x = 0; x < 4; ++x) {
            const unsigned index = mask[y * stride + x];
            check(index < 4, "unknown glyph mask index");
            const Pixel color = palette[index];
            for (int c = 0; c < 4; ++c) sum[c] += (color >> (8 * c)) & 255;
        }
    }
    Pixel out = 0;
    for (int c = 0; c < 4; ++c) out |= (sum[c] / 16) << (8 * c);
    return out;
}

// RVA 0x25B80. Native arguments store edge, body, shadow in that order.
// The public palette is in mask-index order: transparent, body, edge, shadow.
inline Glyph reduce(const std::vector<Byte>& mask, int width, int height, const Palette& colors) {
    check(width > 0 && width <= glyphStride && height > 0 && height <= glyphRows,
          "glyph size out of range");
    check(mask.size() == maskStride * maskRows && colors[0] == 0, "invalid mask or palette");
    Glyph result{width, height};
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x)
            result.pixels[y * glyphStride + x] =
                averageBlock(mask.data() + 4 * y * maskStride + 4 * x, maskStride, colors);
    return result;
}

struct Metrics {
    int size, edge, shadow;

    // CreateFontA receives a negative requested height. The test outline
    // source chooses the matching positive height and a synthetic advance.
    int request() const { return -(size*4 - edge*2 - shadow)*95/100; }
    int height() const { return std::max(3, -request()); }
    int cell(unsigned word) const { return word > 255 ? height() : (height()+1)/2; }
    int width(unsigned word) const { return (cell(word) + edge*2 + shadow + 3)/4; }
};

// RVA 0x25E30. Grow one Manhattan-distance ring per iteration, using
// temporary labels greater than 2. Shadow pixels never cast more shadow.
inline void decorate(std::vector<Byte>& mask, int w, int h, int edge, int shadow,
                     const Palette& colors) {
    check(mask.size() == maskStride*maskRows && edge >= 0 && shadow >= 0 &&
          w >= 0 && w < maskStride && h >= 0 && h < maskRows &&
          w + shadow <= maskStride && h + shadow <= maskRows, "mask decoration bounds");
    if (edge && colors[2]) {
        for (int step = 1; step <= edge; ++step) {
            for (int y = 1; y < h; ++y) {
                for (int x = 1; x < w; ++x) {
                    auto* p = &mask[y*maskStride+x];
                    if (*p == step) {
                        for (int offset : {-maskStride, 1, maskStride, -1})
                            if (p[offset] == 0) p[offset] = Byte(step+1);
                    }
                }
            }
        }
        for (int y = 0; y <= h; ++y)
            for (int x = 0; x <= w; ++x) {
                auto& v = mask[y*maskStride+x];
                if (v > 2) v = 2;
            }
    }
    if (shadow && colors[3]) {
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x) {
                const auto v = mask[y*maskStride+x];
                auto& dst = mask[(y+shadow)*maskStride+x+shadow];
                if ((v == 1 || v == 2) && !dst) dst = 3;
            }
    }
}

// Monochrome bitmap returned by the deterministic test GDI supplier.
// Preserve its DWORD pitch, MSB-first bit order and one-pixel bearings.
inline Glyph synthetic(unsigned word, Metrics metrics, const Palette& palette) {
    const int cell = metrics.cell(word);
    const int width = std::max(1, cell-2), rows = metrics.height()-2;
    const int pitch = (width+31)/32*4;
    std::vector<Byte> outline(std::size_t(pitch*rows));
    std::vector<Byte> mask(maskStride*maskRows);
    if (word != 32) {
        for (int y = 0; y < rows; ++y)
            for (int x = 0; x < width; ++x)
                if ((x/4 + 3*(y/4) + word) % 5)
                    outline[y*pitch+x/8] |= Byte(128 >> (x%8));
        for (int y = 0; y < rows; ++y)
            for (int x = 0; x < width; ++x)
                if (outline[y*pitch+x/8] & (128 >> (x%8))) mask[(y+1)*maskStride+x+1] = 1;
    }
    decorate(mask, cell+2*metrics.edge, metrics.size*4-metrics.shadow,
             metrics.edge, metrics.shadow, palette);
    return reduce(mask, metrics.width(word), metrics.size, palette);
}

inline Pixel blend(Pixel dst, Pixel src) {
    const unsigned alpha = src >> 24, remaining = 255 - alpha;
    if (!alpha) return dst;
    const unsigned coverage = 255 - (255 - (dst >> 24)) * remaining / 255;
    Pixel out = coverage << 24;
    for (unsigned shift : {0u, 8u, 16u}) {
        const auto s = (src >> shift) & 255, d = (dst >> shift) & 255;
        out |= ((s * alpha + d * remaining) / 255) << shift;
    }
    return out;
}

struct Style {
    int body, ruby, mode;
    int bodySpacing, bodyBottom, rubySpacing, rubyBottom;
};
struct Rect { int left, top, right, bottom; };
struct Target {
    int width, height, x, y;
    Rect dirty;
    std::vector<Pixel> pixels;
};

// RVA 0x24550. The configured height is independent of the glyph width.
// The original reads from a fixed stride bitmap and advances by the clipped
// width. It does not move the cursor when the rectangle is completely outside.
inline void compose(Target& dst, const Style& style, const Glyph& glyph, bool ruby) {
    check(dst.width > 0 && dst.width <= 1024 && dst.height > 0 && dst.height <= 1024
              && dst.pixels.size() == std::size_t(dst.width * dst.height), "invalid glyph target");
    const int height = ruby ? style.ruby : style.body;
    check(style.body >= 0 && style.body <= glyphRows && style.ruby >= 0 && style.ruby <= glyphRows
              && glyph.width > 0 && glyph.width <= glyphStride,
          "unsupported glyph extent");
    for (int n : {style.bodySpacing, style.bodyBottom, style.rubySpacing, style.rubyBottom})
        check(n >= -32768 && n <= 32767, "expected 16-bit spacing");
    const int originX = signed16(unsigned(dst.x));
    int originY = signed16(unsigned(dst.y));
    if (!ruby && style.mode == 2) originY += style.ruby + style.rubyBottom;
    const Rect clip{std::max(0, originX), std::max(0, originY),
                    std::min(dst.width, originX + glyph.width),
                    std::min(dst.height, originY + height)};
    if (clip.right <= clip.left || clip.bottom <= clip.top) return;
    auto& d = dst.dirty;
    d.left = std::min(d.left, clip.left);
    d.top = std::min(d.top, clip.top);
    d.right = std::max(d.right, clip.right);
    if (d.bottom < clip.bottom) d.bottom = clip.bottom + (ruby ? style.rubyBottom : style.bodyBottom);
    for (int y = clip.top; y < clip.bottom; ++y) {
        for (int x = clip.left; x < clip.right; ++x) {
            auto& pixel = dst.pixels[y * dst.width + x];
            const int source = (y - originY) * glyphStride + (x - originX);
            pixel = blend(pixel, glyph.pixels[source]);
        }
    }
    const int advance = clip.right - clip.left + (ruby ? style.rubySpacing : style.bodySpacing);
    dst.x = signed16(unsigned(originX + advance));
}
} // namespace fvp::glyph
