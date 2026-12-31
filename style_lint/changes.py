"""What changed since a revision, as Git gives it, and what a run finds of it.

The project is linted twice, side by side: as the work tree has it, and as the
revision has it, in a scratch directory. What the change is told of is what is
on the lines that it adds or changes, and what only the work tree's run finds,
but for what comes with a revert.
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
# What Git writes in the message of a revert.
REVERT = "^This reverts commit [0-9a-f]{40}"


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


def _lint_revision(pipe, config, paths, options, root):
    """Send what a run finds in a revision's tree, in a process of its own."""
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


@contextlib.contextmanager
def _run_over(config, revision, names, options):
    """Lint the project as a revision has it, or the files of these names, side
    by side with the caller, and give what waits for the count of each finding."""
    with _checkout(config.root, revision) as root:
        paths = None
        if names is not None:
            paths = [os.path.join(root, name) for name in names]
            paths = [p for p in paths if os.path.isfile(p)]
        # Each run gets as many processes as there are jobs, as neither keeps
        # them busy all the time.
        context = multiprocessing.get_context("fork")
        receiver, sender = context.Pipe(duplex=False)
        process = context.Process(target=_lint_revision,
                                  args=(sender, config, paths, options, root))
        process.start()
        sender.close()

        def wait():
            try:
                found = receiver.recv()
            except EOFError:
                found = "it ended early"
            if isinstance(found, str):
                raise ChangesError(f"the run over {revision} failed: {found}")
            return found

        try:
            yield wait
        finally:
            receiver.close()
            process.join()


def _brought_by_reverts(config, revision, names, options):
    """The count of each finding that the reverts since a revision bring."""
    reverts = _git(config.root, "log", "--format=%H", "--extended-regexp", f"--grep={REVERT}",
                   "--end-of-options", f"{revision}..HEAD", "--")
    brought = collections.Counter()
    for commit in reverts.split():
        with (_run_over(config, f"{commit}^", names, options) as before,
              _run_over(config, commit, names, options) as after):
            brought += after() - before()
    return brought


def _take(counts, key):
    """Whether a finding is among those counted, which then has one less."""
    if counts[key] == 0:
        return False
    counts[key] -= 1
    return True


def lint_changes(config, changes, paths, options):
    """Lint the project, or the given files of it, and keep the findings that
    the changes bring."""
    from .runner import lint

    where = config.rel(config.path) if config.path is not None else None
    wanted = [config.rel(p) for p in paths] if paths is not None else None
    if not any((path in wanted if wanted is not None else config.selects(path)) or path == where
               for path in changes.paths):
        return lint(config, [], options)
    old_names = None
    if wanted is not None:
        old_names = [changes.old_names.get(p, p) for p in wanted]
    with _run_over(config, changes.revision, old_names, options) as wait:
        result = lint(config, paths, options)
        before = wait()
    kept = []
    for f in result.findings:
        path = config.rel(f.path) if f.rule.startswith("config.") else f.display
        if f.line in changes.lines.get(path, ()):
            kept.append(f)
            continue
        if not _take(before, _identity(f, changes.old_names.get(f.display, f.display),
                                       config.root)):
            kept.append(f)
    if kept:
        reverted = _brought_by_reverts(config, changes.revision, wanted, options)
        kept = [f for f in kept if not _take(reverted, _identity(f, f.display, config.root))]
    result.findings = kept
    return result
