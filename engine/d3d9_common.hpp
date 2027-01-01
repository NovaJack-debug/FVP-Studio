#pragma once
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d9.h>
#include "renderer.hpp"
#include <iomanip>
#include <iostream>
#include <stdexcept>

namespace fvp::render::d3d {
template<class T>
struct Com {
    T* p = nullptr;
    Com() = default;
    Com(const Com&) = delete;
    Com& operator=(const Com&) = delete;
    T* operator->() const { return p; }
    void reset() {
        if (p) p->Release();
        p = nullptr;
    }
    ~Com() { reset(); }
};
inline void ok(HRESULT hr, const char* op) {
    if (FAILED(hr)) {
        std::cerr << op << " returned 0x" << std::hex << U32(hr) << std::dec << '\n';
        throw std::runtime_error("D3D9 call failed");
    }
}
struct TextureFactory {
    using Fn = HRESULT(WINAPI*)(IDirect3DDevice9*, UINT, UINT, UINT, DWORD, D3DFORMAT,
                               D3DPOOL, IDirect3DTexture9**);
    HMODULE library = LoadLibraryExW(L"d3dx9_31.dll", nullptr, LOAD_LIBRARY_SEARCH_SYSTEM32);
    Fn d3dx = library ? reinterpret_cast<Fn>(GetProcAddress(library, "D3DXCreateTexture")) : nullptr;
    ~TextureFactory() { if (library) FreeLibrary(library); }
    void create(IDirect3DDevice9* dev, UINT w, UINT h, DWORD usage, D3DPOOL pool,
                IDirect3DTexture9** out) const {
        const auto fmt = D3DFMT_A8R8G8B8;
        if (d3dx) ok(d3dx(dev, w, h, 1, usage, fmt, pool, out), "D3DXCreateTexture");
        else ok(dev->CreateTexture(w, h, 1, usage, fmt, pool, out, nullptr), "CreateTexture");
        D3DSURFACE_DESC d{};
        ok((*out)->GetLevelDesc(0, &d), "GetLevelDesc");
        check(d.Width == w && d.Height == h && d.Format == fmt && d.Pool == pool &&
              d.Usage == usage, "driver altered a texture request");
    }
};

struct Texture {
    Com<IDirect3DTexture9> tex;
    Com<IDirect3DSurface9> surf;
    void reset() { surf.reset(); tex.reset(); }
};

// The trace producer already applied overlay, camera and scaling transforms.
inline void pipeline(IDirect3DDevice9* dev, const Command& c, bool insideScene) {
    const auto& a = c.args;
    switch (c.op) {
        case Op::View: {
            D3DVIEWPORT9 v{0, 0, a[0], a[1], 0.f, 1.f}, actual{};
            ok(dev->SetViewport(&v), "SetViewport");
            ok(dev->GetViewport(&actual), "GetViewport");
            check(actual.Width == v.Width && actual.Height == v.Height && !actual.X && !actual.Y,
                  "driver altered a viewport");
            break;
        }
        case Op::Clear: ok(dev->Clear(0, nullptr, D3DCLEAR_TARGET, a[0], 1, 0), "Clear"); break;
        case Op::Render:
            ok(dev->SetRenderState(D3DRENDERSTATETYPE(a[0]), a[1]), "SetRenderState"); break;
        case Op::Sampler:
            ok(dev->SetSamplerState(a[0], D3DSAMPLERSTATETYPE(a[1]), a[2]), "SetSamplerState"); break;
        case Op::Stage:
            ok(dev->SetTextureStageState(a[0], D3DTEXTURESTAGESTATETYPE(a[1]), a[2]),
               "SetTextureStageState"); break;
        case Op::Fvf: ok(dev->SetFVF(a[0]), "SetFVF"); break;
        case Op::Draw: {
            // SaveCreate runs its preview passes before the scene's BeginScene.
            // On a fresh device this HAL rejects the first unpaired draw. Keep
            // the extra pairs in the host only, outside the reference trace.
            if (!insideScene) ok(dev->BeginScene(), "BeginScene preview");
            const auto result = dev->DrawPrimitiveUP(D3DPT_TRIANGLESTRIP, 2,
                                                     c.vertices.data(), sizeof(Vertex));
            if (!insideScene) ok(dev->EndScene(), "EndScene preview");
            ok(result, "DrawPrimitiveUP");
            break;
        }
        case Op::Solid: {
            struct Flat { float x, y, z, rhw; U32 diffuse; };
            static_assert(sizeof(Flat) == 20);
            Flat flat[4]{};
            for (unsigned i = 0; i < 4; ++i) {
                const auto& v = c.vertices[i];
                flat[i] = {v.x, v.y, v.z, v.rhw, v.diffuse};
            }
            ok(dev->DrawPrimitiveUP(D3DPT_TRIANGLESTRIP, 2, flat, sizeof(Flat)), "solid quad");
            break;
        }
        default: throw std::runtime_error("unexpected D3D9 state or geometry command");
    }
}
} // namespace fvp::render::d3d
