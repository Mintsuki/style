"""Comments."""

import re

from .. import cst
from ..findings import register
from ..lexer import IDENT
from . import file_check

S = "Comments"

SLASHES = register("comment.slashes", S,
                   "// comments are preferred to /* */ ones, except in C89 headers, in macro "
                   "bodies, and for short notes inside a line of code.")
C89 = register("comment.c89", S, "A public header that builds as C89 has no // comments.")
BEFORE_CHECK = register("comment.before-check", S,
                        "In public headers and source libraries, the only comments before the "
                        "#errors that stop builds as a standard too old for them are the "
                        "license header and the notices after it, which are /* */ ones, as C89 "
                        "has no //.")
MACRO = register("comment.macro", S,
                 "A comment inside a macro's body is a /* */ one, on lines of its own.")
SPACE = register("comment.space", S, "A // comment has one space after its //.")
BLOCK_FORMAT = register("comment.block-format", S,
                        "A /* */ comment over several lines continues its text under the text "
                        "of its first line, without stars, but for those of a license header and "
                        "of notices, whose lines after the first start with a '*' under that of "
                        "their '/*', and which close on a line of their own.")
SENTENCE = register("comment.sentence", S,
                    "Comments are full sentences, with a capital letter and a full stop.")
SENTENCE_SHORT = register("comment.short", S,
                          "A one-line comment that is not a sentence must be a label, an "
                          "encoding, a title, or a field note.", judgement=True)
BLANK_AFTER = register("comment.blank-after", S,
                      "A comment that describes the code below it sits right above it, with no "
                      "blank line between them.", judgement=True)
WIDTH = register("comment.width", S, "Comments never run past column 79.")
FILL = register("comment.fill", S, "Comments wrap to fill their lines up to column 79.")
HISTORY = register("comment.history", S,
                   "Comments describe the code as it is, never its history.", judgement=True)
MARKER = register("comment.marker", S,
                  "A BEGIN or END marker stays whole on a line of its own, and every BEGIN "
                  "has its END.")
TRAILING_GROUP = register("comment.trailing-group", S,
                          "Where one trailing comment of a list or a repeated pattern goes on "
                          "its own line above the code, so does every trailing comment of it.")
SPDX = register("comment.spdx", S,
                "A file has one SPDX license identifier, on its first line, which names every "
                "license of its code.")
LICENSE_HEADER = register("comment.license-header", S,
                          "A license header is one comment, // or /* */, where an empty line of "
                          "the comment, never a blank one, separates its SPDX line from the "
                          "copyright line below it.")

# Lines that are tags rather than sentences, and join no comment beside them:
# SPDX identifiers, copyright lines, and the fall-through marker.
TAG_RE = re.compile(r"^// (?:SPDX-License-Identifier: \S.*|FALLTHROUGH)$")
SPDX_RE = re.compile(r"SPDX-License-Identifier:")
# A copyright line's text, its own project's or a notice's: "(C)", "(c)", or
# "\u00a9", or a year straight after the word.
COPYRIGHT_RE = re.compile(r"^Copyright (?:(?:\([cC]\)|\u00a9) |\d{4}\b)")

LIST_ITEM_RE = re.compile(r"^(?:[-*+]|\d+[.)]|[a-z][.)])\s")
URL_RE = re.compile(r"[a-z][a-z0-9+.-]*://\S+|\S+@\S+\.\S+")


class CLine:
    __slots__ = ("line", "col", "text_col", "text", "end_col")

    def __init__(self, line, col, text_col, text, end_col):
        self.line = line
        self.col = col
        self.text_col = text_col
        self.text = text
        self.end_col = end_col


class CommentBlock:
    def __init__(self, comments, kind):
        self.comments = comments
        self.kind = kind
        self.trailing = False
        self.inline = False
        # The kind of tag the comment is: "spdx", "copyright", or
        # "fallthrough", else None.
        self.tag = None
        self.marker = None
        self.condition = False
        self.directive = None
        self.lines = []

    @property
    def first(self):
        return self.comments[0]

    @property
    def line(self):
        return self.comments[0].line

    @property
    def end_line(self):
        return self.comments[-1].end_line

    def text(self):
        return " ".join(ln.text.strip() for ln in self.lines if ln.text.strip())


def _code_lines(ctx):
    """For each line, the start and end columns of its code tokens."""
    spans = {}
    for t in ctx.lexed.tokens:
        for line in range(t.line, t.end_line + 1):
            first = t.col if line == t.line else 0
            last = t.end_col if line == t.end_line else len(ctx.source.line(line))
            lo, hi = spans.get(line, (first, last))
            spans[line] = (min(lo, first), max(hi, last))
    return spans


def blocks(ctx):
    """The file's comments, the // ones grouped into blocks."""
    cached = getattr(ctx, "_comment_blocks", None)
    if cached is not None:
        return cached
    code = _code_lines(ctx)
    if ctx.is_asm:
        from .asm_files import code_spans

        for line, start, end in code_spans(ctx):
            lo, hi = code.get(line, (start, end))
            code[line] = (min(lo, start), max(hi, end))
    out = []
    current = None
    for c in ctx.lexed.comments:
        before = code.get(c.line)
        trailing = before is not None and before[0] < c.col
        after = code.get(c.end_line)
        inline = after is not None and after[1] > c.end_col and c.block
        marker = _marker(c)
        tag = None if c.block else _tag_kind(c.text.rstrip())
        if not c.block:
            own = not trailing
            if (
                current is not None and own and not tag and not marker
                and current.tag == "copyright"
                and current.comments[-1].line == c.line - 1
                and current.comments[-1].col == c.col and _continues(c)
            ):
                # A copyright line that wraps continues on lines indented
                # under its text, as where it names several holders.
                current.comments.append(c)
                continue
            if (
                current is not None and own and not marker and current.marker is None
                and not tag and not current.tag
                and current.kind == "line" and not current.trailing
                and current.comments[-1].line == c.line - 1
                and current.comments[-1].col == c.col
                and current.directive == (c.directive if c.directive >= 0 else None)
            ):
                current.comments.append(c)
                continue
            current = CommentBlock([c], "line")
            current.trailing = trailing
            current.marker = marker
            current.tag = tag
            current.directive = c.directive if c.directive >= 0 else None
            out.append(current)
        else:
            current = None
            b = CommentBlock([c], "block")
            b.trailing = trailing
            b.inline = inline
            b.directive = c.directive if c.directive >= 0 else None
            out.append(b)
            continue
    for b in out:
        _fill_lines(ctx, b)
        b.condition = _is_condition_comment(ctx, b)
    ctx._comment_blocks = out
    return out


def _tag_kind(text):
    """What kind of tag a // comment's line is, or None."""
    if TAG_RE.match(text):
        return "spdx" if "SPDX" in text else "fallthrough"
    if text.startswith("// ") and COPYRIGHT_RE.match(text[3:]):
        return "copyright"
    return None


def _continues(c):
    """Whether a // line is indented past the text of the line above it."""
    body = c.text[2:]
    return body.startswith("  ") and body.strip() != ""


def _marker(c):
    if c.block:
        return None
    body = c.text[2:]
    if body.startswith(" BEGIN ") or body == " BEGIN":
        return "begin"
    if body == " END" or body.startswith(" END "):
        return "end"
    return None


def _fill_lines(ctx, b):
    if b.kind == "line":
        for c in b.comments:
            body = c.text[2:]
            if body.startswith(" "):
                text, text_col = body[1:], c.col + 3
            else:
                text, text_col = body, c.col + 2
            b.lines.append(CLine(c.line, c.col, text_col, text, c.end_col))
        return
    c = b.comments[0]
    raw = ctx.source.text[c.start:c.end]
    parts = raw.split("\n")
    for k, part in enumerate(parts):
        line = c.line + k
        if k == 0:
            body = part[2:]
            lead = len(body) - len(body.lstrip(" "))
            text_col = c.col + 2 + lead
            text = body.lstrip(" ")
            col = c.col
        else:
            lead = len(part) - len(part.lstrip(" "))
            text_col = lead
            text = part.lstrip(" ")
            col = lead
        if k == len(parts) - 1 and text.endswith("*/"):
            text = text[:-2].rstrip(" ")
        end_col = (c.col if k == 0 else 0) + len(part)
        b.lines.append(CLine(line, col, text_col, text, end_col))


def _is_condition_comment(ctx, b):
    if b.directive is None or not b.trailing:
        return False
    d = ctx.lexed.directives[b.directive]
    # pp.endif-comment reports these, which take no comment at all.
    return d.name in ("else", "endif")


def _spans(ctx, *types):
    out = []
    for node in ctx.nodes(*types):
        if isinstance(node, cst.InitList):
            out.append((node.lb.start, node.rb.end))
        elif isinstance(node, (cst.StructSpec, cst.EnumSpec)) and node.lb is not None:
            out.append((node.lb.start, node.rb.end))
    return out


def _inside(spans, offset):
    return any(a <= offset < b for a, b in spans)


@file_check
def check(ctx):
    if not (ctx.is_c or ctx.is_asm):
        return
    bs = blocks(ctx)
    tables = _spans(ctx, cst.InitList, cst.StructSpec, cst.EnumSpec)
    identifiers = {t.text for t in ctx.lexed.tokens if t.kind == IDENT}
    c89 = ctx.public_header and ctx.min_year == 89
    check_line = ctx.standard_check.opener.line if ctx.standard_check is not None else None
    width = ctx.config.comment_width
    _check_markers(ctx, bs)
    _check_trailing_groups(ctx, bs, width)
    tag_lines = {b.line: b.tag for b in bs if b.tag is not None}
    license = _license_blocks(ctx, bs)
    headers = license | _line_header_blocks(ctx, bs)
    _check_blank_after(ctx, bs, headers)
    for b in bs:
        in_macro = _in_macro_body(ctx, b)
        before = check_line is not None and b.line < check_line
        if before and id(b) not in headers:
            # Whatever its form, it goes after the checks, and takes the form
            # of the comments there.
            ctx.report(BEFORE_CHECK, b.first, "a comment before the #errors that stop builds as "
                       "a standard too old for the file, where only the license header and the "
                       "notices after it go: move it after them")
        else:
            _check_style(ctx, b, c89 or before, in_macro, before)
        if b.kind == "block" and len(b.lines) > 1:
            if id(b) in license:
                _check_license_format(ctx, b)
            else:
                _check_block_format(ctx, b)
        if b.kind == "line":
            _check_space(ctx, b)
        _check_width(ctx, b, width)
        if b.marker is not None or b.condition or b.tag:
            continue
        if b.inline:
            continue
        if id(b) in license and _starred(ctx, b):
            # A license header's or a notice's, which takes stars, fills its
            # lines as any comment does, its stars counting towards them, and
            # its tag lines stand apart, as in its // form: each run of lines
            # between them fills its lines, and is sentences, of its own.
            runs = _license_runs(b)
            for k, (run, introduces) in enumerate(runs):
                _check_fill(ctx, b, width, run, closes=k == len(runs) - 1)
                _check_sentence(ctx, _Run(run), identifiers, False, introduces)
            _check_history(ctx, b)
            continue
        if not _starred(ctx, b):
            # A starred block, which comment.block-format reports, takes its
            # stars for words.
            _check_fill(ctx, b, width)
        label_ok = _label_context(ctx, b, tables)
        # A sentence may introduce the copyright or SPDX line below it with a
        # colon, as a notice of code drawn from another project does.
        introduces = tag_lines.get(b.end_line + 1) in ("copyright", "spdx")
        _check_sentence(ctx, b, identifiers, label_ok, introduces)
        _check_history(ctx, b)


def _in_macro_body(ctx, b):
    """Whether a comment sits in the body of a macro that spans lines."""
    if b.directive is None:
        return False
    d = ctx.lexed.directives[b.directive]
    return d.name == "define" and d.end_line > d.line


def _check_blank_after(ctx, bs, license):
    """A blank line after a comment of its own lines, but for the license
    header, the notices, markers, and titles: one that describes the code
    below it sits right above it, while one that describes none, such as a
    note that something is left out, may take one."""
    lines = ctx.source.lines
    for b in bs:
        if b.trailing or b.inline or b.marker is not None or b.tag is not None:
            continue
        if id(b) in license or any(SPDX_RE.search(c.text) or _comment_has_copyright(c.text)
                                   for c in b.comments):
            continue
        if len(b.lines) == 1 and not _ends_well(b.text()):
            # A title, one line without a full stop, which comment.short
            # takes for one where a blank line follows it.
            continue
        if (len(b.lines) > 2 and b.lines[0].text.strip() and not _ends_well(b.lines[0].text)
                and not b.lines[1].text.strip()):
            # A title, then, after an empty line, what the section below it
            # holds: one that covers several blocks.
            continue
        after = b.end_line + 1
        if after > len(lines) or lines[after - 1].strip():
            continue
        if not any(line.strip() for line in lines[after:]):
            continue
        ctx.report(BLANK_AFTER, b.first, "a blank line after this comment: one that describes "
                   "the code below it sits right above it, unless it describes none, such as "
                   "a note that something is left out")


def _check_style(ctx, b, c89, in_macro, before_check=False):
    c = b.first
    if in_macro:
        d = ctx.lexed.directives[b.directive]
        if b.kind == "line":
            ctx.report(MACRO, c, "a comment inside a macro's body is a /* */ one, as the "
                       "backslash that ends the line would join the next one to a // comment")
        elif b.trailing or (b.inline and c.line != d.line):
            ctx.report(MACRO, c, "a comment on part of a macro's body goes inside the body, on "
                       "lines of its own")
        return
    if b.kind == "line":
        if before_check:
            ctx.report(BEFORE_CHECK, c, "a // comment before the #errors that stop builds as "
                       "a standard too old for the file: C89 has no //, so a build as C89 "
                       "fails here before it reaches them: use /* */")
        elif c89:
            ctx.report(C89, c, "a public header that builds as C89 has no // comments: use "
                       "/* */")
        return
    if c89 or b.inline or b.condition:
        return
    ctx.report(SLASHES, c, "use a // comment: /* */ is for C89 headers, macro bodies, and "
               "short notes inside a line of code")


def _check_space(ctx, b):
    for k, ln in enumerate(b.lines):
        c = b.comments[k]
        body = c.text[2:]
        if not body:
            continue
        if not body.startswith(" "):
            ctx.report(SPACE, (c.line, c.col + 2), "one space after the // of a comment")
        elif k == 0 and body.startswith("  ") and body.strip():
            ctx.report(SPACE, (c.line, c.col + 3), "one space after the // of a comment")


def _check_block_format(ctx, b):
    c = b.first
    first = b.lines[0]
    if not first.text:
        ctx.report(BLOCK_FORMAT, c, "a /* */ comment's text starts on its first line")
        return
    for ln in b.lines[1:]:
        raw = ctx.source.line(ln.line)
        stripped = raw.lstrip(" ")
        if stripped.startswith("*") and not stripped.startswith("*/"):
            ctx.report(BLOCK_FORMAT, (ln.line, ln.col), "no stars at the start of a /* */ "
                       "comment's lines: its text continues under the text of its first line")
            return
        if stripped.startswith("*/"):
            ctx.report(BLOCK_FORMAT, (ln.line, ln.col), "a /* */ comment closes at the end of "
                       "its last line of text, not on a line of its own")
            return
        if ln.text and ln.text_col != first.text_col and not _list_like(ln.text):
            ctx.report(BLOCK_FORMAT, (ln.line, ln.col), "a /* */ comment continues its text "
                       f"under the text of its first line, at column {first.text_col + 1}")
            return


def _comment_has_copyright(text):
    """Whether a comment's text, its markers and any stars that start its
    lines aside, holds a copyright line."""
    if text.startswith(("/*", "//")):
        text = text[2:]
    if text.endswith("*/"):
        text = text[:-2]
    for line in text.split("\n"):
        line = line.strip()
        if line.startswith("*"):
            line = line[1:].strip()
        if COPYRIGHT_RE.match(line):
            return True
    return False


def _license_blocks(ctx, bs):
    """The /* */ comments of a license header and of the notices after it:
    in a file whose license header is a /* */ comment on its first line,
    which its SPDX line opens, that comment and those before the code that
    hold a copyright line."""
    if not bs or bs[0].kind != "block" or bs[0].line != 1:
        return set()
    if not SPDX_RE.search(bs[0].first.text):
        return set()
    code = ctx.lexed.tokens[0].line if ctx.lexed.tokens else None
    out = {id(bs[0])}
    for b in bs[1:]:
        if code is not None and b.line > code:
            break
        if b.kind == "block" and _comment_has_copyright(b.first.text):
            out.add(id(b))
    return out


def _line_header_blocks(ctx, bs):
    """The // comments of a license header and of the notices after it: each
    run of // lines before the code, which no blank line breaks, that holds an
    SPDX or a copyright line, whose tag lines split it into several blocks."""
    code = ctx.lexed.tokens[0].line if ctx.lexed.tokens else None
    out = set()
    run = []

    def close():
        if any(b.tag in ("spdx", "copyright") for b in run):
            out.update(id(b) for b in run)
        run.clear()

    for b in bs:
        if code is not None and b.line > code:
            break
        if b.kind != "line" or b.trailing or b.inline:
            close()
            continue
        if run and b.line != run[-1].end_line + 1:
            close()
        run.append(b)
    close()
    return out


def _check_license_format(ctx, b):
    """The /* */ comment of a license header, or of a notice, starts its
    lines after the first with a '*' under that of its '/*', and a space
    before any text, and closes with '*/' on a line of its own."""
    c = b.first
    if not b.lines[0].text:
        ctx.report(BLOCK_FORMAT, c, "a license header's /* */ comment starts its text on its "
                   "first line")
        return
    star = c.col + 1
    last = len(b.lines) - 1
    for k, ln in enumerate(b.lines[1:], 1):
        raw = ctx.source.line(ln.line)
        lead = raw[:star]
        rest = raw[star:].rstrip()
        under = not lead.strip() and rest.startswith("*")
        if k == last:
            if not under or rest != "*/":
                ctx.report(BLOCK_FORMAT, (ln.line, ln.col), "a license header's /* */ comment "
                           f"closes with '*/' on a line of its own, at column {star + 1}, under "
                           "the '*' of its '/*'")
                return
            continue
        if not under or rest.startswith("*/") or (len(rest) > 1 and rest[1] != " "):
            ctx.report(BLOCK_FORMAT, (ln.line, ln.col), "a license header's /* */ comment starts "
                       f"its lines after the first with a '*' at column {star + 1}, under that "
                       "of its '/*', and a space before any text")
            return


def _starred(ctx, b):
    """Whether a /* */ comment's lines after its first start with stars."""
    if b.kind != "block":
        return False
    for ln in b.lines[1:]:
        stripped = ctx.source.line(ln.line).lstrip(" ")
        if stripped.startswith("*") and not stripped.startswith("*/"):
            return True
    return False


def _list_like(text):
    return bool(LIST_ITEM_RE.match(text))


def _check_width(ctx, b, width):
    for ln in b.lines:
        if ln.end_col <= width:
            continue
        if b.marker is not None or b.condition:
            continue
        if _unbreakable(ctx, ln, width):
            continue
        if b.trailing and ln.line == b.line:
            ctx.report(WIDTH, (ln.line, width), "a trailing comment that would run past column "
                       f"{width} goes on its own line above the code")
        else:
            ctx.report(WIDTH, (ln.line, width), f"comment runs past column {width}")


def _check_trailing_groups(ctx, bs, width):
    """Where one trailing comment of a run of lines at one indentation, such
    as a structure's fields or a list's items, runs past the limit and so
    goes above its line, every trailing comment of the run goes above too."""
    trailing = {b.line: b for b in bs if b.trailing and len(b.lines) == 1}
    if not trailing:
        return
    run = []
    indent = None
    for n in range(1, ctx.source.line_count() + 2):
        text = ctx.source.line(n) if n <= ctx.source.line_count() else ""
        here = len(text) - len(text.lstrip(" ")) if text.strip() else None
        if here is None or here != indent:
            _trailing_run(ctx, [trailing[x] for x in run if x in trailing], width)
            run = []
            indent = here
        if here is not None:
            run.append(n)


def _trailing_run(ctx, comments, width):
    if len(comments) < 2:
        return
    long = [b for b in comments if b.lines[0].end_col > width]
    if not long:
        return
    for b in comments:
        if b not in long:
            ctx.report(TRAILING_GROUP, b.first, f"the trailing comment on line {long[0].line} "
                       f"runs past column {width} and goes above its line, so every trailing "
                       "comment of its run does too")


def _unbreakable(ctx, ln, width):
    """Whether all that runs past the limit is one word too long to fit on
    a line of its own."""
    raw = ctx.source.line(ln.line)
    end = ln.end_col
    segment = raw[:end]
    if segment.endswith("*/"):
        segment = segment[:-2].rstrip(" ")
    start = segment.rfind(" ", 0, width) + 1
    if " " in segment[width:]:
        return False
    word = segment[start:]
    if start <= ln.text_col:
        return True
    return ln.text_col + len(word) > width


def _unstarred_lines(b):
    """A starred comment's lines, their text without the '*' that starts
    them, which still counts towards their width."""
    out = [b.lines[0]]
    for ln in b.lines[1:]:
        if not ln.text.startswith("*"):
            out.append(ln)
            continue
        rest = ln.text[1:]
        text = rest.lstrip(" ")
        out.append(CLine(ln.line, ln.col, ln.text_col + 1 + len(rest) - len(text), text,
                         ln.end_col))
    return out


def _license_runs(b):
    """A license header's or a notice's /* */ comment as its // form groups
    it: its lines, stars aside, in the runs that its tag lines split, its SPDX
    line and each copyright line with the lines indented under its text that
    continue it, each run with whether a tag line follows it."""
    runs = []
    run = []
    copyright = None
    for ln in _unstarred_lines(b):
        text = ln.text.strip()
        if copyright is not None and text and ln.text_col > copyright.text_col:
            continue
        copyright = ln if COPYRIGHT_RE.match(text) else None
        if copyright is not None or text.startswith("SPDX-License-Identifier:"):
            if any(r.text.strip() for r in run):
                runs.append((run, True))
            run = []
            continue
        run.append(ln)
    if any(r.text.strip() for r in run):
        runs.append((run, False))
    return runs


class _Run:
    """A run of a /* */ comment's lines, which the sentence check takes as a
    comment of its own."""

    kind = "block"
    trailing = False

    def __init__(self, lines):
        self.lines = lines
        first = next(ln for ln in lines if ln.text.strip())
        self.first = (first.line, first.text_col)

    def text(self):
        return " ".join(ln.text.strip() for ln in self.lines if ln.text.strip())


def _check_fill(ctx, b, width, lines=None, closes=True):
    lines = list(b.lines if lines is None else lines)
    for prev, ln in zip(lines, lines[1:]):
        if not prev.text.strip() or not ln.text.strip():
            continue
        if _list_like(ln.text) or prev.text.rstrip().endswith(":"):
            continue
        if ln.text_col != prev.text_col and not _list_continuation(prev, ln, lines):
            continue
        word = _first_unit(ln.text)
        room = width - prev.end_col
        if b.kind == "block" and prev is lines[0] and len(lines) == 1:
            continue
        need = len(word) + 1
        if b.kind == "block" and closes and ln is lines[-1] and ln.text.strip() == word:
            # Moved up, a last line's only word brings the ' */' along.
            need += 3
        if need <= room:
            ctx.report(FILL, (prev.line, prev.end_col),
                       f"comment does not fill its lines: '{word}' fits on this one")
            return
    _check_quotations(ctx, lines, width)


def _first_unit(text):
    """What a line starts with that moves as one piece: its first word, or a
    whole quotation, which never breaks where it fits on a line."""
    if text.startswith('"'):
        end = text.find('"', 1)
        if end > 0:
            space = text.find(" ", end)
            return text if space < 0 else text[:space]
    return text.split()[0]


def _check_quotations(ctx, lines, width):
    """A quotation that does not fit on what is left of a line goes whole
    onto the next, rather than breaking there, where it fits on a line.
    Quote marks pair up from the start of their paragraph, so a line that
    closes a quotation opens none, and one that closes a quotation and
    opens another opens one."""
    inside = False
    for prev, ln in zip(lines, lines[1:]):
        quotes = prev.text.count('"')
        # No quotation spans a paragraph break, so a stray quote mark leaves
        # the paragraphs after its own alone.
        ends_inside = bool(prev.text.strip()) and inside != (quotes % 2 == 1)
        opens = ends_inside and quotes > 0
        inside = ends_inside
        if not opens or ln.text_col != prev.text_col:
            continue
        start = prev.text.rfind('"')
        end = ln.text.find('"')
        if end < 0:
            continue
        quotation = prev.text[start:] + " " + ln.text[:end + 1]
        if ln.text_col + len(quotation) <= width:
            ctx.report(FILL, (prev.line, prev.text_col + start), "a quotation that would break "
                       "across lines goes whole onto the next")
            return


def _list_continuation(prev, ln, lines):
    """Whether a line continues a list item, indented under its text."""
    for item in reversed(lines[: lines.index(ln)]):
        m = LIST_ITEM_RE.match(item.text)
        if m:
            return ln.text_col == item.text_col + m.end() and (
                prev.text_col in (item.text_col, ln.text_col)
            )
        if item.text_col != ln.text_col:
            return False
    return False


def _label_context(ctx, b, tables):
    """Whether a comment may be a label, an encoding, a title, or a field
    note rather than a sentence."""
    c = b.first
    if _inside(tables, c.start):
        return True
    if not b.trailing and _above_table(ctx, b):
        return True
    if b.directive is not None:
        d = ctx.lexed.directives[b.directive]
        if d.name == "define":
            return True
    if b.trailing:
        return False
    if _titles_group(ctx, b.end_line + 1):
        return True
    if len(b.lines) != 1:
        return False
    nxt = b.end_line + 1
    kind = ctx.pp.line_kinds[nxt] if nxt < len(ctx.pp.line_kinds) else "blank"
    if kind == "blank":
        return True
    if kind == "directive":
        d = _directive_at(ctx, nxt)
        return d is not None and d.name in ("define", "include", "pragma")
    if kind == "code":
        return _starts_definitions(ctx, nxt)
    return False


def _definition_end(ctx, line):
    """The last line of a #define or a file-scope declaration that starts at
    a line, else None."""
    kinds = ctx.pp.line_kinds
    if line >= len(kinds):
        return None
    if kinds[line] == "directive":
        d = _directive_at(ctx, line)
        if d is not None and d.name == "define":
            return d.end_line
        return None
    if kinds[line] != "code" or ctx.tu is None:
        return None
    for item in ctx.tu.items:
        if item.first.line == line and isinstance(item, (cst.Declaration, cst.MacroDecl,
                                                         cst.StaticAssert)):
            return item.last.end_line
    return None


def _titles_group(ctx, line):
    """Whether a line starts a group of definitions, two or more in a row,
    which a comment above them may title."""
    end = _definition_end(ctx, line)
    if end is None:
        return False
    return _definition_end(ctx, end + 1) is not None


def _above_table(ctx, b):
    """Whether a comment sits directly above a table, a declaration with a
    brace-enclosed initialiser, as what its bytes encode."""
    line = b.end_line + 1
    for node in ctx.nodes(cst.Declaration):
        if node.first.line == line and any(
            isinstance(d.init, cst.InitList) for d in node.declarators
        ):
            return True
    return False


def _directive_at(ctx, line):
    for d in ctx.lexed.directives:
        if d.line == line:
            return d
    return None


def _starts_definitions(ctx, line):
    """Whether a line starts a group of declarations outside functions."""
    for node in ctx.roots():
        if isinstance(node, cst.TranslationUnit):
            for item in node.items:
                if item.first.line == line:
                    return isinstance(item, (cst.Declaration, cst.MacroDecl, cst.StaticAssert))
    return False


WORD_RE = re.compile(r"[A-Za-z][A-Za-z'-]*")


def _check_sentence(ctx, b, identifiers, label_ok, introduces=False):
    text = b.text()
    if not text:
        return
    problems = []
    first_word = text.split()[0]
    if not _starts_well(first_word, identifiers):
        problems.append("start with a capital letter")
    if not _ends_well(text) and not (introduces and text.rstrip().endswith(":")):
        problems.append("end with a full stop")
    if not problems:
        return
    if label_ok:
        return
    if len(b.lines) == 1 and _title_like(text, identifiers):
        # A title or a label, in title case or made of names, reads as one
        # wherever it is.
        return
    what = " and ".join(problems)
    if len(b.lines) == 1 and not b.trailing and b.kind == "line":
        ctx.report(SENTENCE_SHORT, b.first, f"a comment is a sentence, so it should {what}, "
                   "unless it labels, encodes, titles, or notes a field")
    elif b.trailing and len(b.lines) == 1:
        ctx.report(SENTENCE_SHORT, b.first, f"a comment is a sentence, so it should {what}, "
                   "unless it labels, encodes, titles, or notes a field")
    else:
        ctx.report(SENTENCE, b.first, f"a comment is made of full sentences, so it should "
                   f"{what}")


FUNCTION_WORDS = {
    "a", "an", "the", "of", "and", "or", "for", "in", "on", "to", "with", "by", "at", "from",
    "as", "per", "vs", "via", "into", "over", "under",
}


def _title_like(text, identifiers):
    """Whether a comment reads as a title or a label: no word in it is an
    ordinary lowercase one, beyond the small words that join names."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9_'-]*", text)
    if not words or len(words) > 12 or text.rstrip().endswith("."):
        return False
    for w in words:
        if w in FUNCTION_WORDS or w[0].isupper() or w in identifiers:
            continue
        if any(ch.isupper() or ch.isdigit() or ch == "_" for ch in w):
            continue
        return False
    return True


def _starts_well(word, identifiers):
    w = word.lstrip("(\"'`[")
    if not w:
        return True
    ch = w[0]
    if ch.isupper() or ch.isdigit() or not ch.isalpha():
        return True
    core = re.sub(r"[^A-Za-z0-9_]+$", "", w)
    if any(x in w for x in ("_", "(", ")", "->", "::", "[", "%", "$", "#", "/", "=")):
        return True
    if "." in core or re.search(r"\d", core):
        return True
    if core in identifiers or core.rstrip("s") in identifiers or core in C_WORDS:
        return True
    if any(ch.isupper() for ch in core[1:]):
        # A name such as xHCI or eUSB.
        return True
    from .asm_files import is_mnemonic

    return is_mnemonic(core)


C_WORDS = {
    "struct", "union", "enum", "typedef", "int", "char", "void", "bool", "long", "short",
    "unsigned", "signed", "float", "double", "const", "volatile", "static", "extern", "inline",
    "sizeof", "alignof", "typeof", "goto", "if", "else", "for", "while", "do", "switch", "case",
    "default", "break", "continue", "return", "asm", "restrict", "auto", "register",
    "constexpr", "nullptr", "true", "false", "size_t", "uintptr_t", "intptr_t", "ptrdiff_t",
}


def _ends_well(text):
    t = text.rstrip()
    while t and t[-1] in ")\"'`]":
        t = t[:-1]
    return t.endswith(".") or t.endswith(".)")


# Phrasings that tell what the code used to be or do, rather than what it
# is. Words such as "now" and "previously" are fine about run time, so only
# their history-telling uses count.
HISTORY_PATTERNS = [
    r"\bformerly\b",
    r"\bused to be\b",
    r"\bchanged to (?:use|call|return|take|do)\b",
    r"\b(?:fix|fixes|fixed) (?:a|the|an|this|that) (?:bug|issue|problem|crash|regression|hang|"
    r"race)\b",
    r"\bbug ?fix(?:es)?\b",
    r"\b(?:was|were|has been|have been) fixed\b",
    r"\b(?:previously|originally) (?:used|did|called|returned|took|had|went|lived|handled|"
    r"checked)\b",
    r"\b(?:the|this) (?:code|function|macro|driver|file) now\b",
    r"\b(?:it|this|which) now (?:uses|returns|takes|calls|does|handles|checks|works|lives|"
    r"goes|runs)\b",
    r"\bno longer (?:used|supported|called)\b",
    r"\b(?:was|were|has been|have been) (?:changed|replaced|renamed|removed|added) "
    r"(?:to|by|after|because|when)\b",
    r"\bchanged (?:after|because)\b",
]
HISTORY_RE = re.compile("|".join(HISTORY_PATTERNS), re.I)


def _check_history(ctx, b):
    m = HISTORY_RE.search(b.text())
    if m:
        ctx.report(HISTORY, b.first, f"'{m.group(0)}' tells the code's history: comments "
                   "describe the code as it is")


def _check_markers(ctx, bs):
    stack = []
    for b in bs:
        if b.marker is None:
            continue
        c = b.first
        if b.trailing:
            ctx.report(MARKER, c, f"a {b.marker.upper()} marker goes on a line of its own")
        if b.marker == "begin":
            stack.append(b)
        elif stack:
            stack.pop()
        else:
            ctx.report(MARKER, c, "an END marker with no BEGIN before it")
    for b in stack:
        ctx.report(MARKER, b.first, "a BEGIN marker with no END after it")


@file_check
def check_spdx(ctx):
    """One SPDX license identifier per file, as the tools that read them
    expect: in C and assembly, on the file's first line, as the start of its
    license header, and in a document, wherever it is, but only once."""
    if ctx.is_c or ctx.is_asm:
        found = []
        for c in ctx.lexed.comments:
            for m in SPDX_RE.finditer(c.text):
                newline = c.text.rfind("\n", 0, m.start())
                line = c.line + c.text.count("\n", 0, m.start())
                col = c.col + m.start() if newline < 0 else m.start() - newline - 1
                found.append((line, col))
    elif ctx.is_doc:
        # Tools read a document's text whole, quoted notices included.
        found = []
        for n, text in enumerate(ctx.source.lines, 1):
            stripped = text.lstrip()
            if stripped.startswith("SPDX-License-Identifier:"):
                found.append((n, len(text) - len(stripped)))
    else:
        return
    if not found:
        return
    first = found[0]
    if not ctx.is_doc and first[0] != 1:
        ctx.report(SPDX, first, "the SPDX license identifier opens the file's license header, "
                   "on its first line")
    for where in found[1:]:
        ctx.report(SPDX, where, "a file has one SPDX license identifier, which names all its "
                   "licenses: those of code drawn from other projects join it (e.g. "
                   "BSD-2-Clause AND ISC), and their notices keep none of their own")
    if not ctx.is_doc and first[0] == 1:
        _check_license_header(ctx, first)


def _check_license_header(ctx, spdx):
    """A blank line between the SPDX line and the copyright line below it
    splits the license header, which is one comment, but for a /* */ one,
    which is two."""
    src = ctx.source
    line = spdx[0]
    own = next((c for c in ctx.lexed.comments if c.line <= line <= c.end_line), None)
    if own is None:
        return
    if own.block:
        _check_block_license_header(ctx, own)
        return
    n = own.end_line + 1
    if n > src.line_count() or src.line(n).strip():
        return
    blank = n
    while n <= src.line_count() and not src.line(n).strip():
        n += 1
    below = next((c for c in ctx.lexed.comments if c.line == n), None)
    if below is None or src.line(n)[:below.col].strip():
        return
    first_line = below.body.split("\n", 1)[0].strip()
    if not COPYRIGHT_RE.match(first_line):
        return
    ctx.report(LICENSE_HEADER, (blank, 0), "a blank line splits the license header: an empty "
               "// line goes between its SPDX line and the copyright line below it")


def _check_block_license_header(ctx, own):
    """A /* */ license header is one comment, as a // one is: its SPDX line,
    then its copyright lines and license text, never an SPDX comment of its
    own with another, which a copyright line opens, after it."""
    if own.end_line != own.line:
        return
    src = ctx.source
    n = own.end_line + 1
    while n <= src.line_count() and not src.line(n).strip():
        n += 1
    if n > src.line_count():
        return
    below = next((c for c in ctx.lexed.comments if c.line == n), None)
    if below is None or not below.block:
        return
    first_line = below.body.split("\n", 1)[0].strip()
    if COPYRIGHT_RE.match(first_line):
        ctx.report(LICENSE_HEADER, (n, below.col), "a /* */ license header holds its SPDX "
                   "line, its copyright lines, and its license text in one comment, an empty "
                   "' *' line between its SPDX line and the copyright line below it")
