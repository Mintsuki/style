"""A tolerant recursive-descent parser for C99 to C23 with GNU extensions.

It parses one configuration of a file's tokens, as the preprocessor model
selects them, without expanding macros: what it knows of the macros and
typedef names comes from a Symbols table. Whatever it cannot parse becomes
an ErrorNode, and parsing goes on after it.
"""

import sys

from . import cst
from .lexer import CHAR, IDENT, NUMBER, PUNCT, STRING

sys.setrecursionlimit(max(sys.getrecursionlimit(), 30000))

STORAGE = {
    "typedef", "extern", "static", "_Thread_local", "thread_local", "__thread", "auto",
    "register", "constexpr", "__label__",
}
FUNCSPEC = {"inline", "__inline", "__inline__", "_Noreturn", "noreturn", "__forceinline"}
QUALIFIERS = {
    "const", "volatile", "restrict", "__restrict", "__restrict__", "__volatile__",
    "__volatile", "__const", "__const__", "_Atomic", "__unaligned", "_Nonnull", "_Nullable",
    "__ptr32", "__ptr64",
}
BASIC_TYPES = {
    "void", "char", "short", "int", "long", "float", "double", "signed", "unsigned", "_Bool",
    "bool", "_Complex", "_Imaginary", "__int128", "_Float16", "_Float32", "_Float64",
    "_Float128", "_Float32x", "_Float64x", "__float128", "__fp16", "__bf16", "_Decimal32",
    "_Decimal64", "_Decimal128", "__signed", "__signed__", "__auto_type",
    "__builtin_va_list", "__int64", "__int32", "__int16", "__int8", "__complex__",
}
TYPEOF_KW = {"typeof", "__typeof__", "__typeof", "typeof_unqual", "__typeof_unqual__"}
ATTR_KW = {"__attribute__", "__attribute"}
ASM_KW = {"asm", "__asm__", "__asm"}
ASM_QUALS = {"volatile", "__volatile__", "__volatile", "inline", "__inline", "__inline__", "goto"}
SIZEOF_KW = {"sizeof", "_Alignof", "alignof", "__alignof__", "__alignof", "_Countof"}
STATEMENT_KW = {
    "if", "else", "while", "do", "for", "switch", "case", "default", "goto", "break",
    "continue", "return",
}
EXPRESSION_KW = SIZEOF_KW | {"_Generic", "__extension__", "__real__", "__imag__", "nullptr",
                             "true", "false", "__builtin_offsetof", "__builtin_va_arg",
                             "__builtin_types_compatible_p", "__builtin_choose_expr"}
KEYWORDS = (
    STORAGE | FUNCSPEC | QUALIFIERS | BASIC_TYPES | TYPEOF_KW | ATTR_KW | ASM_KW
    | SIZEOF_KW | STATEMENT_KW | {"struct", "union", "enum", "_BitInt", "_Static_assert",
                                  "static_assert", "_Alignas", "alignas", "_Generic",
                                  "__declspec", "__extension__", "_Pragma"}
)

STANDARD_TYPEDEFS = {
    "size_t", "ssize_t", "ptrdiff_t", "intptr_t", "uintptr_t", "intmax_t", "uintmax_t",
    "int8_t", "int16_t", "int32_t", "int64_t", "uint8_t", "uint16_t", "uint32_t", "uint64_t",
    "int_least8_t", "int_least16_t", "int_least32_t", "int_least64_t", "uint_least8_t",
    "uint_least16_t", "uint_least32_t", "uint_least64_t", "int_fast8_t", "int_fast16_t",
    "int_fast32_t", "int_fast64_t", "uint_fast8_t", "uint_fast16_t", "uint_fast32_t",
    "uint_fast64_t", "wchar_t", "char16_t", "char32_t", "char8_t", "max_align_t", "va_list",
    "FILE", "fpos_t", "time_t", "clock_t", "sig_atomic_t", "jmp_buf", "div_t", "ldiv_t",
    "lldiv_t", "mbstate_t", "wint_t", "wctype_t", "wctrans_t", "nullptr_t", "memory_order",
    "atomic_flag", "atomic_bool", "atomic_char", "atomic_int", "atomic_uint", "atomic_long",
    "atomic_ulong", "atomic_llong", "atomic_ullong", "atomic_size_t", "atomic_intptr_t",
    "atomic_uintptr_t", "errno_t", "rsize_t", "off_t", "pid_t", "float_t", "double_t",
    "fenv_t", "fexcept_t", "imaxdiv_t", "__builtin_va_list", "__int128_t", "__uint128_t",
}

BINARY_PREC = {
    "*": 10, "/": 10, "%": 10,
    "+": 9, "-": 9,
    "<<": 8, ">>": 8,
    "<": 7, ">": 7, "<=": 7, ">=": 7,
    "==": 6, "!=": 6,
    "&": 5,
    "^": 4,
    "|": 3,
    "&&": 2,
    "||": 1,
}
ASSIGN_OPS = {"=", "*=", "/=", "%=", "+=", "-=", "<<=", ">>=", "&=", "^=", "|="}
UNARY_OPS = {"++", "--", "&", "*", "+", "-", "~", "!"}


class ParseError(Exception):
    def __init__(self, tok, message):
        super().__init__(message)
        self.tok = tok
        self.message = message


class Symbols:
    """What the parser knows of the names that macros and headers define."""

    def __init__(self):
        self.typedefs = set(STANDARD_TYPEDEFS)
        self.spec_macros = {}
        self.function_macros = set()
        self.object_macros = set()
        self.values = set()

    def is_type_name(self, name):
        if name in self.typedefs:
            return True
        if name in self.values or name in self.function_macros or name in self.object_macros:
            return False
        return name.endswith("_t") and len(name) > 2

    def spec_macro(self, name):
        return self.spec_macros.get(name)

    def is_function_macro(self, name):
        return name in self.function_macros

    def copy(self):
        s = Symbols()
        s.typedefs = set(self.typedefs)
        s.spec_macros = dict(self.spec_macros)
        s.function_macros = set(self.function_macros)
        s.object_macros = set(self.object_macros)
        s.values = set(self.values)
        return s


def match_brackets(tokens):
    """For each bracket token, the index of its partner, else -1."""
    match = [-1] * len(tokens)
    stack = []
    pairs = {")": "(", "]": "[", "}": "{"}
    for i, t in enumerate(tokens):
        if t.kind != PUNCT:
            continue
        if t.text in ("(", "[", "{"):
            stack.append(i)
        elif t.text in pairs:
            # Unwind to the matching opener, leaving the unmatched ones bare.
            j = len(stack) - 1
            while j >= 0 and tokens[stack[j]].text != pairs[t.text]:
                j -= 1
            if j >= 0:
                opener = stack[j]
                del stack[j:]
                match[opener] = i
                match[i] = opener
    return match


class Parser:
    def __init__(self, tokens, symbols=None, start=0, end=None, match=None):
        self.toks = tokens
        self.pos = start
        self.end = len(tokens) if end is None else end
        self.sym = symbols if symbols is not None else Symbols()
        self.match = match if match is not None else match_brackets(tokens)
        self.local_types = [set()]
        self.errors = []
        # Whether macros may be juxtaposed as the pieces of a string or a
        # template: inside brackets, as in a macro's arguments or an asm
        # statement, where nothing else can follow an expression.
        self.juxtapose = False
        self.in_member = False

    # Token access.

    def peek(self, k=0):
        i = self.pos + k
        if 0 <= i < self.end:
            return self.toks[i]
        return None

    def next(self):
        if self.pos >= self.end:
            raise ParseError(self.last_token(), "unexpected end of input")
        t = self.toks[self.pos]
        self.pos += 1
        return t

    def prev(self):
        return self.toks[self.pos - 1]

    def last_token(self):
        if self.end > 0 and self.end <= len(self.toks):
            return self.toks[self.end - 1]
        return self.toks[-1] if self.toks else None

    def at_punct(self, *texts, k=0):
        t = self.peek(k)
        return t is not None and t.kind == PUNCT and t.text in texts

    def at_ident(self, *texts, k=0):
        t = self.peek(k)
        return t is not None and t.kind == IDENT and (not texts or t.text in texts)

    def expect_punct(self, text):
        t = self.peek()
        if t is None or t.kind != PUNCT or t.text != text:
            raise ParseError(t or self.last_token(), f"expected '{text}'")
        self.pos += 1
        return t

    def expect_ident(self):
        t = self.peek()
        if t is None or t.kind != IDENT:
            raise ParseError(t or self.last_token(), "expected an identifier")
        self.pos += 1
        return t

    def partner(self, index):
        j = self.match[index] if 0 <= index < len(self.match) else -1
        if j < 0 or j >= self.end:
            return -1
        return j

    def skip_brackets(self):
        """Skip the bracketed tokens starting at the current position."""
        j = self.partner(self.pos)
        # A closing bracket's partner lies behind it, and going back there
        # would parse the same tokens forever.
        if j <= self.pos:
            raise ParseError(self.peek(), "unbalanced brackets")
        first = self.toks[self.pos]
        self.pos = j + 1
        return first, self.toks[j]

    # Names.

    def is_type_name(self, name):
        for scope in reversed(self.local_types):
            if name in scope:
                return True
        return self.sym.is_type_name(name)

    def add_typedef(self, name):
        self.local_types[-1].add(name)

    def starts_type(self, tok, strict=False):
        """Whether a token can start a type name."""
        if tok is None or tok.kind != IDENT:
            return False
        x = tok.text
        if x in BASIC_TYPES or x in QUALIFIERS or x in TYPEOF_KW:
            return True
        if x in ("struct", "union", "enum", "_BitInt", "_Alignas", "alignas"):
            return True
        if x in ATTR_KW or x == "__extension__":
            return not strict
        kind = self.sym.spec_macro(x)
        if kind in ("type", "specifier"):
            return True
        if kind in ("attribute", "empty") and not strict:
            return True
        return self.is_type_name(x)

    # Translation unit.

    def parse_translation_unit(self):
        items = []
        while self.pos < self.end:
            items.append(self.parse_external())
        first = self.toks[0] if self.toks else None
        last = self.toks[self.end - 1] if self.end > 0 else None
        tu = cst.TranslationUnit(first, last, items=items)
        return tu

    def parse_external(self):
        start = self.pos
        try:
            return self._external()
        except ParseError as e:
            self.pos = start
            return self.recover(start, e.message)

    def _external(self):
        t = self.peek()
        if t.kind == PUNCT and t.text == ";":
            self.next()
            return cst.Empty(t, t, semi=t)
        if t.kind == IDENT:
            x = t.text
            if x in ("_Static_assert", "static_assert"):
                return self.parse_static_assert()
            if x in ASM_KW and (self.at_punct("(", k=1) or self.at_ident(*ASM_QUALS, k=1)):
                stmt = self.parse_asm_stmt()
                return cst.FileAsm(stmt.first, stmt.last, stmt=stmt)
            if x == "extern" and self.peek(1) is not None and self.peek(1).kind == STRING:
                return self.parse_linkage()
            if x == "_Pragma" and self.at_punct("(", k=1):
                return self.parse_pragma()
            if self.is_macro_item():
                return self.parse_macro_decl()
        return self.parse_declaration(function_ok=True)

    def is_macro_item(self):
        """Whether the tokens start a macro invocation standing alone."""
        t = self.peek()
        if t is None or t.kind != IDENT or not self.at_punct("(", k=1):
            return False
        x = t.text
        if x in KEYWORDS or self.sym.spec_macro(x) is not None or self.is_type_name(x):
            return False
        close = self.partner(self.pos + 1)
        if close < 0:
            return False
        after = self.toks[close + 1] if close + 1 < self.end else None
        if after is None:
            return True
        if after.kind == PUNCT and after.text == ";":
            return True
        if self.sym.is_function_macro(x):
            return not (after.kind == PUNCT and after.text in ("{", "(", "[", "=", ",")) or (
                after.line > self.toks[close].line and not after.is_punct("{")
            )
        return after.line > self.toks[close].line and not after.is_punct("{", "(", "[", "=")

    def parse_macro_decl(self):
        call = self.parse_postfix()
        semi = None
        if self.at_punct(";"):
            semi = self.next()
        return cst.MacroDecl(call.first, semi or call.last, call=call, semi=semi)

    def parse_linkage(self):
        kw = self.next()
        lang = self.next()
        if not self.at_punct("{"):
            decl = self.parse_declaration(function_ok=True)
            return cst.Linkage(kw, decl.last, kw=kw, lang=lang, lb=None, items=[decl], rb=None)
        lb = self.next()
        items = []
        while not self.at_punct("}"):
            if self.pos >= self.end:
                raise ParseError(lb, "unterminated linkage block")
            items.append(self.parse_external())
        rb = self.next()
        return cst.Linkage(kw, rb, kw=kw, lang=lang, lb=lb, items=items, rb=rb)

    def parse_pragma(self):
        kw = self.next()
        lp, rp = self.skip_brackets()
        return cst.PragmaStmt(kw, rp, kw=kw, lp=lp, value=None, rp=rp)

    def parse_static_assert(self):
        kw = self.next()
        lp = self.expect_punct("(")
        args = [self.parse_assignment()]
        commas = []
        while self.at_punct(","):
            commas.append(self.next())
            args.append(self.parse_assignment())
        rp = self.expect_punct(")")
        semi = self.expect_punct(";") if self.at_punct(";") else None
        return cst.StaticAssert(kw, semi or rp, kw=kw, lp=lp, args=args, commas=commas, rp=rp,
                                semi=semi)

    # Recovery.

    def recover(self, start, message):
        """Skip to a point where parsing can go on, as an ErrorNode."""
        i = start
        end = self.end
        while i < end:
            t = self.toks[i]
            if t.kind == PUNCT:
                if t.text == ";":
                    i += 1
                    break
                if t.text == "}":
                    break
                if t.text in ("(", "[", "{"):
                    j = self.partner(i)
                    if j < 0:
                        i = end
                        break
                    i = j + 1
                    if t.text == "{" and not (i < end and self.toks[i].is_punct(";", ",", ")")):
                        break
                    continue
            i += 1
        if i == start:
            i = start + 1
        self.pos = i
        node = cst.ErrorNode(self.toks[start], self.toks[i - 1], message=message)
        self.errors.append(node)
        return node

    # Declarations.

    def parse_specs(self, allow_unknown_type=True, force_type=False):
        """Declaration specifiers. With force_type, an unknown name that
        comes before any type specifier is taken as a type name, where the
        context says one must be there, as in a cast."""
        items = []
        seen_type = False
        guessed = None
        start = self.peek()
        while True:
            t = self.peek()
            if t is None:
                break
            if t.kind == PUNCT:
                if t.text == "[" and self.at_punct("[", k=1):
                    attr = self.parse_std_attribute()
                    items.append(cst.SpecItem(attr.first, attr.last, category="attribute", node=attr))
                    continue
                break
            if t.kind != IDENT:
                break
            x = t.text
            if x in STORAGE:
                self.next()
                items.append(cst.SpecItem(t, t, category="storage", node=None))
                continue
            if x in FUNCSPEC:
                self.next()
                items.append(cst.SpecItem(t, t, category="function", node=None))
                continue
            if x == "_Atomic" and self.at_punct("(", k=1):
                self.next()
                lp, rp = self.skip_brackets()
                items.append(cst.SpecItem(t, rp, category="type", node=None))
                seen_type = True
                continue
            if x in QUALIFIERS:
                self.next()
                items.append(cst.SpecItem(t, t, category="qualifier", node=None))
                continue
            if x in ("struct", "union"):
                node = self.parse_struct()
                items.append(cst.SpecItem(node.first, node.last, category="struct", node=node))
                seen_type = True
                continue
            if x == "enum":
                node = self.parse_enum()
                items.append(cst.SpecItem(node.first, node.last, category="enum", node=node))
                seen_type = True
                continue
            if x in BASIC_TYPES:
                if guessed is not None:
                    guessed.category = "attribute"
                    guessed = None
                self.next()
                items.append(cst.SpecItem(t, t, category="type", node=None))
                seen_type = True
                continue
            if x in TYPEOF_KW or x == "_BitInt":
                self.next()
                if self.at_punct("("):
                    lp, rp = self.skip_brackets()
                    items.append(cst.SpecItem(t, rp, category="type", node=None))
                else:
                    items.append(cst.SpecItem(t, t, category="type", node=None))
                seen_type = True
                continue
            if x in ATTR_KW or x == "__declspec":
                attr = self.parse_gnu_attribute()
                items.append(cst.SpecItem(attr.first, attr.last, category="attribute", node=attr))
                continue
            if x in ("_Alignas", "alignas"):
                self.next()
                rp = t
                if self.at_punct("("):
                    lp, rp = self.skip_brackets()
                items.append(cst.SpecItem(t, rp, category="alignas", node=None))
                continue
            if x == "__extension__":
                self.next()
                items.append(cst.SpecItem(t, t, category="attribute", node=None))
                continue
            kind = self.sym.spec_macro(x)
            if kind is not None and not (kind == "type" and seen_type):
                self.next()
                last = t
                if self.at_punct("(") and self.sym.is_function_macro(x):
                    lp, last = self.skip_brackets()
                category = "attribute" if kind == "empty" else kind
                items.append(cst.SpecItem(t, last, category=category, node=None))
                if kind == "type":
                    seen_type = True
                continue
            if not seen_type and self.is_type_name(x) and not self.at_punct(":", k=1):
                self.next()
                items.append(cst.SpecItem(t, t, category="type", node=None))
                seen_type = True
                continue
            if (
                guessed is not None and self.is_type_name(x) and self.peek(1) is not None
                and (self.peek(1).kind == IDENT or self.peek(1).is_punct("*", "("))
            ):
                # The unknown name before a known type was a macro that
                # stands for attributes or specifiers.
                guessed.category = "attribute"
                guessed = None
                self.next()
                items.append(cst.SpecItem(t, t, category="type", node=None))
                continue
            if not seen_type and allow_unknown_type and self.unknown_is_type():
                self.next()
                guessed = cst.SpecItem(t, t, category="type", node=None)
                items.append(guessed)
                seen_type = True
                continue
            if not seen_type and force_type and x not in KEYWORDS:
                self.next()
                items.append(cst.SpecItem(t, t, category="type", node=None))
                seen_type = True
                continue
            if (
                not seen_type
                and x not in KEYWORDS
                and self.at_punct("(", k=1)
                and self.sym.is_function_macro(x)
            ):
                # A macro invocation that leads a declaration, such as an
                # attribute macro the parser does not know.
                close = self.partner(self.pos + 1)
                if close > 0 and close + 1 < self.end and self.starts_type(self.toks[close + 1]):
                    self.next()
                    lp, rp = self.skip_brackets()
                    items.append(cst.SpecItem(t, rp, category="attribute", node=None))
                    continue
            break
        if not items:
            return cst.Specs(start, start, items=items)
        return cst.Specs(items[0].first, items[-1].last, items=items)

    def unknown_is_type(self):
        """Whether an unknown identifier names a type, from what follows it."""
        t = self.peek()
        if t.text in KEYWORDS or t.text in self.sym.values:
            return False
        if self.sym.is_function_macro(t.text) and self.at_punct("(", k=1):
            return False
        n1 = self.peek(1)
        if n1 is None:
            return False
        if n1.kind == IDENT:
            return n1.text not in STATEMENT_KW and n1.text not in SIZEOF_KW
        if n1.is_punct("(") and self.in_member:
            # A member that is a function pointer, as in T (*fn)(...) or
            # T (CALLCONV *fn)(...): in a struct, nothing else reads so.
            n2 = self.peek(2)
            if n2 is None:
                return False
            if n2.is_punct("*", "^"):
                return True
            return n2.kind == IDENT and (
                n2.text in ATTR_KW or self.sym.spec_macro(n2.text) in ("attribute", "empty")
            ) and self.at_punct("*", k=3)
        if n1.is_punct("*"):
            k = 2
            while self.at_punct("*", k=k) or self.at_ident(*QUALIFIERS, k=k):
                k += 1
            n2 = self.peek(k)
            if n2 is not None and n2.kind == IDENT:
                n3 = self.peek(k + 1)
                return n3 is None or n3.is_punct("=", ";", ",", "[", ")", "(")
            return n2 is not None and n2.is_punct(")")
        return False

    def parse_gnu_attribute(self):
        kw = self.next()
        if not self.at_punct("("):
            return cst.Attribute(kw, kw, kw=kw)
        lp, rp = self.skip_brackets()
        return cst.Attribute(kw, rp, kw=kw)

    def parse_std_attribute(self):
        lb = self.next()
        close = self.partner(self.pos - 1)
        if close < 0:
            raise ParseError(lb, "unbalanced attribute")
        self.pos = close + 1
        return cst.Attribute(lb, self.toks[close], kw=lb)

    def at_attribute(self):
        t = self.peek()
        if t is None:
            return False
        if t.kind == IDENT:
            if t.text in ATTR_KW or t.text == "__declspec":
                return True
            kind = self.sym.spec_macro(t.text)
            return kind in ("attribute", "empty")
        return t.is_punct("[") and self.at_punct("[", k=1)

    def parse_any_attribute(self):
        t = self.peek()
        if t.kind == PUNCT:
            return self.parse_std_attribute()
        if t.text in ATTR_KW or t.text == "__declspec":
            return self.parse_gnu_attribute()
        self.next()
        last = t
        if self.at_punct("(") and self.sym.is_function_macro(t.text):
            lp, last = self.skip_brackets()
        return cst.Attribute(t, last, kw=t)

    def parse_struct(self):
        kw = self.next()
        attrs = []
        while self.at_attribute():
            attrs.append(self.parse_any_attribute())
        tag = None
        if self.at_ident() and not self.at_punct("{"):
            tag = self.next()
        lb = rb = None
        members = []
        if self.at_punct("{"):
            lb = self.next()
            self.local_types.append(set())
            try:
                while not self.at_punct("}"):
                    if self.pos >= self.end:
                        raise ParseError(lb, "unterminated struct")
                    members.append(self.parse_member())
            finally:
                self.local_types.pop()
            rb = self.next()
        last = rb or tag or (attrs[-1].last if attrs else kw)
        return cst.StructSpec(kw, last, kw=kw, attrs=attrs, tag=tag, lb=lb, members=members, rb=rb)

    def parse_member(self):
        start = self.pos
        try:
            t = self.peek()
            if t.is_punct(";"):
                self.next()
                return cst.Empty(t, t, semi=t)
            if t.kind == IDENT and t.text in ("_Static_assert", "static_assert"):
                return self.parse_static_assert()
            if t.kind == IDENT and t.text == "_Pragma":
                return self.parse_pragma()
            if self.is_macro_item():
                return self.parse_macro_decl()
            self.in_member = True
            try:
                return self.parse_declaration(function_ok=False, in_struct=True)
            finally:
                self.in_member = False
        except ParseError as e:
            self.pos = start
            return self.recover(start, e.message)

    def parse_enum(self):
        kw = self.next()
        attrs = []
        while self.at_attribute():
            attrs.append(self.parse_any_attribute())
        tag = None
        if self.at_ident():
            tag = self.next()
        colon = base = None
        if self.at_punct(":"):
            colon = self.next()
            base = self.parse_type_name()
        lb = rb = None
        enumerators = []
        commas = []
        if self.at_punct("{"):
            lb = self.next()
            while not self.at_punct("}"):
                name = self.expect_ident()
                while self.at_attribute():
                    self.parse_any_attribute()
                eq = value = None
                if self.at_punct("="):
                    eq = self.next()
                    value = self.parse_conditional()
                enumerators.append(cst.Enumerator(name, value.last if value else name, name=name,
                                                  eq=eq, value=value))
                if self.at_punct(","):
                    commas.append(self.next())
                    continue
                break
            rb = self.expect_punct("}")
        last = rb or base or tag or kw
        if isinstance(last, cst.Node):
            last = last.last
        return cst.EnumSpec(kw, last, kw=kw, attrs=attrs, tag=tag, colon=colon, base=base, lb=lb,
                            enumerators=enumerators, commas=commas, rb=rb)

    def parse_declaration(self, function_ok=False, in_struct=False):
        specs = self.parse_specs()
        declarators = []
        commas = []
        if self.at_punct(";"):
            if not specs.items:
                raise ParseError(self.peek(), "expected a declaration")
            semi = self.next()
            return cst.Declaration(specs.first, semi, specs=specs, declarators=[], commas=[],
                                   semi=semi)
        if not specs.items and not self.at_punct("*", "("):
            if not (self.at_ident() and in_struct is False and function_ok):
                raise ParseError(self.peek(), "expected a declaration")
        is_typedef = any(it.category == "storage" and it.first.text == "typedef"
                         for it in specs.items)
        while True:
            if in_struct and self.at_punct(":"):
                # An unnamed bit-field.
                colon = self.next()
                width = self.parse_conditional()
                decl = cst.Declarator(colon, colon, pointers=[], name=None, lp=None, inner=None,
                                      rp=None, suffixes=[], attrs=[], asm_label=None)
                declarators.append(cst.InitDeclarator(colon, width.last, declarator=decl,
                                                      colon=colon, width=width, eq=None,
                                                      init=None))
            else:
                d = self.parse_declarator()
                if (
                    function_ok
                    and not declarators
                    and d.name is not None
                    and d.suffixes
                    and isinstance(d.suffixes[0], cst.FuncSuffix)
                    and self.at_punct("{")
                ):
                    body = self.parse_block()
                    first = specs.first if specs.items else d.first
                    return cst.FunctionDef(first, body.last, specs=specs, declarator=d, body=body)
                colon = width = eq = init = None
                if in_struct and self.at_punct(":"):
                    colon = self.next()
                    width = self.parse_conditional()
                if self.at_punct("="):
                    eq = self.next()
                    init = self.parse_initializer()
                last = init or width or d
                declarators.append(cst.InitDeclarator(d.first, last.last, declarator=d,
                                                      colon=colon, width=width, eq=eq,
                                                      init=init))
                if is_typedef and d.name is not None:
                    self.add_typedef(d.name.text)
                elif is_typedef:
                    inner = d
                    while inner is not None and inner.name is None:
                        inner = inner.inner
                    if inner is not None:
                        self.add_typedef(inner.name.text)
            if self.at_punct(","):
                commas.append(self.next())
                continue
            break
        semi = self.expect_punct(";")
        first = specs.first if specs.items else declarators[0].first
        return cst.Declaration(first, semi, specs=specs, declarators=declarators, commas=commas,
                               semi=semi)

    def parse_declarator(self, abstract=False):
        first = self.peek()
        pointers = []
        leading = []
        # Attributes, or macros of them such as calling conventions, may
        # come first, as in (EFIAPI *fn)(...).
        while self.at_attribute() and not self.at_punct("["):
            leading.append(self.parse_any_attribute())
        while self.at_punct("*", "^"):
            star = self.next()
            quals = []
            while True:
                t = self.peek()
                if t is not None and t.kind == IDENT and t.text in QUALIFIERS:
                    quals.append(cst.SpecItem(t, t, category="qualifier", node=None))
                    self.next()
                elif self.at_attribute():
                    attr = self.parse_any_attribute()
                    quals.append(cst.SpecItem(attr.first, attr.last, category="attribute",
                                              node=attr))
                elif t is not None and t.kind == IDENT and self.sym.spec_macro(t.text) in (
                    "specifier",
                ):
                    quals.append(cst.SpecItem(t, t, category="qualifier", node=None))
                    self.next()
                else:
                    break
            pointers.append(cst.Pointer(star, quals[-1].last if quals else star, star=star,
                                        quals=quals))
        name = lp = inner = rp = None
        t = self.peek()
        if t is not None and t.kind == IDENT and t.text not in KEYWORDS and not (
            abstract and self.starts_type(t, strict=True)
        ):
            name = self.next()
        elif t is not None and t.is_punct("(") and self.is_nested_declarator(abstract):
            lp = self.next()
            inner = self.parse_declarator(abstract)
            rp = self.expect_punct(")")
        suffixes = []
        while True:
            # A C23 attribute after the declarator opens with '[[', which no
            # array suffix does.
            if self.at_punct("[") and not self.at_attribute():
                suffixes.append(self.parse_array_suffix())
            elif self.at_punct("("):
                if name is None and inner is None and not abstract:
                    break
                suffixes.append(self.parse_func_suffix())
            else:
                break
        attrs = []
        asm_label = None
        while True:
            if self.at_attribute():
                attrs.append(self.parse_any_attribute())
            elif self.at_ident(*ASM_KW) and self.at_punct("(", k=1):
                kw = self.next()
                lp2, rp2 = self.skip_brackets()
                asm_label = cst.Attribute(kw, rp2, kw=kw)
            else:
                break
        parts = leading + list(pointers)
        if name is not None:
            parts.append(name)
        if lp is not None:
            parts.extend([lp, rp])
        parts.extend(suffixes)
        parts.extend(attrs)
        if asm_label is not None:
            parts.append(asm_label)
        if parts:
            head, tail = parts[0], parts[-1]
            node_first = head.first if isinstance(head, cst.Node) else head
            last = tail.last if isinstance(tail, cst.Node) else tail
        else:
            # An empty abstract declarator spans no tokens: it sits at the
            # token before it.
            node_first = last = self.prev() if self.pos > 0 else first
        return cst.Declarator(node_first, last, pointers=pointers, name=name, lp=lp, inner=inner,
                              rp=rp, suffixes=suffixes, attrs=leading + attrs, asm_label=asm_label)

    def is_nested_declarator(self, abstract):
        n1 = self.peek(1)
        if n1 is None:
            return False
        if n1.is_punct("*", "^", "["):
            return True
        if n1.is_punct("("):
            return not abstract
        if n1.kind == IDENT:
            if n1.text in ATTR_KW or n1.text == "__declspec" or self.sym.spec_macro(n1.text) in (
                "attribute", "empty"
            ):
                return True
            if abstract and self.starts_type(n1, strict=True):
                return False
            return n1.text not in KEYWORDS
        return False

    def parse_array_suffix(self):
        lb = self.next()
        quals = []
        while self.at_ident("static", *QUALIFIERS):
            quals.append(self.next())
        size = None
        if self.at_punct("*") and self.at_punct("]", k=1):
            size = cst.Raw(self.peek(), self.peek())
            self.next()
        elif not self.at_punct("]"):
            size = self.parse_assignment()
        rb = self.expect_punct("]")
        return cst.ArraySuffix(lb, rb, lb=lb, quals=quals, size=size, rb=rb)

    def parse_func_suffix(self):
        lp = self.next()
        params = []
        commas = []
        self.local_types.append(set())
        try:
            while not self.at_punct(")"):
                if self.at_punct("..."):
                    t = self.next()
                    params.append(cst.Ellipsis(t, t, tok=t))
                else:
                    specs = self.parse_specs()
                    d = self.parse_declarator(abstract=True)
                    first = specs.first if specs.items else d.first
                    last = d.last if (d.pointers or d.name or d.inner or d.suffixes or d.attrs) else (
                        specs.last
                    )
                    if not specs.items and d.name is None and not d.pointers and d.inner is None:
                        raise ParseError(self.peek(), "expected a parameter")
                    params.append(cst.Param(first, last, specs=specs, declarator=d))
                if self.at_punct(","):
                    commas.append(self.next())
                    continue
                break
        finally:
            self.local_types.pop()
        rp = self.expect_punct(")")
        return cst.FuncSuffix(lp, rp, lp=lp, params=params, commas=commas, rp=rp)

    def parse_type_name(self, force_type=False):
        specs = self.parse_specs(force_type=force_type)
        if not specs.items:
            raise ParseError(self.peek(), "expected a type name")
        d = self.parse_declarator(abstract=True)
        last = d.last if (d.pointers or d.name or d.inner or d.suffixes or d.attrs) else specs.last
        return cst.TypeName(specs.first, last, specs=specs, declarator=d)

    def parse_initializer(self):
        if self.at_punct("{"):
            return self.parse_init_list()
        return self.parse_assignment()

    def parse_init_list(self):
        lb = self.expect_punct("{")
        items = []
        commas = []
        while not self.at_punct("}"):
            if self.at_punct(".") or self.at_punct("["):
                designators = []
                first = self.peek()
                while self.at_punct(".") or self.at_punct("["):
                    if self.at_punct("."):
                        dot = self.next()
                        name = self.expect_ident()
                        designators.append(cst.Designator(dot, name, open=dot, value=None,
                                                          close=None, name=name))
                    else:
                        lb2 = self.next()
                        value = self.parse_conditional()
                        if self.at_punct("..."):
                            self.next()
                            value = self.parse_conditional()
                        rb2 = self.expect_punct("]")
                        designators.append(cst.Designator(lb2, rb2, open=lb2, value=value,
                                                          close=rb2, name=None))
                eq = None
                if self.at_punct("="):
                    eq = self.next()
                value = self.parse_initializer()
                items.append(cst.Designated(first, value.last, designators=designators, eq=eq,
                                            value=value))
            elif self.at_ident() and self.at_punct(":", k=1):
                # The old GNU designator, field: value.
                first = self.next()
                eq = self.next()
                value = self.parse_initializer()
                items.append(cst.Designated(first, value.last, designators=[], eq=eq,
                                            value=value))
            else:
                items.append(self.parse_initializer())
            if self.at_punct(","):
                commas.append(self.next())
                continue
            break
        rb = self.expect_punct("}")
        return cst.InitList(lb, rb, lb=lb, items=items, commas=commas, rb=rb)

    # Statements.

    def parse_block(self):
        lb = self.expect_punct("{")
        items = []
        self.local_types.append(set())
        try:
            while not self.at_punct("}"):
                if self.pos >= self.end:
                    raise ParseError(lb, "unterminated block")
                items.append(self.parse_block_item())
        finally:
            self.local_types.pop()
        rb = self.next()
        return cst.Block(lb, rb, lb=lb, items=items, rb=rb)

    def parse_block_item(self):
        start = self.pos
        try:
            return self._block_item()
        except ParseError as e:
            self.pos = start
            return self.recover(start, e.message)

    def _block_item(self):
        t = self.peek()
        if t.kind == IDENT and t.text in ("_Static_assert", "static_assert"):
            return self.parse_static_assert()
        if self.is_declaration_start():
            return self.parse_declaration(function_ok=True)
        return self.parse_statement()

    def is_declaration_start(self):
        t = self.peek()
        if t is None:
            return False
        if t.kind == PUNCT:
            if t.text == "[" and self.at_punct("[", k=1):
                close = self.partner(self.pos)
                if close < 0:
                    return False
                after = self.toks[close + 1] if close + 1 < self.end else None
                return after is not None and not after.is_punct(";")
            return False
        if t.kind != IDENT:
            return False
        x = t.text
        if x in STATEMENT_KW or x in ASM_KW or x in EXPRESSION_KW:
            return False
        if x in ATTR_KW:
            if not self.at_punct("(", k=1):
                return True
            close = self.partner(self.pos + 1)
            after = self.toks[close + 1] if 0 < close < self.end - 1 else None
            return after is not None and not after.is_punct(";")
        if (
            x in STORAGE or x in FUNCSPEC or x in BASIC_TYPES or x in QUALIFIERS
            or x in TYPEOF_KW or x in ("struct", "union", "enum", "_BitInt", "_Alignas",
                                       "alignas", "__declspec")
        ):
            return True
        if self.at_punct(":", k=1):
            return False
        kind = self.sym.spec_macro(x)
        if kind is not None:
            if self.at_punct("(", k=1) and self.sym.is_function_macro(x):
                close = self.partner(self.pos + 1)
                after = self.toks[close + 1] if 0 < close < self.end - 1 else None
                return after is not None and (
                    after.kind == IDENT or after.is_punct("*", "[")
                )
            return not self.at_punct(";", "=", "(", "[", ".", "->", k=1)
        if self.is_type_name(x):
            n1 = self.peek(1)
            if n1 is None:
                return False
            if n1.kind == IDENT:
                return True
            return n1.is_punct("*", "(") and not (
                n1.is_punct("(") and self.sym.is_function_macro(x)
            )
        return self.unknown_is_type()

    def parse_statement(self):
        t = self.peek()
        if t is None:
            raise ParseError(self.last_token(), "expected a statement")
        if t.kind == PUNCT:
            if t.text == "{":
                return self.parse_block()
            if t.text == ";":
                self.next()
                return cst.Empty(t, t, semi=t)
            if t.text == "[" and self.at_punct("[", k=1):
                attrs = []
                while self.at_punct("[") and self.at_punct("[", k=1):
                    attrs.append(self.parse_std_attribute())
                if self.at_punct(";"):
                    semi = self.next()
                    return cst.AttrStmt(attrs[0].first, semi, attrs=attrs, semi=semi)
                stmt = self.parse_statement()
                return stmt
        if t.kind == IDENT:
            x = t.text
            if x == "if":
                return self.parse_if()
            if x == "while":
                kw = self.next()
                lp = self.expect_punct("(")
                cond = self.parse_expression()
                rp = self.expect_punct(")")
                body = self.parse_statement()
                return cst.While(kw, body.last, kw=kw, lp=lp, cond=cond, rp=rp, body=body)
            if x == "do":
                kw = self.next()
                body = self.parse_statement()
                if not self.at_ident("while"):
                    raise ParseError(self.peek() or body.last, "expected 'while'")
                wkw = self.next()
                lp = self.expect_punct("(")
                cond = self.parse_expression()
                rp = self.expect_punct(")")
                semi = self.expect_punct(";") if self.at_punct(";") else None
                return cst.DoWhile(kw, semi or rp, kw=kw, body=body, while_kw=wkw, lp=lp,
                                   cond=cond, rp=rp, semi=semi)
            if x == "for":
                return self.parse_for()
            if x == "switch":
                kw = self.next()
                lp = self.expect_punct("(")
                cond = self.parse_expression()
                rp = self.expect_punct(")")
                body = self.parse_statement()
                return cst.Switch(kw, body.last, kw=kw, lp=lp, cond=cond, rp=rp, body=body)
            if x == "case":
                kw = self.next()
                value = self.parse_conditional()
                ellipsis = value2 = None
                if self.at_punct("..."):
                    ellipsis = self.next()
                    value2 = self.parse_conditional()
                colon = self.expect_punct(":")
                stmt = self.parse_label_target()
                return cst.Case(kw, stmt.last if stmt else colon, kw=kw, value=value,
                                ellipsis=ellipsis, value2=value2, colon=colon, stmt=stmt)
            if x == "default" and self.at_punct(":", k=1):
                kw = self.next()
                colon = self.next()
                stmt = self.parse_label_target()
                return cst.Default(kw, stmt.last if stmt else colon, kw=kw, colon=colon, stmt=stmt)
            if x == "goto":
                kw = self.next()
                if self.at_punct("*"):
                    target = self.parse_cast()
                else:
                    tok = self.expect_ident()
                    target = cst.Name(tok, tok, tok=tok)
                semi = self.expect_punct(";")
                return cst.Goto(kw, semi, kw=kw, target=target, semi=semi)
            if x in ("break", "continue"):
                kw = self.next()
                semi = self.expect_punct(";")
                return cst.Jump(kw, semi, kw=kw, semi=semi)
            if x == "return":
                kw = self.next()
                value = None
                if not self.at_punct(";"):
                    value = self.parse_expression()
                semi = self.expect_punct(";")
                return cst.Return(kw, semi, kw=kw, value=value, semi=semi)
            if x in ASM_KW and (self.at_punct("(", k=1) or self.at_ident(*ASM_QUALS, k=1)):
                return self.parse_asm_stmt()
            if x == "_Pragma" and self.at_punct("(", k=1):
                return self.parse_pragma()
            if x in ATTR_KW:
                attr = self.parse_gnu_attribute()
                if self.at_punct(";"):
                    semi = self.next()
                    return cst.AttrStmt(attr.first, semi, attrs=[attr], semi=semi)
                return self.parse_statement()
            if self.at_punct(":", k=1) and x not in KEYWORDS:
                name = self.next()
                attrs = []
                colon = self.next()
                while self.at_attribute():
                    attrs.append(self.parse_any_attribute())
                stmt = self.parse_label_target()
                return cst.Label(name, stmt.last if stmt else colon, name=name, attrs=attrs,
                                 colon=colon, stmt=stmt)
            macro = self.try_macro_statement()
            if macro is not None:
                return macro
        expr = self.parse_expression()
        if not self.at_punct(";"):
            nxt = self.peek()
            if isinstance(expr, cst.Call) and (nxt is None or nxt.line > expr.last.end_line or
                                                nxt.is_punct("}")):
                # A macro invocation that stands for a whole statement.
                return cst.MacroStmt(expr.first, expr.last, call=expr, body=None, semi=None)
            raise ParseError(nxt or expr.last, "expected ';'")
        semi = self.next()
        return cst.ExprStmt(expr.first, semi, expr=expr, semi=semi)

    def parse_label_target(self):
        """The statement after a label, if there is one."""
        if self.at_punct("}"):
            return None
        if self.is_declaration_start():
            return None
        return self.parse_statement()

    def try_macro_statement(self):
        """A macro that opens a statement, such as a loop macro, or that
        stands for a whole statement without a semicolon."""
        t = self.peek()
        if not self.at_punct("(", k=1) or t.text in KEYWORDS or t.text in self.sym.values:
            return None
        close = self.partner(self.pos + 1)
        if close < 0:
            return None
        if close + 1 >= self.end:
            call = self.parse_postfix()
            return cst.MacroStmt(call.first, call.last, call=call, body=None, semi=None)
        after = self.toks[close + 1]
        rp = self.toks[close]
        if after.is_punct("{"):
            pass
        elif after.kind == IDENT and after.text != "else" and after.kind != STRING:
            if after.line > rp.line and after.col <= t.col:
                # The next line starts a statement of its own: the macro
                # stands alone, without a semicolon.
                call = self.parse_postfix()
                if not isinstance(call, cst.Call):
                    return None
                return cst.MacroStmt(call.first, call.last, call=call, body=None, semi=None)
        else:
            return None
        call = self.parse_postfix()
        if not isinstance(call, cst.Call) or self.pos != close + 1:
            return None
        body = self.parse_statement()
        return cst.MacroStmt(call.first, body.last, call=call, body=body, semi=None)

    def parse_if(self):
        kw = self.next()
        lp = self.expect_punct("(")
        cond = self.parse_expression()
        rp = self.expect_punct(")")
        then = self.parse_statement()
        else_kw = other = None
        if self.at_ident("else"):
            else_kw = self.next()
            other = self.parse_statement()
        last = other.last if other is not None else then.last
        return cst.If(kw, last, kw=kw, lp=lp, cond=cond, rp=rp, then=then, else_kw=else_kw,
                      other=other)

    def parse_for(self):
        kw = self.next()
        lp = self.expect_punct("(")
        self.local_types.append(set())
        try:
            init = None
            if self.at_punct(";"):
                semi1 = self.next()
            elif self.is_declaration_start():
                init = self.parse_declaration()
                semi1 = init.semi
            else:
                init = self.parse_expression()
                semi1 = self.expect_punct(";")
            cond = None
            if not self.at_punct(";"):
                cond = self.parse_expression()
            semi2 = self.expect_punct(";")
            step = None
            if not self.at_punct(")"):
                step = self.parse_expression()
            rp = self.expect_punct(")")
            body = self.parse_statement()
        finally:
            self.local_types.pop()
        return cst.For(kw, body.last, kw=kw, lp=lp, init=init, semi1=semi1, cond=cond,
                       semi2=semi2, step=step, rp=rp, body=body)

    def parse_asm_stmt(self):
        kw = self.next()
        quals = []
        while self.at_ident(*ASM_QUALS):
            quals.append(self.next())
        lp = self.expect_punct("(")
        saved = self.juxtapose
        self.juxtapose = True
        try:
            template = self.parse_assignment()
        finally:
            self.juxtapose = saved
        sections = []
        while self.at_punct(":"):
            colon = self.next()
            operands = []
            commas = []
            if not self.at_punct(":", ")"):
                while True:
                    operands.append(self.parse_asm_operand())
                    if self.at_punct(","):
                        commas.append(self.next())
                        continue
                    break
            last = operands[-1].last if operands else colon
            sections.append(cst.AsmSection(colon, last, colon=colon, operands=operands,
                                           commas=commas))
        rp = self.expect_punct(")")
        semi = None
        if self.at_punct(";"):
            semi = self.next()
        return cst.AsmStmt(kw, semi or rp, kw=kw, quals=quals, lp=lp, template=template,
                           sections=sections, rp=rp, semi=semi)

    def parse_asm_operand(self):
        first = self.peek()
        name = None
        if self.at_punct("["):
            self.next()
            name = self.expect_ident()
            self.expect_punct("]")
        t = self.peek()
        if t is not None and t.kind == STRING:
            constraint = self.parse_primary()
            if self.at_punct("("):
                lp = self.next()
                expr = self.parse_expression()
                rp = self.expect_punct(")")
                return cst.AsmOperand(first, rp, name=name, constraint=constraint, lp=lp,
                                      expr=expr, rp=rp)
            return cst.AsmOperand(first, constraint.last, name=name, constraint=constraint,
                                  lp=None, expr=None, rp=None)
        expr = self.parse_assignment()
        return cst.AsmOperand(first, expr.last, name=name, constraint=None, lp=None, expr=expr,
                              rp=None)

    # Expressions.

    def parse_expression(self):
        e = self.parse_assignment()
        if self.at_punct(","):
            items = [e]
            commas = []
            while self.at_punct(","):
                commas.append(self.next())
                items.append(self.parse_assignment())
            return cst.CommaExpr(items[0].first, items[-1].last, items=items, commas=commas)
        return e

    def parse_assignment(self):
        left = self.parse_conditional()
        t = self.peek()
        if t is not None and t.kind == PUNCT and t.text in ASSIGN_OPS:
            op = self.next()
            right = self.parse_assignment()
            return cst.Assign(left.first, right.last, op=op, left=left, right=right)
        return left

    def parse_conditional(self):
        cond = self.parse_binary(1)
        if self.at_punct("?"):
            q = self.next()
            then = None
            if not self.at_punct(":"):
                then = self.parse_expression()
            colon = self.expect_punct(":")
            other = self.parse_conditional()
            if isinstance(other, cst.Node) and self.at_punct(*ASSIGN_OPS):
                # GNU accepts an assignment in the last branch.
                op = self.next()
                right = self.parse_assignment()
                other = cst.Assign(other.first, right.last, op=op, left=other, right=right)
            return cst.Cond(cond.first, other.last, cond=cond, q=q, then=then, colon=colon,
                            other=other)
        return cond

    def parse_binary(self, min_prec):
        left = self.parse_cast()
        while True:
            t = self.peek()
            if t is None or t.kind != PUNCT:
                break
            prec = BINARY_PREC.get(t.text)
            if prec is None or prec < min_prec:
                break
            op = self.next()
            right = self.parse_binary(prec + 1)
            left = cst.Binary(left.first, right.last, op=op, left=left, right=right)
        return left

    def paren_starts_type(self, k):
        """Whether the parenthesis at offset k-1 opens a type name."""
        t = self.peek(k)
        if t is None or t.kind != IDENT:
            return False
        if self.starts_type(t, strict=True):
            return True
        x = t.text
        if x in KEYWORDS or x in self.sym.values or self.sym.is_function_macro(x):
            return False
        if self.sym.object_macros and x in self.sym.object_macros:
            return False
        # An unknown name: a cast when what follows the parenthesis can only
        # be an operand.
        close = self.partner(self.pos + k - 1)
        if close < 0:
            return False
        inner = self.toks[self.pos + k : close]
        if not all(tok.kind == IDENT or tok.is_punct("*") for tok in inner):
            return False
        if len(inner) > 1 and inner[-1].is_punct("*"):
            return True
        if len(inner) != 1:
            return False
        after = self.toks[close + 1] if close + 1 < self.end else None
        if after is None:
            return False
        if after.kind in (IDENT, NUMBER, CHAR, STRING):
            return after.text not in STATEMENT_KW
        # A compound literal: no expression is followed by a brace.
        return after.is_punct("~", "!", "{")

    def parse_cast(self):
        if self.at_punct("(") and self.paren_starts_type(1):
            lp = self.next()
            tn = self.parse_type_name(force_type=True)
            rp = self.expect_punct(")")
            if self.at_punct("{"):
                init = self.parse_init_list()
                node = cst.CompoundLit(lp, init.last, lp=lp, type=tn, rp=rp, init=init)
                return self.parse_postfix_tail(node)
            operand = self.parse_cast()
            return cst.Cast(lp, operand.last, lp=lp, type=tn, rp=rp, operand=operand)
        return self.parse_unary()

    def parse_unary(self):
        t = self.peek()
        if t is None:
            raise ParseError(self.last_token(), "expected an expression")
        if t.kind == PUNCT:
            if t.text in UNARY_OPS:
                op = self.next()
                operand = self.parse_unary() if t.text in ("++", "--") else self.parse_cast()
                return cst.Unary(op, operand.last, op=op, operand=operand)
            if t.text == "&&" and self.at_ident(k=1):
                op = self.next()
                name = self.next()
                operand = cst.Name(name, name, tok=name)
                return cst.Unary(op, name, op=op, operand=operand)
        elif t.kind == IDENT:
            if t.text in SIZEOF_KW:
                op = self.next()
                if self.at_punct("(") and self.paren_starts_type(1):
                    close = self.partner(self.pos)
                    if close > 0 and close + 1 < self.end and self.toks[close + 1].is_punct("{"):
                        operand = self.parse_unary()
                        return cst.Unary(op, operand.last, op=op, operand=operand)
                    lp = self.next()
                    tn = self.parse_type_name(force_type=True)
                    rp = self.expect_punct(")")
                    return cst.SizeofType(op, rp, op=op, lp=lp, type=tn, rp=rp)
                operand = self.parse_unary()
                return cst.Unary(op, operand.last, op=op, operand=operand)
            if t.text in ("__extension__", "__real__", "__imag__"):
                op = self.next()
                operand = self.parse_cast()
                return cst.Unary(op, operand.last, op=op, operand=operand)
        return self.parse_postfix()

    def parse_postfix(self):
        node = self.parse_primary()
        node = self.parse_postfix_tail(node)
        if isinstance(node, (cst.Name, cst.Call)) and self.peek() is not None:
            if self.peek().kind == STRING:
                return self.parse_string_concat(node)
            if self.juxtapose and self.macro_piece_follows():
                # Macros juxtaposed build a string or a template only where
                # a literal is among them: else they are separate items.
                start = self.pos
                joined = self.parse_string_concat(node)
                if any(not isinstance(p, cst.Node) for p in joined.pieces):
                    return joined
                self.pos = start
        return node

    def macro_piece_follows(self):
        """Whether the next token is a macro that a string or a template
        is built from, as in SAVE_REGISTERS "ret\\n\\t": no expression is
        followed by a name in C, so it can only be one."""
        t = self.peek()
        if t is None or t.kind != IDENT or t.text in KEYWORDS:
            return False
        n1 = self.peek(1)
        if n1 is not None and (n1.kind == STRING or n1.is_punct("(") and self.sym.is_function_macro(
            t.text
        )):
            return True
        if self.sym.is_function_macro(t.text) or t.text in self.sym.object_macros:
            return True
        return False

    def parse_postfix_tail(self, node):
        while True:
            t = self.peek()
            if t is None or t.kind != PUNCT:
                break
            if t.text == "(":
                node = self.parse_call(node)
            elif t.text == "[":
                lb = self.next()
                index = self.parse_expression()
                rb = self.expect_punct("]")
                node = cst.Index(node.first, rb, base=node, lb=lb, index=index, rb=rb)
            elif t.text in (".", "->"):
                op = self.next()
                name = self.expect_ident()
                node = cst.Member(node.first, name, base=node, op=op, name=name)
            elif t.text in ("++", "--"):
                op = self.next()
                node = cst.PostIncDec(node.first, op, operand=node, op=op)
            else:
                break
        return node

    def parse_call(self, callee):
        lp = self.next()
        close = self.partner(self.pos - 1)
        if close < 0:
            raise ParseError(lp, "unbalanced parenthesis")
        args = []
        commas = []
        if close > self.pos:
            # Split the arguments at the commas outside brackets, then parse
            # each as whatever it holds.
            starts = [self.pos]
            i = self.pos
            while i < close:
                t = self.toks[i]
                if t.kind == PUNCT:
                    if t.text in ("(", "[", "{"):
                        j = self.partner(i)
                        if j < 0 or j > close:
                            raise ParseError(t, "unbalanced brackets")
                        i = j + 1
                        continue
                    if t.text == ",":
                        commas.append(t)
                        starts.append(i + 1)
                i += 1
            bounds = []
            for n, s in enumerate(starts):
                e = (starts[n + 1] - 1) if n + 1 < len(starts) else close
                bounds.append((s, e))
            for s, e in bounds:
                args.append(self.parse_argument(s, e, lp))
        self.pos = close + 1
        rp = self.toks[close]
        return cst.Call(callee.first, rp, callee=callee, lp=lp, args=args, commas=commas, rp=rp)

    def parse_argument(self, start, end, lp):
        """One argument, between start and end, as an expression, a type
        name, statements, or raw tokens."""
        if start >= end:
            # An empty macro argument.
            return None
        attempts = (self._arg_expression, self._arg_type, self._arg_statements)
        for attempt in attempts:
            sub = Parser(self.toks, self.sym, start, end, self.match)
            sub.local_types = self.local_types
            sub.juxtapose = True
            try:
                node = attempt(sub)
            except ParseError:
                continue
            if sub.pos == end and node is not None:
                return node
        return cst.Raw(self.toks[start], self.toks[end - 1])

    @staticmethod
    def _arg_expression(sub):
        if sub.at_punct("{"):
            return sub.parse_init_list()
        return sub.parse_assignment()

    @staticmethod
    def _arg_type(sub):
        return sub.parse_type_name()

    @staticmethod
    def _arg_statements(sub):
        # Statements end with semicolons or are blocks: macros side by side
        # with neither are pieces of something else.
        if not any(t.kind == PUNCT and t.text in (";", "{") for t in sub.toks[sub.pos:sub.end]):
            raise ParseError(sub.peek(), "not statements")
        items = []
        while sub.pos < sub.end:
            start = sub.pos
            item = sub._block_item()
            if isinstance(item, cst.ErrorNode) or sub.pos == start:
                raise ParseError(sub.peek(), "not statements")
            items.append(item)
        if not items:
            return None
        return cst.StmtSeq(items[0].first, items[-1].last, items=items)

    def parse_primary(self):
        t = self.peek()
        if t is None:
            raise ParseError(self.last_token(), "expected an expression")
        if t.kind == IDENT:
            if t.text == "_Generic":
                return self.parse_generic()
            if t.text in KEYWORDS and t.text not in ("true", "false", "nullptr"):
                if t.text not in EXPRESSION_KW:
                    raise ParseError(t, f"unexpected '{t.text}'")
            tok = self.next()
            return cst.Name(tok, tok, tok=tok)
        if t.kind in (NUMBER, CHAR):
            tok = self.next()
            return cst.Literal(tok, tok, tok=tok)
        if t.kind == STRING:
            return self.parse_string_concat(None)
        if t.kind == PUNCT:
            if t.text == "(":
                if self.at_punct("{", k=1):
                    lp = self.next()
                    block = self.parse_block()
                    rp = self.expect_punct(")")
                    return cst.StmtExpr(lp, rp, lp=lp, block=block, rp=rp)
                lp = self.next()
                expr = self.parse_expression()
                rp = self.expect_punct(")")
                return cst.Paren(lp, rp, lp=lp, expr=expr, rp=rp)
            if t.text == "{":
                return self.parse_init_list()
        raise ParseError(t, "expected an expression")

    def parse_string_concat(self, first_piece):
        pieces = []
        if first_piece is not None:
            pieces.append(first_piece)
        while True:
            t = self.peek()
            if t is None:
                break
            if t.kind == STRING:
                pieces.append(self.next())
                continue
            if t.kind == IDENT and t.text not in KEYWORDS and pieces and (
                not isinstance(pieces[-1], cst.Node) or self.juxtapose and self.macro_piece_follows()
            ):
                tok = self.next()
                node = cst.Name(tok, tok, tok=tok)
                if self.at_punct("(") and self.sym.is_function_macro(tok.text):
                    node = self.parse_call(node)
                pieces.append(node)
                continue
            break
        first = pieces[0].first if isinstance(pieces[0], cst.Node) else pieces[0]
        last = pieces[-1].last if isinstance(pieces[-1], cst.Node) else pieces[-1]
        return cst.StringLit(first, last, pieces=pieces)

    def parse_generic(self):
        kw = self.next()
        lp = self.expect_punct("(")
        control = self.parse_assignment()
        assocs = []
        commas = []
        while self.at_punct(","):
            commas.append(self.next())
            first = self.peek()
            if self.at_ident("default"):
                self.next()
                tn = None
            else:
                tn = self.parse_type_name()
            colon = self.expect_punct(":")
            value = self.parse_assignment()
            assocs.append(cst.GenericAssoc(first, value.last, type=tn, colon=colon, value=value))
        rp = self.expect_punct(")")
        return cst.Generic(kw, rp, kw=kw, lp=lp, control=control, assocs=assocs, commas=commas,
                           rp=rp)


def parse_tokens(tokens, symbols=None):
    parser = Parser(tokens, symbols)
    tu = parser.parse_translation_unit()
    tu.set_parents()
    return tu, parser.errors


def parse_fragment(tokens, symbols=None):
    """A macro body or other fragment, as the first form that parses.

    Returns a MacroBody whose form is "empty", "expression", "statements",
    "declarations", "type", "specifiers", or "raw".
    """
    if not tokens:
        return cst.MacroBody(None, None, form="empty", node=None)
    first, last = tokens[0], tokens[-1]
    match = match_brackets(tokens)

    def attempt(fn):
        p = Parser(tokens, symbols, 0, len(tokens), match)
        p.juxtapose = True
        try:
            node = fn(p)
        except ParseError:
            return None
        if p.pos != len(tokens) or p.errors:
            return None
        return node

    def expression(p):
        if p.at_punct("{"):
            return p.parse_init_list()
        return p.parse_expression()

    def statements(p):
        items = []
        while p.pos < p.end:
            items.append(p._block_item())
        return cst.StmtSeq(items[0].first, items[-1].last, items=items)

    def declarations(p):
        items = []
        while p.pos < p.end:
            items.append(p._external())
        return cst.StmtSeq(items[0].first, items[-1].last, items=items)

    def type_name(p):
        return p.parse_type_name()

    def specifiers(p):
        specs = p.parse_specs(allow_unknown_type=False)
        if not specs.items:
            raise ParseError(p.peek(), "no specifiers")
        return specs

    for form, fn in (
        ("expression", expression),
        ("statements", statements),
        ("declarations", declarations),
        ("type", type_name),
        ("specifiers", specifiers),
    ):
        node = attempt(fn)
        if node is not None:
            node.set_parents()
            return cst.MacroBody(first, last, form=form, node=node)
    return cst.MacroBody(first, last, form="raw", node=cst.Raw(first, last))
