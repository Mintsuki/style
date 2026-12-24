"""Assembly files."""

import os
import re

from ..findings import register
from ..lexer import IDENT, NUMBER, PUNCT
from . import file_check, project_check

# Each rule names the section of ASM_STYLE.md that holds it.

EXTENSION = register("asmfile.extension", "Scope and standards",
                     "Assembly sources are .S files, run through the C preprocessor.")
COLUMNS = register("asmfile.columns", "Layout",
                   "Labels and directives start at column 0, instructions at column 4 wherever "
                   "they are, with one space between a mnemonic and its operands, and a comment "
                   "on a line of its own takes the indentation of the line it describes.")
WRAP = register("asmfile.wrap", "Line length and wrapping",
                "A statement continued with a backslash breaks before an operator, which "
                "starts the next line, hanging so that what follows it lines up with the "
                "operand.")
CASE = register("asmfile.case", "Layout",
                "Mnemonics, registers, directives, and hex digits are lowercase.")
COMMENTS = register("asmfile.comments", "Comments",
                    "Assembly comments are // and /* */ ones, which the C preprocessor "
                    "strips, never # or the architecture's own comment character.")
TYPE_SIZE = register("asmfile.type-size", "Instructions and directives",
                     "Every function gets '.type name, %function' and '.size name, . - name' on "
                     "ELF targets, and every global data label '.type name, %object' and "
                     "'.size'.")
ALIGN = register("asmfile.align", "Instructions and directives",
                 "Alignment uses .balign, never .align.")
DIRECTIVE_FORM = register("asmfile.directive-form", "Instructions and directives",
                          "A directive that has equivalent spellings takes the one these rules "
                          "settle on: .globl, .short, .long, .quad, .asciz, .space, .set, "
                          ".balign, .section .text, '%' section and symbol types, .float, .if, "
                          "and .ifndef.")
LOCAL_LABELS = register("asmfile.local-labels", "Instructions and directives",
                        "Local labels are .L names.")
HEADER = register("asmfile.header", "Preprocessor and headers",
                  "A header that assembly includes holds nothing but macros, or keeps the rest "
                  "under #ifndef __ASSEMBLER__.")

X86_MNEMONICS = set("""
aaa aad aam aas adc adcx add addpd addps addsd addss adox and andn andnpd andnps andpd andps
bextr blsi blsmsk blsr bound bsf bsr bswap bt btc btr bts bzhi call cbw cdq cdqe clac clc cld
clflush clflushopt cli clts clwb cmc cmov cmova cmovae cmovb cmovbe cmovc cmove cmovg cmovge
cmovl cmovle cmovna cmovnae cmovnb cmovnbe cmovnc cmovne cmovng cmovnge cmovnl cmovnle cmovno
cmovnp cmovns cmovnz cmovo cmovp cmovpe cmovpo cmovs cmovz cmp cmps cmpsb cmpsd cmpsq cmpsw
cmpxchg cmpxchg16b cmpxchg8b cpuid cqo crc32 cwd cwde daa das dec div emms enter fninit fnstcw
fnstsw fxrstor fxsave getsec hlt idiv imul in inc ins insb insd insw int int3 into invd invept
invlpg invlpga invpcid invvpid iret iretd iretq ja jae jb jbe jc jcxz je jecxz jg jge jl jle jmp
jna jnae jnb jnbe jnc jne jng jnge jnl jnle jno jnp jns jnz jo jp jpe jpo jrcxz js jz lahf lar
lddqu ldmxcsr lds lea leave les lfence lfs lgdt lgs lidt lldt lmsw lock lods lodsb lodsd lodsq
lodsw loop loope loopne lret lsl lss ltr lzcnt mfence monitor mov movabs movapd movaps movbe
movd movdqa movdqu movnti movq movs movsb movsd movsq movss movsw movsx movsxd movzx mul mulx
mwait neg nop not or out outs outsb outsd outsw pause pdep pext pop popa popad popcnt popf popfd
popfq por prefetch prefetchnta prefetcht0 prefetchw push pusha pushad pushf pushfd pushfq pxor
rcl rcr rdfsbase rdgsbase rdmsr rdpid rdpkru rdpmc rdrand rdseed rdtsc rdtscp rep repe repne
repnz repz ret retf retq rol ror rorx rsm sahf sal sar sarx sbb scas scasb scasd scasq scasw
seta setae setb setbe setc sete setg setge setl setle setna setnae setnb setnbe setnc setne
setng setnge setnl setnle setno setnp setns setnz seto setp setpe setpo sets setz sfence sgdt
shl shld shlx shr shrd shrx sidt skinit sldt smsw stac stc std stgi sti stmxcsr stos stosb
stosd stosq stosw str sub swapgs syscall sysenter sysexit sysret test tzcnt ud2 verr verw vmcall
vmclear vmfunc vmlaunch vmload vmmcall vmptrld vmptrst vmread vmresume vmrun vmsave vmwrite
vmxoff vmxon wait wbinvd wrfsbase wrgsbase wrmsr wrpkru xabort xadd xbegin xchg xend xgetbv
xlat xor xorpd xorps xrstor xrstors xsave xsavec xsaveopt xsaves xsetbv xtest
""".split())

OTHER_MNEMONICS = set("""
adr adrp b bl blr br cbz cbnz csel dmb dsb eret hvc isb ldp ldr ldrb ldrh ldxr ldar mrs msr movk
movz orr sev smc stp strb strh stxr stlr svc tbz tbnz wfe wfi
auipc beq bge bgeu blt bltu bne csrr csrrc csrrs csrrw csrw csrs csrc ecall ebreak fence jal
jalr la lb lbu ld lh lhu li lui lw lwu mret sb sd sh sret sw wfi
""".split())


def is_mnemonic(word):
    w = word.lower()
    if w in X86_MNEMONICS or w in OTHER_MNEMONICS:
        return True
    # A suffixed x86 mnemonic, such as movq or setab.
    return len(w) > 2 and w[-1] in "bwlq" and w[:-1] in X86_MNEMONICS


def code_spans(ctx):
    """Extra code spans beyond the lexer's tokens: none, as the lexer
    already covers what assembly lines hold."""
    return []


# A label may hold the parameters of a GNU as macro, as in exc_\vector or
# .Lstub\@, and the \() that ends one before more of the name, as in
# .Lstub_\n\()_done.
LABEL_RE = re.compile(r"^([A-Za-z_.$\\](?:[A-Za-z0-9_.$\\@]|\(\))*|\d+):")
HEX_RE = re.compile(r"\b0[xX][0-9A-Fa-f]+\b")
REGISTER_RE = re.compile(r"%([A-Za-z][A-Za-z0-9]*)")


# A GNU as macro: its name and where it is, its parameters, each with where it
# is, and the first statement of its body, which decides where its uses go:
# at column 0 where that is a directive or a label, as for a C macro that
# stands for those, and 4 spaces in where it is an instruction.
class GasMacro:
    def __init__(self, name, line, col, params, first):
        self.name = name
        self.line = line
        self.col = col
        self.params = params
        self.first = first


COND_RE = re.compile(r"^\.(?:if\w*|else\w*|endif)\b", re.IGNORECASE)
# Unwind information, which only describes the code around it.
ANNOTATION_RE = re.compile(r"^\.(?:cfi_\w+|seh_\w+)\b", re.IGNORECASE)
MACRO_DEF_RE = re.compile(r"^(\.macro\s+)([A-Za-z_.$][\w.$]*)(.*)$", re.IGNORECASE)
MACRO_PARAM_RE = re.compile(r"([A-Za-z_.$][\w.$]*)(?::\w+)?(?:\s*=\s*(?:\"[^\"]*\"|[^,\s]+))?")


def gas_macros(ctx, lines=None):
    """The GNU as macros that a file defines, by name."""
    if lines is None:
        lines = asm_lines(ctx)
    out = {}
    i = 0
    while i < len(lines):
        al = lines[i]
        content = al.text.strip()
        m = MACRO_DEF_RE.match(content)
        if not m or al.continued:
            i += 1
            continue
        start = al.text.index(content)
        name_col = start + len(m.group(1))
        params = []
        rest_col = name_col + len(m.group(2))
        rest = m.group(3)
        for pm in MACRO_PARAM_RE.finditer(rest):
            params.append((pm.group(1), rest_col + pm.start(1)))
        first = ""
        depth = 1
        j = i + 1
        while j < len(lines):
            t = lines[j].text.strip()
            if re.match(r"^\.macro\b", t, re.IGNORECASE):
                depth += 1
            elif re.match(r"^\.endm\b", t, re.IGNORECASE):
                depth -= 1
                if depth == 0:
                    break
            # What the body expands to starts past its conditions, whose
            # directives assemble nothing of their own, and past the unwind
            # information that describes it.
            if not first and not lines[j].continued and not COND_RE.match(t) \
                    and not ANNOTATION_RE.match(t):
                first = t
            j += 1
        out[m.group(2)] = GasMacro(m.group(2), al.line, name_col, params, first)
        i = j + 1
    return out


def _gas_macro_indent(m, macros, gas, seen=None):
    """Where a use of a GNU as macro goes: 0, 4, or None for any column, as for
    one with an empty body."""
    first = m.first
    if not first:
        return None
    if first.startswith(".") or LABEL_RE.match(first):
        return 0
    word = re.match(r"[A-Za-z_][A-Za-z0-9_]*", first)
    if word:
        inner = gas.get(word.group(0))
        seen = seen or set()
        if inner is not None and inner.name not in seen:
            seen.add(m.name)
            return _gas_macro_indent(inner, macros, gas, seen)
        if word.group(0) in macros:
            body = "".join(t.text + " " for t in macros[word.group(0)].body).strip()
            if body.startswith(".") or re.match(r"^[A-Za-z_.]\w*\s*:", body):
                return 0
            if not body:
                return None
    return 4


class AsmLine:
    def __init__(self, line, text, indent, continued=False):
        self.line = line
        self.text = text
        self.indent = indent
        # Whether a backslash joins the line to the one before it, as the
        # preprocessor does, so that it goes on with that line's statement.
        self.continued = continued


def asm_lines(ctx):
    """Each line of assembly, with its C comments blanked out."""
    src = ctx.source
    chars = {}
    for c in ctx.lexed.comments:
        for line in range(c.line, c.end_line + 1):
            raw = src.line(line)
            start = c.col if line == c.line else 0
            end = c.end_col if line == c.end_line else len(raw)
            chars.setdefault(line, []).append((start, end))
    directive_lines = set()
    for d in ctx.lexed.directives:
        # A # comment, which reads as an unknown directive, is reported as
        # one and is no assembly.
        for line in range(d.line, d.end_line + 1):
            directive_lines.add(line)
    out = []
    continued = False
    for n, raw in enumerate(src.lines, 1):
        if n in directive_lines:
            continued = False
            continue
        text = raw
        for start, end in chars.get(n, []):
            text = text[:start] + " " * (end - start) + text[end:]
        text = text.rstrip()
        joined = continued
        continued = text.endswith("\\")
        if not text.strip():
            continue
        indent = len(text) - len(text.lstrip(" "))
        out.append(AsmLine(n, text, indent, joined))
    return out


@file_check
def check(ctx):
    if not ctx.is_asm:
        return
    ext = os.path.splitext(ctx.rel)[1]
    if ext != ".S":
        ctx.report(EXTENSION, (1, 0), f"assembly sources are .S files, run through the C "
                   f"preprocessor, not {ext}")
    for d in ctx.lexed.directives:
        if not d.known:
            ctx.report(COMMENTS, d.hash, "a # comment can read as a directive: assembly "
                       "comments are // or /* */")
    lines = asm_lines(ctx)
    macros = {m.name: m for m in ctx.pp.macros}
    gas = gas_macros(ctx, lines)
    functions = set()
    objects = set()
    sizes = set()
    labels = []
    section_code = True
    globals_ = set()
    for al in lines:
        if al.continued:
            continue
        content = al.text.strip()
        if content.startswith(".type") or content.startswith(".size"):
            _type_size_form(ctx, al, content, functions, sizes, objects)
        gm = re.match(r"^\.(?:global|globl)\s+(.*)$", content)
        if gm:
            # One directive may name several symbols.
            globals_.update(n.strip() for n in gm.group(1).split(",") if n.strip())
        sm = SIZE_RE.match(content)
        if sm:
            labels.append((al.line, None, sm.group(1), None))
    statement = []
    for idx, al in enumerate(lines):
        if al.continued:
            # The rest of a statement, whose columns its first line gives.
            _continuation(ctx, statement, al)
            statement.append(al)
            _hex(ctx, al)
            continue
        statement = [al]
        content = al.text.strip()
        rest = content
        m = LABEL_RE.match(content)
        if m:
            name = m.group(1)
            if al.indent != 0:
                ctx.report(COLUMNS, (al.line, al.indent), "labels start at column 0")
            labels.append((al.line, name, section_code, _label_kind(lines, idx, section_code)))
            rest = content[m.end():].strip()
            if rest:
                ctx.report(COLUMNS, (al.line, al.text.index(rest, al.indent + m.end())),
                           "an instruction after a label goes on a line of its own, indented 4 "
                           "spaces")
                continue
            continue
        word = rest.split()[0] if rest.split() else ""
        if word.startswith("."):
            section_code = _section(word, rest, section_code)
            if al.indent != 0:
                ctx.report(COLUMNS, (al.line, al.indent), "directives start at column 0")
            if word != word.lower():
                ctx.report(CASE, (al.line, al.indent), f"directives are lowercase: "
                           f"'{word.lower()}'")
            if word.lower() == ".align":
                ctx.report(ALIGN, (al.line, al.indent), "'.align' means bytes on some "
                           "architectures and a power of two on others: use .balign")
            form = directive_form(rest)
            if form is not None:
                ctx.report(DIRECTIVE_FORM, (al.line, al.indent), form)
            _hex(ctx, al)
            continue
        if ASSIGNMENT_RE.match(rest):
            ctx.report(DIRECTIVE_FORM, (al.line, al.indent), directive_form(rest))
            continue
        name = re.match(r"[A-Za-z_][A-Za-z0-9_]*", word)
        if name and name.group(0) in macros:
            _macro_line(ctx, al, macros[name.group(0)])
            continue
        if name and name.group(0) == word and word in gas:
            want = _gas_macro_indent(gas[word], macros, gas)
            if want is not None and al.indent != want:
                what = "directives and labels start at column 0" if want == 0 else (
                    "instructions are indented 4 spaces")
                ctx.report(COLUMNS, (al.line, al.indent), f"{word} stands for what it expands to, "
                           f"and {what}")
            _hex(ctx, al)
            continue
        if al.indent != 4:
            ctx.report(COLUMNS, (al.line, al.indent), f"instructions are indented 4 spaces: "
                       f"column 5, not {al.indent + 1}")
        mnemonic = word
        after = rest[len(mnemonic):]
        if after and not after.startswith(" "):
            pass
        elif after.startswith("  ") and after.strip():
            ctx.report(COLUMNS, (al.line, al.indent + len(mnemonic)), "one space between a "
                       "mnemonic and its operands")
        if mnemonic != mnemonic.lower():
            ctx.report(CASE, (al.line, al.indent), f"mnemonics are lowercase: "
                       f"'{mnemonic.lower()}'")
        for rm in REGISTER_RE.finditer(al.text):
            if rm.group(1) != rm.group(1).lower():
                ctx.report(CASE, (al.line, rm.start()), f"registers are lowercase: "
                           f"'%{rm.group(1).lower()}'")
                break
        _hex(ctx, al)
        _trailing_hash(ctx, al)
    _comment_indents(ctx, macros, gas)
    _labels(ctx, labels, functions, sizes, globals_, objects)


# Directives that have equivalent spellings, and the one these rules settle
# on, for assembly files and asm templates alike.
DIRECTIVE_FORMS = {
    ".global": ".globl",
    ".hword": ".short", ".value": ".short", ".2byte": ".short", ".dc.w": ".short",
    ".int": ".long", ".4byte": ".long", ".dc.l": ".long",
    ".8byte": ".quad", ".dword": ".quad",
    ".string": ".asciz",
    ".skip": ".space", ".zero": ".space",
    ".equ": ".set",
    ".p2align": ".balign",
    ".text": ".section .text", ".data": ".section .data", ".bss": ".section .bss",
    ".single": ".float",
    ".ifne": ".if", ".ifnotdef": ".ifndef",
}
# The '@' section types, which ARM reads as the start of a comment.
SECTION_TYPE_RE = re.compile(r"@(progbits|nobits|note|init_array|fini_array|preinit_array)\b")
# A symbol given its value by '=', as .set gives it; '. =' moves the
# location counter instead.
ASSIGNMENT_RE = re.compile(r"^(?!\.\s*=)[A-Za-z_.$][\w.$]*\s*=(?!=)")


def directive_form(text):
    """What a statement of assembly spells otherwise than these rules settle
    on, as a message, or None."""
    words = text.split()
    word = words[0] if words else ""
    lower = word.lower()
    if lower == ".word":
        return ("'.word' is 2 bytes on some architectures and 4 on others: '.short' for 2 "
                "bytes, '.long' for 4")
    if lower in DIRECTIVE_FORMS:
        want = DIRECTIVE_FORMS[lower]
        note = ", with the alignment in bytes" if lower == ".p2align" else ""
        return f"'{word}' is spelled '{want}'{note}"
    if lower in (".section", ".pushsection"):
        m = SECTION_TYPE_RE.search(text)
        if m:
            return (f"'@{m.group(1)}' is spelled '%{m.group(1)}', as '@' starts a comment on "
                    "ARM")
        return None
    if ASSIGNMENT_RE.match(text):
        return "a symbol takes its value from '.set', not from '='"
    return None


# Directives that emit data, which make the label before them a data label.
DATA_DIRECTIVES = {
    ".byte", ".short", ".hword", ".word", ".int", ".long", ".quad", ".octa", ".2byte",
    ".4byte", ".8byte", ".ascii", ".asciz", ".string", ".zero", ".space", ".skip", ".fill",
    ".float", ".single", ".double", ".dc", ".ds",
}
SECTION_DIRECTIVES = {".section", ".text", ".data", ".bss", ".rodata", ".pushsection",
                      ".popsection", ".previous"}


def _label_kind(lines, idx, section_code):
    """Whether a label names code or data: what follows it in its section
    says, data directives or instructions."""
    if not section_code:
        return "data"
    for al in lines[idx + 1:]:
        if al.continued:
            continue
        content = al.text.strip()
        m = LABEL_RE.match(content)
        if m:
            content = content[m.end():].strip()
            if not content:
                continue
        word = content.split()[0].lower()
        if word.startswith("."):
            if word in DATA_DIRECTIVES or word in SECTION_DIRECTIVES:
                return "data"
            # Alignment, symbols' attributes, and the like say nothing.
            continue
        return "code"
    return "data"


OPERATORS = ("<<", ">>", "<=", ">=", "==", "!=", "&&", "||", "|", "&", "^", "+", "-", "*",
             "/", "%", "<", ">", "?", ":")


def _continuation(ctx, statement, al):
    """A continued line starts with the operator it breaks before, hanging so
    that what follows it lines up with the operand, or with what an open
    parenthesis holds."""
    first = statement[0]
    prev = statement[-1]
    before = prev.text.rstrip()[:-1].rstrip()
    if before.endswith(OPERATORS):
        ctx.report(WRAP, (prev.line, len(before) - 1), "a line breaks before an operator, "
                   "which starts the continuation line, not after one")
        return
    text = al.text[al.indent:]
    op = next((o for o in OPERATORS if text.startswith(o + " ")), None)
    if op is None:
        ctx.report(WRAP, (al.line, al.indent), "a continued line starts with the operator it "
                   "breaks before")
        return
    content = first.text.strip()
    m = LABEL_RE.match(content)
    if m:
        content = content[m.end():].strip()
    word = content.split()[0]
    operand = first.text.index(word, first.indent) + len(word)
    while operand < len(first.text) and first.text[operand] == " ":
        operand += 1
    allowed = {operand}
    for line in statement:
        depth = []
        for i, ch in enumerate(line.text):
            if ch == "(":
                depth.append(i + 1)
            elif ch == ")" and depth:
                depth.pop()
        allowed.update(depth)
    got = al.indent + len(op) + 1
    if got not in allowed:
        want = min(allowed, key=lambda c: abs(c - got))
        ctx.report(WRAP, (al.line, al.indent), f"what follows a hanging operator lines up with "
                   f"the operand: column {want + 1}, not {got + 1}")


def _comment_indents(ctx, macros, gas):
    src = ctx.source
    comment_only = set()
    for c in ctx.lexed.comments:
        if src.line(c.line)[:c.col].strip():
            continue
        tail = src.line(c.end_line)[c.end_col:].strip()
        if not tail:
            comment_only.update(range(c.line, c.end_line + 1))
    for c in ctx.lexed.comments:
        if c.line not in comment_only:
            continue
        want = None
        for n in range(c.end_line + 1, len(src.lines) + 1):
            if n in comment_only or not src.line(n).strip():
                continue
            want = _line_indent(src.line(n).strip(), macros, gas)
            break
        if want is not None and c.col != want:
            ctx.report(COLUMNS, (c.line, c.col), f"a comment takes the indentation of the line "
                       f"it describes: column {want + 1}, not {c.col + 1}")


def _line_indent(content, macros, gas):
    """Where a line of assembly belongs: column 0 for labels, directives,
    and preprocessor lines, else 4."""
    if content.startswith("#") or content.startswith(".") or LABEL_RE.match(content):
        return 0
    word = re.match(r"[A-Za-z_][A-Za-z0-9_]*", content)
    if word and word.group(0) in gas and content.split()[0] == word.group(0):
        want = _gas_macro_indent(gas[word.group(0)], macros, gas)
        return 4 if want is None else want
    if word and word.group(0) in macros:
        body = "".join(t.text + " " for t in macros[word.group(0)].body).strip()
        if body.startswith(".") or re.match(r"^[A-Za-z_.]\w*\s*:", body):
            return 0
    return 4


def _section(word, rest, current):
    w = word.lower()
    if w == ".text":
        return True
    if w in (".data", ".bss", ".rodata"):
        return False
    if w in (".section", ".pushsection"):
        args = rest[len(word):].strip()
        name = args.split(",")[0].strip()
        flags = args.split(",")[1].strip() if "," in args else ""
        if name.startswith(".text") or "x" in flags.strip('"'):
            return True
        return False
    return current


def _macro_line(ctx, al, m):
    """A C macro that stands for a directive, a label, or instructions."""
    body = "".join(t.text + " " for t in m.body).strip()
    if body.startswith(".") or ":" in body.split()[0:1] or re.match(r"^[A-Za-z_.]\w*\s*:", body):
        want = 0
    else:
        want = 4 if body else al.indent
    if al.indent != want:
        what = "directives and labels start at column 0" if want == 0 else (
            "instructions are indented 4 spaces")
        ctx.report(COLUMNS, (al.line, al.indent), f"{m.name} stands for what it expands to, and "
                   f"{what}")


def _hex(ctx, al):
    for hm in HEX_RE.finditer(al.text):
        text = hm.group(0)
        if text != text.lower():
            ctx.report(CASE, (al.line, hm.start()), f"hex digits are lowercase: "
                       f"'{text.lower()}'")
            return


def _trailing_hash(ctx, al):
    idx = al.text.find("#", al.indent)
    while idx >= 0:
        nxt = al.text[idx + 1 : idx + 2]
        if nxt in ("", " "):
            ctx.report(COMMENTS, (al.line, idx), "a trailing # comment breaks on ARM and "
                       "AArch64: assembly comments are // or /* */")
            return
        idx = al.text.find("#", idx + 1)


TYPE_RE = re.compile(r"^\.type\s+([A-Za-z_.$][\w.$]*)\s*,\s*([@%#]?\w+)\s*$")
SIZE_RE = re.compile(r"^\.size\s+([A-Za-z_.$][\w.$]*)\s*,\s*(.*)$")


def _type_size_form(ctx, al, content, functions, sizes, objects):
    m = TYPE_RE.match(content)
    if m:
        name, kind = m.group(1), m.group(2)
        if kind.lstrip("@%#") == "function":
            functions.add(name)
            want = f".type {name}, %function"
            if content != want:
                ctx.report(TYPE_SIZE, (al.line, al.indent), f"a function's type is "
                           f"'{want}', as %function works on every architecture")
        elif kind.lstrip("@%#") == "object":
            objects.add(name)
            want = f".type {name}, %object"
            if content != want:
                ctx.report(TYPE_SIZE, (al.line, al.indent), f"a data label's type is "
                           f"'{want}', as %object works on every architecture")
        return
    m = SIZE_RE.match(content)
    if m:
        name = m.group(1)
        sizes.add(name)
        if m.group(2).replace(" ", "") == f".-{name}":
            want = f".size {name}, . - {name}"
            if content != want:
                ctx.report(TYPE_SIZE, (al.line, al.indent), f"a function's size is '{want}'")


def _labels(ctx, labels, functions, sizes, globals_=frozenset(), objects=frozenset()):
    current = None
    labels.sort(key=lambda x: x[0])
    for line, name, code, kind in labels:
        if name is not None and "\\" in name:
            # A label in a GNU as macro, made of its parameters.
            continue
        if name is None:
            # A .size closes its function.
            if code == current:
                current = None
            continue
        if name.isdigit():
            ctx.report(LOCAL_LABELS, (line, 0), f"the local label '{name}' is a .L name")
            continue
        if name.startswith(".L"):
            continue
        if kind == "data":
            if name in globals_ and ctx.config.elf:
                if name not in objects:
                    ctx.report(TYPE_SIZE, (line, 0), f"the data label {name} gets '.type {name}, "
                               f"%object' and '.size {name}, . - {name}'")
                elif name not in sizes:
                    ctx.report(TYPE_SIZE, (line, 0), f"the data label {name} gets '.size {name}, "
                               f". - {name}' after its data")
                continue
            if code and current is not None and current in functions:
                ctx.report(LOCAL_LABELS, (line, 0), f"'{name}' sits inside {current}, so it is "
                           "a .L name")
                continue
            if not code:
                current = None
            continue
        if name in functions:
            current = name
            if ctx.config.elf and name not in sizes:
                ctx.report(TYPE_SIZE, (line, 0), f"the function {name} gets '.size {name}, . - "
                           f"{name}' after it")
            continue
        if current is not None and current in functions and current not in (name,):
            if name in globals_ or "\\" in name:
                # A global symbol, such as one C code reaches, cannot be a
                # local label.
                continue
            ctx.report(LOCAL_LABELS, (line, 0), f"'{name}' sits inside {current}, so it is a "
                       ".L name")
            continue
        if ctx.config.elf:
            ctx.report(TYPE_SIZE, (line, 0), f"the function {name} gets '.type {name}, "
                       f"%function' and '.size {name}, . - {name}'")
        current = name


_ = (IDENT, NUMBER, PUNCT)


@project_check
def check_assembly_headers(project, contexts, options):
    """The headers that assembly files include, directly or through other
    headers, hold nothing but directives outside #ifndef __ASSEMBLER__."""
    by_path = {c.path: c for c in contexts}
    seen = set()
    queue = [c for c in contexts if c.is_asm and c.pp is not None]
    while queue:
        ctx = queue.pop()
        for inc in ctx.pp.includes:
            path = project.resolve_include(ctx, inc)
            if path is None or path in seen:
                continue
            seen.add(path)
            header = by_path.get(path)
            if header is None or header.pp is None:
                continue
            queue.append(header)
            _assembly_header(header)
    return []


def _assembly_header(ctx):
    for tok in ctx.lexed.code:
        if not _hidden_from_assembly(ctx, ctx.pp.branch_of_token(tok)):
            ctx.report(HEADER, tok, "assembly includes this header, so it holds nothing but "
                       "macros, or keeps the rest under '#ifndef __ASSEMBLER__'")
            return


def _hidden_from_assembly(ctx, br):
    """Whether a branch, or one around it, is one that the assembler skips:
    the first of '#ifndef __ASSEMBLER__', or the #else of '#ifdef
    __ASSEMBLER__'."""
    from ..pp import join_tokens

    while br is not None:
        opener = br.group.opener
        text = join_tokens(opener.tokens)
        negative = (opener.name == "ifndef" and text == "__ASSEMBLER__") or (
            opener.name == "if" and text == "!defined(__ASSEMBLER__)"
        )
        positive = (opener.name == "ifdef" and text == "__ASSEMBLER__") or (
            opener.name == "if" and text == "defined(__ASSEMBLER__)"
        )
        if (negative and br.index == 0) or (positive and br.index == 1):
            return True
        br = br.group.parent
    return False
