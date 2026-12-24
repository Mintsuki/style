import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from helpers import LintCase
from style_lint.config import Config, ConfigError
from style_lint.runner import Options, lint

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class Exceptions(LintCase):
    rules = None

    def test_exception_suppresses(self):
        cfg = {"exception": [{"file": "src/t.c", "rule": "layout.tab", "reason": "A test."}]}
        self.check("\tint x;\n", [], config=cfg, rules=["layout.*"])

    def test_match_and_line(self):
        cfg = {"exception": [
            {"file": "src/*.c", "rule": "layout.tab", "match": "keep", "reason": "A test."},
        ]}
        self.check("\tint keep;\n\tint other;\n", [(2, 1, "layout.tab")], config=cfg,
                   rules=["layout.tab"])

    def test_unused_exception_is_reported(self):
        cfg = {"exception": [{"file": "src/t.c", "rule": "layout.tab", "reason": "A test."}]}
        found = self.findings("int x;\n", config=cfg)
        self.assertIn("config.unused-exception", {f[3] for f in found})

    def test_count(self):
        cfg = {"exception": [{"file": "src/t.c", "rule": "layout.tab", "count": 1,
                              "reason": "A test."}]}
        found = self.findings("\tint x;\n\tint y;\n", config=cfg)
        self.assertIn("config.exception-count", {f[3] for f in found})

    def test_unused_exception_of_a_chosen_rule(self):
        # A run narrowed to some rules still judges the exceptions of those.
        cfg = {"exception": [{"file": "src/t.c", "rule": "layout.tab", "reason": "A test."}]}
        found = self.findings("int x;\n", config=cfg, rules=["layout.tab", "config.*"])
        self.assertIn("config.unused-exception", {f[3] for f in found})

    def test_unused_exception_of_a_rule_not_run(self):
        # One whose rule did not run cannot be told unused.
        cfg = {"exception": [{"file": "src/t.c", "rule": "layout.tab", "reason": "A test."}]}
        found = self.findings("int x;\n", config=cfg, rules=["layout.indent", "config.*"])
        self.assertNotIn("config.unused-exception", {f[3] for f in found})

    def test_unused_exception_of_a_file_not_linted(self):
        # A run over some of the project's files judges only the exceptions
        # of those files.
        root = tempfile.mkdtemp(prefix="style_lint_test_")
        try:
            for name in ("a.c", "b.c"):
                os.makedirs(os.path.join(root, "src"), exist_ok=True)
                with open(os.path.join(root, "src", name), "w", encoding="utf-8") as f:
                    f.write("int x;\n")
            cfg = Config(root, {"exception": [
                {"file": "src/a.c", "rule": "layout.tab", "reason": "A test."},
                {"file": "src/b.c", "rule": "layout.tab", "reason": "A test."},
            ]})
            result = lint(cfg, [os.path.join(root, "src", "a.c")],
                          Options(semantic=False, build=False))
            unused = [f.message for f in result.findings if f.rule == "config.unused-exception"]
            self.assertEqual(len(unused), 1)
            self.assertIn("src/a.c", unused[0])
        finally:
            shutil.rmtree(root)

    def test_reason_is_required(self):
        with self.assertRaises(ConfigError):
            Config("/tmp", {"exception": [{"file": "a.c", "rule": "layout.tab"}]})

    def test_unknown_rule(self):
        with self.assertRaises(ConfigError):
            Config("/tmp", {"exception": [{"file": "a.c", "rule": "no.such", "reason": "x"}]})

    def test_unknown_key(self):
        with self.assertRaises(ConfigError):
            Config("/tmp", {"exception": [{"file": "a.c", "rule": "layout.tab", "reason": "x",
                                           "lines": 3}]})

    def test_comments_change_nothing(self):
        # No comment in the code turns a rule off.
        self.check("// style_lint: disable layout.tab\n\tint x; // NOLINT\n",
                   [(2, 1, "layout.tab")], rules=["layout.tab"])


class BuildFlags(unittest.TestCase):
    def config(self):
        return Config("/tmp/none", {"build": {"flags": ["-I", "include"], "file": [
            {"paths": ["src/ia32/*"], "flags": ["-m32"]},
            {"paths": ["src/aarch64/*"], "clang_flags": ["--target=aarch64-unknown-none-elf"]},
            {"paths": ["src/riscv64/*"], "clang_flags": ["--target=riscv64-unknown-none-elf"],
             "gcc": "riscv64-linux-gnu-gcc", "gcc_flags": ["-march=rv64gc"]},
        ]}})

    def test_flags_per_compiler(self):
        cfg = self.config()
        self.assertEqual(cfg.flags_for("src/ia32/a.c", "gcc"), ["-I", "include", "-m32"])
        self.assertEqual(cfg.flags_for("src/aarch64/a.c", "clang"),
                         ["-I", "include", "--target=aarch64-unknown-none-elf"])
        self.assertEqual(cfg.flags_for("src/aarch64/a.c", "gcc"), ["-I", "include"])
        self.assertEqual(cfg.flags_for("src/riscv64/a.c", "gcc"),
                         ["-I", "include", "-march=rv64gc"])

    def test_gcc_per_file(self):
        cfg = self.config()
        self.assertEqual(cfg.gcc_for("src/ia32/a.c"), "gcc")
        self.assertIsNone(cfg.gcc_for("src/aarch64/a.c"))
        self.assertEqual(cfg.gcc_for("src/riscv64/a.c"), "riscv64-linux-gnu-gcc")

    def test_minimums_per_file(self):
        cfg = Config("/tmp/none", {"build": {"file": [
            {"paths": ["include/a.h"], "minimum": "iso9899:199409"},
            {"paths": ["include/b.h"], "minimum": "c11", "cxx_minimum": "c++23"},
            {"paths": ["include/c.h"], "minimum": "c11", "cxx_minimum": False},
        ]}})
        self.assertEqual(cfg.minimum_for("include/a.h"), "iso9899:199409")
        self.assertIsNone(cfg.cxx_minimum_for("include/a.h"))
        self.assertEqual(cfg.minimum_for("include/b.h"), "c11")
        self.assertEqual(cfg.cxx_minimum_for("include/b.h"), 23)
        self.assertIs(cfg.cxx_minimum_for("include/c.h"), False)
        self.assertIsNone(cfg.minimum_for("include/d.h"))

    def test_unknown_minimums(self):
        for entry in ({"minimum": "c98"}, {"minimum": 99}, {"cxx_minimum": "c++99"},
                      {"cxx_minimum": True}):
            with self.assertRaises(ConfigError):
                Config("/tmp/none", {"build": {"file": [dict(paths=["a.h"], **entry)]}})


class CommandLine(unittest.TestCase):
    def test_runs(self):
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "style_lint.toml"), "w") as f:
                f.write('[project]\nname = "demo"\n[files]\ninclude = ["*.c"]\n')
            with open(os.path.join(root, "demo.c"), "w") as f:
                f.write("int x;\n\tint y;\n")
            p = subprocess.run([sys.executable, "-m", "style_lint", "--no-build", "--no-semantic",
                                "--config", os.path.join(root, "style_lint.toml")],
                               capture_output=True, text=True, cwd=ROOT)
            self.assertEqual(p.returncode, 1)
            self.assertIn("demo.c:2:1: [layout.tab]", p.stdout)

    def test_list_rules(self):
        p = subprocess.run([sys.executable, "-m", "style_lint", "--list-rules"],
                           capture_output=True, text=True, cwd=ROOT)
        self.assertEqual(p.returncode, 0)
        self.assertIn("layout.tab", p.stdout)
