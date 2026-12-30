/* Final 1:1 pass of an upscaled 1080p Studio scene. Run AFTER adjust_draw()
   so the supplied UVs describe the actual 4096x4096 scene texture.
   Never mutate caller memory. Both C and the standalone C++ GPU test use this. */
#ifndef FVP_STUDIO_PRESENT_H
#define FVP_STUDIO_PRESENT_H
#include <string.h>

static inline int fvp_align_quad(const void *data, unsigned width, unsigned height, void *output) {
    if (!data || !output || !((width == 3840 && height == 2160) ||
                               (width == 2560 && height == 1440))) return 0;
    /* XYZRHW, diffuse, UV. Do not interpret the diffuse word as float. */
    float v[4][7];
    memcpy(v, data, sizeof v);
    for (unsigned i = 0; i < 4; ++i) {
        float x = (i & 1) ? (float)width : -0.5f;
        float y = (i & 2) ? (float)height : -0.5f;
        float u = (i & 1) ? (float)width / 4096.f : 0.f;
        float t = (i & 2) ? (float)height / 4096.f : 0.f;
        if (v[i][0] != x || v[i][1] != y || v[i][2] != .5f || v[i][3] != 1.f ||
            v[i][5] != u || v[i][6] != t) return 0;
    }
    for (unsigned i = 0; i < 4; ++i) {
        if (i & 1) v[i][0] -= 0.5f;
        if (i & 2) v[i][1] -= 0.5f;
    }
    memcpy(output, v, sizeof v);
    return 1;
}

#ifdef FVP_STUDIO_ADAPTER
/* Only handle the last quad, never sprites, previews or the history texture. */
static int studio_output(IDirect3DDevice9 *d, const void *data, UINT stride,
                         D3DPRIMITIVETYPE type, UINT count, void *copy) {
    if (logic != 1920 || scene <= logic || !is_scene(tex) || rt.Width != scene ||
        rt.Height != scene_h || stride != 28 || type != D3DPT_TRIANGLESTRIP || count != 2)
        return 0;
    IDirect3DSurface9 *target = NULL, *back = NULL;
    int match = SUCCEEDED(IDirect3DDevice9_GetRenderTarget(d, 0, &target)) && target &&
                SUCCEEDED(IDirect3DDevice9_GetBackBuffer(d, 0, 0, D3DBACKBUFFER_TYPE_MONO, &back)) &&
                back == target;
    if (back) IDirect3DSurface9_Release(back);
    if (target) IDirect3DSurface9_Release(target);
    if (!match || !fvp_align_quad(data, scene, scene_h, copy)) return 0;
    if (sampling) note("PixelAlign frame=%u area=%ux%u", frame, scene, scene_h);
    return 1;
}
#endif
#endif
