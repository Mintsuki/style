"""The keywords of C and C++, and the tokens that spell one but name
something: in a file whose standards and dialects lack the keyword, and
where a library takes a keyword for a name, which lib.keyword reports.
Each such token gets a text that no keyword matches, so that the parser
and the rules read it as the name it is."""

import re

from .config import is_gnu, revision_rank
from .cparse import BASIC_TYPES, STANDARD_TYPEDEFS, match_brackets
from .cparse import KEYWORDS as PARSER_KEYWORDS
from .lexer import IDENT, PUNCT


class PlainName(str):
    """The text of a token that spells a keyword but names something, as
    'typeof' does in strict C17: equal to no text but another such name's,
    so that nothing takes it for the keyword, while it prints as itself."""

    __slots__ = ()

    def __eq__(self, other):
        return type(other) is PlainName and str.__eq__(self, other)

    def __ne__(self, other):
        return not self.__eq__(other)

    def __hash__(self):
        return hash(("plain", str.__str__(self)))


# The keywords of C and C++, of every standard and of the GNU dialects, which
# GCC and Clang compile by default, as where C and where C++ has each: "" for
# every standard, None for none. Contextual keywords, such as final, remain
# names, and C's reserved ones, such as _Bool, are the naming rules' to keep
# out of names. C89's, which every C build refuses as names, matter for the
# names of macros, of their parameters, and of enumeration constants.
C89_KEYWORDS = (
    "auto", "break", "case", "char", "const", "continue", "default", "do", "double", "else",
    "enum", "extern", "float", "for", "goto", "if", "int", "long", "register", "return",
    "short", "signed", "sizeof", "static", "struct", "switch", "typedef", "union", "unsigned",
    "void", "volatile", "while",
)
CXX98_KEYWORDS = (
    "and", "and_eq", "bitand", "bitor", "catch", "class", "compl", "const_cast", "delete",
    "dynamic_cast", "explicit", "export", "friend", "mutable", "namespace", "new", "not",
    "not_eq", "operator", "or", "or_eq", "private", "protected", "public", "reinterpret_cast",
    "static_cast", "template", "this", "throw", "try", "typeid", "typename", "using",
    "virtual", "wchar_t", "xor", "xor_eq",
)
KEYWORDS = {
    **dict.fromkeys(C89_KEYWORDS, ("", "")),
    "inline": ("from C99", ""),
    "restrict": ("from C99", None),
    **dict.fromkeys(("bool", "false", "true"), ("from C23", "")),
    **dict.fromkeys(("alignas", "alignof", "constexpr", "nullptr", "static_assert",
                     "thread_local"), ("from C23", "from C++11")),
    "typeof": ("from C23, and in GNU C", "in GNU C++"),
    "typeof_unqual": ("from C23", None),
    "asm": ("in GNU C", ""),
    **dict.fromkeys(CXX98_KEYWORDS, (None, "")),
    **dict.fromkeys(("char16_t", "char32_t", "decltype", "noexcept"), (None, "from C++11")),
    **dict.fromkeys(("char8_t", "concept", "consteval", "constinit", "co_await", "co_return",
                     "co_yield", "requires"), (None, "from C++20")),
    "contract_assert": (None, "from C++26"),
}

# The keywords that the parser reads as keywords or type names in every
# standard, which take a scan of the tokens around them to be seen as names.
PARSER_WORDS = {k for k in KEYWORDS if k in PARSER_KEYWORDS or k in STANDARD_TYPEDEFS}
# Those of them that C11's headers define as macros, which a file whose
# standards lack the keyword may still use as one.
HEADER_WORDS = {"bool", "alignas", "alignof", "static_assert", "thread_local"}

# What ends a declarator after its name.
DECLARATOR_ENDS = {";", ",", ")", "[", "=", ":"}
# What may stand between a declarator's type and its name.
QUALIFIERS = {"const", "volatile", "restrict", "_Atomic", "__restrict", "__restrict__",
              "__const", "__const__", "__volatile", "__volatile__"}


def mark_names(ctx):
    """Give each token that spells a keyword but names something a text
    that no keyword matches, and return those that a library takes for
    names, which lib.keyword reports."""
    cfg = ctx.config
    if ctx.public_header or cfg.is_source_library:
        words = PARSER_WORDS
        if not ctx.cplusplus:
            words = {k for k in words if KEYWORDS[k][0] is not None}
        found = _names(ctx, words)
        marked = found
    else:
        # A word that the file declares something by is a name wherever it
        # appears, while one it uses otherwise stays the keyword that a
        # later or GNU standard makes it, which the rules then report.
        found = []
        words = _plain_words(ctx)
        if 23 not in ctx.years:
            words |= HEADER_WORDS - _macros(ctx)
        named = {str(t.text) for t in _names(ctx, words)}
        marked = [t for t in ctx.lexed.tokens if t.kind == IDENT and t.text in named]
    for t in marked:
        t.text = PlainName(t.text)
    return found


def keyword_in(word, language, year):
    """Whether a word is a keyword of a strict standard, such as ("c", 23)
    or ("c++", 11)."""
    from .standards import CXX_VERSIONS

    when = KEYWORDS.get(word, (None, None))[0 if language == "c" else 1]
    if when is None:
        return False
    if when == "":
        return True
    m = re.match(r"from C(?:\+\+)?(\d+)", when)
    if m is None:
        return False
    since = int(m.group(1))
    if language == "c":
        return revision_rank(year) >= revision_rank(since)
    order = list(CXX_VERSIONS)
    return order.index(year) >= order.index(since)


def keyword_wherever_compiled(ctx, tok, word=None):
    """Whether every standard that compiles a token has its word, or the
    word given, for a keyword, as C23 and C++ have bool, which no header
    provides there: the file's standards, where its conditions leave that to
    other files' macros."""
    from .standards import compiling

    word = word or str(tok.text)
    return all(keyword_in(word, *key) for key in compiling(ctx, tok))


def _macros(ctx):
    sym = ctx.symbols
    return set(ctx.pp.macros_by_name) | sym.object_macros | sym.function_macros


def _plain_words(ctx):
    """The keywords that none of a file's standards and dialects has, and
    that the file defines no macro for, which it may take for names."""
    years = set(ctx.years)
    gnu = any(is_gnu(s) for s in ctx.config.standards)
    out = set()
    if 23 not in years:
        out |= {"constexpr", "nullptr", "typeof_unqual"}
        if not gnu:
            out.add("typeof")
    if not gnu:
        out.add("asm")
    if years <= {89}:
        out.add("restrict")
        if not gnu:
            out.add("inline")
    return out - _macros(ctx)


def _names(ctx, words):
    """The tokens of words that name a declarator or an enumeration
    constant, in code and in macros' bodies."""
    found = _declarators(ctx, ctx.lexed.code, words, False)
    found += _enumerators(ctx.lexed.code, words)
    for m in ctx.pp.macros:
        found += _declarators(ctx, m.body, words, True)
    out = []
    seen = set()
    for t in found:
        if t.index not in seen:
            seen.add(t.index)
            out.append(t)
    return out


def _declarators(ctx, toks, words, body):
    """The words that follow a type, past any qualifiers, and end their
    declarator, as bool in 'uint8_t bool;': a macro's body may end one.
    C89's words are left out, as in 'unsigned int', and so is restrict
    after '*' or a qualifier, which qualifies an unnamed pointer."""
    out = []
    symbols = ctx.symbols
    for i in range(1, len(toks)):
        t = toks[i]
        x = t.text
        if t.kind != IDENT or x not in words or x in C89_KEYWORDS:
            continue
        if i + 1 < len(toks):
            nxt = toks[i + 1]
            if nxt.kind != PUNCT or nxt.text not in DECLARATOR_ENDS:
                continue
        elif not body:
            continue
        j = i - 1
        if x != "restrict":
            while j > 0 and toks[j].kind == IDENT and toks[j].text in QUALIFIERS:
                j -= 1
        prev = toks[j]
        if prev.kind == PUNCT:
            named = prev.text == "}" or (prev.text == "*" and x != "restrict")
        elif prev.kind == IDENT:
            named = (prev.text in BASIC_TYPES or symbols.is_type_name(prev.text)
                     or (j >= 1 and toks[j - 1].text in ("struct", "union", "enum")))
        else:
            named = False
        if named:
            out.append(t)
    return out


def _enumerators(toks, words):
    """The words that name enumeration constants."""
    out = []
    match = match_brackets(toks)
    i = 0
    while i < len(toks):
        if not (toks[i].kind == IDENT and toks[i].text == "enum"):
            i += 1
            continue
        j = i + 1
        while j < len(toks) and not toks[j].is_punct("{", ";", ")", ","):
            j += 1
        if j >= len(toks) or not toks[j].is_punct("{") or match[j] <= j:
            i = j
            continue
        close = match[j]
        k = j + 1
        name = True
        while k < close:
            t = toks[k]
            if name:
                if t.kind == IDENT and t.text in words:
                    out.append(t)
                name = False
            elif t.is_punct(","):
                name = True
            elif t.is_punct("(", "[", "{") and match[k] > k:
                k = match[k]
            k += 1
        i = close + 1
    return out
