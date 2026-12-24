"""Spacing within lines."""

from .. import cst
from ..cparse import Parser, match_brackets
from ..findings import register
from ..lexer import IDENT, NUMBER, PUNCT, STRING
from ..pp import names_macro
from . import file_check

S = "Spacing"

ALIGN = register("layout.alignment", "Layout and braces",
                 "Never align separate lines into columns: one space between tokens.")
KEYWORD_PAREN = register("space.keyword-paren", S,
                         "A keyword takes a space before its parenthesis, a function none, and "
                         "sizeof and its kind none, always with parentheses.")
OPERATOR = register("space.operator", S,
                    "Binary and ternary operators have a space on each side, unary ones none.")
COMMA = register("space.comma", S, "A comma takes one space after it and none before.")
INSIDE = register("space.inside", S,
                  "No spaces inside parentheses or brackets, or around member access.")
CAST = register("space.cast", S, "No space between a cast and what it casts.")
POINTER = register("space.pointer", S, "Pointers are right-aligned, as in 'struct x *ptr', "
                   "a qualifier of the pointer following its '*' with no space.")
BRACES = register("space.braces", S,
                  "Brace-enclosed lists have spaces inside their braces, a compound literal's "
                  "brace follows its type's parenthesis directly, and an opening brace follows "
                  "a space.")
SEMICOLON = register("space.semicolon", S, "No space before a semicolon, one after it in a "
                     "for statement.")
BACKSLASH = register("space.backslash", S,
                     "One space before a line-continuation backslash.")
TRAILING_COMMENT = register("space.trailing-comment", S,
                            "One space between code and a comment after it.")

SPACE_KEYWORDS = {"if", "for", "while", "switch", "return", "case", "do", "else", "goto",
                  "asm", "__asm__", "__asm", "volatile", "__volatile__", "__volatile", "inline",
                  "__inline", "__inline__", "__extension__"}
NO_SPACE_KEYWORDS = {
    "sizeof", "alignof", "_Alignof", "__alignof__", "__alignof", "alignas", "_Alignas",
    "typeof", "typeof_unqual", "__typeof__", "__typeof", "__typeof_unqual__", "static_assert",
    "_Static_assert", "_Generic", "_BitInt", "__attribute__", "__attribute", "defined",
    "_Pragma", "_Countof",
}
PAREN_REQUIRED = {"sizeof", "alignof", "_Alignof", "__alignof__", "__alignof", "defined",
                  "_Countof"}
ASM_WORDS = {"asm", "__asm__", "__asm"}

BINARY = "binary"
UNARY = "unary"
POSTFIX = "postfix"
MEMBER = "member"
CALL_OPEN = "call("
CAST_CLOSE = "cast)"
BLOCK_OPEN = "block{"
LIST_OPEN = "list{"
LIST_CLOSE = "list}"
COMPOUND_OPEN = "compound{"
STAR = "star"
STMT_SEMI = "stmt;"
FOR_SEMI = "for;"
LABEL_COLON = "label:"
COND_COLON = "cond:"
DESIGNATOR_DOT = "designator."
ASM_COLON = "asm:"
GENERIC_COLON = "generic:"
STMT_EXPR_OPEN = "stmtexpr("
FOREVER_SEMI = "forever;"


@file_check
def check(ctx):
    if not ctx.is_c:
        return
    roles = {}
    streams = []
    if ctx.tu is not None:
        _roles(ctx.tu, roles)
        streams.append(ctx.tokens)
        for region in ctx.regions:
            for item in region.items:
                _roles(item, roles)
            if region.items:
                streams.append(region.tokens)
    params = set()
    for m in ctx.pp.macros:
        names = set(m.param_names())
        params.update(t.index for t in m.body if t.kind == IDENT and t.text in names)
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is not None:
            _roles(body.node, roles, params)
    for d in ctx.lexed.directives:
        if d.name in ("if", "elif") and d.tokens:
            node = _parse_condition(d.tokens, ctx)
            if node is not None:
                _roles(node, roles)
        stream = [d.hash] + ([d.name_tok] if d.name_tok is not None else []) + d.tokens
        streams.append(stream)
    reported = set()
    for stream in streams:
        _check_stream(ctx, stream, roles, reported)
    _check_backslashes(ctx)
    _check_trailing_comments(ctx)


def _span(ctx, node):
    first = node.first.index
    last = node.last.index
    return [t for t in ctx.lexed.code if first <= t.index <= last]


def _parse_condition(tokens, ctx):
    # Assembly has no symbols of C, only its macros.
    p = Parser(tokens, getattr(ctx, "symbols", None), 0, len(tokens), match_brackets(tokens))
    try:
        node = p.parse_expression()
    except Exception:  # noqa: BLE001 - such as 'defined X', checked token by token
        return None
    if p.pos != len(tokens):
        return None
    node.set_parents()
    return node


def _roles(root, roles, params=frozenset()):
    """What each token does, from the tree. A macro's parameter may stand
    for anything, so one that reads as a cast's type or a called function
    gives those no role."""
    for node in root.walk():
        if isinstance(node, (cst.Binary, cst.Assign)):
            roles[node.op.index] = BINARY
        elif isinstance(node, cst.Cond):
            roles[node.q.index] = BINARY
            roles[node.colon.index] = COND_COLON
        elif isinstance(node, cst.Unary):
            if node.op.kind == PUNCT:
                roles[node.op.index] = UNARY
        elif isinstance(node, cst.PostIncDec):
            roles[node.op.index] = POSTFIX
        elif isinstance(node, cst.Member):
            roles[node.op.index] = MEMBER
        elif isinstance(node, cst.Call):
            if node.callee.first.index not in params:
                roles[node.lp.index] = CALL_OPEN
        elif isinstance(node, cst.FuncSuffix):
            roles[node.lp.index] = CALL_OPEN
        elif isinstance(node, cst.Cast):
            if not (node.type.first is node.type.last and node.type.first.index in params):
                roles[node.rp.index] = CAST_CLOSE
        elif isinstance(node, cst.CompoundLit):
            roles[node.init.lb.index] = COMPOUND_OPEN
        elif isinstance(node, cst.Block):
            if node.lb.index not in roles:
                roles[node.lb.index] = BLOCK_OPEN
        elif isinstance(node, cst.StmtExpr):
            roles[node.lp.index] = STMT_EXPR_OPEN
            roles[node.block.lb.index] = COMPOUND_OPEN
        elif isinstance(node, (cst.StructSpec, cst.EnumSpec, cst.Linkage)):
            if node.lb is not None:
                roles[node.lb.index] = BLOCK_OPEN
        elif isinstance(node, cst.InitList):
            roles.setdefault(node.lb.index, LIST_OPEN)
            roles[node.rb.index] = LIST_CLOSE
        elif isinstance(node, cst.Pointer):
            roles[node.star.index] = STAR
        elif isinstance(node, cst.For):
            forever = node.init is None and node.cond is None and node.step is None
            roles[node.semi1.index] = FOREVER_SEMI if forever else FOR_SEMI
            roles[node.semi2.index] = FOREVER_SEMI if forever else FOR_SEMI
            if forever:
                roles[("forever", node.semi1.index)] = node.semi1
                roles[("forever", node.semi2.index)] = node.semi1
        elif isinstance(node, (cst.Label, cst.Case, cst.Default)):
            roles[node.colon.index] = LABEL_COLON
        elif isinstance(node, cst.Designator) and node.open.text == ".":
            roles[node.open.index] = DESIGNATOR_DOT
        elif isinstance(node, cst.AsmSection):
            roles[node.colon.index] = ASM_COLON
        elif isinstance(node, cst.GenericAssoc):
            roles[node.colon.index] = GENERIC_COLON
        for name in ("semi",):
            tok = getattr(node, name, None) if name in node._fields else None
            if tok is not None and tok.index not in roles:
                roles[tok.index] = STMT_SEMI


def _gap(ctx, a, b):
    """The spaces between two tokens on one line, or None where a line
    break or a comment comes between them."""
    if a.end_line != b.line:
        return None
    between = ctx.source.text[a.end:b.start]
    if "/*" in between or "//" in between or "\\" in between:
        return None
    return len(between)


def _check_stream(ctx, stream, roles, reported):
    n = len(stream)
    for i in range(n - 1):
        a = stream[i]
        b = stream[i + 1]
        gap = _gap(ctx, a, b)
        ra = roles.get(a.index)
        rb = roles.get(b.index)
        _check_pair(ctx, stream, i, a, b, gap, ra, rb, roles, reported)


def _check_pair(ctx, stream, i, a, b, gap, ra, rb, roles, reported):
    def _report(rule, tok, message, once=None):
        # Every finding sits at the gap it is about: where a space is
        # missing, or where the extra ones start.
        key = (rule, once.index) if once is not None else None
        if key is not None:
            if key in reported:
                return
            reported.add(key)
        if tok is a or tok is b:
            ctx.report(rule, (a.end_line, a.end_col), message)
        else:
            ctx.report(rule, tok, message)

    if gap is None:
        # A line break: the space at the start of the next line is
        # indentation. A keyword that ends its line still needs checking.
        if _paren_required(a) and not b.is_punct("(") and not names_macro(ctx.lexed, stream, i):
            ctx.report(KEYWORD_PAREN, a, f"'{a.text}' is always written with parentheses")
        return
    if gap > 1 and not (a.is_punct("#") and a.directive >= 0 and _is_hash(ctx, a)):
        _report(ALIGN, b, f"{gap} spaces before '{b.text}': use one, never pad into "
                "columns")
        return
    # Keywords and their parentheses.
    if a.kind == IDENT:
        if _paren_required(a) and not b.is_punct("(") and not names_macro(ctx.lexed, stream, i):
            ctx.report(KEYWORD_PAREN, a, f"'{a.text}' is always written with parentheses")
            return
        if b.is_punct("("):
            if (a.text in NO_SPACE_KEYWORDS and (a.text != "defined" or a.directive >= 0)) or (
                a.text == "_Atomic"
            ):
                if gap != 0:
                    _report(KEYWORD_PAREN, b, f"no space between '{a.text}' and its "
                            "parenthesis")
                return
            if a.text in SPACE_KEYWORDS or (a.text in ("goto",)):
                if gap != 1:
                    _report(KEYWORD_PAREN, b, f"one space between '{a.text}' and its "
                            "parenthesis")
                return
            if rb == CALL_OPEN and gap != 0 and not _is_define_name(ctx, a) and (
                roles.get(("param", a.index)) is None
            ):
                _report(KEYWORD_PAREN, b, f"no space between '{a.text}' and its "
                        "parenthesis, as it is a function or macro, not a keyword")
                return
    # Commas.
    if b.is_punct(","):
        if a.is_punct(","):
            if gap != 1:
                _report(COMMA, b, "an empty macro argument keeps the space after the "
                        "comma before it")
        elif gap != 0 and not a.is_punct("("):
            _report(COMMA, b, "no space before a comma")
        return
    if a.is_punct(","):
        if gap != 1:
            _report(COMMA, a, "one space after a comma")
        return
    # A loop that runs forever is 'for (;;)', with no spaces at all.
    if ra == FOREVER_SEMI or rb == FOREVER_SEMI:
        if gap != 0:
            semi = a if ra == FOREVER_SEMI else b
            _report(SEMICOLON, b, "a loop that runs forever is written 'for (;;)'",
                    once=roles[("forever", semi.index)])
        return
    if rb == FOR_SEMI and a.is_punct("("):
        if gap != 0:
            _report(SEMICOLON, b, "an empty first part of a for statement takes no space")
        return
    # Brackets.
    if a.is_punct("(", "["):
        if gap != 0 and not (ra == CALL_OPEN and False):
            if ra == STMT_EXPR_OPEN and b.is_punct("{"):
                _report(INSIDE, b, "no space inside parentheses")
            elif b.is_punct(")", "]") and a.is_punct("("):
                _report(INSIDE, b, "no space inside empty parentheses")
            else:
                _report(INSIDE, b, "no space inside parentheses or brackets")
        return
    if b.is_punct(")", "]"):
        if a.is_punct(";") and ra == FOR_SEMI:
            # An empty last part of a for statement leaves a space.
            if gap != 1:
                _report(SEMICOLON, b, "an empty part of a for statement leaves a space "
                        "where it would be")
            return
        if gap != 0:
            _report(INSIDE, b, "no space inside parentheses or brackets")
        return
    if b.is_punct("[") and not _attribute_bracket(stream, i + 1):
        if gap != 0 and not (a.kind == IDENT and a.text in ("return",)):
            if a.kind in (IDENT, NUMBER, STRING) or a.is_punct(")", "]"):
                _report(INSIDE, b, "no space before a subscript")
        return
    # Member access and postfix operators.
    if rb == MEMBER or ra == MEMBER:
        if gap != 0:
            op = b if rb == MEMBER else a
            _report(INSIDE, op, "no spaces around member access", once=op)
        return
    if ra == DESIGNATOR_DOT:
        if gap != 0:
            _report(INSIDE, b, "no space after a designator's '.'")
        return
    if rb == POSTFIX:
        if gap != 0:
            _report(OPERATOR, b, f"no space before the unary '{b.text}'")
        return
    if ra == UNARY:
        if gap != 0:
            _report(OPERATOR, a, f"no space after the unary '{a.text}'")
        return
    if ra == CAST_CLOSE:
        if gap != 0:
            _report(CAST, b, "no space between a cast and what it casts")
        return
    # Semicolons.
    if b.is_punct(";"):
        if rb == FOR_SEMI and a.is_punct(";"):
            if gap != 1:
                _report(SEMICOLON, b, "an empty part of a for statement leaves a space "
                        "where it would be")
            return
        if gap != 0:
            _report(SEMICOLON, b, "no space before a semicolon")
        return
    if a.is_punct(";") and ra == FOR_SEMI:
        if gap != 1:
            _report(SEMICOLON, a, "one space after a semicolon in a for statement")
        return
    # Colons.
    if rb == LABEL_COLON or rb == GENERIC_COLON:
        if gap != 0:
            _report(OPERATOR, b, "no space before a label's colon")
        return
    if rb == COND_COLON or ra == COND_COLON:
        if gap != 1:
            colon = b if rb == COND_COLON else a
            _report(OPERATOR, colon, "one space on each side of the ':' of '?:'", once=colon)
        return
    # Binary operators.
    if rb == BINARY:
        if gap != 1:
            _report(OPERATOR, b, f"one space on each side of '{b.text}'", once=b)
        return
    if ra == BINARY:
        if gap != 1:
            _report(OPERATOR, a, f"one space on each side of '{a.text}'", once=a)
        return
    # Pointers.
    if rb == STAR:
        if a.is_punct("(", "*"):
            if gap != 0:
                _report(POINTER, b, "no space between pointer stars or after '('", once=b)
        elif gap != 1:
            _report(POINTER, b, "a pointer's '*' goes with the name, after a space, as in "
                    "'struct x *ptr'", once=b)
        return
    if ra == STAR:
        if b.kind == IDENT and b.text in ("const", "volatile", "restrict", "_Atomic",
                                          "__restrict", "__restrict__"):
            if gap != 0:
                _report(POINTER, b, "a pointer's qualifier follows its '*' with no space, as in "
                        "'char *const name'", once=b)
            return
        if gap != 0:
            _report(POINTER, a, "a pointer's '*' goes with the name, after a space, as in "
                    "'struct x *ptr'", once=a)
        return
    # Braces.
    if rb == COMPOUND_OPEN:
        if gap != 0:
            _report(BRACES, b, "a compound literal's brace follows its type's parenthesis "
                    "with no space")
        return
    if rb == BLOCK_OPEN or (rb == LIST_OPEN and not a.is_punct("{", ",")):
        if gap != 1 and not a.is_punct("("):
            _report(BRACES, b, "one space before an opening brace")
        return
    if ra == LIST_OPEN or ra == COMPOUND_OPEN and _list_brace(roles, a):
        if b.is_punct("}"):
            if gap != 0:
                _report(BRACES, b, "an empty brace-enclosed list is '{}'")
        elif gap != 1:
            _report(BRACES, b, "spaces inside the braces of a brace-enclosed list")
        return
    if rb == LIST_CLOSE:
        if gap != 1:
            _report(BRACES, b, "spaces inside the braces of a brace-enclosed list")
        return
    if a.is_punct("}") and b.kind == IDENT and b.text in ("else", "while"):
        if gap != 1:
            _report(BRACES, b, f"one space between '}}' and '{b.text}'")
        return
    if a.is_punct(")") and b.is_punct("{") and rb is None:
        if gap != 1:
            _report(BRACES, b, "one space before an opening brace")
        return
    # Words: one space between them (more is padding, caught above).
    if gap == 0 and a.kind in (IDENT, NUMBER) and b.kind in (IDENT, NUMBER):
        return


def _paren_required(tok):
    """sizeof and its kind, and defined in a directive, which code may use
    as a name."""
    if tok.kind != IDENT or tok.text not in PAREN_REQUIRED:
        return False
    return tok.text != "defined" or tok.directive >= 0


def _list_brace(roles, tok):
    return roles.get(tok.index) in (LIST_OPEN, COMPOUND_OPEN)


def _is_hash(ctx, tok):
    d = ctx.lexed.directive_of(tok)
    return d is not None and d.hash is tok


def _is_define_name(ctx, tok):
    d = ctx.lexed.directive_of(tok)
    return d is not None and d.name == "define" and d.tokens and d.tokens[0] is tok


def _attribute_bracket(stream, i):
    t = stream[i]
    nxt = stream[i + 1] if i + 1 < len(stream) else None
    prev = stream[i - 1] if i > 0 else None
    return (nxt is not None and nxt.is_punct("[")) or (prev is not None and prev.is_punct("["))


def _check_backslashes(ctx):
    comments = {}
    for c in ctx.lexed.comments:
        for line in range(c.line, c.end_line + 1):
            comments.setdefault(line, []).append(c)
    for n, line in enumerate(ctx.source.lines, 1):
        stripped = line.rstrip(" \t")
        if not stripped.endswith("\\"):
            continue
        col = len(stripped) - 1
        if any((c.line < n or c.col <= col) and (c.end_line > n or col < c.end_col)
               for c in comments.get(n, [])):
            continue
        if _in_literal(ctx, n, col):
            continue
        before = stripped[:-1]
        if not before.strip():
            continue
        spaces = len(before) - len(before.rstrip(" "))
        if spaces == 1:
            continue
        if spaces == 0:
            ctx.report(BACKSLASH, (n, col), "one space before a line-continuation backslash")
        else:
            ctx.report(ALIGN, (n, col - spaces), f"{spaces} spaces before a line-continuation "
                       "backslash: use one, never align them into a column")


def _in_literal(ctx, line, col):
    for t in ctx.lexed.tokens:
        if t.kind == STRING and t.line <= line <= t.end_line:
            if (t.line < line or t.col <= col) and (t.end_line > line or col < t.end_col):
                return True
    return False


def _check_trailing_comments(ctx):
    last_end = {}
    for t in ctx.lexed.tokens:
        last_end[t.end_line] = max(last_end.get(t.end_line, -1), t.end)
    for c in ctx.lexed.comments:
        end = last_end.get(c.line)
        if end is None or end > c.start:
            continue
        between = ctx.source.text[end:c.start]
        if "\n" in between:
            continue
        if "\\" in between:
            continue
        if len(between) == 1:
            continue
        line, col = ctx.source.position(end)
        if len(between) == 0:
            ctx.report(TRAILING_COMMENT, (line, col),
                       "one space between code and the comment after it")
        else:
            ctx.report(ALIGN, (line, col), f"{len(between)} spaces before a trailing comment: "
                       "use one, never align comments into a column")
