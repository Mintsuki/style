"""Control flow."""

from .. import cst
from ..findings import register
from . import file_check

S = "Control flow"

CASE_BLOCK = register("flow.case-block", S,
                      "Every case is a brace-enclosed block, labels that share a body stacked "
                      "above one block.")
FALLTHROUGH = register("flow.fallthrough", S,
                       "A case that falls through into the next ends its block with "
                       "[[fallthrough]]; in C23 and __attribute__((fallthrough)); before, but "
                       "in code that any compiler builds, where before C23 a '// FALLTHROUGH' "
                       "comment on a line of its own follows its block's closing brace, before "
                       "the next label, at the labels' indentation.")

# The marker of a fall through before C23 in code that any compiler builds.
FALLTHROUGH_COMMENT = "// FALLTHROUGH"
LABEL = register("flow.label", S, "A label that needs an empty statement uses the 'label:;' "
                 "form, on one line.")
FOREVER = register("flow.forever", S, "A loop that runs forever is 'for (;;)', never while (1) "
                   "or while (true).")

NORETURN_FUNCTIONS = {
    "abort", "exit", "_Exit", "quick_exit", "longjmp", "siglongjmp", "__builtin_unreachable",
    "__builtin_trap", "unreachable", "__builtin_abort", "panic", "halt",
}


@file_check
def check(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    noreturn = set(NORETURN_FUNCTIONS) | _noreturn_functions(ctx)
    for node in ctx.nodes():
        if isinstance(node, cst.Switch):
            _switch(ctx, node, noreturn)
        elif isinstance(node, cst.Label):
            _label(ctx, node)
        elif isinstance(node, (cst.While, cst.DoWhile)):
            if _always_true(node.cond):
                ctx.report(FOREVER, node, "a loop that runs forever is written 'for (;;)'")


def _noreturn_functions(ctx):
    out = set()
    if ctx.semantic is not None:
        out |= ctx.semantic.noreturn
    for node in ctx.nodes(cst.Declaration, cst.FunctionDef):
        specs = node.specs
        texts = " ".join(ctx.source.text[it.first.start:it.last.end] for it in specs.items)
        if "noreturn" in texts or "_Noreturn" in texts or "NORETURN" in texts:
            from .naming import _declarator_name

            decls = [node.declarator] if isinstance(node, cst.FunctionDef) else [
                d.declarator for d in node.declarators
            ]
            for d in decls:
                tok = _declarator_name(d)
                if tok is not None:
                    out.add(tok.text)
    return out


def _always_true(cond):
    while isinstance(cond, cst.Paren):
        cond = cond.expr
    if isinstance(cond, cst.Literal) and cond.tok.text == "1":
        return True
    return isinstance(cond, cst.Name) and cond.tok.text == "true"


def _label(ctx, node):
    stmt = node.stmt
    if isinstance(stmt, cst.Empty):
        semi = stmt.semi
        if semi.line != node.colon.line:
            ctx.report(LABEL, semi, "a label that needs an empty statement is 'label:;', on one "
                       "line")
        elif semi.start != node.colon.end:
            ctx.report(LABEL, semi, "a label that needs an empty statement is 'label:;', with no "
                       "space")


def _switch(ctx, node, noreturn):
    body = node.body
    if not isinstance(body, cst.Block):
        return
    cases = []
    for item in body.items:
        if isinstance(item, (cst.Case, cst.Default)):
            label, stmt = _stacked(item)
            if not isinstance(stmt, cst.Block):
                where = stmt if stmt is not None else label
                ctx.report(CASE_BLOCK, where, "every case is a brace-enclosed block: "
                           f"'{_label_text(label)}: {{'")
                cases.append((item, None))
            else:
                if stmt.lb.line != label.colon.line:
                    ctx.report(CASE_BLOCK, stmt.lb, "a case's block opens on the line of its "
                               "label")
                cases.append((item, stmt))
        else:
            ctx.report(CASE_BLOCK, item, "a statement between cases goes inside a case's block")
    for k, (item, block) in enumerate(cases):
        if block is None:
            continue
        following = cases[k + 1][0] if k + 1 < len(cases) else None
        _fallthrough(ctx, block, following, noreturn)


def _stacked(item):
    """The last of the labels that share a body, and that body."""
    label = item
    while isinstance(label.stmt, (cst.Case, cst.Default)):
        label = label.stmt
    return label, label.stmt


def _label_text(label):
    if isinstance(label, cst.Default):
        return "default"
    return "case ..."


def _fallthrough_mark(ctx, stmt):
    if isinstance(stmt, cst.AttrStmt):
        text = ctx.source.text[stmt.first.start:stmt.last.end]
        if "fallthrough" in text:
            return "std" if stmt.first.is_punct("[") else "gnu"
    return None


def _fallthrough(ctx, block, following, noreturn):
    """A case that falls through into the next: its block ends with
    [[fallthrough]]; in C23 and with __attribute__((fallthrough)); before,
    but in code that any compiler builds, which may not know the attribute,
    where before C23 a '// FALLTHROUGH' comment follows its block on a line
    of its own, where GCC honours it."""
    items = block.items
    c23 = ctx.min_year == 23
    comment = not c23 and ctx.any_compiler
    want = "'[[fallthrough]];'" if c23 else "'__attribute__((fallthrough));'"
    who = "C23" if c23 else "code that GCC and Clang alone build"
    for k, it in enumerate(items):
        mark = _fallthrough_mark(ctx, it)
        if mark is None:
            continue
        if comment:
            ctx.report(FALLTHROUGH, it, "before C23, code that any compiler builds marks a fall "
                       f"through with a '{FALLTHROUGH_COMMENT}' comment after its block's '}}', "
                       "never with an attribute")
        elif mark != ("std" if c23 else "gnu"):
            ctx.report(FALLTHROUGH, it, f"{who} marks a fall through with {want}")
        elif k != len(items) - 1:
            ctx.report(FALLTHROUGH, it, "a case marks its fall through with its block's last "
                       "statement")
    last_line = items[-1].last.end_line if items else block.lb.line
    inside = [c for c in ctx.lexed.comments
              if block.lb.line < c.line < block.rb.line
              and (_is_marker(c) or (c.line > last_line and _is_marker(c, loose=True)))]
    for c in inside:
        if comment:
            ctx.report(FALLTHROUGH, (c.line, c.col), f"'{FALLTHROUGH_COMMENT}' goes after its "
                       "block's '}', between it and the next label, where GCC honours it")
        else:
            ctx.report(FALLTHROUGH, (c.line, c.col), f"{who} marks a fall through with {want} "
                       "as its block's last statement, not with a comment")
    marker = None
    if following is not None:
        for c in ctx.lexed.comments:
            if block.rb.line <= c.line < following.first.line and _is_marker(c, loose=True):
                marker = c
                break
    falls = following is not None and not _terminates(block, noreturn)
    marked = bool(items) and _fallthrough_mark(ctx, items[-1]) is not None
    if marker is not None:
        if not comment:
            ctx.report(FALLTHROUGH, (marker.line, marker.col), f"{who} marks a fall through "
                       f"with {want} as its block's last statement")
        elif not falls:
            ctx.report(FALLTHROUGH, (marker.line, marker.col), "this case does not fall through, "
                       f"so it takes no '{FALLTHROUGH_COMMENT}'")
        elif marker.text.strip() != FALLTHROUGH_COMMENT or marker.line == block.rb.line or (
            marker.col != following.first.col
        ):
            ctx.report(FALLTHROUGH, (marker.line, marker.col), f"a fall through is marked by "
                       f"'{FALLTHROUGH_COMMENT}', on a line of its own at the labels' "
                       "indentation")
        return
    if not falls:
        return
    if comment:
        ctx.report(FALLTHROUGH, block.rb, "this case falls through into the next, so a "
                   f"'{FALLTHROUGH_COMMENT}' comment follows its block, on a line of its own")
    elif not marked:
        ctx.report(FALLTHROUGH, block.rb, "this case falls through into the next, so its "
                   f"block ends with {want}")


def _is_marker(comment, loose=False):
    """A fall-through comment: exactly '// FALLTHROUGH', or, loosely, any
    comment that names a fall through."""
    text = comment.text.strip()
    if text == FALLTHROUGH_COMMENT:
        return True
    if not loose:
        return False
    words = text.lower().lstrip("/*").replace("-", "").replace(" ", "")
    return words.rstrip(".*/ ").startswith(("fallthrough", "fallsthrough", "fallthru"))


def _terminates(stmt, noreturn, breaks=True):
    """Whether control never leaves a statement at its end, into the next
    case. A break does that only where it leaves the switch itself."""
    if stmt is None:
        return False
    if isinstance(stmt, cst.Block):
        for item in stmt.items:
            if _terminates(item, noreturn, breaks):
                return True
        return False
    if isinstance(stmt, cst.Jump):
        return breaks or stmt.kw.text == "continue"
    if isinstance(stmt, (cst.Return, cst.Goto)):
        return True
    if isinstance(stmt, cst.Switch):
        return _switch_terminates(stmt, noreturn)
    if isinstance(stmt, cst.ExprStmt):
        e = stmt.expr
        if isinstance(e, cst.Call) and isinstance(e.callee, cst.Name):
            return e.callee.tok.text in noreturn
        return False
    if isinstance(stmt, cst.MacroStmt):
        call = stmt.call
        if stmt.body is None and isinstance(call.callee, cst.Name):
            return call.callee.tok.text in noreturn
        return False
    if isinstance(stmt, cst.If):
        return stmt.other is not None and _terminates(stmt.then, noreturn, breaks) and (
            _terminates(stmt.other, noreturn, breaks)
        )
    if isinstance(stmt, cst.For):
        return stmt.cond is None and not _breaks(stmt.body)
    if isinstance(stmt, (cst.While, cst.DoWhile)):
        return _always_true(stmt.cond) and not _breaks(stmt.body)
    if isinstance(stmt, cst.Label):
        return _terminates(stmt.stmt, noreturn, breaks)
    return False


def _switch_terminates(sw, noreturn):
    """A switch with a default, all of whose cases end without leaving it."""
    body = sw.body
    if not isinstance(body, cst.Block):
        return False
    has_default = False
    for item in body.items:
        if not isinstance(item, (cst.Case, cst.Default)):
            return False
        label = item
        while isinstance(label, (cst.Case, cst.Default)):
            has_default = has_default or isinstance(label, cst.Default)
            if isinstance(label.stmt, (cst.Case, cst.Default)):
                label = label.stmt
            else:
                break
        if not _terminates(label.stmt, noreturn, breaks=False):
            return False
    return has_default


def _breaks(body):
    """Whether a loop's body breaks out of it."""
    for node in body.walk():
        if isinstance(node, cst.Jump) and node.kw.text == "break":
            inner = node.parent
            while inner is not None and inner is not body:
                if isinstance(inner, (cst.For, cst.While, cst.DoWhile, cst.Switch)):
                    break
                inner = inner.parent
            if inner is body or inner is None:
                return True
    return False
