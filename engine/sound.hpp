#pragma once
#include "value.hpp"
#include "resources.hpp"
#include "stream.hpp"
#include <functional>

namespace fvp {
// The sink records DirectSound requests in memory. There is no playback
// device or wall clock. Streaming cursors must be supplied explicitly.
struct PcmRequest {
    int status = 0, attenuation = 0;
    unsigned bytes = 0, rate = 0, channels = 0, bits = 0;

    static PcmRequest parse(const std::vector<Byte>& data) {
        auto word = [&](std::size_t i) { return little32(data.data()+i); };
        auto half = [&](std::size_t i) { return data[i] | (unsigned(data[i+1]) << 8); };
        if (data.size() < 12 || word(0) != 0x46464952u || word(8) != 0x45564157u) return {};
        const auto riff = word(4);
        check(riff >= 4 && riff <= data.size()-8, "RIFF extent");
        const auto end = std::size_t(riff) + 8;
        PcmRequest out;
        for (std::size_t i = 12; i < end;) {
            check(end-i >= 8, "short WAVE chunk");
            const auto key = word(i), length = word(i+4);
            i += 8;
            check(length <= end-i, "WAVE chunk extent");
            if (key == 0x20746d66) { // fmt
                check(length >= 16 && half(i) == 1, "expected PCM format");
                out.channels = half(i+2);
                out.rate = word(i+4);
                out.bits = half(i+14);
                check(out.channels && out.rate && out.bits && !(out.bits%8)
                      && half(i+12) == out.channels*(out.bits/8), "PCM sample format");
            } else if (key == 0x61746164) { // data, first occurrence ends the search
                if (!out.channels || !length) return {};
                check(length % (out.channels*(out.bits/8)) == 0, "incomplete PCM frame");
                out.bytes = length;
                return out;
            }
            i += length;
            i += length & 1;
        }
        return {};
    }
};

struct SoundBank {
    struct Channel {
        std::string path;
        bool loaded = false, requested = false;
        unsigned volume = 100, type = 0;
        bool silent = false, repeat = false, suppressed = false;
        bool bufferLoop = false;
        PcmRequest pcm;
        std::unique_ptr<audio::Stream> stream;
        audio::VoiceMemory retained;

        void releaseStream() {
            if (stream) retained = stream->retained();
            stream.reset();
        }
        enum Fade { None, Adjust, Stop } fade = None;
        float current = 0, from = 0, target = 0;
        unsigned elapsed = 0, duration = 0;

        void load(Value name, const Values& values, bool skipping) {
            requested = false;
            releaseStream();
            pcm = {};
            loaded = name.text();
            suppressed = type == 0 && skipping;
            if (loaded) {
                path = values.text(name);
                silent = true;
            } else path.clear();
        }
        void stop(unsigned ticks) {
            requested = false;
            if (!pcm.bytes) return;
            if (!ticks) {
                if (stream) stream->stop();
                pcm.status = 0;
                return;
            }
            if (fade == None) current = float(volume);
            from = current;
            target = 0;
            elapsed = 0;
            duration = ticks;
            fade = Stop;
        }
    };
    std::array<Channel, 256> channels{};
    // Optional memory sink. Notify immediately so another wake or a same-sweep
    // replacement cannot overwrite the block before the observer sees it.
    std::function<void(unsigned, const audio::Stream&)> onTransfer;
    unsigned master = 100;
    std::array<unsigned, 10> levels{};

    SoundBank() { levels.fill(100); }

    static unsigned delay(Value v) { return within(v, 0, 300000) ? v.bits : 0; }

    // The EXE stores intermediate results as single precision. DirectSound
    // expects hundredths of a decibel. The low cutoff is one percent.
    void apply(Channel& c, float volume) const {
        const float mix = float(double(master*levels[c.type])/100.0);
        const float percent = float(double(mix)*volume/100.0);
        if (percent < 1) c.pcm.attenuation = -10000;
        else {
            const float ratio = float(double(std::min(percent, 100.0f))/100.0);
            c.pcm.attenuation = int(float(3000.0 * float(std::log10(double(ratio)))));
        }
    }
    void refresh() {
        for (auto& c : channels)
            if (c.pcm.bytes && c.fade == Channel::None) apply(c, float(c.volume));
    }
    void play(Channel& c, bool loop, unsigned ticks, Resources& resources, std::string_view folder) {
        if (!c.loaded || c.suppressed) return;
        check(resources.enabled(), "sound playback requires a mounted resource");
        auto data = resources.load(c.path, folder);
        c.releaseStream();
        if (data.size() >= 4 && little32(data.data()) == 0x5367674fu) {
            c.stream = std::make_unique<audio::Stream>(std::move(data), loop, c.retained);
            c.stream->start();
            if (onTransfer && c.stream->filled)
                onTransfer(unsigned(&c-channels.data()), *c.stream);
            c.pcm = {0, 0, audio::Stream::capacity, c.stream->rate, c.stream->channels, 16};
        } else c.pcm = PcmRequest::parse(data);
        c.bufferLoop = loop;
        if (c.pcm.bytes) {
            if (ticks) {
                c.fade = Channel::Adjust;
                c.from = 0;
                c.target = float(c.volume);
                c.elapsed = 0;
                c.duration = ticks;
                apply(c, 0);
            } else {
                c.fade = Channel::None;
                apply(c, float(c.volume));
            }
            c.pcm.status = c.stream ? int(c.stream->status) : loop ? 3 : 1;
        }
        c.repeat = loop;
        c.requested = true;
        c.silent = false;
    }
    void setVolume(Channel& c, unsigned value, unsigned ticks) {
        if (c.pcm.bytes) {
            if (ticks && c.fade != Channel::Stop) {
                c.from = c.fade == Channel::None ? float(c.volume) : c.current;
                c.target = float(value);
                c.fade = Channel::Adjust;
                c.elapsed = 0;
                c.duration = ticks;
            } else if (!ticks && c.fade == Channel::None)
                apply(c, float(value));
        }
        c.volume = value;
    }
    void advance(unsigned ticks, const std::vector<audio::Stream::Wake>& wakes = {}) {
        for (const auto& w : wakes) {
            check(w.channel < channels.size(), "invalid stream slot");
            auto& c = channels[w.channel];
            check(bool(c.stream), "expected a streaming voice");
            const auto count = c.stream->filled;
            c.stream->tick(w.play, w.write, w.reply);
            if (onTransfer && c.stream->filled != count) onTransfer(w.channel, *c.stream);
            c.pcm.status = int(c.stream->status);
        }
        for (auto& c : channels) {
            if (c.fade == Channel::None || !c.pcm.bytes) continue;
            c.elapsed += ticks;
            if (c.elapsed >= c.duration) {
                c.current = c.target;
                apply(c, c.target);
                if (c.fade == Channel::Stop) {
                    if (c.stream) c.stream->stop();
                    c.pcm.status = 0;
                }
                c.fade = Channel::None;
            } else {
                const long double origin = c.from;
                c.current = float(origin + (c.target-origin)*c.elapsed/c.duration);
                apply(c, c.current);
            }
        }
    }
    Value invoke(const Native& fn, const Value* a, const Values& values,
                 Resources& resources, std::string_view folder, bool skipping) {
        const auto api = fn.api;
        if (api == Api::SoundMasterVol) {
            if (within(a[0], 0, 100)) { master = a[0].bits; refresh(); }
            return {};
        }
        if (api == Api::SoundTypeVol) {
            if (within(a[0], 0, 9) && within(a[1], 0, 100)) {
                levels[a[0].bits] = a[1].bits;
                refresh();
            }
            return {};
        }
        const bool audio = fn.name.substr(0, 5) == "Audio";
        if (!within(a[0], 0, audio ? 3 : 255)) return {};
        auto& c = channels[a[0].bits + (audio ? 36 : 0)];
        switch (api) {
        case Api::SoundLoad: case Api::AudioLoad:
            c.load(a[1], values, skipping);
            break;
        case Api::SoundPlay: case Api::AudioPlay:
            play(c, !a[1].is(Tag::Nil), audio ? 0 : delay(a[2]), resources, folder);
            break;
        case Api::AudioState: return Value::boolean(c.pcm.status & 1);
        case Api::SoundStop: case Api::AudioStop: c.stop(delay(a[1])); break;
        case Api::SoundSilentOn: case Api::AudioSilentOn: c.silent = true; break;
        case Api::SoundType: case Api::AudioType:
            if (within(a[1], 0, 9)) c.type = a[1].bits;
            break;
        case Api::SoundVol: case Api::AudioVol:
            if (within(a[1], 0, 100)) setVolume(c, a[1].bits, delay(a[2]));
            break;
        default: throw std::runtime_error("unknown sound request");
        }
        return {};
    }
};
} // namespace fvp
