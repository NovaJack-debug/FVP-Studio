#include "glyph.hpp"
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstddef>
#include <map>
#include <tuple>

namespace fvp::glyph {
namespace {
// The family is supplied by the harness. Font IDs and the script's saved
// format records remain intact. Handles never leave this process.
class GdiFont final : public Font {
    std::string family;
    HDC dc = nullptr;
    HFONT active = nullptr;
    HGDIOBJ previous = nullptr;
    int selectedHeight = 0, ascent = 0;
    std::map<std::tuple<int,unsigned,bool>,Outline> cache;
    void select(int request) {
        check(request < 0 && request >= -256, "unsupported GDI height");
        if (active && selectedHeight == request) return;
        const HFONT f = CreateFontA(request, 0, 0, 0, 0, 0, 0, 0, SHIFTJIS_CHARSET,
                                    0, 0, 0, 0, family.c_str());
        check(f != nullptr, "CreateFontA failed");
        auto old = SelectObject(dc, f);
        if (!old || old == HGDI_ERROR) {
            DeleteObject(f);
            throw std::runtime_error("cannot select GDI font");
        }
        if (!active) previous = old;
        else DeleteObject(active);
        active = f;
        TEXTMETRICA gm{};
        check(GetTextMetricsA(dc, &gm), "text metrics failed");
        OUTLINETEXTMETRICA om{};
        static_assert(offsetof(OUTLINETEXTMETRICA, otmAscent) == 0x60 && sizeof(om) >= 0xD4);
        // The original passes the 32-bit header length. It never reads the
        // trailing string pointers, which have different sizes on Win64.
        check(GetOutlineTextMetricsA(dc, 0xD4, &om) == 0xD4, "outline metrics failed");
        ascent = om.otmAscent;
        selectedHeight = request;
    }
public:
    explicit GdiFont(std::string requested) : family(std::move(requested)) {
        check(!family.empty() && family.size() < LF_FACESIZE &&
              std::all_of(family.begin(), family.end(), [](unsigned char c){return c >= 32 && c < 127;}),
              "expected an ASCII font family of 1 to 31 bytes");
        dc = CreateCompatibleDC(nullptr);
        check(dc != nullptr, "GDI memory DC unavailable");
    }
    GdiFont(const GdiFont&) = delete;
    GdiFont& operator=(const GdiFont&) = delete;
    ~GdiFont() override {
        if (active) {
            SelectObject(dc, previous);
            DeleteObject(active);
        }
        DeleteDC(dc);
    }
    std::string name() const override {
        wchar_t face[64]{};
        check(active && GetTextFaceW(dc, 64, face), "missing selected face");
        char utf8[256]{};
        check(WideCharToMultiByte(CP_UTF8, 0, face, -1, utf8, 256, nullptr, nullptr), "font name");
        return utf8;
    }
    int charset() const override { return GetTextCharset(dc); }

    Outline read(int request, unsigned word, bool bitmap) override {
        check(word <= 65535, "invalid packed character");
        const auto key = std::make_tuple(request, word, bitmap);
        if (auto hit = cache.find(key); hit != cache.end()) return hit->second;
        select(request);
        MAT2 mat{};
        mat.eM11.value = mat.eM22.value = 1;
        GLYPHMETRICS gm{};
        const UINT mode = bitmap ? GGO_BITMAP : GGO_METRICS;
        const DWORD n = GetGlyphOutlineA(dc, word, mode, &gm, 0, nullptr, &mat);
        check(n != GDI_ERROR && n <= 0x4000, "GDI glyph failed or too large");
        Outline src;
        if (bitmap && n) {
            src.bits.resize(n);
            check(GetGlyphOutlineA(dc, word, mode, &gm, n, src.bits.data(), &mat) == n,
                  "short GDI bitmap");
            src.width = int(gm.gmBlackBoxX);
            src.rows = int(gm.gmBlackBoxY);
        }
        src.left = gm.gmptGlyphOrigin.x;
        src.top = gm.gmptGlyphOrigin.y;
        src.advance = gm.gmCellIncX;
        src.ascent = ascent;
        if (cache.size() >= 1024) cache.clear();
        cache.emplace(key, src);
        return src;
    }
};
} // namespace
std::unique_ptr<Font> systemFont(const std::string& family) {
    return std::make_unique<GdiFont>(family);
}
} // namespace fvp::glyph
#else
namespace fvp::glyph {
std::unique_ptr<Font> systemFont(const std::string&) {
    throw std::runtime_error("GDI font mode requires Windows");
}
} // namespace fvp::glyph
#endif
