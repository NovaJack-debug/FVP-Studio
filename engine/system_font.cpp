#include "glyph.hpp"
#include "font_catalog.hpp"
#ifdef _WIN32
#define WIN32_LEAN_AND_MEAN
#define NOMINMAX
#include <windows.h>
#include <cstddef>
#include <map>
#include <tuple>

namespace fvp::glyph {
namespace {
// Keep handles local. Both the explicit ASCII override and the original
// byte-string selector end at the same CreateFontA boundary.
class GdiFont final : public Font {
    std::string family;
    HDC dc = nullptr;
    HBITMAP dib = nullptr;
    HGDIOBJ oldBitmap = nullptr;
    void* pixels = nullptr;
    HFONT active = nullptr;
    HGDIOBJ previous = nullptr;
    int selectedHeight = 0, ascent = 0;
    std::map<std::tuple<int,unsigned,bool>,Outline> cache;
    void close() noexcept {
        if (active) {
            SelectObject(dc, previous);
            DeleteObject(active);
        }
        if (oldBitmap && oldBitmap != HGDI_ERROR) SelectObject(dc, oldBitmap);
        if (dib) DeleteObject(dib);
        if (dc) DeleteDC(dc);
    }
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
        check(family.size() < LF_FACESIZE && family.find('\0') == std::string::npos,
              "invalid GDI face bytes");
        dc = CreateCompatibleDC(nullptr);
        check(dc != nullptr, "GDI memory DC unavailable");
        // RVA 0x41C80 uses a 48-byte header and two palette entries. The
        // renderer also writes labels 2 and 3 directly into the CPU pixels.
        struct Info { BITMAPINFOHEADER header; RGBQUAD colors[2]; } info{};
        static_assert(sizeof(info) == 48 && maskStride % 4 == 0);
        auto& h = info.header;
        h.biSize = sizeof(h);
        h.biWidth = maskStride;
        h.biHeight = -maskRows;
        h.biPlanes = 1;
        h.biBitCount = 8;
        h.biClrUsed = h.biClrImportant = 2;
        info.colors[1] = {255, 255, 255, 0};
        dib = CreateDIBSection(dc, reinterpret_cast<const BITMAPINFO*>(&info),
                               DIB_RGB_COLORS, &pixels, nullptr, 0);
        if (dib) oldBitmap = SelectObject(dc, dib);
        BITMAP checkDib{};
        if (!pixels || !oldBitmap || oldBitmap == HGDI_ERROR ||
            SetTextColor(dc, 0xFFFFFF) == CLR_INVALID || !SetBkMode(dc, TRANSPARENT) ||
            GetObjectW(dib, sizeof(checkDib), &checkDib) != sizeof(checkDib) ||
            checkDib.bmWidthBytes != maskStride || checkDib.bmHeight != maskRows ||
            checkDib.bmBitsPixel != 8 || checkDib.bmBits != pixels) {
            close();
            throw std::runtime_error("GDI glyph DIB unavailable");
        }
    }
    GdiFont(const GdiFont&) = delete;
    GdiFont& operator=(const GdiFont&) = delete;
    ~GdiFont() override { close(); }
    Byte* mask() override { return static_cast<Byte*>(pixels); }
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
    check(!family.empty() && family.size() < LF_FACESIZE &&
          std::all_of(family.begin(), family.end(), [](unsigned char c){return c >= 32 && c < 127;}),
          "expected an ASCII font family of 1 to 31 bytes");
    return systemFontBytes(family);
}
std::unique_ptr<Font> systemFontBytes(const std::string& family) {
    return std::make_unique<GdiFont>(family);
}
} // namespace fvp::glyph

namespace fvp {
namespace {
struct Enumeration {
    std::vector<FontRecord> records;
    bool error = false;
};
int CALLBACK receiveFont(const LOGFONTA* lf, const TEXTMETRICA*, DWORD type, LPARAM data) noexcept {
    auto& dest = *reinterpret_cast<Enumeration*>(data);
    const auto* item = reinterpret_cast<const ENUMLOGFONTEXA*>(lf);
    static_assert(offsetof(ENUMLOGFONTEXA, elfScript) == 156 && sizeof(*item) == 188);
    try {
        if (dest.records.size() < Fonts::maximum) {
            auto bytes = [](const auto& field) {
                return std::string(field, std::find(field, std::end(field), '\0'));
            };
            dest.records.push_back({bytes(lf->lfFaceName), bytes(item->elfScript), unsigned(type),
                                    unsigned(lf->lfCharSet)});
            return 1;
        }
    } catch (...) {
        // Never unwind through the Windows callback.
    }
    dest.error = true;
    return 0;
}
} // namespace
std::vector<FontRecord> systemFonts(unsigned charset) {
    check(charset == 128 || charset == 134, "unsupported font enumeration charset");
    Enumeration dest;
    LOGFONTA log{};
    log.lfCharSet = BYTE(charset);
    auto dc = GetDC(nullptr);
    check(dc != nullptr, "cannot enumerate fonts");
    EnumFontFamiliesExA(dc, &log, receiveFont, reinterpret_cast<LPARAM>(&dest), 0);
    check(ReleaseDC(nullptr, dc) && !dest.error, "font enumeration interrupted");
    return std::move(dest.records);
}
} // namespace fvp
#else
namespace fvp::glyph {
std::unique_ptr<Font> systemFontBytes(const std::string& s) {
    return systemFont(s);
}
std::unique_ptr<Font> systemFont(const std::string&) {
    throw std::runtime_error("GDI font mode requires Windows");
}
} // namespace fvp::glyph
namespace fvp {
std::vector<FontRecord> systemFonts(unsigned) {
    throw std::runtime_error("font enumeration requires Windows");
}
} // namespace fvp
#endif
