"""Public headers and libraries."""

import os
import re

from .. import cst
from ..findings import register
from ..keywords import KEYWORDS
from ..lexer import IDENT, PUNCT, STRING
from ..pp import join_tokens
from ..standards import requires_gnu
from . import file_check

S = "Public headers and libraries"

LAYOUT = register("lib.layout", S,
                  "A source library keeps its public headers in include/<prefix>/, and its "
                  "internal headers with its sources, with no 'internal' in their names.")
C99_CHECK = register("lib.c99-check", S,
                     "A public header that needs C99, and every header of a source library, "
                     "stops C89 builds with an #error that leaves C++ alone.")
CXX_ERROR = register("lib.cxx-error", S,
                     "Every .c file of a source library stops C++ builds with an #error under "
                     "#ifdef __cplusplus.")
EXTERN_C = register("lib.extern-c", S,
                    "In a public header that C++ builds, what takes a language linkage, the "
                    "declarations of functions and variables with external linkage, sits in "
                    "an extern \"C\" block under #ifdef __cplusplus, but where only C builds "
                    "it, and includes stay out of the block.")
CXX_FORMS = register("lib.cxx-forms", S,
                     "Public headers avoid what C++ lacks: restrict, _Static_assert, _Alignas, "
                     "_Noreturn, noreturn, compound literals.")
CXX_MEMBER_NAME = register("lib.cxx-member-name", S,
                           "No member of a public header's structure or union is named after a "
                           "typedef that the structure uses, which C++ rejects.")
KEYWORD = register("lib.keyword", S,
                   "A public header names nothing after a keyword of C or C++, of any standard "
                   "or GNU dialect, nor the rest of a source library after one of C: it takes "
                   "another name, or the keyword's with a trailing underscore, under #ifdef "
                   "__cplusplus for a keyword of one language alone.")
GNU = register("lib.gnu", S,
               "Public headers and source libraries use GNU features only through prefixed "
               "macros defined under a condition that only GCC and Clang meet, such as "
               "#if defined(__GNUC__).")
PACK = register("lib.pack", S,
                "Exact layouts in public headers and source libraries come from "
                "#pragma pack(push, 1) and #pragma pack(pop), not packed.")
STD_SWITCH = register("lib.std-switch", S,
                     "Public headers and source libraries switch on the C or C++ standard only "
                     "where they cannot do without it, beyond the #errors that stop builds "
                     "below their minimum.", judgement=True)
ATTRIBUTE_NAMES = register("lib.attribute-names", S,
                           "Attribute names, format archetypes, and C23 vendor prefixes take "
                           "double underscores in public headers and source libraries.")

def _minimum_condition(year):
    from ..standards import C_VERSIONS

    return ("!defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < "
            f"{C_VERSIONS[year]}L)")


def _standard_name(year):
    return "C89" if year == 89 else f"C{year:02d}"

GNU_TOKENS = {
    "__attribute__", "__attribute", "__asm__", "__asm", "asm", "__typeof__", "__typeof",
    "__auto_type", "__extension__", "__restrict", "__restrict__", "__inline", "__inline__",
    "__volatile__", "__alignof__", "__alignof", "__label__", "__int128", "__real__", "__imag__",
    "__thread", "__FUNCTION__", "__PRETTY_FUNCTION__",
}
FORMAT_ARCHETYPES = {"printf", "scanf", "strftime", "strfmon", "gnu_printf", "gnu_scanf",
                     "ms_printf", "ms_scanf"}


@file_check
def check(ctx):
    cfg = ctx.config
    if not cfg.is_library or not ctx.is_c:
        return
    if cfg.is_source_library:
        _layout(ctx)
    if ctx.is_header and (ctx.public_header or cfg.is_source_library):
        _c99_check(ctx)
    if ctx.library_source:
        _cxx_error(ctx)
    if ctx.public_header:
        if ctx.cplusplus:
            _extern_c(ctx)
            _cxx_forms(ctx)
            _cxx_member_names(ctx)
        _keywords(ctx, not ctx.cplusplus)
    elif cfg.is_source_library:
        _keywords(ctx, True)
    if ctx.any_compiler:
        # GCC and Clang alone need neither the macros nor the pragmas.
        _gnu(ctx)
        _pack(ctx)
    if ctx.public_header or cfg.is_source_library:
        _attribute_names(ctx)
        _std_switches(ctx)


def _layout(ctx):
    cfg = ctx.config
    rel = ctx.rel
    if not ctx.is_header:
        return
    if ctx.public_header:
        prefix = cfg.include_dir.rstrip("/") + "/" + cfg.prefix + "/"
        if not rel.startswith(prefix):
            ctx.report(LAYOUT, (1, 0), f"a public header goes in {prefix}")
        return
    if not cfg.in_source_dir(rel):
        ctx.report(LAYOUT, (1, 0), f"an internal header goes in {cfg.source_dir}/, with the "
                   "sources")
    stem, ext = os.path.splitext(os.path.basename(rel))
    words = stem.split("_")
    if "internal" in words:
        rest = "_".join(w for w in words if w != "internal")
        hint = f"'{rest}{ext}'" if rest else "name it after what it holds"
        ctx.report(LAYOUT, (1, 0), f"an internal header's name needs no 'internal', as only "
                   f"paths relative to the including file reach it: {hint}")


def _header_path(ctx):
    if ctx.public_header:
        return ctx.config.public_include_path(ctx.rel)
    return ctx.config.source_relative(ctx.rel)


def _guard_body_first(ctx):
    """The first directive or group inside the include guard."""
    from .preprocessor import _include_guard_group

    g = _include_guard_group(ctx)
    if g is None:
        return None, None
    children = g.branches[0].children
    if len(children) < 2:
        return g, None
    return g, children[1]


def _c99_check(ctx):
    check_group = ctx.c99_check
    needs = ctx.config.is_source_library or check_group is not None
    # A header whose minimum the configuration gives tests the standard as it
    # must, which build.minimum checks.
    if not needs or ctx.configured_minimum is not None:
        return
    path = _header_path(ctx)
    # A source library names its own minimum, and a compiled library's public
    # header the one that its check asks for.
    year = ctx.min_year if ctx.config.is_source_library else ctx.c_floor
    name = _standard_name(year)
    if check_group is None:
        ctx.report(C99_CHECK, (1, 0), f"this header stops builds below {name}: '#if " +
                   _minimum_condition(year) + f"' with '#   error \"{path} needs {name} or "
                   "later.\"'")
        return
    if ctx.c_floor != year:
        ctx.report(C99_CHECK, check_group.opener.hash, f"the check stops builds below {name}, "
                   f"the library's minimum: '#if {_minimum_condition(year)}'")
    errors = [x for x in check_group.branches[0].children if hasattr(x, "hash")]
    error = next((x for x in errors if x.name == "error"), None)
    if error is None:
        ctx.report(C99_CHECK, check_group.opener.hash, f"the {name} check holds an #error")
        return
    want = f'"{path} needs {name} or later."'
    got = join_tokens(error.tokens)
    # The message names what needs the standard, the header or its library,
    # as a sentence, ending with a full stop.
    if not re.fullmatch(r'"[^"]+ needs ' + name + r' or later\.?"', got):
        ctx.report(C99_CHECK, error.hash, f"the {name} check's #error reads {want}, or names "
                   "the library, as a sentence")
    g, first = _guard_body_first(ctx)
    if g is not None and first is not check_group:
        ctx.report(C99_CHECK, check_group.opener.hash, f"the {name} check comes first inside "
                   "the include guard")


def _cxx_error(ctx):
    for g in ctx.pp.groups:
        text = join_tokens(g.opener.tokens)
        if (g.opener.name == "ifdef" and text == "__cplusplus") or (
            g.opener.name == "if" and text == "defined(__cplusplus)"
        ):
            errors = [x for x in g.branches[0].children if hasattr(x, "hash")
                      and x.name == "error"]
            has_code = any(ctx.pp.branch_of_token(t) is g.branches[0] for t in ctx.lexed.code)
            if errors and not has_code:
                # Any message will do, in a block of its own or at the head
                # of a chain.
                return
    ctx.report(CXX_ERROR, (1, 0), "every .c file of a source library stops C++ builds: "
               "'#ifdef __cplusplus' with '#   error \"This file is C, not C++.\"'")


def _cplusplus_groups(ctx):
    out = []
    for g in ctx.pp.groups:
        text = join_tokens(g.opener.tokens)
        if (g.opener.name == "ifdef" and text == "__cplusplus") or (
            g.opener.name == "if" and text == "defined(__cplusplus)"
        ):
            out.append(g)
    return out


def _branch_code(ctx, br):
    return [t for t in ctx.lexed.code if ctx.pp.branch_of_token(t) is br]


def _linkage_declarations(ctx):
    """The first tokens of the file-scope declarations that take a language
    linkage: those of functions and variables with external linkage, but
    not of types, typedefs of function types among them, nor of what is
    static."""
    from .naming import _is_function, _storage

    if ctx.tu is None:
        return []
    out = []
    for item in ctx.tu.items:
        if isinstance(item, cst.FunctionDef):
            if not _storage(ctx, item.specs) & {"static"}:
                out.append(item.first)
        elif isinstance(item, cst.Declaration):
            storage = _storage(ctx, item.specs)
            if storage & {"static", "typedef", "constexpr"}:
                continue
            if any(_is_function(d.declarator) for d in item.declarators) or (
                item.declarators and (storage & {"extern"} or not storage)
            ):
                out.append(item.first)
    return out


def _extern_c(ctx):
    groups = _cplusplus_groups(ctx)
    opens = [g for g in groups if [t.text for t in _branch_code(ctx, g.branches[0])]
             == ["extern", '"C"', "{"]]
    closes = [g for g in groups if [t.text for t in _branch_code(ctx, g.branches[0])] == ["}"]]
    for g in opens + closes:
        if len(g.branches) > 1 or g.branches[0].children:
            ctx.report(EXTERN_C, g.opener.hash, "the '#ifdef __cplusplus' that opens or closes "
                       "an extern \"C\" block holds its 'extern \"C\" {' or its '}' alone")
    blocks = []
    for opener in sorted(opens, key=lambda g: g.first_line):
        closer = next((g for g in sorted(closes, key=lambda g: g.first_line)
                       if g.first_line > opener.last_line), None)
        if closer is None or closer.parent is not opener.parent:
            ctx.report(EXTERN_C, opener.opener.hash, "an extern \"C\" block closes in the "
                       "branch that it opens in")
            continue
        blocks.append((opener.last_line, closer.first_line))
    for tok in _linkage_declarations(ctx):
        if any(start < tok.line < end for start, end in blocks) or _not_cplusplus(ctx, tok):
            continue
        ctx.report(EXTERN_C, tok, "a declaration that takes a language linkage, of a function "
                   "or of a variable with external linkage, sits in an 'extern \"C\" {' block "
                   "under '#ifdef __cplusplus' in a public header that C++ builds")
    for inc in ctx.pp.includes:
        if any(start < inc.directive.line < end for start, end in blocks):
            ctx.report(EXTERN_C, inc.directive.hash, "includes stay out of the extern \"C\" "
                       "block")


def _not_cplusplus(ctx, tok):
    """Whether a token sits where __cplusplus is not defined: under
    #ifndef __cplusplus, or an #if or #elif of !defined(__cplusplus) alone or
    with && conditions, or the #else of #ifdef __cplusplus or of #if
    defined(__cplusplus)."""
    br = ctx.pp.branch_of_token(tok)
    while br is not None:
        text = join_tokens(br.directive.tokens)
        name = br.directive.name
        c_only = text == "!defined(__cplusplus)" or (
            text.startswith("!defined(__cplusplus) && ") and "||" not in text
        )
        if br.index == 0 and name == "ifndef" and text == "__cplusplus":
            return True
        if name in ("if", "elif") and c_only:
            return True
        if name == "else" and len(br.group.branches) == 2:
            opener = br.group.opener
            condition = join_tokens(opener.tokens)
            if (opener.name == "ifdef" and condition == "__cplusplus") or (
                opener.name == "if" and condition == "defined(__cplusplus)"
            ):
                return True
        br = br.group.parent
    return False


def _cxx_forms(ctx):
    from ..standards import CXX_VERSIONS, kept_from

    for t in ctx.lexed.code:
        if t.kind != IDENT:
            continue
        if t.text in ("_Static_assert", "static_assert"):
            ctx.report(CXX_FORMS, t, "a public header asserts statically by the "
                       "negative-array trick, the one form that every standard of C and C++ "
                       "accepts")
            continue
        if t.text in ("restrict", "_Alignas", "_Noreturn", "noreturn", "alignas"):
            if _not_cplusplus(ctx, t):
                continue
            # C++11 has alignas; no C++ has the others.
            lacking = [("c++", 98)] if t.text == "alignas" else [
                ("c++", y) for y in CXX_VERSIONS
            ]
            if kept_from(ctx, t, lacking):
                continue
            ctx.report(CXX_FORMS, t, f"a public header is valid C++ too, which lacks "
                       f"'{t.text}': spell it through a macro")
    for node in ctx.nodes(cst.CompoundLit):
        ctx.report(CXX_FORMS, node, "a public header is valid C++ too, which lacks compound "
                   "literals")


# C's own type names, which no member can redefine the meaning of.
BUILTIN_TYPES = {
    "void", "char", "short", "int", "long", "float", "double", "signed", "unsigned", "_Bool",
    "bool", "_Complex", "_Imaginary", "__int128", "_BitInt", "_Float16", "_Float32",
    "_Float64", "_Float128", "_Decimal32", "_Decimal64", "_Decimal128", "__builtin_va_list",
}


def _cxx_member_names(ctx):
    """In C++, a member changes what a name means inside its structure, so
    one named after a typedef that the structure uses is rejected: before
    it (by GCC, as changing the name's meaning) or after it (by every
    compiler, the name then being the member's). A use in a function
    pointer member's parameters before the member is the one that passes."""
    from .naming import _declarator_name

    for spec in ctx.nodes(cst.StructSpec):
        if spec.lb is None:
            continue
        members = []
        _direct_members(spec, members, _declarator_name)
        if not members:
            continue
        uses = []
        for item in spec.walk():
            if not isinstance(item, cst.SpecItem) or item.category != "type":
                continue
            tok = item.first
            if tok.kind != IDENT or tok.text in BUILTIN_TYPES:
                continue
            in_params = False
            for a in item.ancestors():
                if a is spec:
                    break
                if isinstance(a, cst.Param):
                    in_params = True
                    break
            uses.append((tok.text, tok.index, in_params))
        for name in members:
            if any(n == name.text and (not in_params or index > name.index)
                   for n, index, in_params in uses):
                ctx.report(CXX_MEMBER_NAME, name, f"'{name.text}' names a typedef that this "
                           f"structure uses, which C++ rejects in a member's name, as the "
                           f"member changes what '{name.text}' means inside the structure")


def _direct_members(spec, out, declarator_name):
    """A structure's members, with those of its anonymous structures and
    unions, which C++ makes its own too."""
    for decl in spec.members or []:
        if not isinstance(decl, cst.Declaration):
            continue
        named = [d for d in decl.declarators if d is not None]
        for d in named:
            tok = declarator_name(d.declarator) if d.declarator is not None else None
            if tok is not None:
                out.append(tok)
        if not named and decl.specs is not None:
            for item in decl.specs.items:
                if isinstance(item.node, cst.StructSpec) and item.node.lb is not None:
                    _direct_members(item.node, out, declarator_name)


def _keywords(ctx, c_only):
    """A name taken from a keyword: one of both languages takes another
    name, or the trailing underscore in both, and one of a language alone
    does so where that language compiles it, its side of an #ifdef
    __cplusplus that keeps the name for the other. In a source library's
    own files, and in a public header that is no C++, which C alone
    compiles, C's keywords alone count."""
    from ..standards import C_VERSIONS, CXX_VERSIONS, kept_from
    from .naming import declared_names

    names = [tok for tok, _, _ in declared_names(ctx)]
    for m in ctx.pp.macros:
        names.append(m.name_tok)
        names.extend(m.param_toks)
    names.extend(ctx.keyword_names)
    seen = set()
    standard = ctx.standard_names()
    for tok in names:
        if tok is None or tok.index in seen or str(tok.text) in standard:
            continue
        # A name spelled like a keyword equals no keyword: its spelling does.
        x = str(tok.text)
        if x not in KEYWORDS:
            continue
        seen.add(tok.index)
        c, cxx = KEYWORDS[x]
        if c_only:
            if c is not None:
                ctx.report(KEYWORD, tok, f"'{x}' is a keyword of {_where('C', c)}: give it "
                           f"another name, or '{x}_'")
        elif c is not None and cxx is not None:
            ctx.report(KEYWORD, tok, f"'{x}' is a keyword of both {_where('C', c)} and "
                       f"{_where('C++', cxx)}: give it another name, or '{x}_' in both")
        elif cxx is not None:
            if not kept_from(ctx, tok, [("c++", y) for y in CXX_VERSIONS]):
                ctx.report(KEYWORD, tok, f"'{x}' is a keyword of C++ alone{_note(cxx)}: give "
                           f"it another name, or '{x}_' under '#ifdef __cplusplus', with "
                           f"'{x}' for C under '#else'")
        elif not kept_from(ctx, tok, [("c", y) for y in C_VERSIONS]):
            ctx.report(KEYWORD, tok, f"'{x}' is a keyword of C alone{_note(c)}: give it "
                       f"another name, or '{x}' under '#ifdef __cplusplus', with '{x}_' for C "
                       f"under '#else'")


def _where(language, note):
    return f"{language} ({note})" if note else language


def _note(note):
    return f" ({note})" if note else ""


def _gnu(ctx):
    for t in ctx.lexed.tokens:
        if t.kind != IDENT:
            continue
        gnu = t.text in GNU_TOKENS or t.text.startswith("__builtin_")
        if t.text == "typeof" and ctx.min_year != 23:
            gnu = True
        if not gnu:
            continue
        d = ctx.lexed.directive_of(t)
        if d is not None and d.name in ("if", "elif", "ifdef", "ifndef"):
            continue
        if requires_gnu(ctx, t):
            continue
        ctx.report(GNU, t, f"'{t.text}' is a GNU feature, used only through a prefixed macro "
                   "defined under a condition that only GCC and Clang meet, such as "
                   "'#if defined(__GNUC__)'")
    for d in ctx.lexed.directives:
        if d.name == "include_next" or (d.name == "pragma" and d.tokens and d.tokens[0].text in (
            "GCC", "clang"
        )):
            if not requires_gnu(ctx, d.hash):
                ctx.report(GNU, d.hash, f"'#{d.name}' here is a GNU feature, used only under a "
                           "condition that only GCC and Clang meet, such as "
                           "'#if defined(__GNUC__)'")


def _attribute_spans(ctx):
    """Every attribute in the file, as its tokens."""
    toks = ctx.lexed.tokens
    out = []
    i = 0
    while i < len(toks):
        t = toks[i]
        if t.kind == IDENT and t.text in ("__attribute__", "__attribute"):
            j = i + 1
            depth = 0
            while j < len(toks):
                if toks[j].is_punct("("):
                    depth += 1
                elif toks[j].is_punct(")"):
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            out.append(("gnu", toks[i : j + 1]))
            i = j + 1
            continue
        if t.is_punct("[") and i + 1 < len(toks) and toks[i + 1].is_punct("[") and (
            t.end == toks[i + 1].start
        ):
            j = i + 2
            depth = 2
            while j < len(toks) and depth > 0:
                if toks[j].is_punct("["):
                    depth += 1
                elif toks[j].is_punct("]"):
                    depth -= 1
                j += 1
            span = toks[i:j]
            if len(span) > 4:
                out.append(("std", span))
            i = j
            continue
        i += 1
    return out


def _attribute_items(kind, span):
    """The names in an attribute's list, with the arguments of each."""
    inner = span[3:-2] if kind == "gnu" else span[2:-2]
    items = []
    depth = 0
    current = []
    for t in inner:
        if t.is_punct("(", "["):
            depth += 1
        elif t.is_punct(")", "]"):
            depth -= 1
        if t.is_punct(",") and depth == 0:
            items.append(current)
            current = []
            continue
        current.append(t)
    if current:
        items.append(current)
    return items


def _pack(ctx):
    for kind, span in _attribute_spans(ctx):
        for item in _attribute_items(kind, span):
            names = [t.text for t in item if t.kind == IDENT]
            if names and names[-1 if kind == "std" and len(names) > 1 else 0].strip("_") == "packed":
                ctx.report(PACK, span[0], "an exact layout comes from '#pragma pack(push, 1)' and "
                           "'#pragma pack(pop)' here, not packed")
    for d in ctx.lexed.directives:
        if d.name == "pragma" and d.tokens and d.tokens[0].text == "pack":
            text = join_tokens(d.tokens[1:])
            if text not in ("(push, 1)", "(pop)"):
                ctx.report(PACK, d.hash, "an exact layout uses '#pragma pack(push, 1)' and "
                           "'#pragma pack(pop)'")


def _underscored(name):
    return len(name) > 4 and name.startswith("__") and name.endswith("__")


def _attribute_names(ctx):
    for kind, span in _attribute_spans(ctx):
        for item in _attribute_items(kind, span):
            idents = [t for t in item if t.kind == IDENT]
            if not idents:
                continue
            if kind == "std":
                colons = [k for k, t in enumerate(item) if t.is_punct(":")]
                if colons and colons[0] == 1:
                    vendor = item[0]
                    if vendor.kind == IDENT and not _underscored(vendor.text):
                        ctx.report(ATTRIBUTE_NAMES, vendor, f"the vendor prefix is "
                                   f"'__{vendor.text}__' here")
                    name = item[3] if len(item) > 3 else None
                else:
                    name = item[0]
            else:
                name = item[0]
            if name is None or name.kind != IDENT:
                continue
            if not _underscored(name.text):
                ctx.report(ATTRIBUTE_NAMES, name, f"the attribute name is '__{name.text}__' "
                           "here, so that no macro of the users can clash with it")
            if name.text.strip("_") == "format":
                args = [t for t in item if t.kind == IDENT]
                if len(args) >= 2 and args[1].text in FORMAT_ARCHETYPES:
                    ctx.report(ATTRIBUTE_NAMES, args[1], f"the format archetype is "
                               f"'__{args[1].text}__' here")


_ = (PUNCT, STRING)


def _std_switches(ctx):
    """Conditions on the C or C++ standard, but for the #errors that stop
    builds below a minimum."""
    for d in ctx.lexed.directives:
        if d.name not in ("if", "elif", "ifdef", "ifndef", "elifdef", "elifndef"):
            continue
        tokens = list(d.tokens)
        on_c = any(x.kind == IDENT and x.text == "__STDC_VERSION__" for x in tokens)
        on_cxx = any(
            x.kind == IDENT and x.text == "__cplusplus" and _compared(tokens, i)
            for i, x in enumerate(tokens)
        )
        if not (on_c or on_cxx) or _minimum_error(ctx, d):
            continue
        which = "C" if on_c else "C++"
        ctx.report(STD_SWITCH, d.hash, f"a switch on the {which} standard: public headers and "
                   "source libraries write the forms that all their standards accept, unless "
                   "they cannot do without it")


def _compared(tokens, i):
    near = tokens[max(i - 1, 0):i] + tokens[i + 1:i + 2]
    return any(x.kind == PUNCT and x.text in ("<", ">", "<=", ">=", "==", "!=") for x in near)


def _minimum_error(ctx, d):
    """Whether a directive opens a branch that only stops the builds below a
    minimum: a test that the standard is older than one, holding an #error
    and nothing else."""
    text = join_tokens(d.tokens)
    if not re.search(r"(__STDC_VERSION__|__cplusplus) < \d+L", text):
        return False
    for g in ctx.pp.groups:
        for br in g.branches:
            if br.directive is d:
                children = [c for c in br.children if hasattr(c, "hash")]
                return bool(children) and all(c.name == "error" for c in children) and len(
                    children) == len(br.children)
    return False
