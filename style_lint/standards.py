"""Which C and C++ standards, and which compilers, compile a token, by the
#if conditions around it: a later standard's form may sit under a
condition that selects that standard, and a GNU feature under one that
only GCC and Clang meet."""

from . import ppeval
from .lexer import IDENT, NUMBER, Token

C_VERSIONS = {89: None, 99: 199901, 11: 201112, 17: 201710, 23: 202311}
CXX_VERSIONS = {98: 199711, 11: 201103, 14: 201402, 17: 201703, 20: 202002, 23: 202302,
                26: 202603}

# What GCC and then Clang predefine beside the standard's macros, as far as
# a test of the compiler goes: versions above any real one.
GNU_COMPILERS = (
    {"__GNUC__": 99, "__GNUC_MINOR__": 99, "__GNUC_PATCHLEVEL__": 99},
    {"__GNUC__": 99, "__GNUC_MINOR__": 99, "__GNUC_PATCHLEVEL__": 99, "__clang__": 1,
     "__clang_major__": 99, "__clang_minor__": 99, "__clang_patchlevel__": 99},
)
# The macros that the compiler and the standard decide, which a test of the
# compiler leaves to them, while the file's others may be defined or not.
DECIDED = {"defined", "__STDC__", "__STDC_VERSION__", "__cplusplus"} | set(GNU_COMPILERS[1])


def _environment(language, year, gnu=True):
    # GCC and Clang define __GNUC__ and __STDC__ in both languages.
    env = {"__STDC__": 1}
    if gnu:
        env["__GNUC__"] = 4
    if language == "c":
        if C_VERSIONS.get(year) is not None:
            env["__STDC_VERSION__"] = C_VERSIONS[year]
    else:
        env["__cplusplus"] = CXX_VERSIONS[year]
    return env


def environments(ctx):
    """Every standard a file may be compiled as: its C ones, and each C++
    one from its floor on, as C++ may include a header, unless the header
    is no C++ at all."""
    out = [("c", y) for y in ctx.years if y in C_VERSIONS]
    floor = getattr(ctx, "cxx_floor", 98)
    if floor is not None:
        out += [("c++", y) for y, value in CXX_VERSIONS.items() if value >= CXX_VERSIONS[floor]]
    return out


def compiling(ctx, tok):
    """The standards that compile a token, by the #if conditions around it,
    or all of the file's, where those conditions rest on other files'
    macros and select none."""
    keys = environments(ctx)
    return [key for key in keys if compiled_in(ctx, tok, key)] or keys


def _branch(ctx, tok):
    if tok.directive >= 0:
        # A token of a directive, such as a macro's name: the branch the
        # directive sits in.
        return ctx.pp.enclosing_branch(ctx.lexed.directives[tok.directive])
    return ctx.pp.branch_of_token(tok)


def compiled_in(ctx, tok, key):
    cache = getattr(ctx, "_standard_choices", None)
    if cache is None:
        cache = ctx._standard_choices = {}
    if key not in cache:
        cache[key] = ppeval.active_branches(ctx.pp, _environment(*key))
    chosen = cache[key]
    br = _branch(ctx, tok)
    while br is not None:
        if chosen.get(br.group) != br.index:
            return False
        br = br.group.parent
    return True


def kept_from(ctx, tok, bad):
    """Whether the #if conditions around a token keep it from every standard
    in bad, such as ("c", 99) or ("c++", 98), while another compiles it. A
    token that none compiles, as other macros decide, is kept from none."""
    compiled = {key for key in environments(ctx) if compiled_in(ctx, tok, key)}
    if not compiled:
        return False
    return not (compiled & set(bad))


def requires_gnu(ctx, tok):
    """Whether only GCC and Clang compile a token: a branch around it is one
    that their predefined macros select, under some standard, and that no
    other compiler's select, under any, whether the file's other macros are
    defined or not."""
    br = _branch(ctx, tok)
    while br is not None:
        if _gnu_branch(ctx, br):
            return True
        br = br.group.parent
    return False


def _gnu_branch(ctx, br):
    cache = getattr(ctx, "_gnu_branches", None)
    if cache is None:
        cache = ctx._gnu_branches = {}
    key = (id(br.group), br.index)
    if key not in cache:
        gnu = plain = False
        for language, year in environments(ctx):
            base = _environment(language, year, gnu=False)
            for others in (False, True):
                plain = plain or _selects(br, base, others)
                gnu = gnu or any(_selects(br, {**base, **c}, others) for c in GNU_COMPILERS)
        cache[key] = gnu and not plain
    return cache[key]


def _selects(br, predefined, others):
    """Whether these predefined macros select a branch of its group, with
    the file's other macros defined, where others is true, or not."""
    macros = {name: [Token(NUMBER, str(value), 0, 0, 0, 0, 0, 0)]
              for name, value in predefined.items()}
    for b in br.group.branches:
        d = b.directive
        if d.name == "else":
            return b is br
        given = macros
        if others:
            given = dict(macros)
            for t in d.tokens:
                if t.kind == IDENT and t.text not in DECIDED and t.text not in given:
                    given[t.text] = [Token(NUMBER, "1", 0, 0, 0, 0, 0, 0)]
        kind = {"elif": "if", "elifdef": "ifdef", "elifndef": "ifndef"}.get(d.name, d.name)
        if ppeval._test(kind, d, given):
            return b is br
    return False
