"""Naming."""

import os
import re

from .. import cst
from ..context import function_name
from ..findings import register
from ..lexer import IDENT
from . import file_check, project_check

S = "Naming"

CASE = register("name.case", S,
                "Non-macro identifiers are lowercase snake case, macros uppercase snake case.")
MACRO_PARAM = register("name.macro-param", S,
                       "A macro's parameters, which are not macros, are lowercase snake case, or "
                       "a single capital letter.")
MACRO_LOCAL = register("name.macro-local", S,
                       "A macro's locals are named after it, as MACRONAME_name.")
FILE_NAME = register("name.file", S,
                     "File names are lowercase snake case, but for a file named after its "
                     "project.")
PREFIX = register("name.prefix", S,
                  "A library's public identifiers start with its name, as does every function "
                  "and variable with external linkage in a source library.")
FILE_PREFIX = register("name.file-prefix", S,
                       "In a program, what a file shares with other files starts with the "
                       "file's name: a header's identifiers and macros, and a source file's "
                       "functions and variables with external linkage.")
SHADOW = register("name.shadow", S,
                  "No variable or parameter takes the name of another, or of a function or a "
                  "typedef, visible in an enclosing scope, globals and what headers declare "
                  "included.")

LOWER_RE = re.compile(r"^_*[a-z][a-z0-9]*(?:_[a-z0-9]+)*_*$")
UPPER_RE = re.compile(r"^_*[A-Z][A-Z0-9]*(?:_+[A-Z0-9]+)*_*$")


def is_lower_snake(name):
    return bool(LOWER_RE.match(name))


def is_upper_snake(name):
    return bool(UPPER_RE.match(name))


def declared_names(ctx, macros=True):
    """The names that a file's code declares, as (token, kind, scope node),
    with those that its macros' bodies declare."""
    out = []
    roots = list(ctx.roots())
    if macros and ctx.pp is not None:
        for m in ctx.pp.macros:
            body = ctx.macro_body(m)
            if body.node is not None:
                roots.append(body.node)
    for root in roots:
        for node in root.walk():
            if isinstance(node, cst.FunctionDef):
                tok = _declarator_name(node.declarator)
                if tok is not None:
                    out.append((tok, "function", node))
                fs = _func_suffix(node.declarator)
                if fs is not None:
                    for p in fs.params:
                        if isinstance(p, cst.Param):
                            t = _declarator_name(p.declarator)
                            if t is not None:
                                out.append((t, "parameter", node))
            elif isinstance(node, cst.Declaration):
                typedef = any(it.category == "storage" and it.first.text == "typedef"
                              for it in node.specs.items)
                member = isinstance(node.parent, cst.StructSpec)
                for d in node.declarators:
                    t = _declarator_name(d.declarator)
                    if t is None:
                        continue
                    fs = _func_suffix(d.declarator)
                    if fs is not None:
                        for p in fs.params:
                            if isinstance(p, cst.Param):
                                pt = _declarator_name(p.declarator)
                                if pt is not None:
                                    out.append((pt, "parameter", node))
                    if typedef:
                        kind = "typedef"
                    elif member:
                        kind = "member"
                    elif _func_suffix(d.declarator) is not None and _is_function(d.declarator):
                        kind = "function"
                    else:
                        kind = "variable"
                    out.append((t, kind, node))
            elif isinstance(node, cst.StructSpec) and node.tag is not None and node.lb is not None:
                out.append((node.tag, "tag", node))
            elif isinstance(node, cst.EnumSpec) and node.tag is not None and node.lb is not None:
                out.append((node.tag, "tag", node))
                for e in node.enumerators:
                    out.append((e.name, "enumerator", node))
            elif isinstance(node, cst.Label):
                out.append((node.name, "label", node))
    return out


def _declarator_name(d):
    while d is not None:
        if d.name is not None:
            return d.name
        d = d.inner
    return None


def _func_suffix(d):
    """The parameter list of a function declarator. A name followed by two
    lists is a macro that gives the name, as in NAME(x)(params), since no
    function returns a function: the last list is the parameters."""
    while d is not None:
        lists = [s for s in d.suffixes if isinstance(s, cst.FuncSuffix)]
        if lists:
            return lists[-1] if d.name is not None and len(lists) > 1 else lists[0]
        d = d.inner
    return None


def _is_function(d):
    """Whether a declarator declares a function, not a pointer to one."""
    while d is not None:
        if d.name is not None:
            return bool(d.suffixes) and isinstance(d.suffixes[0], cst.FuncSuffix)
        if d.pointers and d.inner is not None:
            return False
        d = d.inner
    return False


@file_check
def check_case(ctx):
    if not ctx.is_c:
        return
    macro_lines = {}
    for m in ctx.pp.macros:
        for line in range(m.directive.line, m.directive.end_line + 1):
            macro_lines[line] = m
    seen = set()
    for tok, kind, node in declared_names(ctx):
        if tok.index in seen:
            continue
        seen.add(tok.index)
        name = tok.text
        if kind == "enumerator":
            # Enums are banned whole; their constants follow macro naming.
            continue
        macro = macro_lines.get(tok.line) if tok.directive >= 0 else None
        if macro is not None:
            if name in macro.param_names():
                # A name the macro's user gives.
                continue
            if name in _statement_locals(ctx, macro) or (
                kind in ("variable", "label") and _in_function(node)
                and not _in_defined_function(node)
            ):
                # A local of the macro, at the top of its body or nested in
                # it, such as a loop's counter, but for those of a function
                # that the macro defines, which are the function's.
                _check_macro_local(ctx, tok, kind, macro)
                continue
        if name in ctx.pp.macros_by_name or name in ctx.symbols.function_macros or (
            name in ctx.symbols.object_macros
        ):
            # A name a macro gives, such as a function named by an
            # invocation.
            continue
        if not is_lower_snake(name):
            ctx.report(CASE, tok, f"'{name}' is a {kind}, so its name is lowercase snake case")
    for m in ctx.pp.macros:
        if not is_upper_snake(m.name) and not _stands_in(m.name) and (
            m.name not in ctx.standard_names()
        ):
            ctx.report(CASE, m.name_tok, f"'{m.name}' is a macro, so its name is uppercase "
                       "snake case")
        for t in m.param_toks:
            if not is_lower_snake(t.text) and not (len(t.text) == 1 and t.text.isupper()):
                ctx.report(MACRO_PARAM, t, f"'{t.text}' is a macro's parameter, so its name is "
                           "lowercase snake case")


@file_check
def check_gas_macro_case(ctx):
    """GNU as macros are named as C macros are, as are their parameters."""
    if not ctx.is_asm:
        return
    from .asm_files import gas_macros

    for m in gas_macros(ctx).values():
        if not is_upper_snake(m.name):
            ctx.report(CASE, (m.line, m.col), f"'{m.name}' is a macro, so its name is uppercase "
                       "snake case")
        for name, col in m.params:
            if not is_lower_snake(name) and not (len(name) == 1 and name.isupper()):
                ctx.report(MACRO_PARAM, (m.line, col), f"'{name}' is a macro's parameter, so its "
                           "name is lowercase snake case")


def _statement_locals(ctx, macro):
    from .preprocessor import macro_locals

    return macro_locals(ctx, macro)


def _check_macro_local(ctx, tok, kind, macro):
    if kind not in ("variable", "parameter", "label"):
        return
    name = tok.text
    if ctx.standard_header:
        # A program may define a macro of any name but a reserved one, such
        # as one after a standard macro's.
        reserved = ctx.reserved_prefix(False)
        if not name.startswith(reserved) or not is_lower_snake(name[len(reserved):]):
            ctx.report(MACRO_LOCAL, tok, f"a local of the macro {macro.name}, in a standard "
                       f"header, takes the reserved form of the library's name, as {reserved}name")
        return
    prefix = macro.name + "_"
    if not name.startswith(prefix) or not is_lower_snake(name[len(prefix):]):
        ctx.report(MACRO_LOCAL, tok, f"a local of the macro {macro.name} is named after it, as "
                   f"{prefix}name")


@file_check
def check_file_name(ctx):
    base = os.path.basename(ctx.rel)
    stem, ext = os.path.splitext(base)
    if not (ctx.is_c or ctx.is_asm):
        return
    if stem == ctx.config.name:
        return
    if not is_lower_snake(stem) or stem.startswith("_"):
        ctx.report(FILE_NAME, (1, 0), f"the file name '{base}' is lowercase snake case, as "
                   "only a file named after its project keeps another form")


@file_check
def check_prefix(ctx):
    cfg = ctx.config
    if not cfg.is_library or not ctx.is_c:
        return
    prefix = cfg.prefix
    if ctx.public_header:
        from .preprocessor import _include_guard_group

        # The guard's name is guard.name's to check.
        g = _include_guard_group(ctx)
        guard = g.opener.tokens[0].text if g is not None and g.opener.tokens else None
        _public_names(ctx, prefix, PREFIX, f"a public identifier of {cfg.name}",
                      f"a public macro of {cfg.name}", guard)
    elif cfg.is_source_library and ctx.is_source:
        _linkage_names(ctx, prefix, PREFIX, f"the source library {cfg.name}")


@file_check
def check_file_prefix(ctx):
    if ctx.config.is_library or not ctx.is_c:
        return
    base = os.path.basename(ctx.rel)
    stem = base.split(".")[0]
    if stem == ctx.config.name:
        return
    if ctx.is_header:
        _public_names(ctx, stem, FILE_PREFIX, f"shared by {base}", f"a macro shared by {base}",
                      _guard_macro(ctx))
    elif ctx.is_source:
        _linkage_names(ctx, stem, FILE_PREFIX, base)


def _guard_macro(ctx):
    from .preprocessor import _include_guard_group

    group = _include_guard_group(ctx)
    if group is None or not group.opener.tokens:
        return None
    return group.opener.tokens[0].text


def _macro_body_has(ctx, name, words):
    m = ctx.pp.macro(name)
    if m is not None:
        return any(t.text in words for t in m.body)
    sem = ctx.semantic
    return sem is not None and any(name in sem.macro_words.get(w, ()) for w in words)


def _storage(ctx, specs):
    """A declaration's storage classes, those its macros stand for too."""
    out = set()
    for it in specs.items:
        if it.category == "storage":
            out.add(it.first.text)
        elif it.first.kind == IDENT and it.category in ("specifier", "attribute"):
            for word in ("static", "extern"):
                if _macro_body_has(ctx, it.first.text, {word}):
                    out.add(word)
    return out


def _labelled_or_internal(ctx):
    """Names whose symbols an asm label gives, and names declared static
    anywhere in the file, which have no external name of their own."""
    out = set()
    for node in ctx.nodes(cst.Declaration, cst.FunctionDef):
        decls = [node.declarator] if isinstance(node, cst.FunctionDef) else [
            d.declarator for d in node.declarators
        ]
        static = "static" in _storage(ctx, node.specs)
        for d in decls:
            tok = _declarator_name(d)
            if tok is None:
                continue
            if static:
                out.add(tok.text)
            inner = d
            while inner is not None:
                labels = [inner.asm_label] if inner.asm_label is not None else []
                labels += [a for a in inner.attrs if a.first.text in ("__asm__", "__asm", "asm")
                           or (a.first.kind == IDENT and _macro_body_has(
                               ctx, a.first.text, {"__asm__", "__asm", "asm"}))]
                if labels:
                    out.add(tok.text)
                inner = inner.inner
    return out


def _stands_in(name):
    """Whether a macro of this name stands in for a standard function, whose
    name it keeps, as memcpy does for __builtin_memcpy."""
    from ..cparse import STANDARD_TYPEDEFS
    from ..stdsymbols import headers_of

    return is_lower_snake(name) and bool(headers_of(name)) and name not in STANDARD_TYPEDEFS


def _linkage_names(ctx, prefix, rule, where):
    """The functions and variables with external linkage that a source file
    defines, which other files share."""
    if ctx.tu is None:
        return
    exempt = _labelled_or_internal(ctx)
    for item in ctx.tu.items:
        if isinstance(item, cst.FunctionDef):
            specs = item.specs
            names = [_declarator_name(item.declarator)]
        elif isinstance(item, cst.Declaration):
            specs = item.specs
            names = [_declarator_name(d.declarator) for d in item.declarators
                     if not _is_function(d.declarator)]
        else:
            continue
        storage = _storage(ctx, specs)
        if storage & {"static", "typedef", "constexpr", "extern"}:
            continue
        for tok in names:
            if tok is None or _starts_with_prefix(tok.text, prefix) or tok.text in exempt:
                continue
            if tok.text == "main" or tok.text in ctx.config.entry_points:
                # An entry point, whose name the C standard or the platform
                # fixes, such as efi_main for PicoEFI's entry stub.
                continue
            if _reserved(tok.text) or tok.text in ctx.pp.macros_by_name or (
                tok.text in ctx.symbols.function_macros
            ):
                # A name reserved for the implementation, such as one the
                # compiler calls by its ABI, which no program can take, or a
                # name that a macro makes.
                continue
            ctx.report(rule, tok, f"'{tok.text}' has external linkage in {where}, so it starts "
                       f"with '{prefix}_'")


def _reserved(name):
    return name.startswith("__") or (len(name) > 1 and name[0] == "_" and name[1].isupper())


def _starts_with_prefix(name, prefix):
    stripped = name.lstrip("_")
    return stripped.startswith(prefix + "_") or stripped.upper().startswith(
        prefix.upper() + "_"
    ) and stripped.isupper() or stripped in (prefix, prefix.upper())


def _public_names(ctx, prefix, rule, what, what_macro, guard=None):
    # A standard header defines the names that the standard gives it, and
    # gives its own the reserved form of the library's name.
    standard = ctx.standard_names()
    for tok, kind, node in declared_names(ctx):
        if kind in ("parameter", "member", "label", "enumerator"):
            continue
        if _in_function(node):
            continue
        if tok.directive >= 0 or tok.text in standard:
            continue
        if ctx.standard_header:
            reserved = ctx.reserved_prefix(False)
            if not tok.text.startswith(reserved):
                ctx.report(rule, tok, f"'{tok.text}' is {what}, in a standard header, so it "
                           f"starts with '{reserved}', or is a name the standard gives")
        elif not _starts_with_prefix(tok.text, prefix):
            ctx.report(rule, tok, f"'{tok.text}' is {what}, so it starts with '{prefix}_'")
    for m in ctx.pp.macros:
        if m.name == guard or m.name in standard:
            continue
        if ctx.standard_header:
            reserved = ctx.reserved_prefix(True)
            if not m.name.startswith(reserved):
                ctx.report(rule, m.name_tok, f"'{m.name}' is {what_macro}, in a standard "
                           f"header, so it starts with '{reserved}', or is a name the "
                           "standard gives")
        elif not _starts_with_prefix(m.name, prefix):
            ctx.report(rule, m.name_tok, f"'{m.name}' is {what_macro}, so it starts with "
                       f"'{prefix.upper()}_'")


def _in_function(node):
    return any(isinstance(a, (cst.FunctionDef, cst.Block)) for a in node.ancestors())


def _in_defined_function(node):
    """Whether a node of a macro's body is in a function that the macro
    defines."""
    return any(isinstance(a, cst.FunctionDef) for a in node.ancestors())


@file_check
def check_shadowing(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    # What a function's names may not shadow: the file's variables,
    # functions, and typedefs declared before it, and all that its headers
    # declare.
    outer = {}
    kinds = {}
    if ctx.semantic is not None:
        for names, kind in ((ctx.semantic.header_typedefs, "a typedef"),
                            (ctx.semantic.header_functions, "a function"),
                            (ctx.semantic.global_variables, "another variable")):
            for name in names:
                outer[name] = None
                kinds[name] = kind
    ctx._shadow_outer = (outer, kinds)
    for item in ctx.tu.items:
        if isinstance(item, cst.Declaration):
            typedef = _is_typedef(item)
            for d in item.declarators:
                tok = _declarator_name(d.declarator)
                if tok is None:
                    continue
                outer[tok.text] = tok
                kinds[tok.text] = "a typedef" if typedef else (
                    "a function" if _is_function(d.declarator) else "another variable"
                )
        elif isinstance(item, cst.FunctionDef):
            name = _declarator_name(item.declarator)
            if name is not None:
                outer[name.text] = name
                kinds[name.text] = "a function"
            scope = dict(outer)
            fs = _func_suffix(item.declarator)
            params = {}
            if fs is not None:
                for p in fs.params:
                    if isinstance(p, cst.Param):
                        tok = _declarator_name(p.declarator)
                        if tok is not None:
                            if tok.text in scope:
                                _shadow(ctx, tok, scope[tok.text])
                            params[tok.text] = tok
            scope.update(params)
            _walk_scope(ctx, item.body, [scope])


def _is_typedef(decl):
    return any(it.category == "storage" and it.first.text == "typedef" for it in decl.specs.items)


def _shadow(ctx, tok, other):
    outer, kinds = getattr(ctx, "_shadow_outer", ({}, {}))
    kind = "another variable"
    if tok.text in outer and outer[tok.text] is other:
        kind = kinds.get(tok.text, kind)
    if other is not None:
        where = f" (line {other.line})"
    else:
        where = " (a global)" if kind == "another variable" else ", from a header,"
    ctx.report(SHADOW, tok, f"'{tok.text}' shadows {kind}{where} visible here")


def _visible(scopes, name):
    for scope in reversed(scopes):
        if name in scope:
            return True, scope[name]
    return False, None


def _declare(ctx, scopes, decl):
    if _is_typedef(decl):
        return
    for d in decl.declarators:
        tok = _declarator_name(d.declarator)
        if tok is None or _is_function(d.declarator):
            continue
        found, other = _visible(scopes, tok.text)
        if found:
            _shadow(ctx, tok, other)
        scopes[-1][tok.text] = tok


def _walk_scope(ctx, node, scopes):
    if node is None:
        return
    if isinstance(node, cst.Block):
        scopes.append({})
        for item in node.items:
            _walk_scope(ctx, item, scopes)
        scopes.pop()
        return
    if isinstance(node, cst.Declaration):
        for d in node.declarators:
            if d.init is not None:
                _walk_expr_scopes(ctx, d.init, scopes)
        _declare(ctx, scopes, node)
        return
    if isinstance(node, cst.For):
        scopes.append({})
        if isinstance(node.init, cst.Declaration):
            _declare(ctx, scopes, node.init)
        _walk_scope(ctx, node.body, scopes)
        scopes.pop()
        return
    for child in node.children():
        if isinstance(child, (cst.Stmt, cst.Block)):
            _walk_scope(ctx, child, scopes)
        else:
            _walk_expr_scopes(ctx, child, scopes)


def _walk_expr_scopes(ctx, node, scopes):
    """Statement expressions open scopes of their own."""
    for n in node.walk():
        if isinstance(n, cst.StmtExpr):
            _walk_scope(ctx, n.block, scopes)
            return


@project_check
def check_macro_in_own_arguments(project, contexts, options):
    """A macro with locals used in its own arguments shadows them."""
    from .preprocessor import macro_locals

    findings = []
    for ctx in contexts:
        if not ctx.is_c:
            continue
        with_locals = {m.name for m in ctx.pp.macros if macro_locals(ctx, m)}
        if not with_locals:
            continue
        for root in ctx.roots():
            for node in root.walk():
                if isinstance(node, cst.Call) and isinstance(node.callee, cst.Name):
                    name = node.callee.tok.text
                    if name not in with_locals:
                        continue
                    for arg in node.args:
                        if arg is None:
                            continue
                        for n in arg.walk():
                            if isinstance(n, cst.Call) and isinstance(n.callee, cst.Name) and (
                                n.callee.tok.text == name
                            ):
                                ctx.report(SHADOW, n, f"{name} used in its own arguments shadows "
                                           "its own locals: put the inner result in a variable "
                                           "first")
    _ = (IDENT, function_name)
    return findings
