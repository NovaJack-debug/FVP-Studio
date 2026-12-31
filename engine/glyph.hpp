#pragma once
#include "program.hpp"
#include <array>
#include <memory>

// Engine-side glyph processing, independent of the source of the bitmap.
namespace fvp::glyph {
using Pixel = std::uint32_t; // ARGB in a little-endian 32-bit word
using Palette = std::array<Pixel, 4>;
constexpr int glyphStride = 96, glyphRows = 68, maskStride = 384, maskRows = 272;
constexpr int maskBytes = maskStride * maskRows;
struct Glyph {
    int width, height;
    std::array<Pixel, glyphStride * glyphRows> pixels{};
    std::vector<Byte> mask{};
    Palette palette{};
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
inline Glyph sampleMask(const Byte* mask, int width, int height, const Palette& colors) {
    check(width > 0 && width <= glyphStride && height > 0 && height <= glyphRows,
          "glyph size out of range");
    check(mask && colors[0] == 0, "invalid mask or palette");
    Glyph result{width, height};
    for (int y = 0; y < height; ++y)
        for (int x = 0; x < width; ++x)
            result.pixels[y * glyphStride + x] =
                averageBlock(mask + 4 * y * maskStride + 4 * x, maskStride, colors);
    return result;
}

inline Glyph reduce(std::vector<Byte> mask, int width, int height, const Palette& colors, bool retain = false) {
    check(mask.size() == maskBytes, "invalid mask size");
    auto result = sampleMask(mask.data(), width, height, colors);
    if (retain) {
        result.mask = std::move(mask);
        result.palette = colors;
    }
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
inline void decorate(Byte* mask, int w, int h, int edge, int shadow,
                     const Palette& colors) {
    check(mask && edge >= 0 && shadow >= 0 &&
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

// The GDI advance controls the cursor. The black box can be narrower,
// offset from the origin, or empty for a character such as space.
struct Outline {
    int width = 0, rows = 0, left = 0, top = 0, advance = 0, ascent = 0;
    std::vector<Byte> bits;
    int pitch() const { return (width+31)/32*4; }
};

struct Font {
    virtual ~Font() = default;
    virtual Outline read(int request, unsigned word, bool bitmap) = 0;
    virtual std::string name() const = 0; // UTF-8 actual family selected
    virtual int charset() const = 0;
    virtual Byte* mask() = 0; // one top-down 384 x 272 indexed DIB
};
std::unique_ptr<Font> systemFont(const std::string& family);
std::unique_ptr<Font> systemFontBytes(const std::string& family);

inline int logicalWidth(int cell, Metrics m) {
    check(cell >= 0 && cell <= maskStride && m.edge >= 0 && m.edge <= 64 &&
          m.shadow >= 0 && m.shadow <= 64, "glyph advance");
    return (cell + m.edge*2 + m.shadow + 3)/4;
}

// RVA 0x328F0. Rasterize the selected monochrome outline at its actual
// bearing. The origin along Y is measured up from the baseline.
inline void classify(Byte* mask, const Outline& src, Metrics m, const Palette& palette) {
    check(src.width >= 0 && src.width < maskStride && src.rows >= 0 && src.rows <= maskRows &&
          src.bits.size() == std::size_t(src.pitch()*src.rows) &&
          src.left >= -maskStride && src.left <= maskStride &&
          src.top >= -maskRows && src.top <= maskRows && src.ascent >= 0 && src.ascent <= maskRows &&
          m.size > 0 && m.size <= glyphRows, "outline geometry");
    check(logicalWidth(src.advance, m) <= glyphStride, "glyph width");
    std::fill_n(mask, maskBytes, Byte{});
    const int offset = std::max(0, src.ascent-src.top)*maskStride + src.left;
    for (int y = 0; y < src.rows; ++y)
        for (int x = 0; x < src.width; ++x)
            if (src.bits[y*src.pitch()+x/8] & (128 >> (x%8))) {
                // Signed bearings can reach the previous row in the native
                // linear scratch area. Never address outside the allocation.
                const int at = offset + y*maskStride + x;
                check(at >= 0 && at < maskBytes, "outline exceeds scratch mask");
                mask[at] = 1;
            }
    decorate(mask, src.advance+2*m.edge, m.size*4-m.shadow, m.edge, m.shadow, palette);
}

inline Glyph renderOutline(const Outline& src, Metrics m, const Palette& palette, Font* font, bool retain) {
    std::vector<Byte> local;
    if (!font) local.resize(maskBytes);
    Byte* mask = font ? font->mask() : local.data();
    check(mask, "missing glyph workspace");
    classify(mask, src, m, palette);
    auto result = sampleMask(mask, logicalWidth(src.advance, m), m.size, palette);
    if (retain) {
        if (font) result.mask.assign(mask, mask+maskBytes);
        else result.mask = std::move(local);
        result.palette = palette;
    }
    return result;
}

inline Outline fixture(unsigned word, Metrics metrics) {
    Outline result;
    result.advance = metrics.cell(word);
    result.ascent = metrics.height();
    if (word == 32) return result;
    result.width = std::max(1, result.advance-2);
    result.rows = result.ascent-2;
    result.left = 1;
    result.top = result.ascent-1;
    result.bits.resize(std::size_t(result.pitch()*result.rows));
    for (int y = 0; y < result.rows; ++y)
        for (int x = 0; x < result.width; ++x)
            if ((x/4 + 3*(y/4) + word) % 5)
                result.bits[y*result.pitch()+x/8] |= Byte(128 >> (x%8));
    return result;
}

inline Glyph raster(unsigned word, Metrics m, const Palette& palette, Font* font = nullptr, bool hd = false) {
    const auto src = font ? font->read(m.request(), word, true) : fixture(word, m);
    return renderOutline(src, m, palette, font, hd);
}

// Sample the original 4x mask at half-logical-pixel intervals. This
// preserves the per-channel [1,3,3,1] filter in Studio 1.00 coverage.h.
inline Pixel halfSample(const Glyph& g, int cx, int cy) {
    constexpr unsigned taps[4] = {1,3,3,1};
    std::array<unsigned,4> sum{};
    for (int j = 0; j < 4; ++j) {
        const int y = cy+j-1;
        if (y < 0 || y >= g.height*4) continue;
        for (int i = 0; i < 4; ++i) {
            const int x = cx+i-1;
            if (x < 0 || x >= g.width*4) continue;
            const auto pixel = g.palette.at(g.mask[y*maskStride+x]);
            const unsigned weight = taps[i]*taps[j];
            for (int c = 0; c < 4; ++c) sum[c] += ((pixel >> (c*8)) & 255)*weight;
        }
    }
    Pixel out = 0;
    for (int c = 0; c < 4; ++c) out |= ((sum[c]+32)/64) << (c*8);
    return out;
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
inline void compose(Target& dst, const Style& style, const Glyph& glyph, bool ruby,
                    std::vector<Pixel>* high = nullptr) {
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
    if (high) {
        check(glyph.mask.size() == maskStride*maskRows && glyph.height == height, "missing glyph mask");
        const auto pixels = std::size_t(clip.bottom)*dst.width*4;
        if (pixels > high->size()) high->resize(pixels);
    }
    auto& d = dst.dirty;
    d.left = std::min(d.left, clip.left);
    d.top = std::min(d.top, clip.top);
    d.right = std::max(d.right, clip.right);
    if (d.bottom < clip.bottom) d.bottom = clip.bottom + (ruby ? style.rubyBottom : style.bodyBottom);
    for (int y = clip.top; y < clip.bottom; ++y) {
        for (int x = clip.left; x < clip.right; ++x) {
            auto& pixel = dst.pixels[y * dst.width + x];
            const int source = (y - originY) * glyphStride + (x - originX);
            // Keep transparent logical cells empty. Neighbouring samples
            // must not introduce a halo outside the original footprint.
            if (high && (glyph.pixels[source] >> 24)) {
                for (int j = 0; j < 2; ++j)
                    for (int i = 0; i < 2; ++i) {
                        const auto v = halfSample(glyph, 4*(x-originX)+2*i, 4*(y-originY)+2*j);
                        auto& dest = (*high)[(2*y+j)*(2*dst.width)+2*x+i];
                        dest = blend(dest, v);
                    }
            }
            pixel = blend(pixel, glyph.pixels[source]);
        }
    }
    const int advance = clip.right - clip.left + (ruby ? style.rubySpacing : style.bodySpacing);
    dst.x = signed16(unsigned(originX + advance));
}
} // namespace fvp::glyph
