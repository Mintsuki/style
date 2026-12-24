"""Prose: spelling, commas, ASCII, and documentation."""

import os
import re

from .. import cst
from ..findings import register
from ..lexer import IDENT, STRING
from . import file_check

S = "Prose"

BRITISH = register("prose.british", S,
                   "British spelling everywhere, but for license, center, artifact, "
                   "enrollment, and what a specification or an interface defines.")
BRITISH_NAME = register("prose.british-name", S,
                        "Identifiers take British spelling too, but for those named after what "
                        "a specification or an interface defines.", judgement=True)
OXFORD = register("prose.oxford", S, "The Oxford comma goes before the conjunction of a "
                  "list's last item.", judgement=True)
ASCII = register("prose.ascii", S, "Stick to ASCII, unless a non-ASCII character is essential.")
DOC_WIDTH = register("prose.doc-width", S,
                     "Documentation files keep their lines to 79 columns, wherever possible.")
PUNCTUATION = register("prose.punctuation", S,
                       "A sentence's own punctuation goes after a closing parenthesis, while a "
                       "parenthesis that is a sentence of its own keeps its full stop inside.")
CITATION = register("prose.citation", S,
                    "A citation of part of a document names the document's version before that "
                    "part, never after it.", judgement=True)
QUOTE_PUNCTUATION = register("prose.quote-punctuation", S,
                             "A sentence's own punctuation goes after a closing quotation mark, "
                             "while what belongs to the quotation stays inside it.",
                             judgement=True)

# The parts of a document that a citation points to, and the versions of the
# document, for the citations that name the version after the part: "Table
# 7-12 of USB 3.2", "Table 9-9 (revision 1.1)", "section 4.9.2, revision
# 1.2". A part named by its number alone, as in "xHCI 1.2, 4.9.2", cannot be
# told from other numbers, so only its version's place before it is checked.
CITE_PART = (r"(?<!\w)(?:[Ss]ections?|[Tt]ables?|[Ff]igures?|[Cc]hapters?|[Pp]ages?|"
             r"[Pp]aragraphs?|[Aa]ppendix|[Aa]ppendices|[Aa]nnex(?:es)?|[Cc]lauses?|Parts?|"
             r"[Vv]ol(?:ume)?s?\.?|\u00a7\u00a7?)")
CITE_REF = CITE_PART + r"\s*[0-9A-Z][0-9A-Za-z]*(?:[.-][0-9A-Za-z]+)*"
CITE_VERSION_WORD = r"(?:[Rr]ev(?:ision|\.)?|[Vv]ersion|[Rr]elease)"
CITE_VERSION = r"(?:" + CITE_VERSION_WORD + r"\s*\d[\w.]*|v\d[\w.]*|\d+\.\d+[a-z]?)"
INVERTED_CITATIONS = [
    re.compile(CITE_REF + r"\s+of\s+(?:the\s+)?(?:[\w\[\]/'-]+\s+){0,6}?" + CITE_VERSION
               + r"\b"),
    re.compile(CITE_REF + r"\s*\(" + CITE_VERSION_WORD + r"\s*\d[\w.]*\)"),
    re.compile(CITE_REF + r",?\s+" + CITE_VERSION_WORD + r"\s*\d"),
]

# Abbreviations whose full stop may close a parenthesis.
ABBREVIATIONS = ("etc.", "e.g.", "i.e.", "vs.", "cf.", "al.")

# American spellings and their British forms. Words whose -ize, -or, or -er
# endings are not American spellings are left out.
WORDS = {
    "color": "colour", "colors": "colours", "colored": "coloured", "coloring": "colouring",
    "behavior": "behaviour", "behaviors": "behaviours", "behavioral": "behavioural",
    "favor": "favour", "favors": "favours", "favored": "favoured", "favorite": "favourite",
    "flavor": "flavour", "flavors": "flavours", "honor": "honour", "honored": "honoured",
    "labor": "labour", "neighbor": "neighbour", "neighbors": "neighbours",
    "neighboring": "neighbouring", "rumor": "rumour", "vapor": "vapour", "armor": "armour",
    "harbor": "harbour", "humor": "humour", "endeavor": "endeavour",
    "fiber": "fibre", "fibers": "fibres", "liter": "litre", "liters": "litres",
    "theater": "theatre", "caliber": "calibre", "meter": "metre", "meters": "metres",
    "defense": "defence", "offense": "offence", "pretense": "pretence",
    "catalog": "catalogue", "catalogs": "catalogues", "analog": "analogue",
    "dialog": "dialogue", "dialogs": "dialogues", "prolog": "prologue", "epilog": "epilogue",
    "canceled": "cancelled", "canceling": "cancelling", "cancelation": "cancellation",
    "labeled": "labelled", "labeling": "labelling", "modeled": "modelled",
    "modeling": "modelling", "signaled": "signalled", "signaling": "signalling",
    "traveled": "travelled", "traveling": "travelling", "leveled": "levelled",
    "leveling": "levelling", "tunneled": "tunnelled", "tunneling": "tunnelling",
    "channeled": "channelled", "fueled": "fuelled", "totaled": "totalled",
    "marshaled": "marshalled", "marshaling": "marshalling", "unmarshaling": "unmarshalling",
    "counseled": "counselled", "fulfill": "fulfil",
    "fulfillment": "fulfilment", "skillful": "skilful", "willful": "wilful",
    "gray": "grey", "grayscale": "greyscale", "plow": "plough", "mold": "mould",
    "aluminum": "aluminium", "judgment": "judgement", "acknowledgment": "acknowledgement",
    "acknowledgments": "acknowledgements", "maneuver": "manoeuvre", "skeptical": "sceptical",
    "tire": None, "check": None, "program": None,
}

IZE_EXCEPTIONS = {
    "size", "sizes", "sized", "sizing", "resize", "resized", "resizes", "resizing", "oversize",
    "oversized", "undersize", "undersized", "downsize", "upsize", "seize", "seized", "seizes",
    "seizing", "prize", "prizes", "capsize", "maize", "baize", "assize", "bizarre", "ize",
    "sizeof", "lize", "sizable",
}

LICENCE_FORMS = {"license", "licensed", "licenses", "licensing", "licensee", "licensor"}
CENTER_FORMS = {"center", "centers", "centered", "centering", "centre"}
ARTIFACT_FORMS = {"artifact", "artifacts"}
ENROLLMENT_FORMS = {"enrollment", "enrollments"}


def british(word):
    """The British spelling of an American one, or None."""
    w = word.lower()
    if w in LICENCE_FORMS or w in CENTER_FORMS or w in ARTIFACT_FORMS or w in ENROLLMENT_FORMS:
        return None
    if w in WORDS:
        return WORDS[w]
    if w in IZE_EXCEPTIONS or any(w.endswith(x) for x in ("size", "sized", "sizes",
                                                           "sizing", "seize")):
        return None
    for ending, repl in (("ization", "isation"), ("izations", "isations"), ("ize", "ise"),
                         ("izes", "ises"), ("ized", "ised"), ("izing", "ising"),
                         ("izer", "iser"), ("izers", "isers"), ("yze", "yse"),
                         ("yzed", "ysed"), ("yzes", "yses"), ("yzing", "ysing"),
                         ("yzer", "yser")):
        if w.endswith(ending) and len(w) > len(ending) + 2:
            stem = w[: -len(ending)]
            if stem + ("ize" if "iz" in ending else "yze") in IZE_EXCEPTIONS:
                return None
            return stem + repl
    return None


def _match_case(original, replacement):
    if original.isupper():
        return replacement.upper()
    if original[0].isupper():
        return replacement[0].upper() + replacement[1:]
    return replacement


WORD_RE = re.compile(r"[A-Za-z]+")
CODE_SPAN_RE = re.compile(r"`[^`]*`")
URL_RE = re.compile(r"[a-z][a-z0-9+.-]*://\S+")


def words_of_identifier(name):
    """The words of a snake_case or camelCase identifier."""
    out = []
    for part in name.split("_"):
        out.extend(re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+", part))
    return [w for w in out if w.isalpha()]


@file_check
def check(ctx):
    if ctx.is_doc:
        _doc(ctx)
        return
    if not (ctx.is_c or ctx.is_asm):
        return
    _ascii(ctx)
    identifiers = {t.text for t in ctx.lexed.tokens if t.kind == IDENT}
    from .comments import blocks

    for b in blocks(ctx):
        for ln in b.lines:
            _prose_line(ctx, ln.line, ln.text_col, ln.text, identifiers, check_oxford=True)
        _citations(ctx, [(ln.line, ln.text_col, ln.text) for ln in b.lines])
        _parentheses(ctx, [(ln.line, ln.text_col, ln.text) for ln in b.lines])
    for t in ctx.lexed.tokens:
        if t.kind == STRING:
            body = t.text[t.text.index('"') + 1 : -1]
            _prose_line(ctx, t.line, t.col + t.text.index('"') + 1, body, identifiers,
                        check_oxford=False, string=True)
    if ctx.is_c:
        _identifiers(ctx)


def _prose_line(ctx, line, col, text, identifiers, check_oxford, string=False):
    masked = CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), text)
    masked = URL_RE.sub(lambda m: " " * len(m.group(0)), masked)
    # Command-line options keep their tools' spelling.
    masked = re.sub(r"(?<![\w-])--?[A-Za-z][\w-]*", lambda m: " " * len(m.group(0)), masked)
    if string:
        masked = re.sub(r"%[-+ #0-9.]*[a-zA-Z]+", lambda m: " " * len(m.group(0)), masked)
        masked = re.sub(r"\\[a-z]", "  ", masked)
    for m in re.finditer(r"[A-Za-z_][A-Za-z0-9_]*", masked):
        word = m.group(0)
        if "_" in word or any(ch.isdigit() for ch in word) or word in identifiers:
            continue
        if word[1:].lower() != word[1:] and not word.isupper():
            # A name such as SetupMode, kept as its interface spells it.
            continue
        fix = british(word)
        if fix is None:
            continue
        if word.isupper() and len(word) > 1:
            # A name in capitals, such as the SERIALIZE feature flag.
            continue
        if word[0].isupper() and _in_title(masked, m.start(), m.end()):
            # A capitalised word among others, as in "Color Select", is a
            # name a specification gives.
            continue
        ctx.report(BRITISH, (line, col + m.start()), f"British spelling: "
                   f"'{_match_case(word, fix)}', not '{word}'")
    if check_oxford:
        _oxford(ctx, line, col, masked)
    if not string:
        _punctuation(ctx, line, col, masked)


def _citations(ctx, segments):
    """Citations that name a document's version after the part of it they
    point to, over a comment's or a paragraph's lines, as one may wrap."""
    joined = ""
    starts = []
    for line, col, text in segments:
        masked = CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), text)
        masked = URL_RE.sub(lambda m: " " * len(m.group(0)), masked)
        starts.append((len(joined), line, col))
        joined += masked + " "
    reported = set()
    for pattern in INVERTED_CITATIONS:
        for m in pattern.finditer(joined):
            if m.start() in reported:
                continue
            reported.add(m.start())
            offset, line, col = next(s for s in reversed(starts) if s[0] <= m.start())
            ctx.report(CITATION, (line, col + m.start() - offset), "a citation names its "
                       "document's version before the part of it that it points to, as in "
                       "'USB 2.0, Table 7-13', not after it")


def _parentheses(ctx, segments):
    """Punctuation at a closing parenthesis, over a comment's or a
    paragraph's lines, as a parenthesis may wrap: a sentence's own goes after
    it, while a parenthesis that is a sentence of its own, one that opens the
    text or follows a sentence's end, keeps its full stop inside."""
    joined = ""
    starts = []
    for line, col, text in segments:
        masked = CODE_SPAN_RE.sub(lambda m: " " * len(m.group(0)), text)
        masked = URL_RE.sub(lambda m: " " * len(m.group(0)), masked)
        starts.append((len(joined), line, col))
        joined += masked + " "

    def where(i):
        offset, line, col = next(s for s in reversed(starts) if s[0] <= i)
        return line, col + i - offset

    alone = []
    for i, ch in enumerate(joined):
        if ch == "(":
            # A sentence's end, past any parenthesis or quotation it closes.
            before = joined[:i].rstrip().rstrip(")\"'")
            alone.append(before == "" or (before.endswith((".", "!", "?"))
                                          and not before.endswith(("..",) + ABBREVIATIONS)))
            continue
        if ch != ")" or not alone:
            continue
        sentence = alone.pop()
        inside = joined[:i]
        if inside.endswith((".", ",", ";", ":")):
            if inside.endswith("...") or inside.endswith(ABBREVIATIONS):
                continue
            if sentence and inside.endswith("."):
                continue
            ctx.report(PUNCTUATION, where(i - 1), "a sentence's own punctuation goes after a "
                       "closing parenthesis, unless the parenthesis is a sentence of its own")
        elif sentence and joined[i + 1:i + 2] == ".":
            ctx.report(PUNCTUATION, where(i + 1), "a parenthesis that is a sentence of its own "
                       "keeps its full stop inside")


def _punctuation(ctx, line, col, text):
    """A full stop, comma, colon, or semicolon just inside a closing
    quotation mark; those inside a closing parenthesis are _parentheses()'s."""
    for m in re.finditer(r"[.,;:](?=[\"'])", text):
        quote = text[m.start() + 1]
        before = text[:m.start()]
        if before.endswith(".."):
            continue
        if quote == '"':
            closing = before.count('"') % 2 == 1
        else:
            closing = re.search(r"(?:^|[^\w'])'[^']*$", before) is not None
        if closing:
            ctx.report(QUOTE_PUNCTUATION, (line, col + m.start()), "a sentence's own "
                       "punctuation goes after a closing quotation mark, unless it belongs to "
                       "the quotation")


# A list of four or more items, which only a list can be: with one comma,
# "a, b and c" reads as often as a clause and a pair.
def _in_title(text, start, end):
    """Whether a word sits next to another capitalised word."""
    before = re.search(r"([A-Za-z]+)\s+$", text[:start])
    after = re.match(r"\s+([A-Za-z]+)", text[end:])
    if after is not None and after.group(1)[0].isupper():
        return True
    if before is not None and before.group(1)[0].isupper():
        sentence_start = re.search(r"[.!?:]\s+[A-Za-z]+\s+$", text[:start]) is not None or (
            text[:start].strip() == before.group(1)
        )
        return not sentence_start
    return False


OXFORD_RE = re.compile(
    r"(?<![\w,] )(?<!\w)(?:\b[A-Za-z][a-z'-]*(?: [a-z][a-z'-]*)?, ){2,}"
    r"\b[A-Za-z][a-z'-]*(?: [a-z][a-z'-]*)? (and|or) \b[A-Za-z][a-z'-]*"
)
CLAUSE_STARTS = {"if", "when", "because", "after", "before", "while", "since", "although",
                 "unless", "as", "once", "so", "but", "which", "where", "then", "else"}


def _oxford(ctx, line, col, text):
    for m in OXFORD_RE.finditer(text):
        span = m.group(0)
        items = span.split(", ")
        if len(items) < 2:
            continue
        first_words = items[0].split()
        if first_words and first_words[0].lower() in CLAUSE_STARTS:
            continue
        if any(len(item.split()) > 3 for item in items[:-1]):
            continue
        last = items[-1]
        conj = m.group(1)
        before = last.split(f" {conj} ")[0]
        if len(before.split()) > 3:
            continue
        ctx.report(OXFORD, (line, col + m.start() + span.rfind(f" {conj} ")),
                   f"the Oxford comma goes before '{conj}' in a list of three or more")


def _identifiers(ctx):
    from .naming import declared_names

    seen = set()
    for tok, kind, node in declared_names(ctx):
        if tok.index in seen:
            continue
        seen.add(tok.index)
        _identifier(ctx, tok)
    for m in ctx.pp.macros:
        _identifier(ctx, m.name_tok)


def _identifier(ctx, tok):
    for word in words_of_identifier(tok.text):
        fix = british(word)
        if fix is not None:
            ctx.report(BRITISH_NAME, tok, f"British spelling in names too: "
                       f"'{_match_case(word, fix)}', not '{word}', unless a specification or an "
                       "interface names it so")
            return


def _ascii(ctx):
    for n, line in enumerate(ctx.source.lines, 1):
        for k, ch in enumerate(line):
            if ord(ch) > 127:
                ctx.report(ASCII, (n, k), f"a non-ASCII character, U+{ord(ch):04X}: stick to "
                           "ASCII unless the character is essential")
                break


def _doc(ctx):
    width = ctx.config.comment_width
    # A ChangeLog indents its entries, which are no code, as it is not Markdown.
    markdown = os.path.basename(ctx.rel) != "ChangeLog"
    fence = False
    identifiers = set()
    paragraph = []
    for n, line in enumerate(ctx.source.lines, 1):
        # A paragraph's lines, outside fences, for the citations that wrap.
        if fence or not line.strip() or line.strip().startswith(("```", "~~~")):
            _citations(ctx, paragraph)
            _parentheses(ctx, paragraph)
            paragraph = []
        else:
            paragraph.append((n, 0, line))
        for k, ch in enumerate(line):
            if ord(ch) > 127:
                ctx.report(ASCII, (n, k), f"a non-ASCII character, U+{ord(ch):04X}: stick to "
                           "ASCII unless the character is essential")
                break
        stripped = line.strip()
        if stripped.startswith("```") or stripped.startswith("~~~"):
            fence = not fence
            continue
        if fence:
            continue
        _prose_line(ctx, n, 0, line, identifiers, check_oxford=True)
        if len(line) <= width:
            continue
        if markdown and (stripped.startswith(("|", "#")) or line.startswith("    ")):
            # Tables, indented code, and headings cannot be broken.
            continue
        if _unbreakable_doc(line, width):
            continue
        ctx.report(DOC_WIDTH, (n, width), f"documentation lines keep to {width} columns")
    _citations(ctx, paragraph)
    _parentheses(ctx, paragraph)


def _unbreakable_doc(line, width):
    """Whether what runs past the limit cannot be broken, such as a link."""
    start = line.rfind(" ", 0, width) + 1
    rest = line[start:]
    if " " in rest:
        tail = line[width:]
        if " " in tail:
            # More than one word past the limit, unless all of it is one
            # link or code span.
            spans = list(re.finditer(r"\[[^\]]*\]\([^)]*\)|`[^`]*`|<[^>]*>", line))
            return any(s.start() <= width < s.end() and s.end() >= len(line.rstrip())
                       for s in spans)
        return False
    word = rest
    indent = len(line) - len(line.lstrip(" "))
    return indent + len(word) > width or bool(re.search(r"\]\(|https?://|`", word))


_ = cst
