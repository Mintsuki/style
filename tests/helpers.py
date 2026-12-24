"""Shared helpers for the tests."""

import os
import resource
import shutil
import signal
import sys
import tempfile
import textwrap
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from style_lint.config import Config  # noqa: E402
from style_lint.runner import Options, lint  # noqa: E402

# A runaway, such as the parser once had, fails its test rather than filling
# the memory or hanging the run: the tests' process, and the compilers it
# runs, get 4 GiB of address space each, and each lint 60 seconds.
MEMORY = 4 << 30
SECONDS = 60

_hard = resource.getrlimit(resource.RLIMIT_AS)[1]
resource.setrlimit(resource.RLIMIT_AS, (
    MEMORY if _hard == resource.RLIM_INFINITY else min(MEMORY, _hard), _hard
))


def _timeout(signum, frame):
    raise TimeoutError(f"the lint took over {SECONDS} seconds")


def code(text):
    """A test's code, written indented in the test, at column 0."""
    text = textwrap.dedent(text)
    if text.startswith("\n"):
        text = text[1:]
    return text


def run(files, config=None, rules=None, semantic=False, build=False):
    """Lint files, a mapping of paths to their text, in a scratch project.

    Returns the findings, as (path, line, column, rule) tuples, the column
    1-based as the linter prints it.
    """
    root = tempfile.mkdtemp(prefix="style_lint_test_")
    try:
        for path, text in files.items():
            full = os.path.join(root, path)
            os.makedirs(os.path.dirname(full), exist_ok=True)
            with open(full, "w", encoding="utf-8", newline="") as f:
                f.write(text)
        data = dict(config or {})
        cfg = Config(root, data)
        options = Options(semantic=semantic, build=build, rules=rules)
        previous = signal.signal(signal.SIGALRM, _timeout)
        signal.alarm(SECONDS)
        try:
            result = lint(cfg, sorted(os.path.join(root, p) for p in files), options)
        finally:
            signal.alarm(0)
            signal.signal(signal.SIGALRM, previous)
        return [(f.display, f.line, f.col + 1, f.rule) for f in result.findings], result
    finally:
        shutil.rmtree(root, ignore_errors=True)


class LintCase(unittest.TestCase):
    """Assertions over the exact findings for some code."""

    path = "src/t.c"
    rules = None
    config = None

    def findings(self, text, path=None, rules=None, config=None, files=None, semantic=False,
                 build=False):
        path = path or self.path
        all_files = {path: text}
        if files:
            all_files.update(files)
        found, _ = run(all_files, config if config is not None else self.config,
                       rules if rules is not None else self.rules, semantic, build)
        return found

    def check(self, text, expected, path=None, rules=None, config=None, files=None,
              semantic=False, build=False):
        """expected: (line, column, rule) for the file under test, or
        (path, line, column, rule) for others."""
        path = path or self.path
        found = self.findings(text, path, rules, config, files, semantic, build)
        got = []
        for p, line, col, rule in found:
            got.append((line, col, rule) if p == path else (p, line, col, rule))
        self.assertEqual(sorted(got, key=str), sorted(expected, key=str),
                         f"\n--- code ---\n{text}")

    def clean(self, text, **kw):
        self.check(text, [], **kw)
