import re
import shutil
import unittest

from helpers import LintCase, code

C11 = {"project": {"standards": ["c11"]}}
GNU11 = {"project": {"standards": ["gnu11"]}}
X86 = shutil.which("llvm-mc") is not None and shutil.which("gcc") is not None


@unittest.skipUnless(shutil.which("gcc") and shutil.which("clang"), "needs GCC and Clang")
class Build(LintCase):
    rules = ["build.*"]

    def check(self, text, expected, **kw):
        kw.setdefault("build", True)
        super().check(text, expected, **kw)

    def test_clean(self):
        self.clean("int f(void) {\n    return 1;\n}\n", config=C11)

    def test_error_on_both(self):
        found = self.findings("int f(void) {\n    return undeclared;\n}\n", config=C11, build=True)
        rules = {(line, rule) for _, line, _, rule in found}
        self.assertEqual(rules, {(2, "build.error")})
        self.assertEqual(len(found), 2)

    def test_clang_alone(self):
        from helpers import run

        config = {"project": {"standards": ["c11"]}, "build": {"file": [
            {"paths": ["src/*"], "clang_flags": ["--target=aarch64-unknown-none-elf"]},
        ]}}
        _, result = run({"src/t.c": "int f(void) {\n    return 1;\n}\n"}, config, ["build.*"],
                        build=True)
        self.assertEqual(result.findings, [])
        self.assertEqual(len(result.notes), 1)
        self.assertIn("src/t.c", result.notes[0])

    def test_pedantic_in_strict_mode(self):
        found = self.findings("int f(void) {\n    return ({ 1; });\n}\n", config=C11, build=True)
        self.assertTrue(any(rule == "build.pedantic" and line == 2 for _, line, _, rule in found))

    def test_no_pedantic_in_gnu_mode(self):
        self.clean("int f(void) {\n    return ({ 1; });\n}\n", config=GNU11)

    def test_warnings(self):
        found = self.findings("int f(int x) {\n    return 1;\n}\n", config=C11, build=True)
        self.assertTrue(found and all(rule == "build.warning" and line == 1
                                      for _, line, _, rule in found))

    def test_no_further_warnings(self):
        # The configuration's own warning flags are left out of the builds.
        self.clean("unsigned char f(int x) {\n    return x;\n}\n",
                   config={"project": {"standards": ["c11"]},
                           "build": {"flags": ["-Wconversion", "-Werror"]}})

    def test_header_built_as_a_header(self):
        # What a header defines and does not use itself warns about nothing.
        self.clean(code("""
            #ifndef A_H
            #define A_H 1

            static const int a_limit = 3;

            static inline int a_one(void) {
                return 1;
            }

            #endif
        """), path="src/a.h", config=C11)

    def test_header_on_its_own(self):
        found = self.findings("uint32_t f(void);\n", path="src/a.h", config=C11, build=True)
        self.assertTrue(found and all(rule == "build.header" for _, _, _, rule in found))

    def test_public_header_as_cxx_and_c89(self):
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
        found = self.findings("// A comment.\nstatic inline void *foo_p(void *q) {\n"
                              "    char *c = q;\n    return c;\n}\n", path="include/foo/a.h",
                              config=cfg, build=True)
        rules = {rule for _, _, _, rule in found}
        self.assertIn("build.cplusplus", rules)
        self.assertIn("build.c-standards", rules)

    def builds_reporting(self, files, config):
        """The standards that report each rule's findings."""
        from helpers import run

        _, result = run(files, config, ["build.*"], build=True)
        stds = {}
        for f in result.findings:
            m = re.search(r" with -std=([^:]+):", f.message)
            stds.setdefault(f.rule, set()).update(m.group(1).split(", ") if m else [""])
        return stds

    def test_public_header_at_both_ends(self):
        # Only C23 and the GNU dialects, of C and of C++, take typeof for a
        # keyword: the oldest and the newest standard of each language are
        # built, strictly and as GNU.
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
        stds = self.builds_reporting({"include/foo/a.h": code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            static inline int foo_count(void) {
                int typeof = 1;
                return typeof;
            }
        """)}, cfg)
        self.assertEqual(stds, {"build.c-standards": {"c23", "gnu99", "gnu23"},
                                "build.cplusplus": {"gnu++98", "gnu++26"}})

    def test_public_header_warnings(self):
        # A public header heeds -Wall and -Wextra in every build, C and C++,
        # strict and GNU, whose warning about the comparison is reported once.
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
        stds = self.builds_reporting({"include/foo/a.h": code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            static inline int foo_less(int a, unsigned int b) {
                return a < b;
            }
        """)}, cfg)
        self.assertEqual(stds, {"build.warning": {"c99", "c23", "gnu99", "gnu23", "c++98",
                                                  "c++26", "gnu++98", "gnu++26"}})

    def test_public_header_cxx_heeds_no_further_warnings(self):
        # A C header's C casts stay, whatever warning flags the configuration
        # gives its C++ builds.
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]},
               "build": {"cxx_flags": ["-I", "include", "-Weverything", "-Wold-style-cast",
                                       "-Wuseless-cast", "-Werror"]}}
        stds = self.builds_reporting({"include/foo/a.h": code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            #include <stdint.h>

            #define FOO_ENABLED ((uint32_t)1 << 31)

            static inline uint32_t foo_low(uint64_t value) {
                return (uint32_t)value;
            }
        """)}, cfg)
        self.assertEqual(stds, {})

    def test_public_header_cxx_floor(self):
        # The header asks for C++11, so C++98 builds it no more.
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
        self.assertEqual(self.builds_reporting({"include/foo/a.h": code("""
            #if defined(__cplusplus) && __cplusplus < 201103L
            #   error "Foo needs C++11 or later."
            #endif

            int foo_size(void);
            #ifdef __cplusplus
            static_assert(sizeof(int) >= 2, "Foo needs 16-bit ints.");
            #endif
        """)}, cfg), {})

    def test_configured_minimums(self):
        # The header tests the standard in a form that the linter cannot read,
        # so the configuration gives its minimums: the builds start there, and
        # an #error of its own stops those just below.
        header = code("""
            #if defined(__cplusplus) ? __cplusplus < 201103L \
             : !defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L
            #   error "Foo needs C11 or C++11 or later."
            #endif

            int foo_count(void);
        """)
        project = {"name": "foo", "kind": "library", "standards": ["c99", "c11"]}
        stds = self.builds_reporting({"include/foo/a.h": header}, {"project": project})
        self.assertIn("c89", stds["build.c-standards"])
        self.assertIn("c++98", stds["build.cplusplus"])
        self.assertEqual(self.builds_reporting({"include/foo/a.h": header}, {
            "project": project,
            "build": {"file": [{"paths": ["include/foo/a.h"], "minimum": "c11",
                                "cxx_minimum": "c++11"}]},
        }), {})

    def test_a_minimum_that_nothing_stops(self):
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]},
               "build": {"file": [{"paths": ["include/foo/a.h"], "minimum": "c11",
                                   "cxx_minimum": False}]}}
        stds = self.builds_reporting({"include/foo/a.h": "int foo_count(void);\n"}, cfg)
        self.assertEqual(stds, {"build.minimum": {"c99", "c++98", "c++26"}})

    def test_c95_minimum(self):
        # C95 has no GNU dialect, so GNU C99 is the oldest GNU build, while
        # the #error stops C89.
        cfg = {"project": {"name": "foo", "kind": "library", "standards": ["iso9899:199409"]},
               "build": {"file": [{"paths": ["include/foo/a.h"],
                                   "minimum": "iso9899:199409"}]}}
        stds = self.builds_reporting({"include/foo/a.h": code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199409L)
            #   error "Foo needs C95 or later."
            #endif

            static int typeof;
        """)}, cfg)
        self.assertEqual(stds, {"build.c-standards": {"c23", "gnu99", "gnu23"},
                                "build.cplusplus": {"gnu++98", "gnu++26"}})

    def test_before_the_standard_check(self):
        cfg = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]}}
        self.check(code("""
            // What this file is.
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
            #   error "Foo needs C99 or later."
            #endif

            // After the checks.
            static long long x;
        """), [(1, 1, "build.before-check"), (1, 1, "build.before-check")], config=cfg,
            rules=["build.before-check"])

    def test_reaching_the_standard_check(self):
        cfg = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]}}
        self.clean(code("""
            /* What this file is. */
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
            #   error "Foo needs C99 or later."
            #endif

            // After the checks.
            static long long x;
        """), config=cfg, rules=["build.before-check"])

    def test_source_library_at_both_ends(self):
        cfg = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]}}
        stds = self.builds_reporting({"src/a.c": "int typeof;\n"}, cfg)
        self.assertEqual(stds, {"build.c-standards": {"c23", "gnu99", "gnu23"}})


@unittest.skipUnless(X86, "needs llvm-mc and GCC")
class Suffixes(LintCase):
    rules = ["asm.x86-suffix"]
    config = {"project": {"standards": ["gnu11"]}, "build": {"flags": ["-m64"]}}

    def check(self, text, expected, **kw):
        kw.setdefault("build", True)
        super().check(text, expected, **kw)

    def test_assembly_file(self):
        self.check(code("""
            .text
            .type f, %function
            f:
                mov %rax, %rbx
                movq %rax, %rbx
                push %rbp
                call g
                callq g
                ret
                jne 1f
            1:
                rep movsb
                lock xadd %eax, (%rdi)
                setab %al
                seta %al
                iretq
            .size f, . - f
        """), [(4, 5, "asm.x86-suffix"), (6, 5, "asm.x86-suffix"), (7, 5, "asm.x86-suffix"),
               (9, 5, "asm.x86-suffix"), (13, 10, "asm.x86-suffix"),
               (15, 5, "asm.x86-suffix")], path="src/a.S")

    def test_inline_templates(self):
        self.check(code("""
            #include <stdint.h>
            void f(uint8_t value, uint16_t port, uint64_t cr3) {
                asm volatile ("outb %0, %1" :: "a"(value), "Nd"(port));
                asm volatile ("out %0, %1" :: "a"(value), "Nd"(port));
                asm volatile ("cli" ::: "memory");
                asm volatile ("mov %0, %%cr3" :: "r"(cr3) : "memory");
                asm volatile ("movq %0, %%cr3" :: "r"(cr3) : "memory");
            }
        """), [(4, 20, "asm.x86-suffix"), (6, 20, "asm.x86-suffix")], semantic=True)
