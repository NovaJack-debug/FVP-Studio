#pragma once
#include "movie_format.hpp"
#include <filesystem>

namespace fvp::media {
struct Sample {
    std::int64_t start = 0;
    std::shared_ptr<const std::vector<Byte>> data;
};

// The reader may hold a future sample, the last image submitted to D3D and
// the image being prepared. Rendering never keeps a pointer into a COM buffer.
struct Source {
    static constexpr std::int64_t limit = 864000000000LL;
    static constexpr unsigned poolSize = 3;
    virtual ~Source() = default;
    virtual Size size() const = 0;
    virtual bool take(std::int64_t through, Sample& out) = 0;
    virtual bool ended() const = 0;
    virtual std::int64_t duration() const = 0;
    virtual void rewind() = 0;
    virtual std::size_t storage() const = 0;
};
#ifdef _WIN32
std::filesystem::path localWmv(const std::filesystem::path& path);
std::unique_ptr<Source> openWmv(const std::filesystem::path& path);
#else
inline std::filesystem::path localWmv(const std::filesystem::path&) {
    throw std::runtime_error("WMV decoding requires Windows DirectShow");
}
inline std::unique_ptr<Source> openWmv(const std::filesystem::path&) {
    throw std::runtime_error("WMV decoding requires Windows DirectShow");
}
#endif

// Diagnostic export only. The live player uses Source directly.
inline Clip decodeWmv(const std::filesystem::path& path, bool keepPixels) {
    auto input = openWmv(path);
    Clip clip;
    clip.size = input->size();
    Sample sample;
    while (input->take(Source::limit,sample)) {
        check(clip.starts.size() < 1000000,"WMV metadata limit");
        clip.starts.push_back(sample.start);
        if (keepPixels) {
            check(sample.data->size() <= Clip::maxBytes - clip.data.size(),"WMV RGB export limit");
            clip.data.insert(clip.data.end(),sample.data->begin(),sample.data->end());
        }
    }
    check(input->ended() && !clip.starts.empty(),"incomplete WMV input");
    clip.duration = input->duration();
    return clip;
}
} // namespace fvp::media
