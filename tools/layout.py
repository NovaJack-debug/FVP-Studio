"""Offline metadata reader for the seven pinned FVP HD x86 builds.

All public addresses in the database are RVAs. No game files are loaded as
modules. Each signature below describes one compiler layout only.
"""
from hashlib import sha256
import json
from pathlib import Path
import re
import struct

ROOT = Path(__file__).resolve().parents[1]
DB = ROOT / "db"
BASE = 0x400000


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(name):
    return json.loads((DB / (name + ".json")).read_text(encoding="utf-8"))


def json_text(data):
    return json.dumps(data, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def checked_file(path, digest, size_limit):
    require(0 < path.stat().st_size <= size_limit, f"unexpected size for {path.name}")
    data = path.read_bytes()
    require(sha256(data).hexdigest() == digest, f"unrecognized SHA-256 for {path.name}")
    return data


def select_games(paths, all_seven=False):
    """Find complete, matching local pairs. Never search recursively."""
    found = {}
    for folder in paths:
        folder = Path(folder)
        require(folder.is_dir(), "expected a directory per game")
        seen = False
        for p in read_json("profiles"):
            if (folder / p["exe"]).is_file():
                seen = True
                require(p["id"] not in found, "duplicate game " + p["id"])
                found[p["id"]] = folder
        require(seen, "no supported EXE found in one of the directories")
    profiles = read_json("profiles")
    if all_seven:
        require(len(found) == len(profiles) == 7, "need the seven distinct reference builds")
    for p in profiles:
        if p["id"] in found:
            folder = found[p["id"]]
            image = checked_file(folder / p["exe"], p["exe_sha256"], 2 << 20)
            script = checked_file(folder / p["hcb"], p["hcb_sha256"], 64 << 20)
            yield p, Image(image, p), script


class Image:
    def __init__(self, data, profile):
        self.profile = profile
        pe = struct.unpack_from("<I", data, 60)[0]
        signature, machine, count = struct.unpack_from("<4sHH", data, pe)
        require((signature, machine) == (b"PE\0\0", 0x14C), "expected x86 PE")
        optional = pe + 24
        require(struct.unpack_from("<H", data, optional)[0] == 0x10B, "expected PE32")
        require(struct.unpack_from("<I", data, optional + 28)[0] == BASE, "image base changed")
        self.import_directory = struct.unpack_from("<2I", data, optional + 104)
        section = optional + struct.unpack_from("<H", data, pe + 20)[0]
        self.sections = {}
        for i in range(count):
            name, _, rva, size, raw = struct.unpack_from("<8s4I", data, section + i * 40)
            key = name.rstrip(b"\0").decode("ascii")
            if key in (".text", ".rdata", ".data"):
                require(raw + size <= len(data), "bad section size")
                self.sections[key] = (BASE + rva, data[raw:raw + size])
        require(sha256(self.sections[".text"][1]).hexdigest() == profile["text_sha256"],
                "different code section")

    def block(self, va, size):
        for start, data in self.sections.values():
            if start <= va and va + size <= start + len(data):
                return data[va - start:va - start + size]
        raise ValueError(f"no file bytes at {va:#x}")

    def unpack(self, va, fmt):
        return struct.unpack(fmt, self.block(va, struct.calcsize(fmt)))

    def name(self, va):
        raw = self.block(va, 64).split(b"\0", 1)[0]
        require(0 < len(raw) < 64, "unexpected native name")
        return raw.decode("ascii")

    def import_name(self, iat):
        thunk, = self.unpack(iat, "<I")
        if not thunk & 0x80000000:
            return self.name(BASE + thunk + 2)
        # PE32 ordinal imports have no hint/name record. Identify the
        # owning descriptor and retain the DLL and ordinal without guessing.
        directory, length = self.import_directory
        require(20 <= length <= 65536, "invalid import directory")
        for offset in range(0, length-19, 20):
            _, _, _, name, first = self.unpack(BASE+directory+offset, "<5I")
            if not first:
                break
            start = BASE+first
            if 0 <= iat-start < 4096 and (iat-start) % 4 == 0 and all(
                    self.unpack(entry, "<I")[0] for entry in range(start, iat+1, 4)):
                return f"{self.name(BASE+name)}!#{thunk & 0xffff}"
        raise ValueError("unknown ordinal import")

    def modes(self):
        return [dict(mode=i, width=w, height=h) for i, (w, h) in
                enumerate(struct.iter_unpack("<hh", self.block(0x45DB50, 16 * 4)))]

    def dispatch(self):
        """40 consecutive stores of native handler pointers, in opcode order."""
        result = []
        for op in range(40):
            site = 0x4463E0 + 10 * op
            instruction, target, handler = self.unpack(site, "<HII")
            require(instruction == 0x05C7 and target == 0x4815E0 + 4 * op,
                    "unknown opcode initialiser")
            require(0x401000 <= handler < 0x45D000, "handler outside code")
            result.append(dict(opcode=op, handler_rva=handler - BASE, init_rva=site - BASE))
        return result

    def registrations(self):
        """Decode the repeated compiler-generated calls to RegisterNative.

        A second, independent extraction in oracle.py observes all six stack
        arguments on the CPU. Registration position is never a script ID.
        """
        first = 0x43F8D0
        code = self.block(first, 0x440E51 - first)
        previous = 0
        result = []
        for i in range(len(code) - 4):
            if code[i] != 0xE8:
                continue
            target = first + i + 5 + struct.unpack_from("<i", code, i + 1)[0]
            if target != 0x4387D0:
                continue
            setup = code[previous:i]
            previous = i + 5
            names = re.findall(rb"\x68(..\x45\x00)", setup, re.S)
            funcs = re.findall(rb"[\xb9\xba](..[\x43\x44]\x00)", setup, re.S)
            counts = re.findall(rb"\x6a([\x01-\x12])", setup, re.S)
            require(len(names) == len(funcs) == 1 and len(counts) <= 1,
                    "unknown native call pattern")
            if not counts:
                require(b"\x33\xd2" in setup and b"\x52\x89" in setup,
                        "unrecognized zero argument count")
            name_va = int.from_bytes(names[0], "little")
            name = self.name(name_va)
            require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]+", name), "unexpected API name")
            result.append(dict(registration=len(result), name=name,
                               arity=counts[0][0] if counts else 0,
                               handler_rva=int.from_bytes(funcs[0], "little") - BASE,
                               call_rva=first + i - BASE, name_rva=name_va - BASE))
        require(len(result) == len({item["name"] for item in result}) == 149,
                "registration count mismatch")
        return result

    def font_charset(self):
        require(self.import_name(0x45D040) == "EnumFontFamiliesExA", "font import changed")
        return self.unpack(0x444364, "<I")[0]
