"""Measure a requested family with Windows GDI. No font files are read by the test."""
from ctypes import (WinDLL, c_int, c_void_p, c_uint32, c_int32, c_char_p, c_wchar_p,
                    create_string_buffer, create_unicode_buffer)
from struct import unpack, unpack_from
from layout import require

dll = WinDLL("gdi32", use_last_error=True)


def api(name, ret, *args):
    f = getattr(dll, name)
    f.argtypes, f.restype = args, ret
    return f


I, P, D = c_int, c_void_p, c_uint32
create = api("CreateCompatibleDC", P, P)
destroy = api("DeleteDC", I, P)
new_font = api("CreateFontA", P, *([I]*13), c_char_p)
select = api("SelectObject", P, P, P)
delete = api("DeleteObject", I, P)
glyph = api("GetGlyphOutlineA", D, P, D, D, P, D, P, P)
metrics = api("GetOutlineTextMetricsA", D, P, D, P)
font_name = api("GetTextFaceW", I, P, I, c_wchar_p)
charset = api("GetTextCharset", I, P)
matrix = (c_int32*4)(65536, 0, 0, 65536)


class WinSource:
    def __init__(self, family):
        self.family = family if isinstance(family, bytes) else family.encode('ascii')
        self.entries = {}
        self.faces = set()
        self.heights = set()
        self.ascents = {}

    def ascent(self, height):
        if height not in self.ascents:
            self.get(height, 65, 0)
        return self.ascents[height]

    def get(self, height, code, bitmap):
        key = height, code, bitmap
        if key not in self.entries:
            self.entries[key] = self.read(*key)
        return self.entries[key]

    def read(self, height, code, bitmap):
        # Ruby mode 1 may ask for metrics before setting a height. Zero requests the GDI default.
        require(0 <= height <= 256 and 0 <= code <= 65535 and bitmap in (0, 1), "glyph request")
        dc = create(None)
        require(dc, "GDI DC")
        handle, old = None, None
        try:
            handle = new_font(-height, 0, 0, 0, 0, 0, 0, 0, 128, 0, 0, 0, 0, self.family)
            require(handle, "GDI font")
            old = select(dc, handle)
            require(old, "font selection")
            actual = create_unicode_buffer(64)
            require(font_name(dc, 64, actual), "font identity")
            self.faces.add((actual.value, charset(dc)))
            self.heights.add(height)
            outline = create_string_buffer(212)
            require(metrics(dc, len(outline), outline) == 212, "outline metrics")
            ascent = unpack_from("<i", outline.raw, 96)[0]
            self.ascents[height] = ascent
            info = create_string_buffer(20)
            n = glyph(dc, code, bitmap, info, 0, None, matrix)
            require(n < 0x4000, "GDI glyph extent")
            raw = b""
            if bitmap and n:
                buf = create_string_buffer(n)
                require(glyph(dc, code, bitmap, info, n, buf, matrix) == n, "GDI bitmap")
                raw = buf.raw
            box = unpack("<IIiihh", info.raw)
            if bitmap and raw:
                require(len(raw) == (box[0]+31)//32*4*box[1], "GDI bitmap pitch")
            return ascent, box, raw
        finally:
            if old:
                select(dc, old)
            if handle:
                delete(handle)
            destroy(dc)


def enumerate_fonts(charset_id):
    """Return bounded ANSI callback records to a local test without listing fonts."""
    from ctypes import WINFUNCTYPE, c_ssize_t, string_at
    require(charset_id in (128, 134), "font enumeration charset")
    user = WinDLL("user32", use_last_error=True)
    user.GetDC.argtypes, user.GetDC.restype = [P], P
    user.ReleaseDC.argtypes, user.ReleaseDC.restype = [P, P], I
    callback = WINFUNCTYPE(I, P, P, D, c_ssize_t)
    enum = api("EnumFontFamiliesExA", I, P, P, callback, c_ssize_t, D)
    records, failed = [], []

    @callback
    def receive(ptr, _tm, kind, _param):
        try:
            require(ptr and len(records) < 4096, "enum limit")
            raw = string_at(ptr, 188)
            name, script = (raw[start:start+32].split(b"\0")[0] for start in (28, 156))
            records.append((name, script, kind, raw[23]))
            return 1
        except Exception:
            failed.append(True)
            return 0

    dc = user.GetDC(None)
    require(dc, "font enumeration device")
    try:
        log = create_string_buffer(bytes(23)+bytes([charset_id])+bytes(36), 60)
        enum(dc, log, receive, 0, 0)
        require(not failed, "failed to read enum record")
    finally:
        require(user.ReleaseDC(None, dc), "enumeration release")
    return records
