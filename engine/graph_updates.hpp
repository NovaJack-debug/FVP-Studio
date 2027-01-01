#pragma once
#include "program.hpp"
#include <algorithm>
#include <array>
#include <memory>
#include <vector>

namespace fvp {
// The original allocates Graph objects during script dispatch. A second
// GraphLoad can release the first texture before a draw ever references it.
enum class GraphAction { Release, Bgr, Bgra, Tint, Parts, Thumbnail, Blank,
                         TextAllocate, TextClear, TextPublish, Declared };
enum class GraphCapture { Off, Layout, Summary, Pixels };
using GraphPixels = std::vector<std::uint32_t>;

struct GraphUpdate {
    GraphAction action;
    int slot;
    unsigned revision;
    Size size;
    std::shared_ptr<const GraphPixels> pixels{};
    std::uint32_t sum = 0, weighted = 0;
    using Region = std::array<int,4>;
    Region patch{};
    bool single = false;
    bool text() const { return slot >= 4096 && slot < 4128; }
    bool partial() const { return action == GraphAction::Parts || action == GraphAction::TextPublish; }
    Region rect() const {
        return partial() ? patch : Region{0, 0, size.width, size.height};
    }
    void record(GraphCapture mode, const GraphPixels& source) {
        if (mode == GraphCapture::Pixels) pixels = std::make_shared<GraphPixels>(source);
        if (mode == GraphCapture::Pixels || mode == GraphCapture::Summary) {
            std::uint32_t n = 0;
            for (auto color : source) {
                sum += color;
                weighted += ++n * color;
            }
        }
    }
    bool load() const {
        return action == GraphAction::Bgr || action == GraphAction::Bgra ||
               action == GraphAction::Thumbnail || action == GraphAction::Blank ||
               action == GraphAction::TextAllocate || action == GraphAction::Declared;
    }
    const char* name() const {
        switch (action) {
        case GraphAction::Release: return "release";
        case GraphAction::Bgr: return "bgr";
        case GraphAction::Bgra: return "bgra";
        case GraphAction::Tint: return "tint";
        case GraphAction::Parts: return "parts";
        case GraphAction::Thumbnail: return "thumbnail";
        case GraphAction::Blank: return "blank";
        case GraphAction::TextAllocate: return "text_alloc";
        case GraphAction::TextClear: return "text_clear";
        case GraphAction::TextPublish: return "text_publish";
        case GraphAction::Declared: return "declared";
        }
        throw std::runtime_error("unknown Graph operation");
    }
};

// Zero-based insertion position within the normalized D3D9 command stream.
// NVSG uses a grid of 256-square textures. A thumbnail has one padded texture.
struct TextureUpdate {
    std::size_t before;
    unsigned first;
    GraphUpdate image;
    Size surface{256,256};
    struct Tile {
        unsigned id;
        int x, y, left, top, right, bottom;
    };
    template<class F>
    void eachTile(F callback) const {
        const auto [w,h] = image.size;
        const auto [left,top,right,bottom] = image.rect();
        check(first && w > 0 && h > 0 && w <= 4096 && h <= 4096 && left >= 0 &&
              top >= 0 && left < right && right <= w && top < bottom && bottom <= h,
              "invalid texture change");
        const int tx = surface.width, ty = surface.height;
        check(tx > 0 && ty > 0 && tx <= 4096 && ty <= 4096 &&
              (image.single ? tx >= w && ty >= h : tx == 256 && ty == 256), "invalid texture extent");
        unsigned id = first;
        for (int y = 0; y < h; y += ty) {
            for (int x = 0; x < w; x += tx, ++id) {
                if (x >= right || x+tx <= left || y >= bottom || y+ty <= top) continue;
                callback(Tile{id, x, y, std::max(x, left), std::max(y, top),
                              std::min(x+tx, right), std::min(y+ty, bottom)});
            }
        }
    }
    // Lock the entire managed tile. Preserve padding, and on a partial update
    // preserve every active texel outside the region changed by Parts.
    void write(const Tile& tile, Byte* dst, std::size_t capacity, unsigned pitch) const {
        const auto [w,h] = image.size;
        const int tx = surface.width, ty = surface.height;
        check(tx > 0 && ty > 0 && tx <= 4096 && ty <= 4096 &&
              dst &&
              pitch >= unsigned(tx)*4 && capacity/pitch >= unsigned(ty) &&
              tile.x >= 0 && tile.y >= 0 && tile.x <= tile.left && tile.y <= tile.top &&
              tile.right <= std::min(tile.x+tx,w) && tile.bottom <= std::min(tile.y+ty,h),
              "invalid managed surface");
        if (image.load() || image.action == GraphAction::TextClear)
            for (int y = 0; y < ty; ++y)
                std::fill_n(dst+std::size_t(y)*pitch, tx*4, Byte{});
        if (image.action == GraphAction::TextAllocate || image.action == GraphAction::TextClear) return;
        const bool tight = image.action == GraphAction::TextPublish;
        const int width = tight ? tile.right-tile.left : w;
        const int height = tight ? tile.bottom-tile.top : h;
        check(width > 0 && height > 0 && image.pixels &&
              image.pixels->size() == std::size_t(width)*height, "missing texture pixels");
        for (int y = tile.top; y < tile.bottom; ++y) {
            auto* row = dst + std::size_t(y-tile.y)*pitch + (tile.left-tile.x)*4;
            for (int x = tile.left; x < tile.right; ++x) {
                const auto offset = tight ? std::size_t(y-tile.top)*width+(x-tile.left)
                                          : std::size_t(y)*w+x;
                const auto color = (*image.pixels)[offset];
                for (int shift = 0; shift < 32; shift += 8) *row++ = Byte(color>>shift);
            }
        }
    }
};
} // namespace fvp
