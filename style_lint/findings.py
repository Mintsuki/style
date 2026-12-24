"""Findings, and the registry of the rules that make them."""

import fnmatch


class RuleInfo:
    def __init__(self, rule_id, section, summary, judgement=False):
        self.id = rule_id
        self.section = section
        self.summary = summary
        self.judgement = judgement


RULES = {}


def register(rule_id, section, summary, judgement=False):
    if rule_id in RULES:
        raise ValueError(f"rule {rule_id} registered twice")
    RULES[rule_id] = RuleInfo(rule_id, section, summary, judgement)
    return rule_id


class Finding:
    __slots__ = ("rule", "path", "line", "col", "message", "anchor", "symbol", "display")

    def __init__(self, rule, path, line, col, message, anchor="", symbol=None, display=None):
        if rule not in RULES:
            raise KeyError(f"unknown rule {rule}")
        self.rule = rule
        self.path = path
        self.display = display if display is not None else path
        self.line = line
        self.col = col
        self.message = message
        self.anchor = anchor
        self.symbol = symbol

    @property
    def judgement(self):
        return RULES[self.rule].judgement

    def key(self):
        return (self.path, self.line, self.col, self.rule, self.message)

    def sort_key(self):
        return (self.display, self.line, self.col, self.rule, self.message)

    def format(self):
        tag = " (judgement)" if self.judgement else ""
        col = self.col + 1 if self.col is not None else 1
        return f"{self.display}:{self.line}:{col}: [{self.rule}]{tag} {self.message}"

    def as_dict(self):
        return {
            "file": self.display,
            "line": self.line,
            "column": (self.col or 0) + 1,
            "rule": self.rule,
            "judgement": self.judgement,
            "message": self.message,
            "symbol": self.symbol,
        }

    def __repr__(self):
        return f"Finding({self.format()})"


def rule_matches(pattern, rule_id):
    return fnmatch.fnmatchcase(rule_id, pattern)


def dedupe(findings):
    seen = set()
    out = []
    for f in findings:
        k = f.key()
        if k in seen:
            continue
        seen.add(k)
        out.append(f)
    return out
