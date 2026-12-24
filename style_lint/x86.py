"""The size suffixes of x86 instructions, checked with llvm-mc.

An instruction lacks its size suffix where it assembles to the same bytes
as the mnemonic with a suffix added, and is not already the suffixed form
of a shorter mnemonic.
"""

import re

SUFFIXES = ("b", "w", "l", "q")
X87_SUFFIXES = ("s", "l", "t", "ll")
PREFIXES = {"lock", "rep", "repe", "repz", "repne", "repnz", "data16", "data32", "addr16",
            "addr32", "notrack", "xacquire", "xrelease", "cs", "ds", "es", "fs", "gs", "ss"}

LABEL_LINE_RE = re.compile(r"^\.Lsl(\d+)([a-z]*):")
ENCODING_RE = re.compile(r"encoding:\s*\[([^\]]*)\]")


class Instruction:
    def __init__(self, key, mnemonic, operands, mode, prefix=""):
        self.key = key
        self.mnemonic = mnemonic
        self.operands = operands
        self.mode = mode
        self.prefix = prefix

    def text(self, mnemonic):
        head = f"{self.prefix} " if self.prefix else ""
        return f"{head}{mnemonic} {self.operands}".rstrip()


def split_statement(stmt):
    """A statement's prefix, mnemonic, and operands, or None for one that
    is no instruction."""
    s = stmt.strip()
    if not s or s.startswith(".") or s.startswith("#"):
        return None
    m = re.match(r"^([A-Za-z_.$][\w.$]*)\s*:\s*(.*)$", s)
    if m:
        s = m.group(2).strip()
        if not s or s.startswith("."):
            return None
    words = s.split(None, 1)
    prefix = []
    while words and words[0].lower() in PREFIXES and len(words) > 1:
        prefix.append(words[0])
        words = words[1].split(None, 1)
    if not words:
        return None
    mnemonic = words[0]
    if not re.match(r"^[A-Za-z][A-Za-z0-9]*$", mnemonic):
        return None
    operands = words[1] if len(words) > 1 else ""
    return " ".join(prefix), mnemonic, operands


def variants(inst):
    """The lines to assemble for an instruction, by label suffix."""
    m = inst.mnemonic
    out = {"o": inst.text(m)}
    suffixes = X87_SUFFIXES if m.lower().startswith("f") else SUFFIXES
    for s in suffixes:
        out[s] = inst.text(m + s)
    for s in suffixes:
        if m.endswith(s) and len(m) > len(s) + 1:
            out["u" + s] = inst.text(m[: -len(s)])
    return out


def batch(instructions):
    """The llvm-mc input for a set of instructions."""
    lines = []
    mode = None
    for k, inst in enumerate(instructions):
        if inst.mode != mode:
            lines.append(f".code{inst.mode}")
            mode = inst.mode
        for tag, text in variants(inst).items():
            lines.append(f".Lsl{k}{tag}:")
            lines.append(text)
    return "\n".join(lines) + "\n"


def parse_encodings(output):
    enc = {}
    current = None
    for line in output.splitlines():
        line = line.strip()
        m = LABEL_LINE_RE.match(line)
        if m:
            current = (int(m.group(1)), m.group(2))
            continue
        e = ENCODING_RE.search(line)
        if e and current is not None and current not in enc:
            enc[current] = e.group(1).replace(" ", "")
    return enc


def missing_suffix(inst, k, enc):
    """The suffix an instruction lacks, or None.

    llvm-mc retries an unknown mnemonic with each suffix added, so a stem
    such as 'cal' assembles as 'call': a mnemonic is already suffixed only
    where its stem is a mnemonic of its own.
    """
    from .rules.asm_files import X86_MNEMONICS

    orig = enc.get((k, "o"))
    if orig is None:
        return None
    m = inst.mnemonic
    suffixes = X87_SUFFIXES if m.lower().startswith("f") else SUFFIXES
    for s in suffixes:
        stem = m[: -len(s)]
        if m.endswith(s) and stem.lower() in X86_MNEMONICS and enc.get((k, "u" + s)) == orig:
            return None
    for s in suffixes:
        if enc.get((k, s)) == orig:
            return s
    return None


def check(toolchain, instructions, triple):
    """Which instructions lack their size suffix: {index: suffix}."""
    if not instructions:
        return {}
    text = batch(instructions)
    rc, out, err = toolchain.run(["llvm-mc", f"-triple={triple}", "-show-encoding"], stdin=text,
                                 timeout=300)
    if rc is None:
        return {}
    enc = parse_encodings(out)
    found = {}
    for k, inst in enumerate(instructions):
        s = missing_suffix(inst, k, enc)
        if s is not None:
            found[k] = s
    return found


# Inline asm templates: their operands, put in as registers, memory, or
# immediates of each width in turn.

REGISTERS = {
    "a": ("rax", "eax", "ax", "al"), "b": ("rbx", "ebx", "bx", "bl"),
    "c": ("rcx", "ecx", "cx", "cl"), "d": ("rdx", "edx", "dx", "dl"),
    "S": ("rsi", "esi", "si", "sil"), "D": ("rdi", "edi", "di", "dil"),
}
WIDTHS = (64, 32, 16, 8)
IMMEDIATE = set("inNIJKLMeZsEFGHCX")
MEMORY = set("moVp")


def _register(letter, width, mode):
    names = REGISTERS.get(letter, REGISTERS["a"])
    index = WIDTHS.index(width)
    if mode == 32 and width == 64:
        return None
    name = names[index]
    if mode != 64 and name in ("sil", "dil"):
        return None
    return "%" + name


def operand_text(constraint, width, mode, modifier):
    c = constraint.lstrip("=+&%")
    c = c.replace("*", "")
    letters = [ch for ch in c if ch.isalpha()]
    if not letters:
        return None
    if any(ch in "rqQRlgabcdSDAU" for ch in letters):
        letter = next((ch for ch in letters if ch in "abcdSD"), "a")
        reg_width = {"k": 32, "w": 16, "b": 8, "q": 64, "h": 8}.get(modifier, width)
        if modifier == "h":
            return {"a": "%ah", "b": "%bh", "c": "%ch", "d": "%dh"}.get(letter, "%ah")
        if modifier == "a":
            return f"({_register(letter, 64 if mode == 64 else 32, mode)})"
        return _register(letter, reg_width, mode)
    if any(ch in MEMORY for ch in letters):
        if modifier in ("c", "P", "p"):
            return None
        return "(%rsp)" if mode == 64 else "(%esp)"
    if any(ch in IMMEDIATE for ch in letters):
        if modifier in ("c", "P", "p", "n"):
            return "1"
        return "$1"
    if "x" in letters or "v" in letters or "Y" in c:
        return "%xmm0"
    if "t" in letters or "u" in letters or "f" in letters:
        return "%st"
    return None


OPERAND_RE = re.compile(r"%(%|=|([a-zA-Z]?)(\d+|\[[A-Za-z_]\w*\]))")


def referenced(template, operands):
    """The indices of the operands a template uses."""
    names = {name: k for k, (name, _) in enumerate(operands) if name}
    out = []
    for m in OPERAND_RE.finditer(template):
        ref = m.group(3)
        if ref is None:
            continue
        k = names.get(ref[1:-1]) if ref.startswith("[") else int(ref)
        if k is not None and k not in out:
            out.append(k)
    return out


def substitute(template, operands, width, mode):
    """A template with its operands put in, or None where one cannot be.

    operands: a list of (name, constraint) in order. width is one width for
    them all, or a mapping from operand index to width.
    """
    names = {name: k for k, (name, _) in enumerate(operands) if name}
    failed = [False]

    def repl(m):
        if m.group(1) == "%":
            return "%"
        if m.group(1) == "=":
            return "0"
        modifier = m.group(2)
        ref = m.group(3)
        if ref.startswith("["):
            k = names.get(ref[1:-1])
        else:
            k = int(ref)
        if k is None or k >= len(operands):
            if modifier == "l":
                return ".Lstyle_label"
            failed[0] = True
            return ""
        if modifier == "l":
            return ".Lstyle_label"
        w = width.get(k, 32) if isinstance(width, dict) else width
        if modifier == "z":
            return {64: "q", 32: "l", 16: "w", 8: "b"}[w]
        text = operand_text(operands[k][1], w, mode, modifier)
        if text is None:
            failed[0] = True
            return ""
        return text

    out = OPERAND_RE.sub(repl, template)
    return None if failed[0] else out


def unescape(body):
    """A C string literal's contents, with its escapes read."""
    out = []
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "\\" and i + 1 < len(body):
            nxt = body[i + 1]
            out.append({"n": "\n", "t": "\t", "\\": "\\", '"': '"', "'": "'"}.get(nxt, nxt))
            i += 2
            continue
        out.append(ch)
        i += 1
    return "".join(out)
