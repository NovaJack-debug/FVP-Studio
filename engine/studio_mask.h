/* Optional research adapter for the seven FVP Studio 1.00 profiles.
   Included after Studio's draw.h in a disposable instrumented build.
   The host serializes the original engine's frame calls on its render thread. */
#ifndef FVP_STUDIO_MASK_H
#define FVP_STUDIO_MASK_H

/* State belongs to a single device wrapper. Keep a full-resolution colour
   snapshot only between a compatible readback and its paired upload. */
typedef struct {
    IDirect3DSurface9 *legacy, *snapshot;
    unsigned frame_id;
    DWORD thread_id;
} MaskPair;

static void mask_drop(MaskPair *pair) {
    if (pair->snapshot) IDirect3DSurface9_Release(pair->snapshot);
    if (pair->legacy) IDirect3DSurface9_Release(pair->legacy);
    *pair = (MaskPair){0};
}

static void mask_capture(MaskPair *pair, IDirect3DDevice9 *device, IDirect3DSurface9 *src,
                         IDirect3DSurface9 *cpu, HRESULT hr) {
    mask_drop(pair);
    if (FAILED(hr) || logic != 1920 || (scene != 2560 && scene != 3840) ||
        scene_h != scene * 9 / 16 || !src || !cpu) return;
    D3DSURFACE_DESC a = description(src), b = description(cpu);
    if (!scaled(a) || a.Pool != D3DPOOL_DEFAULT || a.Format != D3DFMT_A8R8G8B8 ||
        b.Pool != D3DPOOL_SYSTEMMEM || b.Format != a.Format ||
        b.Width != 2048 || b.Height != 2048) return;
    IDirect3DSurface9 *full = NULL;
    hr = IDirect3DDevice9_CreateOffscreenPlainSurface(device, a.Width, a.Height, a.Format,
                                                       D3DPOOL_SYSTEMMEM, &full, NULL);
    if (SUCCEEDED(hr)) hr = IDirect3DDevice9_GetRenderTargetData(device, src, full);
    if (FAILED(hr)) {
        if (full) IDirect3DSurface9_Release(full);
        note("MaskFix snapshot failed %08lx", hr);
        return;
    }
    IDirect3DSurface9_AddRef(cpu);
    *pair = (MaskPair){cpu, full, frame, GetCurrentThreadId()};
}

/* Match the centre of each destination pixel to its source texel. A mask
   represents thresholds, so linear interpolation would change their order. */
static HRESULT mask_alpha_copy(IDirect3DSurface9 *small, IDirect3DSurface9 *large) {
    D3DLOCKED_RECT a, b;
    HRESULT hr = IDirect3DSurface9_LockRect(small, &a, NULL, D3DLOCK_READONLY);
    if (FAILED(hr)) return hr;
    hr = IDirect3DSurface9_LockRect(large, &b, NULL, 0);
    if (SUCCEEDED(hr)) {
        if (a.Pitch < 1920 * 4 || b.Pitch < (int)scene * 4) hr = D3DERR_INVALIDCALL;
        else {
            UINT col[3840];
            for (UINT x = 0; x < scene; ++x)
                col[x] = 4 * (((2 * x + 1) * 1920) / (2 * scene)) + 3;
            for (UINT y = 0; y < scene_h; ++y) {
                UINT sy = ((2 * y + 1) * 1080) / (2 * scene_h);
                const BYTE *in = (const BYTE *)a.pBits + sy * a.Pitch;
                BYTE *out_row = (BYTE *)b.pBits + y * b.Pitch;
                for (UINT x = 0; x < scene; ++x) out_row[x * 4 + 3] = in[col[x]];
            }
        }
        HRESULT unlock = IDirect3DSurface9_UnlockRect(large);
        if (SUCCEEDED(hr)) hr = unlock;
    }
    HRESULT unlock = IDirect3DSurface9_UnlockRect(small);
    return FAILED(hr) ? hr : unlock;
}

static HRESULT mask_upload(MaskPair *pair, IDirect3DDevice9 *device, IDirect3DSurface9 *src,
                           const RECT *rect, IDirect3DSurface9 *dst, const POINT *point) {
    if (src && dst && !rect && !point && src == pair->legacy && pair->snapshot &&
        pair->frame_id == frame && pair->thread_id == GetCurrentThreadId()) {
        D3DSURFACE_DESC target = description(dst);
        if (scaled(target) && target.Format == D3DFMT_A8R8G8B8 && target.Pool == D3DPOOL_DEFAULT) {
            HRESULT hr = mask_alpha_copy(src, pair->snapshot);
            if (SUCCEEDED(hr))
                hr = IDirect3DDevice9_UpdateSurface(device, pair->snapshot, NULL, dst, NULL);
            note("MaskFix frame=%u area=%ux%u hr=%08lx", frame, scene, scene_h, hr);
            mask_drop(pair);
            if (SUCCEEDED(hr)) return hr;
        }
    }
    mask_drop(pair);
    return IDirect3DDevice9_UpdateSurface(device, src, rect, dst, point);
}
#endif
