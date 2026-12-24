"""Scope and standards: the forms each revision of C asks for."""

from .. import cst
from ..findings import register
from ..lexer import IDENT, PUNCT
from ..pp import names_macro
from . import file_check

S = "Scope and standards"

KEYWORD = register("std.keyword", S,
                   "asm and typeof are written plainly where the dialect has them, and as "
                   "__asm__ and __typeof__ in strict modes.")
REVISION = register("std.revision", S,
                    "Code uses only the forms that all of its standards accept, and the forms "
                    "its minimum standard introduces.")
HEADER_FIRST = register("std.header-first", S,
                        "What a standard header provides comes before builtins, predefined "
                        "macros, and attributes that do the same.", judgement=True)
EXTENSION = register("std.extension", S,
                     "Strict-mode code never uses __extension__, which silences -pedantic, "
                     "but for public headers and source libraries.")
ALTERNATE_KEYWORD = register("std.alternate-keyword", S,
                             "Standard keywords keep their standard spellings, never GNU's "
                             "alternate ones such as __volatile__ and __inline__, but in a "
                             "public header that needs one for a language or a standard that "
                             "lacks the keyword.")
FREESTANDING = register("std.freestanding", S,
                        "A freestanding source library, and a freestanding compiled library's "
                        "public headers, include only the headers that the C standard makes "
                        "freestanding, and rely on nothing in them that needs a support "
                        "library, but for memcpy, memmove, memset, and memcmp outside public "
                        "headers.")

# Every header of the C standard, from C89 to C23, and C2y's <stdcountof.h>,
# which compilers already ship.
C_STANDARD_HEADERS = frozenset((
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h", "inttypes.h",
    "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h", "signal.h", "stdalign.h",
    "stdarg.h", "stdatomic.h", "stdbit.h", "stdbool.h", "stdckdint.h", "stdcountof.h",
    "stddef.h", "stdint.h", "stdio.h", "stdlib.h", "stdnoreturn.h", "string.h", "tgmath.h",
    "threads.h", "time.h", "uchar.h", "wchar.h", "wctype.h",
))
# The headers each standard makes freestanding. C23 also makes parts of
# <stdlib.h>, <fenv.h>, and <math.h> freestanding, all of which need a support
# library, so a freestanding library has no use for them.
_C89_FREESTANDING = frozenset(("float.h", "limits.h", "stdarg.h", "stddef.h"))
_C99_FREESTANDING = _C89_FREESTANDING | {"iso646.h", "stdbool.h", "stdint.h"}
_C11_FREESTANDING = _C99_FREESTANDING | {"stdalign.h", "stdnoreturn.h"}
FREESTANDING_HEADERS = {
    89: _C89_FREESTANDING, 99: _C99_FREESTANDING, 11: _C11_FREESTANDING,
    17: _C11_FREESTANDING, 23: _C11_FREESTANDING | {"stdbit.h", "string.h"},
}
SUPPORT_ONLY_HEADERS = frozenset(("stdlib.h", "fenv.h", "math.h"))
# The four functions that GCC and Clang ask every freestanding environment to
# provide, and their builtins.
MEMORY_FUNCTIONS = frozenset(("memcpy", "memmove", "memset", "memcmp"))
MEMORY_BUILTINS = frozenset(f"__builtin_{name}" for name in MEMORY_FUNCTIONS)
# What the freestanding headers declare that needs a support library.
SUPPORT_LIBRARY_FUNCTIONS = frozenset((
    "memchr", "memccpy", "memset_explicit", "strlen", "strcmp", "strncmp", "strcpy",
    "strncpy", "strcat", "strncat", "strchr", "strrchr", "strstr", "strtok", "strerror",
    "strspn", "strcspn", "strpbrk", "strcoll", "strxfrm", "strdup", "strndup",
    "memalignment", "strtod", "strtof", "strtold", "strfromd", "strfromf", "strfroml",
))
STDBIT_FUNCTIONS = frozenset(
    f"stdc_{name}{suffix}"
    for name in ("leading_zeros", "leading_ones", "trailing_zeros", "trailing_ones",
                 "first_leading_zero", "first_leading_one", "first_trailing_zero",
                 "first_trailing_one", "count_zeros", "count_ones", "has_single_bit",
                 "bit_width", "bit_floor", "bit_ceil")
    for suffix in ("", "_uc", "_us", "_ui", "_ul", "_ull")
)

# What a builtin or predefined macro does that a standard header provides:
# name -> (header, replacement, minimum revision).
STANDARD_FACILITIES = {
    "__CHAR_BIT__": ("limits.h", "CHAR_BIT", 89),
    "__SCHAR_MAX__": ("limits.h", "SCHAR_MAX", 89),
    "__SHRT_MAX__": ("limits.h", "SHRT_MAX", 89),
    "__INT_MAX__": ("limits.h", "INT_MAX", 89),
    "__LONG_MAX__": ("limits.h", "LONG_MAX", 89),
    "__LONG_LONG_MAX__": ("limits.h", "LLONG_MAX", 99),
    "__SIZE_MAX__": ("stdint.h", "SIZE_MAX", 99),
    "__PTRDIFF_MAX__": ("stdint.h", "PTRDIFF_MAX", 99),
    "__INTMAX_MAX__": ("stdint.h", "INTMAX_MAX", 99),
    "__UINTMAX_MAX__": ("stdint.h", "UINTMAX_MAX", 99),
    "__INTPTR_MAX__": ("stdint.h", "INTPTR_MAX", 99),
    "__UINTPTR_MAX__": ("stdint.h", "UINTPTR_MAX", 99),
    "__INT8_MAX__": ("stdint.h", "INT8_MAX", 99),
    "__INT16_MAX__": ("stdint.h", "INT16_MAX", 99),
    "__INT32_MAX__": ("stdint.h", "INT32_MAX", 99),
    "__INT64_MAX__": ("stdint.h", "INT64_MAX", 99),
    "__UINT8_MAX__": ("stdint.h", "UINT8_MAX", 99),
    "__UINT16_MAX__": ("stdint.h", "UINT16_MAX", 99),
    "__UINT32_MAX__": ("stdint.h", "UINT32_MAX", 99),
    "__UINT64_MAX__": ("stdint.h", "UINT64_MAX", 99),
    "__SIZE_TYPE__": ("stddef.h", "size_t", 89),
    "__PTRDIFF_TYPE__": ("stddef.h", "ptrdiff_t", 89),
    "__WCHAR_TYPE__": ("stddef.h", "wchar_t", 89),
    "__INTPTR_TYPE__": ("stdint.h", "intptr_t", 99),
    "__UINTPTR_TYPE__": ("stdint.h", "uintptr_t", 99),
    "__INTMAX_TYPE__": ("stdint.h", "intmax_t", 99),
    "__UINTMAX_TYPE__": ("stdint.h", "uintmax_t", 99),
    "__INT8_TYPE__": ("stdint.h", "int8_t", 99),
    "__INT16_TYPE__": ("stdint.h", "int16_t", 99),
    "__INT32_TYPE__": ("stdint.h", "int32_t", 99),
    "__INT64_TYPE__": ("stdint.h", "int64_t", 99),
    "__UINT8_TYPE__": ("stdint.h", "uint8_t", 99),
    "__UINT16_TYPE__": ("stdint.h", "uint16_t", 99),
    "__UINT32_TYPE__": ("stdint.h", "uint32_t", 99),
    "__UINT64_TYPE__": ("stdint.h", "uint64_t", 99),
    "__builtin_offsetof": ("stddef.h", "offsetof", 89),
    "__builtin_va_list": ("stdarg.h", "va_list", 89),
    "__builtin_va_start": ("stdarg.h", "va_start", 89),
    "__builtin_va_arg": ("stdarg.h", "va_arg", 89),
    "__builtin_va_end": ("stdarg.h", "va_end", 89),
    "__builtin_va_copy": ("stdarg.h", "va_copy", 99),
    "__builtin_unreachable": ("stddef.h", "unreachable()", 23),
    "__builtin_popcount": ("stdbit.h", "stdc_count_ones()", 23),
    "__builtin_popcountl": ("stdbit.h", "stdc_count_ones()", 23),
    "__builtin_popcountll": ("stdbit.h", "stdc_count_ones()", 23),
    "__builtin_clz": ("stdbit.h", "stdc_leading_zeros()", 23),
    "__builtin_clzl": ("stdbit.h", "stdc_leading_zeros()", 23),
    "__builtin_clzll": ("stdbit.h", "stdc_leading_zeros()", 23),
    "__builtin_ctz": ("stdbit.h", "stdc_trailing_zeros()", 23),
    "__builtin_ctzl": ("stdbit.h", "stdc_trailing_zeros()", 23),
    "__builtin_ctzll": ("stdbit.h", "stdc_trailing_zeros()", 23),
    "__builtin_add_overflow": ("stdckdint.h", "ckd_add()", 23),
    "__builtin_sub_overflow": ("stdckdint.h", "ckd_sub()", 23),
    "__builtin_mul_overflow": ("stdckdint.h", "ckd_mul()", 23),
    "__BYTE_ORDER__": ("stdbit.h", "__STDC_ENDIAN_NATIVE__", 23),
    "__ORDER_LITTLE_ENDIAN__": ("stdbit.h", "__STDC_ENDIAN_LITTLE__", 23),
    "__ORDER_BIG_ENDIAN__": ("stdbit.h", "__STDC_ENDIAN_BIG__", 23),
    "__FLT_MAX__": ("float.h", "FLT_MAX", 89),
    "__DBL_MAX__": ("float.h", "DBL_MAX", 89),
    "__FLT_MIN__": ("float.h", "FLT_MIN", 89),
    "__DBL_MIN__": ("float.h", "DBL_MIN", 89),
    "__FLT_EPSILON__": ("float.h", "FLT_EPSILON", 89),
    "__DBL_EPSILON__": ("float.h", "DBL_EPSILON", 89),
    "__FLT_MANT_DIG__": ("float.h", "FLT_MANT_DIG", 89),
    "__DBL_MANT_DIG__": ("float.h", "DBL_MANT_DIG", 89),
    "__LDBL_MANT_DIG__": ("float.h", "LDBL_MANT_DIG", 89),
    "__builtin_inff": ("float.h", "INFINITY", 23),
    "__builtin_inf": ("float.h", "INFINITY", 23),
    "__builtin_nanf": ("float.h", "NAN", 23),
}
for _w in (8, 16, 32, 64):
    STANDARD_FACILITIES[f"__INT{_w}_C"] = ("stdint.h", f"INT{_w}_C()", 99)
    STANDARD_FACILITIES[f"__UINT{_w}_C"] = ("stdint.h", f"UINT{_w}_C()", 99)
for _name in ("load", "store", "exchange", "compare_exchange", "compare_exchange_n",
              "fetch_add", "fetch_sub", "fetch_and", "fetch_or", "fetch_xor", "load_n",
              "store_n", "exchange_n", "add_fetch", "sub_fetch", "and_fetch", "or_fetch",
              "xor_fetch", "thread_fence", "signal_fence", "test_and_set", "clear"):
    STANDARD_FACILITIES[f"__atomic_{_name}"] = ("stdatomic.h", "<stdatomic.h>", 11)
for _name in ("fetch_and_add", "fetch_and_sub", "fetch_and_or", "fetch_and_and",
              "fetch_and_xor", "add_and_fetch", "sub_and_fetch", "or_and_fetch", "and_and_fetch",
              "xor_and_fetch", "bool_compare_and_swap", "val_compare_and_swap", "synchronize",
              "lock_test_and_set", "lock_release"):
    STANDARD_FACILITIES[f"__sync_{_name}"] = ("stdatomic.h", "<stdatomic.h>", 11)
STRING_FUNCTIONS = ("memcpy", "memmove", "memset", "memcmp", "memchr", "strlen", "strcmp",
                    "strncmp", "strcpy", "strncpy", "strchr", "strrchr", "strstr", "strcat")
for _name in STRING_FUNCTIONS:
    STANDARD_FACILITIES[f"__builtin_{_name}"] = ("string.h", f"{_name}()", 89)

C11_KEYWORDS = {
    "_Static_assert": "a static assertion", "_Alignas": "_Alignas", "_Alignof": "_Alignof",
    "_Noreturn": "_Noreturn", "_Generic": "_Generic", "_Atomic": "_Atomic",
    "_Thread_local": "_Thread_local",
}
C23_KEYWORDS = {
    "nullptr": "nullptr", "constexpr": "constexpr", "typeof_unqual": "typeof_unqual",
    "_BitInt": "_BitInt", "__VA_OPT__": "__VA_OPT__",
}
# GNU's alternate spellings of standard keywords.
ALTERNATE_KEYWORDS = {
    "__volatile__": "volatile", "__volatile": "volatile", "__inline__": "inline",
    "__inline": "inline", "__const__": "const", "__const": "const", "__signed__": "signed",
    "__signed": "signed", "__restrict__": "restrict", "__restrict": "restrict",
}


@file_check
def check(ctx):
    if not ctx.is_c:
        return
    _keywords(ctx)
    _extension(ctx)
    _alternate_keywords(ctx)
    _revision_tokens(ctx)
    _revision_nodes(ctx)
    _header_first(ctx)
    if restricted_to_freestanding(ctx):
        _freestanding(ctx)


def _available(ctx, header):
    if restricted_to_freestanding(ctx) and not all(
        header in FREESTANDING_HEADERS[y] for y in ctx.years
    ):
        return False
    return ctx.project.header_available(ctx, header)


def restricted_to_freestanding(ctx):
    """Whether a file is one that the programs using it build: a freestanding
    source library's, or a freestanding compiled library's public header."""
    cfg = ctx.config
    if not cfg.freestanding or not ctx.is_c:
        return False
    return ctx.public_header or (cfg.is_source_library and ctx.is_c)


def _freestanding(ctx):
    from ..standards import kept_from

    for inc in ctx.pp.includes:
        if not inc.angled or inc.path not in C_STANDARD_HEADERS:
            continue
        bad = [y for y in ctx.years if inc.path not in FREESTANDING_HEADERS[y]]
        # An include that its conditions keep from every standard it is no
        # freestanding header of is fine; one under a condition that nothing
        # can decide, such as __has_include, is kept from none.
        if not bad or kept_from(ctx, inc.tok, [("c", y) for y in bad]):
            continue
        free = [y for y in FREESTANDING_HEADERS if inc.path in FREESTANDING_HEADERS[y]]
        if inc.path in SUPPORT_ONLY_HEADERS:
            why = "what C23 makes freestanding of it needs a support library"
        elif not free:
            why = "no C standard makes it freestanding"
        else:
            standard = "C89" if free[0] == 89 else f"C{free[0]:02d}"
            why = f"only {standard} and later make it freestanding"
        ctx.report(FREESTANDING, inc.tok, f"a freestanding library includes no <{inc.path}>: "
                   f"{why}, whatever the compiler or freestanding-c-hdrs provide")
    defined = _defined_functions(ctx)
    tokens = ctx.lexed.tokens
    for i, t in enumerate(tokens):
        if t.kind != IDENT or t.text in defined or names_macro(ctx.lexed, tokens, i):
            continue
        before = tokens[i - 1] if i > 0 else None
        if before is not None and before.kind == PUNCT and before.text in (".", "->"):
            continue
        x = t.text
        if x in SUPPORT_LIBRARY_FUNCTIONS:
            ctx.report(FREESTANDING, t, f"'{x}' needs a support library, which a freestanding "
                       "library cannot rely on")
        elif x in STDBIT_FUNCTIONS and _function_itself(tokens, i):
            ctx.report(FREESTANDING, t, f"'{x}' used as a function rather than through its "
                       "macro needs a support library, which a freestanding library cannot "
                       "rely on")
        elif ctx.public_header and (x in MEMORY_FUNCTIONS or x in MEMORY_BUILTINS):
            ctx.report(FREESTANDING, t, f"a freestanding library's public header does "
                       f"without '{x}': its own declaration would clash with <cstring> in C++")


def _function_itself(tokens, i):
    """Whether a name is used as the function itself: its address taken, or
    called with its macro suppressed, as in '(name)(...)'."""
    after = tokens[i + 1] if i + 1 < len(tokens) else None
    if after is not None and after.kind == PUNCT and after.text == "(":
        return False
    return True


def _defined_functions(ctx):
    """The functions a file defines, which it does not need a library for."""
    out = set()
    for fn in ctx.nodes(cst.FunctionDef):
        from .naming import _declarator_name

        name = _declarator_name(fn.declarator)
        if name is not None:
            out.add(name.text)
    return out


def _includes(ctx, header):
    return any(inc.path == header for inc in ctx.pp.includes)


def _keywords(ctx):
    for t in ctx.lexed.tokens:
        if t.kind != IDENT:
            continue
        x = t.text
        if x in ("__asm__", "__asm"):
            if ctx.gnu:
                ctx.report(KEYWORD, t, f"'{x}' is written 'asm' in the GNU dialects")
        elif x == "asm":
            if ctx.strict and _is_asm_keyword(ctx, t):
                ctx.report(KEYWORD, t, "'asm' is written '__asm__' in strict modes, where GCC and "
                           "Clang reject it")
        elif x in ("__typeof__", "__typeof"):
            if ctx.gnu or ctx.min_year == 23:
                ctx.report(KEYWORD, t, f"'{x}' is written 'typeof' where the dialect has it")
        elif x == "typeof":
            if ctx.strict and ctx.min_year != 23 and _followed_by_paren(ctx, t):
                ctx.report(KEYWORD, t, "'typeof' is written '__typeof__' in strict modes before "
                           "C23")


def _extension(ctx):
    """__extension__ silences -pedantic, which strict-mode code builds under,
    but for public headers and source libraries, which build under the
    strict standards whatever their users' dialect, and where lib.gnu asks
    for the guard that other compilers need."""
    if not ctx.strict or ctx.public_header or ctx.config.is_source_library:
        return
    for t in ctx.lexed.tokens:
        if t.kind == IDENT and t.text == "__extension__":
            ctx.report(EXTENSION, t, "strict-mode code never uses __extension__, which "
                       "silences -pedantic for whatever follows it")


def _alternate_keywords(ctx):
    from ..keywords import keyword_wherever_compiled

    for t in ctx.lexed.tokens:
        if t.kind != IDENT or t.text not in ALTERNATE_KEYWORDS:
            continue
        word = ALTERNATE_KEYWORDS[t.text]
        # A public header needs one where a language or a standard that
        # compiles it lacks the keyword, as C++ and C89 lack restrict.
        if ctx.public_header and not keyword_wherever_compiled(ctx, t, word):
            continue
        ctx.report(ALTERNATE_KEYWORD, t, f"'{t.text}' is written '{word}'")


def _is_asm_keyword(ctx, t):
    nxt = _next_token(ctx, t)
    return nxt is not None and (nxt.is_punct("(") or nxt.text in ("volatile", "goto", "inline"))


def _followed_by_paren(ctx, t):
    nxt = _next_token(ctx, t)
    return nxt is not None and nxt.is_punct("(")


def _next_token(ctx, t):
    toks = ctx.lexed.tokens
    i = t.index + 1
    return toks[i] if i < len(toks) else None


def _revision_tokens(ctx):
    from ..standards import kept_from

    year = ctx.min_year
    before_c11 = [("c", y) for y in ctx.years if y in (89, 99)]
    before_c23 = [("c", y) for y in ctx.years if y != 23]
    for t in ctx.lexed.tokens:
        if t.kind != IDENT:
            continue
        x = t.text
        # A later standard's form under a condition that selects it, in code
        # or in a macro's body.
        if x in C23_KEYWORDS and kept_from(ctx, t, before_c23):
            continue
        if x in ("_Static_assert", "static_assert") and year in (89, 99):
            ctx.report(REVISION, t, "C99 code asserts statically by the negative-array trick "
                       "alone, even under a condition that selects a later standard")
            continue
        if (x in C11_KEYWORDS or x == "static_assert") and kept_from(ctx, t, before_c11):
            continue
        if x in C23_KEYWORDS and year != 23:
            ctx.report(REVISION, t, f"'{x}' is a C23 form, for code whose minimum is C23")
        elif x in C11_KEYWORDS and year in (89, 99):
            if x == "_Static_assert" and year == 99:
                ctx.report(REVISION, t, "C99 code has no static assertions at all")
            elif x in ("_Alignas", "_Alignof", "_Noreturn") and year == 99:
                ctx.report(REVISION, t, f"'{x}' is a C11 form: C99 code uses the GNU forms for "
                           "alignment and noreturn")
            else:
                ctx.report(REVISION, t, f"'{x}' is a C11 form, for code whose minimum is C11")
        elif x == "static_assert" and year in (89, 99):
            ctx.report(REVISION, t, "C99 code has no static assertions at all")
        elif x in ("elifdef", "elifndef") and t.directive >= 0 and year != 23:
            d = ctx.lexed.directive_of(t)
            if d is not None and d.name_tok is t:
                ctx.report(REVISION, t, f"'#{x}' is a C23 form, for code whose minimum is C23")
    if year == 23:
        _c23_replacements(ctx)
    elif year in (11, 17):
        _c11_replacements(ctx)
    _block_scope_tricks(ctx)


def _block_scope_tricks(ctx):
    from .declarations import is_negative_array_trick

    for fn in ctx.nodes(cst.FunctionDef):
        for node in fn.body.walk():
            if isinstance(node, cst.Declaration) and is_negative_array_trick(node):
                ctx.report(REVISION, node, "the negative-array trick goes at file scope, as "
                           "-Wall warns about a typedef in a block that nothing uses")


def _c23_replacements(ctx):
    """Code whose minimum is C23 writes C23's own forms."""
    replacements = {
        "NULL": "nullptr", "_Static_assert": "static_assert", "_Alignas": "alignas",
        "_Alignof": "alignof", "__alignof__": "alignof", "_Noreturn": "[[noreturn]]",
        "__typeof__": "typeof", "_Bool": "bool",
    }
    for t in ctx.lexed.tokens:
        if t.kind != IDENT:
            continue
        if t.text in replacements:
            if t.text == "NULL" and t.directive >= 0 and _defines(ctx, t, "NULL"):
                continue
            ctx.report(REVISION, t, f"code whose minimum is C23 writes '{replacements[t.text]}', "
                       f"not '{t.text}'")
        elif t.text in ("__attribute__", "__attribute") and not ctx.public_header:
            ctx.report(REVISION, t, "code whose minimum is C23 writes attributes as [[...]], "
                       "with [[gnu::...]] for GCC's own")
    tokens = ctx.lexed.tokens
    for i, tok in enumerate(tokens):
        if not tok.is_punct("##") or i == 0 or i + 1 >= len(tokens):
            continue
        if tokens[i - 1].is_punct(",") and tokens[i + 1].text == "__VA_ARGS__":
            ctx.report(REVISION, tok, "code whose minimum is C23 writes '__VA_OPT__(,)' rather "
                       "than GNU's ', ## __VA_ARGS__'")
    for inc in ctx.pp.includes:
        if inc.path in ("stdbool.h", "stdalign.h", "stdnoreturn.h") and inc.angled:
            ctx.report(REVISION, inc.directive.hash, f"code whose minimum is C23 needs no "
                       f"<{inc.path}>, as C23 has its keywords")
    for node in ctx.nodes(cst.InitList):
        items = node.items
        if len(items) == 1 and isinstance(items[0], cst.Literal) and items[0].tok.text == "0":
            if _initialises(node):
                ctx.report(REVISION, node, "code whose minimum is C23 zero-initialises with "
                           "'{}'")


def _defines(ctx, t, name):
    d = ctx.lexed.directive_of(t)
    return d is not None and d.name in ("define", "undef", "ifdef", "ifndef")


def _initialises(node):
    p = node.parent
    return isinstance(p, (cst.InitDeclarator, cst.CompoundLit))


def _c11_replacements(ctx):
    """C11 and C17 write the standard forms where their headers are
    available, never GNU attributes in their place, but in public headers,
    for code that C++ or a standard before C11 builds too, which spell those
    forms otherwise or lack them."""
    from ..standards import compiling

    pairs = (
        ("_Alignas", "alignas", "stdalign.h"), ("_Alignof", "alignof", "stdalign.h"),
        ("_Noreturn", "noreturn", "stdnoreturn.h"), ("_Static_assert", "static_assert",
                                                     "assert.h"),
    )
    # A header takes nothing from itself, as <stdnoreturn.h> defines noreturn.
    own = ctx.include_names()

    def beyond_c11(tok):
        return ctx.public_header and any(language == "c++" or year in (89, 99)
                                         for language, year in compiling(ctx, tok))

    for t in ctx.lexed.tokens:
        if t.kind != IDENT or beyond_c11(t):
            continue
        for old, new, header in pairs:
            if t.text == old and header not in own and _available(ctx, header):
                ctx.report(REVISION, t, f"'{new}' from <{header}>, which is available, rather "
                           f"than '{old}'")
        if t.text == "__alignof__" or t.text == "__alignof":
            ctx.report(REVISION, t, "C11 and C17 write alignof or _Alignof, never the GNU "
                       "__alignof__")
    for node in ctx.nodes(cst.Attribute):
        text = ctx.source.text[node.first.start:node.last.end]
        if node.first.text not in ("__attribute__", "__attribute") or beyond_c11(node.first):
            continue
        for word, standard in (("noreturn", "noreturn"), ("aligned", "alignas")):
            if f"({word}" in text.replace("__", "").replace(" ", "") or f",{word}" in (
                text.replace("__", "").replace(" ", "")
            ):
                ctx.report(REVISION, node, f"C11 and C17 write {standard} rather than the GNU "
                           f"{word} attribute")


def _revision_nodes(ctx):
    year = ctx.min_year
    for node in ctx.nodes():
        if isinstance(node, cst.Attribute) and node.first.is_punct("[") and year != 23:
            ctx.report(REVISION, node, "[[...]] attributes are a C23 form, for code whose minimum "
                       "is C23")
        elif isinstance(node, cst.InitList) and not node.items and year != 23:
            ctx.report(REVISION, node, "'{}' to zero-initialise is a C23 form: '{ 0 }' before")
        elif isinstance(node, cst.StaticAssert) and len(node.args) == 1 and year != 23:
            ctx.report(REVISION, node, "a static assertion without a message is a C23 form")


def _header_first(ctx):
    for t in ctx.lexed.tokens:
        if t.kind != IDENT or t.text not in STANDARD_FACILITIES:
            continue
        header, replacement, year = STANDARD_FACILITIES[t.text]
        if _rank(ctx.min_year) < _rank(year):
            continue
        if t.directive >= 0:
            d = ctx.lexed.directive_of(t)
            if d.name == "define" and d.tokens and d.tokens[0] is t:
                continue
        if header in ctx.include_names() or not _available(ctx, header):
            continue
        ctx.report(HEADER_FIRST, t, f"<{header}> provides {replacement} for this, which comes "
                   f"before '{t.text}', unless there is a good reason")


def _rank(year):
    return {89: 0, 99: 1, 11: 2, 17: 3, 23: 4}[year]


_ = PUNCT
