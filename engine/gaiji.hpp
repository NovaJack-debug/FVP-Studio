#pragma once
#include "history.hpp"
#include "resources.hpp"
#include "glyph.hpp"

namespace fvp {
// External characters are indexed by the packed spelling, then by size.
// Preserve insertion order because the original stores both as vectors.
struct Gaiji {
    struct Bitmap {
        int size, width, height, x, y;
        std::string path;
        std::vector<Byte> pixels;
    };
    struct Group {
        std::vector<std::uint16_t> spelling;
        std::vector<Bitmap> variants;
    };
    std::vector<Group> groups;
    std::size_t bytes = 0;

    const Bitmap* find(const std::vector<std::uint16_t>& key, int size) const {
        for (const auto& group : groups) {
            if (group.spelling != key) continue;
            const Bitmap* best = nullptr;
            // Choose the largest size at or below the request. If all
            // variants are larger, keep the smallest available size.
            for (const auto& g : group.variants) {
                if (g.size == size) return &g;
                if (!best || (best->size > size && g.size < best->size) ||
                    (best->size < size && g.size <= size && g.size > best->size))
                    best = &g;
            }
            return best;
        }
        return nullptr;
    }

    glyph::Glyph raster(const std::vector<std::uint16_t>& key, int size,
                        const glyph::Palette& palette, bool hd = false) const {
        const auto* bitmap = find(key, size);
        check(bitmap != nullptr, "unresolved external character");
        std::vector<Byte> mask(glyph::maskStride * glyph::maskRows);
        const int delta = (size - bitmap->size)/2;
        const int left = bitmap->x + delta, top = bitmap->y + delta;
        const auto w = std::min(bitmap->width, size*4 - left);
        const auto h = std::min(bitmap->height, size*4 - top);
        // The native path skips columns when x is negative. For y it
        // shortens the copied span but still starts at source row zero.
        for (int y = 0; y < h + std::min(0, top); ++y) {
            const auto dst = (y + std::max(0, top)) * glyph::maskStride;
            for (int x = std::max(0, -left); x < w; ++x)
                mask[dst + left + x] = bitmap->pixels[y * bitmap->width + x];
        }
        return glyph::reduce(std::move(mask), size, size, palette, hd);
    }

    void load(const Value* a, const Values& values, Resources& resources, std::string_view folder,
              TextEncoding encoding) {
        if (!a[0].text() || !within(a[1], 12, 64) || !a[2].text()) return;
        loadVariant(encoding.pack(values.text(a[0])), a[1].integer(), values.text(a[2]), resources, folder);
    }
    void loadVariant(std::vector<std::uint16_t> key, int size, std::string_view path,
                     Resources& resources, std::string_view folder) {
        check(size >= 12 && size <= 64, "gaiji size");
        check(key.size() <= 511 && path.size() <= 4096, "gaiji string limit");
        auto data = resources.load(path, folder);
        auto word = [&](int offset) {
            return signed16(unsigned(data[offset]) | unsigned(data[offset+1]) << 8);
        };
        check(data.size() >= 32 && std::equal(data.begin(), data.begin()+4, "NVSG")
              && word(6) == 4, "gaiji requires NVSG type 4");
        const auto w = word(8), h = word(10);
        check(w > 0 && h > 0 && data.size() - 32 == std::size_t(w) * h, "gaiji pixel length");
        auto group = std::find_if(groups.begin(), groups.end(), [&](const Group& item) {
            return item.spelling == key;
        });
        if (group == groups.end()) {
            check(groups.size() < 4096, "gaiji group limit");
            groups.push_back({std::move(key), {}});
            group = groups.end() - 1;
        }
        auto& list = group->variants;
        auto variant = std::find_if(list.begin(), list.end(), [&](const Bitmap& item) {
            return item.size == size;
        });
        if (variant != list.end()) bytes -= variant->pixels.size() + variant->path.size();
        bytes += data.size() - 32 + path.size();
        check(bytes <= (32u << 20), "gaiji memory limit");
        Bitmap bitmap{size, w, h, word(12), word(14), std::string(path),
                      std::vector<Byte>(data.begin()+32, data.end())};
        if (variant != list.end()) *variant = std::move(bitmap);
        else list.push_back(std::move(bitmap));
    }
};
} // namespace fvp
