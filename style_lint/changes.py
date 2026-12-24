"""The lines changed since a revision, as Git gives them."""

import re
import subprocess

HUNK_RE = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")


class ChangesError(Exception):
    pass


def changed_lines(root, revision):
    """The lines that the work tree adds to a revision or changes in it, by
    file: {path relative to root: {line, ...}}."""
    argv = ["git", "-C", root, "-c", "core.quotePath=false", "diff", "--unified=0", "--no-color",
            "--no-ext-diff", "--no-textconv", "--no-renames", "--relative", "--src-prefix=a/",
            "--dst-prefix=b/", "--end-of-options", revision, "--"]
    try:
        p = subprocess.run(argv, capture_output=True)
    except FileNotFoundError as e:
        raise ChangesError("Git is not installed") from e
    if p.returncode != 0:
        said = p.stderr.decode("utf-8", errors="replace").strip()
        raise ChangesError(f"no changes since {revision!r}: {said}")
    out = {}
    lines = None
    left = 0
    for line in p.stdout.decode("utf-8", errors="surrogateescape").split("\n"):
        if left > 0 and line.startswith("+"):
            # An added line may itself read as a header.
            left -= 1
        elif line.startswith("+++ "):
            name = line[4:].rstrip("\t")
            lines = out.setdefault(name[2:], set()) if name.startswith("b/") else None
        elif lines is not None:
            m = HUNK_RE.match(line)
            if m is not None:
                first = int(m.group(1))
                left = int(m.group(2)) if m.group(2) is not None else 1
                lines.update(range(first, first + left))
    return out
