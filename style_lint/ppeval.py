"""Evaluating #if conditions, for when the compiler cannot say which
branches are active."""

from .lexer import CHAR, IDENT, NUMBER, PUNCT

PRECEDENCE = {
    "||": 1, "&&": 2, "|": 3, "^": 4, "&": 5, "==": 6, "!=": 6, "<": 7, ">": 7, "<=": 7,
    ">=": 7, "<<": 8, ">>": 8, "+": 9, "-": 9, "*": 10, "/": 10, "%": 10,
}


class EvalError(Exception):
    pass


def parse_int(text):
    t = text.replace("'", "").rstrip("uUlLzZ")
    try:
        if t.lower().startswith("0x"):
            return int(t, 16)
        if t.lower().startswith("0b"):
            return int(t[2:], 2)
        if len(t) > 1 and t.startswith("0"):
            return int(t, 8)
        return int(t)
    except ValueError as e:
        raise EvalError(text) from e


class Evaluator:
    def __init__(self, macros):
        # macros: name -> list of body tokens, or None for function-like ones.
        self.macros = macros

    def evaluate(self, tokens):
        self.toks = list(tokens)
        self.pos = 0
        value = self.ternary()
        if self.pos != len(self.toks):
            raise EvalError("trailing tokens")
        return value

    def peek(self):
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def take(self):
        t = self.peek()
        if t is None:
            raise EvalError("unexpected end")
        self.pos += 1
        return t

    def ternary(self):
        cond = self.binary(1)
        t = self.peek()
        if t is not None and t.kind == PUNCT and t.text == "?":
            self.take()
            a = self.ternary()
            t = self.take()
            if t.text != ":":
                raise EvalError("expected ':'")
            b = self.ternary()
            return a if cond else b
        return cond

    def binary(self, min_prec):
        left = self.unary()
        while True:
            t = self.peek()
            if t is None or t.kind != PUNCT or t.text not in PRECEDENCE:
                return left
            prec = PRECEDENCE[t.text]
            if prec < min_prec:
                return left
            self.take()
            right = self.binary(prec + 1)
            left = self.apply(t.text, left, right)

    @staticmethod
    def apply(op, a, b):
        if op == "||":
            return int(bool(a) or bool(b))
        if op == "&&":
            return int(bool(a) and bool(b))
        if op in ("/", "%") and b == 0:
            return 0
        return {
            "|": lambda: a | b, "^": lambda: a ^ b, "&": lambda: a & b,
            "==": lambda: int(a == b), "!=": lambda: int(a != b), "<": lambda: int(a < b),
            ">": lambda: int(a > b), "<=": lambda: int(a <= b), ">=": lambda: int(a >= b),
            "<<": lambda: a << b if b < 256 else 0, ">>": lambda: a >> b if b >= 0 else 0,
            "+": lambda: a + b, "-": lambda: a - b, "*": lambda: a * b,
            "/": lambda: int(a / b), "%": lambda: a % b,
        }[op]()

    def unary(self):
        t = self.take()
        if t.kind == PUNCT:
            if t.text == "(":
                v = self.ternary()
                if self.take().text != ")":
                    raise EvalError("expected ')'")
                return v
            if t.text == "!":
                return int(not self.unary())
            if t.text == "~":
                return ~self.unary()
            if t.text == "-":
                return -self.unary()
            if t.text == "+":
                return self.unary()
            raise EvalError(t.text)
        if t.kind == NUMBER:
            return parse_int(t.text)
        if t.kind == CHAR:
            body = t.text.split("'", 1)[1][:-1]
            return ord(body[-1]) if body else 0
        if t.kind == IDENT:
            if t.text == "defined":
                n = self.take()
                if n.kind == PUNCT and n.text == "(":
                    name = self.take()
                    self.take()
                else:
                    name = n
                return int(name.text in self.macros)
            if t.text in ("__has_include", "__has_include_next", "__has_attribute",
                          "__has_builtin", "__has_feature", "__has_extension",
                          "__has_c_attribute", "__has_cpp_attribute", "__has_embed",
                          "__has_declspec_attribute"):
                n = self.peek()
                if n is not None and n.text == "(":
                    depth = 0
                    while True:
                        x = self.take()
                        if x.text == "(":
                            depth += 1
                        elif x.text == ")":
                            depth -= 1
                            if depth == 0:
                                break
                return 0
            body = self.macros.get(t.text)
            n = self.peek()
            if n is not None and n.text == "(" and t.text in self.macros and body is None:
                # A function-like macro: skip its arguments.
                depth = 0
                while True:
                    x = self.take()
                    if x.text == "(":
                        depth += 1
                    elif x.text == ")":
                        depth -= 1
                        if depth == 0:
                            break
                return 0
            if body:
                if len(body) == 1 and body[0].kind == NUMBER:
                    return parse_int(body[0].text)
                try:
                    return Evaluator(self.macros).evaluate(body)
                except (EvalError, RecursionError):
                    return 0
            return 0
        raise EvalError(t.text)


def _stops(br):
    """Whether a branch holds an #error alone, which stops every build that
    reaches it: no build goes on past it, so none counts as taking it."""
    return not br.has_code and bool(br.children) and all(
        hasattr(c, "hash") and c.name == "error" for c in br.children
    )


def active_branches(pp, predefined):
    """Which branch of each group is active, by evaluating conditions with
    the macros defined before them in this file, and predefined ones. A
    branch that holds an #error alone is never taken, as when it tests a
    revision that another file works out, which reads as 0 here."""
    from .lexer import Token

    macros = {}
    for name, value in predefined.items():
        macros[name] = [Token(NUMBER, str(value), 0, 0, 0, 0, 0, 0)] if isinstance(value, int) else []
    chosen = {}
    taken_stack = []

    def active():
        return all(taken_stack)

    group_state = {}
    for d in pp.lexed.directives:
        name = d.name
        if name in ("if", "ifdef", "ifndef"):
            g = pp.group_of(d)
            outer = active()
            take = False
            if outer:
                take = _test(name, d, macros) and not _stops(g.branches[0])
            group_state[g] = [outer, take]
            chosen[g] = 0 if take else None
            taken_stack.append(take)
        elif name in ("elif", "elifdef", "elifndef", "else"):
            g = pp.group_of(d)
            if g is None or g not in group_state:
                continue
            outer, done = group_state[g]
            take = False
            index = next(i for i, br in enumerate(g.branches) if br.directive is d)
            if outer and not done:
                take = True if name == "else" else _test(name[2:] if name != "elif" else "if", d,
                                                         macros)
                take = take and not _stops(g.branches[index])
            if take:
                group_state[g][1] = True
                chosen[g] = index
            if taken_stack:
                taken_stack[-1] = take
        elif name == "endif":
            if taken_stack:
                taken_stack.pop()
        elif name == "define" and active():
            toks = d.tokens
            if toks and toks[0].kind == IDENT:
                function_like = len(toks) > 1 and toks[1].text == "(" and toks[1].start == toks[0].end
                macros[toks[0].text] = None if function_like else toks[1:]
        elif name == "undef" and active():
            if d.tokens:
                macros.pop(d.tokens[0].text, None)
    return chosen


def _test(kind, d, macros):
    if kind == "ifdef":
        return bool(d.tokens) and d.tokens[0].text in macros
    if kind == "ifndef":
        return bool(d.tokens) and d.tokens[0].text not in macros
    try:
        return bool(Evaluator(macros).evaluate(d.tokens))
    except (EvalError, RecursionError):
        return False
