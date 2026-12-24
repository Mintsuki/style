"""Types and literals."""

import re

from .. import cst
from ..findings import register
from ..lexer import CHAR, IDENT, NUMBER, STRING
from . import file_check, project_check
from .naming import _declarator_name

S = "Types and literals"

BARE_UNSIGNED = register("type.unsigned", S, "Never bare unsigned: write unsigned int.")
INT_SPELLING = register("type.int-spelling", S,
                        "long, short, and their combinations take no int, and signed int and "
                        "bare signed are written int.")
SIZE_T = register("type.size-t", S,
                  "Loop iterators, counts, and indices are size_t, unless there is a good "
                  "reason not to.", judgement=True)
ENUM = register("type.enum", S, "No C enums: macros, or constexpr objects in C23, and integers.")
BITFIELD = register("type.bitfield", S, "No bit-fields: fixed-width integers with masks and "
                    "shifts.")
SIZEOF_QUALIFIER = register("type.sizeof-qualifier", S,
                            "sizeof takes a type without qualifiers, but for _Atomic.")
SIZEOF_TYPE = register("type.sizeof", S,
                       "sizeof takes the type, not a variable, but for arrays, anonymous types, "
                       "and generic macros.")
CONSTEXPR = register("type.constexpr", S,
                     "In code whose minimum is C23, constants are constexpr objects rather than "
                     "macros wherever that works, declared without static.")
HEX = register("literal.hex", S, "Hex digits are lowercase, in literals and in the escapes "
               "of strings and characters alike, as are the 0x and 0b prefixes.")
SEPARATORS = register("literal.separators", S,
                      "Digit separators group decimal digits by 3, counting from the right.")
SUFFIX = register("literal.suffix", S,
                  "No integer suffixes: cast to the fixed-width type, but for values the C "
                  "and C++ standards define with one, and values standing in for them.")
PLAIN = register("literal.plain", S,
                 "Constants that #if or assembly also uses are plain literals, with neither "
                 "cast nor suffix.")

# The shape of __STDC_VERSION__'s and __cplusplus's values, a year then a month
# (e.g. 199901L, 201103L), which values standing in for them share (e.g. 198900L
# for C89).
STANDARD_VALUE_RE = re.compile(r"^(?:19[89]\d|20\d\d)(?:0\d|1[0-2])L$")
INTEGER_TYPES = {
    "char", "short", "int", "long", "signed", "unsigned", "int8_t", "int16_t", "int32_t",
    "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t", "int_least8_t", "int_least16_t",
    "int_least32_t", "int_least64_t", "uint_least8_t", "uint_least16_t", "uint_least32_t",
    "uint_least64_t", "int_fast8_t", "int_fast16_t", "int_fast32_t", "int_fast64_t",
    "uint_fast8_t", "uint_fast16_t", "uint_fast32_t", "uint_fast64_t", "intmax_t", "uintmax_t",
}
FINE_ITERATORS = {"size_t", "uintptr_t", "intptr_t", "ptrdiff_t", "ssize_t"}
COUNT_NAME = re.compile(
    r"^(?:count|len|length|size|index|idx|num|n_[a-z0-9_]+|num_[a-z0-9_]+|[a-z0-9_]+_(?:count|len"
    r"|length|size|index|idx|num))$"
)


def _type_texts(specs):
    return [it.first.text for it in specs.items if it.category == "type"]


@file_check
def check(ctx):
    if not ctx.is_c:
        return
    roots = list(ctx.roots())
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is not None:
            roots.append(body.node)
    for root in roots:
        for node in root.walk():
            if isinstance(node, cst.Specs):
                _bare_unsigned(ctx, node)
            elif isinstance(node, cst.EnumSpec) and node.lb is not None:
                if not _standard_enum(ctx, node):
                    ctx.report(ENUM, node, "no C enums: use macros, or constexpr objects in "
                               "C23, and integers")
            elif isinstance(node, cst.InitDeclarator) and node.colon is not None:
                ctx.report(BITFIELD, node.colon, "no bit-fields: use a fixed-width integer with "
                           "masks and shifts")
            elif isinstance(node, cst.SizeofType):
                _sizeof_type(ctx, node)
            elif isinstance(node, cst.Unary) and node.op.text == "sizeof":
                _sizeof_expression(ctx, node)
            elif isinstance(node, cst.For):
                _iterator(ctx, node)
    _counts(ctx)
    _literals(ctx)
    _static_constexpr(ctx)


def _bare_unsigned(ctx, specs):
    texts = _type_texts(specs)
    if "unsigned" in texts and not any(
        t in texts for t in ("int", "char", "long", "short", "__int128", "_BitInt")
    ):
        tok = next(it.first for it in specs.items if it.first.text == "unsigned")
        ctx.report(BARE_UNSIGNED, tok, "never bare 'unsigned': write 'unsigned int'")
    if "int" in texts and any(t in texts for t in ("long", "short")):
        tok = next(it.first for it in specs.items if it.first.text == "int")
        rest = " ".join(x for x in texts if x not in ("int", "signed"))
        ctx.report(INT_SPELLING, tok, f"'{rest}' takes no 'int'")
    if "signed" in texts and not any(t in texts for t in ("char", "__int128", "_BitInt")):
        tok = next(it.first for it in specs.items if it.first.text == "signed")
        rest = " ".join(x for x in texts if x not in ("signed", "int")) or "int"
        ctx.report(INT_SPELLING, tok, f"'signed' goes: write '{rest}'")


def _sizeof_type(ctx, node):
    for it in node.type.specs.items:
        if it.category == "qualifier" and it.first.text != "_Atomic":
            ctx.report(SIZEOF_QUALIFIER, it, f"no '{it.first.text}' in sizeof, where qualifiers "
                       "are pointless")
    for p in node.type.declarator.pointers:
        for q in p.quals:
            if q.category == "qualifier" and q.first.text != "_Atomic":
                ctx.report(SIZEOF_QUALIFIER, q, f"no '{q.first.text}' in sizeof, where "
                           "qualifiers are pointless")


def _sizeof_expression(ctx, node):
    """sizeof of an expression: arrays, anonymous types, and generic macros
    are fine, which the compiler's view settles; a dereference never is."""
    operand = node.operand
    while isinstance(operand, cst.Paren):
        operand = operand.expr
    if node.first.directive >= 0 and _uses_parameter(ctx, node):
        return
    if ctx.semantic is not None:
        return
    if isinstance(operand, cst.Unary) and operand.op.text == "*":
        ctx.report(SIZEOF_TYPE, node, "take sizeof of the type, not of what a pointer points at")


def _uses_parameter(ctx, node):
    d = ctx.lexed.directive_of(node.first)
    if d is None or d.name != "define":
        return False
    m = next((m for m in ctx.pp.macros if m.directive is d), None)
    if m is None:
        return False
    names = set(m.param_names())
    i = node.first.index
    j = node.last.index
    return any(t.kind == IDENT and t.text in names for t in ctx.lexed.tokens[i : j + 1])


def _iterator(ctx, node):
    init = node.init
    if not isinstance(init, cst.Declaration):
        return
    texts = _type_texts(init.specs)
    if not texts or any(t in FINE_ITERATORS for t in texts):
        return
    if not all(t in INTEGER_TYPES for t in texts):
        return
    for d in init.declarators:
        if d.declarator.pointers:
            continue
        tok = _declarator_name(d.declarator)
        if tok is None:
            continue
        ctx.report(SIZE_T, tok, f"the loop iterator '{tok.text}' is a size_t (or a uintptr_t "
                   f"for an address), not {' '.join(texts)}, unless there is a good reason")


def _fixed_layout(ctx, struct):
    """Whether a struct has a fixed layout: packed, by attribute or by a
    #pragma pack around it."""
    for a in struct.attrs:
        if "packed" in a.first.text or "packed" in _text_of(ctx, a):
            return True
    decl = struct.parent
    while decl is not None and not isinstance(decl, cst.Specs):
        decl = decl.parent
    if decl is not None:
        for it in decl.items:
            if it.category == "attribute" and "packed" in _text_of(ctx, it):
                return True
    return _in_pragma_pack(ctx, struct.first.line)


FIXED_WIDTH = {t for t in INTEGER_TYPES if t.endswith("_t")}


def _binary_layout(struct):
    """A struct whose integers are all fixed-width, as one mirroring a
    hardware, firmware, or binary interface is."""
    for member in struct.members:
        if not isinstance(member, cst.Declaration):
            continue
        texts = _type_texts(member.specs)
        if not texts or not all(t in INTEGER_TYPES for t in texts):
            continue
        if all(d.declarator.pointers for d in member.declarators if d.declarator is not None):
            continue
        if not all(t in FIXED_WIDTH for t in texts):
            return False
    return True


def _text_of(ctx, node):
    return ctx.source.text[node.first.start:node.last.end]


def _in_pragma_pack(ctx, line):
    depth = 0
    for d in ctx.lexed.directives:
        if d.line > line:
            break
        if d.name == "pragma" and d.tokens and d.tokens[0].text == "pack":
            text = "".join(t.text for t in d.tokens)
            if "push" in text:
                depth += 1
            elif "pop" in text:
                depth = max(depth - 1, 0)
            elif text in ("pack()",):
                depth = 0
            else:
                depth += 1
    return depth > 0


def _counts(ctx):
    """Struct fields, parameters, and locals named as counts, sizes, or
    indices, of other integer types."""
    for node in ctx.nodes(cst.Declaration, cst.Param):
        specs = node.specs
        texts = _type_texts(specs)
        if not texts or any(t in FINE_ITERATORS for t in texts):
            continue
        if not all(t in INTEGER_TYPES for t in texts) or texts == ["char"]:
            continue
        if any(t in FIXED_WIDTH for t in texts):
            # A fixed width is the one a hardware or interface number keeps,
            # which the guide allows for in fields and parameters.
            continue
        if isinstance(node, cst.Declaration):
            struct = node.parent if isinstance(node.parent, cst.StructSpec) else None
            if struct is not None and (_fixed_layout(ctx, struct) or _binary_layout(struct)):
                continue
            if any(it.category == "storage" and it.first.text == "typedef" for it in specs.items):
                continue
            pairs = [(d.declarator, d.init) for d in node.declarators]
        else:
            pairs = [(node.declarator, None)]
        for d, init in pairs:
            if d is None or d.pointers or d.suffixes:
                continue
            tok = _declarator_name(d)
            if tok is None or not COUNT_NAME.match(tok.text):
                continue
            if isinstance(init, cst.Call) or (
                isinstance(init, cst.Cast) and isinstance(init.operand, cst.Call)
            ):
                # A value taken from an interface keeps the type it gives.
                continue
            ctx.report(SIZE_T, tok, f"'{tok.text}' reads as a count, size, or index, which is a "
                       f"size_t, not {' '.join(texts)}, unless there is a good reason")


def _literals(ctx):
    for t in ctx.lexed.tokens:
        if t.kind in (STRING, CHAR):
            _escapes(ctx, t)
            continue
        if t.kind != NUMBER:
            continue
        text = t.text
        lower = text.lower()
        if lower.startswith("0x"):
            body = text[2:]
            if text[1] == "X" or any(ch in "ABCDEFP" for ch in _strip_suffix(body)):
                ctx.report(HEX, t, f"hex literals are lowercase, digits and prefix alike: "
                           f"'{_lowered(text)}'")
        elif lower.startswith("0b") and len(text) > 2 and text[2] in "01'":
            if text[1] == "B":
                ctx.report(HEX, t, "a binary literal's prefix is lowercase, '0b'")
            if ctx.min_year != 23:
                from .scope import REVISION

                ctx.report(REVISION, t, "binary literals are for code whose minimum is C23")
        if "'" in text:
            _separators(ctx, t)
        _suffix(ctx, t)


def _escapes(ctx, t):
    """Hex digits in the escapes of a string or a character, \\x, \\u, and
    \\U, are lowercase too."""
    text = t.text
    i = 0
    while i < len(text):
        if text[i] != "\\":
            i += 1
            continue
        kind = text[i + 1] if i + 1 < len(text) else ""
        if kind in "xuU" and kind:
            j = i + 2
            limit = {"x": len(text), "u": i + 6, "U": i + 10}[kind]
            while j < min(limit, len(text)) and text[j] in "0123456789abcdefABCDEF":
                j += 1
            digits = text[i + 2:j]
            if digits != digits.lower():
                ctx.report(HEX, t, f"hex digits are lowercase in escapes too: "
                           f"'\\{kind}{digits.lower()}'")
                return
            i = j
        else:
            i += 2


def _strip_suffix(body):
    return re.sub(r"[uUlLzZ]+$", "", body)


def _lowered(text):
    m = re.match(r"^(0[xX][0-9A-Fa-f'.pP+-]*)(.*)$", text)
    if not m:
        return text.lower()
    return m.group(1).lower() + m.group(2)


def _is_integer_literal(text):
    lower = text.lower()
    if lower.startswith("0x"):
        return "p" not in lower and "." not in lower
    if lower.startswith("0b"):
        return True
    return not any(ch in lower for ch in ".e") or lower.rstrip("ul").isdigit()


INTEGER_RE = re.compile(
    r"^(?:0[xX][0-9A-Fa-f]+|0[bB][01]+|[0-9]+)"
    r"((?:[uU](?:ll|LL|l|L|z|Z|wb|WB)?|(?:ll|LL|l|L|z|Z|wb|WB)[uU]?))$"
)


def _suffix(ctx, t):
    text = t.text.replace("'", "")
    m = INTEGER_RE.match(text)
    if not m:
        return
    if STANDARD_VALUE_RE.match(t.text):
        return
    suffix = m.group(1)
    ctx.report(SUFFIX, t, f"no '{suffix}' suffix on an integer literal: cast it to the "
               "fixed-width type it is meant to have")


def _separators(ctx, t):
    if ctx.min_year != 23:
        from .scope import REVISION

        ctx.report(REVISION, t, "digit separators are for code whose minimum is C23")
    text = t.text
    lower = text.lower()
    # Hex, binary, and octal digits group however reads best.
    if lower.startswith(("0x", "0b")) or (len(text) > 1 and text[0] == "0" and text[1] in
                                          "01234567'"):
        return
    digits = _strip_suffix(text).split(".")[0]
    groups = digits.split("'")
    if not (all(len(g) == 3 for g in groups[1:]) and 1 <= len(groups[0]) <= 3):
        ctx.report(SEPARATORS, t, "digit separators group decimal digits by 3, counting from "
                   "the right")


def _static_constexpr(ctx):
    if ctx.tu is None:
        return
    for item in ctx.tu.items:
        if not isinstance(item, cst.Declaration):
            continue
        texts = [it.first.text for it in item.specs.items if it.category == "storage"]
        if "constexpr" in texts and "static" in texts:
            tok = next(it.first for it in item.specs.items if it.first.text == "static")
            ctx.report(CONSTEXPR, tok, "a file-scope constexpr is declared without static, as it "
                       "already has internal linkage")


@project_check
def check_preprocessor_constants(project, contexts, options):
    """Constants that #if or assembly uses, and C23 constants that could be
    constexpr."""
    in_conditions = set()
    in_asm = set()
    for ctx in contexts:
        if ctx.lexed is None:
            continue
        for d in ctx.lexed.directives:
            if d.name in ("if", "elif"):
                # A name tested only with defined() has no value read.
                toks = d.tokens
                for k, t in enumerate(toks):
                    if t.kind != IDENT or t.text == "defined":
                        continue
                    prev = toks[k - 1] if k > 0 else None
                    prev2 = toks[k - 2] if k > 1 else None
                    if (prev is not None and prev.text == "defined") or (
                        prev is not None and prev.text == "(" and prev2 is not None
                        and prev2.text == "defined"
                    ):
                        continue
                    in_conditions.add(t.text)
        if ctx.is_asm:
            in_asm.update(t.text for t in ctx.lexed.code if t.kind == IDENT)
    for ctx in contexts:
        if not ctx.is_c and not ctx.is_asm:
            continue
        for m in ctx.pp.macros:
            if m.function_like:
                continue
            used_by_pp = m.name in in_conditions or m.name in in_asm
            body = ctx.macro_body(m) if ctx.is_c else None
            if used_by_pp:
                _plain(ctx, m, body, "#if" if m.name in in_conditions else "assembly")
            elif ctx.is_c and ctx.min_year == 23 and body is not None:
                _could_be_constexpr(ctx, m, body)
    return []


def _plain(ctx, m, body, user):
    for t in m.body:
        if t.kind == NUMBER and re.search(r"[uUlL]$", t.text) and _is_integer_literal(t.text):
            if not STANDARD_VALUE_RE.match(t.text):
                ctx.report(PLAIN, t, f"{m.name} is also used by {user}, which reads no suffix: "
                           "write a plain literal")
                return
    if body is not None and body.node is not None:
        for node in body.node.walk():
            if isinstance(node, cst.Cast):
                ctx.report(PLAIN, node, f"{m.name} is also used by {user}, which cannot parse a "
                           "cast: write a plain literal")
                return


def _standard_enum(ctx, node):
    """Whether an enum is the enumerated type that the standard gives a
    standard header under its tag or its typedef, as <stdatomic.h>'s
    memory_order."""
    names = ctx.standard_names()
    if not names:
        return False
    if node.tag is not None and node.tag.text in names:
        return True
    decl = node.parent
    while decl is not None and not isinstance(decl, cst.Declaration):
        decl = decl.parent
    if decl is None:
        return False
    return any((tok := _declarator_name(d.declarator)) is not None and tok.text in names
               for d in decl.declarators)


def _could_be_constexpr(ctx, m, body):
    if body.form != "expression" or not m.body:
        return
    if ctx.is_header and ctx.public_header:
        return
    for node in body.node.walk():
        if isinstance(node, (cst.Call, cst.StringLit, cst.InitList, cst.CompoundLit,
                             cst.StmtExpr, cst.Assign)):
            return
        if isinstance(node, cst.Name):
            if node.tok.text in m.param_names():
                return
    has_value = any(isinstance(n, cst.Literal) for n in body.node.walk())
    if has_value:
        ctx.report(CONSTEXPR, m.name_tok, f"in code whose minimum is C23, the constant {m.name} "
                   "is a constexpr object rather than a macro, unless #if or assembly uses it")
