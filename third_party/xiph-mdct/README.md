# Inverse MDCT for the FVP research model

This directory adapts the floating point inverse transform from [Xiph.Org libvorbis v1.3.7](https://github.com/xiph/vorbis/tree/v1.3.7). The [BSD license and disclaimer](COPYING) apply to this code. Include the complete notice, conditions and disclaimer with source and binary distributions. The research archive includes this directory.

| Source | Upstream Git blob |
| --- | --- |
| [lib/mdct.c](https://github.com/xiph/vorbis/blob/v1.3.7/lib/mdct.c) | `2a0ff8d01ba232634d259829eb2c0c25a5f2426d` |
| [lib/mdct.h](https://github.com/xiph/vorbis/blob/v1.3.7/lib/mdct.h) | `ceaea617a3476a343fceb24c79a346d63818b954` |
| [COPYING](https://github.com/xiph/vorbis/blob/v1.3.7/COPYING) | `fb456a87bdfafe2cab7de982e8ce11204933ec5c` |

[mdct.hpp](mdct.hpp) is a standalone C++17 decoder adaptation. It omits the forward transform, the integer path and library-specific allocator. It stores lookup tables by block size and uses a local working buffer. The `Sample` type stores binary32 values and promotes them for arithmetic before rounding on assignment. The transform uses a binary32 approximation of π promoted to double. The additional window helper computes and rounds the coefficients mathematically.

[stream.cpp](../../engine/stream.cpp) defines `FVP_VORBIS_TRANSFORM` only for the embedded [stb_vorbis 1.22](../stb_vorbis.c) translation unit. This selects the window, inverse transform and double-precision overlap sum. With the macro omitted, stb's original path is retained. The stb license is reproduced at the end of that file.

The algorithms and measurements are documented in [signals.md](../../signals.md). No data tables are copied from a game.
