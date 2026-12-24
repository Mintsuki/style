"""Source files: their text, lines, and kinds."""

import bisect
import os

C_SOURCE = "c"
C_HEADER = "h"
ASM = "asm"
DOC = "doc"
OTHER = "other"


def kind_of(path):
    ext = os.path.splitext(path)[1]
    if ext == ".c":
        return C_SOURCE
    if ext == ".h":
        return C_HEADER
    if ext in (".S", ".s", ".asm", ".sx"):
        return ASM
    if ext in (".md", ".txt", ".rst") or os.path.basename(path) in ("README", "ChangeLog"):
        return DOC
    return OTHER


class Source:
    """A file's text, split into physical lines.

    Columns are 0-based character offsets into a line, lines are 1-based.
    """

    def __init__(self, path, text, display=None, kind=None):
        self.path = path
        self.display = display if display is not None else path
        self.text = text
        self.kind = kind if kind is not None else kind_of(path)
        if text:
            self.lines = text.split("\n")
            # A final newline does not start another line.
            if text.endswith("\n"):
                self.lines.pop()
        else:
            self.lines = []
        self.line_starts = []
        pos = 0
        for line in self.lines:
            self.line_starts.append(pos)
            pos += len(line) + 1
        if not self.line_starts:
            self.line_starts.append(0)

    @classmethod
    def from_file(cls, path, display=None):
        with open(path, "rb") as f:
            data = f.read()
        text = data.decode("utf-8", errors="surrogateescape")
        return cls(path, text, display)

    @property
    def is_c(self):
        return self.kind in (C_SOURCE, C_HEADER)

    def position(self, offset):
        """The (line, column) of an offset."""
        n = bisect.bisect_right(self.line_starts, offset) - 1
        if n < 0:
            n = 0
        return n + 1, offset - self.line_starts[n]

    def offset(self, line, col):
        return self.line_starts[line - 1] + col

    def line(self, n):
        if 1 <= n <= len(self.lines):
            return self.lines[n - 1]
        return ""

    def line_count(self):
        return len(self.lines)
