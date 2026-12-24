import unittest

from helpers import LintCase, code
from style_lint import semantic

C11 = {"project": {"standards": ["c11"]}}
GNU11 = {"project": {"standards": ["gnu11"]}}


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class Truth(LintCase):
    rules = ["type.truth", "type.bool"]
    config = C11

    def check(self, text, expected, **kw):
        kw.setdefault("semantic", True)
        super().check(text, expected, **kw)

    def test_conditions(self):
        self.check(code("""
            #include <stdbool.h>
            #include <stddef.h>
            void f(int *p, unsigned int flags, int count, bool done) {
                if (p) {}
                if (flags & 4) {}
                if (!count) {}
                while (count) {}
                if (done && p != NULL) {}
                if ((flags & 4) != 0 || !done) {}
                if (!!flags) {}
                int x = p ? 1 : 0;
                for (; count; ) {}
            }
        """), [(4, 9, "type.truth"), (5, 9, "type.truth"), (6, 10, "type.truth"),
               (7, 12, "type.truth"), (11, 13, "type.truth"), (12, 12, "type.truth")])

    def test_unexpanded_macros(self):
        self.check(code("""
            #ifndef T_H
            #define T_H

            #define T_PAGES(a) (((a) >> 12) + (((a) & 0xfff) ? 1 : 0))
            #define T_GOOD(a) (((a) & 0xfff) != 0 ? 1 : 0)
            #define T_CAST(T, v) ((T)(v) ? 1 : 0)
            #define T_FIELD(p) ((p)->count ? 1 : 0)
            #define T_ANY(...) (__VA_ARGS__ ? 1 : 0)

            #endif
        """), [(4, 37, "type.truth")], path="src/t.h")

    def test_expanded_macro_reported_once(self):
        self.check(code("""
            #define T_PAGES(a) (((a) >> 12) + (((a) & 0xfff) ? 1 : 0))
            unsigned long t_pages(unsigned long a) {
                return T_PAGES(a);
            }
        """), [(1, 37, "type.truth")])

    def test_truth_value_branches(self):
        self.clean(code("""
            #include <stdbool.h>
            bool f(int a, bool b) {
                return a == 1 ? b : false;
            }
            void g(int a, bool b) {
                if (a == 1 ? b : a > 2) {}
            }
        """))

    def test_bool_from_integer(self):
        self.check(code("""
            #include <stdbool.h>
            void f(unsigned int flags) {
                bool b = flags & 4;
                bool c = (flags & 4) != 0;
            }
        """), [(3, 14, "type.truth")])

    def test_int_returning_truth(self):
        self.check(code("""
            int is_ready(int status) {
                return status == 3;
            }
            int code_of(int status) {
                return status + 1;
            }
        """), [(1, 5, "type.bool")])

    def test_condition_of_another_files_macro(self):
        # The macro's condition is its header's, though its argument is
        # spelled here, as with GLib's g_assert_no_error().
        self.clean(code("""
            #include <check.h>
            void f(int *p) {
                CHECK(p);
            }
        """), files={"src/check.h": code("""
            #ifndef CHECK_H
            #define CHECK_H

            void check_failed(void);

            #define CHECK(x) do { if (x) { check_failed(); } } while (0)

            #endif
        """)}, rules=["type.truth"], path="src/t.c")

    def test_do_while_zero_in_macro(self):
        self.clean(code("""
            void g(void);
            #define F() do { g(); } while (0)
            void f(void) {
                F();
            }
        """))


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class Sizeof(LintCase):
    rules = ["type.sizeof", "type.vla", "type.address"]
    config = C11

    def check(self, text, expected, **kw):
        kw.setdefault("semantic", True)
        super().check(text, expected, **kw)

    def test_operands(self):
        self.check(code("""
            #include <stddef.h>
            struct s {
                int a[4];
                int b;
            };
            void f(struct s *p, int n) {
                int arr[4];
                size_t a = sizeof(arr);
                size_t b = sizeof(p->a);
                size_t c = sizeof(*p);
                size_t d = sizeof(p->b);
                size_t e = sizeof(struct s);
                size_t g = sizeof("abc");
                int vla[n];
            }
            #define COUNT(x) (sizeof(x) / sizeof((x)[0]))
            size_t h(void) {
                int t[8];
                return COUNT(t);
            }
        """), [(10, 16, "type.sizeof"), (11, 16, "type.sizeof"), (14, 9, "type.vla")])

    def test_address_casts(self):
        self.check(code("""
            #include <stdint.h>
            void f(void *p, uint64_t phys) {
                uintptr_t a = (uintptr_t)p;
                uint64_t b = (uint64_t)p;
                void *q = (void *)(uintptr_t)phys;
                void *r = (void *)phys;
            }
        """), [(4, 18, "type.address"), (6, 15, "type.address")])


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class IncludeWhatYouUse(LintCase):
    rules = ["include.what-you-use"]
    config = {"project": {"standards": ["c11"]}, "build": {"flags": ["-I", "src"]}}

    def check(self, text, expected, **kw):
        kw.setdefault("semantic", True)
        super().check(text, expected, **kw)

    def test_math_function_without_its_header(self):
        self.check(code("""
            double f(double x, double y) {
                return hypot(x, y);
            }
        """), [(2, 12, "include.what-you-use")])

    def test_through_another_header(self):
        self.check(code("""
            #include <lib/a.h>
            bool f(void) {
                return b_value() == 1;
            }
        """), [(2, 1, "include.what-you-use"), (3, 12, "include.what-you-use")], files={
            "src/lib/a.h": "#include <stdbool.h>\n#include <lib/b.h>\nint a_value(void);\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_direct(self):
        self.clean(code("""
            #include <stdbool.h>
            #include <lib/b.h>
            bool f(void) {
                return b_value() == 1;
            }
        """), files={"src/lib/b.h": "int b_value(void);\n"})

    def test_standard_names_that_nothing_declares(self):
        # Clang reports each as an error rather than as a reference to
        # follow, but the standard table knows their headers.
        self.check(code("""
            #include <stdint.h>
            #define T_OFFSET(type, member) offsetof(type, member)
            typedef size_t t_size;
            void t_copy(void *dest, const void *src, t_size n) {
                memcpy(dest, src, n);
            }
        """), [(2, 32, "include.what-you-use"), (3, 9, "include.what-you-use"),
               (5, 5, "include.what-you-use")])

    def test_standard_names_with_their_headers(self):
        self.clean(code("""
            #include <stddef.h>
            #include <string.h>
            #define T_OFFSET(type, member) offsetof(type, member)
            typedef size_t t_size;
            void t_copy(void *dest, const void *src, t_size n) {
                memcpy(dest, src, n);
            }
        """))

    def test_a_header_provides_its_own_names(self):
        # The library's own <limits.h> uses LLONG_MAX, which it defines only
        # where the revision has it.
        text = code("""
            #if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 199901L
            #   define LLONG_MAX __LONG_LONG_MAX__
            #endif
            #define ULLONG_MAX (LLONG_MAX * 2 + 1)
        """)
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c89"]}}
        self.clean(text, path="include/limits.h", config=config)
        self.check(text, [(4, 21, "include.what-you-use")], path="include/foo/limits.h",
                   config=config)

    def test_a_header_past_its_minimum_check(self):
        # The analysis builds the header as its minimum, so the code past the
        # check that wraps it is read, where a C89 build stops at the #error.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c89", "c11"]},
                  "build": {"file": [{"paths": ["include/foo/a.h"], "minimum": "c11"}]}}
        self.check(code("""
            #ifndef FOO_A_H
            #define FOO_A_H 1

            #if !defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L
            #   error "Foo needs C11 or later."
            #else
            int foo_count(void);
            #endif

            #endif
        """), [(7, 1, "lib.extern-c")], path="include/foo/a.h", rules=["lib.extern-c"],
            config=config)

    def test_keywords_that_headers_define_before(self):
        # C23 has bool for a keyword, which <stdbool.h> defines before it.
        text = "#define T_TRUTH(x) ((bool)(x))\n"
        self.clean(text, config={"project": {"standards": ["c23"]}})
        self.check(text, [(1, 22, "include.what-you-use")],
                   config={"project": {"standards": ["c17", "c23"]}})

    def test_undeclared_names_outside_the_standard(self):
        # No header can be named for these, and the build reports them.
        self.clean("int t_value(void) {\n    return t_unknown();\n}\n")

    def test_fixed_width_types_name_stdint(self):
        from helpers import run

        _, result = run({
            "src/t.c": "#include <lib/a.h>\nuint32_t f(void);\n",
            "src/lib/a.h": "#include <stdint.h>\nint a_value(void);\n",
        }, self.config, self.rules, semantic=True)
        messages = [f.message for f in result.findings if f.display == "src/t.c"]
        self.assertEqual(len(messages), 1, messages)
        self.assertIn("<stdint.h>", messages[0])

    def test_umbrella(self):
        self.clean(code("""
            #include <lib/all.h>
            int f(void) {
                return b_value();
            }
        """), files={"src/lib/all.h": "#include <lib/b.h>\n", "src/lib/b.h": "int b_value(void);\n"})

    def test_guarded_umbrella(self):
        self.clean(code("""
            #include <lib/all.h>
            int f(void) {
                return b_value();
            }
        """), files={
            "src/lib/all.h": "#ifndef LIB__ALL_H\n#define LIB__ALL_H\n#include <lib/b.h>\n#endif\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_umbrella_named_by_its_path(self):
        files = {
            "src/lib/all.h": "#include <lib/b.h>\nint all_value(void);\n",
            "src/lib/b.h": "int b_value(void);\n",
        }
        text = code("""
            #include <lib/all.h>
            int f(void) {
                return b_value() + all_value();
            }
        """)
        named = {"project": {"standards": ["c11"], "umbrella_headers": ["lib/all.h"]},
                 "build": {"flags": ["-I", "src"]}}
        self.clean(text, files=files, config=named)
        suffix = {"project": {"standards": ["c11"], "umbrella_headers": ["all.h"]},
                  "build": {"flags": ["-I", "src"]}}
        self.check(text, [(3, 12, "include.what-you-use")], files=files, config=suffix)

    def test_macros_are_no_umbrella(self):
        # A header of macros includes others to define them, not as an
        # umbrella over them.
        self.check(code("""
            #include <lib/err.h>
            int f(void) {
                return b_value() + ERR;
            }
        """), [(3, 12, "include.what-you-use")], files={
            "src/lib/err.h": "#ifndef LIB__ERR_H\n#define LIB__ERR_H\n#include <lib/b.h>\n"
                             "#define ERR 1\n#endif\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_forward_declaration(self):
        self.clean(code("""
            struct device;
            void probe(struct device *dev);
        """), files={"src/lib/dev.h": "struct device {\n    int x;\n};\n"})

    def test_macro_body(self):
        self.check(code("""
            #include <lib/a.h>
            #define GET() b_value()
        """), [(2, 15, "include.what-you-use")], files={
            "src/lib/a.h": "#include <lib/b.h>\nint a_value(void);\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_macro_body_direct(self):
        self.clean(code("""
            #include <lib/b.h>
            #define GET() b_value()
        """), files={"src/lib/b.h": "int b_value(void);\n"})

    def test_macro_body_parameters_members_and_pasting(self):
        self.clean(code("""
            #include <lib/a.h>
            #define TWICE(b_value) ((b_value) * 2)
            #define FIELD(p) ((p)->b_value)
            #define NAME(x) b_value ## x
        """), files={
            "src/lib/a.h": "#include <lib/b.h>\nint a_value(void);\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_macro_body_standard(self):
        self.check(code("""
            #include <lib/sizes.h>
            #define LIMIT SIZE_MAX
        """), [(2, 15, "include.what-you-use")], files={
            "src/lib/sizes.h": "#include <stdint.h>\nint size_of(void);\n",
        })


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class IncludeUnused(LintCase):
    rules = ["include.unused"]
    config = {"project": {"standards": ["c11"]}, "build": {"flags": ["-I", "src"]}}

    def check(self, text, expected, **kw):
        kw.setdefault("semantic", True)
        super().check(text, expected, **kw)

    def test_math_macros(self):
        # <math.h> defines NAN and INFINITY from C99 on, which C23 gives
        # <float.h> too.
        self.clean(code("""
            #include <math.h>
            double f(double x) {
                return x + NAN + INFINITY;
            }
        """))

    def test_unused(self):
        self.check(code("""
            #include <lib/a.h>
            #include <lib/b.h>
            int f(void) {
                return b_value();
            }
        """), [(1, 10, "include.unused")], files={
            "src/lib/a.h": "int a_value(void);\n",
            "src/lib/b.h": "int b_value(void);\n",
        })

    def test_used_where_the_compiler_does_not_look(self):
        self.clean(code("""
            #include <lib/a.h>
            #include <lib/b.h>
            #include <lib/c.h>
            #if 0
            int x = A_LIMIT;
            #endif
            #ifdef B_FLAG
            #endif
            #define GET() c_value()
        """), files={
            "src/lib/a.h": "#define A_LIMIT 4\n",
            "src/lib/b.h": "#define B_FLAG 1\n",
            "src/lib/c.h": "int c_value(void);\n",
        })

    def test_member(self):
        self.clean(code("""
            #include <lib/dev.h>
            #include <lib/get.h>
            int f(void) {
                return get()->x;
            }
        """), files={
            "src/lib/dev.h": "struct dev {\n    int x;\n};\n",
            "src/lib/get.h": "struct dev;\nstruct dev *get(void);\n",
        })

    def test_member_named_as_a_function(self):
        self.check(code("""
            #include <lib/count.h>
            #include <lib/s.h>
            int f(struct s *p) {
                return p->count;
            }
        """), [(1, 10, "include.unused")], files={
            "src/lib/count.h": "int count(void);\n",
            "src/lib/s.h": "struct s {\n    int count;\n};\n",
        })

    def test_umbrella(self):
        self.check(code("""
            #include <lib/all.h>
            #include <lib/none.h>
            int f(void) {
                return b_value();
            }
        """), [(2, 10, "include.unused")], files={
            "src/lib/all.h": "#include <lib/b.h>\n",
            "src/lib/b.h": "int b_value(void);\n",
            "src/lib/none.h": "#include <lib/c.h>\n",
            "src/lib/c.h": "int c_value(void);\n",
        })

    def test_standard(self):
        self.check(code("""
            #include <stdbool.h>
            #include <stddef.h>
            #include <stdint.h>
            #if SIZE_MAX > 0xffffffff
            size_t f(void) {
                return 0;
            }
            #endif
        """), [(1, 10, "include.unused")])

    def test_own_header(self):
        self.clean(code("""
            #include <lib/a.h>
            int helper(void) {
                return 1;
            }
        """), path="src/lib/a.c", files={
            "src/lib/a.h": "struct a_config {\n    int x;\n};\n",
        })

    def test_definition(self):
        self.clean(code("""
            #include <lib/api.h>
            int api_call(void) {
                return 1;
            }
        """), files={"src/lib/api.h": "int api_call(void);\n"})

    def test_macro_that_needs_a_header(self):
        self.clean(code("""
            #include <lib/b.h>
            #include <lib/m.h>
            int f(void) {
                return M();
            }
        """), files={
            "src/lib/b.h": "int b_value(void);\n",
            "src/lib/m.h": "#define M() b_value()\n",
        })

    def test_macro_whose_header_includes_what_it_needs(self):
        self.check(code("""
            #include <lib/b.h>
            #include <lib/m.h>
            int f(void) {
                return M();
            }
        """), [(1, 10, "include.unused")], files={
            "src/lib/b.h": "int b_value(void);\n",
            "src/lib/m.h": "#include <lib/b.h>\n#define M() b_value()\n",
        })

    def test_x_macro_list(self):
        self.clean(code("""
            #define FIELD(name) int name;
            #include <lib/fields.h>
            #undef FIELD
        """), files={"src/lib/fields.h": "FIELD(alpha)\nFIELD(beta)\n"})

    def test_values_inside_braces(self):
        self.clean(code("""
            static const int table[] = {
            #include <lib/values.h>
            };
        """), files={"src/lib/values.h": "1, 2, 3,\n"})

    def test_inactive_and_not_headers(self):
        self.clean(code("""
            #if 0
            #include <lib/a.h>
            #endif
            #include <lib/data.inc>
        """), files={"src/lib/a.h": "int a_value(void);\n", "src/lib/data.inc": "int data;\n"})


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class ActiveBranches(LintCase):
    rules = ["layout.indent"]

    def test_inactive_branch_is_checked(self):
        self.check(code("""
            #include <stdint.h>
            #if UINTPTR_MAX == 0xffffffffffffffff
            int wide;
            #else
              int narrow;
            #endif
        """), [(5, 3, "layout.indent")], semantic=True)


class SemanticAdditions(LintCase):
    rules = ["type.vla", "type.bool", "type.success", "decl.unused-param"]
    config = {"project": {"standards": ["gnu11"]}}

    def test_variably_modified_types(self):
        self.check(code("""
            #include <stddef.h>

            void fill(size_t length) {
                unsigned char copy[length];
                copy[0] = 0;
            }

            void transform(size_t rows, size_t columns, int matrix[rows][columns]) {
                matrix[0][0] = 0;
            }

            void walk(size_t columns, void *data) {
                int (*row)[columns] = data;
                (*row)[0] = 0;
            }
        """), [(4, 19, "type.vla"), (8, 49, "type.vla"), (13, 11, "type.vla")], semantic=True)

    def test_returns_of_two_constants(self):
        self.check(code("""
            int map_range(int value) {
                if (value < 0) {
                    return -1;
                }
                return 0;
            }

            int device_present(int status) {
                if (status == 3) {
                    return 0;
                }
                return 1;
            }

            int read_mode(int status) {
                if (status == 3) {
                    return 4;
                }
                if (status == 2) {
                    return 7;
                }
                return 0;
            }
        """), [(1, 5, "type.success"), (8, 5, "type.bool")], semantic=True)


class CountsOfZeroOrOne(LintCase):
    rules = ["type.bool", "type.success"]
    config = {"project": {"standards": ["gnu11"]}}

    def test_a_count(self):
        self.clean(code("""
            #include <stddef.h>

            size_t commands(int status) {
                if (status == 3) {
                    return 0;
                }
                return 1;
            }
        """), semantic=True)


@unittest.skipUnless(semantic.available(), "libclang is not installed")
class RegisterVariables(LintCase):
    rules = ["asm.register-value", "asm.register-place", "asm.register-qualifier"]
    config = GNU11

    def check(self, text, expected, **kw):
        kw.setdefault("semantic", True)
        super().check(text, expected, **kw)

    def test_guide_example(self):
        self.check(code("""
            #include <stddef.h>
            #include <stdint.h>
            #define SBI_EXTENSION_DEBUG_CONSOLE 0x4442434e
            #define SBI_DEBUG_CONSOLE_WRITE 0
            void write(const char *buffer, size_t offset, size_t count) {
                uintptr_t address = (uintptr_t)buffer + offset;
                register uintptr_t extension asm ("a7") = SBI_EXTENSION_DEBUG_CONSOLE;
                register uintptr_t function asm ("a6") = SBI_DEBUG_CONSOLE_WRITE;
                register uintptr_t length asm ("a0") = count;
                register uintptr_t base asm ("a1") = address;
                register uintptr_t base_high asm ("a2") = 0;
                asm volatile (
                    "ecall"
                    : [length] "+r"(length), [base] "+r"(base)
                    : [extension] "r"(extension), [function] "r"(function),
                      [base_high] "r"(base_high)
                    : "memory"
                );
            }
        """), [], config={"project": {"standards": ["gnu11"]},
                          "build": {"target": "riscv64-unknown-none-elf"}})

    def test_quiet_values(self):
        self.check(code("""
            #include <stdint.h>
            enum mode { MODE_A = 1 };
            struct s { uint64_t m; uint32_t b : 3; };
            void g(void);
            void f(uint64_t x, uint32_t narrow, struct s *p, struct s v, uint64_t *a) {
                register uint64_t r0 asm ("rdi") = x;
                register uint64_t r1 asm ("rsi") = narrow;
                register uint64_t r2 asm ("rdx") = 4096 * 2 + sizeof(struct s);
                register uint64_t r3 asm ("rcx") = (uint64_t)(uintptr_t)p;
                register uint64_t r4 asm ("r8") = MODE_A;
                register uint64_t r5 asm ("r9") = p->m;
                register uint64_t r6 asm ("r10") = v.m;
                register uint64_t r7 asm ("r11") = a[2];
                register void *r8 asm ("rax") = &v;
                register void (*r9)(void) asm ("rbx") = g;
                register const char *r10 asm ("r12") = "text";
                register uint64_t r11 asm ("r13") = *a;
                register int8_t r12 asm ("r14") = -1;
                asm volatile (
                    ""
                    :
                    : [r0] "r"(r0), [r1] "r"(r1), [r2] "r"(r2), [r3] "r"(r3), [r4] "r"(r4),
                      [r5] "r"(r5), [r6] "r"(r6), [r7] "r"(r7), [r8] "r"(r8), [r9] "r"(r9),
                      [r10] "r"(r10), [r11] "r"(r11), [r12] "r"(r12)
                    : "memory"
                );
            }
        """), [])

    def test_operands(self):
        # A register variable taken only as an input by a statement with
        # instructions, and any taken by one without instructions, are left
        # to judgement.
        self.check(code("""
            #include <stdint.h>
            #define MOVE(x) asm volatile ("" :: [x] "r"(x) : "memory")
            uint64_t f(uint64_t a, uint64_t b) {
                register uint64_t x asm ("rdi") = a;
                register uint64_t y asm ("rsi") = b;
                asm volatile ("addq %[y], %[x]" : [x] "+r"(x) : [y] "r"(y) : "memory");
                register uint64_t z asm ("rdx") = a;
                asm volatile ("movq %[z], %[z]" : [out] "=r"(a) : [z] "r"(z), [tied] "0"(z));
                register uint64_t w asm ("rcx") = b;
                asm volatile ("incq %[w]" : [w] "+r"(w) :: "memory");
                register uint64_t v asm ("r8") = a;
                MOVE(v);
                return x + w + a;
            }
        """), [(6, 5, "asm.register-input"), (8, 5, "asm.register-input"),
               (12, 5, "asm.register-carry")],
            rules=["asm.register-input", "asm.register-carry"])

    def test_targets(self):
        # With several targets, the pass runs for each: a branch that one of
        # them builds is checked, and only what none builds is left to
        # judgement.
        targets = {"project": {"standards": ["gnu11"]},
                   "build": {"flags": ["-ffreestanding"],
                             "targets": ["x86_64-unknown-none", "aarch64-unknown-none"]}}
        text = code("""
            #include <stdint.h>
            #if defined(__aarch64__)
            uint64_t f(uint64_t a, uint64_t b) {
                register uint64_t x asm ("x0") = a / b;
                asm volatile ("svc #0" : [x] "+r"(x) :: "memory");
                return x;
            }
            #elif defined(__riscv)
            void g(unsigned long a) {
                register unsigned long x asm ("a0") = a;
                asm volatile ("ecall" : [x] "+r"(x) :: "memory");
            }
            #endif
        """)
        rules = ["asm.register-value", "asm.register-unchecked", "include.unused"]
        self.check(text, [(4, 38, "asm.register-value"), (10, 5, "asm.register-unchecked")],
                   rules=rules, config=targets)
        self.check(text, [(4, 5, "asm.register-unchecked"),
                          (10, 5, "asm.register-unchecked")],
                   rules=rules, config={"project": {"standards": ["gnu11"]},
                                        "build": {"flags": ["-ffreestanding"],
                                                  "target": "x86_64-unknown-none"}})

    def test_attribute_macro_that_some_targets_leave_empty(self):
        # What a header's macro stands for on one target holds for those that
        # define it to nothing.
        text = code("""
            #include <api.h>
            static int API f(int a) {
                return a;
            }
            int g(int a) {
                return f(a);
            }
        """)
        header = {"include/api.h": code("""
            #if defined(__x86_64__)
            #   define API __attribute__((ms_abi))
            #else
            #   define API
            #endif
        """)}
        x86, arm = "x86_64-unknown-none", "aarch64-unknown-none"
        for targets in ([x86], [arm], [x86, arm], [arm, x86]):
            with self.subTest(targets=targets):
                self.check(text, [(2, 12, "decl.specifier-order")], files=header,
                           rules=["tool.parse", "decl.specifier-order"],
                           config={"project": {"standards": ["gnu11"]},
                                   "build": {"flags": ["-I", "include"], "targets": targets}})

    def test_reads_that_may_call(self):
        # A read of a packed member, at any depth, of an object of a type
        # aligned below its size, or of one in another address space may be
        # a library routine on some target, and a structure's copy memcpy.
        self.check(code("""
            #include <stdint.h>
            struct __attribute__((packed)) p { uint8_t c; uint32_t m; };
            struct q { struct p inner; };
            struct s { uint64_t a; };
            typedef uint32_t loose __attribute__((aligned(1)));
            void f(struct p *pp, struct q *qq, loose *l, struct s v,
                   __attribute__((address_space(1))) uint32_t *far, uint32_t *near) {
                register uint32_t r0 asm ("rdi") = pp->m;
                register uint32_t r1 asm ("rsi") = qq->inner.m;
                register uint32_t r2 asm ("rdx") = *l;
                register struct s r3 asm ("rcx") = v;
                register uint32_t r4 asm ("r8") = *far;
                register uint32_t r5 asm ("r9") = *near;
                register uint8_t r6 asm ("r10") = pp->c;
                asm volatile (
                    ""
                    :
                    : [r0] "r"(r0), [r1] "r"(r1), [r2] "r"(r2), [r3] "r"(r3), [r4] "r"(r4),
                      [r5] "r"(r5), [r6] "r"(r6)
                    : "memory"
                );
            }
        """), [(8, 40, "asm.register-value"), (9, 40, "asm.register-value"),
               (10, 40, "asm.register-value"), (11, 40, "asm.register-value"),
               (12, 39, "asm.register-value")])

    def test_unseen(self):
        # Register variables that Clang's pass did not see are left to
        # judgement: in a branch the target does not build, and in macros.
        self.check(code("""
            #include <stdint.h>
            #define SET(name, value) register uint64_t name asm ("rdi") = (value)
            #define DEFINE(name) void name##_f(uint64_t x) { \\
                    register uint64_t r asm ("rdi") = x; \\
                    asm volatile ("" :: "r"(r)); \\
                }
            #if defined(__aarch64__)
            void f(uint64_t x) {
                register uint64_t r asm ("x0") = x;
                asm volatile ("svc #0" : "+r"(r) :: "memory");
            }
            #endif
        """), [(2, 26, "asm.register-unchecked"), (4, 9, "asm.register-unchecked"),
               (9, 5, "asm.register-unchecked")],
            rules=["asm.register-unchecked"])

    def test_values_that_may_call(self):
        self.check(code("""
            #include <stdatomic.h>
            #include <stdbool.h>
            #include <stdint.h>
            struct s { uint32_t b : 3; };
            uint64_t g(void);
            void f(uint64_t x, uint64_t y, double d, size_t i, uint64_t *a, struct s v,
                   _Atomic uint64_t atomic) {
                register uint64_t r0 asm ("rdi") = x / y;
                register uint64_t r1 asm ("rsi") = g();
                register uint64_t r2 asm ("rdx") = d;
                register uint64_t r3 asm ("rcx") = (uint64_t)d;
                register bool r4 asm ("r8") = x;
                register uint64_t r5 asm ("r9") = r0;
                register uint64_t r6 asm ("r10") = atomic;
                register uint64_t r7 asm ("r11") = a[i];
                register uint64_t r8 asm ("rax") = v.b;
                register uint64_t r9 asm ("rbx") = x ? 1 : 2;
                register uint64_t r10 asm ("r12") = -x;
                asm volatile (
                    ""
                    :
                    : [r0] "r"(r0), [r1] "r"(r1), [r2] "r"(r2), [r3] "r"(r3), [r4] "r"(r4),
                      [r5] "r"(r5), [r6] "r"(r6), [r7] "r"(r7), [r8] "r"(r8), [r9] "r"(r9),
                      [r10] "r"(r10)
                    : "memory"
                );
            }
        """), [(8, 40, "asm.register-value"), (9, 40, "asm.register-value"),
               (10, 40, "asm.register-value"), (11, 40, "asm.register-value"),
               (12, 35, "asm.register-value"), (13, 39, "asm.register-value"),
               (14, 40, "asm.register-value"), (15, 40, "asm.register-value"),
               (16, 40, "asm.register-value"), (17, 40, "asm.register-value"),
               (18, 41, "asm.register-value")])

    def test_assignments(self):
        self.check(code("""
            #include <stdint.h>
            void f(uint64_t x, uint64_t y) {
                register uint64_t r0 asm ("rdi") = x;
                asm volatile ("" :: [r0] "r"(r0) : "memory");
                r0 = y;
                asm volatile ("" :: [r0] "r"(r0) : "memory");
                r0 = x * y;
                asm volatile ("" :: [r0] "r"(r0) : "memory");
            }
        """), [(7, 10, "asm.register-value")])

    def test_placement(self):
        self.check(code("""
            #include <stdint.h>
            void g(void);
            void f(uint64_t x) {
                register uint64_t r0 asm ("rdi") = x;
                g();
                asm volatile ("" :: [r0] "r"(r0) : "memory");
                register uint64_t r1 asm ("rsi") = x;
                register uint64_t r2 asm ("rdx") = x;
                asm volatile ("" :: [r1] "r"(r1) : "memory");
                register uint64_t r3 asm ("rcx") = x;
                asm volatile ("nop");
                (void)r2;
                (void)r3;
            }
        """), [(4, 23, "asm.register-place"), (8, 23, "asm.register-place"),
               (10, 23, "asm.register-place")])

    def test_qualifiers(self):
        self.check(code("""
            #include <stdint.h>
            void f(uint64_t x) {
                register const uint64_t r0 asm ("rdi") = x;
                register volatile uint64_t r1 asm ("rsi") = x;
                asm volatile ("" :: [r0] "r"(r0), [r1] "r"(r1) : "memory");
            }
        """), [(3, 29, "asm.register-qualifier"), (4, 32, "asm.register-qualifier")])
