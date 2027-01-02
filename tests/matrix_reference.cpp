// Optional Windows reference for the five D3DX9_31 transforms imported by FVP.
// All requests and replies are fixed-size little-endian scalars. The calling
// process supplies numbers only, never pointers or module names.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d9.h>
#include <cstdio>
#include <cstring>
#include <cstdint>
#include <float.h>
#include <io.h>
#include <fcntl.h>
#include "../engine/transform.hpp"

namespace {
struct Device {
    HMODULE dll = LoadLibraryExW(L"d3dx9_31.dll",nullptr,LOAD_LIBRARY_SEARCH_SYSTEM32);
    HWND window = nullptr;
    IDirect3D9* api = nullptr;
    IDirect3DDevice9* device = nullptr;
    ~Device() {
        if (device) device->Release();
        if (api) api->Release();
        if (window) DestroyWindow(window);
        if (dll) FreeLibrary(dll);
    }
    bool initialize() {
        window = CreateWindowExW(0,L"STATIC",L"Matrix test",WS_POPUP,0,0,64,64,
                                 nullptr,nullptr,GetModuleHandleW(nullptr),nullptr);
        api = Direct3DCreate9(D3D_SDK_VERSION);
        D3DPRESENT_PARAMETERS pp{};
        pp.Windowed=TRUE;
        pp.hDeviceWindow=window;
        pp.BackBufferWidth=pp.BackBufferHeight=64;
        pp.SwapEffect=D3DSWAPEFFECT_DISCARD;
        pp.BackBufferFormat=D3DFMT_X8R8G8B8;
        pp.PresentationInterval=D3DPRESENT_INTERVAL_IMMEDIATE;
        return api && window && SUCCEEDED(api->CreateDevice(
            0,D3DDEVTYPE_HAL,window,D3DCREATE_MULTITHREADED|D3DCREATE_SOFTWARE_VERTEXPROCESSING,&pp,&device));
    }
    template<class T> T routine(const char* name) const {
        auto fn=GetProcAddress(dll,name);
        static_assert(sizeof(fn)==sizeof(T));
        T result;
        std::memcpy(&result,&fn,sizeof(T));
        return result;
    }
};
bool read(void* p,std::size_t bytes) { return std::fread(p,1,bytes,stdin)==bytes; }
bool send(const void* p,std::size_t bytes) {
    return std::fwrite(p,1,bytes,stdout)==bytes && std::fflush(stdout)==0;
}
using Rotation = float* (WINAPI*)(float*,float);
using Triple = float* (WINAPI*)(float*,float,float,float);
using Product = float* (WINAPI*)(float*,const float*,const float*);
} // namespace

int main(int argc,char** argv) {
    if (_setmode(_fileno(stdin),_O_BINARY)<0 || _setmode(_fileno(stdout),_O_BINARY)<0) return 1;
    if (argc==2 && !std::strcmp(argv[1],"--portable")) {
        for (int i=-32768; i<=32767; ++i) {
            const fvp::render::Rotation r(i);
            const float row[3]={r.angle,r.cosine,r.sine};
            if (std::fwrite(row,1,sizeof row,stdout)!=sizeof row) return 14;
        }
        return std::fflush(stdout)!=0;
    }
    if (argc==2 && !std::strcmp(argv[1],"--points")) {
        float row[18];
        for (;;) {
            const auto bytes=std::fread(row,1,sizeof row,stdin);
            if (!bytes) return std::ferror(stdin)?15:(std::fflush(stdout)!=0);
            if (bytes!=sizeof row) return 16;
            using fvp::render::Affine;
            const float p[]={Affine::axis(row[0],row[1],row[2],row[6],row[14]),
                             Affine::axis(row[0],row[1],row[3],row[7],row[15])};
            if (std::fwrite(p,1,sizeof p,stdout)!=sizeof p) return 17;
        }
    }
    Device host;
    if (!host.dll) return 2;
    if (argc>1 && (argc!=2 || std::strcmp(argv[1],"--device") || !host.initialize())) return 3;
    const auto rotate=host.routine<Rotation>("D3DXMatrixRotationZ");
    const auto scale=host.routine<Triple>("D3DXMatrixScaling");
    const auto translate=host.routine<Triple>("D3DXMatrixTranslation");
    const auto multiply=host.routine<Product>("D3DXMatrixMultiply");
    const auto transform=host.routine<Product>("D3DXVec2Transform");
    if (!rotate || !scale || !translate || !multiply || !transform) return 4;
    for (;;) {
        const int op=std::getchar();
        if (op==EOF) return std::ferror(stdin)?5:0;
        alignas(16) float m[16]{},rhs[16]{},v[4]{};
        if (op=='P') {
            unsigned control=0;
            if (_controlfp_s(&control,0,0)!=0) return 6;
            const std::uint32_t value[2]={8*sizeof(void*),control};
            if (!send(value,sizeof value)) return 7;
            continue;
        }
        if (op=='R') {
            if (!read(v,4) || rotate(m,v[0])!=m) return 8;
        } else if (op=='S' || op=='T') {
            if (!read(v,12) || (op=='S'?scale:translate)(m,v[0],v[1],v[2])!=m) return 9;
        } else if (op=='M') {
            if (!read(m,64) || !read(rhs,64) || multiply(m,m,rhs)!=m) return 10;
        } else if (op=='V') {
            if (!read(rhs,8) || !read(m,64) || transform(v,rhs,m)!=v || !send(v,sizeof v)) return 11;
            continue;
        } else return 12;
        if (!send(m,sizeof m)) return 13;
    }
}
