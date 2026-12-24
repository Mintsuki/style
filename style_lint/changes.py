"""What changed since a revision, as Git gives it, and what a run finds of it.

The project is linted twice, side by side: as the work tree has it, and as the
revision has it, in a scratch directory. What the change is told of is what is
on the lines that it adds or changes, and what only the work tree's run finds.
"""

import collections
import contextlib
import multiprocessing
import os
import re
import subprocess
import tempfile

HUNK_RE = re.compile(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@")
# The lines that messages name, as in "line 5" and "src/f.c:5".
LINE_NUMBER_RE = re.compile(r"(\bline |\.\w+:)\d+")
# The rules that report what a file lacks where it first misses it, which may
# be anywhere.
FIRST_USE_RULES = {"include.what-you-use"}


class ChangesError(Exception):
    pass


class Changes:
    """What the work tree changes since a revision, by paths relative to the
    project's root."""

    def __init__(self, revision):
        self.revision = revision
        # The lines that each file adds or changes.
        self.lines = {}
        # The names that renamed files had, by the ones they have.
        self.old_names = {}
        # Every file that changed, by each name it has or had.
        self.paths = set()


def _git(directory, *args, env=None):
    argv = ["git", "-C", directory, "-c", "core.quotePath=false", *args]
    try:
        p = subprocess.run(argv, capture_output=True, env=dict(os.environ, **(env or {})))
    except FileNotFoundError as e:
        raise ChangesError("Git is not installed") from e
    if p.returncode != 0:
        said = p.stderr.decode("utf-8", errors="replace").strip()
        raise ChangesError(f"git {args[0]} failed: {said}")
    return p.stdout.decode("utf-8", errors="surrogateescape")


def read(root, revision):
    """The Changes since a revision."""
    text = _git(root, "diff", "--unified=0", "--no-color", "--no-ext-diff", "--no-textconv",
                "--find-renames", "--relative", "--src-prefix=a/", "--dst-prefix=b/",
                "--end-of-options", revision, "--")
    out = Changes(revision)
    lines = None
    old = None
    removed = added = 0
    for line in text.split("\n"):
        if removed > 0 and line.startswith("-"):
            # A changed line may itself read as a header.
            removed -= 1
        elif added > 0 and line.startswith("+"):
            added -= 1
        elif line.startswith("rename from "):
            old = line[len("rename from "):]
            out.paths.add(old)
        elif line.startswith("rename to "):
            new = line[len("rename to "):]
            out.old_names[new] = old
            out.paths.add(new)
        elif line.startswith(("--- a/", "+++ b/")):
            name = line[6:].rstrip("\t")
            out.paths.add(name)
            if line.startswith("+"):
                lines = out.lines.setdefault(name, set())
        elif line.startswith("+++ "):
            lines = None
        else:
            m = HUNK_RE.match(line)
            if m is not None:
                size = re.match(r"@@ -\d+(?:,(\d+))?", line).group(1)
                removed = int(size) if size is not None else 1
                first = int(m.group(1))
                added = int(m.group(2)) if m.group(2) is not None else 1
                if lines is not None:
                    lines.update(range(first, first + added))
    return out


@contextlib.contextmanager
def _checkout(root, revision):
    """The project's root as a revision has it, in a scratch directory, beside
    what the work tree holds that Git does not track, such as fetched headers.
    Neither the repository nor its index is touched."""
    top = _git(root, "rev-parse", "--show-toplevel").rstrip("\n")
    with tempfile.TemporaryDirectory(prefix="style_lint_") as scratch:
        scratch = os.path.realpath(scratch)
        tree = os.path.join(scratch, "tree")
        os.mkdir(tree)
        env = {"GIT_INDEX_FILE": os.path.join(scratch, "index")}
        _git(top, "read-tree", revision, env=env)
        _git(top, "checkout-index", "--all", "--quiet", f"--prefix={tree}/", env=env)
        untracked = _git(top, "ls-files", "-z", "--others", "--directory")
        modules = [e.split("\t", 1)[1] for e in _git(top, "ls-files", "-z", "--stage").split("\0")
                   if e.startswith("160000 ")]
        for name in [*untracked.split("\0"), *modules]:
            name = name.rstrip("/")
            link = os.path.join(tree, name)
            if name and not os.path.lexists(link):
                os.makedirs(os.path.dirname(link), exist_ok=True)
                os.symlink(os.path.join(top, name), link)
        yield os.path.normpath(os.path.join(tree, os.path.relpath(os.path.realpath(root), top)))


def _identity(finding, path, root):
    """What tells a finding from others wherever its line has moved to."""
    message = LINE_NUMBER_RE.sub(r"\1", finding.message.replace(root + os.sep, ""))
    text = finding.anchor.strip() if finding.rule not in FIRST_USE_RULES else ""
    return path, finding.rule, message, text


def _lint_before(pipe, config, paths, options, root):
    """Send what a run finds in the revision's tree, in a process of its own."""
    from .runner import lint

    try:
        config.root = root
        result = lint(config, paths, options)
        pipe.send(collections.Counter(_identity(f, f.display, root) for f in result.findings))
    except BaseException as e:
        pipe.send(f"{type(e).__name__}: {e}")
        raise
    finally:
        pipe.close()


def lint_changes(config, changes, paths, options):
    """Lint the project, or the given files of it, and keep the findings that
    the changes bring."""
    from .runner import lint

    where = config.rel(config.path) if config.path is not None else None
    wanted = [config.rel(p) for p in paths] if paths is not None else None
    if not any((path in wanted if wanted is not None else config.selects(path)) or path == where
               for path in changes.paths):
        return lint(config, [], options)
    with _checkout(config.root, changes.revision) as root:
        old_paths = None
        if wanted is not None:
            old_paths = [os.path.join(root, changes.old_names.get(p, p)) for p in wanted]
            old_paths = [p for p in old_paths if os.path.isfile(p)]
        # Each run gets as many processes as there are jobs, as neither keeps
        # them busy all the time.
        context = multiprocessing.get_context("fork")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_lint_before,
                                  args=(sender, config, old_paths, options, root))
        process.start()
        sender.close()
        try:
            result = lint(config, paths, options)
            before = receiver.recv()
        except EOFError:
            before = "it ended early"
        finally:
            receiver.close()
            process.join()
    if isinstance(before, str):
        raise ChangesError(f"the run over {changes.revision} failed: {before}")
    kept = []
    for f in result.findings:
        path = config.rel(f.path) if f.rule.startswith("config.") else f.display
        if f.line in changes.lines.get(path, ()):
            kept.append(f)
            continue
        key = _identity(f, changes.old_names.get(f.display, f.display), config.root)
        if before[key] > 0:
            before[key] -= 1
        else:
            kept.append(f)
    result.findings = kept
    return result
