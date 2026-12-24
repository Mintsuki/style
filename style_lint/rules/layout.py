"""Layout and braces, and the lines' own length and whitespace."""

from .. import cst
from ..findings import register
from ..lexer import PUNCT
from . import file_check

S = "Layout and braces"

TAB = register("layout.tab", S, "No hard tabs: spaces indent and align.")
TRAILING = register("layout.trailing-space", S, "No trailing whitespace.")
FINAL_NEWLINE = register("layout.final-newline", S, "Every file ends with a newline.")
BLANK_RUN = register("layout.blank-lines", S, "No runs of blank lines.")
FUNCTION_GAP = register("layout.function-gap", S, "One blank line between functions.")
BRACE_OPEN = register("layout.brace-open", S,
                      "An opening brace goes on the same line as what it opens.")
BRACE_CLOSE = register("layout.brace-close", S,
                       "A closing brace shares its line with whatever continues the statement.")
BLOCKLESS = register("layout.blockless", S,
                     "Blocks are always used for if, else, for, while, do, and similar.")
BLOCK_LINES = register("layout.block-lines", S,
                       "A block's body goes on its own lines, except in a one-line macro body.")
BLOCK_ENDS = register("layout.block-ends", S,
                      "No blank line after a block's opening brace, nor before its closing "
                      "brace.")
COMMENT_BLOCK = register("layout.comment-block", S,
                         "A block that holds only a comment has it on its own line inside.")
LENGTH = register("length.code", "Line length and wrapping",
                  "Lines of code are at most 99 columns long.")


@file_check
def check_lines(ctx):
    src = ctx.source
    if ctx.is_doc or not (ctx.is_c or ctx.is_asm):
        return
    blank_run = 0
    for n, line in enumerate(src.lines, 1):
        tab = line.find("\t")
        if tab >= 0:
            ctx.report(TAB, (n, tab), "hard tab: use spaces")
        stripped = line.rstrip(" \t\r\f\v")
        if len(stripped) != len(line):
            ctx.report(TRAILING, (n, len(stripped)), "trailing whitespace")
        if not line.strip():
            blank_run += 1
            if blank_run == 2:
                ctx.report(BLANK_RUN, (n, 0), "a run of blank lines: keep one at most")
        else:
            blank_run = 0
    if src.text and not src.text.endswith("\n"):
        last = src.line_count()
        ctx.report(FINAL_NEWLINE, (last, len(src.line(last))), "no newline at the end of the file")


@file_check
def check_block_ends(ctx):
    """No blank line after a '{' that ends its line, nor before a '}' that
    starts one, in code: macros' bodies have none to hold."""
    if not ctx.is_c:
        return
    code = ctx.lexed.code
    blank = {n for n, line in enumerate(ctx.source.lines, 1) if not line.strip()}
    for i, t in enumerate(code):
        if t.kind != PUNCT:
            continue
        if t.text == "{" and t.line + 1 in blank and (
            i + 1 == len(code) or code[i + 1].line > t.line
        ):
            ctx.report(BLOCK_ENDS, (t.line + 1, 0), "a blank line after the '{' that opens a "
                       "block: its body starts on the next line")
        elif t.text == "}" and t.line - 1 in blank and (i == 0 or code[i - 1].end_line < t.line):
            ctx.report(BLOCK_ENDS, (t.line - 1, 0), "a blank line before the '}' that closes a "
                       "block: it follows its body's last line")


@file_check
def check_length(ctx):
    """Code past column 99. Comments have their own limit."""
    if not (ctx.is_c or ctx.is_asm):
        return
    width = ctx.config.code_width
    last_code_end = {}
    for t in ctx.lexed.tokens:
        if t.end_line == t.line:
            last_code_end[t.line] = max(last_code_end.get(t.line, 0), t.end_col)
        else:
            last_code_end[t.end_line] = max(last_code_end.get(t.end_line, 0), t.end_col)
            last_code_end[t.line] = max(last_code_end.get(t.line, 0),
                                        len(ctx.source.line(t.line)))
    if ctx.is_asm:
        _asm_code_ends(ctx, last_code_end)
    for line, end in sorted(last_code_end.items()):
        text = ctx.source.line(line)
        # A splice's backslash is part of the code line.
        stripped = text.rstrip()
        if stripped.endswith("\\") and not _in_comment(ctx, line, len(stripped) - 1):
            end = max(end, len(stripped))
        if end > width:
            ctx.report(LENGTH, (line, width), f"line of code is {end} columns long, past {width}")


def _in_comment(ctx, line, col):
    for c in ctx.lexed.comments:
        if c.line <= line <= c.end_line:
            if (c.line < line or c.col <= col) and (c.end_line > line or col < c.end_col):
                return True
    return False


def _asm_code_ends(ctx, ends):
    # In assembly, what is not a C comment or a directive is code too.
    from .asm_files import code_spans

    for line, start, end in code_spans(ctx):
        ends[line] = max(ends.get(line, 0), end)


@file_check
def check_function_gap(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    for container in [ctx.tu] + list(ctx.nodes(cst.Linkage)):
        items = container.items
        for prev, item in zip(items, items[1:]):
            if not isinstance(item, cst.FunctionDef) and not isinstance(prev, cst.FunctionDef):
                continue
            if not (isinstance(item, cst.FunctionDef) and isinstance(prev, cst.FunctionDef)):
                continue
            start = _leading_start(ctx, item)
            gap = [n for n in range(prev.last.end_line + 1, start)
                   if not ctx.source.line(n).strip()]
            if not gap:
                ctx.report(FUNCTION_GAP, (start, 0),
                           "functions are separated by one blank line")


def _leading_start(ctx, node):
    """The first line of a node, with the comments directly above it."""
    line = node.first.line
    while line > 1:
        kind = ctx.pp.line_kinds[line - 1]
        if kind != "comment":
            break
        line -= 1
    return line


@file_check
def check_braces(ctx):
    if not ctx.is_c or ctx.tu is None:
        return
    for node in ctx.nodes():
        if isinstance(node, (cst.If, cst.While, cst.For, cst.DoWhile, cst.Switch)):
            _check_statement_braces(ctx, node)
        elif isinstance(node, cst.MacroStmt) and node.body is not None:
            _check_body(ctx, node, node.body, node.call.last)
        elif isinstance(node, cst.FunctionDef):
            _check_open_brace(ctx, node.declarator.last, node.body.lb, "the function")
        elif isinstance(node, cst.StructSpec) and node.lb is not None:
            before = node.tag or (node.attrs[-1].last if node.attrs else node.kw)
            _check_open_brace(ctx, before, node.lb, f"the {node.kw.text}")
            _check_close_continuation(ctx, node.rb)
        elif isinstance(node, cst.EnumSpec) and node.lb is not None:
            before = node.base.last if node.base else (node.tag or node.kw)
            _check_open_brace(ctx, before, node.lb, "the enum")
            _check_close_continuation(ctx, node.rb)
        elif isinstance(node, cst.InitDeclarator) and isinstance(node.init, cst.InitList):
            _check_open_brace(ctx, node.eq, node.init.lb, "the initialiser")
        elif isinstance(node, cst.InitList):
            _check_close_continuation(ctx, node.rb)
        elif isinstance(node, cst.Block):
            _check_block_lines(ctx, node)
        elif isinstance(node, cst.Linkage) and node.lb is not None:
            _check_open_brace(ctx, node.lang, node.lb, "the linkage block")
        elif isinstance(node, cst.CompoundLit):
            _check_open_brace(ctx, node.rp, node.init.lb, "the compound literal")


def _check_open_brace(ctx, before, brace, what):
    if before is None or brace is None:
        return
    if brace.line != before.end_line:
        ctx.report(BRACE_OPEN, brace, f"the brace that opens {what} goes on the line of "
                   "what it opens")


def _check_close_continuation(ctx, rb):
    """What continues a statement after its closing brace shares its line."""
    if rb is None:
        return
    nxt = _next_token(ctx, rb)
    if nxt is None:
        return
    if nxt.kind == PUNCT and nxt.text in (";", ",") and nxt.line != rb.end_line:
        ctx.report(BRACE_CLOSE, nxt, f"'{nxt.text}' goes on the line of the brace before it")


def _next_token(ctx, tok):
    stream = ctx.tokens
    pos = _stream_pos(ctx, tok)
    if pos is None or pos + 1 >= len(stream):
        return None
    return stream[pos + 1]


def _stream_pos(ctx, tok):
    index = getattr(ctx, "_stream_index", None)
    if index is None:
        index = {t.index: i for i, t in enumerate(ctx.tokens)}
        ctx._stream_index = index
    return index.get(tok.index)


def _check_statement_braces(ctx, node):
    if isinstance(node, cst.If):
        _check_body(ctx, node, node.then, node.rp)
        if node.other is not None:
            if isinstance(node.other, cst.If):
                # else if is the one chained form, on one line.
                if node.other.kw.line != node.else_kw.line:
                    ctx.report(BLOCKLESS, node.other, "'if' goes on the line of its 'else', as "
                               "'else if' is the one chained form")
            else:
                _check_body(ctx, node, node.other, node.else_kw)
            then_close = node.then.last
            if isinstance(node.then, cst.Block) and node.else_kw.line != then_close.end_line:
                ctx.report(BRACE_CLOSE, node.else_kw,
                           "'else' goes on the line of the brace that closes the block before it")
    elif isinstance(node, cst.DoWhile):
        _check_body(ctx, node, node.body, node.kw)
        if isinstance(node.body, cst.Block) and node.while_kw.line != node.body.rb.end_line:
            ctx.report(BRACE_CLOSE, node.while_kw,
                       "'while' goes on the line of the brace that closes the loop's block")
    else:
        _check_body(ctx, node, node.body, node.rp)


def _check_body(ctx, node, body, before):
    if body is None:
        return
    if isinstance(body, cst.Block):
        _check_open_brace(ctx, before, body.lb, f"the block of '{node.first.text}'")
        return
    if isinstance(node, cst.If) and body is node.other and isinstance(body, cst.If):
        return
    if isinstance(node, cst.Switch):
        what = "switch"
    elif isinstance(node, cst.MacroStmt):
        what = node.first.text
    else:
        what = node.first.text
    if before is not None and before.text == "else":
        what = "else"
    ctx.report(BLOCKLESS, body, f"the body of '{what}' goes in a block")


def _check_block_lines(ctx, block):
    lb, rb = block.lb, block.rb
    in_macro = lb.directive >= 0
    comments = _comments_between(ctx, lb, rb)
    if not block.items:
        if comments:
            if lb.line == rb.end_line or any(c.line == lb.line or c.end_line == rb.line
                                             for c in comments):
                if not in_macro:
                    ctx.report(COMMENT_BLOCK, comments[0],
                               "a block that holds only a comment has the comment on a line of "
                               "its own inside it")
            return
        if lb.line != rb.end_line:
            if not in_macro:
                ctx.report(BLOCK_LINES, lb, "an empty block is '{}'")
        elif rb.start != lb.end:
            ctx.report(BLOCK_LINES, lb, "an empty block is '{}', with nothing between its braces")
        return
    if in_macro and lb.line == rb.end_line:
        return
    first = block.items[0]
    last = block.items[-1]
    if first.first.line == lb.line or (comments and comments[0].line == lb.line):
        ctx.report(BLOCK_LINES, first, "a block's body goes on its own lines")
    elif last.last.end_line == rb.line:
        ctx.report(BLOCK_LINES, rb, "a block's closing brace goes on a line of its own")


def _comments_between(ctx, a, b):
    return [c for c in ctx.lexed.comments if a.end <= c.start and c.end <= b.start]
