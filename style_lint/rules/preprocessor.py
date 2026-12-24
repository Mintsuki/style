"""Preprocessor and headers."""

import os
import re

from .. import cst
from ..findings import register
from ..lexer import IDENT, PUNCT, STRING
from ..pp import join_tokens
from . import file_check, project_check

S = "Preprocessor and headers"

MESSAGE = register("pp.message", S,
                   "The messages of #error, #warning, and static assertions are sentences in "
                   "string literals, with a capital letter and a full stop.")

INCLUDE_ORDER = register("include.order", S,
                         "Includes come in one block of groups, each sorted by path in byte "
                         "order: standard headers, libraries', the file's own, then the "
                         "project's, with a source library's internal headers after one empty "
                         "line.")
INCLUDE_FORM = register("include.form", S,
                        "Headers are included with <>, by their paths from the include path, "
                        "but for a source library's internal headers.")
INCLUDE_PLACE = register("include.place", S,
                         "A program's headers sit in its source tree next to the .c files "
                         "they belong to, never in a separate include directory.")
SOURCE_DIR = register("include.source-dir", S,
                      "A project's sources and headers sit in its src/ directory, at any "
                      "depth, but for a library's public headers and the tests in tests/.")
SHADOW = register("include.shadow", S,
                  "No header of a project shares its path, from a directory on the include "
                  "path, with another header that the include path reaches: a standard one, "
                  "the system's, or a library's, which it would hide.")
GUARD = register("guard.form", S,
                 "Include guards are macros tested with #ifndef, never #pragma once, around "
                 "the whole header.")
GUARD_NAME = register("guard.name", S,
                      "An include guard's name follows the header's path and its scheme.")
GUARD_UNIQUE = register("guard.unique", S, "No two headers share an include guard.")
DIRECTIVE_INDENT = register("pp.indent", S,
                            "Directives nested in a branch of a conditional block that holds "
                            "only directives are indented after the #, 4 columns per level, and "
                            "comments among them sit at their level.")
BRANCH_BLANK = register("pp.blank-lines", S,
                        "A branch of a conditional block that holds only directives takes no "
                        "blank line after the directive that opens it, nor before the one that "
                        "ends it, while the #else of checks that wrap the rest of a header takes "
                        "one at each end.")
CONDITION_COMMENT = register("pp.endif-comment", S,
                             "An #else or #endif takes no comment, whatever the length of its "
                             "block.")
CONDITION_WRAP = register("pp.condition-wrap", S,
                          "A long #if condition breaks as an expression does, its hanging "
                          "operators lined up on the start of the condition.")
PARENS = register("macro.parens", S,
                  "A macro puts parentheses around each use of its parameters, and around its "
                  "whole body when that is an expression, except where C takes none or they "
                  "change nothing.")
STATEMENT = register("macro.statement", S,
                     "A macro whose body is statements wraps them in do { ... } while (0), or, "
                     "giving a value in the GNU dialects, ({ ... }).")
LOCALS = register("macro.locals", S,
                  "A statement macro evaluates each argument once, assigning it first to a "
                  "local named MACRONAME_argname, and in the GNU dialects, a macro that gives a "
                  "value and uses an argument more than once is a statement expression.")
EVALUATION = register("macro.evaluation", S,
                      "A macro evaluates an argument more than once only as a last resort, "
                      "where nothing else will do, a static inline function included.",
                      judgement=True)

# What evaluates none of its operand: offsetof() takes a type and a member.
UNEVALUATED = {"sizeof", "_Alignof", "alignof", "__alignof__", "__alignof", "typeof",
               "__typeof__", "__typeof", "typeof_unqual", "__typeof_unqual__", "offsetof",
               "__builtin_offsetof"}
# What may qualify a cast's type, around the type's name and its stars.
CAST_QUALIFIERS = {"const", "volatile", "restrict", "__restrict"}

STANDARD_HEADERS = {
    "assert.h", "complex.h", "ctype.h", "errno.h", "fenv.h", "float.h", "inttypes.h",
    "iso646.h", "limits.h", "locale.h", "math.h", "setjmp.h", "signal.h", "stdalign.h",
    "stdarg.h", "stdatomic.h", "stdbit.h", "stdbool.h", "stdckdint.h", "stddef.h", "stdint.h",
    "stdio.h", "stdlib.h", "stdnoreturn.h", "string.h", "tgmath.h", "threads.h", "time.h",
    "uchar.h", "wchar.h", "wctype.h",
}

STANDARD, LIBRARY, OWN, PROJECT, OWN_INTERNAL, INTERNAL = 0, 1, 2, 3, 4, 5
# Each group's name, as one header of it and as the group.
GROUP_NAMES = {
    STANDARD: ("a standard header", "the standard headers"),
    LIBRARY: ("a library's header", "the libraries' headers"),
    OWN: ("the file's own header", "the file's own header"),
    PROJECT: ("a project header", "the project's headers"),
    OWN_INTERNAL: ("the file's own internal header", "the file's own internal header"),
    INTERNAL: ("an internal header", "the internal headers"),
}


@file_check
def check(ctx):
    if ctx.lexed is None or not (ctx.is_c or ctx.is_asm):
        return
    _directive_indent(ctx)
    _branch_blank_lines(ctx)
    _condition_comments(ctx)
    _condition_wrap(ctx)
    _messages(ctx)
    if ctx.is_c:
        _includes(ctx)
        if ctx.is_header:
            _guard(ctx)
        _macros(ctx)


# Directive indentation.

def _branch_blank_lines(ctx):
    """A branch of directives alone, which they indent in, takes no blank
    line after the directive that opens it, nor before the one that ends
    it, as a block of code takes none after its { or before its }, while the
    #else of checks that wrap the rest of a header sets what it holds apart
    by one at each end."""
    src = ctx.source
    for g in ctx.pp.groups:
        for br in g.branches:
            if br.wraps_header:
                _wrapping_blank_lines(ctx, g, br)
                continue
            if ctx.pp.counts_no_level(br):
                continue
            first = br.directive.end_line + 1
            last = br.end_line
            if first > last:
                continue
            reported = set()
            for line, where in ((first, "after"), (last, "before")):
                if line in reported or src.line(line).strip():
                    continue
                reported.add(line)
                what = br.directive.name if where == "after" else (
                    _ender(g, br).name if _ender(g, br) is not None else "end of its block"
                )
                ctx.report(BRANCH_BLANK, (line, 0), f"no blank line {where} '#{what}': a branch "
                           "of directives alone takes none at its ends, as a block of code takes "
                           "none after its '{' or before its '}'")


def _wrapping_blank_lines(ctx, g, br):
    src = ctx.source
    first = br.directive.end_line + 1
    last = br.end_line
    if first > last:
        return
    if src.line(first).strip():
        ctx.report(BRANCH_BLANK, br.directive.hash, "one blank line after this '#else', which "
                   "holds the rest of the header past the checks that wrap it, and one before "
                   "its '#endif'")
    if last > first and src.line(last).strip():
        ctx.report(BRANCH_BLANK, g.endif.hash if g.endif is not None else (last, 0),
                   "one blank line before this '#endif', which ends the checks that wrap the "
                   "rest of the header, and one after their '#else'")


def _ender(g, br):
    """The directive that ends a branch: the next branch's, or #endif."""
    k = g.branches.index(br)
    if k + 1 < len(g.branches):
        return g.branches[k + 1].directive
    return g.endif


def _directive_indent(ctx):
    for d in ctx.lexed.directives:
        if d.hash.col != 0:
            ctx.report(DIRECTIVE_INDENT, d.hash, "a directive's '#' starts its line: directives "
                       "indent after the '#'")
            continue
        if d.name_tok is None or not d.known:
            continue
        level = ctx.pp.level_of(d)
        gap = d.name_tok.col - d.hash.end_col
        want = 0 if level == 0 else 4 * level - 1
        if d.name_tok.line != d.hash.line:
            continue
        if gap != want:
            if level == 0:
                why = ("at the top level, in a branch that holds code, or in the #else of checks "
                       "that wrap the rest of the header")
            else:
                why = f"at level {level}, in a branch that holds only directives"
            ctx.report(DIRECTIVE_INDENT, d.name_tok, f"'#{d.name}' is {why}, so it takes "
                       f"{want} spaces after its '#', not {gap}")
    _comment_indent(ctx)


def _comment_indent(ctx):
    """A comment among the directives of a branch that holds only
    directives sits at their level, where their names start, as a comment
    in a block of code sits at the code's indentation."""
    branches = getattr(ctx.pp, "line_branch", None)
    if not branches:
        return
    for c in ctx.lexed.comments:
        if c.directive >= 0 or c.line >= len(branches):
            continue
        if ctx.source.line(c.line)[:c.col].strip():
            # A trailing comment, which follows its line's code.
            continue
        br = branches[c.line]
        if br is None or ctx.pp.counts_no_level(br):
            continue
        level = ctx.pp.level_of(br.directive) + 1
        if c.col != 4 * level:
            ctx.report(DIRECTIVE_INDENT, (c.line, c.col), f"a comment among the directives of a "
                       f"branch at level {level} sits at their level: column {4 * level + 1}, "
                       f"not {c.col + 1}")


# Conditional blocks.

def _include_guard_group(ctx):
    g = getattr(ctx, "_guard_group", False)
    if g is not False:
        return g
    found = None
    if ctx.is_header and ctx.pp.top:
        first = next((x for x in ctx.pp.top), None)
        lines = ctx.pp.line_kinds
        if first is not None and not hasattr(first, "hash") and first.opener.name in (
            "ifndef", "if"
        ):
            last_code = max((n for n, k in enumerate(lines) if k in ("code", "directive")),
                            default=0)
            if first.endif is not None and first.endif.end_line >= last_code:
                before = [n for n in range(1, first.first_line)
                          if lines[n] in ("code", "directive")]
                if not before:
                    found = first
    ctx._guard_group = found
    return found


def _condition_comments(ctx):
    for d in ctx.lexed.directives:
        if d.name in ("else", "endif") and d.comments:
            ctx.report(CONDITION_COMMENT, d.comments[0], f"an #{d.name} takes no comment, "
                       "whatever the length of its block")


def _condition_wrap(ctx):
    from .wrapping import Layout, _expression, _finish
    from .spacing import _parse_condition

    for d in ctx.lexed.directives:
        if d.name not in ("if", "elif") or d.end_line == d.line or not d.tokens:
            continue
        node = _parse_condition(d.tokens, ctx)
        if node is None:
            continue
        lay = Layout(ctx, list(d.tokens))
        lay.items.add(d.tokens[0].index)
        _expression(lay, node, d.tokens[0].col, node, "the start of the condition")
        before = len(ctx.findings)
        _finish(lay)
        for f in ctx.findings[before:]:
            if f.rule == "wrap.hang":
                f.rule = CONDITION_WRAP


# Includes.

def _classify(ctx, inc):
    if not inc.angled:
        # Only a source library's internal headers are included with "",
        # and they come after every <> include.
        return INTERNAL
    if inc.path in STANDARD_HEADERS:
        return STANDARD
    found = ctx.project.find_include(ctx, inc)
    if found is None:
        return LIBRARY
    resolved, configured = found
    rel = ctx.config.rel(resolved)
    if not rel.startswith("..") and ctx.config.selects(rel):
        return PROJECT
    # A header that a directory of the configuration's flags finds is a
    # library's, whichever flag names the directory and wherever it lies,
    # even within a system directory, as /usr/include/cairo does. One that
    # only the toolchain's own directories find is the system's, such as
    # POSIX's, and goes with the standard headers.
    return LIBRARY if configured else STANDARD


def _own_header(ctx, includes):
    if not ctx.is_source:
        return None
    stem = os.path.splitext(os.path.basename(ctx.rel))[0]
    best = None
    for inc, group in includes:
        if group not in (PROJECT, INTERNAL) or inc.path is None:
            continue
        if os.path.splitext(os.path.basename(inc.path))[0] == stem:
            if best is None or inc.path.count("/") > best.path.count("/"):
                best = inc
    return best


def _cxx_only_includes(ctx):
    """The includes of headers that C++ alone reads, which a public header
    puts after its extern "C" block, each block of them in an #ifdef
    __cplusplus of its own, apart from its other includes."""
    if not ctx.public_header:
        return set()
    from .libraries import _branch_code, _cplusplus_groups

    groups = _cplusplus_groups(ctx)
    closers = [g for g in groups if [t.text for t in _branch_code(ctx, g.branches[0])] == ["}"]]
    if not closers:
        return set()
    end = closers[-1].last_line
    out = set()
    for g in groups:
        if g.first_line <= end or len(g.branches) != 1 or g.branches[0].has_code:
            continue
        children = g.branches[0].children
        if children and all(hasattr(c, "hash") and c.name in ("include", "include_next")
                            for c in children):
            out.update(c.index for c in children)
    return out


def _includes(ctx):
    incs = [i for i in ctx.pp.includes if i.directive.name == "include"]
    if not incs:
        return
    for inc in incs:
        _include_form(ctx, inc)
    cxx_only = _cxx_only_includes(ctx)
    incs = [i for i in incs if i.directive.index not in cxx_only]
    if not incs:
        return
    classified = [(inc, _classify(ctx, inc)) for inc in incs]
    own = _own_header(ctx, classified)
    classified = [
        (inc, (OWN if group == PROJECT else OWN_INTERNAL) if inc is own else group)
        for inc, group in classified
    ]
    # The blocks: includes with nothing but directives between them. The
    # internal headers' "" includes make a block of their own, after one
    # empty line.
    blocks = [[classified[0]]]
    gap_reported = False
    for prev, cur in zip(classified, classified[1:]):
        between = range(prev[0].directive.end_line + 1, cur[0].directive.line)
        kinds = [ctx.pp.line_kinds[n] for n in between]
        if prev[1] < OWN_INTERNAL <= cur[1]:
            if kinds != ["blank"]:
                ctx.report(INCLUDE_ORDER, cur[0].directive.hash, "one empty line, and nothing "
                           "else, sets the internal headers' \"\" includes apart from the <> "
                           "ones")
            blocks.append([cur])
        elif set(kinds) - {"directive"}:
            blocks.append([cur])
            if not gap_reported:
                ctx.report(INCLUDE_ORDER, cur[0].directive.hash, "includes come in one block, "
                           "with no empty lines or code between their groups, but for the one "
                           "empty line before the internal headers")
                gap_reported = True
        else:
            blocks[-1].append(cur)
    for block in blocks:
        _block_order(ctx, block)


def _block_order(ctx, block):
    for (a, ga), (b, gb) in zip(block, block[1:]):
        if a.path is None or b.path is None:
            continue
        if gb < ga:
            others = GROUP_NAMES[ga][1]
            if (gb, ga) == (OWN_INTERNAL, INTERNAL):
                others = "the other internal headers"
            ctx.report(INCLUDE_ORDER, b.directive.hash, f"{_spelling(b)} is "
                       f"{GROUP_NAMES[gb][0]}, so it comes before {others}")
            return
        if ga == gb and b.path.encode() < a.path.encode():
            ctx.report(INCLUDE_ORDER, b.directive.hash, f"'{b.path}' sorts before '{a.path}': "
                       "each group is sorted by path in byte order")
            return


def _messages(ctx):
    identifiers = {t.text for t in ctx.lexed.tokens if t.kind == IDENT}
    for d in ctx.lexed.directives:
        if d.name in ("error", "warning") and d.tokens:
            _message(ctx, d.tokens, f"#{d.name}", identifiers)
    if not ctx.is_c:
        return
    code = ctx.lexed.code
    for i, t in enumerate(code):
        if t.kind != IDENT or t.text not in ("static_assert", "_Static_assert"):
            continue
        if i + 1 >= len(code) or code[i + 1].text != "(":
            continue
        depth = 0
        last_comma = None
        j = i + 1
        while j < len(code):
            x = code[j]
            if x.text in ("(", "[", "{"):
                depth += 1
            elif x.text in (")", "]", "}"):
                depth -= 1
                if depth == 0:
                    break
            elif x.text == "," and depth == 1:
                last_comma = j
            j += 1
        if last_comma is None:
            # A C23 assertion without a message.
            continue
        message = code[last_comma + 1:j]
        if message and all(x.kind == STRING for x in message):
            _message(ctx, message, t.text, identifiers)


def _message(ctx, tokens, what, identifiers):
    from .comments import _starts_well

    if all(t.kind == STRING for t in tokens):
        text = "".join(t.text[t.text.index('"') + 1:-1] for t in tokens)
    else:
        ctx.report(MESSAGE, tokens[0], f"the message of {what} is a string literal: "
                   f"'\"{join_tokens(tokens)}\"'")
        return
    words = text.split()
    if not words:
        return
    problems = []
    if not _starts_well(words[0], identifiers):
        problems.append("start with a capital letter")
    if not text.rstrip().endswith("."):
        problems.append("end with a full stop")
    if problems:
        ctx.report(MESSAGE, tokens[0], f"the message of {what} is a sentence, so it should "
                   + " and ".join(problems))


def _spelling(inc):
    return f"<{inc.path}>" if inc.angled else f'"{inc.path}"'


def _include_form(ctx, inc):
    if inc.path is None:
        return
    cfg = ctx.config
    resolved = ctx.project.resolve_include(ctx, inc)
    internal = cfg.is_source_library and resolved is not None and _internal_header(
        cfg, resolved
    )
    if inc.angled:
        if inc.path.startswith(".") or "/../" in inc.path or "/./" in inc.path:
            ctx.report(INCLUDE_FORM, inc.tok, "a header is included by its path from a "
                       "directory on the include path, not a relative one")
        if internal:
            ctx.report(INCLUDE_FORM, inc.tok, "a source library's internal header is included "
                       "with \"\", by its path relative to the including file")
        return
    if internal:
        return
    if cfg.is_source_library and resolved is None:
        ctx.report(INCLUDE_FORM, inc.tok, f"\"{inc.path}\" reaches no header in "
                   f"{cfg.source_dir}/, while only a source library's internal headers are "
                   "included with \"\"")
        return
    ctx.report(INCLUDE_FORM, inc.tok, "headers are included with <>, by their paths from a "
               "directory on the include path")


def _internal_header(cfg, path):
    """Whether a file is one of a source library's internal headers: a
    header in its source directory that is not a public one."""
    rel = cfg.rel(path)
    return rel.endswith(".h") and cfg.in_source_dir(rel) and not cfg.is_public_header(rel)


# Include guards.

def guard_name(ctx):
    """The guard a header's scheme asks for, and the value it is defined
    to."""
    cfg = ctx.config
    rel = ctx.rel
    if ctx.standard_header:
        # Any other name could be a program's own.
        return ctx.reserved_prefix(True) + _scheme(cfg.public_include_path(rel) if (
            ctx.public_header) else _project_path(ctx), "_"), "1"
    if ctx.public_header:
        path = cfg.public_include_path(rel)
        return _scheme(path, "_"), "1"
    if cfg.is_source_library and ctx.is_header:
        path = cfg.source_relative(rel)
        guard = cfg.prefix.upper() + "_" + _scheme(path, "_")
        if guard in public_guards(cfg):
            # Not part of the file's name, so after it.
            guard += "_INTERNAL"
        return guard, "1"
    path = _project_path(ctx)
    return _scheme(path, "__"), ""


_PUBLIC_GUARDS = {}


def public_guards(cfg):
    """The guard of each of a library's public headers on disk, mapped to
    its path."""
    key = (cfg.root, cfg.include_dir)
    if key not in _PUBLIC_GUARDS:
        out = {}
        top = os.path.join(cfg.root, cfg.include_dir)
        for d, _, files in os.walk(top):
            for f in sorted(files):
                if f.endswith(".h"):
                    rel = os.path.relpath(os.path.join(d, f), cfg.root).replace(os.sep, "/")
                    out.setdefault(_scheme(cfg.public_include_path(rel), "_"), rel)
        _PUBLIC_GUARDS[key] = out
    return _PUBLIC_GUARDS[key]


def _scheme(path, sep):
    parts = path.split("/")
    parts = [re.sub(r"[^A-Za-z0-9]", "_", p).upper() for p in parts]
    return sep.join(parts)


def _project_path(ctx):
    """A header's path from the include directory it is reached through."""
    best = None
    for opt, d in ctx.project.include_dirs(ctx):
        if ctx.path.startswith(d + os.sep):
            rel = os.path.relpath(ctx.path, d).replace(os.sep, "/")
            if best is None or len(rel) < len(best):
                best = rel
    return best if best is not None else ctx.rel


def _guard(ctx):
    for d in ctx.lexed.directives:
        if d.name == "pragma" and d.tokens and d.tokens[0].text == "once":
            ctx.report(GUARD, d.hash, "include guards are macros, never '#pragma once'")
    g = _include_guard_group(ctx)
    if g is None:
        ctx.report(GUARD, (1, 0), "a header has an include guard around all of it")
        return
    opener = g.opener
    if opener.name != "ifndef":
        ctx.report(GUARD, opener.hash, "an include guard is tested with #ifndef")
        return
    if not opener.tokens:
        return
    name = opener.tokens[0].text
    define = next((x for x in g.branches[0].children if hasattr(x, "hash")), None)
    if define is None or define.name != "define" or not define.tokens or (
        define.tokens[0].text != name
    ):
        ctx.report(GUARD, opener.hash, f"an include guard's #ifndef is followed by its #define "
                   f"{name}")
        return
    if define.line != opener.end_line + 1:
        ctx.report(GUARD, define.hash, "an include guard's #define follows its #ifndef "
                   "directly")
    want, value = guard_name(ctx)
    if name != want:
        why = "after its path"
        if want.endswith("_INTERNAL") and ctx.library_internal_header:
            plain = want[:-len("_INTERNAL")]
            clash = public_guards(ctx.config).get(plain)
            if clash is not None:
                why = f"after its path, with _INTERNAL, as {plain} is {clash}'s"
        ctx.report(GUARD_NAME, opener.tokens[0], f"this header's include guard is {want}, {why}")
    body = join_tokens(define.tokens[1:])
    if body != value:
        if value:
            ctx.report(GUARD_NAME, define.tokens[0], f"a header that other projects compile "
                       f"defines its guard to 1: '#define {name} 1'")
        else:
            ctx.report(GUARD_NAME, define.tokens[0], f"a project header defines its guard to "
                       f"nothing: '#define {name}'")


@project_check
def check_guards_unique(project, contexts, options):
    seen = {}
    for ctx in contexts:
        if not ctx.is_header:
            continue
        g = _include_guard_group(ctx)
        if g is None or not g.opener.tokens:
            continue
        name = g.opener.tokens[0].text
        seen.setdefault(name, []).append((ctx, g.opener.tokens[0]))
    for name, places in seen.items():
        # An internal header that takes a public header's guard is told its
        # own, with _INTERNAL, by guard.name alone.
        places = [(c, t) for c, t in places
                  if not (c.library_internal_header and guard_name(c)[0] != name)]
        if len(places) < 2:
            continue
        for ctx, tok in places:
            others = ", ".join(c.rel for c, _ in places if c is not ctx)
            ctx.report(GUARD_UNIQUE, tok, f"the include guard {name} is also {others}'s")
    return []


# Macros.

# Bodies that parentheses change nothing around, or that C takes none
# around, such as a brace-enclosed initialiser.
PRIMARY = (cst.Name, cst.Literal, cst.StringLit, cst.Paren, cst.Call, cst.Index, cst.Member,
           cst.CompoundLit, cst.StmtExpr, cst.Generic, cst.SizeofType, cst.PostIncDec,
           cst.InitList)


def statement_expression(node):
    """The statement expression that a macro's body is, ({ ... }), or with
    __extension__ before it, which public headers that build in strict
    modes need; else None."""
    if isinstance(node, cst.Unary) and node.op.text == "__extension__":
        node = node.operand
    return node if isinstance(node, cst.StmtExpr) else None


def _macros(ctx):
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        _whole_body(ctx, m, body)
        if m.function_like:
            _parameter_uses(ctx, m, body)
        _statement_body(ctx, m, body)
        _locals(ctx, m, body)


def _whole_body(ctx, m, body):
    if body.form != "expression":
        return
    node = body.node
    if isinstance(node, PRIMARY) or isinstance(node, cst.CommaExpr):
        return
    if statement_expression(node) is not None:
        # A statement expression brings its own parentheses, which
        # __extension__ before it changes nothing about.
        return
    if isinstance(node, cst.Unary) and node.op.text in ("sizeof", "_Alignof", "alignof",
                                                        "__alignof__"):
        return
    if _guard_like(ctx, m):
        return
    ctx.report(PARENS, m.body[0], f"the body of {m.name} is an expression, so it goes in "
               "parentheses")


def _guard_like(ctx, m):
    return False


def _parameter_uses(ctx, m, body):
    params = set(m.param_names())
    if not params:
        return
    toks = m.body
    exempt = _exempt_positions(ctx, m, body)
    for i, t in enumerate(toks):
        if t.kind != IDENT or t.text not in params:
            continue
        if t.index in exempt:
            continue
        prev = toks[i - 1] if i > 0 else None
        nxt = toks[i + 1] if i + 1 < len(toks) else None
        if prev is not None and prev.is_punct("(") and nxt is not None and nxt.is_punct(")"):
            continue
        if prev is not None and (prev.is_punct("#", "##") or prev.text in (".", "->")):
            continue
        if nxt is not None and nxt.is_punct("##"):
            continue
        if (prev is not None and prev.kind == STRING) or (nxt is not None and nxt.kind == STRING):
            continue
        if nxt is not None and nxt.is_punct("("):
            # The function or macro that a use calls.
            continue
        if _operator_position(prev, nxt):
            continue
        if _statement_position(prev, nxt):
            continue
        if t.text == "__VA_ARGS__":
            if prev is not None and prev.is_punct(",", "(") and (
                nxt is None or nxt.is_punct(")", ",")
            ):
                continue
        ctx.report(PARENS, t, f"{m.name} puts parentheses around its use of '{t.text}'")


def _cast_position(toks, i):
    """Whether the token at i names a cast's type, as in (T)x, (T *)x, or
    (const T *const)x."""
    j = i - 1
    while j >= 0 and toks[j].kind == IDENT and toks[j].text in CAST_QUALIFIERS:
        j -= 1
    if j < 0 or not toks[j].is_punct("("):
        return False
    k = i + 1
    while k < len(toks) and (
        toks[k].is_punct("*") or (toks[k].kind == IDENT and toks[k].text in CAST_QUALIFIERS)
    ):
        k += 1
    if k + 1 >= len(toks) or not toks[k].is_punct(")"):
        return False
    after = toks[k + 1]
    return after.is_punct("(") or after.kind in (IDENT, "number")


def _operator_position(prev, nxt):
    """A parameter between two operands stands for an operator."""
    def operand_end(tok):
        return tok is not None and (tok.kind in (IDENT, STRING) or tok.kind == "number"
                                    or tok.is_punct(")", "]"))

    def operand_start(tok):
        return tok is not None and (tok.kind in (IDENT, STRING) or tok.kind == "number"
                                    or tok.is_punct("(", "~", "!"))

    return operand_end(prev) and operand_start(nxt)


def _statement_position(prev, nxt):
    """A parameter that stands alone as a statement."""
    starts = prev is None or prev.is_punct("{", ";", "}", ")", ":")
    ends = nxt is None or nxt.is_punct(";", "}")
    return starts and ends


def _exempt_positions(ctx, m, body):
    """Parameter uses that C takes no parentheses around: types, names and
    declarators in declarations, whole arguments, member designators, and
    the pieces of asm templates."""
    out = set()
    node = body.node
    if node is None:
        return out
    params = set(m.param_names())
    for n in node.walk():
        if isinstance(n, cst.Specs):
            for it in n.items:
                for tok in _tokens_in(ctx, it):
                    out.add(tok.index)
        elif isinstance(n, cst.Declarator) and n.name is not None:
            out.add(n.name.index)
        elif isinstance(n, cst.TypeName):
            for tok in _tokens_in(ctx, n):
                out.add(tok.index)
        elif isinstance(n, cst.Call):
            for a in n.args:
                if isinstance(a, cst.Name) and a.tok.text in params:
                    out.add(a.tok.index)
                elif isinstance(a, (cst.TypeName, cst.Raw, cst.StmtSeq)):
                    for tok in _tokens_in(ctx, a):
                        out.add(tok.index)
        elif isinstance(n, cst.AsmStmt):
            for tok in _tokens_in(ctx, n.template):
                out.add(tok.index)
        elif isinstance(n, cst.Member):
            out.add(n.name.index)
        elif isinstance(n, cst.Designator) and n.name is not None:
            out.add(n.name.index)
        elif isinstance(n, cst.Label):
            out.add(n.name.index)
        elif isinstance(n, cst.Goto) and isinstance(n.target, cst.Name):
            out.add(n.target.tok.index)
        elif isinstance(n, cst.StructSpec) and n.tag is not None:
            out.add(n.tag.index)
    if body.form in ("raw", "type", "specifiers", "declarations"):
        if body.form != "declarations":
            for t in m.body:
                out.add(t.index)
    return out


def _tokens_in(ctx, node):
    if node is None:
        return []
    first = node.first.index
    last = node.last.index
    return ctx.lexed.tokens[first : last + 1]


def _statement_body(ctx, m, body):
    if body.form != "statements":
        # __extension__ keeps -pedantic quiet about a statement expression,
        # where public headers and source libraries may use it.
        if body.form == "expression" and isinstance(body.node, cst.StmtExpr) and ctx.strict:
            ctx.report(STATEMENT, m.body[0], "a statement expression is GNU C: a strict mode's "
                       "statement macro uses do { ... } while (0)")
        return
    items = body.node.items
    if len(items) == 1 and isinstance(items[0], cst.DoWhile):
        dw = items[0]
        cond = dw.cond
        if not (isinstance(cond, cst.Literal) and cond.tok.text == "0"):
            ctx.report(STATEMENT, dw, f"{m.name} wraps its statements in do {{ ... }} while (0)")
        elif dw.semi is not None:
            ctx.report(STATEMENT, dw.semi, f"{m.name}'s do {{ ... }} while (0) takes no "
                       "semicolon, which its uses give")
        return
    if len(items) == 1 and isinstance(items[0], cst.MacroStmt) and items[0].body is None:
        return
    if len(items) == 1 and isinstance(items[0], cst.AsmStmt):
        # One asm statement, which acts as one already.
        return
    if all(_juxtaposed_macros(it) for it in items):
        # Macros side by side, each defining something.
        return
    declaration_like = (cst.FunctionDef, cst.Declaration, cst.MacroDecl, cst.StaticAssert)
    if any(isinstance(it, declaration_like) for it in items) and all(
        isinstance(it, declaration_like + (cst.AsmStmt,))
        or (isinstance(it, cst.MacroStmt) and it.body is None) for it in items
    ):
        # A macro that defines things, rather than one that does them.
        return
    ctx.report(STATEMENT, m.body[0], f"the body of {m.name} is statements, so it wraps them in "
               "do { ... } while (0)")


def _juxtaposed_macros(item):
    while isinstance(item, cst.MacroStmt):
        if item.body is None:
            return True
        item = item.body
    return False


def _statement_block(body):
    """The block of a statement macro, do { ... } while (0) or ({ ... })."""
    if body.form == "statements" and len(body.node.items) == 1 and isinstance(
        body.node.items[0], cst.DoWhile
    ):
        dw = body.node.items[0]
        return dw.body if isinstance(dw.body, cst.Block) else None
    if body.form == "expression" and statement_expression(body.node) is not None:
        return statement_expression(body.node).block
    return None


def macro_locals(ctx, m):
    """The locals a statement macro declares."""
    body = ctx.macro_body(m)
    block = _statement_block(body)
    if block is None:
        return set()
    names = set()
    for item in block.items:
        if isinstance(item, cst.Declaration):
            for d in item.declarators:
                tok = d.declarator.name
                if tok is not None:
                    names.add(tok.text)
    return names


def _local_type(ctx, param):
    """How a macro's local of a parameter's type is declared: __typeof__
    takes the parameter, which auto and __auto_type need not."""
    keyword = _local_keyword(ctx)
    return f"{keyword}({param})" if keyword == "__typeof__" else keyword


def _local_keyword(ctx):
    if ctx.min_year == 23:
        return "auto"
    if ctx.gnu:
        return "__auto_type"
    return "__typeof__"


def _value_params(ctx, m, body, block):
    """The parameters a macro uses as values, which it evaluates once."""
    exempt = _exempt_positions(ctx, m, body)
    out = []
    for name in m.params:
        uses = [t for t in m.body if t.kind == IDENT and t.text == name]
        value_uses = []
        for t in uses:
            i = m.body.index(t)
            prev = m.body[i - 1] if i > 0 else None
            nxt = m.body[i + 1] if i + 1 < len(m.body) else None
            if t.index in exempt and not (prev is not None and prev.is_punct("(") and nxt is not
                                          None and nxt.is_punct(")")):
                continue
            if prev is not None and (prev.is_punct("#", "##") or prev.text in (".", "->")):
                continue
            if nxt is not None and nxt.is_punct("##"):
                continue
            if _operator_position(prev, nxt) or _statement_position(prev, nxt):
                continue
            if _cast_position(m.body, i):
                # (T)(x) or (T)x: a type, which takes no local.
                continue
            value_uses.append(t)
        if value_uses:
            out.append(name)
    return out


def _evaluated_more_than_once(ctx, m, body):
    """The parameters that a macro's body evaluates more than once: its
    uses as values, a whole argument of a call among them, leaving out what
    sizeof and its kind do not evaluate, types, stringised and pasted uses,
    and the function that a use calls."""
    out = []
    toks = m.body
    for name in m.params:
        count = 0
        for i, t in enumerate(toks):
            if t.kind != IDENT or t.text != name:
                continue
            prev = toks[i - 1] if i > 0 else None
            nxt = toks[i + 1] if i + 1 < len(toks) else None
            if prev is not None and (prev.is_punct("#", "##") or prev.text in (".", "->")):
                continue
            if nxt is not None and nxt.is_punct("##", "("):
                continue
            if _operator_position(prev, nxt) or _statement_position(prev, nxt):
                continue
            if _cast_position(toks, i) or _unevaluated(toks, i):
                continue
            count += 1
        if count > 1:
            out.append(name)
    return out


def _constant_macro_names(project):
    """The names that the project's constant expressions use, through the
    bodies of the macros they use too: those of #if, array sizes, case
    labels, static and file-scope initialisers, static assertions, and
    widths, where no statement expression can stand."""
    cached = getattr(project, "_constant_macro_names", None)
    if cached is not None:
        return cached
    names = set()
    bodies = {}
    for ctx in project.files.values():
        if not ctx.is_c or ctx.pp is None:
            continue
        for m in ctx.pp.macros:
            bodies.setdefault(m.name, set()).update(t.text for t in m.body if t.kind == IDENT)
        names |= _constant_context_names(ctx)
    frontier = list(names)
    while frontier:
        for inner in bodies.get(frontier.pop(), ()):
            if inner not in names:
                names.add(inner)
                frontier.append(inner)
    project._constant_macro_names = names
    return names


def _constant_context_names(ctx):
    out = set()
    for d in ctx.lexed.directives:
        if d.name in ("if", "elif"):
            out.update(t.text for t in d.tokens if t.kind == IDENT)
    constant = []
    for node in ctx.nodes():
        if isinstance(node, cst.ArraySuffix):
            constant.append(node.size)
        elif isinstance(node, cst.Case):
            constant.extend((node.value, node.value2))
        elif isinstance(node, cst.StaticAssert):
            constant.extend(node.args[:1])
        elif isinstance(node, cst.Enumerator):
            constant.append(node.value)
        elif isinstance(node, cst.InitDeclarator):
            constant.append(node.width)
            decl = node.parent
            if isinstance(decl, cst.Declaration) and (
                isinstance(decl.parent, cst.TranslationUnit) or any(
                    it.first.text in ("static", "constexpr") for it in decl.specs.items
                )
            ):
                constant.append(node.init)
    for n in constant:
        out.update(t.text for t in _tokens_in(ctx, n) if t.kind == IDENT)
    return out


def _unevaluated(toks, i):
    """Whether the token at i sits inside sizeof(...) or its kind."""
    depth = 0
    for j in range(i - 1, -1, -1):
        x = toks[j]
        if x.is_punct(")"):
            depth += 1
        elif x.is_punct("("):
            if depth == 0:
                if j > 0 and toks[j - 1].text in UNEVALUATED:
                    return True
            else:
                depth -= 1
    return False


def _local_name(ctx, m, param):
    """The name of a macro's local of a parameter: after the macro, or in a
    standard header, where a program may define a macro of any name but a
    reserved one, the library's name in its reserved form."""
    if ctx.standard_header:
        return ctx.reserved_prefix(False) + param
    return f"{m.name}_{param}"


def _locals(ctx, m, body):
    if not m.function_like or not m.params:
        return
    block = _statement_block(body)
    gnu = ctx.gnu or (ctx.any_compiler and _under_gnuc(ctx, m))
    if block is None:
        if body.form != "expression":
            return
        twice = _evaluated_more_than_once(ctx, m, body)
        if not twice:
            return
        names = ", ".join(f"'{x}'" for x in twice)
        if isinstance(body.node, cst.CommaExpr):
            # A body that gives several arguments, which no statement
            # expression can stand in for.
            ctx.report(EVALUATION, m.name_tok, f"{m.name} gives several arguments and evaluates "
                       f"{names} more than once: a last resort, where nothing else will do, a "
                       "static inline function included")
        elif gnu and m.name in _constant_macro_names(ctx.project):
            # No statement expression can stand in a constant expression.
            ctx.report(EVALUATION, m.name_tok, f"{m.name} evaluates {names} more than once, and "
                       "a constant expression uses it, where no statement expression can stand: "
                       "a last resort, where nothing else will do, a static inline function "
                       "included")
        elif gnu:
            ctx.report(LOCALS, m.name_tok, f"{m.name} gives a value and evaluates {names} more "
                       f"than once, so it is a statement expression that assigns each argument "
                       f"to a local first, as '{_local_type(ctx, twice[0])} "
                       f"{_local_name(ctx, m, twice[0])} = ({twice[0]});'")
        else:
            ctx.report(EVALUATION, m.name_tok, f"{m.name} evaluates {names} more than once: a "
                       "last resort, where nothing else will do, a static inline function "
                       "included")
        return
    if ctx.any_compiler and not _under_gnuc(ctx, m):
        # A macro that must work where none of the typing forms exist, which
        # may evaluate its arguments more than once as a last resort alone.
        twice = _evaluated_more_than_once(ctx, m, body)
        if twice:
            names = ", ".join(f"'{x}'" for x in twice)
            ctx.report(EVALUATION, m.name_tok, f"{m.name} evaluates {names} more than once: a "
                       "last resort, where nothing else will do, a static inline function "
                       "included")
        return
    params = _value_params(ctx, m, body, block)
    if not params:
        return
    keyword = _local_keyword(ctx)
    declared = {}
    first_other = None
    for item in block.items:
        if isinstance(item, cst.Declaration):
            for d in item.declarators:
                tok = d.declarator.name
                if tok is None:
                    continue
                for p in params:
                    if tok.text == _local_name(ctx, m, p) and _assigns_param(ctx, d.init, p):
                        declared[p] = (item, tok)
            continue
        if first_other is None:
            first_other = item
        break
    for p in params:
        if p not in declared:
            ctx.report(LOCALS, m.name_tok, f"{m.name} assigns its argument '{p}' to a local "
                       f"before anything else, as '{_local_type(ctx, p)} "
                       f"{_local_name(ctx, m, p)} = ({p});'")
            continue
        item, tok = declared[p]
        kw = item.specs.items[0].first.text if item.specs.items else ""
        if kw != keyword:
            ctx.report(LOCALS, item.specs.items[0] if item.specs.items else item,
                       f"{m.name}'s locals are declared with '{keyword}' here, not '{kw}'")
    # After its local, a parameter is never used again.
    decl_ends = {p: declared[p][0].last.index for p in declared}
    for p, end in decl_ends.items():
        for i, t in enumerate(m.body):
            if t.kind == IDENT and t.text == p and t.index > end:
                prev = m.body[i - 1] if i > 0 else None
                nxt = m.body[i + 1] if i + 1 < len(m.body) else None
                if (prev is not None and prev.is_punct("#", "##")) or (
                    nxt is not None and nxt.is_punct("##")
                ):
                    # Stringised or pasted, which evaluates nothing.
                    continue
                ctx.report(LOCALS, t, f"after its local, {m.name} uses only {m.name}_{p}, not "
                           f"'{p}' itself")
                break


def _assigns_param(ctx, init, p):
    if init is None:
        return False
    node = init
    while isinstance(node, cst.Paren):
        node = node.expr
    return isinstance(node, cst.Name) and node.tok.text == p


def _under_gnuc(ctx, m):
    """Whether a macro is defined where __GNUC__ is."""
    br = ctx.pp.enclosing_branch(m.directive)
    while br is not None:
        text = join_tokens(br.directive.tokens)
        if br.index == 0 and br.directive.name in ("if", "ifdef", "elif") and "__GNUC__" in text:
            if not text.startswith("!"):
                return True
        br = br.group.parent
    return False


_ = PUNCT


@file_check
def check_source_dir(ctx):
    """A project's sources and headers sit in a src/ directory, at any depth:
    a source library's in the source directory that its configuration
    names, and the rest in any directory named src, as a kernel's own
    kernel/src/ is. A library's public headers and the tests are elsewhere."""
    cfg = ctx.config
    if not (ctx.is_c or ctx.is_asm) or ctx.public_header or not cfg.selects(ctx.rel):
        return
    parts = ctx.rel.split("/")
    if parts[0] == "tests":
        return
    if cfg.is_source_library:
        if cfg.in_source_dir(ctx.rel):
            return
        where = cfg.source_dir + "/"
    elif "src" in parts[:-1]:
        return
    else:
        where = "src/"
    ctx.report(SOURCE_DIR, (1, 0), f"this file sits in {where}, where a project keeps its "
               "sources and headers, but for a library's public headers and its tests")


@file_check
def check_shadow(ctx):
    """No header of a project, but a library's public one, shares its path
    from a directory of the configuration's flags with a header that another
    directory of the include path holds: the standard's, the system's, or a
    library's, which the include path would let one hide."""
    if not ctx.is_header or ctx.public_header or not ctx.config.selects(ctx.rel):
        return
    project = ctx.project
    full = os.path.normpath(ctx.path)
    dirs = project.include_dirs(ctx)
    for opt, d in project.configured_include_dirs(ctx):
        if opt == "-iquote" or not full.startswith(d + os.sep):
            continue
        path = os.path.relpath(full, d).replace(os.sep, "/")
        other = None
        if path in STANDARD_HEADERS:
            other = "the standard"
        else:
            for _, d2 in dirs:
                candidate = os.path.normpath(os.path.join(d2, path))
                if candidate != full and os.path.exists(candidate):
                    other = candidate
                    break
        if other is not None:
            what = "a standard header" if other == "the standard" else f"{other}"
            ctx.report(SHADOW, (1, 0), f"<{path}> names both this header and {what}, which "
                       "the include path would let one hide from every file that includes it: "
                       "this header takes another name")
            return


@project_check
def check_header_places(project, contexts, options):
    """A program's headers, all of them internal, sit next to their .c files,
    never in a separate include directory."""
    cfg = project.config
    if cfg.kind != "project":
        return []
    sources = {}
    for full in cfg.files():
        rel = cfg.rel(full)
        stem, ext = os.path.splitext(rel)
        if ext == ".c":
            sources.setdefault(os.path.basename(stem), []).append(os.path.dirname(rel))
    for ctx in contexts:
        if not ctx.is_header:
            continue
        directory = os.path.dirname(ctx.rel)
        parts = directory.split("/") if directory else []
        if "include" in parts:
            ctx.report(INCLUDE_PLACE, (1, 0), "a program's headers sit in its source tree, next "
                       "to the .c files they belong to, never in a separate include directory")
            continue
        stem = os.path.splitext(os.path.basename(ctx.rel))[0]
        dirs = sources.get(stem, [])
        if dirs and directory not in dirs:
            ctx.report(INCLUDE_PLACE, (1, 0), f"this header sits next to its .c file, in "
                       f"{dirs[0] or '.'}/")
    return []
