"""Helpers for looking at what the parser makes of code."""

from . import cst
from .cparse import Symbols, parse_tokens
from .lexer import Token, lex
from .pp import PPModel
from .source import Source


def dump(node, indent=0, out=None):
    lines = [] if out is None else out
    pad = "  " * indent
    if node is None:
        lines.append(pad + "None")
    elif isinstance(node, Token):
        lines.append(pad + repr(node.text))
    elif isinstance(node, cst.Node):
        extra = ""
        for name in node._fields:
            value = getattr(node, name)
            if isinstance(value, Token):
                extra += f" {name}={value.text!r}"
            elif isinstance(value, str):
                extra += f" {name}={value!r}"
        lines.append(f"{pad}{node.kind}{extra} [{node.first.line}:{node.first.col}"
                     f"-{node.last.end_line}:{node.last.end_col}]" if node.first else
                     f"{pad}{node.kind}{extra}")
        for child in node.children():
            dump(child, indent + 1, lines)
    else:
        lines.append(pad + repr(node))
    if out is None:
        return "\n".join(lines)
    return None


def parse_text(text, path="t.c", symbols=None):
    src = Source(path, text)
    lexed = lex(src)
    pp = PPModel(lexed)
    tokens = pp.select(lambda g: 0)
    return parse_tokens(tokens, symbols or Symbols())
