// Decode an explicitly mounted local WMV clip. Only the video output pin
// is connected. No audio renderer, playback window, or script path is used.
#include "wmv.hpp"
#define NOMINMAX
#include <windows.h>
#include <dshow.h>
#include <wrl/client.h>
#include <atomic>
#include <chrono>
#include <condition_variable>
#include <cstring>
#include <fstream>
#include <mutex>
#include <sstream>

namespace fvp::media {
namespace {
using Microsoft::WRL::ComPtr;
constexpr GUID grabberClass{0xc1f400a0,0x3f08,0x11d3,{0x9f,0x0b,0x00,0x60,0x08,0x03,0x9e,0x37}};
constexpr GUID grabberId{0x6b652fff,0x11fe,0x4fce,{0x92,0xad,0x02,0x66,0xb5,0xd7,0xc7,0x8f}};
constexpr GUID callbackId{0x0579154a,0x2b53,0x4994,{0xb0,0xd0,0xe7,0x73,0x14,0x8e,0xff,0x85}};
constexpr GUID nullClass{0xc1f400a4,0x3f08,0x11d3,{0x9f,0x0b,0x00,0x60,0x08,0x03,0x9e,0x37}};

// These two legacy COM interfaces are absent from some Windows SDKs.
struct Callback : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SampleCB(double,IMediaSample*) = 0;
    virtual HRESULT STDMETHODCALLTYPE BufferCB(double,BYTE*,LONG) = 0;
};
struct Grabber : IUnknown {
    virtual HRESULT STDMETHODCALLTYPE SetOneShot(BOOL) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetMediaType(const AM_MEDIA_TYPE*) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetConnectedMediaType(AM_MEDIA_TYPE*) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetBufferSamples(BOOL) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentBuffer(LONG*,LONG*) = 0;
    virtual HRESULT STDMETHODCALLTYPE GetCurrentSample(IMediaSample**) = 0;
    virtual HRESULT STDMETHODCALLTYPE SetCallback(Callback*,LONG) = 0;
};

void ok(HRESULT hr,const char* step) {
    if (SUCCEEDED(hr)) return;
    std::ostringstream error;
    error << "WMV " << step << " failed (0x" << std::hex << std::uint32_t(hr) << ')';
    throw std::runtime_error(error.str());
}
struct Apartment {
    Apartment() { ok(CoInitializeEx(nullptr,COINIT_MULTITHREADED),"COM initialization"); }
    ~Apartment() { CoUninitialize(); }
};
void clearType(AM_MEDIA_TYPE& type) {
    CoTaskMemFree(type.pbFormat);
    if (type.pUnk) type.pUnk->Release();
}
struct Negotiated {
    AM_MEDIA_TYPE type{};
    ~Negotiated() { clearType(type); }
};
Guid id(const GUID& guid) {
    Guid value{};
    static_assert(sizeof(guid)==sizeof(value));
    std::memcpy(value.data(),&guid,sizeof(guid));
    return value;
}
ComPtr<IBaseFilter> add(IGraphBuilder* graph,const GUID& cls,const wchar_t* name) {
    ComPtr<IBaseFilter> filter;
    ok(CoCreateInstance(cls,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&filter)),"filter creation");
    ok(graph->AddFilter(filter.Get(),name),"add filter");
    return filter;
}
ComPtr<IPin> pin(IBaseFilter* filter,PIN_DIRECTION direction,bool wantVideo=false) {
    ComPtr<IEnumPins> list;
    ok(filter->EnumPins(&list),"pin list");
    ComPtr<IPin> next;
    while (list->Next(1,next.ReleaseAndGetAddressOf(),nullptr)==S_OK) {
        PIN_DIRECTION value{};
        ok(next->QueryDirection(&value),"pin direction");
        if (value!=direction) continue;
        if (!wantVideo) return next;
        ComPtr<IEnumMediaTypes> types;
        ok(next->EnumMediaTypes(&types),"pin formats");
        AM_MEDIA_TYPE* mt=nullptr;
        while (types->Next(1,&mt,nullptr)==S_OK) {
            const bool matched=id(mt->majortype)==video;
            clearType(*mt);
            CoTaskMemFree(mt);
            if (matched) return next;
        }
    }
    throw std::runtime_error("WMV missing video pin");
}

struct Collector final : Callback {
    std::atomic<ULONG> refs{1};
    std::mutex lock;
    std::condition_variable changed;
    Size dimensions{};
    std::array<std::shared_ptr<std::vector<Byte>>,Source::poolSize> pool;
    std::atomic<std::size_t> reserved{0};
    Sample pending;
    std::int64_t previous=-1, lastStop=0;
    bool cancelled=false;
    std::size_t stride=0, bytes=0;
    std::int64_t nominal=0;
    bool topDown=false;
    const char* error=nullptr;

    ULONG STDMETHODCALLTYPE AddRef() override { return ++refs; }
    ULONG STDMETHODCALLTYPE Release() override {
        const auto n=--refs;
        if (!n) delete this;
        return n;
    }
    HRESULT STDMETHODCALLTYPE QueryInterface(REFIID iid,void** out) override {
        if (!out) return E_POINTER;
        *out=nullptr;
        if (iid!=IID_IUnknown && iid!=callbackId) return E_NOINTERFACE;
        *out=static_cast<Callback*>(this);
        AddRef();
        return S_OK;
    }
    HRESULT STDMETHODCALLTYPE BufferCB(double,BYTE*,LONG) override { return E_NOTIMPL; }
    void configure(const AM_MEDIA_TYPE& t) {
        const Type type{id(t.majortype),id(t.subtype),id(t.formattype)};
        check(!Type::inspect(&type),"WMV did not negotiate VideoInfo RGB24");
        check(t.pbFormat && t.cbFormat>=sizeof(VIDEOINFOHEADER),"WMV missing format block");
        VIDEOINFOHEADER h{};
        std::memcpy(&h,t.pbFormat,sizeof(h));
        const auto& b=h.bmiHeader;
        check(b.biPlanes==1 && b.biBitCount==24 && b.biCompression==BI_RGB &&
              b.biHeight>=-4096 && b.biHeight<=4096,"WMV bitmap format");
        topDown=b.biHeight<0;
        dimensions={int(b.biWidth),int(topDown?-b.biHeight:b.biHeight)};
        render::MovieFrame frame{dimensions};
        stride=frame.sourcePitch();
        bytes=frame.sampleBytes();
        nominal=h.AvgTimePerFrame;
    }
    HRESULT fail(const char* message) {
        error=message;
        changed.notify_all();
        return E_FAIL;
    }
    void cancel() {
        std::lock_guard<std::mutex> guard(lock);
        cancelled=true;
        changed.notify_all();
    }
    HRESULT STDMETHODCALLTYPE SampleCB(double,IMediaSample* sample) override {
        try {
            std::unique_lock<std::mutex> guard(lock);
            changed.wait(guard,[&] { return cancelled || !pending.data; });
            if (cancelled) return S_FALSE;
            if (error) return E_FAIL;
            if (!sample) return fail("WMV missing sample");
            if (sample->IsPreroll()==S_OK) return S_OK;
            BYTE* data=nullptr;
            REFERENCE_TIME start=0, stop=0;
            if (FAILED(sample->GetPointer(&data)) || !data ||
                sample->GetActualDataLength()!=static_cast<LONG>(bytes)) return fail("WMV sample length");
            const HRESULT hr=sample->GetTime(&start,&stop);
            if (FAILED(hr) || start<0 || start>=Source::limit || start<=previous)
                return fail("WMV sample timestamps");
            if (hr!=S_OK || stop<=start) {
                if (nominal<=0 || nominal>100000000) return fail("WMV sample duration");
                stop=start+nominal;
            }
            if (stop>Source::limit) return fail("WMV sample duration");
            auto slot=std::find_if(pool.begin(),pool.end(),[](const auto& b) {
                return !b || b.use_count()==1;
            });
            if (slot==pool.end()) return fail("WMV frame pool exhausted");
            if (!*slot) {
                *slot=std::make_shared<std::vector<Byte>>(bytes);
                reserved+=bytes;
            }
            auto* out=(*slot)->data();
            if (!topDown) std::memcpy(out,data,bytes);
            else for (int y=0;y<dimensions.height;++y)
                std::memcpy(out+y*stride,data+bytes-(y+1)*stride,stride);
            pending={start,*slot};
            previous=start;
            lastStop=stop;
            changed.notify_all();
            return S_OK;
        } catch (...) {
            std::lock_guard<std::mutex> guard(lock);
            return fail("WMV sample allocation");
        }
    }
};

class Video final : public Source {
    Apartment com;
    ComPtr<IGraphBuilder> graph;
    ComPtr<Grabber> grabber;
    ComPtr<IMediaControl> control;
    ComPtr<IMediaEvent> events;
    ComPtr<IMediaPosition> position;
    ComPtr<Collector> sink;
    LONGLONG length=0;
    bool eos=false;
    void poll() {
        LONG code;
        LONG_PTR a,b;
        while (events->GetEvent(&code,&a,&b,0)==S_OK) {
            events->FreeEventParams(code,a,b);
            if (code==EC_COMPLETE) eos=true;
            if (code==EC_ERRORABORT || code==EC_USERABORT)
                throw std::runtime_error("WMV graph aborted");
        }
    }
    void shutdown() noexcept {
        // Unblock a producer waiting for a free slot before Stop joins it.
        if (sink) sink->cancel();
        if (control) control->Stop();
        if (grabber) grabber->SetCallback(nullptr,0);
    }
public:
    void start(const std::filesystem::path& local) {
        ok(CoCreateInstance(CLSID_FilterGraph,nullptr,CLSCTX_INPROC_SERVER,IID_PPV_ARGS(&graph)),"graph");
        auto reader=add(graph.Get(),CLSID_WMAsfReader,L"WMV source");
        ComPtr<IFileSourceFilter> file;
        ok(reader.As(&file),"file interface");
        ok(file->Load(local.c_str(),nullptr),"read local stream");
        auto filter=add(graph.Get(),grabberClass,L"RGB24 samples");
        ok(filter->QueryInterface(grabberId,reinterpret_cast<void**>(grabber.GetAddressOf())),"sample interface");
        AM_MEDIA_TYPE desired{};
        desired.majortype=MEDIATYPE_Video;
        desired.subtype=MEDIASUBTYPE_RGB24;
        desired.formattype=FORMAT_VideoInfo;
        ok(grabber->SetMediaType(&desired),"request RGB24");
        auto endpoint=add(graph.Get(),nullClass,L"Video discard");
        ok(graph->Connect(pin(reader.Get(),PINDIR_OUTPUT,true).Get(),pin(filter.Get(),PINDIR_INPUT).Get()),"video decode");
        ok(graph->ConnectDirect(pin(filter.Get(),PINDIR_OUTPUT).Get(),pin(endpoint.Get(),PINDIR_INPUT).Get(),nullptr),
           "video sink");
        Negotiated media;
        ok(grabber->GetConnectedMediaType(&media.type),"read negotiated format");
        sink.Attach(new Collector());
        sink->configure(media.type);
        ComPtr<IMediaFilter> clock;
        ok(graph.As(&control),"control interface");
        ok(graph->QueryInterface(IID_IMediaEvent,reinterpret_cast<void**>(events.GetAddressOf())),"event interface");
        ok(graph->QueryInterface(IID_IMediaPosition,reinterpret_cast<void**>(position.GetAddressOf())),"position interface");
        ok(graph.As(&clock),"clock interface");
        ok(clock->SetSyncSource(nullptr),"offline clock");
        ComPtr<IMediaSeeking> seeking;
        if (SUCCEEDED(graph.As(&seeking)) && FAILED(seeking->GetDuration(&length))) length=0;
        ok(grabber->SetCallback(sink.Get(),0),"sample callback");
        ok(control->Run(),"run");
    }
    ~Video() override { shutdown(); }
    Size size() const override { return sink->dimensions; }
    std::size_t storage() const override { return sink->reserved.load(); }
    bool ended() const override { return eos; }
    std::int64_t duration() const override { return length; }
    bool take(std::int64_t through,Sample& out) override {
        const auto until=std::chrono::steady_clock::now()+std::chrono::seconds(30);
        for (;;) {
            std::unique_lock<std::mutex> guard(sink->lock);
            if (sink->error) throw std::runtime_error(sink->error);
            if (sink->pending.data) {
                if (sink->pending.start>through) return false;
                out=std::move(sink->pending);
                sink->changed.notify_all();
                return true;
            }
            if (eos) {
                check(sink->previous>=0,"WMV missing samples");
                // WM ASF may label each 100 ms frame as just 1 ms long.
                if (length<=sink->previous || length>limit) {
                    length=sink->lastStop;
                    if (sink->nominal>0 && sink->nominal<=100000000)
                        length=std::min<std::int64_t>(limit,std::max<std::int64_t>(
                            length,sink->previous+sink->nominal));
                }
                return false;
            }
            check(std::chrono::steady_clock::now()<until,"WMV sample timeout");
            // The graph posts completion independently of the sample callback.
            // Never call COM while holding the producer's mutex.
            if (sink->changed.wait_for(guard,std::chrono::milliseconds(5))==std::cv_status::timeout) {
                guard.unlock();
                poll();
            }
        }
    }
    void rewind() override {
        check(eos,"WMV seek before completion");
        ok(control->Stop(),"stop before seek");
        {
            std::lock_guard<std::mutex> guard(sink->lock);
            check(!sink->pending.data,"WMV seek with pending sample");
            sink->previous=-1;
            sink->lastStop=0;
        }
        poll();
        eos=false;
        ok(position->put_CurrentPosition(0.0),"return to start");
        ok(control->Run(),"repeat");
    }
};
} // namespace

std::filesystem::path localWmv(const std::filesystem::path& path) {
    const auto local=std::filesystem::absolute(path);
    check(local.native().rfind(L"\\\\",0)!=0 && std::filesystem::is_regular_file(local),
          "expected a local WMV file");
    constexpr Guid asf{0x30,0x26,0xb2,0x75,0x8e,0x66,0xcf,0x11,0xa6,0xd9,0,0xaa,0,0x62,0xce,0x6c};
    {
        std::ifstream in(local,std::ios::binary);
        Guid magic{};
        check(in.read(reinterpret_cast<char*>(magic.data()),magic.size()) && magic==asf,"expected WMV/ASF header");
    }
    return local;
}

std::unique_ptr<Source> openWmv(const std::filesystem::path& path) {
    const auto input=localWmv(path);
    auto stream=std::make_unique<Video>();
    stream->start(input);
    return stream;
}
} // namespace fvp::media
