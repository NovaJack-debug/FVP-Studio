#pragma once
#include "graph_stage.hpp"
#include "../engine/blend.hpp"

// Source pixels come from the VM, verified separately after each original
// x86 unlock. Position and compositing here are independent of the quads.
struct GraphPattern {
    using Byte = fvp::Byte;
    using U32 = std::uint32_t;
    const fvp::Image* ground = nullptr;
    const fvp::Image* glass = nullptr;
    int frame = 0;
    static U32 sample(const fvp::Image* src, int x, int y) {
        if (!src || x < 0 || x >= src->width || y < 0 || y >= src->height) return 0;
        return src->pixels[std::size_t(y)*src->width+x];
    }
    U32 pixel(int x, int y, fvp::render::Opacity rule = fvp::render::Opacity::Measured) const {
        using fvp::render::blendRgb;
        if (y < 1872 || x < 3278) return 0;
        const auto dst = sample(ground, x-3540, y-1872) & 0xffffff;
        if (frame >= 13) return dst;
        if (x < 3540) return blendRgb(0, sample(glass, x-3278, y-1884), 255, false, rule);
        return blendRgb(dst, sample(glass, x-3554, y-1884), frame == 1 ? 255 : 173,
                     frame >= 2 && frame <= 7, rule);
    }
    static std::vector<Byte> raw(int w, int h, int kind) {
        std::vector<Byte> data(32);
        std::copy_n("NVSG", 4, data.begin());
        data[4] = 1;
        data[6] = Byte(kind);
        data[8] = Byte(w); data[9] = Byte(w>>8);
        data[10] = Byte(h); data[11] = Byte(h>>8);
        const int frames = kind == 2 ? 3 : 1;
        data[20] = Byte(frames);
        if (kind == 2) { data[12] = 254; data[14] = 252; }
        constexpr Byte alpha[] = {0, 1, 63, 127, 128, 129, 191, 254, 255};
        for (int z = 0; z < frames; ++z) {
            for (int y = 0; y < h; ++y) {
                for (int x = 0; x < w; ++x) {
                    if (!kind) {
                        data.insert(data.end(), {Byte(x+13*y+55), Byte(3*x+y+11), Byte(x^y^123)});
                    } else {
                        data.insert(data.end(), {Byte(x+3*y+69*z), Byte(y+5*x+87*z), Byte(x^y^211^z),
                                                 alpha[(x+2*y+3*z)%std::size(alpha)]});
                    }
                }
            }
        }
        return data;
    }
    static void mount(fvp::Host& host) {
        auto& files = host.resources.direct;
        files.try_emplace("art/ground",raw(291,263,0));
        files.try_emplace("art/glass",raw(262,259,1));
        files.try_emplace("art/swap",raw(33,29,0));
        files.try_emplace("art/strip",raw(8,7,2));
    }
};
