#pragma once
#include "context.hpp"

// System data is separate from numbered slots. Counts come from the HCB.
// A lossless structural parse does not imply that the data can initialize a VM.
namespace fvp::settings {
using slot::Bytes;
using slot::U32;

struct File {
    std::vector<slot::Cell> system;
    Byte fullscreen = 0, option = 1;
    U32 left = 0, top = 0;
    Byte cursor = 0, exitPrompt = 1;
    U32 width = 96, height = 72;
    Bytes readBits;
    slot::Block<256> flags{};
    U32 font = 0xffffffff;
    slot::String name;

    void fields(slot::Codec& io, unsigned count) {
        io.mark("system_globals");
        io.count(system, count, 8, 32767);
        io.mark("window");
        io(fullscreen, option, left, top, cursor, exitPrompt);
        io.mark("thumbnail");
        io(width, height);
        io.mark("read_text");
        io.count(readBits, Host::readBytes, 1, Host::readBytes);
        io.mark("flags");
        io(flags);
        io.mark("font");
        io(font, name);
        io.finish();
    }
    static File read(const Bytes& bytes, unsigned count, slot::Positions* positions = nullptr) {
        File f;
        slot::Codec io(&bytes);
        f.fields(io, count);
        if (positions) *positions = std::move(io.positions);
        return f;
    }
    Bytes encode(unsigned count) {
        slot::Codec io;
        fields(io, count);
        return std::move(io.output);
    }

    static int signedWord(U32 v) { return Value{Tag::Int, v}.integer(); }
    static void selectFont(Host& host, U32 id, std::string requested) {
        // The player chooses its built-in CP932 face for -1. For any other
        // number, even a valid one, it searches the current list by name.
        if (id == 0xffffffff) requested = "\x82\x6c\x82\x72 \x83\x53\x83\x56\x83\x62\x83\x4e";
        host.fonts.requested = std::move(requested);
        host.display.selectedFont = host.fonts.lookup();
    }
    static void coldStart(Host& host) {
        host.display.presentation.request = 0;
        host.display.presentation.option80 = true;
        host.platform.hasPlacement = false;
        host.exitPrompt = true;
        selectFont(host, 0xffffffff, {});
    }
    static void initializeWindow(Host& host) {
        // 0x4434d0 runs after the settings reader and before the display
        // receives the startup request. Three saved values are overwritten.
        host.display.presentation.option80 = true;
        host.exitPrompt = true;
        host.input.visible = true;
        host.input.shape = 1;
    }
    void apply(const Program& code, std::vector<Value>& globals, Host& host) const {
        check(system.size() == code.transient && code.globals + system.size() == globals.size(),
              "system global count mismatch");
        // No object pools or script identity accompany this file. Only
        // scalar synthetic globals are activated by the model.
        for (const auto& v : system)
            check(Byte(v.tag) <= Byte(Tag::Float), "non-scalar system global");
        check(width >= 20 && width <= 200 && height >= 15 && height <= 150,
              "unsupported system thumbnail");
        for (unsigned i = 0; i < system.size(); ++i)
            globals[code.globals+i] = {Tag(Byte(system[i].tag)), system[i].bits};
        host.display.presentation.request = fullscreen ? 1 : 0;
        host.display.presentation.option80 = option != 0;
        host.platform.hasPlacement = true;
        host.platform.windowLeft = signedWord(left);
        host.platform.windowTop = signedWord(top);
        if (cursor <= 3) host.input.shape = cursor;
        host.exitPrompt = exitPrompt != 0;
        host.display.thumbnail = {int(width), int(height)};
        host.readBits = readBits;
        for (unsigned i = 0; i < host.flags.size(); ++i)
            host.flags[i] = (flags[i >> 3] >> (i & 7)) & 1;
        selectFont(host, font, name.text());
    }
    static Bytes capture(const Program& code, const std::vector<Value>& globals, const Host& host) {
        File f;
        for (unsigned i = 0; i < code.transient; ++i) {
            const auto& v = globals.at(code.globals+i);
            f.system.push_back({U32(v.tag), v.bits});
        }
        f.fullscreen = host.display.presentation.request != 0;
        f.option = host.display.presentation.option80;
        f.left = U32(host.platform.windowLeft);
        f.top = U32(host.platform.windowTop);
        f.cursor = Byte(host.input.shape);
        f.exitPrompt = host.exitPrompt;
        f.width = U32(host.display.thumbnail.width);
        f.height = U32(host.display.thumbnail.height);
        f.readBits = host.readBits;
        if (f.readBits.empty()) f.readBits.resize(Host::readBytes);
        for (unsigned i = 0; i < host.flags.size(); ++i)
            if (host.flags[i]) f.flags[i >> 3] |= Byte(1u << (i & 7));
        f.font = U32(host.display.selectedFont);
        const auto& face = host.fonts.requested;
        if (!face.empty()) {
            f.name.data.assign(face.begin(), face.end());
            f.name.data.push_back(0);
        }
        return f.encode(code.transient);
    }
};
} // namespace fvp::settings
