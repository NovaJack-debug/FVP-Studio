#pragma once
#include "typeset.hpp"

namespace fvp::glyph {
// Read only the published columns. Keeping unallocated rows implicit also
// lets an entirely empty text box remain transparent after TextClear.
struct LayerView {
    const Typesetter::Buffer& b;
    int width, height;
    explicit LayerView(const Typesetter::Buffer& text)
        : b(text), width(text.target.width), height(text.target.height) {
        check(width > 0 && height > 0 && width <= 1024 && height <= 1024, "text layer extent");
    }
    Pixel sample(int x, int y, bool sharp) const {
        if (x < 0 || y < 0 || x >= 2*width || y >= 2*height) return 0;
        const auto& rows = sharp ? b.visibleHigh : b.visible;
        const auto i = std::size_t(sharp ? y*2*width+x : (y/2)*width+x/2);
        return i < rows.size() ? rows[i] : 0;
    }
    struct Stats {
        unsigned visible = 0, detail = 0, different = 0;
    };
    Stats counts() const {
        Stats result;
        for (int y = 0; y < height; ++y)
            for (int x = 0; x < width; ++x) {
                auto low = sample(2*x,2*y,false), first = sample(2*x,2*y,true);
                if (low >> 24) ++result.visible;
                bool detail = false;
                for (int j = 0; j < 2; ++j)
                    for (int i = 0; i < 2; ++i) {
                        auto value = sample(2*x+i,2*y+j,true);
                        if (value != first) detail = true;
                        if (value != low) ++result.different;
                    }
                if (detail) ++result.detail;
            }
        return result;
    }
};
} // namespace fvp::glyph
