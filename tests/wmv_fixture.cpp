// Produce a short, silent WMV3 fixture with moving columns. Only writes a
// new output path; no input file, recording device or audio track is used.
#define NOMINMAX
#include <windows.h>
#include <mfapi.h>
#include <mfidl.h>
#include <mfreadwrite.h>
#include <wrl/client.h>
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <stdexcept>

namespace {
using Microsoft::WRL::ComPtr;
constexpr unsigned rate=10;
unsigned width=160, height=96, count=12;
constexpr LONGLONG ticks=10000000/rate;
void ok(HRESULT hr, const char* stage) {
    if (SUCCEEDED(hr)) return;
    std::fprintf(stderr,"%s: 0x%08lX\n",stage,static_cast<unsigned long>(hr));
    throw std::runtime_error("WMV fixture");
}
ComPtr<IMFMediaType> format(const GUID& type) {
    ComPtr<IMFMediaType> f;
    ok(MFCreateMediaType(&f),"media type");
    ok(f->SetGUID(MF_MT_MAJOR_TYPE,MFMediaType_Video),"video");
    ok(f->SetGUID(MF_MT_SUBTYPE,type),"subtype");
    ok(f->SetUINT32(MF_MT_INTERLACE_MODE,MFVideoInterlace_Progressive),"progressive");
    ok(MFSetAttributeSize(f.Get(),MF_MT_FRAME_SIZE,width,height),"size");
    ok(MFSetAttributeRatio(f.Get(),MF_MT_FRAME_RATE,rate,1),"frame rate");
    ok(MFSetAttributeRatio(f.Get(),MF_MT_PIXEL_ASPECT_RATIO,1,1),"aspect");
    return f;
}
void encode(const wchar_t* name) {
    const unsigned bytes=width*height*3/2;
    ComPtr<IMFSinkWriter> writer;
    ok(MFCreateSinkWriterFromURL(name,nullptr,nullptr,&writer),"WMV writer");
    auto output = format(MFVideoFormat_WMV3);
    ok(output->SetUINT32(MF_MT_AVG_BITRATE,width>1280 ? 8000000 : width==1280 ? 3000000 : 600000),"bit rate");
    DWORD index=0;
    ok(writer->AddStream(output.Get(),&index),"video stream");
    auto input = format(MFVideoFormat_NV12);
    ok(writer->SetInputMediaType(index,input.Get(),nullptr),"NV12 input");
    ok(writer->BeginWriting(),"begin");
    for (unsigned i=0;i<count;++i) {
        ComPtr<IMFMediaBuffer> buffer;
        ok(MFCreateMemoryBuffer(bytes,&buffer),"memory");
        BYTE* p = nullptr;
        ok(buffer->Lock(&p,nullptr,nullptr),"lock");
        for (unsigned y=0;y<height;++y)
            for (unsigned x=0;x<width;++x)
                p[y*width+x] = BYTE(x/(width/10)==i%10 ? 215 : y<height/2 ? 55 : 118);
        auto* uv = p+width*height;
        for (unsigned j=0;j<width*height/2;j+=2) {
            uv[j]=BYTE(i>=10 ? 88 : 155);
            uv[j+1]=BYTE(i>=10 ? 152 : 108);
        }
        ok(buffer->Unlock(),"unlock");
        ok(buffer->SetCurrentLength(bytes),"buffer size");
        ComPtr<IMFSample> sample;
        ok(MFCreateSample(&sample),"sample");
        ok(sample->AddBuffer(buffer.Get()),"sample data");
        ok(sample->SetSampleTime(i*ticks),"time");
        ok(sample->SetSampleDuration(ticks),"duration");
        ok(writer->WriteSample(index,sample.Get()),"encode");
    }
    ok(writer->Finalize(),"close");
}
}

int wmain(int argc,wchar_t** argv) {
    if (argc==3) {
        const std::wstring mode(argv[2]);
        if (mode==L"long") { width=1280; height=720; count=48; }
        else if (mode==L"uhd") { width=3840; height=2160; count=6; }
        else return 2;
    }
    if ((argc!=2 && argc!=3) || std::filesystem::path(argv[1]).extension()!=L".wmv" ||
        std::filesystem::exists(argv[1])) {
        std::fprintf(stderr,"use a new .wmv output path [long|uhd]\n");
        return 2;
    }
    try {
        ok(CoInitializeEx(nullptr,COINIT_MULTITHREADED),"CoInitialize");
        ok(MFStartup(MF_VERSION),"MFStartup");
        encode(argv[1]);
        ok(MFShutdown(),"MFShutdown");
        CoUninitialize();
        std::printf("%u x %u, %u frames, %u fps, silent\n",width,height,count,rate);
        return 0;
    } catch (const std::exception&) {
        return 1;
    }
}
