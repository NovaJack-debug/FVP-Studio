/* Test-only addition to the 1.00 renderer build. In-memory RGB comparison
   against tests/pattern.py. Does not store images or sample the desktop. */
#include "card.h"
static unsigned observed;
static DWORD *before_mask;
static unsigned before_width, before_height;
static int pixel_frame(unsigned n) { return n == 2 || n == 15; }

static void pixel_count(IDirect3DDevice9 *d, IDirect3DSurface9 *s, const char *phase,
                        unsigned n, unsigned w, unsigned h) {
    D3DSURFACE_DESC desc = description(s);
    if (!w || !h || w > desc.Width || h > desc.Height ||
        desc.Width > 4096 || desc.Height > 4096 ||
        (desc.Format != D3DFMT_A8R8G8B8 && desc.Format != D3DFMT_X8R8G8B8)) {
        note("Pixels unsupported frame=%u phase=%s", n, phase);
        return;
    }
    IDirect3DSurface9 *cpu = NULL;
    HRESULT hr = IDirect3DDevice9_CreateOffscreenPlainSurface(
        d, desc.Width, desc.Height, desc.Format, D3DPOOL_SYSTEMMEM, &cpu, NULL);
    if (SUCCEEDED(hr)) hr = IDirect3DDevice9_GetRenderTargetData(d, s, cpu);
    D3DLOCKED_RECT lock;
    if (SUCCEEDED(hr)) hr = IDirect3DSurface9_LockRect(cpu, &lock, NULL, D3DLOCK_READONLY);
    if (SUCCEEDED(hr)) {
        unsigned exact = 0, stripes = 0, edges = 0, seams = 0;
        uint32_t checksum = 2166136261U;
        int layout = GetPrivateProfileIntW(L"FVP", L"TestOverlay", 0, settings) == 1 ? CARD_OVERLAY : CARD_BASE;
        int masked = GetPrivateProfileIntW(L"FVP", L"TestMask", 0, settings) != 0;
        if (n == 15 && masked) layout = CARD_MASK;
        int compare = masked && logic == 1920 && scene > logic && !strcmp(phase, "history-source");
        if (compare && n == 2 && !before_mask) {
            before_mask = malloc((size_t)w * h * sizeof(DWORD));
            before_width = w;
            before_height = h;
        }
        unsigned reference = 0;
        unsigned nonblack[4] = {0};
        for (unsigned y = 0; y < h; ++y) {
            const DWORD *p = (const DWORD *)((const BYTE *)lock.pBits + (size_t)y * lock.Pitch);
            for (unsigned x = 0; x < w; ++x) {
                DWORD color = expected_rgb(x, y, layout);
                nonblack[(x >= w/2) + 2*(y >= h/2)] += (p[x] & 0xffffffU) != 0;
                if (compare && before_mask && w == before_width && h == before_height) {
                    /* Compare the original composition against a separately generated
                       3 x 5 checker mask. No texture contents are written to disk. */
                    DWORD *saved = before_mask + y*w + x;
                    if (n == 2) *saved = p[x] & 0xffffffU;
                    if (n == 15) {
                        unsigned column = (unsigned)((x + .5) * 640.0 / w);
                        unsigned row = (unsigned)((y + .5) * 216.0 / h);
                        DWORD expected = ((column + row) & 1) ? *saved : 0;
                        reference += (p[x] & 0xffffffU) == expected;
                    }
                }
                checksum = fold_rgb(checksum, p[x]);
                DWORD diff = (p[x] & 0xffffffU) ^ color;
                stripes += !(diff & 0xffff00U);
                if (!diff) { ++exact; continue; }
                edges += !x || !y || x + 1 == w || y + 1 == h;
                seams += x % 256 == 0 || x % 256 == 255 || y % 256 == 0 || y % 256 == 255;
            }
        }
        hr = IDirect3DSurface9_UnlockRect(cpu);
        if (compare && n == 15) {
            note("MaskReference exact=%u total=%u", reference, w * h);
            free(before_mask);
            before_mask = NULL;
        }
        note("Pixels frame=%u phase=%s surface=%ux%u area=%ux%u format=%d exact=%u stripes=%u edges=%u seams=%u rgb32=%08x q0=%u q1=%u q2=%u q3=%u",
             n, phase, desc.Width, desc.Height, w, h, (int)desc.Format, exact, stripes, edges, seams,
             (unsigned)checksum, nonblack[0], nonblack[1], nonblack[2], nonblack[3]);
    }
    if (cpu) IDirect3DSurface9_Release(cpu);
    if (FAILED(hr)) note("Pixels error frame=%u phase=%s hr=%08lx", n, phase, hr);
    if (out) fflush(out);
}
static void pixel_transfer(const char *op, IDirect3DSurface9 *src, IDirect3DSurface9 *dst, HRESULT hr) {
    D3DSURFACE_DESC a = description(src), b = description(dst);
    if (a.Width >= 1024 && a.Height >= 1024)
        note("Transfer op=%s frame=%u src=%ux%u dst=%ux%u hr=%08lx",
             op, frame, a.Width, a.Height, b.Width, b.Height, hr);
}

static void pixel_before(IDirect3DDevice9 *d) {
    if (!pixel_frame(frame)) return;
    IDirect3DSurface9 *back = NULL;
    if (SUCCEEDED(IDirect3DDevice9_GetBackBuffer(d, 0, 0, D3DBACKBUFFER_TYPE_MONO, &back))) {
        D3DSURFACE_DESC desc = description(back);
        pixel_count(d, back, "back", frame, desc.Width, desc.Height);
        IDirect3DSurface9_Release(back);
    }
}
static void pixel_after(HRESULT hr) {
    /* Studio's present() increments the frame number before calling D3D9. */
    if (pixel_frame(frame - 1)) {
        note("Presented frame=%u hr=%08lx", frame - 1, hr);
        if (out) fflush(out);
    }
}
static void pixel_history(IDirect3DDevice9 *d, IDirect3DSurface9 *src, const RECT *a, const RECT *b) {
    /* Source of the null-rectangle history copy after Present. */
    if (a || b || !pixel_frame(frame - 1) || observed == frame) return;
    observed = frame;
    pixel_count(d, src, "history-source", frame - 1, scene, scene_h);
}
