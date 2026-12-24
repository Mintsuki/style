"""Lexing C and preprocessor tokens, comments, and directives.

The lexer works on the logical text, with line splices removed, and maps
every position back to the physical text, so that each token and comment
knows where it starts and ends in the file as written.
"""

import bisect
import re

IDENT = "ident"
NUMBER = "number"
CHAR = "char"
STRING = "string"
PUNCT = "punct"
HEADER = "header"
OTHER = "other"

PUNCTUATORS = [
    "%:%:", "...", "<<=", ">>=",
    "->", "++", "--", "<<", ">>", "<=", ">=", "==", "!=", "&&", "||", "*=", "/=", "%=",
    "+=", "-=", "&=", "^=", "|=", "##",
    "[", "]", "(", ")", "{", "}", ".", "&", "*", "+", "-", "~", "!", "/", "%", "<", ">",
    "^", "|", "?", ":", ";", "=", ",", "#",
]

KNOWN_DIRECTIVES = {
    "if", "ifdef", "ifndef", "elif", "elifdef", "elifndef", "else", "endif", "define",
    "undef", "include", "include_next", "import", "embed", "line", "error", "warning",
    "pragma", "ident", "sccs", "assert", "unassert",
}

CONDITIONAL_OPENERS = {"if", "ifdef", "ifndef"}
CONDITIONAL_BRANCHES = {"elif", "elifdef", "elifndef", "else"}

_PUNCT_RE = "|".join(re.escape(p) for p in PUNCTUATORS if not p.startswith("%:"))

TOKEN_RE = re.compile(
    r"""
     (?P<ws>[ \t\f\v\r]+)
    |(?P<nl>\n)
    |(?P<lc>//[^\n]*)
    |(?P<bc>/\*.*?\*/)
    |(?P<bcu>/\*.*)
    |(?P<str>(?:u8|u|U|L)?"(?:[^"\\\n]|\\.)*")
    |(?P<stru>(?:u8|u|U|L)?"(?:[^"\\\n]|\\.)*)
    |(?P<chr>(?:u8|u|U|L)?'(?:[^'\\\n]|\\.)+')
    |(?P<num>\.?[0-9](?:[eEpP][+-]|[0-9A-Za-z_.]|'(?=[0-9A-Za-z_]))*)
    |(?P<id>[A-Za-z_$][A-Za-z0-9_$]*)
    |(?P<punct>"""
    + _PUNCT_RE
    + r""")
    |(?P<other>.)
    """,
    re.X | re.S,
)

HEADER_RE = re.compile(r"<[^>\n]*>")
HSPACE_RE = re.compile(r"[ \t\f\v\r]*")
SPLICE_RE = re.compile(r"\\[ \t\r]*\n")


class Token:
    __slots__ = (
        "kind", "text", "start", "end", "line", "col", "end_line", "end_col", "index",
        "directive", "first_on_line", "error",
    )

    def __init__(self, kind, text, start, end, line, col, end_line, end_col):
        self.kind = kind
        self.text = text
        self.start = start
        self.end = end
        self.line = line
        self.col = col
        self.end_line = end_line
        self.end_col = end_col
        self.index = -1
        self.directive = -1
        self.first_on_line = False
        self.error = False

    def __repr__(self):
        return f"Token({self.kind}, {self.text!r}, {self.line}:{self.col})"

    def is_punct(self, *texts):
        return self.kind == PUNCT and self.text in texts

    def is_ident(self, *texts):
        return self.kind == IDENT and (not texts or self.text in texts)


class Comment:
    __slots__ = (
        "text", "start", "end", "line", "col", "end_line", "end_col", "block", "directive",
        "index", "error",
    )

    def __init__(self, text, start, end, line, col, end_line, end_col, block):
        self.text = text
        self.start = start
        self.end = end
        self.line = line
        self.col = col
        self.end_line = end_line
        self.end_col = end_col
        self.block = block
        self.directive = -1
        self.index = -1
        self.error = False

    def __repr__(self):
        return f"Comment({self.text!r}, {self.line}:{self.col})"

    @property
    def body(self):
        """The comment's text without its markers."""
        if self.block:
            inner = self.text[2:]
            if inner.endswith("*/"):
                inner = inner[:-2]
            return inner
        return self.text[2:]


class Directive:
    __slots__ = (
        "index", "hash", "name", "name_tok", "tokens", "line", "end_line", "known", "comments",
    )

    def __init__(self, index, hash_tok):
        self.index = index
        self.hash = hash_tok
        self.name = ""
        self.name_tok = None
        self.tokens = []
        self.line = hash_tok.line
        self.end_line = hash_tok.end_line
        self.known = True
        self.comments = []

    def __repr__(self):
        return f"Directive(#{self.name} @{self.line})"

    @property
    def is_conditional(self):
        return self.name in CONDITIONAL_OPENERS or self.name in CONDITIONAL_BRANCHES or (
            self.name == "endif"
        )


class Lexed:
    def __init__(self, source):
        self.source = source
        self.tokens = []
        self.comments = []
        self.directives = []
        # The code tokens: those outside directives.
        self.code = []

    def directive_of(self, token):
        if token.directive < 0:
            return None
        return self.directives[token.directive]


class _Mapper:
    """Maps logical offsets, with splices removed, to physical ones."""

    def __init__(self, text):
        self.log_starts = [0]
        self.phys_starts = [0]
        pieces = []
        last = 0
        logical = 0
        for m in SPLICE_RE.finditer(text):
            pieces.append(text[last : m.start()])
            logical += m.start() - last
            last = m.end()
            self.log_starts.append(logical)
            self.phys_starts.append(last)
        pieces.append(text[last:])
        self.text = "".join(pieces)
        self.identity = len(self.log_starts) == 1

    def phys(self, pos):
        if self.identity:
            return pos
        k = bisect.bisect_right(self.log_starts, pos) - 1
        return self.phys_starts[k] + (pos - self.log_starts[k])

    def phys_end(self, end):
        """The physical offset just past the character before a logical end."""
        if end <= 0:
            return 0
        return self.phys(end - 1) + 1


def lex(source):
    """Lex a Source into tokens, comments, and directives."""
    result = Lexed(source)
    mapper = _Mapper(source.text)
    text = mapper.text
    position = source.position
    pos = 0
    n = len(text)
    at_line_start = True
    directive = None
    want_header = False
    tokens = result.tokens
    comments = result.comments

    def make_token(kind, start, end):
        pstart = mapper.phys(start)
        pend = mapper.phys_end(end)
        line, col = position(pstart)
        eline, ecol = position(pend - 1) if pend > pstart else (line, col)
        tok = Token(kind, text[start:end], pstart, pend, line, col, eline, ecol + 1)
        tok.index = len(tokens)
        tokens.append(tok)
        if directive is not None:
            tok.directive = directive.index
        return tok

    while pos < n:
        if want_header:
            want_header = False
            hpos = HSPACE_RE.match(text, pos).end()
            hm = HEADER_RE.match(text, hpos)
            if hm:
                pos = hpos
                tok = make_token(HEADER, hm.start(), hm.end())
                directive.tokens.append(tok)
                pos = hm.end()
                continue
        m = TOKEN_RE.match(text, pos)
        kind = m.lastgroup
        start, end = m.start(), m.end()
        pos = end
        if kind == "ws":
            continue
        if kind == "nl":
            if directive is not None:
                directive.end_line = position(mapper.phys(start))[0]
            at_line_start = True
            directive = None
            continue
        if kind in ("lc", "bc", "bcu"):
            pstart = mapper.phys(start)
            pend = mapper.phys_end(end)
            line, col = position(pstart)
            eline, ecol = position(pend - 1)
            c = Comment(text[start:end], pstart, pend, line, col, eline, ecol + 1, kind != "lc")
            c.index = len(comments)
            c.error = kind == "bcu"
            if directive is not None:
                c.directive = directive.index
                directive.comments.append(c)
            comments.append(c)
            continue
        if kind == "str" or kind == "stru":
            tok = make_token(STRING, start, end)
            tok.error = kind == "stru"
        elif kind == "chr":
            tok = make_token(CHAR, start, end)
        elif kind == "num":
            tok = make_token(NUMBER, start, end)
        elif kind == "id":
            tok = make_token(IDENT, start, end)
        elif kind == "punct":
            tok = make_token(PUNCT, start, end)
        else:
            tok = make_token(OTHER, start, end)
        if at_line_start and tok.kind == PUNCT and tok.text == "#":
            at_line_start = False
            directive = Directive(len(result.directives), tok)
            tok.directive = directive.index
            result.directives.append(directive)
            continue
        at_line_start = False
        if directive is not None:
            if directive.name_tok is None and not directive.tokens:
                if tok.kind == IDENT or tok.kind == NUMBER:
                    directive.name_tok = tok
                    directive.name = tok.text if tok.kind == IDENT else "line"
                    directive.known = tok.kind == NUMBER or tok.text in KNOWN_DIRECTIVES
                    if tok.text in ("include", "include_next", "import", "embed"):
                        want_header = True
                    continue
                directive.known = False
            directive.tokens.append(tok)

    if directive is not None:
        # A directive on the last line, with no newline after it.
        directive.end_line = max(len(source.lines), directive.line)
    prev_end_line = 0
    for tok in tokens:
        tok.first_on_line = tok.line > prev_end_line
        prev_end_line = tok.end_line
        if tok.directive < 0:
            result.code.append(tok)
    return result
