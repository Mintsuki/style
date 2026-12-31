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
    """Runs over what changed since a revision, in a repository whose first
    commit holds a finding on the second line of src/old.c."""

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

    def lint(self, *args, config="style_lint.toml", rev="HEAD", rules=("layout.tab", "config.*"),
             semantic=False):
        out, err = io.StringIO(), io.StringIO()
        options = [x for rule in rules for x in ("--rule", rule)]
        if not semantic:
            options.append("--no-semantic")
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = main(["--config", os.path.join(self.root, config), "--no-build", *options,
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
        self.assertIn("0 findings in 2 files", err)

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

    def test_a_line_left_alone(self):
        # The second function no longer has the blank line above it.
        rules = ["layout.function-gap"]
        self.write("src/f.c", "void f(void) {\n}\n\nvoid g(void) {\n}\n")
        self.commit()
        self.write("src/f.c", "void f(void) {\n}\nvoid g(void) {\n}\n")
        self.assertEqual(self.lint(rules=rules)[:2], (1, ["src/f.c:3"]))
        # As it was before, it is no finding of the change.
        self.commit()
        self.write("src/f.c", "int x;\n\nvoid f(void) {\n}\nvoid g(void) {\n}\n")
        self.assertEqual(self.lint(rules=rules)[:2], (0, []))

    def test_one_more_of_the_same(self):
        # Only as many as there were before are taken for older ones.
        rules = ["layout.function-gap"]
        self.write("src/f.c", "void f(void) {\n}\nvoid g(void) {\n}\n\nvoid g(void) {\n}\n")
        self.commit()
        self.write("src/f.c", "void f(void) {\n}\nvoid g(void) {\n}\nvoid g(void) {\n}\n")
        self.assertEqual(self.lint(rules=rules)[:2], (1, ["src/f.c:5"]))

    def test_an_older_finding_on_a_changed_line(self):
        self.write("src/old.c", "int a;\n\tint b, d;\nint c;\n")
        self.assertEqual(self.lint()[:2], (1, ["src/old.c:2"]))

    def test_a_file_left_alone(self):
        # The definition changes, and its prototype is in another file.
        self.write("src/f.h", "#ifndef F_H\n#define F_H\n\nint f(int a);\n\n#endif\n")
        self.write("src/f.c", "int f(int a) {\n    return a;\n}\n")
        self.write("style_lint.toml", CONFIG.replace('"]', '", "src/**/*.h"]'))
        self.commit()
        self.write("src/f.c", "int f(int b) {\n    return b;\n}\n")
        self.assertEqual(self.lint(rules=["decl.prototype-match"])[:2], (1, ["src/f.h:4"]))

    def test_messages_that_name_lines(self):
        rules = ["name.shadow"]
        text = "int count;\n\nvoid f(void) {\n    int count = 0;\n    count++;\n}\n"
        self.write("src/f.c", text)
        self.commit()
        self.write("src/f.c", "int other;\n" + text)
        self.assertEqual(self.lint(rules=rules)[:2], (0, []))

    def test_messages_that_name_places(self):
        # The definition that the finding on the prototype names has moved.
        self.write("src/f.h", "#ifndef F_H\n#define F_H\n\nint f(int a);\n\n#endif\n")
        text = "int f(int b) {\n    return b;\n}\n"
        self.write("src/f.c", text)
        self.write("style_lint.toml", CONFIG.replace('"]', '", "src/**/*.h"]'))
        self.commit()
        self.write("src/f.c", "int other;\n" + text)
        self.assertEqual(self.lint(rules=["decl.prototype-match"])[:2], (0, []))

    def test_first_use_that_moves(self):
        # What a file does not include is reported where it first uses it.
        rules = ["include.what-you-use"]
        uses = "int f(void) {\n    return EOF;\n}\n\nint g(void) {\n    return EOF - 1;\n}\n"
        self.write("src/f.c", uses)
        self.commit()
        self.write("src/f.c", uses.replace("EOF", "0", 1))
        self.assertEqual(self.lint(rules=rules, semantic=True)[:2], (0, []))
        self.write("src/f.c", uses + "\nvoid *h(void) {\n    return NULL;\n}\n")
        self.assertEqual(self.lint(rules=rules, semantic=True)[:2], (1, ["src/f.c:10"]))

    def test_what_a_revert_brings(self):
        rules = ["layout.tab", "layout.function-gap"]
        functions = "void f(void) {\n}\nvoid g(void) {\n}\n"
        self.write("src/f.c", functions)
        self.commit()
        # The revert brings a finding back on a line that it changes, and one
        # on a line that it leaves alone.
        self.write("src/old.c", "int a;\nint b;\nint c;\n")
        self.write("src/f.c", functions.replace("}\nvoid", "}\n\nvoid"))
        self.commit()
        self.git("revert", "--no-edit", "HEAD")
        self.assertEqual(self.lint(rules=rules, rev="HEAD~1")[:2], (0, []))
        path = os.path.join(self.root, "src/old.c")
        self.assertEqual(self.lint(path, rules=rules, rev="HEAD~1")[:2], (0, []))
        # What comes on top of it is no part of it.
        self.write("src/old.c", "int a;\n\tint b;\nint c;\n\tint b;\n")
        self.commit()
        self.assertEqual(self.lint(rules=rules, rev="HEAD~2")[:2], (1, ["src/old.c:4"]))

    def test_a_commit_that_does_what_a_revert_would(self):
        self.write("src/old.c", "int a;\nint b;\nint c;\n")
        self.commit()
        self.write("src/old.c", "int a;\n\tint b;\nint c;\n")
        self.commit()
        self.assertEqual(self.lint(rev="HEAD~1")[:2], (1, ["src/old.c:2"]))

    def test_renamed_file(self):
        self.git("mv", "src/old.c", "src/young.c")
        self.assertEqual(self.lint()[:2], (0, []))
        self.write("src/young.c", "int a;\n\tint b;\nint c;\n\tint e;\n")
        self.assertEqual(self.lint()[:2], (1, ["src/young.c:4"]))

    def test_headers_that_git_does_not_track(self):
        # What the revision's code includes of them is found as it is now.
        self.write(".gitignore", "/fetched\n/src/made.h\n")
        self.write("fetched/lib.h", "typedef int number;\n")
        self.write("src/made.h", "typedef int digit;\n")
        self.write("style_lint.toml",
                   CONFIG + '[build]\nflags = ["-I", "fetched", "-I", "src"]\n')
        text = ("#include <lib.h>\n#include <made.h>\n\nint f(number n, digit d) {\n"
                "    if (n) {\n        return d;\n    }\n    return 0;\n}\n")
        self.write("src/f.c", text)
        self.commit()
        self.write("src/f.c", text + "\nint x;\n")
        self.assertEqual(self.lint(rules=["type.truth", "tool.parse"], semantic=True)[:2],
                         (0, []))

    def test_the_repository_is_left_alone(self):
        self.write("src/old.c", "int a;\n\tint b;\nint c;\n\tint e;\n")
        self.write("src/untracked.c", "int x;\n")

        def state():
            out = subprocess.run(["git", "-C", self.root, "status", "--porcelain=v2", "--branch"],
                                 capture_output=True, check=True).stdout
            trees = subprocess.run(["git", "-C", self.root, "worktree", "list"],
                                   capture_output=True, check=True).stdout
            with open(os.path.join(self.root, ".git", "index"), "rb") as f:
                return out, trees, f.read()

        before = state()
        self.assertEqual(self.lint()[:2], (1, ["src/old.c:4"]))
        self.assertEqual(state(), before)

    def test_unknown_revision(self):
        status, found, err = self.lint(rev="no-such-revision")
        self.assertEqual((status, found), (2, []))
        self.assertIn("no-such-revision", err)
