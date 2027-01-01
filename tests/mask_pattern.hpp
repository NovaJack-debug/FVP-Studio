#pragma once
#include "mask_stage.hpp"
#include "card.h"

// Independent fixed inputs and a screen-space reference for the D3D9 probe.
// Frame 0/9/18 shows a complete card. Frames 8/17 are the cleared canvas.
struct MaskPattern {
    using Byte = fvp::Byte;
    using U32 = std::uint32_t;
    int step = 0, elapsed = 0;
    bool soft = false;
    void begin(int frame) {
        step = frame % 9;
        soft = frame >= 10;
        if (!step) elapsed = 0;
        else elapsed += mask_ticks[frame];
    }
    unsigned threshold(int x, int y) const {
        return (soft ? 17*(x/2)+29*(y/2)+5 : 73*(x/2)+151*(y/2)) & 255;
    }
    U32 pixel(int x, int y) const {
        if (!step) return card_rgb(x, y);
        if (elapsed >= 1000) return 0;
        const int value = int(threshold(x, y));
        const U32 c = card_rgb(x, y);
        if (!soft) return value >= elapsed*255/1000 ? c : 0;
        const U32 a = U32(std::clamp(255+value-elapsed*510/1000, 0, 255));
        return ((c & 0xff0000u) ? a<<16 : 0) | ((c & 0xff00u) ? a<<8 : 0)
             | (((c & 255)*a + 127)/255);
    }
    static std::vector<Byte> raw(fvp::Size dims, int type, bool alternate = false) {
        const int w = dims.width, h = dims.height, k = w == 3840 ? 2 : 1;
        std::vector<Byte> data(32 + w*h*(type ? 1 : 3));
        std::copy_n("NVSG", 4, data.begin());
        data[4] = 1;
        data[6] = Byte(type);
        data[8] = Byte(w); data[9] = Byte(w>>8);
        data[10] = Byte(h); data[11] = Byte(h>>8);
        auto out = data.begin()+32;
        for (int y = 0; y < h; ++y) {
            for (int x = 0; x < w; ++x) {
                if (type) {
                    *out++ = Byte(alternate ? 5+17*(x/k)+29*(y/k) : 73*(x/k)+151*(y/k));
                } else {
                    const auto c = card_rgb(x, y);
                    *out++ = Byte(c);
                    *out++ = Byte(c>>8);
                    *out++ = Byte(c>>16);
                }
            }
        }
        return data;
    }
};
