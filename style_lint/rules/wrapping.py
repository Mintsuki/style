"""Indentation, and the wrapping of lines too long to fit.

Every line that starts with code gets the column the rules put it at: a
statement's indentation, or the column a continuation line hangs from. The
lines that no rule explains break where the rules never put a break.
"""

import re

from .. import cst
from ..cparse import BINARY_PREC
from ..findings import register
from ..lexer import IDENT, PUNCT, STRING
from . import file_check

S = "Line length and wrapping"

INDENT = register("layout.indent", "Layout and braces",
                  "4 spaces per indentation level; goto labels at column 0.")
HANG = register("wrap.hang", S,
                "A continuation line starts with the operator it breaks before, hanging so that "
                "what follows lines up with the start of what it continues, or 4 columns past "
                "the start of a part.")
BREAK = register("wrap.break", S,
                 "An expression breaks before an operator, and code breaks only where the rules "
                 "put a break.")
LOOSEST = register("wrap.loosest", S,
                   "An expression breaks first at the operator that binds loosest, and inside a "
                   "part only when that part alone does not fit.")
PACK = register("wrap.pack", S,
                "Where operators bind alike, their terms go the same number to each line, the "
                "most that fit on every line, the last line taking those left over.")
CALL_FITS = register("wrap.call-fits", S,
                     "A call is wrapped only when it does not fit.")
CALL_LAYOUT = register("wrap.call-layout", S,
                       "A wrapped call or signature breaks after its opening parenthesis, a "
                       "call's arguments one level in, the same number to each line, the most "
                       "that fit on every line, a signature's parameters one level in and one to "
                       "a line, its closing parenthesis on its own line.")
DECLARATION = register("wrap.declaration", S,
                       "A declaration too long for its line, with nowhere else to break, breaks "
                       "after its type, its declarator one level in, and one of several "
                       "declarators breaks after a comma, lining up with the first, the same "
                       "number on each line, the most that fit on every line.")
CALL_HEADER = register("wrap.call-in-header", S,
                       "A call never wraps inside the header of an if, while, or for.")
CALL_EXPR = register("wrap.call-in-expression", S,
                     "A call that would wrap inside a larger expression, leaving a lone ')' with "
                     "a hanging operator, goes into a local first.")
TERNARY_BOTH = register("wrap.ternary-break", S,
                        "A ?: too long for its line breaks before both its ? and its :.")
TERNARY_BRANCH = register("wrap.ternary-branch", S,
                          "A ?: whose branch would break over lines is written as if and else.")
TERNARY_NESTED = register("wrap.ternary-nested", S,
                          "A ?: is never nested in another, at any depth, chains included: it "
                          "is written as if and else.")
TERNARY_SWITCH = register("wrap.ternary-switch", S,
                          "What would be a chain of ?: comparing one value with several "
                          "constants is written as a switch.")
TERNARY_ARGS = register("wrap.ternary-in-call", S,
                        "A ?: that would break among a call's arguments goes into a local "
                        "first.")
ARG_BREAK = register("wrap.argument-break", S,
                     "An argument that would break over lines goes into a local first, but for "
                     "a string literal.")
FORMAT_ARG = register("wrap.format-string", S,
                      "In a wrapped call, nothing follows a format string on its line: the "
                      "arguments before it may share its line, and those after it start the "
                      "next, spreading evenly among themselves.")
FOR_HEADER = register("wrap.for-header", S,
                      "A for header that does not fit breaks after its semicolons, its parts the "
                      "same number to each line, its continuation lines just inside its "
                      "parenthesis.")
SUBSCRIPT = register("wrap.subscript", S,
                     "A subscript too long for its line breaks after its [, the index one level "
                     "in and the ] on its own line.")
STATEMENT_ARGS = register("wrap.statement-argument", S,
                          "A macro argument that is statements starts on a line of its own, one "
                          "statement to a line.")
STRINGS = register("wrap.string", S,
                   "A long string is split at word boundaries into literals, one per line, lined "
                   "up under the first; adjacent literals that would fit on one line are one.")
DISPLAY = register("wrap.display-line", S,
                   "A message made of display lines keeps one display line to each literal, "
                   "each on a line of its own.")
LIST_ITEM = register("wrap.list-item", S,
                     "A brace-enclosed list item breaks after its {, its contents one level "
                     "in, its } on its own line, where it or another item of its list is too "
                     "long for its line, and only there.")
DECLARATION_LISTS = register("wrap.declaration-lists", S,
                             "Declarations in a row with the same specifiers whose "
                             "initialisers are brace-enclosed lists break these alike.")
STRING_ARG = register("wrap.string-argument", S,
                      "A call's argument that is a string over several lines starts on a line "
                      "of its own, and the arguments after it start another.")
TRAILING_COMMA = register("space.trailing-comma", "Spacing",
                          "The last item of a multi-line brace-enclosed list takes no trailing "
                          "comma.")

OPEN_CLOSE_JOIN = {"(", "["}
CLOSE_JOIN = {")", "]", ",", ";"}


class Layout:
    def __init__(self, ctx, stream):
        self.ctx = ctx
        self.stream = stream
        self.pos = {t.index: i for i, t in enumerate(stream)}
        self.width = ctx.config.code_width
        self.expect = {}
        self.items = set()
        self.claimed = set()
        self.reported_lines = set()
        self._line_first = {}
        self._line_last = {}
        for t in stream:
            if t.line not in self._line_first:
                self._line_first[t.line] = t
            self._line_last[t.end_line] = t

    # Tokens and lines.

    def next(self, tok):
        i = self.pos.get(tok.index)
        if i is None or i + 1 >= len(self.stream):
            return None
        return self.stream[i + 1]

    def prev(self, tok):
        i = self.pos.get(tok.index)
        if i is None or i == 0:
            return None
        return self.stream[i - 1]

    def first_on_line(self, tok):
        return self._line_first.get(tok.line) is tok

    def line_first(self, line):
        return self._line_first.get(line)

    def line_last(self, line):
        return self._line_last.get(line)

    def line_indent(self, line):
        t = self._line_first.get(line)
        if t is None:
            raw = self.ctx.source.line(line)
            return len(raw) - len(raw.lstrip(" "))
        return t.col

    def line_end(self, line):
        t = self._line_last.get(line)
        end = t.end_col if t is not None else 0
        return end + self.splice(line)

    def splice(self, line):
        """The width of a line-continuation backslash after a line's code."""
        t = self._line_last.get(line)
        if t is None or t.directive < 0:
            return 0
        raw = self.ctx.source.line(line).rstrip()
        return 2 if raw.endswith("\\") else 0

    def joined(self, first, last):
        """The width of the tokens from first to last, joined on one line."""
        i = self.pos.get(first.index)
        j = self.pos.get(last.index)
        if i is None or j is None:
            return 0
        total = 0
        for k in range(i, j + 1):
            t = self.stream[k]
            total += len(t.text)
            if k > i:
                p = self.stream[k - 1]
                if p.end_line == t.line:
                    total += max(t.col - p.end_col, 0)
                else:
                    total += self._canonical_gap(p, t)
        return total

    @staticmethod
    def _canonical_gap(p, t):
        if p.kind == PUNCT and p.text in OPEN_CLOSE_JOIN:
            return 0
        if t.kind == PUNCT and t.text in CLOSE_JOIN:
            return 0
        return 1

    def rest_of_line(self, tok):
        """The width of what follows a token on its line."""
        return max(self.line_end(tok.end_line) - tok.end_col, 0)

    def fits(self, first, last, start_col=None):
        start = first.col if start_col is None else start_col
        return start + self.joined(first, last) + self.rest_of_line(last) <= self.width

    def spans(self, node):
        return node.first.line != node.last.end_line

    # Expectations.

    def want(self, tok, col, rule, message):
        """A line starting with tok should start at col."""
        if tok is None or not self.first_on_line(tok):
            return
        self.expect[tok.index] = (col, rule, message)

    def claim(self, tok):
        """Mark a line start as explained, with no column to check."""
        if tok is not None:
            self.claimed.add(tok.index)

    def report(self, rule, where, message):
        self.ctx.report(rule, where, message)


@file_check
def check(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    lay = Layout(ctx, ctx.tokens)
    _layout_container(lay, ctx.tu, 0)
    for region in ctx.regions:
        level = _context_level(lay, region.context)
        rlay = Layout(ctx, region.tokens)
        for item in region.items:
            _layout_item(rlay, item, level)
        _finish(rlay)
    _finish(lay)
    _macros(ctx)


def _tokens_of(ctx, node):
    first, last = node.first.index, node.last.index
    return [t for t in ctx.lexed.code if first <= t.index <= last]


def _item_levels(ctx):
    levels = getattr(ctx, "item_levels", None)
    if levels is None:
        levels = {}
        ctx.item_levels = levels
    return levels


def _context_level(lay, context):
    level = _item_levels(lay.ctx).get(id(context))
    if level is not None:
        return level
    if isinstance(context, (cst.TranslationUnit, cst.Linkage)):
        return 0
    return lay.line_indent(context.first.line) // 4 + 1


def _finish(lay):
    ctx = lay.ctx
    for t in lay.stream:
        if not lay.first_on_line(t):
            continue
        if _tabbed(lay, t):
            continue
        if t.index in lay.expect:
            col, rule, message = lay.expect[t.index]
            if t.col != col and t.line not in lay.reported_lines:
                lay.reported_lines.add(t.line)
                ctx.report(rule, t, f"{message}: column {col + 1}, not {t.col + 1}")
            continue
        if t.index in lay.items or t.index in lay.claimed:
            continue
        if t.line in lay.reported_lines:
            continue
        prev = lay.prev(t)
        if prev is None:
            continue
        lay.reported_lines.add(t.line)
        if prev.kind == PUNCT and prev.text in BINARY_PREC or prev.text in (
            "=", "+=", "-=", "*=", "/=", "%=", "&=", "|=", "^=", "<<=", ">>=", "?", ":"
        ):
            ctx.report(BREAK, t, f"the line breaks after '{prev.text}': an expression breaks "
                       "before an operator, which starts the continuation line")
        else:
            ctx.report(BREAK, t, f"a line break after '{prev.text}', where the rules never put "
                       "one")


# Items and their indentation.

def _items_of(container):
    if isinstance(container, (cst.TranslationUnit, cst.Linkage, cst.Block)):
        return container.items
    if isinstance(container, cst.StructSpec):
        return container.members
    return []


def _layout_container(lay, container, level):
    _item_levels(lay.ctx)[id(container)] = level
    for item in _items_of(container):
        _layout_item(lay, item, level)
    _declaration_lists(lay, _items_of(container))


def _tabbed(lay, tok):
    """Whether a line is indented with tabs, which the tab rule reports."""
    raw = lay.ctx.source.line(tok.line)
    return "\t" in raw[: len(raw) - len(raw.lstrip(" \t"))]


def _check_item_start(lay, node, level, label=False):
    tok = node.first
    if not lay.first_on_line(tok):
        return
    lay.items.add(tok.index)
    if _tabbed(lay, tok):
        return
    col = 0 if label else level * 4
    if tok.col != col and tok.line not in lay.reported_lines:
        lay.reported_lines.add(tok.line)
        what = "a goto label is never indented" if label else (
            f"indentation is 4 spaces per level: this is at level {level}")
        lay.report(INDENT, tok, f"{what}: column {col + 1}, not {tok.col + 1}")


def _check_close(lay, tok, level, what="closing brace"):
    if tok is None or not lay.first_on_line(tok):
        return
    lay.items.add(tok.index)
    if _tabbed(lay, tok):
        return
    col = level * 4
    if tok.col != col and tok.line not in lay.reported_lines:
        lay.reported_lines.add(tok.line)
        lay.report(INDENT, tok, f"the {what} lines up with what it closes: column {col + 1}, not "
                   f"{tok.col + 1}")


def _layout_item(lay, item, level):
    if isinstance(item, cst.ErrorNode):
        for t in _tokens_of(lay.ctx, item):
            lay.claim(t)
        return
    if isinstance(item, cst.Label):
        _check_item_start(lay, item, level, label=True)
        if item.stmt is not None:
            _layout_item(lay, item.stmt, level)
        return
    _check_item_start(lay, item, level)
    _layout_statement(lay, item, level)


def _block(lay, block, level):
    """A block whose owner is at level."""
    _item_levels(lay.ctx)[id(block)] = level + 1
    for item in block.items:
        if isinstance(block.parent, cst.Switch) and not isinstance(
            item, (cst.Case, cst.Default)
        ):
            # Code outside a case's block: the switch rule reports it.
            for t in _tokens_of(lay.ctx, item):
                lay.claim(t)
            continue
        _layout_item(lay, item, level + 1)
    _declaration_lists(lay, block.items)
    _check_close(lay, block.rb, level)


def _body(lay, body, level):
    if body is None:
        return
    if isinstance(body, cst.Block):
        _block(lay, body, level)
    else:
        # A blockless body, which the layout rules report: lay it out one
        # level in all the same.
        _layout_item(lay, body, level + 1)


def _layout_statement(lay, node, level):
    if isinstance(node, cst.FunctionDef):
        _specs(lay, node.specs, level)
        _attribute_line(lay, node.specs)
        _declarator(lay, node.declarator, level, node)
        _block(lay, node.body, level)
    elif isinstance(node, cst.Declaration):
        _specs(lay, node.specs, level)
        _attribute_line(lay, node.specs)
        _declarators(lay, node)
        for d in node.declarators:
            _declarator(lay, d.declarator, level, node)
            if d.init is not None:
                _expression(lay, d.init, d.init.first.col, node)
            if d.width is not None:
                _expression(lay, d.width, d.width.first.col, node)
    elif isinstance(node, cst.Block):
        _block(lay, node, level)
    elif isinstance(node, cst.If):
        _condition(lay, node, node.cond, node.lp)
        _body(lay, node.then, level)
        if node.other is not None:
            if isinstance(node.other, cst.If):
                lay.items.add(node.other.first.index)
                _layout_statement(lay, node.other, level)
            else:
                _body(lay, node.other, level)
    elif isinstance(node, (cst.While, cst.Switch)):
        _condition(lay, node, node.cond, node.lp)
        _body(lay, node.body, level)
    elif isinstance(node, cst.DoWhile):
        _body(lay, node.body, level)
        _condition(lay, node, node.cond, node.lp)
    elif isinstance(node, cst.For):
        _for(lay, node, level)
        _body(lay, node.body, level)
    elif isinstance(node, (cst.Case, cst.Default)):
        if isinstance(node, cst.Case):
            _expression(lay, node.value, node.value.first.col, node)
        if node.stmt is not None:
            if isinstance(node.stmt, (cst.Case, cst.Default)):
                # Labels that share a body stack at one level.
                _layout_item(lay, node.stmt, level)
            elif isinstance(node.stmt, cst.Block):
                if node.stmt.lb.line == node.colon.line:
                    _block(lay, node.stmt, level)
                else:
                    _layout_item(lay, node.stmt, level)
            else:
                _layout_item(lay, node.stmt, level + 1)
    elif isinstance(node, cst.Return):
        if node.value is not None:
            _expression(lay, node.value, node.value.first.col, node)
    elif isinstance(node, cst.ExprStmt):
        _expression(lay, node.expr, node.expr.first.col, node)
    elif isinstance(node, cst.Goto):
        pass
    elif isinstance(node, cst.MacroStmt):
        _expression(lay, node.call, node.call.first.col, node)
        _body(lay, node.body, level)
    elif isinstance(node, cst.MacroDecl):
        _expression(lay, node.call, node.call.first.col, node)
    elif isinstance(node, cst.StaticAssert):
        _arguments(lay, node, node.kw, node.lp, node.args, node.rp, node, "static assertion")
    elif isinstance(node, (cst.AsmStmt, cst.FileAsm)):
        stmt = node.stmt if isinstance(node, cst.FileAsm) else node
        _asm(lay, stmt, level)
    elif isinstance(node, cst.Linkage):
        if node.lb is not None:
            _layout_container(lay, node, 0)
            _check_close(lay, node.rb, 0)
        else:
            for item in node.items:
                _layout_statement(lay, item, level)
    elif isinstance(node, cst.ErrorNode):
        for t in _tokens_of(lay.ctx, node):
            lay.claim(t)


def _declarators(lay, node):
    """A declaration too long for its line, with nowhere else to break,
    breaks after its type, its declarator one level in; and its further
    declarators, after a comma, line up with the first, as many on each line
    as fit."""
    decls = [d for d in node.declarators if d is not None]
    if not decls or node.specs is None or not node.specs.items:
        return
    first = decls[0].first
    if lay.first_on_line(first) and node.specs.last.end_line != first.line:
        nowhere_else = all(
            (d.init is None or _unbreakable(d.init)) and not _declares_function(d.declarator)
            for d in decls
        )
        end = node.semi if node.semi is not None else node.last
        if not nowhere_else:
            pass
        elif lay.fits(node.first, end, node.first.col):
            lay.claim(first)
            lay.report(DECLARATION, first, "the declaration fits on one line, so it does not "
                       "break after its type")
        else:
            base = lay.line_indent(node.first.line)
            lay.want(first, base + 4, DECLARATION, "a declaration that breaks after its type "
                     "puts its declarator one level in")
    for d in decls[1:]:
        t = d.first
        if lay.first_on_line(t):
            lay.want(t, first.col, DECLARATION, "a declaration's further declarators line up "
                     "with its first")
    _check_declarator_packing(lay, decls, first)


def _check_declarator_packing(lay, decls, first):
    """A declaration's declarators go the same number to each line, the last
    line taking those left over, the most that fit on every line."""
    if len(decls) < 2:
        return
    rows = _item_rows(decls)
    if len(rows) < 2:
        return
    if _uneven(lay, rows, lambda k: decls[k].first, DECLARATION, "declarators"):
        return
    if any(lay.spans(d) for d in decls):
        return
    splice = 2 if first.directive >= 0 else 0

    def width(i, j):
        # The last declarator brings what follows the declaration on its line.
        end = lay.rest_of_line(decls[-1].last) if j == len(decls) - 1 else 1 + splice
        return first.col + lay.joined(decls[i].first, decls[j].last) + end

    most = _most_per_line(lay, len(decls), width)
    if most > len(rows[0]):
        tok = decls[rows[1][0]].first
        if tok.line not in lay.reported_lines:
            lay.reported_lines.add(tok.line)
            lay.report(DECLARATION, tok, f"{_count(most, 'declarators')} fit on every line, so "
                       f"every line but the last holds {most}")


def _unbreakable(e):
    """Whether an initialiser cannot break itself: a name or a literal, bare
    or in parentheses, cast, or under a unary operator."""
    while isinstance(e, (cst.Paren, cst.Cast, cst.Unary)):
        e = e.expr if isinstance(e, cst.Paren) else e.operand
    if isinstance(e, cst.StringLit):
        return len(e.pieces) == 1
    return isinstance(e, (cst.Name, cst.Literal))


def _declares_function(d):
    while d is not None:
        if any(isinstance(s, cst.FuncSuffix) for s in d.suffixes):
            return True
        d = d.inner
    return False


def _one_per_line(lay, params, what):
    """A wrapped signature's parameters, each on a line of its own."""
    for p in params[1:]:
        if not lay.first_on_line(p.first) and p.first.line not in lay.reported_lines:
            lay.reported_lines.add(p.first.line)
            lay.report(CALL_LAYOUT, p.first, f"a wrapped {what} puts each parameter on a line "
                       "of its own")
            return


def _attribute_line(lay, specs):
    """A declaration too long for one line with its leading attributes may
    put them on a line of their own above it, at its indentation."""
    leading = []
    for item in specs.items:
        if item.category != "attribute":
            break
        leading.append(item)
    if not leading:
        return
    first = leading[0].first
    last = leading[-1].last
    rest = lay.next(last)
    if rest is None or not lay.first_on_line(rest):
        return
    width = first.col + lay.joined(first, last) + 1 + lay.line_end(rest.line) - rest.col
    if width <= lay.width:
        lay.claim(rest)
        lay.report(BREAK, rest, "the declaration fits on one line with its attributes, so they "
                   "share its line")
        return
    lay.want(rest, first.col, INDENT, "a declaration below its attributes starts at their "
             "indentation")


def _specs(lay, specs, level):
    for item in specs.items:
        node = item.node
        if isinstance(node, cst.Attribute):
            _bracketed(lay, node, specs)
        if isinstance(node, cst.StructSpec) and node.lb is not None:
            _layout_container(lay, node, level + 1)
            _check_close(lay, node.rb, level)
        elif isinstance(node, cst.EnumSpec) and node.lb is not None:
            for e in node.enumerators:
                _check_item_start(lay, e, level + 1)
                if e.value is not None:
                    _expression(lay, e.value, e.value.first.col, e)
            _check_close(lay, node.rb, level)


def _declarator(lay, d, level, owner):
    if d is None:
        return
    for attr in d.attrs + ([d.asm_label] if d.asm_label is not None else []):
        _bracketed(lay, attr, owner)
    for s in d.suffixes:
        if isinstance(s, cst.FuncSuffix):
            _signature(lay, d, s, owner)
        elif isinstance(s, cst.ArraySuffix) and s.size is not None:
            _expression(lay, s.size, s.size.first.col, owner)
    if d.inner is not None:
        _declarator(lay, d.inner, level, owner)


def _bracketed(lay, attr, owner):
    """An attribute or an asm label that wraps, laid out like a call."""
    toks = _tokens_between(lay, attr.first, attr.last)
    if len(toks) < 2 or attr.first.line == attr.last.end_line:
        return
    lp = next((t for t in toks if t.is_punct("(")), None)
    if lp is None:
        return
    rp = attr.last
    base = lay.line_indent(owner.first.line)
    depth = 0
    for t in toks:
        if t is lp:
            depth = 1
            continue
        if depth == 0:
            continue
        if lay.first_on_line(t):
            if t is rp:
                lay.want(t, base, CALL_LAYOUT, "a wrapped attribute's or label's closing "
                         "parenthesis lines up with the start of its declaration")
            else:
                prev = lay.prev(t)
                if prev is lp or (prev is not None and prev.text == "," and depth == 1):
                    lay.want(t, base + 4, CALL_LAYOUT, "a wrapped attribute's or label's "
                             "contents are indented one level")
                else:
                    lay.claim(t)
        if t.is_punct("(", "[", "{"):
            depth += 1
        elif t.is_punct(")", "]", "}"):
            depth -= 1


# Expressions.

def _chain(node):
    """The operands and operators of a run of binary operators that bind
    alike, at the top of an expression."""
    prec = BINARY_PREC[node.op.text]
    parts = []
    ops = []

    def walk(n):
        if isinstance(n, cst.Binary) and BINARY_PREC[n.op.text] == prec:
            walk(n.left)
            ops.append(n.op)
            walk(n.right)
        else:
            parts.append(n)

    walk(node)
    return parts, ops


def _hang(lay, op, base, what):
    """A continuation line that starts with a hanging operator."""
    if not lay.first_on_line(op):
        return
    after = lay.next(op)
    col = base - len(op.text) - 1
    if after is not None and after.line == op.line:
        col = base - (after.col - op.col)
    lay.want(op, col, HANG, f"what follows the hanging '{op.text}' lines up with {what} at "
             f"column {base + 1}, so the operator starts")


def _expression(lay, e, base, owner, what="the start of the expression"):
    if e is None:
        return
    if isinstance(e, cst.Binary):
        parts, ops = _chain(e)
        for op in ops:
            _hang(lay, op, base, what)
        for p in parts:
            _part(lay, p, owner)
        _check_loosest(lay, e, parts, ops, base)
    elif isinstance(e, cst.Cond):
        for op in (e.q, e.colon):
            _hang(lay, op, base, what)
        for p in (e.cond, e.then, e.other):
            if p is not None:
                _part(lay, p, owner)
        _check_ternary(lay, e)
    elif isinstance(e, cst.Assign):
        if lay.first_on_line(e.op):
            lay.claim(e.op)
            lay.report(BREAK, e.op, "an assignment's right-hand side follows its operator on "
                       "the same line")
        _expression(lay, e.left, base, owner)
        right = e.right
        _expression(lay, right, right.first.col, owner,
                    "the start of the assignment's right-hand side")
    elif isinstance(e, cst.Paren):
        _expression(lay, e.expr, e.lp.col + 1, owner, "the inside of the parenthesis")
        if lay.first_on_line(e.rp):
            lay.claim(e.rp)
            lay.report(BREAK, e.rp, "a closing parenthesis goes on the line of what it closes")
    elif isinstance(e, (cst.Cast,)):
        _expression(lay, e.operand, base, owner, what)
    elif isinstance(e, cst.Unary):
        _expression(lay, e.operand, base, owner, what)
    elif isinstance(e, (cst.PostIncDec,)):
        _expression(lay, e.operand, base, owner, what)
    elif isinstance(e, cst.Member):
        _expression(lay, e.base, base, owner, what)
    elif isinstance(e, cst.Call):
        _expression(lay, e.callee, base, owner, what)
        _call(lay, e, owner)
    elif isinstance(e, cst.Index):
        _expression(lay, e.base, base, owner, what)
        _subscript(lay, e, owner)
    elif isinstance(e, cst.StringLit):
        _string(lay, e, owner)
    elif isinstance(e, cst.InitList):
        _list(lay, e, owner)
    elif isinstance(e, cst.CompoundLit):
        _list(lay, e.init, owner)
    elif isinstance(e, cst.StmtExpr):
        level = lay.line_indent(e.lp.line) // 4
        _block(lay, e.block, level)
    elif isinstance(e, cst.CommaExpr):
        for item in e.items:
            if lay.first_on_line(item.first):
                lay.want(item.first, e.items[0].first.col, CALL_LAYOUT,
                         "a run of comma-separated items continues under its first item")
            _expression(lay, item, item.first.col, owner)
    elif isinstance(e, cst.Generic):
        _arguments(lay, e, e.kw, e.lp, [e.control] + [a.value for a in e.assocs], e.rp, owner,
                   "generic selection")
    elif isinstance(e, cst.SizeofType):
        pass


def _part(lay, p, owner):
    """A part of an expression, whose own continuations go 4 columns past
    its start."""
    start = p.first.col
    _expression(lay, p, start + 4, owner, "4 columns past the start of its part")


def _owner_first_line(owner):
    return owner.first.line


def _check_loosest(lay, e, parts, ops, base):
    """Breaks come first at the loosest operator, and inside a part only
    where that part alone does not fit."""
    broken_top = [op for op in ops if lay.first_on_line(op)]
    for p in parts:
        if not lay.spans(p) or isinstance(p, (cst.Call, cst.Paren, cst.StringLit, cst.InitList,
                                              cst.CompoundLit, cst.StmtExpr)):
            continue
        if not _breaks_inside(lay, p):
            continue
        if not broken_top and not lay.fits(p.first, p.last):
            continue
        if lay.fits(p.first, p.last):
            inner = _first_break(lay, p)
            if inner is not None and inner.line not in lay.reported_lines:
                lay.report(LOOSEST, inner, "this part of the expression fits on its line, so it "
                           "does not break: the expression breaks at its loosest operator")
                lay.reported_lines.add(inner.line)
    _check_pack(lay, e, parts, ops, base)


def _breaks_inside(lay, p):
    return any(lay.first_on_line(t) for t in _tokens_between(lay, p.first, p.last)[1:])


def _first_break(lay, p):
    for t in _tokens_between(lay, p.first, p.last)[1:]:
        if lay.first_on_line(t):
            return t
    return None


def _tokens_between(lay, first, last):
    i = lay.pos.get(first.index)
    j = lay.pos.get(last.index)
    if i is None or j is None:
        return []
    return lay.stream[i : j + 1]


# Items spread over lines: the terms of operators that bind alike, a call's
# arguments, a declaration's declarators, and an asm operand section's
# operands go the same number to each line, the most that fit on every line,
# the last line taking those left over.

def _item_rows(items):
    """The items as the lines that hold them, each item counting on the line
    where it starts."""
    rows = []
    for k, item in enumerate(items):
        if rows and items[rows[-1][0]].first.line == item.first.line:
            rows[-1].append(k)
        else:
            rows.append([k])
    return rows


def _count(n, noun):
    return f"{n} {noun}" if n != 1 else f"1 {noun[:-1]}"


def _uneven(lay, rows, anchor, rule, noun):
    """Every line holds as many items as the first, but for the last, which
    holds those left over: reports the first line that does not."""
    n = len(rows[0])
    for r, row in enumerate(rows[1:], 1):
        if len(row) == n or (r == len(rows) - 1 and len(row) < n):
            continue
        tok = anchor(row[0])
        if tok.line not in lay.reported_lines:
            lay.reported_lines.add(tok.line)
            lay.report(rule, tok, f"the first line holds {_count(n, noun)}, so every line but "
                       f"the last holds as many, and the last no more: this one holds "
                       f"{len(row)}")
        return True
    return False


def _most_per_line(lay, count, width):
    """The most items that every line can hold, grouped from the first, where
    width(i, j) is that of a line holding items i to j."""
    for m in range(count, 0, -1):
        if all(width(i, min(i + m, count) - 1) <= lay.width for i in range(0, count, m)):
            return m
    return 1


def _check_pack(lay, e, parts, ops, base):
    """The terms of operators that bind alike go the same number to each
    line, the last line taking those left over, and where the expression
    does not fit on one line, the most that fit on every line."""
    if not lay.spans(e):
        return
    rows = _item_rows(parts)
    if len(rows) < 2:
        return
    if _uneven(lay, rows, lambda k: ops[k - 1], PACK, "terms"):
        return
    if lay.fits(e.first, e.last):
        # An expression that fits may break earlier where that reads
        # better, as evenly.
        return
    if any(lay.spans(p) for p in parts):
        return
    first = parts[0].first.col
    splice = 2 if e.first.directive >= 0 else 0

    def width(i, j):
        start = first if i == 0 else base
        # The last term brings what follows the expression on its line.
        end = lay.rest_of_line(parts[-1].last) if j == len(parts) - 1 else splice
        return start + lay.joined(parts[i].first, parts[j].last) + end

    most = _most_per_line(lay, len(parts), width)
    if most > len(rows[0]):
        op = ops[rows[1][0] - 1]
        if op.line not in lay.reported_lines:
            lay.reported_lines.add(op.line)
            lay.report(PACK, op, f"{_count(most, 'terms')} of operators that bind alike fit on "
                       f"every line, so every line but the last holds {most}")


def _text(lay, node, limit=30):
    toks = _tokens_between(lay, node.first, node.last)
    out = []
    prev = None
    for t in toks:
        if prev is not None and (t.line != prev.end_line or t.col > prev.end_col):
            if lay._canonical_gap(prev, t) or t.line == prev.end_line:
                out.append(" ")
        out.append(t.text)
        prev = t
    text = "".join(out)
    if len(text) > limit:
        text = text[: limit - 3] + "..."
    return text


def _check_ternary(lay, e):
    q_broken = lay.first_on_line(e.q)
    c_broken = lay.first_on_line(e.colon)
    if lay.spans(e) and q_broken != c_broken:
        which = "?" if not q_broken else ":"
        tok = e.q if not q_broken else e.colon
        lay.report(TERNARY_BOTH, tok, f"a ?: too long for its line breaks before both its ? and "
                   f"its :, so '{which}' starts a line too")
    for branch in (e.then, e.other):
        # GNU's a ?: b leaves the first branch out, and a nested ?: is reported
        # as one.
        if branch is not None and not isinstance(branch, cst.Cond) and lay.spans(branch):
            lay.report(TERNARY_BRANCH, branch, "a ?: whose branch breaks over lines is written as "
                       "if and else")
            break
    top = _outermost_cond(e)
    links = _one_value_chain(lay, top)
    if top is e:
        if links:
            lay.report(TERNARY_SWITCH, e, "a chain of ?: that compares one value with several "
                       "constants is written as a switch")
    elif not (links and e in links):
        lay.report(TERNARY_NESTED, e, "a ?: is never nested in another, at any depth, chains "
                   "included: write if and else")


def _outermost_cond(e):
    """The outermost ?: of the expression a ?: sits in, which is the ?:
    itself where it is nested in none."""
    top = e
    node = e.parent
    while node is not None and not isinstance(node, cst.Stmt):
        if isinstance(node, cst.Cond):
            top = node
        node = node.parent
    return top


def _one_value_chain(lay, e):
    """The links of a chain of ?: that compares one value with constants,
    or None."""
    links = []
    node = e
    while isinstance(node, cst.Cond):
        links.append(node)
        node = node.other
        while isinstance(node, cst.Paren):
            node = node.expr
    if len(links) < 2:
        return None
    subjects = set()
    for link in links:
        cond = link.cond
        while isinstance(cond, cst.Paren):
            cond = cond.expr
        if not (isinstance(cond, cst.Binary) and cond.op.text == "=="):
            return None
        if not _is_constant(cond.right):
            return None
        subjects.add(_text(lay, cond.left, 200))
    return links if len(subjects) == 1 else None


def _is_constant(node):
    while isinstance(node, (cst.Paren, cst.Cast)):
        node = node.expr if isinstance(node, cst.Paren) else node.operand
    if isinstance(node, cst.Literal):
        return True
    if isinstance(node, cst.Unary) and node.op.text == "-":
        return _is_constant(node.operand)
    if isinstance(node, cst.Name):
        name = node.tok.text
        return name.isupper() or name.upper() == name
    return False


def _condition(lay, stmt, cond, lp):
    if cond is None:
        return
    if cond.first.line != lp.line:
        lay.claim(cond.first)
        lay.report(BREAK, cond.first, "a condition starts just inside its parenthesis")
    _expression(lay, cond, lp.col + 1, stmt, "the inside of the parenthesis")
    _no_wrapped_calls(lay, cond, f"the header of '{stmt.first.text}'")


def _no_wrapped_calls(lay, node, where):
    for n in node.walk():
        if isinstance(n, cst.Call) and _call_wrapped(lay, n):
            lay.report(CALL_HEADER, n, f"a call never wraps inside {where}: put its result in a "
                       "local before the statement")


def _call_wrapped(lay, call):
    if call.rp.line != call.lp.line:
        return True
    return any(a is not None and a.first.line != call.lp.line for a in call.args)


# Calls and signatures.

def _call(lay, call, owner):
    _arguments(lay, call, call.callee.first, call.lp, call.args, call.rp, owner, "call")
    if _call_wrapped(lay, call):
        after = lay.next(call.rp)
        if after is not None and after.line == call.rp.line:
            tok = after
            while tok is not None and tok.line == call.rp.line and (
                tok.text in (".", "->", "[", "]", "++", "--") or tok.kind == IDENT
                and lay.prev(tok).text in (".", "->")
            ):
                tok = lay.next(tok)
            if tok is not None and tok.line == call.rp.line and tok.kind == PUNCT and (
                tok.text in BINARY_PREC or tok.text in ("?", ":")
            ):
                lay.report(CALL_EXPR, call, "a call that wraps inside a larger expression leaves a "
                           "lone ')' with a hanging operator: put its result in a local first")
        present = [a for a in call.args if a is not None]
        for a in present:
            if _has_broken_cond(lay, a):
                lay.report(TERNARY_ARGS, a, "a ?: that breaks among a call's arguments goes into "
                           "a local before the call")
            elif _breaks_among_arguments(lay, a):
                lay.report(ARG_BREAK, a, "an argument that breaks over lines goes into a local "
                           "before the call, which takes the local instead: only a string "
                           "literal may break among a call's arguments")


def _breaks_among_arguments(lay, a):
    """Whether an argument breaks over lines as an expression does: a string,
    statements, and a template's pieces keep lines by rules of their own."""
    if isinstance(a, (cst.StmtSeq, cst.StringLit, cst.Raw)) or _template_literal(a):
        return False
    return lay.spans(a)


def _has_broken_cond(lay, node):
    for n in node.walk():
        if isinstance(n, cst.Cond) and lay.spans(n):
            return True
        if isinstance(n, cst.Call) and n is not node:
            return False
    return False


def _operand_start(node):
    """The first token of the operand a call is part of: the unary
    operators and casts before its name included."""
    n = node
    while isinstance(n.parent, (cst.Unary, cst.Cast)) and n.parent.operand is n:
        n = n.parent
    return n.first


def _call_base(lay, node, name_tok, owner):
    """The column a wrapped call's arguments go one level past, and whether
    that is its line's start, for a call on its statement's first line."""
    start = _operand_start(node) if isinstance(node, cst.Call) else name_tok
    if start.line == _owner_first_line(owner) and not _after_hanging_line(lay, start, owner):
        return lay.line_indent(start.line), True
    return start.col, False


def _after_hanging_line(lay, tok, owner):
    first = lay.line_first(tok.line)
    if first is None or first is tok or first.kind != PUNCT:
        return False
    if first.text not in BINARY_PREC and first.text not in ("?", ":"):
        return False
    # A unary operator, such as the dereference that a statement may start
    # with, opens its line rather than hanging from the one before it.
    return not any(isinstance(n, cst.Unary) and n.op is first for n in owner.walk())


def _arguments(lay, node, name_tok, lp, args, rp, owner, what):
    present = [a for a in args if a is not None]
    wrapped = rp.line != lp.line or any(a.first.line != lp.line for a in present)
    for a in present:
        _expression(lay, a, a.first.col, owner, "the start of the argument")
        if isinstance(a, cst.StmtSeq):
            _statement_argument(lay, a, lp, owner)
        elif isinstance(a, cst.Raw):
            # Pieces side by side, such as macros that build code: an
            # argument that breaks lines up its continuation with its start.
            for t in _tokens_between(lay, a.first, a.last)[1:]:
                if lay.first_on_line(t):
                    lay.want(t, a.first.col, CALL_LAYOUT, "an argument that breaks lines up its "
                             "continuation with its own start")
    if not wrapped:
        return
    base, from_line = _call_base(lay, node, name_tok, owner)
    statement_args = any(isinstance(a, cst.StmtSeq) for a in present)
    display = any(_is_display_message(a) or _template_piece(a) or _template_literal(a)
                  for a in present)
    asm_like = isinstance(node, cst.AsmStmt)
    if not statement_args and not display and not asm_like:
        if lay.fits(name_tok, rp, name_tok.col) and not _has_nested_need(lay, present):
            lay.report(CALL_FITS, node, f"this {what} fits on one line, so it is not wrapped")
    if present and present[0].first.line == lp.line:
        lay.report(CALL_LAYOUT, present[0], f"a wrapped {what} breaks after its opening "
                   "parenthesis")
        for a in present:
            lay.claim(a.first)
    else:
        for a in present:
            if lay.first_on_line(a.first) and not isinstance(a, cst.StmtSeq):
                lay.want(a.first, base + 4, CALL_LAYOUT,
                         f"a wrapped {what}'s arguments are indented one level")
    if present and present[-1].last.end_line == rp.line and not lay.first_on_line(rp):
        lay.report(CALL_LAYOUT, rp, f"a wrapped {what}'s closing parenthesis goes on a line of "
                   "its own")
    else:
        where = "the start of the line it opens on" if from_line else (
            "the start of its operand, as it opens on a continuation line")
        lay.want(rp, base, CALL_LAYOUT, f"a wrapped {what}'s closing parenthesis lines up with "
                 f"{where}")
    if not asm_like:
        if present and present[0].first.line != lp.line:
            # Where the arguments do not break after the parenthesis, which
            # is reported, how they spread over lines is moot.
            _check_arg_packing(lay, present, what, base)
        _string_arguments(lay, present)


# A conversion of printf's, scanf's, and the like, but for '%%' and a space
# flag, which reads as often as prose ("100% done").
CONVERSION_RE = re.compile(r"%(?:\d+\$)?[-+#0']*(?:\d+|\*)?(?:\.(?:\d+|\*))?"
                           r"(?:hh|h|ll|l|j|z|t|L|q)?[diouxXeEfFgGaAcspnbB[]")
# The <inttypes.h> macros that give a conversion's length and type.
CONVERSION_MACRO_RE = re.compile(r"(?:PRI|SCN)[a-zA-Z0-9]+$")


def is_format_string(node):
    """Whether a string is a format string, as printf, scanf, and the like
    take one: whether its literals hold a conversion, or it pastes in one of
    the <inttypes.h> macros, whatever the function that takes it."""
    if not isinstance(node, cst.StringLit):
        return False
    for p in node.pieces:
        if isinstance(p, cst.Node):
            if CONVERSION_MACRO_RE.match(p.first.text):
                return True
            continue
        body = p.text[p.text.index('"') + 1:-1].replace("%%", "")
        if CONVERSION_RE.search(body):
            return True
    return False


def _string_arguments(lay, args):
    """A string over several lines starts a line of its own among a call's
    arguments, and the arguments after it start another."""
    for i, a in enumerate(args):
        if not isinstance(a, cst.StringLit) or not lay.spans(a):
            continue
        if not lay.first_on_line(a.first):
            lay.report(STRING_ARG, a.first, "a string over several lines starts a line of its "
                       "own among a call's arguments")
        if i + 1 < len(args) and not lay.first_on_line(args[i + 1].first):
            lay.report(STRING_ARG, args[i + 1].first, "the arguments after a string over "
                       "several lines start a line of their own")


def _has_nested_need(lay, args):
    """Whether an argument must keep its own lines, whatever the width."""
    for a in args:
        for n in a.walk():
            if isinstance(n, cst.StmtSeq):
                return True
            if isinstance(n, cst.StringLit) and _is_display_message(n):
                return True
    return False


def _check_arg_packing(lay, args, what, base):
    """A wrapped call's arguments go the same number to each line, the last
    line taking those left over, the most that fit on every line: but for a
    call that takes statements or the pieces of a template, which keep lines
    of their own. A string that takes its lines alone, one over several lines
    or one that leaves no room on its line for the argument after it, parts
    the arguments before it from those after it, which spread each among
    themselves."""
    if len(args) < 2:
        return
    for a in args:
        if isinstance(a, cst.StmtSeq) or _template_literal(a):
            return
    group = []
    reported = False

    def close():
        nonlocal group, reported
        if not reported:
            _check_arg_group(lay, args, group, what, base)
        group = []
        reported = False

    for k in range(len(args)):
        if _string_alone(lay, args, k, base):
            close()
        elif is_format_string(args[k]) and k + 1 < len(args):
            # The arguments before a format string may share its line, and
            # those after it start the next.
            group.append(k)
            close()
            if args[k + 1].first.line == args[k].last.end_line:
                lay.report(FORMAT_ARG, args[k + 1].first, "nothing follows a format string on "
                           "its line in a wrapped call: the arguments after it start the next "
                           "line, spreading evenly among themselves")
                # How the arguments after it spread is moot until they move.
                reported = True
        else:
            group.append(k)
    close()


def _string_alone(lay, args, k, base):
    """Whether a call's argument is a string that takes its lines alone: one
    over several lines, or one that starts its line and leaves no room on it
    for the argument after it."""
    a = args[k]
    if not isinstance(a, cst.StringLit):
        return False
    if lay.spans(a) or _is_display_message(a):
        return True
    if is_format_string(a):
        # A format string on one line has a rule of its own.
        return False
    if k + 1 == len(args) or not lay.first_on_line(a.first):
        return False
    comma = 1 if k + 2 < len(args) else 0
    splice = 2 if a.first.directive >= 0 else 0
    return base + 4 + lay.joined(a.first, args[k + 1].last) + comma + splice > lay.width


def _check_arg_group(lay, args, ks, what, base):
    """The arguments ks of a call, which no string that takes its lines alone
    parts, go the same number to each line, the most that fit on every line."""
    items = [args[k] for k in ks]
    if len(items) < 2:
        return
    rows = _item_rows(items)
    if len(rows) < 2:
        return
    if _uneven(lay, rows, lambda i: items[i].first, CALL_LAYOUT, "arguments"):
        return
    if any(lay.spans(a) for a in items):
        return
    start = base + 4
    splice = 2 if items[0].first.directive >= 0 else 0

    def width(i, j):
        comma = 1 if ks[j] < len(args) - 1 else 0
        return start + lay.joined(items[i].first, items[j].last) + comma + splice

    most = _most_per_line(lay, len(items), width)
    if most > len(rows[0]):
        tok = items[rows[1][0]].first
        if tok.line not in lay.reported_lines:
            lay.reported_lines.add(tok.line)
            lay.report(CALL_LAYOUT, tok, f"{_count(most, 'arguments')} fit on every line, so "
                       f"every line but the last holds {most}: a wrapped {what} spreads its "
                       "arguments evenly, the most that fit on every line")


def _signature(lay, d, fs, owner):
    present = [p for p in fs.params]
    wrapped = fs.rp.line != fs.lp.line or any(p.first.line != fs.lp.line for p in present)
    if not wrapped:
        return
    name = d.name or d.first
    start = owner.first
    after = lay.next(fs.rp)
    # Whether a signature that would fit on one line is wrapped anyway, one
    # parameter to a line, is a judgement left to its author.
    base = lay.line_indent(start.line)
    if present and present[0].first.line == fs.lp.line:
        lay.report(CALL_LAYOUT, present[0], "a wrapped signature breaks after its opening "
                   "parenthesis")
        for p in present:
            lay.claim(p.first)
    else:
        for p in present:
            if lay.first_on_line(p.first):
                lay.want(p.first, base + 4, CALL_LAYOUT,
                         "a wrapped signature's parameters are indented one level")
    if present and present[-1].last.end_line == fs.rp.line and not lay.first_on_line(fs.rp):
        lay.report(CALL_LAYOUT, fs.rp, "a wrapped signature's closing parenthesis goes on a line "
                   "of its own")
    else:
        lay.want(fs.rp, base, CALL_LAYOUT, "a wrapped signature's closing parenthesis lines up "
                 "with the start of its declaration")
    _one_per_line(lay, present, "signature")
    for p in present:
        if isinstance(p, cst.Param):
            _param_suffixes(lay, p.declarator, p)
    _ = name, after


def _param_suffixes(lay, d, param):
    """A parameter that is a function pointer, whose own parameters wrap
    as a signature's do, from the parameter's start."""
    while d is not None:
        for s in d.suffixes:
            if isinstance(s, cst.FuncSuffix):
                _nested_signature(lay, s, param.first)
        d = d.inner


def _nested_signature(lay, fs, start):
    params = list(fs.params)
    if fs.rp.line == fs.lp.line and all(p.first.line == fs.lp.line for p in params):
        return
    base = start.col
    if params and params[0].first.line == fs.lp.line:
        lay.report(CALL_LAYOUT, params[0], "a wrapped parameter list breaks after its opening "
                   "parenthesis")
        for p in params:
            lay.claim(p.first)
    else:
        for p in params:
            if lay.first_on_line(p.first):
                lay.want(p.first, base + 4, CALL_LAYOUT, "a wrapped parameter list's parameters "
                         "are indented one level")
    if params and params[-1].last.end_line == fs.rp.line and not lay.first_on_line(fs.rp):
        lay.report(CALL_LAYOUT, fs.rp, "a wrapped parameter list's closing parenthesis goes on a "
                   "line of its own")
    else:
        lay.want(fs.rp, base, CALL_LAYOUT, "a wrapped parameter list's closing parenthesis lines "
                 "up with the start of its parameter")
    _one_per_line(lay, params, "parameter list")


def _statement_argument(lay, seq, lp, owner):
    first = seq.first
    if not lay.first_on_line(first):
        lay.report(STATEMENT_ARGS, first, "a macro argument that is statements starts on a line of "
                   "its own")
    base = None
    for item in seq.items:
        if not lay.first_on_line(item.first):
            if item is not seq.items[0]:
                lay.report(STATEMENT_ARGS, item, "a macro argument that is statements has one "
                           "statement to a line")
            continue
        if base is None:
            base = item.first.col
        lay.items.add(item.first.index)
        if item.first.col != base:
            lay.report(INDENT, item, "the statements of a macro argument line up")
        _layout_statement(lay, item, base // 4)


def _for(lay, node, level):
    lp = node.lp
    inside = lp.col + 1
    parts = []
    if node.init is not None:
        parts.append(node.init)
    if node.cond is not None:
        parts.append(node.cond)
    if node.step is not None:
        parts.append(node.step)
    spans = node.rp.line != lp.line
    for p in parts:
        if isinstance(p, cst.Declaration):
            _specs(lay, p.specs, level)
            for d in p.declarators:
                if d.init is not None:
                    _expression(lay, d.init, d.init.first.col, node)
        else:
            _expression(lay, p, p.first.col, node)
        if lay.first_on_line(p.first):
            prev = lay.prev(p.first)
            if prev is not None and prev.text != ";":
                lay.claim(p.first)
                lay.report(FOR_HEADER, p.first, "a for header breaks after its semicolons")
            else:
                lay.want(p.first, inside, FOR_HEADER, "a for header's continuation lines line up "
                         "just inside its parenthesis")
    _no_wrapped_calls(lay, node.init, "the header of 'for'") if node.init else None
    for p in (node.cond, node.step):
        if p is not None:
            _no_wrapped_calls(lay, p, "the header of 'for'")
    if spans:
        _check_for_packing(lay, node, parts)


def _check_for_packing(lay, node, parts):
    """A for header's parts go the same number to each line, the last line
    taking those left over, the most that fit on every line."""
    rows = _item_rows(parts)
    if len(rows) < 2:
        return
    if _uneven(lay, rows, lambda k: parts[k].first, FOR_HEADER, "parts"):
        return
    if any(lay.spans(p) for p in parts):
        return
    inside = node.lp.end_col

    def width(i, j):
        start = parts[0].first.col if i == 0 else inside
        last = parts[j].last
        if j < len(parts) - 1:
            # The semicolon that ends the part.
            if last.text != ";":
                last = lay.next(last)
            return start + lay.joined(parts[i].first, last)
        return start + lay.joined(parts[i].first, last) + lay.rest_of_line(last)

    most = _most_per_line(lay, len(parts), width)
    if most > len(rows[0]):
        tok = parts[rows[1][0]].first
        if tok.line not in lay.reported_lines:
            lay.reported_lines.add(tok.line)
            lay.report(FOR_HEADER, tok, f"{_count(most, 'parts')} of the for header fit on every "
                       f"line, so every line but the last holds {most}")


def _subscript(lay, e, owner):
    index = e.index
    if index is None:
        return
    if not (lay.spans(e) and (index.first.line != e.lb.line or e.rb.line != e.lb.line)):
        _expression(lay, index, index.first.col, owner)
        return
    base = lay.line_indent(e.lb.line)
    if index.first.line == e.lb.line:
        lay.report(SUBSCRIPT, index, "a subscript too long for its line breaks after its '['")
    else:
        lay.want(index.first, base + 4, SUBSCRIPT, "a broken subscript's index is one level in")
    if not lay.first_on_line(e.rb):
        lay.report(SUBSCRIPT, e.rb, "a broken subscript's ']' goes on a line of its own")
    else:
        lay.want(e.rb, base, SUBSCRIPT, "a broken subscript's ']' lines up with the start of its "
                 "line")
    if lay.fits(e.base.first, e.rb, e.base.first.col):
        lay.report(SUBSCRIPT, e.lb, "this subscript fits on its line, so it does not break")
    _expression(lay, index, index.first.col, owner)


# Strings.

def _pieces(s):
    return [p for p in s.pieces]


def _is_display_message(node):
    if not isinstance(node, cst.StringLit):
        return False
    lits = [p for p in node.pieces if not isinstance(p, cst.Node)]
    if len(lits) < 2:
        return False
    # The last display line may leave the cursor at its end, as a prompt does.
    last = node.pieces[-1]
    return all(_literal_body(p).endswith("\\n") for p in lits if p is not last)


def _literal_body(tok):
    text = tok.text
    q = text.index('"')
    return text[q + 1 : -1]


def _string(lay, s, owner):
    pieces = s.pieces
    if len(pieces) < 2:
        _display_lines(lay, s)
        return
    asm = any(isinstance(a, cst.AsmStmt) for a in s.ancestors()) or _template_pieces(s)
    first = pieces[0]
    first_tok = first.first if isinstance(first, cst.Node) else first
    col = first_tok.col
    display = _is_display_message(s)
    for prev, p in zip(pieces, pieces[1:]):
        ptok = p.first if isinstance(p, cst.Node) else p
        if lay.first_on_line(ptok):
            lay.want(ptok, col, STRINGS, "the pieces of a split string line up under the first")
        if asm:
            continue
        prev_lit = not isinstance(prev, cst.Node)
        cur_lit = not isinstance(p, cst.Node)
        if not (prev_lit and cur_lit):
            continue
        a = _literal_body(prev)
        b = _literal_body(p)
        if display:
            if ptok.line == prev.end_line:
                lay.report(DISPLAY, ptok, "a message made of display lines keeps each display "
                           "line's literal on a line of its own")
            continue
        same_line = ptok.line == prev.end_line
        if same_line:
            lay.report(STRINGS, ptok, "adjacent string literals on one line are one literal")
            continue
        merged_end = prev.end_col + len(b) + (lay.rest_of_line(p) if p is pieces[-1] else 0)
        if merged_end <= lay.width:
            lay.report(STRINGS, ptok, "these adjacent literals fit on one line, so they are one "
                       "literal")
            continue
        if a.endswith(" ") or a.endswith("\\n") or a.endswith("\\t"):
            if b.startswith(" "):
                lay.report(STRINGS, ptok, "the space at a split ends the earlier piece, so the "
                           "later one does not start with another")
            continue
        if b.startswith(" "):
            lay.report(STRINGS, ptok, "the space at a split ends the earlier piece, unless that "
                       "piece is a macro")
            continue
        if a and b and a[-1].isalnum() and b[0].isalnum():
            lay.report(STRINGS, ptok, "a string is split at word boundaries, not inside a word")
    for p in pieces:
        if isinstance(p, cst.Node):
            continue
        _display_line_literal(lay, p, s, asm)


def _template_piece(node):
    return isinstance(node, cst.StringLit) and _template_pieces(node)


def _template_literal(node):
    """An argument that is a piece of an asm template: a literal ending its
    instruction with \\n\\t, or a macro that stands for instructions."""
    if isinstance(node, cst.StringLit):
        return _template_pieces(node)
    return False


def _template_pieces(s):
    """Whether a string is made of an asm template's pieces, each ending
    its instruction with \\n\\t."""
    return any(not isinstance(p, cst.Node) and _literal_body(p).endswith("\\n\\t")
               for p in s.pieces)


def _display_lines(lay, s):
    asm = any(isinstance(a, cst.AsmStmt) for a in s.ancestors()) or _template_pieces(s)
    for p in s.pieces:
        if not isinstance(p, cst.Node):
            _display_line_literal(lay, p, s, asm)


def _display_line_literal(lay, tok, s, asm):
    if asm or _in_asm_template_macro(lay, tok):
        return
    body = _literal_body(tok)
    idx = body.find("\\n")
    while idx >= 0:
        rest = body[idx + 2 :]
        stripped = rest
        while stripped.startswith("\\n") or stripped.startswith("\\r"):
            stripped = stripped[2:]
        if stripped:
            lay.report(DISPLAY, tok, "a message made of display lines keeps one display line, "
                       "ending in \\n, to each literal")
            return
        idx = body.find("\\n", idx + 2)


def _in_asm_template_macro(lay, tok):
    return "\\n\\t" in tok.text


# Brace-enclosed lists.

def _list(lay, lst, owner):
    items = lst.items
    multi = lst.rb.line != lst.lb.line
    base = lay.line_indent(lst.lb.line)
    nested = isinstance(lst.parent, cst.InitList) or (
        isinstance(lst.parent, cst.Designated) and isinstance(lst.parent.parent, cst.InitList)
    )
    if multi:
        if items and items[0].first.line == lst.lb.line:
            if nested:
                lay.report(LIST_ITEM, items[0], "a list item too long for its line breaks after "
                           "its '{'")
        for item in items:
            if lay.first_on_line(item.first):
                lay.want(item.first, base + 4, INDENT, "a brace-enclosed list's items are "
                         "indented one level")
        if items and items[-1].last.end_line == lst.rb.line and not lay.first_on_line(lst.rb):
            lay.report(LIST_ITEM, lst.rb, "a multi-line list's closing '}' goes on a line of its "
                       "own")
        else:
            lay.want(lst.rb, base, INDENT, "a brace-enclosed list's closing '}' lines up with the "
                     "start of the line it opens on")
        if items and len(lst.commas) >= len(items):
            last_comma = lst.commas[-1]
            lay.report(TRAILING_COMMA, last_comma, "the last item of a multi-line list takes no "
                       "trailing comma")
        if (
            nested and lay.fits(lst.lb, lst.rb, lst.lb.col) and not _list_needs_lines(lst)
            and not _a_row_must_break(lay, lst)
        ):
            lay.report(LIST_ITEM, lst.lb, "this list item fits on its line, so it does not break, "
                       "as no other item of its list is too long for one")
    elif nested and _a_row_breaks(lay, lst):
        lay.report(LIST_ITEM, lst.lb, "another item of this list breaks after its '{', so "
                   "every item of it breaks alike")
    for item in items:
        value = item.value if isinstance(item, cst.Designated) else item
        if value is not None:
            _expression(lay, value, value.first.col, owner)


def _rows(lst):
    """The items of a list that are lists themselves, such as a table's
    rows."""
    out = []
    for item in lst.items:
        value = item.value if isinstance(item, cst.Designated) else item
        if isinstance(value, cst.InitList):
            out.append(value)
    return out


def _a_row_must_break(lay, lst):
    """Whether another item of the list a list item sits in is too long for
    one line, which lets all of them break alike."""
    parent = lst.parent
    if isinstance(parent, cst.Designated):
        parent = parent.parent
    if not isinstance(parent, cst.InitList):
        return False
    for row in _rows(parent):
        if row is not lst and (not lay.fits(row.lb, row.rb, row.lb.col) or _list_needs_lines(row)):
            return True
    return False


def _a_row_breaks(lay, lst):
    """Whether another item of the list a list item sits in breaks over
    lines, as it must, which every item of it then does alike. A row too
    long for its line that stays on it is length.code's to report, and one
    that breaks though it fits is reported itself."""
    parent = lst.parent
    if isinstance(parent, cst.Designated):
        parent = parent.parent
    if not isinstance(parent, cst.InitList):
        return False
    return any(
        row is not lst and row.rb.line != row.lb.line
        and (not lay.fits(row.lb, row.rb, row.lb.col) or _list_needs_lines(row))
        for row in _rows(parent)
    )


def _list_needs_lines(lst):
    for n in lst.walk():
        if isinstance(n, cst.InitList) and n is not lst and n.rb.line != n.lb.line:
            return True
    return False


def _declaration_lists(lay, items):
    """Declarations in a row with the same specifiers, with no blank line
    between them, whose initialisers are lists: where one's list is over
    several lines, every other's is."""
    row = []
    for item in items:
        if _list_initialised(item) and not (row and _apart(lay, row[-1], item)):
            row.append(item)
            continue
        _check_declaration_row(lay, row)
        row = [item] if _list_initialised(item) else []
    _check_declaration_row(lay, row)


def _list_initialised(item):
    return (
        isinstance(item, cst.Declaration) and len(item.declarators) == 1
        and isinstance(item.declarators[0], cst.InitDeclarator)
        and isinstance(item.declarators[0].init, cst.InitList)
    )


def _apart(lay, before, item):
    """Whether two declarations differ in their specifiers, or have a blank
    line between them."""
    lines = range(before.end_line + 1, item.first.line)
    return _specifiers(lay, before) != _specifiers(lay, item) or any(
        not lay.ctx.source.line(n).strip() for n in lines
    )


def _specifiers(lay, decl):
    return [t.text for t in _tokens_of(lay.ctx, decl.specs)]


def _check_declaration_row(lay, row):
    lists = [d.declarators[0].init for d in row]
    if not any(lst.rb.line != lst.lb.line for lst in lists):
        return
    for lst in lists:
        if lst.rb.line == lst.lb.line:
            lay.report(DECLARATION_LISTS, lst.lb, "another declaration in this row of the same "
                       "specifiers breaks its list after its '{', so all of them do")


# Asm statements: laid out like calls, which the inline assembly rules
# check in full.

def _asm(lay, stmt, level):
    lp, rp = stmt.lp, stmt.rp
    for tok in _tokens_between(lay, lp, rp):
        if lay.first_on_line(tok):
            lay.claim(tok)
    if lay.first_on_line(rp):
        lay.claim(rp)
    _ = level


# Macros.

MACRO_LAYOUT = register("macro.layout", "Preprocessor and headers",
                        "A multi-line macro opens its do { or ({ on its #define line, its body "
                        "one level past the #define's own indentation; any other macro too long "
                        "for its line puts its body on the lines after its #define.")


def _statement_expression(node):
    from .preprocessor import statement_expression

    return statement_expression(node)


def _macro_parameters(ctx, m, indent):
    """A #define whose parameters do not fit on its line breaks them as a
    wrapped signature does: after its '(', each parameter on a line of its
    own, one level past the #define, and its ')' on a line of its own, at
    the #define's indentation."""
    lp, rp = m.param_lp, m.param_rp
    inside = [t for t in m.directive.tokens if lp.index < t.index < rp.index]
    params = []
    for k, t in enumerate(inside):
        if t.kind == IDENT:
            params.append(t)
        elif t.is_punct("...") and not (k > 0 and inside[k - 1].kind == IDENT):
            # A bare '...', where GNU's named one, as in 'args...', is part
            # of its name.
            params.append(t)
    if not params:
        return
    if params[0].line == lp.line:
        ctx.report(MACRO_LAYOUT, params[0], "a #define whose parameters wrap breaks after its "
                   "'(', as a wrapped signature does")
        return
    seen = set()
    for p in params:
        if p.line in seen:
            ctx.report(MACRO_LAYOUT, p, "a #define whose parameters wrap puts each on a line of "
                       "its own, as a wrapped signature does, never packing them")
            return
        seen.add(p.line)
        if p.col != indent + 4:
            ctx.report(MACRO_LAYOUT, p, "a wrapped #define's parameters are indented one level "
                       f"past it: column {indent + 5}, not {p.col + 1}")
            return
    if rp.line == params[-1].line:
        ctx.report(MACRO_LAYOUT, rp, "a wrapped #define's ')' goes on a line of its own")
    elif rp.col != indent:
        ctx.report(MACRO_LAYOUT, rp, "a wrapped #define's ')' lines up with its #define: column "
                   f"{indent + 1}, not {rp.col + 1}")


def _macros(ctx):
    for m in ctx.pp.macros:
        d = m.directive
        if d.end_line == d.line or not m.body:
            continue
        indent = 4 * ctx.pp.level_of(d)
        # Where the parameters wrap, the line of their ')' ends the
        # #define's header, which what opens the body follows.
        header = d.line
        if m.param_rp is not None and m.param_rp.line != m.param_lp.line:
            _macro_parameters(ctx, m, indent)
            header = m.param_rp.line
        body = ctx.macro_body(m)
        lay = Layout(ctx, list(m.body))
        first = m.body[0]
        statementish = body.form == "statements" and len(body.node.items) == 1 and isinstance(
            body.node.items[0], cst.DoWhile
        )
        stmt_expr = body.form == "expression" and _statement_expression(body.node) is not None
        toks = m.body
        # A statement expression may have __extension__ before it, which
        # public headers that build in strict modes need.
        opener = toks[1:] if toks and toks[0].text == "__extension__" else toks
        looks_statement = (
            len(toks) >= 6 and toks[0].text == "do" and toks[1].text == "{"
            and [t.text for t in toks[-5:]] == ["}", "while", "(", "0", ")"]
        ) or (len(opener) >= 4 and opener[0].text == "(" and opener[1].text == "{"
              and toks[-2].text == "}" and toks[-1].text == ")")
        if looks_statement and first.line != header:
            ctx.report(MACRO_LAYOUT, first, "a multi-line macro opens its 'do {' or '({' on "
                       "its #define line, or on that of the ')' of its wrapped parameters")
            continue
        if looks_statement and not (statementish or stmt_expr):
            # A body the parser cannot follow, such as one that takes an
            # operator as an argument: only its closing line is checked.
            close = toks[-5] if toks[0].text == "do" else toks[-2]
            if close.col != indent:
                ctx.report(INDENT, close, "a multi-line macro closes at its #define's "
                           f"indentation: column {indent + 1}, not {close.col + 1}")
            continue
        if statementish or stmt_expr:
            node = body.node.items[0] if statementish else _statement_expression(body.node)
            block = node.body if statementish else node.block
            _block(lay, block, indent // 4)
            if statementish:
                _condition(lay, node, node.cond, node.lp)
            if not statementish and lay.first_on_line(node.rp):
                lay.claim(node.rp)
            _finish(lay)
            continue
        if first.line == header:
            if body.form in ("expression", "type", "specifiers", "raw"):
                ctx.report(MACRO_LAYOUT, first, "a macro too long for its line puts its body on "
                           "the lines after its #define")
            continue
        if first.col != indent + 4:
            ctx.report(MACRO_LAYOUT, first, "a macro's body on the lines after its #define is "
                       f"indented one level past the #define: column {indent + 5}, not "
                       f"{first.col + 1}")
        if body.form == "expression":
            node = body.node
            lay.items.add(first.index)
            _expression(lay, node, node.first.col, node)
            _finish(lay)
        elif body.form == "statements":
            for item in body.node.items:
                if lay.first_on_line(item.first):
                    lay.items.add(item.first.index)
                _layout_statement(lay, item, (indent + 4) // 4)
            _finish(lay)
