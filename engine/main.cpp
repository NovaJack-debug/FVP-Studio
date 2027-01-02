#include "vm.hpp"
#include "references.hpp"
#include "thread_pair.hpp"
#include "thread_routes.hpp"
#include "layout.hpp"
#include "glyph.hpp"
#include "text_layer.hpp"
#include "render_io.hpp"
#include "presenter.hpp"
#include "hd_scene.hpp"
#include "device.hpp"
#include "window_pump.hpp"
#include "scene_assets.hpp"
#include "player.hpp"
#include "wmv.hpp"
#include <cstdio>
#ifdef _WIN32
#include <fcntl.h>
#include <io.h>
#else
#include <unistd.h>
#endif
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <memory>
#include <sstream>

using namespace fvp;
namespace fs = std::filesystem;

static_assert(sizeof(Frame) == sizeof(layout32::Frame));
static_assert(sizeof(Value) == sizeof(layout32::Value));
static_assert(sizeof(Primitive) == sizeof(layout32::Primitive));

static std::vector<Byte> load(const fs::path& path, std::streamoff limit = 64 << 20,
                              std::streamoff minimum = 17) {
    std::ifstream in(path, std::ios::binary | std::ios::ate);
    check(bool(in), "cannot open input");
    const std::streamoff n = in.tellg();
    check(n >= minimum && n <= limit, "unsupported input length");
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
    if (!p.declarations.empty()) {
        std::cout << "],\"declarations\":{\"records\":[";
        for (std::size_t i = 0; i < p.declarations.size(); ++i) {
            const auto& d = p.declarations[i];
            std::cout << (i ? ",[" : "[") << d.nameAt << ',' << d.bytes << ','
                      << d.tag << ',' << d.word << ']';
        }
        std::cout << "],\"order\":[";
        for (std::size_t i = 0; i < p.nameOrder.size(); ++i)
            std::cout << (i ? "," : "") << p.nameOrder[i];
        std::cout << "]}";
    } else std::cout << ']';
    std::cout << "}\n";
}

static std::vector<Byte> parseMaskBytes(const std::string& digits, int w, int h) {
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
    const auto g = reduce(parseMaskBytes(mask, w, h), w, h, p);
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

static unsigned fontCharset(const fs::path& arg) {
    const int value = number(arg.string());
    check(value == 128 || value == 134, "expected 128 or 134");
    return unsigned(value);
}

static std::vector<FontRecord> fontRecords(std::istream& in) {
    auto decode = [](std::string_view hex) {
        std::string bytes;
        if (hex == "-") return bytes;
        check(hex.size() <= 62 && hex.size() % 2 == 0, "invalid font field length");
        for (std::size_t i = 0; i < hex.size(); i += 2) {
            unsigned b = 0;
            const char* p = hex.data()+i;
            const auto r = std::from_chars(p, p+2, b, 16);
            check(r.ec == std::errc{} && r.ptr == p+2 && b, "invalid font field");
            bytes.push_back(char(b));
        }
        return bytes;
    };
    std::vector<FontRecord> records;
    std::string line;
    while (std::getline(in, line)) {
        check(records.size() < Fonts::maximum && line.size() <= 160, "font input limit");
        std::istringstream row(line);
        std::string type, cs, face, script, extra;
        check((row >> type >> cs >> face >> script) && !(row >> extra), "expected type charset face script");
        records.push_back({decode(face), decode(script), unsigned(number(type)), unsigned(number(cs))});
    }
    check(in.eof(), "font input failure");
    return records;
}

static void fontList(unsigned charset, bool system) {
    auto records = system ? systemFonts(charset) : fontRecords(std::cin);
    Fonts fonts;
    fonts.enumerate(records);
    // No system names or glyphs are emitted by this command.
    std::cout << "{\"charset\":" << charset << ",\"records\":" << records.size();
    const auto list = [](const char* name, const std::vector<unsigned>& data) {
        std::cout << ",\"" << name << "\":[";
        for (unsigned i = 0; i < data.size(); ++i) std::cout << (i ? "," : "") << data[i];
        std::cout << ']';
    };
    list("accepted", fonts.accepted);
    list("growth", fonts.growth);
    std::cout << ",\"lookup\":[";
    for (int i = 1; i <= 5; ++i) std::cout << (i == 1 ? "" : ",") << fonts.select(-i);
    std::cout << "]}\n";
}

struct TextOptions {
    TextEncoding encoding;
    bool supplied = false, gdi = false, havePage = false;
    std::vector<FontRecord> records;
    void add(const fs::path& option, const fs::path& value) {
        check(!supplied, "choose one font catalog");
        supplied = true;
        if (option == "--system-fonts") records = systemFonts(fontCharset(value));
        else {
            std::ifstream in(value, std::ios::binary | std::ios::ate);
            check(in && in.tellg() >= 0 && in.tellg() <= (1 << 20), "cannot read catalog");
            in.seekg(0);
            records = fontRecords(in);
        }
    }
    void apply(Host& host) const {
        host.typeset.encoding = encoding;
        host.typeset.includeWords = havePage;
        check(!gdi || supplied, "--gdi requires a catalog");
        if (!supplied) return;
        auto& t = host.typeset;
        check(!t.font, "cannot combine a fixed family and a catalog");
        t.gdi = gdi;
        t.fonts.enumerate(records);
        host.display.fontCount = int(t.fonts.names.size());
        host.display.selectedFont = t.fonts.lookup();
    }
};

static int coordinate(std::string_view digits) {
    int result = 0;
    const auto end = digits.data() + digits.size();
    const auto parsed = std::from_chars(digits.data(), end, result);
    check(parsed.ec == std::errc{} && parsed.ptr == end, "invalid window coordinate");
    return result;
}

static Size parseResolution(const std::string& input) {
    const auto pos = input.find('x');
    check(pos != std::string::npos, "expected WIDTHxHEIGHT");
    const Size s{number(input.substr(0, pos)), number(input.substr(pos + 1))};
    check(s.width && s.height, "expected positive dimensions");
    return s;
}

static Sample readSample(std::istream& in);

static void emitBinary(const slot::Bytes& bytes) {
#ifdef _WIN32
    check(!_isatty(_fileno(stdout)), "redirect binary output to a pipe");
    check(_setmode(_fileno(stdout), _O_BINARY) != -1, "cannot set binary output");
#else
    check(!isatty(fileno(stdout)), "redirect binary output to a pipe");
#endif
    std::cout.write(reinterpret_cast<const char*>(bytes.data()), std::streamsize(bytes.size()));
    check(bool(std::cout.flush()), "short binary write");
}

static void inspectSettings(const slot::Bytes& bytes, unsigned count, bool binary) {
    slot::Positions sections;
    auto file = settings::File::read(bytes, count, &sections);
    const auto rebuilt = file.encode(count);
    check(rebuilt == bytes, "settings round trip changed bytes");
    if (binary) return emitBinary(rebuilt);
    const auto bits = [](const auto& data) {
        unsigned n = 0;
        for (unsigned b : data) for (; b; b &= b-1) ++n;
        return n;
    };
    std::cout << "{\"bytes\":" << bytes.size() << ",\"round_trip\":true,\"system_globals\":" << count
              << ",\"startup_mode\":" << int(file.fullscreen != 0)
              << ",\"window_option\":" << int(file.option != 0)
              << ",\"origin\":[" << file.signedWord(file.left) << ',' << file.signedWord(file.top)
              << "],\"cursor\":" << unsigned(file.cursor) << ",\"exit_prompt\":" << int(file.exitPrompt != 0)
              << ",\"thumbnail\":[" << file.width << ',' << file.height << "],\"read_count\":"
              << bits(file.readBits) << ",\"flag_count\":" << bits(file.flags)
              << ",\"font_index\":" << file.signedWord(file.font)
              << ",\"font_bytes\":" << file.name.data.size() << ",\"sections\":{";
    bool first = true;
    for (const auto& s : sections) {
        if (!std::exchange(first, false)) std::cout << ',';
        std::cout << '"' << s.first << "\":" << s.second;
    }
    std::cout << "}}\n";
}

static void inspectSlot(const slot::Bytes& bytes, Size thumb, unsigned globals, bool binary) {
    slot::Positions before, after;
    auto image = slot::File::read(bytes, thumb, globals, &before);
    auto rebuilt = image->encode(thumb, globals, &after);
    check(before.size() == after.size() && std::equal(before.begin(), before.end(), after.begin(),
          [](const auto& l, const auto& r) {
              return l.second == r.second && std::string_view(l.first) == r.first;
          }) && rebuilt == bytes, "slot round trip changed bytes or layout");
    if (binary) return emitBinary(rebuilt);
    // The report deliberately omits dialogue, filenames, pixels and stack values.
    const auto& s = *image;
    std::cout << "{\"bytes\":" << bytes.size() << ",\"round_trip\":true,\"label_bytes\":";
    numbers(s.labels[0].size(), s.labels[1].size(), s.labels[2].size());
    std::cout << ",\"thumb\":";
    numbers(thumb.width, thumb.height);
    std::cout << ",\"globals\":" << s.globals.size() << ",\"cursor\":" << s.cursor
              << ",\"strings\":" << s.strings.used << ",\"tables\":" << s.tables.used
              << ",\"history\":" << s.historyCount << ",\"gaiji\":" << s.gaiji.size();
    const auto count = [](const auto& bank, auto flag) {
        return std::count_if(bank.begin(), bank.end(), [flag](const auto& v){ return v.*flag != 0; });
    };
    std::cout << ",\"graphs\":" << count(s.graphs, &slot::Graph::ready)
              << ",\"parts\":" << count(s.parts, &slot::Part::active)
              << ",\"text\":" << count(s.text, &slot::Text::allocated)
              << ",\"movie\":" << +s.movie.active << ",\"sounds\":" << count(s.sound, &slot::Sound::loaded)
              << ",\"tracks\":";
    numbers(s.partTracks.used, s.alpha.used, s.frames.used, s.position.used, s.rotation.used,
            s.scale.used, s.depth.used, s.lips.used, s.cameraTrack.curve);
    std::cout << ",\"threads\":[";
    bool first = true;
    for (unsigned i = 0; i < s.tasks.size(); ++i) {
        const auto& t = s.tasks[i];
        if (!t.state) continue;
        if (!std::exchange(first, false)) std::cout << ',';
        numbers(i, t.state, t.pc, t.sp, t.bp, t.yielded);
    }
    std::cout << "],\"positions\":{";
    first = true;
    for (const auto& entry : before)
        std::cout << (std::exchange(first, false) ? "\"" : ",\"") << entry.first << "\":" << entry.second;
    std::cout << "}}\n";
}

static LoadTiming loadTiming(std::string_view text) {
    LoadTiming timing;
    const auto slash = text.find('/');
    check(slash != text.npos, "provide both load phases");
    for (unsigned i = 0; i < 2; ++i) {
        auto list = i ? text.substr(slash + 1) : text.substr(0, slash);
        auto& samples = timing.phases[i];
        for (;;) {
            check(samples.size() < 256, "too many load frames");
            const auto comma = list.find(',');
            const auto token = list.substr(0, comma);
            samples.push_back(token == "s" ? -1 : number(token));
            if (comma == list.npos) break;
            list.remove_prefix(comma + 1);
        }
    }
    return timing;
}

static void scene(const Program& code, Size monitor, const std::vector<std::string>& args,
                  Images images, Images sheets, Resources resources, Movie movie, bool sequence,
                  const TextOptions& textOptions) {
    render::Request req;
    req.canvas = originalMode(code.mode);
    req.monitor = monitor;
    std::vector<render::Binding> bindings;
    std::bitset<4096> declared;
    bool pendingMovie = false;
    int hdPass = 0, watchLayer = -1;
    auto edits = GraphCapture::Layout;
    bool d3d9 = false;
    int bitmap = 0, previewBitmap = 0;
    std::string family;
    LoadTiming timing;
    for (const auto& arg : args) {
        if (arg == "studio") {
            if (code.mode == 16) req.canvas = {2560, 1440};
            if (code.mode == 17) req.canvas = {3840, 2160};
        } else if (arg == "fit-2x" || arg == "align-2x") {
            check(!hdPass, "choose one 2x output pass");
            hdPass = arg == "align-2x" ? 2 : 1;
        } else if (arg.substr(0,5) == "font=") {
            check(family.empty() && arg.size() > 5, "expected one font family");
            family = arg.substr(5);
        } else if (arg == "--d3d9") {
            check(!d3d9, "duplicate renderer");
            d3d9 = true;
        } else if (arg.substr(0,6) == "--bmp=") {
            check(!bitmap, "choose a single capture");
            bitmap = number(arg.substr(6));
            check(bitmap > 0 && bitmap <= 100000, "expected a 1-based presentation number");
        } else if (arg.substr(0,14) == "--preview-bmp=") {
            check(!previewBitmap, "choose a single preview");
            previewBitmap = number(arg.substr(14));
            check(previewBitmap > 0 && previewBitmap <= 100000, "expected a 1-based preview number");
        } else if (arg == "--uhd-preview") {
            check(!req.uhdPreview, "duplicate preview option");
            req.uhdPreview = true;
        } else if (arg.substr(0,14) == "--watch-layer=") {
            check(watchLayer < 0, "choose one layer to watch");
            watchLayer = number(arg.substr(14));
            check(watchLayer < 4096, "layer index out of bounds");
        } else if (arg == "--graph-updates" || arg == "--graph-pixels") {
            check(edits == GraphCapture::Layout, "choose one Graph detail level");
            edits = arg == "--graph-pixels" ? GraphCapture::Pixels : GraphCapture::Summary;
        } else if (arg == "center-zero") {
            req.center.accept(0);
        } else if (arg == "preview") {
            req.preview = true;
        } else if (arg.substr(0, 6) == "movie=") {
            req.movie.size = parseResolution(arg.substr(6));
            (void)req.movie.sourcePitch();
        } else if (arg.substr(0, 5) == "caps=") {
            req.movie.caps = unsigned(number(arg.substr(5)));
            req.square = (req.movie.caps & 0x20) != 0;
        } else if (arg == "movie-sample") {
            req.movie.upload = true;
        } else if (arg == "movie-pending") {
            pendingMovie = true;
        } else if (arg.substr(0, 10) == "load-loop=") {
            check(sequence && !timing.enabled(), "one load-loop allowed in sequence");
            timing = loadTiming(arg.substr(10));
        } else if (arg.substr(0, 6) == "ticks=") {
            check(!sequence, "sequence takes time from frame samples");
            req.ticks = number(arg.substr(6));
        } else if (arg.substr(0, 5) == "mask=") {
            req.mask = parseResolution(arg.substr(5));
        } else {
            const auto split = arg.find('=');
            check(split != std::string::npos, "expected SLOT=WIDTHxHEIGHT");
            const int slot = number(arg.substr(0, split));
            check(slot <= 4095 && !declared.test(slot), "invalid or duplicate Graph slot");
            declared.set(slot);
            bindings.push_back({slot, parseResolution(arg.substr(split + 1))});
        }
    }
    check(d3d9 || !bitmap, "--bmp needs --d3d9");
    check(d3d9 || !previewBitmap, "--preview-bmp needs --d3d9");
    check(!bitmap || !previewBitmap, "choose one picture to capture");
    check(hdPass || !req.uhdPreview, "--uhd-preview needs a 2x output pass");
    std::unique_ptr<render::Presenter> presenter;
    if (d3d9) {
        check(watchLayer < 0, "layer watch requires JSON plans");
        check(edits == GraphCapture::Layout, "choose renderer output or graph trace");
        check(declared.none() && !req.mask.width, "rendering needs mounted pixels, not dimension stubs");
        check(!req.movie.size.width || req.movie.upload, "rendering needs movie-sample");
        edits = GraphCapture::Pixels;
        req.traceMoviePixels = false;
        presenter = render::makeD3d9(unsigned(bitmap));
        if (previewBitmap) presenter->capturePreview(unsigned(previewBitmap));
    }
    check(family.empty() || !textOptions.supplied, "choose a single font source");
    if (hdPass) {
        check(render::equal(req.canvas, {1920,1080}) && render::equal(monitor, {3840,2160})
              && req.center.offset == -.5f, "2x pass needs 1080p script, UHD monitor and -0.5 center");
    }
    auto vm = std::make_unique<Vm>(code);
    if (!family.empty()) vm->host.typeset.font = glyph::systemFont(family);
    textOptions.apply(vm->host);
    vm->host.typeset.hd = hdPass != 0;
    vm->host.movie = std::move(movie);
    const bool rawMovie = vm->host.movie.mounted();
    if (rawMovie || vm->host.movie.timed()) {
        check(!req.movie.size.width && !req.movie.upload && !pendingMovie, "choose a single movie source");
        vm->host.movie.validateClips();
    }
    const bool scriptedMovie = rawMovie || !vm->host.movie.sequences.empty();
    if (req.movie.size.width && !scriptedMovie) {
        req.movie.generation = 1;
        req.movie.ready = !pendingMovie;
    }
    vm->host.input.client = req.canvas;
    vm->host.resources = std::move(resources);
    vm->host.images = std::move(images);
    vm->host.parts.sheets = std::move(sheets);
    auto& d = vm->host.display;
    d.presentation.select(req.canvas, {monitor});
    d.graphCapture = edits;
    d.devicePrecision = true;
    for (const auto& b : bindings) vm->host.declaredImages.emplace(b.slot, b.size);
    for (const auto& entry : vm->host.images)
        check(!declared.test(entry.first), "duplicate Graph slot");
    render::Builder renderer(req);
    render::Plan adapted;
    auto paint = [&](const LoadFrame* load) -> const render::Plan& {
        auto loaded = sceneBindings(vm->host, bindings, sequence);
        req.mode = hdPass ? 1 : d.presentation.request;
        req.ticks = vm->host.exitOverlay ? 0 : vm->host.clock.animationTicks;
        auto& media = vm->host.movie;
        if (rawMovie) {
            const auto caps = req.movie.caps;
            req.movie = media.sample();
            req.movie.caps = caps;
        } else if (scriptedMovie) {
            req.movie.generation = media.attached ? media.starts : 0;
            req.movie.ready = media.ready;
        }
        const auto& native = renderer.frame(d, std::move(loaded), load);
        if (!hdPass) return native;
        adapted = render::doubleScene(native, hdPass == 2);
        for (unsigned slot = 0; slot < adapted.textHandles.size(); ++slot) {
            const auto handle = adapted.textHandles[slot];
            if (!handle) continue;
            const glyph::LayerView layer(vm->host.typeset.buffers[slot]);
            const auto n = layer.counts();
            adapted.hdLayers.push_back({slot, handle, unsigned(layer.width*2), unsigned(layer.height*2),
                                        n.visible, n.detail, n.different});
        }
        return adapted;
    };
    unsigned sweep = 0;
    auto draw = [&] {
        ++sweep;
        std::optional<render::LayerWatch> watch;
        if (watchLayer >= 0) watch.emplace(*vm,watchLayer);
        const auto& first = paint(nullptr);
        if (presenter) presenter->submit(first,vm->host,sweep,hdPass != 0);
        vm->host.movie.advance();
        req.mask = {};
        if (!vm->host.saves.load) {
            if (!presenter) render::writePlan(std::cout, first, watch ? &*watch : nullptr);
            vm->finishFrame();
            return;
        }
        render::Plan batch;
        if (!presenter) batch = first;
        auto append = [&](const render::Plan& sub) {
            check(batch.calls.size() + sub.calls.size() <= 500000, "load command budget");
            for (auto change : sub.graphUpdates) {
                change.before += batch.calls.size();
                batch.graphUpdates.push_back(std::move(change));
            }
            batch.calls.insert(batch.calls.end(), sub.calls.begin(), sub.calls.end());
            batch.masks.insert(batch.masks.end(), sub.masks.begin(), sub.masks.end());
            batch.success = batch.success && sub.success;
        };
        vm->finishFrame(timing, [&](const LoadFrame& fade) {
            const auto& sub = paint(&fade);
            if (rawMovie) vm->host.movie.advance();
            if (presenter) return presenter->submit(sub,vm->host,sweep,hdPass != 0,&fade);
            // Slot reloads precede the first clock poll of the incoming phase.
            const auto start = std::find_if(sub.calls.begin(), sub.calls.end(),
                [](const auto& c) { return c.op != render::Op::Alloc; });
            batch.load.push_back({int(batch.calls.size() + (start-sub.calls.begin())),
                                  fade.ticks, fade.kind, fade.elapsed, fade.alpha, int(vm->mixerTicks)});
            append(sub);
        });
        if (!timing.enabled()) {
            const auto& tail = renderer.reload(d, hdPass != 0);
            if (presenter) presenter->submit(tail,vm->host,sweep,hdPass != 0);
            else append(tail);
        }
        if (watch) {
            const render::LayerWatch restored(*vm,watchLayer);
            render::writePlan(std::cout, batch, &*watch, &restored);
        } else if (!presenter) render::writePlan(std::cout, batch);
    };
    if (sequence) {
        unsigned frame = 0, remaining = 100000;
        while (std::cin >> std::ws && !std::cin.eof()) {
            check(++frame <= 10000, "sequence frame limit reached");
            check(!vm->exitRequested, "sample after ThreadExit(0)");
            const auto sample = readSample(std::cin);
            vm->host.movie.elapse(std::int64_t(sample.ticks)*media::Clip::ticksPerMs);
            vm->runFrame(sample, [](const Vm&, Address) {}, remaining, true);
            draw();
            if (presenter && presenter->done()) break;
        }
        check(frame != 0, "empty sequence");
        if (bitmap || previewBitmap) emitBinary(presenter->picture());
        return;
    }
    for (int i = 0; i < 100000; ++i) {
        vm->step();
        check(!vm->lastNative || vm->lastNative->api != Api::ThreadStart,
              "use sequence for a multi-thread scene");
        if (vm->active().yielded) break;
    }
    check(vm->active().yielded, "script did not yield");
    vm->advance(req.ticks, true);
    draw();
    if (bitmap || previewBitmap) emitBinary(presenter->picture());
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

static std::array<std::uint32_t, 2> pixelSums(const Images& bank, int id) {
    std::uint32_t sum = 0, weighted = 0, n = 0;
    auto it = bank.find(id);
    if (it != bank.end()) for (auto pixel : it->second.pixels) {
        sum += pixel;
        weighted += ++n * pixel;
    }
    return {sum, weighted};
}

static void saveSummary(const Saves& s) {
    const auto ids = [](const auto& directory) {
        unsigned sum = 0;
        for (const auto& it : directory) sum += 1 + it.first;
        return sum;
    };
    std::string_view head;
    if (s.buffer) head = {reinterpret_cast<const char*>(s.buffer->bytes.data()), s.buffer->prefix};
    numbers(s.create, bool(s.buffer), s.write, s.load, s.slot,
            s.cache.size(), ids(s.cache), s.files.size(), ids(s.files),
            s.labels[0].size(), weightedBytes(s.labels[0]), s.labels[1].size(), weightedBytes(s.labels[1]),
            s.labels[2].size(), weightedBytes(s.labels[2]), head.size(), weightedBytes(head),
            s.lastGraph, s.lastSize.width, s.lastSize.height, s.lastPixels, s.writes, s.loads, s.resume);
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
                p.resource, p.tile, p.text, p.parent, p.previous, p.next, p.first, p.last,
                host.display.exitGroup);
    } else if ((name == "GraphLoad" || name == "GraphRGB") && id >= 0 && id <= 4095) {
        auto it = host.images.find(id);
        if (it == host.images.end() || it->second.pixels.empty()) {
            numbers(host.graphs[unsigned(id)]);
        } else {
            const auto& m = it->second;
            const auto [sum, weighted] = pixelSums(host.images, id);
            numbers(1, m.type, m.width, m.height, m.x, m.y, m.pivotX, m.pivotY,
                    m.color[0], m.color[1], m.color[2], sum, weighted);
        }
    } else if (name.substr(0, 5) == "Parts" && id >= 0 && id <= 63) {
        const auto& p = host.parts;
        const auto& slot = p.slots[id];
        const int i = p.find(id);
        const auto t = i < 0 ? PartTrack{} : p.tracks[i];
        const auto sheet = p.sheets.find(id);
        const bool loaded = sheet != p.sheets.end() && !sheet->second.pixels.empty();
        const auto [sum, weighted] = pixelSums(p.sheets, id);
        const auto [target, targetWeighted] = pixelSums(host.images, slot.graph);
        numbers(slot.graph, slot.selected, slot.paused, loaded, loaded ? sheet->second.frames : 0,
                p.used, i, t.frame, t.elapsed, t.duration, sum, weighted, target, targetWeighted);
    } else if (name.substr(0, 4) == "Snow" && id >= 0 && id < 2) {
        const auto& s = host.display.snow[id];
        std::cout << '[';
        numbers(s.running, s.width, s.height, s.graph, s.cellW, s.cellH, s.cells,
                s.nearZ, s.farZ, s.midZ, s.count, s.vy, s.vx, s.vz, s.jitter, s.nearAlpha,
                s.farAlpha, s.midAlpha, host.randomState);
        for (int i = 0; i < s.count; ++i) {
            const auto& f = s.flakes[i];
            std::cout << ',';
            numbers(f.sprite, Value::floating(f.depth).bits, Value::floating(f.x).bits,
                    Value::floating(f.y).bits, s.order[i]);
        }
        std::cout << ']';
    } else if (name == "Dissolve" || name == "DissolveWait") {
        const auto& d = host.display.dissolve;
        const auto s = host.display.presentation.canvas;
        numbers(d.kind, d.color, d.duration, d.elapsed, d.x, d.y,
                d.rectangle ? d.width : s.width, d.rectangle ? d.height : s.height);
    } else if (name == "ExitMode") {
        numbers(host.exitPrompt, host.exitOverlay);
    } else if (name == "ExitDialog") {
        const auto& s = host.platform;
        const auto& b = host.input;
        numbers(s.questions, s.closePosts, b.raw, b.state, b.down, b.up, b.repeat, b.tail, b.head);
    } else if (name == "Debmess") {
        const auto& s = host.platform;
        numbers(s.messages, s.format, s.label.size(), weightedBytes(s.label),
                s.detail.size(), weightedBytes(s.detail));
    } else if (name == "SysProjFolder") {
        const auto& folder = host.platform.projectFolder;
        numbers(folder.size(), weightedBytes(folder));
    } else if (name == "InputSetClick") {
        numbers(host.input.clickOption);
    } else if (name.substr(0, 6) == "Motion" && id >= 0 && id < 4096) {
        const auto& p = host.display.primitives[unsigned(id)];
        const auto& m = host.motion;
        numbers(p.flags, p.motionPaused, p.x, p.y, p.alpha, p.angle, p.scaleX, p.scaleY, p.z,
                p.link0c, m.alpha.size(), m.animations.size(), m.move.size(), m.angle.size(),
                m.scale.size(), m.depth.size());
    } else if (name.substr(0, 9) == "V3DMotion") {
        const auto& eye = host.display.camera;
        const auto& t = host.motion.camera;
        numbers(eye[0], eye[1], eye[2], t.curve, t.resistSkip, host.motion.cameraPaused,
                t.elapsed, t.duration);
    } else if (name == "V3DSet") {
        const auto& eye = host.display.camera;
        numbers(eye[0], eye[1], eye[2]);
    } else if (name == "HistorySet" || name == "HistoryGet") {
        const auto& b = host.backlog;
        const auto& entry = b.lines[b.cursor];
        numbers(b.count, b.cursor, entry.fields[0].size(), entry.fields[1].size(), entry.number);
    } else if (name == "GaijiLoad") {
        std::cout << '[';
        bool first = true;
        unsigned index = 0;
        for (const auto& group : host.gaiji.groups) {
            std::uint32_t key = 0, position = 0;
            for (const auto c : group.spelling) key += ++position * c;
            for (const auto& bitmap : group.variants) {
                std::uint32_t sum = 0, pixel = 0;
                for (const auto v : bitmap.pixels) sum += ++pixel * v;
                if (!std::exchange(first, false)) std::cout << ',';
                numbers(index, group.spelling.size(), key, bitmap.size, bitmap.width, bitmap.height,
                        bitmap.x, bitmap.y, weightedBytes(bitmap.path), sum);
            }
            ++index;
        }
        std::cout << ']';
    } else if (name == "TextRepaint") {
        std::cout << '[';
        bool first = true;
        for (unsigned slot = 0; slot < host.display.text.size(); ++slot) {
            const auto& t = host.display.text[slot];
            if (!t.allocated) continue;
            if (!std::exchange(first, false)) std::cout << ',';
            numbers(slot, t.x, t.y, t.pending, t.fast, t.pause, t.waitMode);
        }
        std::cout << ']';
    } else if (name == "TextFontName" || name == "TextFontSet") {
        numbers(host.display.selectedFont);
    } else if (name == "TextSuspendChr" && id >= 0 && id <= 31) {
        const auto& words = host.display.text[unsigned(id)].suspendChars;
        std::uint32_t sum = 0, position = 0;
        for (auto ch : words) sum += ++position * ch;
        numbers(words.size(), sum);
    } else if (name.substr(0, 4) == "Text" && id >= 0 && id <= 31) {
        const auto& t = host.display.text[unsigned(id)];
        numbers(t.font, t.size, t.rubyFont, t.rubySize, t.outline, t.rubyOutline, t.shadow,
                t.color, t.edgeColor, t.shadowColor, t.featureA, t.featureB, t.featureC,
                t.spaceX, t.spaceY, t.field5ac, t.field5ae, t.field5b0, t.field5b4,
                t.skip, t.pause, t.speed, t.x, t.y, t.width, t.height, t.allocated, t.lastPrintBytes);
    } else if (name == "WindowMode") {
        const auto& pres = host.display.presentation;
        numbers(pres.request, pres.matched, pres.option80);
    } else if (name.substr(0, 5) == "Movie") {
        const auto& m = host.movie;
        numbers(m.ready, m.playing, m.loop, m.attached, m.textureToken, m.requests, m.starts,
                m.stops, m.completed, m.seeks, m.attenuation, m.path.size(), weightedBytes(m.path));
    } else if (name == "LipAnim" || name == "LipSync") {
        const auto& lip = host.lips;
        std::cout << '[';
        numbers(lip.count, lip.order[0], lip.order[1], lip.order[2], lip.order[3]);
        for (const auto& t : lip.tracks) {
            const auto& p = host.display.primitives[t.node];
            std::cout << ',';
            numbers(t.state, t.phase, t.audio, t.id, t.node, t.ticks,
                    t.references[0], t.references[1], t.references[2], t.references[3],
                    t.durations[0], t.durations[1], t.durations[2], t.durations[3], p.flags, p.link0c);
        }
        std::cout << ']';
    } else if (name == "SoundTypeVol" || name == "SoundMasterVol") {
        const auto& levels = host.sound.levels;
        int count = 0, sum = 0;
        for (const auto& c : host.sound.channels) {
            if (!c.pcm.bytes) continue;
            ++count;
            sum += c.pcm.attenuation;
        }
        numbers(host.sound.master, levels[0], levels[1], levels[2], levels[3], levels[4],
                levels[5], levels[6], levels[7], levels[8], levels[9], count, sum);
    } else if (name.substr(0, 5) == "Audio" || name.substr(0, 5) == "Sound") {
        const bool audio = name.substr(0, 5) == "Audio";
        if (id < 0 || id >= (audio ? 4 : 256)) { std::cout << "[]"; return; }
        const int n = id + (audio ? 36 : 0);
        const auto& c = host.sound.channels[n];
        const auto& pcm = c.pcm;
        numbers(n, c.loaded, c.requested, c.volume, c.type, c.silent, c.repeat, c.suppressed,
                weightedBytes(c.path), c.type, c.volume, c.bufferLoop, c.stream ? 2 : int(pcm.bytes != 0),
                c.fade, Value::floating(c.current).bits, Value::floating(c.from).bits,
                Value::floating(c.target).bits, c.elapsed, c.duration, pcm.status,
                pcm.attenuation, pcm.bytes, pcm.rate, pcm.channels, pcm.bits);
    } else if (name == "SaveThumbSize") {
        numbers(host.display.thumbnail.width, host.display.thumbnail.height);
    } else if (name == "SaveData" || name == "Load" || name == "SaveCreate" || name == "SaveWrite") {
        saveSummary(host.saves);
    } else if (name == "ColorSet" && id >= 0 && id <= 255) {
        numbers(host.display.palette[unsigned(id)]);
    } else if ((name == "FlagSet" || name == "FlagGet") && id >= 0 && id < 2048) {
        numbers(host.flags.test(unsigned(id)));
    } else if (name == "ControlMask" || name == "ControlPulse") {
        numbers(host.input.mask, host.clock.pulse);
    } else if (name == "TimerSuspend") {
        numbers(host.clock.suspended);
    } else if ((name == "TimerGet" || name == "TimerSet") && id >= 0 && id < 16) {
        const auto& t = host.clock.timers[unsigned(id)];
        numbers(t.active, t.elapsed, t.duration, host.clock.suspended);
    } else if (name.substr(0, 5) == "Input") {
        const auto& b = host.input;
        numbers(b.raw, b.previous, b.down, b.up, b.state, b.repeat, b.inside, b.x, b.y,
                b.wheel, b.tail, b.head);
    } else if (name.substr(0, 6) == "Cursor") {
        const auto& b = host.input;
        numbers(b.shape, b.visible, b.moves, b.moveX, b.moveY);
    } else if (name == "Rand") {
        numbers(host.randomState);
    } else {
        std::cout << "[]";
    }
}

static void textSnapshot(const Vm& vm) {
    const auto& layout = vm.host.typeset;
    std::cout << ",\"text\":{\"slots\":[";
    bool first = true;
    for (unsigned slot = 0; slot < layout.buffers.size(); ++slot) {
        const auto& t = vm.host.display.text[slot];
        if (!t.allocated) continue;
        const auto& b = layout.buffers[slot];
        std::uint32_t sum = 0, weighted = 0, index = 0;
        for (auto pixel : b.target.pixels) {
            sum += pixel;
            weighted += ++index * pixel;
        }
        if (!std::exchange(first, false)) std::cout << ',';
        std::cout << '[' << slot << ',' << t.x << ',' << t.y << ',' << b.owner << ','
                  << int(t.pending) << ',' << t.skip << ',' << int(t.fast) << ',' << t.pause
                  << ',' << t.waitMode << ',' << b.remaining << ',' << b.words << ',' << b.runs.size()
                  << ',' << b.cursor << ',' << sum << ',' << weighted << ",[";
        bool start = true;
        for (const auto& q : b.queue) {
            if (!std::exchange(start, false)) std::cout << ',';
            numbers(q.x, q.y, q.w, q.h, q.delay);
        }
        std::cout << "]]";
    }
    std::cout << "],\"uploads\":[";
    first = true;
    for (const auto& row : layout.uploads) {
        if (!std::exchange(first, false)) std::cout << ',';
        numbers(row[0], row[1], row[2], row[3], row[4]);
    }
    if (layout.fonts.catalog) {
        std::cout << "],\"faces\":[";
        first = true;
        for (const auto& row : layout.faces) {
            if (!std::exchange(first, false)) std::cout << ',';
            numbers(row[0], row[1], row[2]);
        }
    }
    if (layout.includeWords) {
        std::cout << "],\"packed\":[";
        first = true;
        for (unsigned i = 0; i < layout.buffers.size(); ++i) {
            if (!vm.host.display.text[i].allocated) continue;
            if (!std::exchange(first, false)) std::cout << ',';
            std::cout << '[' << i << ",[";
            bool head = true;
            for (const auto& run : layout.buffers[i].runs) {
                std::cout << (std::exchange(head, false) ? "" : ",") << 1;
                for (auto ch : run.words) std::cout << ',' << ch;
            }
            std::cout << "]]";
        }
    }
    if (layout.includePixels) {
        std::cout << "],\"surfaces\":[";
        unsigned count = 0;
        first = true;
        for (unsigned i = 0; i < layout.buffers.size(); ++i) {
            if (!vm.host.display.text[i].allocated) continue;
            const auto& src = layout.buffers[i].target;
            check(src.pixels.size() <= 131072-count, "text snapshot pixel limit");
            count += unsigned(src.pixels.size());
            if (!std::exchange(first, false)) std::cout << ',';
            std::cout << '[' << i << ',' << src.width << ',' << src.height << ",[";
            for (std::size_t j = 0; j < src.pixels.size(); ++j)
                std::cout << (j ? "," : "") << src.pixels[j];
            std::cout << "]]";
        }
    }
    if (layout.hd) {
        std::cout << "],\"layers\":[";
        first = true;
        for (unsigned i = 0; i < layout.buffers.size(); ++i) {
            if (!vm.host.display.text[i].allocated) continue;
            const glyph::LayerView view(layout.buffers[i]);
            const auto s = view.counts();
            if (!std::exchange(first, false)) std::cout << ',';
            std::cout << "{\"slot\":" << i << ",\"size\":";
            numbers(view.width*2, view.height*2);
            std::cout << ",\"visible\":" << s.visible << ",\"detail\":" << s.detail
                      << ",\"different\":" << s.different;
            if (layout.fonts.catalog) {
        std::cout << "],\"faces\":[";
        first = true;
        for (const auto& row : layout.faces) {
            if (!std::exchange(first, false)) std::cout << ',';
            numbers(row[0], row[1], row[2]);
        }
    }
    if (layout.includeWords) {
        std::cout << "],\"packed\":[";
        first = true;
        for (unsigned i = 0; i < layout.buffers.size(); ++i) {
            if (!vm.host.display.text[i].allocated) continue;
            if (!std::exchange(first, false)) std::cout << ',';
            std::cout << '[' << i << ",[";
            bool head = true;
            for (const auto& run : layout.buffers[i].runs) {
                std::cout << (std::exchange(head, false) ? "" : ",") << 1;
                for (auto ch : run.words) std::cout << ',' << ch;
            }
            std::cout << "]]";
        }
    }
    if (layout.includePixels) {
                for (int k : {1,2}) {
                    std::cout << (k == 1 ? ",\"base\":[" : ",\"sharp\":[");
                    for (int y = 0; y < view.height*k; ++y)
                        for (int x = 0; x < view.width*k; ++x)
                            std::cout << (x || y ? "," : "") << view.sample(x*2/k,y*2/k,k==2);
                    std::cout << ']';
                }
            }
            std::cout << '}';
        }
    }
    std::cout << "]}";
}

static void value(Value v) {
    numbers(unsigned(v.tag), v.is(Tag::Nil) || v.is(Tag::True) ? 0u : v.bits);
}

static void trace(const Vm& vm, Address at, unsigned frame = 0, ReferenceReport* refs = nullptr) {
    const auto& t = vm.active();
    std::cout << "{\"at\":" << at << ",\"op\":" << unsigned(vm.code.bytes[at])
              << ",\"pc\":" << t.pc << ",\"sp\":" << t.sp << ",\"bp\":" << t.bp
              << ",\"yield\":" << int(t.yielded) << ",\"result\":";
    value(t.result);
    if (frame)
        std::cout << ",\"frame\":" << frame << ",\"thread\":" << vm.current
                  << ",\"state\":" << t.state << ",\"wait\":" << t.wait;
    std::cout << ",\"stack\":[";
    for (unsigned i = 0; i < t.sp; ++i) {
        if (i) std::cout << ',';
        if (t.isFrame.test(i)) {
            const Frame f = t.frames[i];
            numbers(7, f.args, f.locals, f.previous, f.resume);
        } else value(t.stack[i]);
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
        if (vm.lastNative->api == Api::TextPrint || vm.lastNative->api == Api::TextRepaint)
            textSnapshot(vm);
        const auto& file = vm.host.resources.last;
        if (file[3]) {
            std::cout << ",\"resource\":";
            numbers(file[0], file[1], file[2], file[3], file[4]);
        }
    }
    if (refs) refs->append(vm);
    std::cout << "}\n";
}

static std::uint32_t messageWord(std::string_view word);
static audio::Stream::Wake readWake(std::istream& row, unsigned channel) {
    using Reply = audio::Stream::Reply;
    std::string play, write, result;
    check(bool(row >> play >> write >> result), "expected PLAY WRITE RESULT");
    check(result == "ok" || result == "lost" || result == "busy", "invalid stream response");
    const auto reply = result == "lost" ? Reply::Lost : result == "busy" ? Reply::Busy : Reply::Ok;
    return {channel, messageWord(play), messageWord(write), reply};
}

// One sample per nonterminal yield in 'frames' or per sweep in 'schedule'.
static Sample readSample(std::istream& in) {
    std::string line;
    check(bool(std::getline(in, line)) && line.size() <= 4096, "missing or long frame sample");
    std::istringstream row(line);
    Sample s;
    int pointerOver, count;
    check(bool(row >> s.ticks >> s.raw >> s.repeat >> s.wheel >> s.x >> s.y
                   >> s.client.width >> s.client.height >> pointerOver >> count)
          && s.client.width > 0 && s.client.height > 0 && s.client.width <= 65535
          && s.client.height <= 65535 && (pointerOver == 0 || pointerOver == 1)
          && count >= 0 && count <= 63, "invalid frame sample");
    s.pointerOver = pointerOver != 0;
    for (int i = 0; i < count; ++i) {
        Event item;
        std::string kind;
        check(bool(row >> kind >> item.x >> item.y), "invalid frame event");
        if (kind == "KeyDown" || kind == "KeyUp") {
            item.source = kind == "KeyDown" ? Event::KeyDown : Event::KeyUp;
            check(item.x >= 0 && item.x < 256 && !(unsigned(item.y) & ~0x4000ffffu),
                  "invalid key sample");
        } else {
            if (kind == "LeftDown") item.source = Event::LeftDown;
            else if (kind == "LeftUp") item.source = Event::LeftUp;
            else if (kind == "RightDown") item.source = Event::RightDown;
            else if (kind == "RightUp") item.source = Event::RightUp;
            else item.kind = number(kind);
            check(item.kind <= 255 && item.x >= -32768 && item.x <= 32767
                  && item.y >= -32768 && item.y <= 32767, "invalid frame event");
        }
        s.events.push_back(item);
    }
    while (row >> std::ws && !row.eof()) {
        std::string op;
        unsigned slot;
        check(bool(row >> op >> slot) && op == "Voice" && slot < 256 && s.wakes.size() < 64,
              "extra frame fields");
        s.wakes.push_back(readWake(row, slot));
    }
    return s;
}

static void voiceSnapshot(const SoundBank& bank) {
    std::cout << ",\"voices\":[";
    bool first = true;
    for (unsigned i = 0; i < bank.channels.size(); ++i) {
        const auto& c = bank.channels[i];
        if (!c.stream) continue;
        if (!std::exchange(first, false)) std::cout << ',';
        const auto& s = *c.stream;
        numbers(i, s.position, s.state, s.next, s.atEnd, s.lastPlay, s.stopAt, int(s.worker),
                c.pcm.status, c.pcm.rate, c.pcm.channels, c.pcm.attenuation, s.startFrame, s.endFrame);
    }
    std::cout << ']';
}

static void schedule(Vm& vm, std::istream& in, ReferenceReport* refs, bool voices, bool dump) {
    unsigned frame = 0, ticksLeft = 100000;
    slot::Bytes transfers;
    auto& bank = vm.host.sound;
    if (dump) {
        bank.onTransfer = [&](unsigned slot, const audio::Stream& stream) {
            check(transfers.size()+8+audio::Stream::chunk <= (64u << 20), "PCM output limit");
            for (auto value : {frame, slot})
                for (unsigned j = 0; j < 4; ++j) transfers.push_back(Byte(value >> (8*j)));
            stream.appendUnlock(transfers);
        };
    }
    while (in >> std::ws && !in.eof()) {
        check(++frame <= 10000, "scheduler frame limit reached");
        check(!vm.exitRequested, "sample after ThreadExit(0)");
        const auto sample = readSample(in);
        vm.runFrame(sample, [frame, refs, dump](const Vm& state, Address at) {
            if (!dump) trace(state, at, frame, refs);
        }, ticksLeft);
        if (dump) continue;
        std::cout << "{\"frame\":" << frame << ",\"ticks\":" << sample.ticks
                  << ",\"exit\":" << int(vm.exitRequested) << ",\"threads\":[";
        bool first = true;
        for (unsigned i = 0; i < vm.threads.size(); ++i) {
            const auto& t = vm.threads[i];
            if (!t.state) continue;
            if (!std::exchange(first, false)) std::cout << ',';
            numbers(i, t.state, t.wait, t.pc, t.sp, t.bp);
        }
        const auto& fade = vm.host.display.dissolve;
        std::cout << "],\"transition\":";
        numbers(fade.kind, fade.elapsed);
        if (std::any_of(vm.code.imports.begin(), vm.code.imports.end(), [](const Native* n) {
                return n->api == Api::SaveData || n->api == Api::SaveCreate
                       || n->api == Api::SaveWrite || n->api == Api::Load;
            })) {
            std::cout << ",\"save\":";
            saveSummary(vm.host.saves);
            if (!vm.host.saves.reloads.empty()) {
                std::cout << ",\"reloads\":[";
                bool initial = true;
                for (const auto& row : vm.host.saves.reloads) {
                    if (!std::exchange(initial, false)) std::cout << ',';
                    numbers(row[0],row[1],row[2],row[3],row[4]);
                }
                std::cout << ']';
            }
        }
        if (std::any_of(vm.code.imports.begin(), vm.code.imports.end(), [](const Native* n) {
                return n->api == Api::GaijiLoad || n->api == Api::TextPrint || n->api == Api::TextRepaint;
            })) textSnapshot(vm);
        if (voices) voiceSnapshot(bank);
        if (refs) refs->append(vm);
        std::cout << "}\n";
    }
    check(frame != 0, "empty schedule");
    if (dump) {
        bank.onTransfer = {};
        emitBinary(transfers);
    }
}

static std::uint32_t messageWord(std::string_view word) {
    int base = 10;
    if (word.substr(0,2) == "0x") { base = 16; word.remove_prefix(2); }
    std::uint32_t n = 0;
    const auto last = word.data() + word.size();
    const auto r = std::from_chars(word.data(), last, n, base);
    check(r.ec == std::errc{} && r.ptr == last, "invalid message word");
    return n;
}

// Supply a character in the engine's packed ANSI representation. Detailed
// records are used only in memory for x86 differential checks.
static void fontProbe(const std::string& family, bool detail) {
    auto font = glyph::systemFont(family);
    constexpr glyph::Palette ink{0, 0xFFFFFFFF, 0xFF235889, 0x80000000};
    unsigned count = 0;
    while (std::cin >> std::ws && !std::cin.eof()) {
        std::string line, word;
        glyph::Metrics m{};
        check(++count <= 2048 && std::getline(std::cin, line) && line.size() <= 120, "font row limit");
        std::istringstream input(line);
        check(bool(input >> word >> m.size >> m.edge >> m.shadow) && (input >> std::ws).eof()
              && m.size >= 8 && m.size <= 64 && m.edge >= 0 && m.edge <= 12
              && m.shadow >= 0 && m.shadow <= 12 && m.request() < 0, "invalid font probe");
        const auto code = messageWord(word);
        const auto measured = font->read(m.request(), code, false);
        const auto src = font->read(m.request(), code, true);
        const auto g = glyph::renderOutline(src, m, ink, font.get(), true);
        const auto& mask = g.mask;
        const int width = g.width;
        std::array<unsigned,4> cells{};
        for (auto v : mask) ++cells.at(v);
        std::cout << "{\"face\":" << std::quoted(font->name()) << ",\"charset\":" << font->charset()
                  << ",\"word\":" << code << ",\"request\":" << m.request() << ",\"geometry\":";
        numbers(src.width, src.rows, src.left, src.top, src.advance, src.ascent);
        std::cout << ",\"measure\":" << glyph::logicalWidth(measured.advance, m)
                  << ",\"size\":";
        numbers(width, m.size);
        std::cout << ",\"classes\":";
        numbers(cells[0],cells[1],cells[2],cells[3]);
        if (detail) {
            std::string ascii;
            ascii.reserve(mask.size());
            for (auto v : mask) ascii.push_back(char('0'+v));
            std::cout << ",\"mask\":\"" << ascii << "\",\"pixels\":[";
            for (int y = 0; y < m.size; ++y)
                for (int x = 0; x < width; ++x)
                    std::cout << (x || y ? "," : "") << g.pixels[y*glyph::glyphStride+x];
            std::cout << ']';
        }
        std::cout << "}\n";
    }
    check(count, "empty font probe");
}

static void streamProbe(std::vector<Byte> ogg, const fs::path& mode, bool dump) {
    check(mode == "once" || mode == "loop", "expected once or loop");
    audio::Stream stream(std::move(ogg), mode == "loop");
    bool began = false, stopped = false;
    std::vector<Byte> pcm;
    unsigned rows = 0;
    while (std::cin >> std::ws && !std::cin.eof()) {
        check(++rows <= 4096 && !stopped, "stream step limit or already stopped");
        const auto before = stream.filled;
        std::string line, op;
        std::getline(std::cin, line);
        std::istringstream row(line);
        row >> op;
        if (op == "stop") {
            check(began, "expected start before stop");
            stopped = true;
            stream.stop();
        } else {
            check(op == (began ? "tick" : "start"), "expected stream start, tick or stop");
            const auto w = readWake(row, 0);
            if (!began) stream.start(w.play, w.write, w.reply);
            else stream.tick(w.play, w.write, w.reply);
            began = true;
        }
        check((row >> std::ws).eof(), "extra stream arguments");
        if (dump) {
            if (before != stream.filled) {
                check(stream.filled == before + audio::Stream::chunk && stream.filled <= (64u << 20),
                      "PCM output limit");
                stream.appendUnlock(pcm);
            }
            continue;
        }
        std::cout << "{\"tags\":";
        numbers(stream.startFrame, stream.endFrame);
        std::cout << ",\"frame\":" << stream.position << ",\"stream\":";
        numbers(stream.state, stream.next, stream.atEnd, stream.lastPlay, stream.stopAt);
        std::cout << ",\"status\":" << stream.status << ",\"handle\":" << int(stream.worker)
                  << ",\"totals\":";
        numbers(stream.decoded, stream.filled);
        std::cout << ",\"nonzero\":" << stream.nonzero << ",\"calls\":[";
        bool first = true;
        for (const auto& event : stream.calls) {
            if (!std::exchange(first, false)) std::cout << ',';
            std::cout << "[\"" << event.name << '"';
            for (auto n : event.args) std::cout << ',' << n;
            std::cout << ']';
        }
        std::cout << "]}\n";
    }
    check(began, "empty stream probe");
    if (dump) emitBinary(pcm);
}

static WindowPump::Step windowStep(std::string line) {
    using Step = WindowPump::Step;
    Step step;
    std::istringstream row(line);
    std::string kind;
    row >> kind;
    auto done = [&] { return (row >> std::ws).eof(); };
    if (kind == "idle") {
        check(bool(row >> step.elapsed >> step.x >> step.y) && step.elapsed >= 0 && step.elapsed <= 300000,
              "expected idle MS X Y");
        if (!done()) {
            std::string test, reply, present;
            row >> test;
            if (test == "time") {
                check(bool(row >> step.saved >> step.baseline) && step.saved >= 0 &&
                      step.saved <= step.elapsed && step.baseline >= 0 && step.baseline <= step.elapsed,
                      "expected time SAVED_MS RESUME_BASE_MS within idle interval");
            } else {
                check(bool(row >> reply >> present), "expected TEST RESET PRESENT");
                check((test == "ok" || test == "lost" || test == "recover") &&
                      (reply == "ok" || reply == "lost" || reply == "invalid") &&
                      (present == "ok" || present == "lost" || present == "invalid"),
                      "unsupported window device reply");
                step.test = render::DeviceCycle::result(test);
                step.reset = render::DeviceCycle::result(reply);
                step.present = render::DeviceCycle::result(present);
            }
        }
    } else if (kind == "quit") step.kind = Step::Quit;
    else {
        check(kind == "child" || kind == "parent", "unknown window step");
        step.kind = kind == "child" ? Step::Child : Step::Parent;
        std::string msg, w, l, option;
        check(bool(row >> msg >> w >> l), "expected MSG WPARAM LPARAM");
        step.msg = messageWord(msg);
        step.w = messageWord(w);
        step.l = messageWord(l);
        if (step.kind == Step::Parent && (step.msg == 0x100 || step.msg == 0x101))
            check(step.w < 256, "invalid key");
        if (!done()) {
            row >> option;
            step.yes = option == "yes" && step.msg == 16;
            step.iconic = option == "iconic" && step.msg == 16;
            step.alt = option == "alt" && step.msg == 0x104 && step.w == 13;
            check(step.kind == Step::Parent && (step.yes || step.iconic || step.alt),
                  "invalid message option");
        }
    }
    check(done(), "extra window arguments");
    return step;
}

static void windowEvent(const render::DeviceCycle::Event& op) {
    std::cout << "[\"" << op.name << '"';
    for (auto arg : op.args) std::cout << ',' << arg;
    std::cout << ']';
}

static void windowStartup(const WindowPump& loop) {
    const auto& h = loop.vm.host;
    const auto& d = loop.device;
    std::cout << "{\"startup\":{\"mode\":" << loop.startup << ",\"option\":" << d.screen.option80
              << ",\"exit\":" << h.exitPrompt << ",\"cursor\":" << h.input.shape
              << ",\"font\":" << h.display.selectedFont << ",\"thumbnail\":";
    numbers(h.display.thumbnail.width,h.display.thumbnail.height);
    std::cout << "},\"calls\":[";
    for (std::size_t i=0; i<d.calls.size(); ++i) {
        if (i) std::cout << ',';
        windowEvent(d.calls[i]);
    }
    std::cout << "]}\n";
}

static void windowSnapshot(const WindowPump& loop) {
    const auto& d = loop.device;
    const auto& w = d.window;
    const auto& h = loop.vm.host;
    const auto& in = h.input;
    std::cout << std::setprecision(std::numeric_limits<float>::max_digits10) << "{\"state\":";
    numbers(loop.active, loop.allowed, loop.hold, loop.over, d.run, loop.delta, loop.end);
    std::cout << ",\"modes\":";
    numbers(d.active, d.screen.request, w.mode, loop.startup, d.screen.option80,
            h.exitPrompt, h.closePending, h.exitOverlay);
    std::cout << ",\"output\":";
    numbers(w.output.width, w.output.height, w.offset.x, w.offset.y);
    std::cout << ",\"targets\":";
    numbers(d.targets[0], d.targets[1], d.targets[2]);
    std::cout << ",\"input\":";
    numbers(in.raw, in.previous, in.down, in.up, in.state, in.repeat,
            in.wheel, in.inside, in.x, in.y, in.head, in.tail);
    std::cout << ",\"bounds\":";
    numbers(loop.bounds.width, loop.bounds.height, loop.bounds.width, loop.bounds.height);
    std::cout << ",\"sound\":";
    const auto& pcm = h.sound.channels[1].pcm;
    numbers(h.resources.lookups, pcm.status, pcm.attenuation);
    std::cout << ",\"queue\":[";
    for (auto k = in.head; k != in.tail; k = (k+1)&63) {
        if (k != in.head) std::cout << ',';
        const auto& e = in.ring[k];
        numbers(e.kind, e.inside, e.x, e.y);
    }
    std::cout << "],\"variables\":[";
    for (unsigned i = 0; i < 8 && i < loop.vm.code.globals; ++i) {
        if (i) std::cout << ',';
        const auto v = loop.vm.globals[i];
        numbers(unsigned(v.tag), v.is(Tag::Int) ? v.bits : 0u);
    }
    if (h.movie.mounted()) {
        const auto& m = h.movie;
        std::cout << "],\"film\":["
                  << m.ready << ',' << m.playing << ',' << m.loop << ',' << m.attached << ','
                  << m.requests << ',' << m.starts << ',' << m.stops << ',' << m.completed << ','
                  << m.seeks << ',' << m.attenuation << ',' << m.frameIndex;
    }
    std::cout << "],\"calls\":[";
    bool first = true;
    auto separator = [&] { if (!std::exchange(first, false)) std::cout << ','; };
    for (std::size_t i = 0; i <= d.calls.size(); ++i) {
        if (i == loop.drawIndex) for (const auto& cmd : loop.draw) {
            separator();
            render::writeCommand(std::cout, cmd);
        }
        if (i == loop.tailIndex) for (const auto& cmd : loop.tail) {
            separator();
            render::writeCommand(std::cout, cmd);
        }
        if (i == d.calls.size()) break;
        separator();
        windowEvent(d.calls[i]);
    }
    if (h.display.graphCapture != GraphCapture::Layout) {
        std::cout << "],\"checkpoint\":[";
        std::cout << h.saves.writes << ',' << h.saves.loads << ',' << int(h.saves.resume) << ','
                  << int(loop.skipClock) << "],\"graph_updates\":[";
        render::writeUpdates(std::cout, loop.updates);
    }
    std::cout << "]}\n";
}

static void pump(const Program& code, Size canvas, Size monitor, bool hold, Resources resources,
                 GraphCapture capture, const WindowPump::Startup& init, Movie movie) {
    movie.validateClips();
    auto loop = std::make_unique<WindowPump>(code, canvas, monitor, hold);
    loop->vm.host.resources = std::move(resources);
    loop->vm.host.movie = std::move(movie);
    loop->vm.host.display.graphCapture = capture;
    loop->begin(init);
    if (init.enabled() && !init.exporting) windowStartup(*loop);
    unsigned samples = 0;
    while (std::cin >> std::ws && !std::cin.eof()) {
        check(++samples <= 4096, "window sample limit");
        std::string line;
        std::getline(std::cin, line);
        loop->step(windowStep(line));
        if (!init.exporting) windowSnapshot(*loop);
    }
    check(samples, "empty window probe");
    const auto& system = loop->finish(init.lastSave);
    if (init.exporting) emitBinary(system);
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
        if (command == "wmv" && (argc==3 || argc==4)) {
            const auto option=argc==4 ? fs::path(argv[3]).string() : std::string{};
            if (option.substr(0,6)=="--rgb=") {
                const auto index=number(option.substr(6));
                check(index>=1 && index<=1000000,"expected one-based WMV frame number");
                auto source=media::openWmv(fs::path(argv[2]));
                media::Sample sample;
                for (int i=0;i<index;++i)
                    check(source->take(media::Source::limit,sample),"WMV frame out of range");
                emitBinary(*sample.data);
                return 0;
            }
            check(argc==3 || option=="--rgb","expected --rgb or --rgb=N");
            const auto clip=media::decodeWmv(fs::path(argv[2]),argc==4);
            if (argc==4) emitBinary(clip.data);
            else {
                std::cout << "{\"size\":";
                numbers(clip.size.width,clip.size.height);
                std::cout << ",\"bytes\":" << std::uint64_t(clip.starts.size())*render::MovieFrame{clip.size}.sampleBytes()
                          << ",\"duration\":" << clip.duration << ",\"starts\":[";
                for (std::size_t i=0;i<clip.starts.size();++i)
                    std::cout << (i ? "," : "") << clip.starts[i];
                std::cout << "]}\n";
            }
            return 0;
        }
        if (command == "movie-types" && argc==2) {
            std::string raw;
            unsigned count=0;
            while (std::cin>>raw) {
                check(++count<=10000,"movie type limit");
                if (raw=="null") { std::cout << media::Type::inspect(nullptr) << '\n'; continue; }
                check(raw.size()==96,"expected three consecutive 16-byte GUIDs");
                media::Type type;
                auto* p=raw.data();
                for (auto* id:{&type.major,&type.subtype,&type.format}) {
                    for (auto& byte:*id) {
                        const auto r=std::from_chars(p,p+2,byte,16);
                        check(r.ec==std::errc{} && r.ptr==p+2,"invalid GUID bytes");
                        p+=2;
                    }
                }
                std::cout << media::Type::inspect(&type) << '\n';
            }
            check(count && std::cin.eof(),"expected a movie type");
            return 0;
        }
        if (command == "mask-surface" && argc == 5) {
            const auto canvas = parseResolution(fs::path(argv[3]).string());
            const auto dest = parseResolution(fs::path(argv[4]).string());
            check(dest.width <= 4096 && dest.height <= 4096, "mask surface too large");
            const TransitionMask plane(unpackAsset(load(fs::path(argv[2]))), canvas);
            const unsigned pitch = unsigned(4*dest.width + 20);
            std::vector<Byte> surface(std::size_t(pitch)*(dest.height+1));
            for (std::size_t i = 0; i < surface.size(); ++i) surface[i] = Byte(i*73+17);
            plane.apply(surface.data(), surface.size(), pitch, dest);
            emitBinary(surface);
            return 0;
        }
        if (command == "stream" && (argc == 4 || argc == 5)) {
            check(argc == 4 || fs::path(argv[4]) == "--pcm", "expected --pcm");
            streamProbe(load(fs::path(argv[2])), fs::path(argv[3]), argc == 5);
            return 0;
        }
        if ((command == "settings" || command == "settings-repack") && argc == 4) {
            inspectSettings(load(fs::path(argv[2]), 2 << 20), unsigned(number(fs::path(argv[3]).string())),
                            command == "settings-repack");
            return 0;
        }
        if ((command == "slot" || command == "slot-repack") && argc == 5) {
            inspectSlot(load(fs::path(argv[2])), parseResolution(fs::path(argv[3]).string()),
                        unsigned(number(fs::path(argv[4]).string())), command == "slot-repack");
            return 0;
        }
        if (command=="thread-map") {
            check(argc==4, "expected script and reference script");
            Program program(load(fs::path(argv[2])));
            ThreadPair(program,Program(load(fs::path(argv[3])))).write(std::cout);
            return 0;
        }
        std::optional<fs::path> threadReference;
        auto pairScript = [&](Program& code) {
            if (threadReference) (void)ThreadPair(code,Program(load(*threadReference)));
        };
        auto script = [&]() {
            Program code(load(fs::path(argv[2])));
            pairScript(code);
            return code;
        };
        Images images, sheets;
        std::size_t imageBytes = 0;
        Resources resources;
        Movie movie;
        TextOptions textOptions;
        auto addOptions = [&](int& i) {
            const fs::path arg(argv[i]);
            if (arg == "--thread-reference") {
                check(!threadReference && ++i<argc,"expected one thread reference");
                threadReference=fs::path(argv[i]);
                return true;
            }
            if (arg == "--catalog" || arg == "--system-fonts") {
                check(++i < argc, "missing catalog argument");
                textOptions.add(arg, fs::path(argv[i]));
                return true;
            }
            if (arg == "--codepage") {
                check(++i < argc && !textOptions.havePage, "expected one code page");
                textOptions.havePage = true;
                textOptions.encoding.requested = number(fs::path(argv[i]).string());
                (void)textOptions.encoding.effective();
                return true;
            }
            if (arg == "--gdi") {
                check(!textOptions.gdi, "duplicate --gdi");
                textOptions.gdi = true;
                return true;
            }
            const auto opt = fs::path(argv[i]).string();
            if (opt=="--movie-wmv" || opt=="--movie-times") {
                check(command=="pump" || command=="play" || command=="sequence" || command=="scene",
                      "movie source requires a renderer");
                check(i+2<argc,"expected movie name and file");
                const auto name=fs::path(argv[i+1]).string();
                const auto file=fs::path(argv[i+2]);
                if (opt=="--movie-wmv") movie.file(name,file);
                else {
                    const auto bytes=load(file,256<<10,1);
                    std::istringstream input(std::string(bytes.begin(),bytes.end()));
                    Movie::Timeline stamps;
                    while (input>>std::ws && !input.eof()) {
                        std::int64_t stamp;
                        check(stamps.size()<=media::Clip::maxFrames && bool(input>>stamp),
                              "invalid movie timestamp");
                        stamps.push_back(stamp);
                    }
                    movie.timeline(name,std::move(stamps));
                }
                i+=2;
                return true;
            }
            if (opt == "--movie-rgb") {
                check(command == "pump" || command == "play" || command == "sequence" || command == "scene",
                      "RGB24 frames require a renderer");
                check(i+3 < argc, "expected --movie-rgb NAME WIDTHxHEIGHT FILE");
                movie.rgb(fs::path(argv[i+1]).string(), parseResolution(fs::path(argv[i+2]).string()),
                          load(fs::path(argv[i+3]), 64 << 20, 1));
                i += 3;
                return true;
            }
            if (opt == "--movie-events") {
                check(i + 2 < argc, "expected --movie-events NAME DIGITS");
                movie.fixture(fs::path(argv[i+1]).string(), fs::path(argv[i+2]).string());
                i += 2;
                return true;
            }
            if (opt == "--bin" || opt == "--fallback-bin" || opt == "--loose") {
                check(images.empty() && sheets.empty(), "cannot mix --nvsg with mounts");
                check(i + 2 < argc, "expected mount alias and file");
                resources.mount(opt, fs::path(argv[i+1]).string(), fs::path(argv[i+2]));
                i += 2;
                return true;
            }
            if (opt != "--nvsg") return false;
            check(!resources.enabled(), "cannot mix --nvsg with mounts");
            check(i + 2 < argc, "expected --nvsg SLOT FILE");
            const int id = number(fs::path(argv[++i]).string());
            auto data = unpackAsset(load(fs::path(argv[++i]), 80 << 20));
            imageBytes += data.size();
            check(imageBytes <= (128u << 20), "synthetic image budget exceeded");
            Image card(std::move(data));
            auto& bank = card.type == 2 ? sheets : images;
            check(id <= (card.type == 2 ? 63 : 4095) && !bank.count(id),
                  "invalid or duplicate NVSG slot");
            bank.emplace(id, std::move(card));
            return true;
        };
        WindowPump::Startup startup;
        auto startupArg = [&](int& i, const std::string& opt) {
            if (opt == "--settings" || opt == "--fresh") {
                check(!startup.previous && !startup.fresh, "expected one startup option");
                startup.previous = opt == "--settings";
                startup.fresh = !startup.previous;
                if (startup.previous) {
                    check(++i < argc, "missing settings file");
                    startup.file = load(fs::path(argv[i]), 2 << 20);
                }
            } else if (opt == "--settings-export") startup.exporting = true;
            else if (opt == "--last-save") startup.lastSave = true;
            else return false;
            return true;
        };
        if (command == "play" && argc >= 3) {
            Program code(load(fs::path(argv[2])));
            PlayerOptions player;
            player.canvas = originalMode(code.mode);
            std::string family;
            for (int i=3; i<argc; ++i) {
                const auto opt = fs::path(argv[i]).u8string();
                if (opt == "studio") {
                    if (code.mode == 16) player.canvas = {2560,1440};
                    if (code.mode == 17) player.canvas = {3840,2160};
                } else if (opt == "--uhd-preview") {
                    check(!player.uhdPreview, "duplicate preview option");
                    player.uhdPreview = true;
                } else if (opt == "align-2x") player.hd = true;
                else if (opt == "--fit") player.fit = true;
                else if (opt.substr(0,9) == "--replay=") {
                    check(!player.scripted() && !player.limit,"choose one hidden mode");
                    player.replay = parseResolution(opt.substr(9));
                    check(player.replay.width <= 8192 && player.replay.height <= 8192,
                          "replay monitor too large");
                } else if (opt.substr(0,9) == "--hidden=") {
                    check(!player.scripted() && !player.limit,"choose one hidden mode");
                    player.limit = unsigned(number(opt.substr(9)));
                    check(player.limit && player.limit <= 10000,"expected 1..10000 hidden frames");
                } else if (opt.substr(0,6) == "--bmp=") {
                    check(!player.capture,"choose a single capture");
                    player.capture = unsigned(number(opt.substr(6)));
                    check(player.capture && player.capture <= 10000,"expected 1..10000 for capture");
                } else if (opt.substr(0,5) == "font=") {
                    check(family.empty() && opt.size() > 5,"expected one font family");
                    family = opt.substr(5);
                } else check(startupArg(i,opt) || (opt != "--nvsg" && addOptions(i)),
                              "expected a display option, font or resource mount");
            }
            player.binarySettings = startup.exporting;
            check(!player.binarySettings || !player.capture, "choose BMP or settings output");
            check(!player.capture || player.hidden(),"--bmp needs --replay or --hidden");
            check(!player.uhdPreview || player.hd,"--uhd-preview needs align-2x");
            check(!player.hd || render::equal(player.canvas,{1920,1080}),"align-2x needs 1080p script");
            check(family.empty() || !textOptions.supplied,"choose a single font source");
            movie.validateClips();
            pairScript(code);
            auto runtime = makePlayer(code, player);
            auto& h = runtime->host();
            h.resources = std::move(resources);
            h.movie = std::move(movie);
            if (!family.empty()) h.typeset.font = glyph::systemFont(family);
            textOptions.apply(h);
            runtime->begin(startup);
            if (player.scripted()) {
                unsigned count = 0;
                while (std::cin >> std::ws && !std::cin.eof()) {
                    check(++count <= 4096,"window sample limit");
                    std::string line;
                    std::getline(std::cin,line);
                    if (!runtime->replay(windowStep(line))) break;
                }
                check(count,"empty window replay");
            } else runtime->run();
            const auto& saved = runtime->finish(startup.lastSave);
            if (startup.exporting) emitBinary(saved);
            else if (player.capture) emitBinary(runtime->picture());
            else runtime->report();
            return 0;
        }
        if (command == "pump" && argc >= 5) {
            bool hold = false;
            auto capture = GraphCapture::Layout;
            for (int i = 5; i < argc; ++i) {
                const auto opt = fs::path(argv[i]).string();
                if (opt == "--hold") hold = true;
                else if (opt == "--graph-pixels" || opt == "--graph-updates") {
                    check(capture == GraphCapture::Layout, "choose one Graph detail level");
                    capture = opt == "--graph-pixels" ? GraphCapture::Pixels : GraphCapture::Summary;
                } else check(startupArg(i,opt) || ((opt == "--thread-reference" || opt == "--bin" || opt == "--fallback-bin" || opt == "--loose" ||
                            opt == "--movie-rgb" || opt == "--movie-wmv" || opt == "--movie-times" ||
                            opt == "--movie-events") && addOptions(i)),
                            "expected --hold, settings or resource mount");
            }
            pump(script(), parseResolution(fs::path(argv[3]).string()),
                 parseResolution(fs::path(argv[4]).string()), hold, std::move(resources), capture, startup, std::move(movie));
            return 0;
        }
        if ((command == "scene" || command == "sequence") && argc >= 4) {
            std::vector<std::string> args;
            for (int i = 4; i < argc; ++i) {
                if (!addOptions(i)) args.push_back(fs::path(argv[i]).string());
            }
            scene(script(), parseResolution(fs::path(argv[3]).string()),
                  args, std::move(images), std::move(sheets), std::move(resources),
                  std::move(movie), command == "sequence", textOptions);
            return 0;
        }
        if (command == "calibrate" && argc == 2) {
            using render::PixelCenter;
            const auto calls = render::Builder(render::Request{}).calibration({640,480});
            std::cout << "{\"surfaces\":";
            numbers(PixelCenter::surfaces[0],PixelCenter::surfaces[1],PixelCenter::surfaces[2]);
            std::cout << ",\"locks\":";
            numbers(PixelCenter::locks[0],PixelCenter::locks[1]);
            std::cout << ",\"pixels\":[";
            for (unsigned i = 0; i < 16; ++i)
                std::cout << (i ? "," : "") << PixelCenter::pixel(i % 4, i / 4);
            std::cout << "],\"calls\":[";
            for (std::size_t i = 0; i < calls.size(); ++i) {
                if (i) std::cout << ',';
                render::writeCommand(std::cout, calls[i]);
            }
            std::cout << "],\"offsets\":[";
            for (unsigned i = 0; i < 256; ++i) {
                PixelCenter center;
                center.accept(Byte(i));
                std::cout << (i ? "," : "") << center.offset;
            }
            PixelCenter prior;
            prior.accept(0);
            prior.accept(255);
            std::cout << "],\"after_clear\":" << prior.offset << "}\n";
            return 0;
        }
        if (command == "device" && argc == 4) {
            render::DeviceCycle device(parseResolution(fs::path(argv[2]).string()),
                                       parseResolution(fs::path(argv[3]).string()));
            unsigned samples = 0;
            while (std::cin >> std::ws && !std::cin.eof()) {
                check(++samples <= 4096, "device sample limit");
                std::string raw, test, option, reply;
                int effect;
                std::getline(std::cin, raw);
                std::istringstream row(raw);
                check(bool(row >> test >> option >> reply >> effect) && (row >> std::ws).eof(),
                      "expected TEST MODE RESET TRANSITION");
                device.tick(test, option, reply, effect);
                const auto& win = device.window;
                std::cout << "{\"run\":" << int(device.run) << ",\"fault\":" << device.fault
                          << ",\"transition\":" << device.transition << ",\"modes\":";
                numbers(device.active, device.screen.request, win.mode);
                std::cout << ",\"output\":";
                numbers(win.output.width, win.output.height, win.offset.x, win.offset.y);
                std::cout << ",\"targets\":";
                numbers(device.targets[0],device.targets[1],device.targets[2]);
                std::cout << ",\"system\":[1,2],\"calls\":[";
                bool first = true;
                for (const auto& op : device.calls) {
                    if (!std::exchange(first, false)) std::cout << ',';
                    std::cout << "[\"" << op.name << '"';
                    for (auto n : op.args) std::cout << ',' << n;
                    std::cout << ']';
                }
                std::cout << "]}\n";
            }
            check(samples != 0, "empty device sample");
            return 0;
        }
        if (command == "render" && argc >= 4) {
            render::Request request;
            request.canvas = parseResolution(fs::path(argv[2]).string());
            request.monitor = parseResolution(fs::path(argv[3]).string());
            request.image.size = request.canvas;
            for (int i = 4; i < argc; ++i) {
                const auto opt = fs::path(argv[i]).string();
                if (opt == "exclusive") request.mode = 2;
                else if (opt == "window") request.mode = 0;
                else if (opt == "preview") request.preview = true;
                else if (opt == "center-zero") request.center.accept(0);
                else if (opt == "tiles") request.image.single = false;
                else if (opt == "square") request.square = true;
                else if (opt.substr(0, 6) == "image=") request.image.size = parseResolution(opt.substr(6));
                else throw std::runtime_error("unknown render option");
            }
            render::writePlan(std::cout, render::build(request));
            return 0;
        }
        if (command == "render-batch" && argc == 2) {
            while (std::cin >> std::ws && !std::cin.eof())
                render::writePlan(std::cout, render::build(render::readRequest(std::cin)));
            return 0;
        }
        if (command == "glyph" && argc == 3) {
            const auto mask = parseMaskBytes(fs::path(argv[2]).string(), 1, 1);
            const glyph::Palette colors{0, 0xFFFFFFFF, 0xFF235889, 0x80000000};
            const auto pixel = glyph::averageBlock(mask.data(), glyph::maskStride, colors);
            std::cout << "{\"argb\":" << pixel << ",\"alpha\":" << (pixel >> 24) << "}\n";
            return 0;
        }
        if (command == "glyph-batch" && argc == 2) {
            while (std::cin >> std::ws && !std::cin.eof()) glyphProbe(std::cin);
            return 0;
        }
        if (command == "codepage" && argc == 3) {
            const TextEncoding encoding{number(fs::path(argv[2]).string())};
            const int effective = encoding.effective();
            std::cout << "{\"requested\":" << encoding.requested << ",\"effective\":" << effective
                      << ",\"lead\":[";
            for (unsigned n = 0; n < 256; ++n) std::cout << (n ? "," : "") << int(encoding.lead(n));
            std::cout << "]}\n";
            return 0;
        }
        if (command == "font-list" && (argc == 3 || argc == 4)) {
            check(argc == 3 || fs::path(argv[3]) == "--system", "expected --system");
            fontList(fontCharset(fs::path(argv[2])), argc == 4);
            return 0;
        }
        if (command == "font" && (argc == 3 || argc == 4)) {
            check(argc == 3 || fs::path(argv[3]) == "--detail", "expected --detail");
            fontProbe(fs::path(argv[2]).string(), argc == 4);
            return 0;
        }
        if (argc < 3 || (command != "inspect" && command != "threads" && command != "thread-routes" && command != "trace" && command != "frames"
                         && command != "schedule" && command != "slot-export" && command != "display"
                         && command != "settings-export" && command != "settings-boot")
            || ((command == "inspect" || command == "threads" || command == "thread-routes") && argc != 3 &&
                !(argc==5 && fs::path(argv[3])=="--thread-reference"))) {
            std::cerr << "Usage: fvp-model modes | thread-map <file.hcb> <reference.hcb> | inspect|threads|thread-routes <file.hcb> [--thread-reference FILE] | display <mode> [WxH ...]"
                         " | calibrate | device <canvas> <monitor>"
                         " | play <fixture.hcb> [studio] [align-2x [--uhd-preview]] [--fit] [--hidden=N|--replay=WxH] [--bmp=N] [font=FAMILY] [--fresh|--settings FILE] [--settings-export [--last-save]] [--movie-wmv NAME FILE | --movie-rgb NAME WxH FILE [--movie-times NAME FILE | --movie-events NAME DIGITS]] [resources...]"
                         " | pump <fixture.hcb> <canvas> <monitor> [--hold] [--graph-updates|--graph-pixels] [--fresh|--settings FILE] [--settings-export [--last-save]] [--movie-wmv NAME FILE | --movie-rgb NAME WxH FILE [--movie-times NAME FILE | --movie-events NAME DIGITS]] [resources...]"
                         " | wmv FILE [--rgb|--rgb=N] | movie-types | stream <fixture.ogg> once|loop [--pcm] | mask-surface <file> <canvas> <target>"
                         " | slot|slot-repack <file> <thumbnail WxH> <global count>"
                         " | slot-export <fixture.hcb> <slot> [resources...]"
                         " | settings|settings-repack <file> <system global count>"
                         " | settings-export <fixture.hcb> [--settings FILE] [--last-save] [--origin X Y]"
                         " | settings-boot <fixture.hcb> [--settings FILE] [--references]"
                         " | schedule <fixture.hcb> [--references] [--voices] | schedule <fixture.hcb> --voice-pcm | trace|frames|schedule <fixture.hcb> [WxH ...] [--nvsg SLOT FILE | --bin GROUP FILE | --loose NAME FILE | --fallback-bin FOLDER/GROUP FILE] [--confirm-exit] [--movie-events NAME DIGITS]"
                         " | glyph <16 mask indices>"
                         " | font-list 128|134 [--system] | codepage <number>"
                         " | font <GDI family> [--detail] | trace|frames|schedule <file.hcb> [--font FAMILY | (--catalog FILE | --system-fonts 128|134) [--gdi]] [--codepage N] [--text-pixels] [--hd-text]"
                         " | render <canvas> <monitor> [window|exclusive] [image=WxH] [tiles] [preview] [square] [center-zero]"
                         " | scene|sequence <fixture.hcb> <monitor> [studio] [fit-2x|align-2x [--uhd-preview]] [--watch-layer=N] [--graph-updates|--graph-pixels|--d3d9 [--bmp=N|--preview-bmp=N]] [font=FAMILY | (--catalog FILE | --system-fonts 128|134) [--gdi]] [--codepage N] [preview] [center-zero] [ticks=N] [load-loop=OUT/IN] [mask=WxH] [movie=WxH] [caps=N] [movie-sample] [movie-pending] [--movie-wmv NAME FILE | --movie-rgb NAME WxH FILE [--movie-times NAME FILE | --movie-events NAME DIGITS]] [slot=WxH ...] [--nvsg SLOT FILE | --bin GROUP FILE | --loose NAME FILE | --fallback-bin FOLDER/GROUP FILE]\n";
            return 2;
        }
        std::vector<Size> available;
        bool confirmExit = false;
        std::unique_ptr<glyph::Font> selectedFont;
        bool textPixels = false, hdText = false, references = false;
        bool voices = false, voicePcm = false;
        const bool exportSettings = command == "settings-export";
        const bool bootSettings = command == "settings-boot";
        bool fresh = false, previous = false, lastSave = false, moveWindow = false;
        int left = 0, top = 0;
        slot::Bytes system;
        int exportSlot = -1;
        if (command == "slot-export") {
            check(argc >= 4, "expected slot number");
            exportSlot = number(fs::path(argv[3]).string());
            check(exportSlot < 1000, "slot number out of range");
        }
        for (int i = exportSlot < 0 ? 3 : 4; i < argc; ++i) {
            if (command != "display" && addOptions(i)) continue;
            const fs::path option(argv[i]);
            if (command != "display" && option == "--confirm-exit") confirmExit = true;
            else if (option == "--voices" || option == "--voice-pcm") {
                check(command == "schedule" && !voices && !voicePcm, "expected one schedule voice mode");
                voices = option == "--voices";
                voicePcm = !voices;
            }
            else if (option == "--references") {
                check(command == "schedule" || bootSettings, "--references requires schedule or settings-boot");
                references = true;
            } else if (option == "--text-pixels" || option == "--hd-text") {
                check(command == "trace" || command == "frames" || command == "schedule",
                      "text snapshots require a trace");
                if (option == "--text-pixels") textPixels = true;
                else hdText = true;
            } else if (option == "--font") {
                check(!selectedFont && ++i < argc &&
                      (command == "trace" || command == "frames" || command == "schedule"),
                      "expected a single GDI family for a trace");
                selectedFont = glyph::systemFont(fs::path(argv[i]).string());
            }
            else if (option == "--settings" || option == "--fresh") {
                check((exportSettings || bootSettings || command == "schedule" || command == "slot-export") &&
                      !fresh && !previous, "expected one startup option");
                fresh = option == "--fresh";
                previous = !fresh;
                if (previous) {
                    check(++i < argc, "missing settings file");
                    system = load(fs::path(argv[i]), 2 << 20);
                }
            } else if (exportSettings && option == "--last-save") lastSave = true;
            else if (exportSettings && option == "--origin") {
                check(!moveWindow && i+2 < argc, "expected window origin");
                moveWindow = true;
                left = coordinate(fs::path(argv[++i]).string());
                top = coordinate(fs::path(argv[++i]).string());
            }
            else available.push_back(parseResolution(fs::path(argv[i]).string()));
        }
        if (command == "display") {
            display(number(fs::path(argv[2]).string()), available);
            return 0;
        }
        const Program program = script();
        if (command == "thread-routes") {
            ThreadRoutes(program).write(std::cout);
            return 0;
        }
        if (command == "threads") {
            ThreadMap(program).write(std::cout);
            return 0;
        }
        if (command == "inspect") {
            inspect(program);
            return 0;
        }
        auto vm = std::make_unique<Vm>(program);
        vm->host.resources = std::move(resources);
        vm->host.typeset.font = std::move(selectedFont);
        textOptions.apply(vm->host);
        vm->host.typeset.includePixels = textPixels;
        vm->host.typeset.hd = hdText;
        vm->host.images = std::move(images);
        vm->host.parts.sheets = std::move(sheets);
        vm->host.display.presentation.select(originalMode(program.mode), available);
        vm->host.platform.confirmExit = confirmExit;
        vm->host.movie = std::move(movie);
        vm->host.input.client = vm->host.display.presentation.canvas;
        if (exportSettings || bootSettings || fresh || previous)
            vm->startSettings(previous ? &system : nullptr);
        if (bootSettings) {
            const auto& p = vm->host.platform;
            const auto& d = vm->host.display;
            std::cout << "{\"mode\":" << d.presentation.request << ",\"option\":" << d.presentation.option80
                      << ",\"exit\":" << vm->host.exitPrompt << ",\"cursor\":" << vm->host.input.shape
                      << ",\"font\":" << d.selectedFont << ",\"thumbnail\":";
            numbers(d.thumbnail.width, d.thumbnail.height);
            std::cout << ",\"normal_rect\":";
            if (p.hasPlacement) {
                const auto rect = p.normalRect(d.presentation.canvas);
                numbers(rect[0], rect[1], rect[2], rect[3]);
            } else std::cout << "null";
            if (references) {
                ReferenceReport{std::cout}.append(*vm);
                std::cout << ",\"system_integers\":[";
                for (unsigned i = 0; i < vm->code.transient; ++i)
                    std::cout << (i ? "," : "") << vm->systemInt(i);
                std::cout << ']';
            }
            std::cout << "}\n";
            return 0;
        }
        if (moveWindow) {
            vm->host.platform.windowLeft = left;
            vm->host.platform.windowTop = top;
        }
        if (exportSlot >= 0 || exportSettings) {
            unsigned frames = 0, remaining = 100000;
            while (std::cin >> std::ws && !std::cin.eof()) {
                check(++frames <= 10000 && !vm->exitRequested, "invalid export schedule");
                vm->runFrame(readSample(std::cin), [](const Vm&, Address){}, remaining);
            }
            if (exportSettings) {
                if (!lastSave) vm->writeSettings();
                check(!vm->systemFile.empty(), "no successful save in sequence");
                emitBinary(vm->systemFile);
                return 0;
            }
            const auto& files = vm->host.saves.files;
            check(files.count(exportSlot), "no snapshot in requested slot");
            emitBinary(files.at(exportSlot)->bytes);
            return 0;
        }
        if (command == "schedule") {
            ReferenceReport refs{std::cout};
            check(!voicePcm || !references, "voice PCM cannot include references");
            schedule(*vm, std::cin, references ? &refs : nullptr, voices, voicePcm);
            return 0;
        }
        auto& t = vm->active();
        for (int i = 0; i < 100000; ++i) {
            const auto at = t.pc;
            try {
                vm->step();
                check(!vm->lastNative || vm->lastNative->api != Api::ThreadStart,
                      "use schedule for a multi-thread script");
            } catch (const std::exception& e) {
                std::cerr << "HCB offset " << at << " | ";
                throw;
            }
            trace(*vm, at);
            if (!t.state) {
                if (command == "frames") check((std::cin >> std::ws).eof(), "unused frame sample");
                return 0;
            }
            if (t.yielded && command == "frames") {
                const auto s = readSample(std::cin);
                vm->advance(s.ticks);
                vm->host.display.dissolve.advance(vm->host.exitOverlay ? 0 : vm->host.clock.animationTicks);
                vm->finishFrame();
                check(!vm->host.saves.resume, "use schedule to resume a saved sweep");
                vm->host.input.sample(s, vm->host.display.presentation.canvas);
                vm->host.sound.advance(unsigned(s.ticks), s.wakes);
                check(t.ready(s.ticks, vm->host.display.dissolve.kind), "use schedule for a blocked thread");
            }
            t.yielded = false;
        }
        throw std::runtime_error("model step limit reached");
    } catch (const std::exception& error) {
        std::cerr << error.what() << '\n';
        return 1;
    }
}
