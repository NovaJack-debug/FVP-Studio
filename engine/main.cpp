#include "vm.hpp"
#include "layout.hpp"
#include "glyph.hpp"
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>

using namespace fvp;
namespace fs = std::filesystem;

static_assert(sizeof(Frame) == sizeof(layout32::Frame));
static_assert(sizeof(Value) == sizeof(layout32::Value));
static_assert(sizeof(Primitive) == sizeof(layout32::Primitive));

static std::vector<Byte> load(const fs::path& path) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    check(bool(in), "cannot open input");
    const std::streamoff n = in.tellg();
    check(n >= 17 && n <= (64 << 20), "unsupported input length");
    std::vector<Byte> result(static_cast<std::size_t>(n));
    in.seekg(0);
    check(bool(in.read(reinterpret_cast<char*>(result.data()), n)), "short read");
    return result;
}

template<class... T> static void numbers(T... items) {
    bool first = true;
    std::cout << '[';
    ((std::cout << (std::exchange(first, false) ? "" : ",") << +items), ...);
    std::cout << ']';
}

static void inspect(const Program& p) {
    const auto canvas = originalMode(p.mode);
    std::cout << "{\"mode\":" << unsigned(p.mode) << ",\"canvas\":";
    numbers(canvas.width, canvas.height);
    std::cout << ",\"entry\":" << p.entry << ",\"globals\":" << p.globals
              << ",\"volatile\":" << p.transient << ",\"instructions\":" << p.instructionCount
              << ",\"functions\":" << p.functionCount << ",\"tail_bytes\":" << p.bytes.size() - p.tail
              << ",\"imports\":[";
    for (unsigned i = 0; i < p.imports.size(); ++i) {
        const auto& call = p.syscall(i);
        std::cout << (i ? "," : "") << "{\"id\":" << i << ",\"name\":\"" << call.name
                  << "\",\"arity\":" << call.arity << ",\"handler_rva\":" << call.rva << '}';
    }
    std::cout << "]}\n";
}

static std::vector<Byte> maskBytes(const std::string& digits, int w, int h) {
    check(w > 0 && w <= glyph::glyphStride && h > 0 && h <= glyph::glyphRows,
          "invalid glyph size");
    check(digits.size() == std::size_t(w * h * 16), "expected 16 mask indices per pixel");
    std::vector<Byte> mask(glyph::maskStride * glyph::maskRows);
    for (int y = 0; y < h * 4; ++y)
        for (int x = 0; x < w * 4; ++x) {
            const char c = digits[y * w * 4 + x];
            check(c >= '0' && c <= '3', "mask indices must be 0..3");
            mask[y * glyph::maskStride + x] = Byte(c - '0');
        }
    return mask;
}

static void glyphProbe(std::istream& input) {
    using namespace glyph;
    int w, h, ruby;
    Style s{};
    Target t{};
    Rect& r = t.dirty;
    Palette p{};
    Pixel background;
    std::string mask;
    check(bool(input >> w >> h >> s.body >> s.ruby >> s.mode >> s.bodySpacing >> s.bodyBottom
               >> s.rubySpacing >> s.rubyBottom >> ruby >> t.x >> t.y >> t.width >> t.height
               >> r.left >> r.top >> r.right >> r.bottom >> p[1] >> p[2] >> p[3] >> background >> mask),
          "bad glyph probe");
    check(t.width > 0 && t.width <= 128 && t.height > 0 && t.height <= 128, "bad test surface");
    for (auto n : {t.x, t.y})
        check(n >= -32768 && n <= 32767, "expected 16-bit test coordinate");
    t.pixels.assign(t.width * t.height, background);
    const auto g = reduce(maskBytes(mask, w, h), w, h, p);
    compose(t, s, g, ruby != 0);
    std::cout << "{\"cursor\":";
    numbers(t.x, t.y);
    std::cout << ",\"dirty\":";
    numbers(r.left, r.top, r.right, r.bottom);
    std::cout << ",\"glyph\":[";
    for (int y = 0; y < h; ++y)
        for (int x = 0; x < w; ++x)
            std::cout << (x || y ? "," : "") << g.pixels[y * glyphStride + x];
    std::cout << "],\"pixels\":[";
    for (std::size_t i = 0; i < t.pixels.size(); ++i)
        std::cout << (i ? "," : "") << t.pixels[i];
    std::cout << "]}\n";
}

static int number(std::string_view digits) {
    int value = 0;
    int base = 10;
    if (digits.substr(0, 2) == "0x") {
        base = 16;
        digits.remove_prefix(2);
    }
    const auto end = digits.data() + digits.size();
    const auto result = std::from_chars(digits.data(), end, value, base);
    check(result.ec == std::errc{} && result.ptr == end && value >= 0, "invalid number");
    return value;
}

static Size parseResolution(const std::string& input) {
    const auto pos = input.find('x');
    check(pos != std::string::npos, "expected WIDTHxHEIGHT");
    const Size s{number(input.substr(0, pos)), number(input.substr(pos + 1))};
    check(s.width && s.height, "expected positive dimensions");
    return s;
}

static void display(int raw, const std::vector<Size>& available) {
    check(raw <= 255, "mode out of range");
    Presentation pres;
    pres.select(originalMode(Byte(raw)), available);
    std::cout << "{\"mode\":" << raw << ",\"canvas\":";
    numbers(pres.canvas.width, pres.canvas.height);
    std::cout << ",\"format\":22,\"examined\":" << pres.examined << ",\"matched\":"
              << (pres.matched ? "true" : "false") << ",\"fullscreen_request\":";
    if (pres.matched) numbers(pres.canvas.width, pres.canvas.height, 21);
    else std::cout << "null";
    std::cout << ",\"windowed_request\":[0,0,0]}\n";
}

// Only the affected record, using the order in db/trace.json. No dialogue.
static void effect(const Vm& vm) {
    const auto& host = vm.host;
    const int id = vm.lastIndex;
    const auto name = vm.lastNative->name;
    if (name.substr(0, 4) == "Prim" && id >= 0 && id <= 4095) {
        const auto& p = host.display.primitives[unsigned(id)];
        numbers(p.kind, p.draw, p.flags, p.alpha, p.blend, p.link0c, p.z, p.x, p.y,
                p.width, p.height, p.u, p.v, p.opX, p.opY, p.angle, p.scaleX, p.scaleY,
                p.resource, p.tile, p.text);
    } else if (name.substr(0, 4) == "Text" && id >= 0 && id <= 31) {
        const auto& t = host.display.text[unsigned(id)];
        numbers(t.font, t.size, t.rubyFont, t.rubySize, t.outline, t.rubyOutline, t.shadow,
                t.color, t.edgeColor, t.shadowColor, t.featureA, t.featureB, t.featureC,
                t.spaceX, t.spaceY, t.field5ac, t.field5ae, t.field5b0, t.field5b4,
                t.skip, t.pause, t.speed, t.x, t.y, t.width, t.height, t.allocated, t.lastPrintBytes);
    } else if (name == "WindowMode") {
        const auto& pres = host.display.presentation;
        numbers(pres.request, pres.matched, pres.option80);
    } else if (name == "SaveThumbSize") {
        numbers(host.display.thumbnail.width, host.display.thumbnail.height);
    } else if (name == "ColorSet" && id >= 0 && id <= 255) {
        numbers(host.display.palette[unsigned(id)]);
    } else if ((name == "FlagSet" || name == "FlagGet") && id >= 0 && id < 2048) {
        numbers(host.flags.test(unsigned(id)));
    } else if (name == "ControlMask" || name == "ControlPulse") {
        numbers(host.inputMask, host.pulse);
    } else {
        std::cout << "[]";
    }
}

static void value(Value v) { numbers(unsigned(v.tag), v.bits); }

static void trace(const Vm& vm, Address at) {
    std::cout << "{\"at\":" << at << ",\"op\":" << unsigned(vm.code.bytes[at])
              << ",\"pc\":" << vm.pc << ",\"sp\":" << vm.sp << ",\"bp\":" << vm.bp
              << ",\"yield\":" << int(vm.yielded) << ",\"result\":";
    value(vm.result);
    std::cout << ",\"stack\":[";
    for (unsigned i = 0; i < vm.sp; ++i) {
        if (i) std::cout << ',';
        if (vm.isFrame.test(i)) {
            const Frame f = vm.frames[i];
            numbers(7, f.args, f.locals, f.previous, f.resume);
        } else value(vm.stack[i]);
    }
    std::cout << "],\"globals\":[";
    for (std::size_t i = 0; i < std::min<std::size_t>(8, vm.globals.size()); ++i) {
        if (i) std::cout << ',';
        value(vm.globals[i]);
    }
    std::cout << ']';
    if (vm.lastNative) {
        std::cout << ",\"native\":\"" << vm.lastNative->name << "\",\"index\":"
                  << vm.lastIndex << ",\"effect\":";
        effect(vm);
    }
    std::cout << "}\n";
}

#ifdef _WIN32
int wmain(int argc, wchar_t** argv) {
#else
int main(int argc, char** argv) {
#endif
    try {
        if (argc == 2 && fs::path(argv[1]) == "modes") {
            for (unsigned n = 0; n <= 255; ++n) {
                const Size s = originalMode(Byte(n));
                numbers(n, s.width, s.height);
                std::cout << '\n';
            }
            return 0;
        }
        const fs::path command = argc >= 2 ? fs::path(argv[1]) : fs::path{};
        if (command == "glyph" && argc == 3) {
            const auto mask = maskBytes(fs::path(argv[2]).string(), 1, 1);
            const glyph::Palette colors{0, 0xFFFFFFFF, 0xFF235889, 0x80000000};
            const auto pixel = glyph::averageBlock(mask.data(), glyph::maskStride, colors);
            std::cout << "{\"argb\":" << pixel << ",\"alpha\":" << (pixel >> 24) << "}\n";
            return 0;
        }
        if (command == "glyph-batch" && argc == 2) {
            while (std::cin >> std::ws && !std::cin.eof()) glyphProbe(std::cin);
            return 0;
        }
        if (argc < 3 || (command != "inspect" && command != "trace" && command != "display")
            || (command == "inspect" && argc != 3)) {
            std::cerr << "Usage: fvp-model modes | inspect <file.hcb> | display <mode> [WxH ...]"
                         " | trace <fixture.hcb> [WxH ...] | glyph <16 mask indices>\n";
            return 2;
        }
        std::vector<Size> available;
        for (int i = 3; i < argc; ++i) available.push_back(parseResolution(fs::path(argv[i]).string()));
        if (command == "display") {
            display(number(fs::path(argv[2]).string()), available);
            return 0;
        }
        const Program program(load(fs::path(argv[2])));
        if (command == "inspect") {
            inspect(program);
            return 0;
        }
        auto vm = std::make_unique<Vm>(program);
        vm->host.display.presentation.select(originalMode(program.mode), available);
        for (int i = 0; i < 100000; ++i) {
            const auto at = vm->pc;
            try {
                vm->step();
            } catch (const std::exception& e) {
                std::cerr << "HCB offset " << at << " | ";
                throw;
            }
            trace(*vm, at);
            if (vm->stopped) return 0;
            vm->yielded = false; // resume this one synthetic thread on the next step
        }
        throw std::runtime_error("model step limit reached");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
