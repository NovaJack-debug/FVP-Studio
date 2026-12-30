"""Synthetic Win32 dialog replies and a bounded CRT formatting boundary."""
from unicorn import UC_HOOK_CODE
from oracle import EIP, ESP, EAX, MANAGER, HEAP, require

FOLDER = MANAGER + 0x6A7E78
BUFFER = HEAP + 0xF0000


def byte_stats(data):
    return [len(data), sum(i*v for i, v in enumerate(data, 1)) & 0xFFFFFFFF]


class SystemProbe:
    def __init__(self, r, confirm):
        self.r = r
        self.confirm = confirm
        self.posts = self.questions = self.messages = 0
        self.debug = []
        r.pack(FOLDER, "<I", 0x481364)
        for pc in (0x439F0A, 0x439F70, 0x439F8A, 0x439FA4, 0x439FB5, 0x439FD3, 0x439FDA,
                   0x442876, 0x44289B):
            r.cpu.hook_add(UC_HOOK_CODE, self.external, begin=pc, end=pc)

    def external(self, cpu, pc, size, _):
        r = self.r
        sp = cpu.reg_read(ESP)
        result, drop = 0, 0
        if pc == 0x439F0A:
            require(r.word(sp) == 4096 and r.heap < BUFFER, "debug buffer")
            result = BUFFER
        elif pc == 0x439FDA:
            require(r.word(sp) == BUFFER, "debug buffer release")
        elif pc in (0x439F70, 0x439F8A, 0x439FA4, 0x439FB5):
            dst, template, label = r.read(sp, "<3I")
            fmt = r.cstring(template)
            require(dst == BUFFER and fmt.startswith(b"%s\n"), "diagnostic destination or prefix")
            label = r.cstring(label)
            suffix = fmt[3:]
            if suffix in (b"false", b"true"):
                tag, data = int(suffix == b"true"), suffix
            elif suffix == b"%d":
                tag, data = 2, suffix % r.read(sp + 12, "<i")[0]
            elif suffix == b"%f":
                tag, data = 3, suffix % r.read(sp + 12, "<d")[0]
            elif suffix == b'"%s"':
                tag, data = 4, suffix % r.cstring(r.word(sp + 12))
            else:
                require(suffix.startswith(b"array {") and suffix.endswith(b"}"), "diagnostic type")
                tag, data = 6, b"[table]"  # normalize the localized warning
            text = label + b"\n" + data
            require(len(text) < 4096, "diagnostic too large")
            result = len(text)
            cpu.mem_write(dst, text + b"\0")
            self.debug = [tag, *byte_stats(label), *byte_stats(data)]
        elif pc == 0x44289B:
            window, message, w, l = r.read(sp, "<4I")
            require((window, message, w, l) == (r.word(MANAGER+12), 0x400, 0, 0), "exit message")
            self.posts += 1
            drop, result = 4, 1
        else:
            window, message, title, flags = r.read(sp, "<4I")
            require(window == r.word(MANAGER+12) and title == r.word(MANAGER+0x6A7E68),
                    "dialog owner/title")
            drop = 4
            if pc == 0x442876:
                require(flags == 0x24, "question flags")
                self.questions += 1
                result = 6 if self.confirm else 7
            else:
                require(flags == 0x10040 and message == BUFFER and self.debug, "debug flags")
                self.messages += 1
                result = 1
        r.regs([(EIP, pc+size), (ESP, sp+4*drop), (EAX, result)])

    def effect(self, name):
        r = self.r
        if name == "SysProjFolder":
            return byte_stats(r.cstring(r.word(FOLDER)))
        if name == "Debmess":
            return [self.messages, *self.debug]
        if name == "InputSetClick":
            return [r.word(MANAGER + 0x438)]
        if name == "ExitDialog":
            return [self.questions, self.posts, *(r.word(MANAGER+off) for off in
                    (0x428, 0x444, 0x43C, 0x440, 0x448)), *r.read(MANAGER + 0x424, "<BB")]
        raise ValueError("not a system probe")
