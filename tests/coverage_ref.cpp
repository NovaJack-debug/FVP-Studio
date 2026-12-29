// Optional comparison against the unmodified FVP Studio 1.00 native/coverage.h.
// Supply that directory on the compiler's include path.
#include <cstdio>
#include "coverage.h"

int main() {
    uint8_t mask[384 * 4]{};
    const uint32_t palette[4]{0, 0xffffffff, 0, 0};
    for (unsigned m = 0; m < 65536; ++m) {
        unsigned n = 0;
        for (int i = 0; i < 16; ++i) {
            const unsigned bit = (m >> i) & 1;
            n += bit;
            mask[(i / 4) * 384 + i % 4] = uint8_t(bit);
        }
        const uint32_t glyph = n * 255 / 16 * 0x01010101u;
        if (!hd_matches(mask, palette, &glyph, 1, 1)) return 2;
        std::printf("%u %u %u %u %u\n", glyph >> 24,
                    hd_sample(mask, palette, 0, 0, 4, 4) >> 24,
                    hd_sample(mask, palette, 2, 0, 4, 4) >> 24,
                    hd_sample(mask, palette, 0, 2, 4, 4) >> 24,
                    hd_sample(mask, palette, 2, 2, 4, 4) >> 24);
    }
}
