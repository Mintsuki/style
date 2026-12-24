"""Declarations."""

from .. import cst
from ..findings import register
from ..lexer import IDENT
from . import file_check, project_check
from .naming import _declarator_name, _func_suffix, _is_function

S = "Declarations"

TYPEDEF = register("decl.typedef", S,
                   "No typedefs for structs and unions, which are always written in full.")
TYPEDEF_PLACE = register("decl.typedef-place", S,
                         "A typedef earns its place, as one for a function pointer type does.",
                         judgement=True)
TYPEDEF_SUFFIX = register("decl.typedef-suffix", S, "A typedef's name takes no suffix such as _t.")
EMPTY_PARAMS = register("decl.empty-params", S,
                        "An empty parameter list is (void), except in code whose minimum is "
                        "C23, which writes ().")
UNUSED_PARAM = register("decl.unused-param", S,
                        "A parameter is named, in a prototype as in a definition, and cast to "
                        "void where unused, in every standard.")
PROTOTYPE_MATCH = register("decl.prototype-match", S,
                           "A prototype gives each parameter the type and the name that the "
                           "definition does, but in a public header, where a name may take a "
                           "__ prefix.")
UNUSED_LOCAL = register("decl.unused-local", S,
                        "An unused local variable goes.")
VOID_CAST = register("decl.void-cast", S,
                     "Only an unused parameter, or a call's result discarded on purpose, is "
                     "cast to void: a local variable the function uses needs no cast, and one "
                     "it does not use goes.")
HEADER_FUNCTION = register("decl.header-function", S,
                           "A function defined in a header is static inline.")
ORDER = register("decl.specifier-order", S,
                 "Function and variable attributes lead their declaration; among the "
                 "specifiers, the storage class comes first, then inline and noreturn, or "
                 "alignas for an object, then the type.")
TYPE_ATTRIBUTE = register("decl.type-attribute", S,
                          "A type attribute follows the closing brace before C23, and struct or "
                          "union in C23.")
TYPE_ONCE = register("decl.type-once", S,
                     "A type is defined in one place only, but types local to .c files may "
                     "share a name.")
ARRAY_PARAM = register("decl.array-parameter", S,
                       "An array parameter is declared as a pointer, as [], or, where the "
                       "standard permits it, as [static N], never with a bare size.")
ARRAY_SIZE = register("decl.array-size", S,
                      "An array defined with an initialiser that gives it all its members "
                      "leaves its size to the compiler, [], unless a macro or another "
                      "declaration gives the size, which the definition then takes too.",
                      judgement=True)
ARRAY_UNSIZED = register("decl.array-unsized", S,
                         "An array parameter declared with [] has a reason not to be a "
                         "pointer, or [static N] where the function needs at least N "
                         "elements.", judgement=True)

TYPE_SUFFIXES = ("_t", "_fn", "_func")
FUNCTION_SPECS = ("inline", "__inline", "__inline__", "_Noreturn", "noreturn", "__forceinline")


@file_check
def check(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    for node in ctx.nodes(cst.Declaration, cst.FunctionDef):
        if isinstance(node, cst.Declaration):
            _typedefs(ctx, node)
            _array_sizes(ctx, node)
            _prototype_params(ctx, node)
        _specifier_order(ctx, node)
        _type_attributes(ctx, node)
    for node in ctx.nodes(cst.FuncSuffix):
        _empty_params(ctx, node)
        _array_params(ctx, node)
    for node in ctx.nodes(cst.FunctionDef):
        _unused_params(ctx, node)
        _used_variable_casts(ctx, node)
        if ctx.is_header and not _in_macro(node):
            _header_function(ctx, node)
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is None:
            continue
        for node in body.node.walk():
            if isinstance(node, cst.FuncSuffix):
                _empty_params(ctx, node)


def _in_macro(node):
    return node.first.directive >= 0


def _array_suffix(d):
    """The suffix that makes a parameter an array, the one whose size decays
    to a pointer, or None for a parameter of any other type, a pointer to an
    array among them."""
    while d is not None and d.inner is not None and not d.pointers and not d.suffixes:
        # Parentheses around the name alone, as in (name)[4].
        d = d.inner
    if d is None or d.pointers or not d.suffixes:
        return None
    first = d.suffixes[0]
    if not isinstance(first, cst.ArraySuffix) or (d.name is None and d.inner is not None):
        return None
    return first


def _array_params(ctx, suffix):
    """An array parameter's own size, which decays to a pointer and so
    promises nothing, is left out, or given with static where C99 on builds
    the code and C++ does not; the sizes of its inner arrays stay, as part of
    the type that it points to."""
    static_allowed = ctx.min_year != 89 and not ctx.cplusplus
    for p in suffix.params:
        if not isinstance(p, cst.Param):
            continue
        array = _array_suffix(p.declarator)
        if array is not None and array.size is None:
            ctx.report(ARRAY_UNSIZED, array.lb, "an array parameter declared with '[]' says "
                       "no more than a pointer: a pointer, or '[static N]' where the function "
                       "needs at least N elements and the standard has it, may say what it "
                       "means better")
        if array is None or array.size is None:
            continue
        if isinstance(array.size, cst.Raw) and array.size.first.text == "*":
            # [*], a variable-length array's, which type.vla reports.
            continue
        static = any(q.text == "static" for q in array.quals)
        if static and static_allowed:
            continue
        if static:
            ctx.report(ARRAY_PARAM, array.lb, "'[static N]' needs C99 and is no C++, so this "
                       "array parameter is a pointer or '[]'")
        else:
            ctx.report(ARRAY_PARAM, array.lb, "an array parameter is declared as a pointer, as "
                       "'[]', or as '[static N]', never with a bare size, which promises "
                       "nothing")


def _array_sizes(ctx, decl):
    """An array whose size is a bare number, which its initialiser's members
    match, one for one, leaves it to the compiler."""
    if _in_macro(decl) or any(it.first.text == "typedef" for it in decl.specs.items):
        return
    for item in decl.declarators:
        if not isinstance(item, cst.InitDeclarator) or item.init is None:
            continue
        d = item.declarator
        if d is None or d.name is None or d.pointers or d.inner is not None or not d.suffixes:
            continue
        suffix = d.suffixes[0]
        if not isinstance(suffix, cst.ArraySuffix) or suffix.size is None:
            continue
        size = _constant(suffix.size)
        if size is None:
            continue
        count = _members(item.init)
        if count is None or count != size:
            continue
        ctx.report(ARRAY_SIZE, suffix.lb, f"the initialiser gives all {size} members of the "
                   "array, so its size goes and the compiler counts them, '[]', unless a "
                   "macro or another declaration gives the size, which the definition then "
                   "takes too")


def _members(init):
    """How many members an initialiser gives an array, or None where it
    designates them or cannot be counted."""
    if isinstance(init, cst.InitList):
        if any(isinstance(x, cst.Designated) for x in init.items):
            return None
        return len(init.items)
    if isinstance(init, cst.StringLit):
        pieces = init.pieces or []
        text = ""
        for piece in pieces:
            tok = getattr(piece, "text", None)
            if tok is None or not tok.startswith('"') or "\\" in tok:
                return None
            text += tok[1:-1]
        return len(text) + 1
    return None


def is_negative_array_trick(decl):
    """A static assertion by the negative-array trick: a typedef of a char
    array whose size is 1 where the assertion holds and -1 where it fails."""
    texts = [it.first.text for it in decl.specs.items]
    if "typedef" not in texts or len(decl.declarators) != 1:
        return False
    if [x for x in texts if x != "typedef"] not in (["char"], ["unsigned", "char"],
                                                       ["signed", "char"]):
        return False
    d = decl.declarators[0].declarator
    if d.pointers or d.inner is not None or len(d.suffixes) != 1:
        return False
    suffix = d.suffixes[0]
    if not isinstance(suffix, cst.ArraySuffix) or suffix.size is None:
        return False
    size = suffix.size
    while isinstance(size, cst.Paren):
        size = size.expr
    if not isinstance(size, cst.Cond):
        return False
    values = {_constant(size.then), _constant(size.other)}
    return None not in values and any(v > 0 for v in values) and any(v < 0 for v in values)


def _constant(node):
    """An integer literal's value, negated or not, or None."""
    while isinstance(node, cst.Paren):
        node = node.expr
    sign = 1
    if isinstance(node, cst.Unary) and node.op.text == "-":
        sign = -1
        node = node.operand
    if isinstance(node, cst.Literal):
        try:
            return sign * int(node.tok.text.rstrip("uUlL"), 0)
        except ValueError:
            return None
    return None


def _typedefs(ctx, decl):
    if not any(it.category == "storage" and it.first.text == "typedef"
               for it in decl.specs.items):
        return
    if is_negative_array_trick(decl):
        return
    aggregate = next((it.node for it in decl.specs.items
                      if it.category in ("struct", "enum") and it.node is not None), None)
    for d in decl.declarators:
        tok = _declarator_name(d.declarator)
        if tok is None or tok.text in ctx.standard_names():
            # A standard header's names are the standard's.
            continue
        for suffix in TYPE_SUFFIXES:
            if tok.text.endswith(suffix) and len(tok.text) > len(suffix):
                ctx.report(TYPEDEF_SUFFIX, tok, f"the typedef '{tok.text}' takes no '{suffix}' "
                           "suffix")
                break
        if aggregate is not None and not d.declarator.pointers and not _pointer_inside(
            d.declarator
        ):
            kw = aggregate.kw.text
            ctx.report(TYPEDEF, tok, f"no typedef for a {kw}: write '{kw} name' in full where "
                       "it is used")
        elif _is_function_pointer(d.declarator) or _is_function_type(d.declarator):
            continue
        else:
            ctx.report(TYPEDEF_PLACE, tok, f"a typedef earns its place, as one for a function "
                       f"pointer type does: does '{tok.text}' earn its?")


def _pointer_inside(d):
    while d is not None:
        if d.pointers:
            return True
        d = d.inner
    return False


def _is_function_pointer(d):
    """A declarator such as (*name)(params)."""
    if d.inner is not None and d.inner.pointers and d.suffixes and isinstance(
        d.suffixes[0], cst.FuncSuffix
    ):
        return True
    if d.inner is not None:
        return _is_function_pointer(d.inner)
    return False


def _is_function_type(d):
    return d.name is not None and d.suffixes and isinstance(d.suffixes[0], cst.FuncSuffix)


def _empty_params(ctx, fs):
    params = fs.params
    if not params:
        if ctx.min_year != 23:
            ctx.report(EMPTY_PARAMS, fs.lp, "an empty parameter list is '(void)' before C23")
        return
    if len(params) == 1 and isinstance(params[0], cst.Param):
        p = params[0]
        items = p.specs.items
        d = p.declarator
        if (
            len(items) == 1 and items[0].first.text == "void" and not d.pointers
            and d.name is None and d.inner is None and not d.suffixes
        ):
            if ctx.min_year == 23:
                ctx.report(EMPTY_PARAMS, fs.lp, "an empty parameter list is '()' in code whose "
                           "minimum is C23")


def _unused_params(ctx, fn):
    fs = _func_suffix(fn.declarator)
    if fs is None:
        return
    body_tokens = [t for t in ctx.lexed.code
                   if fn.body.lb.index < t.index < fn.body.rb.index]
    for p in fs.params:
        if not isinstance(p, cst.Param):
            continue
        tok = _declarator_name(p.declarator)
        if tok is None:
            if not _void_param(p):
                ctx.report(UNUSED_PARAM, p, "a parameter is named, and cast to void where "
                           "unused, C23 included")
            continue
        name = tok.text
        uses = []
        voids = []
        for i, t in enumerate(body_tokens):
            if t.kind != IDENT or t.text != name:
                continue
            prev = body_tokens[i - 1] if i > 0 else None
            if prev is not None and prev.text in (".", "->"):
                continue
            if _is_void_cast(body_tokens, i):
                voids.append(t)
            else:
                uses.append(t)
        if _used_in_macros(ctx, fn, name):
            uses.append(tok)
        # The bounds of another parameter's array use it too.
        if any(x.kind == IDENT and x.text == name and x is not tok
               for x in ctx.lexed.code if fs.lp.index < x.index < fs.rp.index):
            uses.append(tok)
        if not uses and not voids:
            ctx.report(UNUSED_PARAM, tok, f"'{name}' is unused, so it is cast to void: "
                       f"'(void){name};'")
        elif uses and voids:
            ctx.report(UNUSED_PARAM, voids[0], f"'{name}' is used, so it is not cast to "
                       "void")


def _own_params(d):
    """The parameter list of the function that a declarator names, not that of
    a function pointer that the function returns. A name followed by two lists
    is a macro that gives the name, as _func_suffix() has it."""
    while d is not None:
        if d.name is not None:
            lists = [s for s in d.suffixes if isinstance(s, cst.FuncSuffix)]
            if not lists:
                return None
            return lists[-1] if len(lists) > 1 else lists[0]
        d = d.inner
    return None


def _prototype_params(ctx, decl):
    """A prototype names its parameters, as a definition does. Those of a
    function pointer, or of a typedef for a function type, are left to the
    code."""
    if any(it.category == "storage" and it.first.text == "typedef" for it in decl.specs.items):
        return
    for d in decl.declarators:
        target = d.declarator if isinstance(d, cst.InitDeclarator) else d
        if not isinstance(target, cst.Declarator) or not _is_function(target):
            continue
        fs = _own_params(target)
        if fs is None:
            continue
        for p in fs.params:
            if not isinstance(p, cst.Param) or _void_param(p):
                continue
            if _declarator_name(p.declarator) is None:
                ctx.report(UNUSED_PARAM, p, "a parameter is named in a prototype too, as in a "
                           "definition")


def _used_variable_casts(ctx, fn):
    """A cast to void of a local variable: of one that the function uses, as
    _unused_params() finds one of a parameter, or of one that it does not,
    which goes instead."""
    declared = {}
    first = {}
    for node in fn.body.walk():
        if not isinstance(node, cst.Declaration) or _member(node, fn.body):
            continue
        texts = [it.first.text for it in node.specs.items]
        for d in node.declarators:
            target = d.declarator if isinstance(d, cst.InitDeclarator) else d
            tok = _declarator_name(target) if isinstance(target, cst.Declarator) else None
            if tok is not None:
                declared.setdefault(tok.text, set()).add(tok.index)
                if "typedef" not in texts and "extern" not in texts and not _is_function(target):
                    first.setdefault(tok.text, tok)
    if not declared:
        return
    body_tokens = [t for t in ctx.lexed.code
                   if fn.body.lb.index < t.index < fn.body.rb.index]
    casts = {}
    uses = set()
    for i, t in enumerate(body_tokens):
        if t.kind != IDENT or t.text not in declared or t.index in declared[t.text]:
            continue
        prev = body_tokens[i - 1] if i > 0 else None
        if prev is not None and prev.text in (".", "->"):
            continue
        if _is_void_cast(body_tokens, i):
            casts.setdefault(t.text, []).append(t)
        else:
            uses.add(t.text)
    for name, tok in first.items():
        if name not in uses and name not in casts and not _used_in_macros(ctx, fn, name):
            ctx.report(UNUSED_LOCAL, tok, f"'{name}' is an unused local variable, so it goes")
    for name, toks in casts.items():
        used = name in uses or _used_in_macros(ctx, fn, name)
        for t in toks:
            if used:
                ctx.report(VOID_CAST, t, f"'{name}' is used, so it is not cast to void")
            else:
                ctx.report(VOID_CAST, t, f"'{name}' is an unused local variable, so it goes "
                           "rather than being cast to void")


def _member(node, top):
    """Whether a declaration declares the members of a structure or union
    that a function defines, rather than its locals."""
    n = node.parent
    while n is not None and n is not top:
        if isinstance(n, cst.StructSpec):
            return True
        n = n.parent
    return False


def _void_param(p):
    items = p.specs.items
    return len(items) == 1 and items[0].first.text == "void" and not p.declarator.pointers


def _is_void_cast(tokens, i):
    """Whether the name at i is a statement '(void)name;'."""
    if i < 3 or i + 1 >= len(tokens):
        return False
    return (
        tokens[i - 3].text == "(" and tokens[i - 2].text == "void" and tokens[i - 1].text == ")"
        and tokens[i + 1].text == ";"
    )


def _used_in_macros(ctx, fn, name):
    """A parameter a macro defined inside the function uses."""
    for m in ctx.pp.macros:
        if fn.first.line <= m.directive.line <= fn.last.end_line:
            if any(t.kind == IDENT and t.text == name for t in m.body):
                return True
    return False


def _header_function(ctx, fn):
    texts = [it.first.text for it in fn.specs.items if it.category in ("storage", "function")]
    if "static" in texts and any(t in texts for t in ("inline", "__inline", "__inline__")):
        return
    name = _declarator_name(fn.declarator)
    ctx.report(HEADER_FUNCTION, name or fn, "a function defined in a header is 'static inline', "
               "as a plain inline one needs an external definition elsewhere to link")


def _specifier_order(ctx, node):
    specs = node.specs
    items = specs.items
    is_function = isinstance(node, cst.FunctionDef) or (
        isinstance(node, cst.Declaration) and any(
            _is_function(d.declarator) for d in node.declarators
        )
    )
    typedef = any(it.category == "storage" and it.first.text == "typedef" for it in items)
    what = "a function attribute" if is_function else "a variable attribute"
    stage = 0
    stage_of = {"storage": 1, "function": 2, "alignas": 2}
    names = {1: "the storage class", 2: "'inline', 'noreturn', and 'alignas'", 3: "the type"}
    prev = None
    for it in items:
        cat = it.category
        if cat == "attribute" and _is_alignas(it):
            cat = "alignas"
        if cat == "attribute":
            # One right after a struct's or union's closing brace is the
            # type's own (decl.type-attribute).
            type_attribute = prev is not None and isinstance(
                prev.node, (cst.StructSpec, cst.EnumSpec)
            ) and prev.node.lb is not None
            if stage > 0 and not typedef and not type_attribute:
                ctx.report(ORDER, it, f"{what} leads its declaration")
                return
            prev = it
            continue
        prev = it
        s = stage_of.get(cat, 3)
        if s < stage:
            here = {1: "the storage class", 2: f"'{it.first.text}'"}[s]
            ctx.report(ORDER, it, f"{here} comes before {names[stage]}")
            return
        stage = max(stage, s)
    fn_texts = [x.first.text for x in items if x.category == "function"]
    inl = [k for k, t in enumerate(fn_texts) if "inline" in t]
    nor = [k for k, t in enumerate(fn_texts) if t in ("_Noreturn", "noreturn")]
    if inl and nor and nor[0] < inl[0]:
        tok = next(x for x in items if x.category == "function" and x.first.text in (
            "_Noreturn", "noreturn"))
        ctx.report(ORDER, tok, "'inline' comes before 'noreturn'")
        return
    if typedef:
        return
    if isinstance(node, cst.FunctionDef):
        decls = [node.declarator]
    else:
        decls = [d.declarator for d in node.declarators]
    for d in decls:
        for attr in d.attrs:
            if attr.first.text in ("__attribute__", "__attribute") or attr.first.is_punct("["):
                if attr.first.index < (d.name.index if d.name is not None else -1):
                    continue
                ctx.report(ORDER, attr, f"{what} leads its declaration, rather than following "
                           "its declarator")
                return


def _is_alignas(item):
    return item.first.text in ("_Alignas", "alignas")


def _type_attributes(ctx, node):
    for it in node.specs.items:
        s = it.node
        if not isinstance(s, cst.StructSpec) or s.lb is None:
            continue
        if ctx.min_year == 23:
            for attr in s.attrs:
                if attr.first.text in ("__attribute__", "__attribute"):
                    ctx.report(TYPE_ATTRIBUTE, attr, "C23 writes a type attribute as "
                               "[[gnu::...]], after struct or union")
            after = _attributes_after_brace(node, s)
            for attr in after:
                ctx.report(TYPE_ATTRIBUTE, attr, "in C23, a type attribute follows struct or "
                           "union, the only place where it works there")
        else:
            for attr in s.attrs:
                if attr.first.text in ("__attribute__", "__attribute"):
                    ctx.report(TYPE_ATTRIBUTE, attr, "before C23, a type attribute follows the "
                               "closing brace")


def _attributes_after_brace(node, s):
    out = []
    seen = False
    for it in node.specs.items:
        if it.node is s:
            seen = True
            continue
        if seen and it.category == "attribute":
            out.append(it)
    return out


@project_check
def check_types_defined_once(project, contexts, options):
    """A type defined in more than one place, where any of them is in a
    header: types local to .c files may share a name."""
    defs = {}
    for ctx in contexts:
        if not ctx.is_c or ctx.tu is None:
            continue
        for node in ctx.nodes(cst.StructSpec):
            if node.tag is None or node.lb is None:
                continue
            key = f"{node.kw.text} {node.tag.text}"
            defs.setdefault(key, []).append((ctx, node.tag, node))
        for node in ctx.nodes(cst.Declaration):
            if any(it.category == "storage" and it.first.text == "typedef"
                   for it in node.specs.items):
                for d in node.declarators:
                    tok = _declarator_name(d.declarator)
                    if tok is not None:
                        defs.setdefault(f"typedef {tok.text}", []).append((ctx, tok, node))
    for key, places in defs.items():
        files = {}
        for ctx, tok, node in places:
            files.setdefault(ctx.rel, []).append((ctx, tok, node))
        if len(files) < 2:
            continue
        headers = [f for f in files if f.endswith(".h")]
        if not headers:
            continue
        for rel, entries in files.items():
            ctx, tok, node = entries[0]
            if key.startswith("typedef ") and tok.text in ctx.standard_names():
                # A standard header defines what the standard gives it, as
                # <stdbit.h> and <stddef.h> both give size_t.
                continue
            others = ", ".join(sorted(f for f in files if f != rel))
            ctx.report(TYPE_ONCE, tok, f"{key} is also defined in {others}: a type is defined "
                       "in one place only")
    return []


def _storage(specs):
    return {it.first.text for it in specs.items if it.category == "storage"}


def _param_list(ctx, fs):
    """A function's parameters as (type, name, node), the type as the texts of
    its tokens but the name's, and whether it is variadic, or None for a list
    that declares no prototype, an empty one before C23, or that holds what
    the parser could not make out."""
    if not fs.params and ctx.min_year != 23:
        return None
    params = []
    variadic = False
    for p in fs.params:
        if isinstance(p, cst.Ellipsis):
            variadic = True
            continue
        if not isinstance(p, cst.Param):
            return None
        if _void_param(p):
            continue
        name = _declarator_name(p.declarator)
        texts = tuple(t.text for t in ctx.lexed.code
                      if p.first.index <= t.index <= p.last.index
                      and (name is None or t.index != name.index))
        params.append((texts, name, p))
    return params, variadic


@project_check
def check_prototypes_match(project, contexts, options):
    """A prototype's parameters against its definition's: that in the same
    file, or else the one definition with external linkage. A function with
    none, or with several, as one defined in each branch of an #if, goes
    unchecked."""
    definitions = {}
    prototypes = []
    for ctx in contexts:
        if not ctx.is_c or ctx.tu is None:
            continue
        for fn in ctx.nodes(cst.FunctionDef):
            tok = _declarator_name(fn.declarator)
            fs = _own_params(fn.declarator)
            if _in_macro(fn) or tok is None or fs is None:
                continue
            static = "static" in _storage(fn.specs)
            definitions.setdefault(tok.text, []).append((ctx, tok, fs, static))
        for decl in ctx.nodes(cst.Declaration):
            if _in_macro(decl) or "typedef" in _storage(decl.specs):
                continue
            for d in decl.declarators:
                target = d.declarator if isinstance(d, cst.InitDeclarator) else d
                if not isinstance(target, cst.Declarator) or not _is_function(target):
                    continue
                tok = _declarator_name(target)
                fs = _own_params(target)
                if tok is not None and fs is not None:
                    prototypes.append((ctx, tok, fs))
    for ctx, tok, fs in prototypes:
        defs = definitions.get(tok.text, [])
        candidates = [x for x in defs if x[0] is ctx] or [x for x in defs if not x[3]]
        if len(candidates) != 1:
            continue
        dctx, dtok, dfs, _ = candidates[0]
        _match_prototype(ctx, tok, fs, dctx, dtok, dfs)
    return []


def _match_prototype(ctx, tok, fs, dctx, dtok, dfs):
    mine = _param_list(ctx, fs)
    theirs = _param_list(dctx, dfs)
    if mine is None or theirs is None:
        return
    (params, variadic), (dparams, dvariadic) = mine, theirs
    where = f"{dctx.rel}:{dtok.line}"
    if len(params) != len(dparams) or variadic != dvariadic:
        ctx.report(PROTOTYPE_MATCH, tok, f"'{tok.text}' takes other parameters than its "
                   f"definition at {where}")
        return
    for (texts, name, p), (dtexts, dname, _) in zip(params, dparams):
        if texts != dtexts:
            ctx.report(PROTOTYPE_MATCH, p, f"the parameter's type is '{' '.join(dtexts)}', as "
                       f"in the definition at {where}")
            continue
        if name is None or dname is None or name.text == dname.text:
            continue
        if ctx.public_header and name.text == "__" + dname.text:
            continue
        also = f" (or '__{dname.text}' in a public header)" if ctx.public_header else ""
        ctx.report(PROTOTYPE_MATCH, name, f"'{name.text}' is named '{dname.text}'{also}, as in "
                   f"the definition at {where}")
