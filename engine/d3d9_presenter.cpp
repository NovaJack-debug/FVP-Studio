// Windowed D3D9 execution of the model's ordinary scene and sequence plans.
// The caller explicitly mounts all assets. No adapter, focus or desktop change.
#include "d3d9_common.hpp"
#include "presenter.hpp"
#include "surface_view.hpp"
#include "vm.hpp"
#include <map>

namespace fvp::render {
namespace {
using namespace d3d;

struct Destination {
    HWND handle;
    bool owned;
    explicit Destination(HWND child) : handle(child), owned(!child) {}
    void resize(Size size) {
        check(size.width > 0 && size.height > 0 && size.width <= 8192 && size.height <= 8192 &&
              std::int64_t(size.width)*size.height <= (16<<20), "presentation size limit");
        if (!owned) {
            check(IsWindow(handle), "expired player window");
            return;
        }
        if (!handle) {
            handle = CreateWindowExW(WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW, L"STATIC", L"FVP model",
                                     WS_POPUP, 0, 0, size.width, size.height, nullptr, nullptr,
                                     GetModuleHandleW(nullptr),nullptr);
            check(handle != nullptr, "hidden presentation window");
        } else {
            check(SetWindowPos(handle, nullptr, 0, 0, size.width, size.height,
                               SWP_NOACTIVATE | SWP_NOMOVE | SWP_NOZORDER) != 0, "resize hidden window");
        }
        check(!IsWindowVisible(handle), "expected a hidden window");
    }
    ~Destination() { if (owned && handle) DestroyWindow(handle); }
};

// Locks are also released on validation failures. Normal completion checks
// the driver's return code so that failed uploads never count as a frame.
struct Lock {
    IDirect3DSurface9* surface;
    D3DLOCKED_RECT rect{};
    explicit Lock(IDirect3DSurface9* p, DWORD flags = D3DLOCK_READONLY) : surface(p) {
        ok(surface->LockRect(&rect,nullptr,flags), "LockRect");
    }
    Lock(const Lock&) = delete;
    Lock& operator=(const Lock&) = delete;
    void finish() {
        auto* p = std::exchange(surface,nullptr);
        ok(p->UnlockRect(), "UnlockRect");
    }
    ~Lock() { if (surface) surface->UnlockRect(); }
    Byte* data() const { return static_cast<Byte*>(rect.pBits); }
    unsigned pitch() const {
        check(data() && rect.Pitch > 0, "invalid texture pitch");
        return unsigned(rect.Pitch);
    }
    SurfaceView read(Size s) const {
        D3DSURFACE_DESC desc{};
        ok(surface->GetDesc(&desc), "locked surface size");
        check(unsigned(s.width) <= desc.Width && unsigned(s.height) <= desc.Height, "oversized readback");
        return {data(),pitch(),s};
    }
};

struct Resource : Texture {
    Size size{};
    D3DPOOL pool = D3DPOOL_DEFAULT;
    std::uint64_t bytes() const { return std::uint64_t(size.width)*size.height*4; }
};

class D3d9Presenter final : public Presenter {
    Destination window;
    TextureFactory factory;
    Com<IDirect3D9> api;
    Com<IDirect3DDevice9> dev;
    Com<IDirect3DSurface9> back, staging;
    std::map<U32,Resource> items;
    std::uint64_t used = 0, peak = 0;
    U32 thumb = 0, movie = 0;
    unsigned resets = 0;
    Size output{};
    bool inside = false;
    struct Stats {
        unsigned draws = 0, updates = 0, uploads = 0, masks = 0, previews = 0;
        U32 preview = 0, scene = 0, back = 0;
        int different = -1;
    } current;

    IDirect3DSurface9* surface(U32 id) { return id ? items.at(id).surf.p : back.p; }
    void drop(U32 id) {
        auto it = items.find(id);
        check(it != items.end(), "unknown D3D9 resource");
        used -= it->second.bytes();
        items.erase(it);
    }
    void discard(U32 scene, U32 history, U32 auxiliary) {
        // Intermediate targets used for shrinking previews need not survive
        // the current sweep. On Reset, remove every default-pool reference.
        for (auto it = items.begin(); it != items.end();) {
            const auto id = it->first;
            if (it->second.pool == D3DPOOL_DEFAULT && id != scene && id != history && id != auxiliary) {
                used -= it->second.bytes();
                it = items.erase(it);
            } else ++it;
        }
    }
    void device(Size requested, bool reset) {
        check(!inside && bool(dev.p) == reset, "invalid device sequence");
        window.resize(requested);
        D3DPRESENT_PARAMETERS pp{};
        pp.Windowed = TRUE;
        pp.hDeviceWindow = window.handle;
        pp.BackBufferCount = 1;
        pp.BackBufferFormat = D3DFMT_UNKNOWN;
        pp.BackBufferWidth = UINT(requested.width);
        pp.BackBufferHeight = UINT(requested.height);
        pp.SwapEffect = D3DSWAPEFFECT_COPY;
        pp.PresentationInterval = D3DPRESENT_INTERVAL_IMMEDIATE;
        if (!reset) {
            api.p = Direct3DCreate9(D3D_SDK_VERSION);
            check(api.p, "Direct3DCreate9");
            ok(api->CreateDevice(0,D3DDEVTYPE_HAL,GetAncestor(window.handle,GA_ROOT),
                                 D3DCREATE_SOFTWARE_VERTEXPROCESSING,
                                 &pp,&dev.p), "CreateDevice");
        } else {
            ok(dev->SetTexture(0,nullptr), "unbind before Reset");
            back.reset();
            staging.reset();
            discard(0,0,0);
            ok(dev->Reset(&pp), "Reset");
            ++resets;
        }
        ok(dev->GetBackBuffer(0,0,D3DBACKBUFFER_TYPE_MONO,&back.p), "GetBackBuffer");
        D3DSURFACE_DESC info{};
        ok(back->GetDesc(&info), "back buffer size");
        output = {int(info.Width), int(info.Height)};
        check(equal(output,requested) && (info.Format == D3DFMT_X8R8G8B8 ||
              info.Format == D3DFMT_A8R8G8B8), "unexpected back buffer format or extent");
        if (readback())
            ok(dev->CreateOffscreenPlainSurface(info.Width,info.Height,info.Format,
                                                D3DPOOL_SYSTEMMEM,&staging.p,nullptr), "readback allocation");
    }

    void allocate(const Command& c) {
        const auto [id,w,h,use,pool] = c.args;
        const bool film = c.op == Op::MovieTexture;
        check(id && w && h && w <= 4096 && h <= 4096 && pool <= 2, "invalid allocation");
        if (film && movie) drop(movie);
        if (pool == D3DPOOL_SYSTEMMEM && id != 1) {
            if (thumb) drop(thumb);
            thumb = id;
        }
        auto pair = items.try_emplace(id);
        check(pair.second, "duplicate D3D9 handle");
        auto& t = pair.first->second;
        t.pool = D3DPOOL(pool);
        t.size = {int(w),int(h)};
        used += t.bytes();
        peak = std::max(peak,used);
        check(used <= (512ull<<20) && items.size() <= 4096, "D3D9 resident texture budget");
        if (film) {
            movie = id;
            check(use == D3DFMT_X8R8G8B8 && pool == D3DPOOL_MANAGED, "movie texture layout");
            ok(dev->CreateTexture(w,h,1,0,D3DFMT_X8R8G8B8,t.pool,&t.tex.p,nullptr), "movie allocation");
        } else factory.create(dev.p,w,h,use,t.pool,&t.tex.p);
        ok(t.tex->GetSurfaceLevel(0,&t.surf.p), "GetSurfaceLevel");
        if (t.pool == D3DPOOL_DEFAULT)
            ok(dev->ColorFill(t.surf.p,nullptr,0), "initialize new target");
    }

    void change(const TextureUpdate& edit) {
        if (edit.image.text()) {
            if (edit.image.action != GraphAction::Release) ++current.uploads;
        } else ++current.updates;
        edit.eachTile([&](const TextureUpdate::Tile& tile) {
            auto& t = items.at(tile.id);
            check(t.pool == D3DPOOL_MANAGED && equal(t.size,edit.surface), "graph texture shape");
            if (edit.image.action == GraphAction::Release) return drop(tile.id);
            Lock write(t.surf.p,0);
            edit.write(tile,write.data(),std::size_t(write.pitch())*t.size.height,write.pitch());
            write.finish();
        });
    }
    void moviePixels(const Command& c, const MovieFrame& frame) {
        const auto [id,w,h,stride,sum] = c.args;
        auto& t = items.at(id);
        check(movie == id && equal(frame.size,{int(w),int(h)}) && stride == frame.sourcePitch() &&
              w <= unsigned(t.size.width) && h <= unsigned(t.size.height) && frame.upload,
              "movie sample extent");
        std::vector<Byte> input;
        if (!frame.samples) {
            check(sum == frame.patternSum(), "unexpected verification pattern");
            input.resize(frame.sampleBytes());
            for (unsigned i=0; i<input.size(); ++i) input[i] = Byte(i*37+11);
        }
        Lock write(t.surf.p,0);
        auto bytes = std::size_t(write.pitch())*t.size.height;
        if (w != unsigned(t.size.width) || h != unsigned(t.size.height))
            std::fill_n(write.data(),bytes,Byte{});
        frame.copy(frame.samples ? frame.source() : input.data(),frame.sampleBytes(),write.data(),bytes,write.pitch());
        write.finish();
    }
    void read(const Command& c, Size view, Host& host) {
        const auto src = c.args[0], dst = c.args[1];
        ok(dev->GetRenderTargetData(surface(src),surface(dst)), "read prior scene or thumbnail");
        if (dst == 1) return;
        check(dst == thumb, "unexpected preview target");
        Lock pixels(surface(dst));
        const auto active = pixels.read(view);
        if (captureThisPreview()) bmp = active.snapshot(true);
        current.preview = active.checksum();
        ++current.previews;
        if (!inside && host.saves.create)
            host.saves.previewPixels = active.snapshot();
        pixels.finish();
    }
    void mask(const Command& c, const Plan& plan) {
        const auto [id,w,h,sw,sh] = c.args;
        const Size dest{int(w),int(h)}, src{int(sw ? sw : w), int(sh ? sh : h)};
        auto& t = items.at(id);
        check(id == 1 && equal(dest,plan.views[0]) && dest.height <= t.size.height &&
              dest.width <= t.size.width && current.masks < plan.masks.size(), "need a mounted mask");
        const auto& m = plan.masks[current.masks++];
        check(m && equal(src,m->size), "unexpected mask size");
        Lock data(t.surf.p,0);
        m->apply(data.data(),std::size_t(data.pitch())*t.size.height,data.pitch(),dest);
        data.finish();
    }
    void inspect(const Plan& plan) {
        if (!metrics() && !captureNext()) return;
        ok(dev->GetRenderTargetData(back.p,staging.p), "read back buffer");
        Lock screen(staging.p);
        const auto pixels = screen.read(output);
        if (captureNext()) bmp = pixels.snapshot(true);
        if (metrics()) {
            ok(dev->GetRenderTargetData(surface(plan.scene),surface(1)), "read active scene");
            Lock raw(surface(1));
            const auto scene = raw.read(plan.views[0]);
            current.back = pixels.checksum();
            current.scene = scene.checksum();
            if (equal(output,scene.size)) current.different = int(scene.differences(pixels));
            raw.finish();
        }
        screen.finish();
    }
    void report(const Plan& plan, unsigned sweep, const LoadFrame* fade) const {
        std::cout << "{\"backend\":\"d3d9\",\"frame\":" << presented << ",\"sweep\":" << sweep
                  << ",\"scene\":[" << plan.views[0].width << ',' << plan.views[0].height
                  << "],\"back\":[" << output.width << ',' << output.height
                  << "],\"scene_rgb32\":" << current.scene << ",\"back_rgb32\":" << current.back
                  << ",\"different\":";
        if (current.different < 0) std::cout << "null"; else std::cout << current.different;
        std::cout << ",\"quads\":" << current.draws << ",\"edits\":" << current.updates
                  << ",\"text\":" << current.uploads << ",\"masks\":" << current.masks
                  << ",\"previews\":" << current.previews << ",\"preview_rgb32\":" << current.preview
                  << ",\"resets\":" << resets << ",\"textures\":" << items.size()
                  << ",\"texture_bytes\":" << used << ",\"peak_bytes\":" << peak;
        if (fade) std::cout << ",\"load\":[" << fade->kind << ',' << fade->elapsed << ',' << fade->alpha << ']';
        std::cout << "}\n";
        check(bool(std::cout), "readback output error");
    }

public:
    explicit D3d9Presenter(unsigned capture, HWND child = nullptr, bool trace = true)
        : Presenter(capture,trace), window(child) {}
    U32 cooperative() const override {
        return dev.p ? U32(dev->TestCooperativeLevel()) : 0;
    }
    void submit(const Plan& plan, Host& host, unsigned sweep, bool hd, const LoadFrame* load) override {
        if (done()) return;
        check(plan.mode != 2, "exclusive fullscreen is unavailable for a hidden renderer");
        // A reload without an incoming fade submits edits after Present.
        // Keep them in the next presentation's interval, including clears.
        std::size_t update = 0;
        bool presentedHere = false;
        Size view{}, lastDraw{};
        for (std::size_t i=0; i<=plan.calls.size(); ++i) {
            while (update < plan.graphUpdates.size() && plan.graphUpdates[update].before == i)
                change(plan.graphUpdates[update++]);
            if (i == plan.calls.size()) break;
            const auto& c = plan.calls[i];
            const auto& a = c.args;
            switch (c.op) {
            case Op::Device: device(plan.output,false); break;
            case Op::Reset:
                check(a[3] == 1 && a[0] == unsigned(plan.output.width) &&
                      a[1] == unsigned(plan.output.height), "non-windowed or unexpected reset");
                device(plan.output,true);
                break;
            case Op::Window: break; // resize together with Reset, without moving desktop windows
            case Op::Alloc: case Op::MovieTexture: allocate(c); break;
            case Op::MoviePixels: moviePixels(c, plan.sample); break;
            case Op::Begin:
                if (movie && !plan.sample.generation) {
                    drop(movie);
                    movie = 0;
                }
                for (auto id : plan.textHandles) {
                    if (!id) continue;
                    const auto& t = items.at(id);
                    check(t.pool == D3DPOOL_MANAGED && t.size.width <= (hd ? 2048 : 1024) &&
                          t.size.height <= (hd ? 2048 : 1024), "unexpected text size");
                }
                ok(dev->BeginScene(), "BeginScene");
                inside = true;
                break;
            case Op::End:
                ok(dev->EndScene(), "EndScene");
                inside = false;
                inspect(plan);
                break;
            case Op::Target: ok(dev->SetRenderTarget(0,surface(a[0])), "SetRenderTarget"); break;
            case Op::Texture:
                ok(dev->SetTexture(0,a[0] ? items.at(a[0]).tex.p : nullptr), "SetTexture");
                break;
            case Op::Copy: {
                RECT rect{0,0,LONG(a[2]),LONG(a[3])};
                const RECT* area = a[2] ? &rect : nullptr;
                ok(dev->StretchRect(surface(a[0]),area,surface(a[1]),area,
                                    D3DTEXTUREFILTERTYPE(a[4])), "StretchRect");
                break;
            }
            case Op::Read: read(c,lastDraw,host); break;
            case Op::Release:
                // The surface handle lives inside the owning texture.
                if (!a[1]) drop(a[0]);
                break;
            case Op::Mask: mask(c,plan); break;
            case Op::Upload:
                ok(dev->UpdateSurface(surface(a[0]),nullptr,surface(a[1]),nullptr), "UpdateSurface");
                break;
            case Op::Present:
                check(!presentedHere && !inside, "unexpected presentation sequence");
                ok(dev->Present(nullptr,nullptr,a[0] ? window.handle : nullptr,nullptr), "Present");
                presentedHere = true;
                ++presented;
                break;
            case Op::View: case Op::Clear: case Op::Render: case Op::Sampler:
            case Op::Stage: case Op::Fvf: case Op::Draw: case Op::Solid:
                pipeline(dev.p,c,inside);
                if (c.op == Op::View) view = {int(a[0]),int(a[1])};
                if (c.op == Op::Draw || c.op == Op::Solid) {
                    ++current.draws;
                    lastDraw = view;
                }
                break;
            }
        }
        check(!inside && update == plan.graphUpdates.size() && current.masks == plan.masks.size(),
              "incomplete presentation or resource upload");
        discard(plan.scene,plan.history,plan.auxiliary);
        if (presentedHere) {
            if (metrics()) report(plan,sweep,load);
            current = {};
        }
    }
};
} // namespace

std::unique_ptr<Presenter> makeD3d9(unsigned capture) {
    return std::make_unique<D3d9Presenter>(capture);
}
std::unique_ptr<Presenter> makeHostedD3d9(void* child, unsigned capture, bool metrics) {
    check(child, "missing player window");
    return std::make_unique<D3d9Presenter>(capture,static_cast<HWND>(child),metrics);
}
} // namespace fvp::render
