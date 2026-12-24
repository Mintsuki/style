"""A model of a file's preprocessor structure.

It holds the conditional blocks, the macros defined, and the includes, and
selects the tokens of one configuration of the conditional blocks for the
parser.
"""

from . import lexer
from .lexer import IDENT, NUMBER, PUNCT, STRING

BLANK = "blank"
CODE = "code"
COMMENT = "comment"
DIRECTIVE = "directive"


class Branch:
    def __init__(self, group, directive, index):
        self.group = group
        self.directive = directive
        self.index = index
        self.end_line = directive.end_line
        self.children = []
        self.has_code = False
        # The #else of checks that wrap the rest of a header.
        self.wraps_header = False

    def __repr__(self):
        return f"Branch(#{self.directive.name} @{self.directive.line})"

    @property
    def first_line(self):
        return self.directive.line

    @property
    def body_lines(self):
        return range(self.directive.end_line + 1, self.end_line + 1)


class Group:
    def __init__(self, parent):
        self.parent = parent
        self.branches = []
        self.endif = None
        self.guards_code = False
        self.is_guard = False
        self.level = 0

    def __repr__(self):
        return f"Group(#{self.opener.name} @{self.opener.line})"

    @property
    def opener(self):
        return self.branches[0].directive

    @property
    def first_line(self):
        return self.opener.line

    @property
    def last_line(self):
        if self.endif is not None:
            return self.endif.end_line
        return self.branches[-1].end_line

    def ancestors(self):
        branch = self.parent
        while branch is not None:
            yield branch
            branch = branch.group.parent


class Macro:
    def __init__(self, directive, name_tok, params, variadic, body, function_like):
        self.directive = directive
        self.name_tok = name_tok
        self.name = name_tok.text
        self.params = params
        self.variadic = variadic
        self.body = body
        self.function_like = function_like
        self.param_toks = []
        self.param_lp = None
        self.param_rp = None

    def __repr__(self):
        return f"Macro({self.name}{'()' if self.function_like else ''} @{self.directive.line})"

    @property
    def line(self):
        return self.directive.line

    def param_names(self):
        names = list(self.params)
        if self.variadic and "__VA_ARGS__" not in names:
            names.append("__VA_ARGS__")
        return names


class Include:
    def __init__(self, directive, path, angled, tok):
        self.directive = directive
        self.path = path
        self.angled = angled
        self.tok = tok

    def __repr__(self):
        return f"Include({'<' if self.angled else '\"'}{self.path})"

    @property
    def line(self):
        return self.directive.line


class PPModel:
    def __init__(self, lexed):
        self.lexed = lexed
        self.source = lexed.source
        self.groups = []
        self.top = []
        self.macros = []
        self.macros_by_name = {}
        self.includes = []
        self.directive_group = {}
        self.directive_branch = {}
        self.directive_level = {}
        self.errors = []
        self.line_kinds = []
        self.token_branch = {}
        self._build()

    # Construction.

    def _build(self):
        lexed = self.lexed
        stack = []
        for d in lexed.directives:
            parent = stack[-1].branches[-1] if stack else None
            if d.name in lexer.CONDITIONAL_OPENERS:
                g = Group(parent)
                br = Branch(g, d, 0)
                g.branches.append(br)
                self.groups.append(g)
                (parent.children if parent else self.top).append(g)
                self.directive_group[d.index] = g
                self.directive_branch[d.index] = parent
                stack.append(g)
            elif d.name in lexer.CONDITIONAL_BRANCHES:
                if not stack:
                    self.errors.append((d, f"#{d.name} without #if"))
                    self.directive_branch[d.index] = None
                    continue
                g = stack[-1]
                prev = g.branches[-1]
                prev.end_line = d.line - 1
                br = Branch(g, d, len(g.branches))
                g.branches.append(br)
                self.directive_group[d.index] = g
                self.directive_branch[d.index] = g.parent
            elif d.name == "endif":
                if not stack:
                    self.errors.append((d, "#endif without #if"))
                    self.directive_branch[d.index] = None
                    continue
                g = stack.pop()
                g.branches[-1].end_line = d.line - 1
                g.endif = d
                self.directive_group[d.index] = g
                self.directive_branch[d.index] = g.parent
            else:
                self.directive_branch[d.index] = parent
                (parent.children if parent else self.top).append(d)
                if d.name == "define":
                    self._add_macro(d)
                elif d.name in ("include", "include_next", "import"):
                    self._add_include(d)
        for g in stack:
            g.branches[-1].end_line = self.source.line_count()
            self.errors.append((g.opener, f"#{g.opener.name} without #endif"))
        self._classify_lines()
        self._mark_code()
        self.recompute_levels()

    def recompute_levels(self):
        self.directive_level = {}
        for g in self.groups:
            self._set_levels(g)

    def mark_guard(self, group):
        """An include guard counts as a block that guards code, whatever its
        header holds, as does the #else of checks that wrap the rest of the
        header in it."""
        group.guards_code = True
        group.is_guard = True
        checks = self.wrapping_checks(group)
        if checks is not None:
            checks.branches[-1].wraps_header = True
        self.recompute_levels()

    def wrapping_checks(self, guard):
        """The checks that wrap the rest of a header in its include guard: a
        block that ends the guard's branch, whose branches but the last hold
        an #error alone, and whose last, an #else, holds the rest."""
        body = guard.branches[0]
        if not body.children:
            return None
        g = body.children[-1]
        if isinstance(g, lexer.Directive) or len(g.branches) < 2:
            return None
        if g.branches[-1].directive.name != "else":
            return None
        for br in g.branches[:-1]:
            if br.has_code or not br.children or not all(
                isinstance(c, lexer.Directive) and c.name == "error" for c in br.children
            ):
                return None
        if any(self.token_branch.get(t.index) is body and t.line > g.last_line
               for t in self.lexed.code):
            return None
        return g

    def _add_macro(self, d):
        toks = d.tokens
        if not toks or toks[0].kind != IDENT:
            self.errors.append((d, "#define without a macro name"))
            return
        name = toks[0]
        params = []
        param_toks = []
        variadic = False
        function_like = len(toks) > 1 and toks[1].is_punct("(") and toks[1].start == name.end
        body_start = 1
        # The parentheses of a function-like macro's parameter list.
        param_lp = param_rp = None
        if function_like:
            param_lp = toks[1]
            i = 2
            while i < len(toks) and not toks[i].is_punct(")"):
                t = toks[i]
                if t.kind == IDENT:
                    params.append(t.text)
                    param_toks.append(t)
                    if i + 1 < len(toks) and toks[i + 1].is_punct("..."):
                        variadic = True
                        i += 1
                elif t.is_punct("..."):
                    variadic = True
                i += 1
            body_start = i + 1
            param_rp = toks[i] if i < len(toks) else None
        m = Macro(d, name, params, variadic, toks[body_start:], function_like)
        m.param_toks = param_toks
        m.param_lp = param_lp
        m.param_rp = param_rp
        self.macros.append(m)
        self.macros_by_name.setdefault(m.name, []).append(m)

    def _add_include(self, d):
        if not d.tokens:
            return
        t = d.tokens[0]
        if t.kind == lexer.HEADER:
            self.includes.append(Include(d, t.text[1:-1], True, t))
        elif t.kind == STRING and t.text.startswith('"'):
            self.includes.append(Include(d, t.text[1:-1], False, t))
        else:
            # A computed include, such as #include MACRO.
            self.includes.append(Include(d, None, None, t))

    def _classify_lines(self):
        src = self.source
        kinds = [BLANK] * (src.line_count() + 2)
        for c in self.lexed.comments:
            for line in range(c.line, c.end_line + 1):
                if kinds[line] == BLANK:
                    kinds[line] = COMMENT
        for d in self.lexed.directives:
            for line in range(d.line, d.end_line + 1):
                kinds[line] = DIRECTIVE
        for t in self.lexed.code:
            for line in range(t.line, t.end_line + 1):
                kinds[line] = CODE
        self.line_kinds = kinds

    def _mark_code(self):
        # Groups come in the order of their openers, so an inner group's
        # branches overwrite the outer branch that holds them.
        line_branch = [None] * (self.source.line_count() + 2)
        for g in self.groups:
            for br in g.branches:
                for line in br.body_lines:
                    line_branch[line] = br
        self.line_branch = line_branch
        for t in self.lexed.code:
            br = line_branch[t.line]
            self.token_branch[t.index] = br
            while br is not None and not br.has_code:
                br.has_code = True
                br.group.guards_code = True
                br = br.group.parent

    @staticmethod
    def counts_no_level(br):
        """Whether a branch counts as no level for the indentation of the
        directives in it: one that holds code, at any depth, whatever its
        block's other branches hold, an include guard's, or the #else of
        checks that wrap the rest of a header."""
        return br.has_code or br.group.is_guard or br.wraps_header

    def _set_levels(self, g):
        level = 0
        for br in g.ancestors():
            if not self.counts_no_level(br):
                level += 1
        g.level = level
        for br in g.branches:
            self.directive_level[br.directive.index] = level
        if g.endif is not None:
            self.directive_level[g.endif.index] = level
        for br in g.branches:
            inner = level + (0 if self.counts_no_level(br) else 1)
            for child in br.children:
                if isinstance(child, lexer.Directive):
                    self.directive_level[child.index] = inner

    # Queries.

    def level_of(self, directive):
        return self.directive_level.get(directive.index, 0)

    def group_of(self, directive):
        return self.directive_group.get(directive.index)

    def enclosing_branch(self, directive):
        return self.directive_branch.get(directive.index)

    def branch_of_token(self, tok):
        return self.token_branch.get(tok.index)

    def macro(self, name):
        defs = self.macros_by_name.get(name)
        return defs[0] if defs else None

    def condition_tokens(self, directive):
        return directive.tokens

    def select(self, choose):
        """The code tokens of one configuration.

        choose(group) gives the index of the branch taken, or None for none.
        """
        chosen = {}

        def taken(br):
            while br is not None:
                g = br.group
                if g not in chosen:
                    chosen[g] = choose(g)
                if chosen[g] != br.index:
                    return False
                br = g.parent
            return True

        return [t for t in self.lexed.code if taken(self.token_branch.get(t.index))]

    def max_branches(self):
        best = 1
        for g in self.groups:
            n = len(g.branches)
            if g.branches[-1].directive.name != "else":
                n += 1
            best = max(best, n)
        return best


def directive_text(directive):
    """A directive's tokens after its name, joined with single spaces."""
    return join_tokens(directive.tokens)


def names_macro(lexed, tokens, i):
    """Whether tokens[i] is the name of a macro that '#define', '#undef',
    '#ifdef', '#ifndef', or 'defined' names, rather than a use of what the
    name stands for."""
    t = tokens[i]
    if t.directive < 0:
        return False
    d = lexed.directive_of(t)
    if d is not None and d.name in ("define", "undef", "ifdef", "ifndef", "elifdef",
                                    "elifndef") and d.tokens and d.tokens[0] is t:
        return True
    before = tokens[i - 1] if i > 0 else None
    if before is not None and before.text == "defined":
        return True
    return before is not None and before.text == "(" and i > 1 and tokens[i - 2].text == "defined"


def join_tokens(tokens):
    out = []
    prev = None
    for t in tokens:
        if prev is not None and (t.start > prev.end or _needs_space(prev, t)):
            out.append(" ")
        out.append(t.text)
        prev = t
    return "".join(out)


def _needs_space(a, b):
    return a.kind in (IDENT, NUMBER) and b.kind in (IDENT, NUMBER)


def classify_tokens_as_specifiers(tokens, is_type_name=None, specifier_macros=()):
    """What a macro body stands for in a declaration.

    Returns "empty", "attribute", "specifier", "type", or None for anything
    else, such as an expression.
    """
    if not tokens:
        return "empty"
    kinds = set()
    i = 0
    n = len(tokens)
    while i < n:
        t = tokens[i]
        if t.kind == IDENT and t.text in ATTRIBUTE_KEYWORDS:
            kinds.add("attribute")
            i += 1
            if i < n and tokens[i].is_punct("("):
                i = _skip_parens(tokens, i)
            continue
        if t.is_punct("[") and i + 1 < n and tokens[i + 1].is_punct("["):
            depth = 0
            while i < n:
                if tokens[i].is_punct("["):
                    depth += 1
                elif tokens[i].is_punct("]"):
                    depth -= 1
                    if depth == 0:
                        break
                i += 1
            kinds.add("attribute")
            i += 1
            continue
        if t.kind == IDENT and t.text in SPECIFIER_KEYWORDS:
            kinds.add("specifier")
            i += 1
            continue
        if t.kind == IDENT and t.text in TYPE_KEYWORDS:
            kinds.add("type")
            i += 1
            if t.text in ("struct", "union", "enum") and i < n and tokens[i].kind == IDENT:
                i += 1
            elif t.text in ("_Atomic", "_BitInt", "typeof", "__typeof__", "__typeof",
                            "typeof_unqual") and i < n and tokens[i].is_punct("("):
                i = _skip_parens(tokens, i)
            continue
        if t.kind == IDENT and t.text in specifier_macros:
            kinds.add(specifier_macros[t.text])
            i += 1
            if i < n and tokens[i].is_punct("("):
                i = _skip_parens(tokens, i)
            continue
        if t.kind == IDENT and is_type_name is not None and is_type_name(t.text):
            kinds.add("type")
            i += 1
            continue
        if t.is_punct("*") and "type" in kinds:
            i += 1
            continue
        return None
    if "type" in kinds:
        return "type"
    if "specifier" in kinds:
        return "specifier"
    return "attribute"


def _skip_parens(tokens, i):
    depth = 0
    n = len(tokens)
    while i < n:
        if tokens[i].is_punct("("):
            depth += 1
        elif tokens[i].is_punct(")"):
            depth -= 1
            if depth == 0:
                return i + 1
        i += 1
    return n


ATTRIBUTE_KEYWORDS = {
    "__attribute__", "__attribute", "__declspec", "_Alignas", "alignas", "__extension__",
    "__asm__", "__asm", "asm",
}

SPECIFIER_KEYWORDS = {
    "static", "extern", "_Thread_local", "thread_local", "__thread", "inline", "__inline",
    "__inline__", "_Noreturn", "noreturn", "const", "volatile", "restrict", "__restrict",
    "__restrict__", "__volatile__", "__const", "__const__", "register", "auto", "constexpr",
    "__forceinline", "__cdecl", "__stdcall", "__fastcall", "__vectorcall",
}

TYPE_KEYWORDS = {
    "void", "char", "short", "int", "long", "float", "double", "signed", "unsigned", "_Bool",
    "bool", "_Complex", "_Imaginary", "__int128", "_Float16", "_Float32", "_Float64",
    "_Float128", "_Float32x", "_Float64x", "__float128", "__fp16", "__bf16", "_Decimal32",
    "_Decimal64", "_Decimal128", "struct", "union", "enum", "_Atomic", "_BitInt", "typeof",
    "__typeof__", "__typeof", "typeof_unqual", "__signed", "__signed__", "__auto_type",
    "__builtin_va_list", "__int64", "__int32", "__int16", "__int8",
}

_ = (NUMBER, PUNCT)
