import contextlib
import io
import os
import shutil
import subprocess
import tempfile
import unittest

import helpers  # noqa: F401
from style_lint.cli import main

CONFIG = '[files]\ninclude = ["src/**/*.c"]\n'


@unittest.skipUnless(shutil.which("git"), "Git is not installed")
class ChangedSince(unittest.TestCase):
    """Runs over the lines changed since a revision, in a repository whose
    first commit holds a finding on the second line of src/old.c."""

    def setUp(self):
        self.root = tempfile.mkdtemp(prefix="style_lint_test_")
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.git("init", "-q")
        self.write("style_lint.toml", CONFIG)
        self.write("src/old.c", "int a;\n\tint b;\nint c;\n")
        self.write("src/other.c", "\tint d;\n")
        self.commit()

    def git(self, *args):
        subprocess.run(
            ["git", "-C", self.root, "-c", "user.name=Test", "-c", "user.email=test@example.org",
             "-c", "commit.gpgsign=false", *args], check=True, capture_output=True)

    def commit(self):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "A commit")

    def write(self, path, text):
        full = os.path.join(self.root, path)
        os.makedirs(os.path.dirname(full), exist_ok=True)
        with open(full, "w", encoding="utf-8") as f:
            f.write(text)

    def lint(self, *args, config="style_lint.toml", rev="HEAD"):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["--config", os.path.join(self.root, config), "--no-build",
                           "--no-semantic", "--rule", "layout.tab", "--rule", "config.*",
                           "--changed-since", rev, *args])
        return status, [":".join(x.split(":")[:2]) for x in out.getvalue().splitlines()], (
            err.getvalue())

    def test_nothing_changed(self):
        status, found, err = self.lint()
        self.assertEqual((status, found), (0, []))
        self.assertIn("0 findings in 0 files", err)

    def test_older_findings_are_left_alone(self):
        self.write("src/old.c", "int a;\n\tint b;\nint c;\nint e;\n")
        status, found, err = self.lint()
        self.assertEqual((status, found), (0, []))
        self.assertIn("0 findings in 1 files", err)

    def test_changed_and_added_lines(self):
        self.write("src/old.c", "int z;\nint a;\n\tint b;\n\tint c;\n")
        self.write("src/new.c", "int a;\n\tint b;\n")
        self.git("add", "-A")
        self.assertEqual(self.lint()[:2], (1, ["src/new.c:2", "src/old.c:4"]))

    def test_committed_changes(self):
        self.write("src/old.c", "\tint a;\n\tint b;\nint c;\n")
        self.commit()
        self.assertEqual(self.lint()[:2], (0, []))
        self.assertEqual(self.lint(rev="HEAD~1")[:2], (1, ["src/old.c:1"]))

    def test_removed_file(self):
        os.remove(os.path.join(self.root, "src/old.c"))
        self.assertEqual(self.lint()[:2], (0, []))

    def test_files_that_the_configuration_leaves_out(self):
        self.write("tools/new.c", "\tint a;\n")
        self.git("add", "-A")
        self.assertEqual(self.lint()[:2], (0, []))

    def test_named_files(self):
        self.write("src/old.c", "\tint a;\n\tint b;\nint c;\n")
        self.write("src/other.c", "\tint d;\n\tint e;\n")
        path = os.path.join(self.root, "src/other.c")
        self.assertEqual(self.lint(path)[:2], (1, ["src/other.c:2"]))

    def test_project_in_a_subdirectory(self):
        self.write("part/style_lint.toml", CONFIG)
        self.write("part/src/x.c", "int a;\n")
        self.commit()
        self.write("part/src/x.c", "int a;\n\tint b;\n")
        self.write("src/old.c", "\tint a;\n")
        self.assertEqual(self.lint(config="part/style_lint.toml")[:2], (1, ["src/x.c:2"]))

    def test_exceptions(self):
        self.write("src/old.c", "\tint a;\n\tint b;\nint c;\n")
        entry = '[[exception]]\nfile = "src/{}.c"\nrule = "layout.tab"\nreason = "A test."\n'
        self.write("style_lint.toml", CONFIG + entry.format("old"))
        self.assertEqual(self.lint()[:2], (0, []))
        # One that no longer matches anything in a file that changed goes.
        self.write("src/old.c", "int a;\nint b;\nint c;\n")
        self.assertEqual(self.lint()[:2], (1, ["style_lint.toml:3"]))

    def test_unknown_revision(self):
        status, found, err = self.lint(rev="no-such-revision")
        self.assertEqual((status, found), (2, []))
        self.assertIn("no-such-revision", err)
