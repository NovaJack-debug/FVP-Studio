// Replay only built-in synthetic cases on a hidden, windowed Direct3D 9 HAL.
// No changes to the screen mode, no game process and no external input files.
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <d3d9.h>
#include "renderer.hpp"
#include "vm.hpp"
#include "window_pump.hpp"
#include "text_layer.hpp"
#include "../tests/font_stage.hpp"
#include "hd_scene.hpp"
#include "../tests/card.h"
#include "../tests/mask_pattern.hpp"
#include "../tests/graph_pattern.hpp"
#include "../tests/save_stage.hpp"
#include "../tests/window_stage.hpp"
#include <iomanip>
#include <iostream>
#include <stdexcept>
#include <string>
#include <utility>

namespace {
using namespace fvp::render;
using fvp::Size;
using fvp::check;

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
void ok(HRESULT hr, const char* op) {
    if (FAILED(hr)) {
        std::cerr << op << " returned 0x" << std::hex << U32(hr) << std::dec << '\n';
        throw std::runtime_error("D3D9 call failed");
    }
}
struct Window {
    using Step = fvp::WindowPump::Step;
    HWND w = nullptr, parent = nullptr;
    MSG pending{};
    Step received{};
    bool delivered = false;

    static LRESULT CALLBACK receive(HWND h, UINT id, WPARAM wp, LPARAM lp) {
        auto* pair = reinterpret_cast<Window*>(GetWindowLongPtrW(h, GWLP_USERDATA));
        if (pair && pair->pending.hwnd == h && pair->pending.message == id) {
            auto& s = pair->received;
            s.kind = h == pair->parent ? Step::Parent : Step::Child;
            s.msg = id;
            s.w = U32(wp);
            s.l = U32(lp);
            pair->delivered = true;
            pair->pending = {};
            return 0;
        }
        return DefWindowProcW(h, id, wp, lp);
    }
    explicit Window(Size s, bool pair = false) {
        constexpr auto hidden = WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE;
        const auto instance = GetModuleHandleW(nullptr);
        const wchar_t* type = L"STATIC";
        if (pair) {
            WNDCLASSW wc{};
            wc.lpfnWndProc = receive;
            wc.hInstance = instance;
            wc.lpszClassName = type = L"FvpWindowProbe";
            check(RegisterClassW(&wc), "register hidden pair");
            parent = CreateWindowExW(hidden, type, L"FVP parent", WS_POPUP, 0, 0,
                                     s.width, s.height, nullptr, nullptr, instance, nullptr);
            check(parent, "hidden parent");
            SetWindowLongPtrW(parent, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(this));
        }
        w = CreateWindowExW(hidden, type, L"FVP D3D9 probe", pair ? WS_CHILD : WS_POPUP,
                            0, 0, s.width, s.height, parent, nullptr, instance, nullptr);
        check(w != nullptr, "hidden window creation failed");
        if (pair) SetWindowLongPtrW(w, GWLP_USERDATA, reinterpret_cast<LONG_PTR>(this));
    }
    // The filtered queue belongs to the two hidden windows in this thread.
    // Consume the requested notification here, without a system mode change.
    Step route(bool top, UINT id, WPARAM value = 0) {
        const auto hwnd = top ? parent : w;
        check(parent && !IsWindowVisible(parent) && !IsWindowVisible(w), "expected hidden pair");
        delivered = false;
        check(PostMessageW(hwnd, id, value, 0), "post to test window");
        MSG msg{};
        check(PeekMessageW(&msg, hwnd, id, id, PM_REMOVE) && msg.hwnd == hwnd &&
              msg.message == id && msg.wParam == value && !msg.lParam, "read test message");
        pending = msg;
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
        check(delivered && received.msg == id && received.w == value && !received.l,
              "window did not receive test message");
        return received;
    }
    ~Window() {
        DestroyWindow(w);
        if (parent) {
            DestroyWindow(parent);
            UnregisterClassW(L"FvpWindowProbe", GetModuleHandleW(nullptr));
        }
    }
};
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

Plan moviePlan(const Request& req) {
    fvp::Display display;
    const auto arg = [](int n) { return fvp::Value::integer(n); };
    const fvp::Value sprite[] = {arg(14), arg(-2), arg(0), arg(0)};
    const fvp::Value link[] = {arg(14), arg(0)};
    display.setPrimitive(fvp::Api::PrimSetSprt, sprite);
    display.group(fvp::Api::PrimGroupIn, link);
    return Builder(req).layers(display, {});
}

Plan overlayPlan(const Request& req) {
    // Inputs of tests/pattern.py --overlay. The emulator independently
    // executes the equivalent script through the engine's syscall handlers.
    using fvp::Api;
    fvp::Display display;
    auto call = [&](Api op, std::initializer_list<int> values) {
        std::array<fvp::Value, 6> args{};
        unsigned i = 0;
        for (auto v : values) args.at(i++) = fvp::Value::integer(v);
        if (op == Api::PrimGroupIn) display.group(op, args.data());
        else if (op == Api::ColorSet) display.colorSet(args.data());
        else display.setPrimitive(op, args.data());
    };
    call(Api::PrimSetSprt, {21, 21, 0, 0});
    call(Api::PrimGroupIn, {21, 0});
    call(Api::PrimSetSprt, {22, 22, 101, 99});
    call(Api::PrimGroupIn, {22, 20});
    call(Api::ColorSet, {35, 26, 148, 207, 255});
    call(Api::PrimSetTile, {23, 35, 390, 210, 330, 130});
    call(Api::PrimGroupIn, {23, 20});
    call(Api::PrimGroupIn, {20, 0});
    call(Api::PrimSetXY, {20, 2876, 1644});
    return Builder(req).layers(display, {{21, req.canvas}, {22, {513, 257}}});
}
// Reproduce the final pass for an HD script composed at the output resolution.
// The preceding native-size tiles are identical after Studio's XY adjustment
// (checked for all 540 vertices of the UHD image in test_model.py). The HD
// engine still selects a quad at the end because its logical canvas is smaller.
Plan composedPlan(const Request& req, bool align) {
    Plan result = build(req);
    Request old;
    old.canvas = {1920, 1080};
    old.monitor = req.monitor;
    const Plan legacy = build(old);
    check(result.scene == legacy.scene && result.history == legacy.history &&
          equal(result.output, legacy.output) && equal(req.canvas, result.output), "wrong final pass");
    auto pass = [](const Command& c) { return c.op == Op::Target && !c.args[0]; };
    const auto a = std::find_if(result.calls.begin(), result.calls.end(), pass);
    const auto b = std::find_if(legacy.calls.begin(), legacy.calls.end(), pass);
    check(a != result.calls.end() && b != legacy.calls.end(), "missing final pass");
    result.calls.erase(a, result.calls.end());
    unsigned draws = 0;
    for (auto it = b; it != legacy.calls.end(); ++it) {
        auto& c = result.calls.emplace_back(*it);
        if (c.op != Op::Draw) continue;
        ++draws;
        for (auto& v : c.vertices) {
            const float factor = float(req.canvas.width) / 1920.f * .5f;
            v.u *= factor;
            v.v *= factor;
        }
        if (align) {
            auto& q = c.vertices;
            Quad fixed{};
            check(fvp_align_quad(q.data(), req.canvas.width, req.canvas.height, fixed.data()),
                  "unrecognised presentation quad");
            check(!fvp_align_quad(fixed.data(), req.canvas.width, req.canvas.height, q.data()),
                  "already corrected quad was changed");
            q = fixed;
        }
    }
    check(draws == 1, "presentation should use one quad");
    return result;
}
// The input is a built-in HCB program. No external bitmap or font data
// is embedded in the probe. D3D9 blends straight ARGB over opaque black.
struct TextImage {
    const fvp::glyph::LayerView* view = nullptr;
    int x = 0, y = 0, scale = 1;
    bool sharp = false, samplePatch = false;
    static U32 overBlack(U32 pixel) {
        const unsigned alpha = pixel >> 24;
        U32 rgb = 0;
        for (int s = 0; s < 24; s += 8)
            rgb |= ((((pixel >> s)&255)*alpha+127)/255) << s;
        return rgb;
    }
    U32 pixel(int i, int j, int factor, bool high) const {
        const int u = i-x*factor, v = j-y*factor;
        if (u < 0 || v < 0 || u >= view->width*factor || v >= view->height*factor) return 0;
        return overBlack(view->sample(u*2/factor, v*2/factor, high));
    }
};

struct Counts {
    U32 nearestDiff = 0, sharpExact = 0, maxError = 0, errorExpected = 0, errorActual = 0;
    int errorX = 0, errorY = 0;
    // Export RGB only from generated test shapes or the synthetic transition card.
    static constexpr int patchX = 3394, patchY = 2002, patchW = 48, patchH = 20;
    std::array<U32,patchW*patchH> patch{};
    void writePatch() const {
        std::cout << ",\"patch\":\"" << std::hex << std::setfill('0');
        for (auto pixel : patch) std::cout << std::setw(6) << pixel;
        std::cout << std::dec << std::setfill(' ') << '"';
    }
    U32 exact = 0, stripes = 0, seamErrors = 0, edgeErrors = 0;
    U32 checksum = 2166136261u;
    static U32 slotPixel(int frame, int x, int y) {
        // Independent integer coordinates from the saved 100/500 ms movement.
        constexpr int left[] = {0, 3100, 3200, 31, 3260, 3300, 3400, 3600, 3600};
        constexpr int top[] = {0, 1800, 1850, 18, 1880, 1900, 1950, 2050, 2050};
        if (x == 3839 && frame != 3) return 0x37c4d2;
        if (x < left[frame] || x >= left[frame]+150 || y < top[frame] || y >= top[frame]+90)
            return 0;
        return frame == 3 ? 0xf03c32 : 0x37c4d2;
    }
    static U32 windowPixel(int scriptCounter, int x, int y) {
        if (x == 3839) return 0x37c4d2;
        return x >= scriptCounter && x < scriptCounter+468 && y >= 7 && y < 182 ? 0x78d237 : 0;
    }
    // Independently calculate the color behind the black load primitive.
    static U32 darken(U32 rgb, unsigned alpha) {
        if (!rgb || !alpha) return rgb;
        U32 result = 0;
        for (unsigned i = 0; i < 24; i += 8)
            result |= ((((rgb >> i) & 255) * (255-alpha) + 127) / 255) << i;
        return result;
    }
    void measure(IDirect3DSurface9* readback, Size area, int layout, int frame = 0, unsigned alpha = 0,
                 int scriptCounter = 0, const TextImage* text = nullptr,
                 const MaskPattern* transition = nullptr, const GraphPattern* graph = nullptr) {
        D3DLOCKED_RECT lock{};
        ok(readback->LockRect(&lock, nullptr, D3DLOCK_READONLY), "LockRect(readback)");
        for (int y = 0; y < area.height; ++y) {
            const auto* line = reinterpret_cast<const U32*>(
                static_cast<const BYTE*>(lock.pBits) + y * lock.Pitch);
            const int left = graph ? 3776 : patchX, top = graph ? 2126 : patchY;
            if ((graph || transition || (text && text->samplePatch)) && area.width == 3840 &&
                y >= top && y < top+patchH)
                for (int i = 0; i < patchW; ++i)
                    patch[(y-top)*patchW+i] = line[left+i] & 0xffffffu;
            for (int x = 0; x < area.width; ++x) {
                const auto diff = line[x] ^ (graph ? graph->pixel(x,y) : transition ? transition->pixel(x,y) :
                    text ? text->pixel(x,y,text->scale,text->sharp) :
                    scriptCounter ? windowPixel(scriptCounter, x, y) :
                    frame ? darken(slotPixel(frame, x, y), alpha) : expected_rgb(x, y, layout));
                if (graph && x >= 3278 && y >= 1872 &&
                    (line[x] & 0xFFFFFF) != graph->pixel(x,y,Opacity::Nearest)) ++nearestDiff;
                if (text && area.width == 3840 && (line[x] & 0xFFFFFF) == text->pixel(x,y,2,true)) ++sharpExact;
                checksum = fold_rgb(checksum, line[x]);
                if (!(diff & 0xffff00)) ++stripes;
                if (!(diff & 0xffffff)) {
                    ++exact;
                    continue;
                }
                if (graph) {
                    const auto rgb = line[x]^diff;
                    for (int s = 0; s < 24; s += 8) {
                        const auto error = unsigned(std::abs(int((rgb>>s)&255) - int((line[x]>>s)&255)));
                        if (error > maxError) {
                            maxError = error;
                            errorExpected = rgb;
                            errorActual = line[x] & 0xffffff;
                            errorX = x;
                            errorY = y;
                        }
                    }
                }
                if (x % 256 == 255 || x % 256 == 0 || y % 256 == 255 || y % 256 == 0) ++seamErrors;
                if (!x || !y || x + 1 == area.width || y + 1 == area.height) ++edgeErrors;
            }
        }
        ok(readback->UnlockRect(), "UnlockRect(readback)");
    }
};
struct Texture {
    Com<IDirect3DTexture9> tex;
    Com<IDirect3DSurface9> surf;
    void reset() { surf.reset(); tex.reset(); }
};
struct Probe {
    const Request& req;
    const bool overlay;
    Plan plan;
    Window window;
    const TextureFactory& factory;
    IDirect3D9* d3d;
    Com<IDirect3DDevice9> dev;
    std::array<Texture, 272> items{};
    std::array<bool, 272> devicePool{};
    unsigned resets = 0;
    std::vector<std::array<U32, 6>> switches;
    Com<IDirect3DSurface9> back;
    D3DSURFACE_DESC bb{}, rt{};
    D3DSURFACE_DESC movie{};
    Counts image{}, screen{};
    TextImage text{};
    unsigned quads = 0, reads = 0, presents = 0, views = 0;
    bool masked = false;
    unsigned maskReads = 0, maskCursor = 0, maskPixels = 0;
    const MaskPattern* maskTest = nullptr;
    const GraphPattern* graphTest = nullptr;
    bool alphaTest = false;
    std::vector<BYTE> alphaValues;
    const fvp::Image* maskCard = nullptr;
    int slotFrame = 0, scriptCounter = 0;
    unsigned slotAlpha = 0;

    Probe(const Request& r, const TextureFactory& f, IDirect3D9* d, bool layers, int legacy = 0,
          bool pair = false)
        : req(r), overlay(layers), plan(legacy ? composedPlan(req, legacy == 2) :
                                      overlay ? overlayPlan(req) : r.movie.generation ?
                                      moviePlan(req) : build(req)),
          window(plan.output, pair), factory(f), d3d(d) {}

    void device(bool reset) {
        D3DPRESENT_PARAMETERS pp{};
        pp.Windowed = TRUE;
        pp.hDeviceWindow = window.w;
        pp.BackBufferCount = 1;
        pp.BackBufferFormat = D3DFMT_UNKNOWN;
        pp.SwapEffect = D3DSWAPEFFECT_COPY;
        pp.AutoDepthStencilFormat = D3DFMT_D16;
        if (!reset) {
            ok(d3d->CreateDevice(0, D3DDEVTYPE_HAL, window.w,
                                 D3DCREATE_MULTITHREADED | D3DCREATE_SOFTWARE_VERTEXPROCESSING,
                                 &pp, &dev.p), "CreateDevice");
        } else {
            back.reset();
            for (std::size_t i = 1; i < items.size(); ++i) {
                if (!devicePool[i]) continue;
                items[i].reset();
                devicePool[i] = false;
            }
            pp.BackBufferWidth = plan.output.width;
            pp.BackBufferHeight = plan.output.height;
            ok(dev->Reset(&pp), "Reset");
            ++resets;
        }
        ok(dev->GetBackBuffer(0, 0, D3DBACKBUFFER_TYPE_MONO, &back.p), "GetBackBuffer");
        ok(back->GetDesc(&bb), "back buffer GetDesc");
        check(bb.Width == UINT(plan.output.width) && bb.Height == UINT(plan.output.height),
              "unexpected back buffer size");
        check(bb.Format == D3DFMT_X8R8G8B8 || bb.Format == D3DFMT_A8R8G8B8,
              "expected an 8-bit RGB back buffer");
    }
    IDirect3DSurface9* surface(U32 id) const { return id ? items.at(id).surf.p : back.p; }

    void allocate(const Command& c) {
        auto [id, w, h, use, pool] = c.args;
        auto& t = items.at(id);
        devicePool.at(id) = pool == D3DPOOL_DEFAULT;
        factory.create(dev.p, w, h, use, D3DPOOL(pool), &t.tex.p);
        ok(t.tex->GetSurfaceLevel(0, &t.surf.p), "GetSurfaceLevel");
        if (id == plan.scene) ok(t.surf->GetDesc(&rt), "scene GetDesc");
        if (pool != D3DPOOL_MANAGED || text.view || graphTest || alphaTest) return;
        const U32 bgTiles = ((req.image.size.width + w - 1) / w) * ((req.image.size.height + h - 1) / h);
        const bool front = overlay && id >= plan.firstImage + bgTiles;
        const Size size = front ? Size{513, 257} : req.image.size;
        const U32 cols = (size.width + w - 1) / w, k = id - plan.firstImage - (front ? bgTiles : 0);
        D3DLOCKED_RECT lock{};
        ok(t.tex->LockRect(0, &lock, nullptr, 0), "LockRect(pattern)");
        for (U32 y = 0; y < h; ++y) {
            auto* line = reinterpret_cast<U32*>(static_cast<BYTE*>(lock.pBits) + y * lock.Pitch);
            for (U32 x = 0; x < w; ++x) {
                const U32 px = k % cols * w + x, py = k / cols * h + y;
                line[x] = px < UINT(size.width) && py < UINT(size.height)
                        ? (maskCard ? maskCard->pixels.at(std::size_t(py)*size.width+px) :
                           front ? card_overlay(px, py) : 0xff000000u | card_rgb(px, py)) : 0;
            }
        }
        ok(t.tex->UnlockRect(0), "UnlockRect(pattern)");
    }

    void movieCard(const Command& c) {
        auto [id, w, h, fmt, pool] = c.args;
        auto& t = items.at(id);
        const auto& source = req.movie;
        const auto width = UINT(source.size.width), height = UINT(source.size.height);
        check(fmt == D3DFMT_X8R8G8B8 && pool == D3DPOOL_MANAGED && width <= w && height <= h,
              "movie texture descriptor");
        ok(dev->CreateTexture(w, h, 1, 0, D3DFORMAT(fmt), D3DPOOL(pool), &t.tex.p, nullptr),
           "CreateTexture(movie)");
        ok(t.tex->GetLevelDesc(0, &movie), "movie description");
        check(movie.Width == w && movie.Height == h && movie.Format == fmt && movie.Pool == pool,
              "movie texture changed");
        const UINT stride = source.sourcePitch();
        std::vector<BYTE> data(stride*height);
        for (UINT y = 0; y < height; ++y) {
            auto* row = data.data() + y*stride;
            for (UINT x = 0; x < width; ++x) {
                const U32 color = card_rgb(x, height-1-y);
                for (unsigned k = 0; k < 3; ++k) row[x*3+k] = BYTE(color >> (k*8));
            }
        }
        D3DLOCKED_RECT lock{};
        RECT active{0, 0, LONG(width), LONG(height)};
        ok(t.tex->LockRect(0, &lock, &active, 0), "LockRect(movie)");
        check(lock.Pitch > 0, "movie pitch");
        source.copy(data.data(), data.size(), static_cast<BYTE*>(lock.pBits),
                    std::size_t(lock.Pitch)*height, unsigned(lock.Pitch));
        ok(t.tex->UnlockRect(0), "UnlockRect(movie)");
    }
    void alphaSurface(IDirect3DSurface9* surface, std::vector<BYTE>& pixels) {
        D3DLOCKED_RECT lock{};
        ok(surface->LockRect(&lock, nullptr, D3DLOCK_READONLY), "alpha inspection");
        bool valid = true;
        for (int y = 0; y < req.canvas.height; ++y) {
            const auto* row = reinterpret_cast<const U32*>(static_cast<const BYTE*>(lock.pBits)+y*lock.Pitch);
            for (int x = 0; x < req.canvas.width; ++x) {
                const auto c = row[x]&0xffffff;
                if (x < 256 && y < 256) {
                    valid &= c == (c&255)*0x010101;
                    pixels.push_back(BYTE(c));
                } else valid &= !c;
            }
        }
        ok(surface->UnlockRect(), "alpha inspection unlock");
        check(valid && pixels.size() == 65536, "expected a 256-square neutral ramp");
    }

    void alphaSequence() {
        const fvp::Program program({std::begin(graph_alpha_hcb), std::end(graph_alpha_hcb)});
        auto vm = std::make_unique<fvp::Vm>(program);
        auto& host = vm->host;
        auto& d = host.display;
        d.presentation.select(req.canvas, {req.monitor});
        d.graphCapture = fvp::GraphCapture::Pixels;
        std::vector<BYTE> data(32);
        std::copy_n("NVSG",4,data.begin());
        data[4] = data[6] = data[9] = data[10] = 1;
        for (unsigned x = 0; x < 256; ++x)
            data.insert(data.end(), {BYTE(255), BYTE(255), BYTE(255), BYTE(x)});
        host.resources.direct.try_emplace("art/ramp",std::move(data));
        fvp::Sample sample;
        sample.client = req.canvas;
        sample.ticks = 1;
        sample.pointerOver = true;
        unsigned remaining = 12000;
        vm->runFrame(sample, [](const fvp::Vm&, fvp::Address){}, remaining, true);
        alphaTest = true;
        plan = Builder(req).layers(d, {{3, {256,1}, {}, {}, 0, host.graphRevisions[3]}});
        check(plan.graphUpdates.size() == 1, "expected one ramp upload");
        for (std::size_t i = 0; i < plan.calls.size(); ++i) {
            if (i == plan.graphUpdates.front().before) textureUpdate(plan.graphUpdates.front());
            execute(plan.calls[i]);
        }
        vm->finishFrame();
        check(presents == 1 && quads == 255 && alphaValues.size() == 65536,
              "incomplete opacity sweep");
        std::cout << "{\"case\":\"alpha\",\"draws\":" << quads << ",\"values\":\""
                  << std::hex << std::setfill('0');
        for (auto value : alphaValues) std::cout << std::setw(2) << unsigned(value);
        std::cout << std::dec << "\"}" << std::endl;
    }

    void inspect() {
        // After EndScene and before Present. Never sample the composited desktop.
        ok(dev->GetRenderTargetData(surface(plan.scene), surface(1)), "read scene");
        if (alphaTest) alphaSurface(surface(1),alphaValues);
        const int layout = masked ? CARD_MASK : overlay ? CARD_OVERLAY : CARD_BASE;
        image.measure(surface(1), req.canvas, layout, slotFrame, slotAlpha, scriptCounter,
                      text.view ? &text : nullptr, maskTest, graphTest);
        Com<IDirect3DSurface9> cpu;
        ok(dev->CreateOffscreenPlainSurface(bb.Width, bb.Height, bb.Format, D3DPOOL_SYSTEMMEM,
                                            &cpu.p, nullptr), "create readback");
        ok(dev->GetRenderTargetData(back.p, cpu.p), "read back buffer");
        if (alphaTest) {
            std::vector<BYTE> output;
            alphaSurface(cpu.p,output);
            check(output == alphaValues, "ramp changed at presentation");
            return;
        }
        auto reference = text;
        if (reference.view && reference.scale == 1) {
            reference.scale = 2;
            reference.sharp = true;  // compare a 1080p upscale with the 4K reference
        }
        screen.measure(cpu.p, plan.output, layout, slotFrame, slotAlpha, scriptCounter,
                       text.view ? &reference : nullptr, maskTest, graphTest);
    }
    void applyMask(const Command& c) {
        const U32 cpu = c.args[0], w = c.args[1], h = c.args[2];
        D3DLOCKED_RECT lock{};
        check(w == UINT(req.canvas.width) && w <= rt.Width, "mask width");
        check(h == UINT(req.canvas.height) && h < rt.Height, "mask height");
        ok(surface(cpu)->LockRect(&lock, nullptr, 0x8000), "mask lock");
        if (maskTest) {
            const auto& src = *plan.masks.at(maskCursor++);
            const bool scaled = src.size.width != int(w);
            check(lock.Pitch >= int(w*4) && c.args[3] == (scaled ? unsigned(src.size.width) : 0u) &&
                  c.args[4] == (scaled ? unsigned(src.size.height) : 0u), "mask dimensions");
            auto* bytes = static_cast<BYTE*>(lock.pBits);
            const auto n = std::size_t(lock.Pitch)*rt.Height;
            std::vector<BYTE> old(w*h*4);
            for (U32 y = 0; y < h; ++y)
                std::copy_n(bytes + y*lock.Pitch, w*4, old.data()+y*w*4);
            src.apply(bytes, n, unsigned(lock.Pitch), {int(w),int(h)});
            bool valid = true;
            const int scale = int(3840/w);
            for (U32 y = 0; y < h; ++y) {
                for (U32 x = 0; x < w; ++x) {
                    const auto i = y*lock.Pitch+4*x;
                    const auto j = (y*w+x)*4;
                    valid &= bytes[i] == old[j] && bytes[i+1] == old[j+1] && bytes[i+2] == old[j+2] &&
                             bytes[i+3] == maskTest->threshold(int(x)*scale, int(y)*scale);
                    ++maskPixels;
                }
            }
            ok(surface(cpu)->UnlockRect(), "mask unlock");
            check(valid, "mask capture changed color or threshold");
            return;
        }
        for (U32 y = 0; y < h; ++y) {
            auto* row = static_cast<BYTE*>(lock.pBits) + y * lock.Pitch;
            for (U32 x = 0; x < w; ++x)
                row[4*x+3] = BYTE(mask_alpha(x, y));
        }
        ok(surface(cpu)->UnlockRect(), "mask unlock");
    }
    void execute(const Command& c) {
        const auto& a = c.args;
        switch (c.op) {
        case Op::Device: device(false); break;
        case Op::Reset:
            check(a[3] == 1, "offline test requires a windowed swap chain");
            device(true);
            break;
        case Op::Window:
            check(SetWindowPos(window.w, nullptr, 0, 0, int(a[2]), int(a[3]),
                               SWP_NOMOVE | SWP_NOACTIVATE | SWP_NOZORDER) != 0, "resize probe");
            break;
        case Op::Alloc: allocate(c); break;
        case Op::MovieTexture: movieCard(c); break;
        case Op::MoviePixels: throw std::runtime_error("miniature software-only movie test");
        case Op::Begin: ok(dev->BeginScene(), "BeginScene"); break;
        case Op::End: ok(dev->EndScene(), "EndScene"); inspect(); break;
        case Op::Target:
            ok(dev->SetRenderTarget(0, surface(a[0])), "SetRenderTarget");
            break;
        case Op::View: {
            D3DVIEWPORT9 v{0, 0, a[0], a[1], 0.f, 1.f}, actual{};
            ok(dev->SetViewport(&v), "SetViewport");
            ok(dev->GetViewport(&actual), "GetViewport");
            check(actual.Width == v.Width && actual.Height == v.Height && !actual.X && !actual.Y,
                  "driver altered a viewport");
            ++views;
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
        case Op::Texture: ok(dev->SetTexture(0, items.at(a[0]).tex.p), "SetTexture"); break;
        case Op::Draw:
            ok(dev->DrawPrimitiveUP(D3DPT_TRIANGLESTRIP, 2, c.vertices.data(), sizeof(Vertex)),
               "DrawPrimitiveUP");
            ++quads;
            break;
        case Op::Solid: {
            struct Flat { float x, y, z, rhw; U32 diffuse; };
            static_assert(sizeof(Flat) == 20);
            Flat flat[4]{};
            for (unsigned i = 0; i < 4; ++i) {
                const auto& v = c.vertices[i];
                flat[i] = {v.x, v.y, v.z, v.rhw, v.diffuse};
            }
            ok(dev->DrawPrimitiveUP(D3DPT_TRIANGLESTRIP, 2, flat, sizeof(Flat)), "solid quad");
            ++quads;
            break;
        }
        case Op::Copy: {
            RECT rect{0, 0, LONG(a[2]), LONG(a[3])};
            const RECT* area = a[2] ? &rect : nullptr;
            ok(dev->StretchRect(surface(a[0]), area, surface(a[1]), area,
                                D3DTEXTUREFILTERTYPE(a[4])), "StretchRect");
            break;
        }
        case Op::Read:
            ok(dev->GetRenderTargetData(surface(a[0]), surface(a[1])), "read target");
            if (a[1] == 1) ++maskReads;
            else ++reads;
            break;
        case Op::Mask:
            applyMask(c);
            break;
        case Op::Upload:
            ok(dev->UpdateSurface(surface(a[0]), nullptr, surface(a[1]), nullptr), "mask upload");
            break;
        case Op::Present:
            ok(dev->Present(nullptr, nullptr, a[0] ? window.w : nullptr, nullptr), "Present");
            ++presents;
            break;
        }
    }

    // Two independent controls: select the otherwise unused SYSTEMMEM surface,
    // and move the white sample one pixel right so stale input is observable.
    void calibration(bool useSystem, bool move) {
        device(false);
        Com<IDirect3DSurface9> previous, destination;
        D3DVIEWPORT9 saved{};
        ok(dev->GetRenderTarget(0, &previous.p), "previous target");
        ok(dev->GetViewport(&saved), "previous viewport");
        const auto destinationId = useSystem ? PixelCenter::system : PixelCenter::surfaces[1];
        HRESULT readResult = E_FAIL;
        std::array<U32, 2> samples{};
        auto lock = [](IDirect3DSurface9* s, bool write, std::array<U32, 2>& pixels) {
            D3DLOCKED_RECT area{};
            ok(s->LockRect(&area, nullptr, 0x8000), "calibration lock");
            check(area.Pitch >= 16 && area.pBits != nullptr, "test surface dimensions");
            for (unsigned y = 0; y < 4; ++y) {
                auto* p = reinterpret_cast<U32*>(static_cast<unsigned char*>(area.pBits) + y*area.Pitch);
                if (write) {
                    for (unsigned x = 0; x < 4; ++x) p[x] = PixelCenter::pixel(x,y);
                } else if (y == 1) pixels = {p[1] & 255u, p[2] & 255u};
            }
            ok(s->UnlockRect(), "calibration unlock");
        };
        for (auto c : Builder(req).calibration({int(saved.Width), int(saved.Height)})) {
            if (c.op == Op::Alloc) {
                const auto [id,w,h,usage,pool] = c.args;
                Texture& t = items.at(id);
                factory.create(dev.p, w,h,usage,D3DPOOL(pool), &t.tex.p);
                if (id == PixelCenter::system) {
                    ok(items.at(destinationId).tex->GetSurfaceLevel(0,&destination.p), "sample destination");
                } else {
                    ok(t.tex->GetSurfaceLevel(0,&t.surf.p), "calibration surface");
                }
            } else if (c.op == Op::Read) {
                readResult = dev->GetRenderTargetData(surface(c.args[0]), destination.p);
                if (useSystem) ok(readResult, "system-memory control");
                lock(destination.p, false, samples);
            } else if (c.op == Op::End) {
                ok(dev->EndScene(), "calibration EndScene");
            } else {
                if (c.op == Op::Begin) lock(surface(PixelCenter::source), true, samples);
                if (c.op == Op::Draw && move) {
                    for (auto& v : c.vertices) v.x += 1.f;
                }
                execute(c);
            }
        }
        Com<IDirect3DSurface9> after;
        D3DVIEWPORT9 restored{};
        ok(dev->GetRenderTarget(0, &after.p), "restored target");
        ok(dev->GetViewport(&restored), "restored viewport");
        check(after.p == previous.p && saved.Width == restored.Width && saved.Height == restored.Height,
              "calibration did not restore the window target");
        PixelCenter center;
        center.accept(fvp::Byte(samples[0]));
        std::cout << '[' << destinationId << ',' << int(move) << ',' << U32(readResult) << ','
                  << samples[0] << ',' << samples[1] << ',' << center.offset << ']';
    }

    void nextFrame(unsigned mode) {
        check(image.exact == 8294400 && screen.exact == 8294400, "first frame differed");
        image = Counts{};
        screen = Counts{};
        auto r = req;
        fvp::Display d;
        if (!mode) {
            auto& sprite = d.primitives[1];
            sprite.kind = 4;
            sprite.draw = 1;
            sprite.alpha = 255;
            sprite.resource = -1;
            fvp::Value params[] = {fvp::Value::integer(1), fvp::Value::integer(0)};
            d.group(fvp::Api::PrimGroupIn, params);
        } else {
            masked = true;
            d.dissolve.kind = int(mode);
            d.queueMask();
            d.dissolve.duration = 1000;
            r.ticks = 500;
            r.mask = r.canvas;
        }
        const Plan second = Builder(r).layers(d, {});
        check(!second.mode && second.scene == plan.scene && second.history == plan.history &&
              second.auxiliary == plan.auxiliary, "incompatible frame plans");
        // Keep all device resources and the history populated by the first Present.
        bool configured = false;
        for (const auto& command : second.calls) {
            configured |= command.op == Op::Begin || command.op == Op::Read;
            if (configured) execute(command);
        }
    }
    void updateText() {
        auto& tex = items.at(plan.firstImage);
        D3DSURFACE_DESC info{};
        ok(tex.surf->GetDesc(&info), "text texture description");
        const auto& view = *text.view;
        check(info.Width >= UINT(view.width*text.scale) && info.Height >= UINT(view.height*text.scale),
              "invalid text texture");
        D3DLOCKED_RECT lock{};
        ok(tex.tex->LockRect(0, &lock, nullptr, 0), "LockRect(text)");
        for (UINT y = 0; y < info.Height; ++y) {
            auto* out = reinterpret_cast<U32*>(static_cast<BYTE*>(lock.pBits)+y*lock.Pitch);
            for (UINT x = 0; x < info.Width; ++x)
                out[x] = view.sample(int(x*2)/text.scale, int(y*2)/text.scale, text.sharp);
        }
        ok(tex.tex->UnlockRect(0), "UnlockRect(text)");
    }

    void textSequence(const char* key, int scale, bool high, bool realFont, int legacy = 0) {
        const fvp::Program program({std::begin(font_stage_hcb), std::end(font_stage_hcb)});
        auto vm = std::make_unique<fvp::Vm>(program);
        auto& host = vm->host;
        auto& d = host.display;
        d.presentation.select({1920,1080}, {{3840,2160}});
        host.typeset.hd = true;
        if (realFont) host.typeset.font = fvp::glyph::systemFont("MS PGothic");
        Request r = req;
        if (legacy) r.canvas = {1920,1080};
        Builder builder(r);
        unsigned remaining = 10000, frame = 0;
        for (int ticks : font_ticks) {
            fvp::Sample sample;
            sample.ticks = ticks;
            sample.client = {1920,1080};
            sample.pointerOver = true;
            vm->runFrame(sample, [](const fvp::Vm&, fvp::Address){}, remaining, true);
            auto& p = d.primitives[40];
            const auto& slot = d.text[1];
            check(p.kind == 5 && p.text == 1 && p.x == 1679 && p.y == 993 &&
                  slot.width == 241 && slot.height == 87, "unexpected text layer");
            const fvp::glyph::LayerView view(host.typeset.buffers[1]);
            text = {&view, p.x, p.y, scale, high, !realFont && frame == 3};
            if (legacy) {
                const auto& native = builder.frame(d, {{4097, {view.width, view.height}}});
                plan = doubleScene(native, legacy == 2);
            } else {
                p.x *= scale;
                p.y *= scale;
                plan = builder.frame(d, {{4097, {scale*view.width, scale*view.height}}});
                p.x = text.x;
                p.y = text.y;
            }
            check(plan.firstImage && plan.firstImage == plan.textHandles.at(1), "text resource mismatch");
            image = screen = Counts{};
            const unsigned before = quads;
            for (const auto& cmd : plan.calls) {
                if (cmd.op == Op::Begin) updateText();
                execute(cmd);
            }
            ++frame;
            text.view = nullptr;
            vm->finishFrame();
            const auto n = view.counts();
            std::cout << "{\"case\":\"" << key << "\",\"frame\":" << frame
                      << ",\"scene\":[" << req.canvas.width << ',' << req.canvas.height << ']'
                      << ",\"back\":[" << bb.Width << ',' << bb.Height << ']'
                      << ",\"layer\":[" << scale*view.width << ',' << scale*view.height << ']'
                      << ",\"draws\":" << quads-before << ",\"visible\":" << n.visible
                      << ",\"detail\":" << n.detail << ",\"scene_exact\":" << image.exact
                      << ",\"back_exact\":" << screen.exact << ",\"sharp_exact\":" << screen.sharpExact
                      << ",\"scene_rgb32\":" << image.checksum << ",\"back_rgb32\":" << screen.checksum;
            if (text.samplePatch) screen.writePatch();
            std::cout << '}' << std::endl;
            check(presents == frame && image.exact == UINT(req.canvas.width*req.canvas.height),
                  "text scene does not match original texels");
            if (scale == 2 && legacy != 1)
                check(screen.exact == bb.Width*bb.Height && image.checksum == screen.checksum,
                      "4K text presentation lost pixels");
            if (n.detail && (!high || legacy == 1))
                check(screen.sharpExact < bb.Width*bb.Height, "text negative control was inconclusive");
        }
    }

    void textureUpdate(const fvp::TextureUpdate& change) {
        change.eachTile([&](const fvp::TextureUpdate::Tile& tile) {
            auto& entry = items.at(tile.id);
            check(entry.tex.p && !devicePool.at(tile.id), "missing managed texture");
            if (change.image.action == fvp::GraphAction::Release) {
                entry.reset();
                return;
            }
            D3DLOCKED_RECT lock{};
            ok(entry.tex->LockRect(0, &lock, nullptr, 0), "Graph texture lock");
            check(lock.Pitch >= change.surface.width*4, "short Graph pitch");
            change.write(tile, static_cast<BYTE*>(lock.pBits), std::size_t(lock.Pitch)*change.surface.height,
                         unsigned(lock.Pitch));
            ok(entry.tex->UnlockRect(0), "Graph texture unlock");
        });
    }

    void graphSequence(bool aligned) {
        const auto* first = aligned ? std::begin(graph_hd_hcb) : std::begin(graph_uhd_hcb);
        const auto* last = aligned ? std::end(graph_hd_hcb) : std::end(graph_uhd_hcb);
        const fvp::Program program({first, last});
        auto vm = std::make_unique<fvp::Vm>(program);
        auto& host = vm->host;
        auto& d = host.display;
        Request r = req;
        if (aligned) r.canvas = {1920,1080};
        d.presentation.select(r.canvas, {r.monitor});
        d.graphCapture = fvp::GraphCapture::Pixels;
        GraphPattern::mount(host);
        Builder builder(r);
        GraphPattern expected;
        graphTest = &expected;
        unsigned remaining = 10000;
        for (int ticks : graph_ticks) {
            fvp::Sample s;
            s.ticks = ticks;
            s.client = r.monitor;
            s.pointerOver = true;
            vm->runFrame(s, [](const fvp::Vm&, fvp::Address){}, remaining, true);
            r.ticks = host.clock.animationTicks;
            check(d.presentation.request == r.mode && r.ticks == ticks, "unexpected graph timing");
            std::vector<Binding> bound;
            for (const auto& [id, img] : host.images)
                bound.push_back({id, {img.width, img.height}, {img.x, img.y}, {img.pivotX, img.pivotY},
                                 0, host.graphRevisions[id]});
            const auto& native = builder.frame(d, std::move(bound));
            plan = aligned ? doubleScene(native,true) : native;
            ++expected.frame;
            expected.ground = host.graphs[21] ? &host.images.at(21) : nullptr;
            expected.glass = host.graphs[3] ? &host.images.at(3) : nullptr;
            image = screen = Counts{};
            auto it = plan.graphUpdates.begin();
            const auto before = quads;
            for (std::size_t i = 0; i <= plan.calls.size(); ++i) {
                while (it != plan.graphUpdates.end() && it->before == i)
                    textureUpdate(*it++);
                if (i != plan.calls.size()) execute(plan.calls[i]);
            }
            check(it == plan.graphUpdates.end(), "late texture write");
            vm->finishFrame();
            unsigned live = 0;
            for (U32 i = plan.firstImage; i < items.size(); ++i)
                if (items[i].tex.p) ++live;
            std::cout << "{\"case\":\"" << (aligned ? "aligned" : "direct") << "\",\"frame\":"
                      << expected.frame << ",\"draws\":" << quads-before << ",\"live\":" << live
                      << ",\"back\":[" << bb.Width << ',' << bb.Height << ']'
                      << ",\"edits\":" << plan.graphUpdates.size() << ",\"scene_exact\":" << image.exact
                      << ",\"back_exact\":" << screen.exact << ",\"max_error\":" << screen.maxError
                      << ",\"nearest_diff\":" << screen.nearestDiff
                      << ",\"scene_rgb32\":" << image.checksum << ",\"back_rgb32\":" << screen.checksum;
            screen.writePatch();
            std::cout << '}' << std::endl;
            check(presents == unsigned(expected.frame) && image.checksum == screen.checksum &&
                  image.exact == screen.exact, "Graph presentation mismatch");
            if (screen.maxError > 1) {
                std::cerr << "largest RGB channel error " << screen.maxError << " at " << screen.errorX
                          << ',' << screen.errorY << " expected " << std::hex << screen.errorExpected
                          << " got " << screen.errorActual << std::dec << '\n';
                throw std::runtime_error("Graph reference mismatch");
            }
        }
        graphTest = nullptr;
    }

    void maskSequence(const char* key, int adapter) {
        const bool direct = adapter == 0;
        const auto* first = direct ? std::begin(mask_uhd_hcb) : std::begin(mask_hd_hcb);
        const auto* last = direct ? std::end(mask_uhd_hcb) : std::end(mask_hd_hcb);
        const fvp::Program program({first, last});
        auto vm = std::make_unique<fvp::Vm>(program);
        auto& host = vm->host;
        auto& d = host.display;
        Request r = req;
        if (!direct) r.canvas = {1920,1080};
        d.presentation.select(r.canvas, {r.monitor});
        host.resources.direct.try_emplace("art/check", MaskPattern::raw(r.monitor, 0));
        host.resources.direct.try_emplace("art/hard", MaskPattern::raw(r.canvas, 3));
        host.resources.direct.try_emplace("art/soft", MaskPattern::raw(r.canvas, 3, true));
        Builder builder(r);
        MaskPattern pattern;
        maskTest = &pattern;
        unsigned remaining = 10000, frame = 0;
        for (int ticks : mask_ticks) {
            fvp::Sample s;
            s.ticks = ticks;
            s.client = r.monitor;
            s.pointerOver = true;
            vm->runFrame(s, [](const fvp::Vm&, fvp::Address){}, remaining, true);
            r.mode = d.presentation.request;
            r.ticks = host.clock.animationTicks;
            check(r.mode == (direct ? 0 : 1) && r.ticks == ticks, "mask timeline");
            maskCard = &host.images.at(21);
            check(maskCard->width == 3840 && maskCard->height == 2160, "mask card size");
            const auto& native = builder.frame(d, {{21, r.monitor, {}, {}, 0, host.graphRevisions[21]}});
            plan = adapter > 0 ? doubleScene(native, adapter == 2) : native;
            pattern.begin(int(frame));
            check(plan.masks.size() == unsigned(pattern.step == 1), "mask capture schedule");
            maskCursor = maskPixels = 0;
            image = screen = Counts{};
            const auto before = quads;
            for (const auto& cmd : plan.calls) execute(cmd);
            vm->finishFrame();
            ++frame;
            std::cout << "{\"case\":\"" << key << "\",\"frame\":" << frame
                      << ",\"scene\":[" << req.canvas.width << ',' << req.canvas.height << ']'
                      << ",\"back\":[" << bb.Width << ',' << bb.Height << ']'
                      << ",\"elapsed\":" << pattern.elapsed << ",\"mask_pixels\":" << maskPixels
                      << ",\"draws\":" << quads-before << ",\"scene_exact\":" << image.exact
                      << ",\"back_exact\":" << screen.exact << ",\"scene_rgb32\":" << image.checksum
                      << ",\"back_rgb32\":" << screen.checksum;
            screen.writePatch();
            std::cout << '}' << std::endl;
            check(presents == frame && maskCursor == plan.masks.size(), "incomplete mask test");
            if (adapter >= 0) {
                check(image.exact == bb.Width*bb.Height, "mask scene lost pixels");
                if (adapter != 1)
                    check(screen.exact == image.exact && screen.checksum == image.checksum,
                          "mask presentation lost pixels");
            }
        }
        check(maskReads == 2, "mask readback count");
        maskTest = nullptr;
        maskCard = nullptr;
    }

    void slotSequence(bool transitions) {
        // Same script and ticks as the reference CPU. Here the windowed
        // back buffer matches the canvas for direct pixel comparison.
        const fvp::Program code({std::begin(save_stage_hcb), std::end(save_stage_hcb)});
        auto vm = std::make_unique<fvp::Vm>(code);
        auto& host = vm->host;
        auto& display = host.display;
        auto& saves = host.saves;
        display.presentation.select(req.canvas, {req.monitor});
        Request r = req;
        Builder builder(r);
        unsigned remaining = 10000;
        std::array<U32,2> thumbnail{};
        std::array<U32,8> checksums{};
        fvp::LoadTiming clock;
        if (transitions) clock.phases.fill({0,200,200,200});
        std::vector<U32> fades;
        std::vector<fvp::Byte> pixels;
        for (int ms : save_stage_ticks) {
            ++slotFrame;
            fvp::Sample sample;
            sample.ticks = ms;
            sample.client = req.canvas;
            sample.pointerOver = true;
            vm->runFrame(sample, [](const fvp::Vm&, fvp::Address) {}, remaining, true);
            r.mode = display.presentation.request;
            r.ticks = host.clock.animationTicks;
            image = screen = Counts{};
            plan = builder.frame(display, {});
            for (const auto& cmd : plan.calls) {
                execute(cmd);
                if (cmd.op != Op::Read) continue;
                check(slotFrame == 2 && reads == 1 && equal(plan.views[5], {160,90}),
                      "unexpected save readback");
                D3DLOCKED_RECT lock{};
                auto* cpu = surface(cmd.args[1]);
                ok(cpu->LockRect(&lock, nullptr, D3DLOCK_READONLY), "LockRect(thumbnail)");
                for (int y = 0; y < 90; ++y) {
                    const auto* row = static_cast<const fvp::Byte*>(lock.pBits) + y*lock.Pitch;
                    pixels.insert(pixels.end(), row, row+640);
                }
                ok(cpu->UnlockRect(), "UnlockRect(thumbnail)");
                for (std::size_t i = 3; i < pixels.size(); i += 4) pixels[i] = 255;
                const auto at = [&](int x, int y) {
                    return fvp::little32(pixels.data() + (y*160+x)*4) & 0xffffff;
                };
                // These two points distinguish the previous scene from this
                // frame, where the rectangle has moved 100 px to the right.
                thumbnail = {at(130,76), at(137,79)};
                saves.previewPixels = pixels;
            }
            host.movie.advance();
            checksums.at(slotFrame-1) = screen.checksum;
            check(image.exact == 8294400 && screen.exact == 8294400 &&
                  image.checksum == screen.checksum, "UHD slot pixels differ");
            vm->finishFrame(clock, [&](const fvp::LoadFrame& fade) {
                constexpr unsigned expected[] = {0,85,170,255,255,170,85,0};
                check(slotFrame == 3 && fades.size() < 8, "load outside the third frame");
                slotAlpha = expected[fades.size()];
                slotFrame = fades.size() < 4 ? 3 : 2;
                image = screen = Counts{};
                plan = builder.frame(display, {}, &fade);
                for (const auto& cmd : plan.calls) execute(cmd);
                check(image.exact == 8294400 && screen.exact == 8294400 &&
                      image.checksum == screen.checksum, "UHD load blend pixels differ");
                fades.push_back(screen.checksum);
                slotFrame = 3;
                slotAlpha = 0;
            });
        }
        const auto& saved = *saves.files.at(62);
        const auto position = fvp::SaveHeader::read(saved.bytes).pixels;
        check(pixels.size() == 57600 && saved.prefix == position+pixels.size() &&
              std::equal(pixels.begin(), pixels.end(), saved.bytes.begin()+position),
              "thumbnail did not survive serialization");
        saves.thumbnail(62, 1, {160,90}, host.images, host.graphs, host.graphRevisions);
        const auto& restored = host.images.at(1).pixels;
        for (unsigned i = 0; i < restored.size(); ++i)
            check(restored[i] == fvp::little32(pixels.data()+i*4), "thumbnail import mismatch");
        check(saves.writes == 1 && saves.loads == 1 && presents == (transitions ? 16u : 8u) &&
              fades.size() == (transitions ? 8u : 0u) && reads == 1 &&
              saved.bytes.size() == 544150 && restored.size() == 14400, "slot frame counters");
        std::cout << "{\"case\":\"" << (transitions ? "uhd-load" : "uhd-slot")
                  << "\",\"texture\":[" << rt.Width << ',' << rt.Height
                  << "],\"scene\":[3840,2160],\"back\":[" << bb.Width << ',' << bb.Height
                  << "],\"format\":" << bb.Format << ",\"draws\":" << quads
                  << ",\"views\":" << views << ",\"preview_reads\":" << reads
                  << ",\"mask_reads\":" << maskReads << ",\"presents\":" << presents
                  << ",\"scene_exact\":" << image.exact << ",\"back_exact\":" << screen.exact
                  << ",\"back_stripes\":" << screen.stripes << ",\"seam_errors\":" << screen.seamErrors
                  << ",\"edge_errors\":" << screen.edgeErrors << ",\"slot_bytes\":" << saved.bytes.size()
                  << ",\"thumbnail\":[" << thumbnail[0] << ',' << thumbnail[1] << ',' << restored.size()
                  << "],\"frames\":[";
        for (unsigned i = 0; i < checksums.size(); ++i) {
            if (i) std::cout << ',';
            std::cout << checksums[i];
        }
        if (transitions) {
            std::cout << "],\"fades\":[";
            for (unsigned i = 0; i < fades.size(); ++i) std::cout << (i ? "," : "") << fades[i];
        }
        std::cout << "],\"scene_rgb32\":\"" << std::hex << std::setfill('0') << std::setw(8)
                  << image.checksum << "\",\"back_rgb32\":\"" << std::setw(8) << screen.checksum
                  << "\"}" << std::dec << std::setfill(' ') << std::endl;
    }
    void switchWindows() {
        Request r = req;
        Builder builder(r);
        fvp::Display display;
        auto& sprite = display.primitives[1];
        sprite.kind = 4;
        sprite.draw = 1;
        sprite.alpha = 255;
        sprite.resource = 1;
        fvp::Value pair[] = {fvp::Value::integer(1), fvp::Value::integer(0)};
        display.group(fvp::Api::PrimGroupIn, pair);
        IDirect3DTexture9* first = nullptr;
        // Same timing as the synthetic window_stage script. The request takes
        // effect after the current Present and before the next scene.
        for (int wanted : {0, 1, 1, 0, 0, 1, 0, 0}) {
            r.mode = wanted;
            image = screen = Counts{};
            plan = builder.frame(display, {{1, req.canvas}});
            for (const auto& cmd : plan.calls) execute(cmd);
            ok(dev->TestCooperativeLevel(), "device state");
            const auto managed = items.at(plan.firstImage).tex.p;
            if (!first) first = managed;
            check(managed && managed == first, "image recreated across reset");
            check(image.exact == 8294400 && (!equal(plan.output, req.canvas) ||
                  screen.exact == 8294400), "window cycle mismatch");
            switches.push_back({bb.Width, bb.Height, resets, image.exact, screen.exact, screen.checksum});
        }
        check(resets == 4 && presents == 8, "window reset count");
    }
    void windowSequence() {
        using Step = fvp::WindowPump::Step;
        const fvp::Program program({std::begin(window_hcb), std::end(window_hcb)});
        auto loop = std::make_unique<fvp::WindowPump>(program, req.canvas, req.monitor, false);
        for (const auto& cmd : plan.calls) {
            if (cmd.op == Op::Begin) break;
            execute(cmd);
        }
        check(plan.scene == 3 && !resets && !presents, "window probe setup");
        auto step = [&](Step s) {
            if (s.kind == Step::Idle && loop->allowed)
                ok(dev->TestCooperativeLevel(), "window probe cooperative status");
            loop->step(s);
            if (!loop->draw.empty()) {
                scriptCounter = loop->vm.globals[0].integer();
                check(scriptCounter >= 1 && scriptCounter <= 3, "unexpected script counter");
                image = screen = Counts{};
                for (const auto& c : loop->draw) execute(c);
                check(image.exact == 8294400 && screen.exact == 8294400 &&
                      image.checksum == screen.checksum, "message loop pixel mismatch");
                switches.push_back({U32(scriptCounter), U32(plan.mode), resets,
                                    image.exact, screen.exact, screen.checksum});
            }
            // In this sequence a reset follows Present, or occurs on its
            // own inside the activation handler. None precedes a draw.
            const auto& d = loop->device;
            if (d.targets[0] != plan.scene) {
                check(d.active != plan.mode && d.active != 2, "window probe mode");
                plan = d.window;
                plan.scene = d.targets[0];
                plan.history = d.targets[1];
                plan.auxiliary = d.targets[2];
                for (const auto& ev : d.calls) {
                    const std::string_view name(ev.name);
                    if (name != "reset" && name != "window" && name != "alloc") continue;
                    Command cmd{name == "window" ? Op::Window : name == "reset" ? Op::Reset : Op::Alloc};
                    check(ev.args.size() <= cmd.args.size(), "window arguments");
                    std::copy(ev.args.begin(), ev.args.end(), cmd.args.begin());
                    execute(cmd);
                }
            }
        };
        Step idle;
        idle.elapsed = 16;
        idle.x = 1280;
        idle.y = 720;
        step(idle);
        step(window.route(true, WM_SYSCOMMAND, SC_MAXIMIZE));
        step(idle);
        step(window.route(false, WM_PAINT));
        step(window.route(true, WM_ACTIVATEAPP));
        step(window.route(false, WM_PAINT));
        step(idle);
        check(!loop->allowed && presents == 4 && resets == 2, "background sweep");
        step(window.route(true, WM_ACTIVATEAPP, 1));
        step(idle);
        step({Step::Quit});
        check(loop->end == 1 && presents == 5 && resets == 2 && switches.size() == 5,
              "unexpected presentation count");
    }
    void run(const char* name, int followup = -1, bool unaligned = false, bool cycle = false) {
        const bool paired = window.parent != nullptr;
        if (paired) windowSequence();
        else if (cycle) switchWindows();
        else for (const auto& cmd : plan.calls) execute(cmd);
        if (followup >= 0) nextFrame(unsigned(followup));
        std::cout << "{\"case\":\"" << name << '"';
        if (cycle || paired) {
            std::cout << ",\"frames\":[";
            bool first = true;
            for (const auto& row : switches) {
                if (!std::exchange(first, false)) std::cout << ',';
                std::cout << '[' << row[0] << ',' << row[1] << ',' << row[2] << ',' << row[3]
                          << ',' << row[4] << ',' << row[5] << ']';
            }
            std::cout << ']';
        }
        if (movie.Width)
            std::cout << ",\"movie_texture\":[" << movie.Width << ',' << movie.Height
                      << "],\"movie_format\":" << movie.Format;
        std::cout << ",\"texture\":[" << rt.Width << ',' << rt.Height
                  << "],\"scene\":[" << req.canvas.width << ',' << req.canvas.height
                  << "],\"back\":[" << bb.Width << ',' << bb.Height << "],\"format\":" << bb.Format
                  << ",\"draws\":" << quads << ",\"views\":" << views
                  << ",\"preview_reads\":" << reads << ",\"mask_reads\":" << maskReads
                  << ",\"presents\":" << presents
                  << ",\"scene_exact\":" << image.exact << ",\"back_exact\":" << screen.exact
                  << ",\"back_stripes\":" << screen.stripes << ",\"seam_errors\":" << screen.seamErrors
                  << ",\"edge_errors\":" << screen.edgeErrors << std::hex << std::setfill('0')
                  << ",\"scene_rgb32\":\"" << std::setw(8) << image.checksum
                  << "\",\"back_rgb32\":\"" << std::setw(8) << screen.checksum
                  << "\"}" << std::dec << std::setfill(' ') << std::endl;
        check(presents == (paired ? 5u : cycle ? 8u : 1u + (followup >= 0)) && reads == unsigned(req.preview) &&
              maskReads == unsigned(masked), "incomplete frame");
        check(image.exact == UINT(req.canvas.width * req.canvas.height), "scene pixel mismatch");
        if (unaligned)
            check(screen.exact < bb.Width * bb.Height, "unaligned control was inconclusive");
        else if (equal(req.canvas, plan.output))
            check(screen.exact == bb.Width * bb.Height, "same-size copy lost pixels");
        else
            check(screen.stripes < bb.Width * bb.Height / 2, "negative control was inconclusive");
    }
};
} // namespace

int main(int argc, char** argv) {
    try {
        Com<IDirect3D9> api;
        api.p = Direct3DCreate9(D3D_SDK_VERSION);
        check(api.p != nullptr, "Direct3D9 unavailable");
        D3DCAPS9 caps{};
        D3DDISPLAYMODE dm{};
        ok(api->GetDeviceCaps(0, D3DDEVTYPE_HAL, &caps), "GetDeviceCaps");
        ok(api->GetAdapterDisplayMode(0, &dm), "GetAdapterDisplayMode");
        const auto count = api->GetAdapterModeCount(0, D3DFMT_X8R8G8B8);
        bool uhdMode = false;
        for (UINT i = 0; i < count; ++i) {
            D3DDISPLAYMODE mode{};
            ok(api->EnumAdapterModes(0, D3DFMT_X8R8G8B8, i, &mode), "EnumAdapterModes");
            if (mode.Width == 3840 && mode.Height == 2160) uhdMode = true;
        }
        TextureFactory factory;
        const bool square = (caps.TextureCaps & D3DPTEXTURECAPS_SQUAREONLY) != 0;
        if (argc == 2) {
            const std::string key = argv[1];
            if (key == "--alpha") {
                Request r;
                r.canvas = r.monitor = {640,480};
                r.mode = 0;
                r.square = square;
                Probe(r,factory,api.p,false).alphaSequence();
                return 0;
            }
            if (key == "--graph") {
                Request g;
                g.canvas = g.monitor = {3840,2160};
                g.square = square;
                g.mode = 0;
                Probe(g,factory,api.p,false).graphSequence(false);
                g.mode = 1;
                Probe(g,factory,api.p,false).graphSequence(true);
                return 0;
            }
            if (key == "--mask") {
                Request m;
                m.canvas = {1920,1080};
                m.image.size = m.monitor = {3840,2160};
                m.image.single = false;
                m.square = square;
                Probe(m,factory,api.p,false).maskSequence("linear",-1);
                m.canvas = m.monitor;
                m.mode = 0;
                Probe(m,factory,api.p,false).maskSequence("direct",0);
                m.mode = 1;
                Probe(m,factory,api.p,false).maskSequence("legacy",1);
                Probe(m,factory,api.p,false).maskSequence("aligned",2);
                return 0;
            }
            check(key == "--text" || key == "--text-fixture", "expected --alpha, --graph, --mask, --text or --text-fixture");
            const bool real = key == "--text";
            Request r;
            r.canvas = {1920,1080};
            r.monitor = {3840,2160};
            r.square = square;
            Probe(r,factory,api.p,false).textSequence("linear",1,false,real);
            r.canvas = r.monitor;
            r.mode = 0;
            Probe(r,factory,api.p,false).textSequence("duplicate",2,false,real);
            Probe(r,factory,api.p,false).textSequence("sharp",2,true,real);
            r.mode = 1;
            Probe(r,factory,api.p,false).textSequence("legacy",2,true,real,1);
            Probe(r,factory,api.p,false).textSequence("aligned",2,true,real,2);
            return 0;
        }
        check(argc == 1, "unexpected arguments");
        std::cout << "{\"windowed\":true,\"hal\":true,\"d3dx31\":" << (factory.d3dx ? "true" : "false")
                  << ",\"uhd_mode\":" << (uhdMode ? "true" : "false")
                  << ",\"desktop\":[" << dm.Width << ',' << dm.Height << "],\"max_texture\":["
                  << caps.MaxTextureWidth << ',' << caps.MaxTextureHeight << "],\"calibration\":[";
        Request align;
        align.canvas = align.monitor = {640, 480};
        for (unsigned i = 0; i < 4; ++i) {
            if (i) std::cout << ',';
            Probe(align, factory, api.p, false).calibration(i >= 2, i % 2);
        }
        std::cout << "]}" << std::endl;
        constexpr Size hd{1920, 1080}, qhd{2560, 1440}, uhd{3840, 2160};
        auto run = [&](const char* name, Size canvas, Size output, bool single, bool preview,
                       bool overlay = false, int followup = -1) {
            Request req;
            req.canvas = req.image.size = canvas;
            req.monitor = output;
            req.square = square;
            req.image.single = single;
            req.preview = preview;
            if (overlay || followup >= 0) req.mode = 0;
            Probe(req, factory, api.p, overlay).run(name, followup);
        };
        run("hd", hd, hd, true, false);
        run("qhd", qhd, qhd, true, false);
        run("uhd", uhd, uhd, true, false);
        run("uhd-tiles", uhd, uhd, false, false);
        run("uhd-preview", uhd, uhd, false, true);
        {
            Request req;
            req.canvas = req.monitor = uhd;
            req.mode = 1;
            req.square = square;
            Probe(req, factory, api.p, false).slotSequence(false);
            Probe(req, factory, api.p, false).slotSequence(true);
            req.mode = 0;
            Probe(req, factory, api.p, false, 0, true).run("uhd-window");
        }
        run("uhd-overlay", uhd, uhd, false, false, true);
        run("uhd-to-panel", uhd, Size{2560, 1600}, false, false);
        run("uhd-to-hd", uhd, hd, true, false);
        run("hd-to-uhd", hd, uhd, true, false);
        run("uhd-history", uhd, uhd, false, false, false, 0);
        run("uhd-mask", uhd, uhd, false, false, false, 4);
        run("uhd-mask-soft", uhd, uhd, false, false, false, 5);
        {
            Request req;
            req.canvas = req.image.size = uhd;
            req.monitor = {2560,1600};
            req.mode = 0;
            req.square = square;
            Probe(req, factory, api.p, false).run("uhd-reset", -1, false, true);
        }
        for (bool requirePower : {false, true}) {
            Request req;
            req.canvas = req.monitor = req.movie.size = uhd;
            req.mode = 0;
            req.square = square;
            req.movie.caps = requirePower ? 2u : caps.TextureCaps;
            req.movie.ready = true;
            req.movie.generation = 1;
            Probe(req, factory, api.p, false).run(requirePower ? "movie-padded" : "movie-uhd");
        }
        for (Size size : {qhd, uhd}) {
            Request req;
            req.canvas = req.monitor = req.image.size = size;
            req.image.single = false;
            req.square = true; // Studio 1.00 expands the 2048-square render targets to 4096-square
            const bool large = size.width == 3840;
            Probe(req, factory, api.p, false, 1).run(large ? "composed-uhd" : "composed-qhd", -1, true);
            Probe(req, factory, api.p, false, 2).run(large ? "aligned-uhd" : "aligned-qhd");
        }
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
