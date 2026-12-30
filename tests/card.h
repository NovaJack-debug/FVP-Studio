#ifndef FVP_TEST_CARD_H
#define FVP_TEST_CARD_H
#include <stdint.h>

/* A purely synthetic coordinate pattern. The expected output uses screen
   coordinates independent of the renderer and its transforms. */
static inline uint32_t card_rgb(unsigned x, unsigned y) {
    return ((x & 1) ? 0xff0000u : 0) | ((y & 1) ? 0xff00u : 0) |
           ((x * 73 + y * 151 + (x >> 6) + (y >> 5)) & 255U);
}
static inline uint32_t card_overlay(unsigned x, unsigned y) {
    return ((x ^ y) & 1) ? 0x00d76a23u : 0xffd76a23u;
}
enum { CARD_BASE, CARD_OVERLAY, CARD_MASK };
static inline uint32_t mask_alpha(unsigned x, unsigned y) {
    return ((x / 3u + y / 5u) & 1u) ? 255u : 0u;
}
static inline uint32_t expected_rgb(unsigned x, unsigned y, int layout) {
    if (layout == CARD_MASK && !mask_alpha(x, y)) return 0;
    if (layout == CARD_OVERLAY) {
        if (x >= 3266 && x < 3596 && y >= 1854 && y < 1984) return 0x1a94cfu;
        if (x >= 2977 && x < 3490 && y >= 1743 && y < 2000 &&
            (((x - 2977) ^ (y - 1743)) & 1) == 0) return 0xd76a23u;
    }
    return card_rgb(x, y);
}
/* Non-cryptographic FNV-1a over B,G,R (ignoring undefined X8 alpha).
   A compact extra diagnostic for scaled, non-1:1 outputs. */
static inline uint32_t fold_rgb(uint32_t state, uint32_t pixel) {
    for (unsigned k = 0; k < 3; ++k) {
        state = (state ^ (pixel & 255U)) * 16777619u;
        pixel >>= 8;
    }
    return state;
}
#endif
