from helpers import LintCase, code

LIB = {"project": {"name": "foo", "kind": "library"}}
SRC_LIB = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]},
           "build": {"flags": ["-I", "include"]}}
PROJECT = {"build": {"flags": ["-I", "src"]}}
PUBLIC_HID = "#ifndef FOO_HID_H\n#define FOO_HID_H 1\n\n#endif\n"
GNU11 = {"project": {"standards": ["gnu11"]}, "build": {"flags": ["-I", "src"]}}
C99 = {"project": {"standards": ["c99"]}, "build": {"flags": ["-I", "src"]}}
# Libraries' headers outside the files that the project selects.
SYSTEM_DEPS = {"files": {"include": ["src/**"]}, "build": {"flags": ["-isystem", "deps"]}}
NESTED_DEPS = {"files": {"include": ["src/**"]},
               "build": {"flags": ["-I", "sys/cairo", "-isystem", "sys"]}}


class Includes(LintCase):
    rules = ["include.*"]
    config = PROJECT

    def test_guide_order(self):
        self.clean(code("""
            #include <stdbool.h>
            #include <stddef.h>
            #include <stdint.h>
            #include <flanterm/flanterm.h>
            #include <drivers/serial_port.h>
            #include <lib/print.h>
            #include <mm/pmm.h>
        """), path="src/drivers/serial_port.c", files={
            "src/drivers/serial_port.h": "", "src/lib/print.h": "", "src/mm/pmm.h": "",
        })

    def test_unsorted(self):
        self.check(code("""
            #include <stdint.h>
            #include <stddef.h>
        """), [(2, 1, "include.order")])

    def test_groups_out_of_order(self):
        self.check(code("""
            #include <lib/print.h>
            #include <stdint.h>
        """), [(2, 1, "include.order")], files={"src/lib/print.h": ""})

    def test_own_header_after_libraries(self):
        self.check(code("""
            #include <stdint.h>
            #include <lib/print.h>
            #include <drivers/serial_port.h>
        """), [(3, 1, "include.order")], path="src/drivers/serial_port.c", files={
            "src/drivers/serial_port.h": "", "src/lib/print.h": "",
        })

    def test_blank_line_between(self):
        self.check(code("""
            #include <stddef.h>

            #include <stdint.h>
        """), [(3, 1, "include.order")])

    def test_library_in_system_include_dir(self):
        # A library whose headers the flags find with -isystem, to keep
        # its own warnings out of the builds, is still a library.
        self.clean(code("""
            #include <stdbool.h>
            #include <cairo.h>
            #include <glib.h>
        """), config=SYSTEM_DEPS, files={"deps/cairo.h": "", "deps/glib.h": ""})

    def test_library_in_system_include_dir_first(self):
        self.check(code("""
            #include <cairo.h>
            #include <stdbool.h>
        """), [(2, 1, "include.order")], config=SYSTEM_DEPS, files={"deps/cairo.h": ""})

    def test_library_under_a_system_include_dir(self):
        # The library's directory lies within a system directory, which
        # does not make its headers standard ones.
        self.clean(code("""
            #include <stdint.h>
            #include <cairo.h>
        """), config=NESTED_DEPS, files={"sys/cairo/cairo.h": ""})

    def test_source_outside_src(self):
        self.check("int x;\n", [(1, 1, "include.source-dir")], path="lib/print.c")

    def test_header_outside_src(self):
        self.check(code("""
            #ifndef DRIVERS__SERIAL_H
            #define DRIVERS__SERIAL_H

            #endif
        """), [(1, 1, "include.source-dir")], path="drivers/serial.h")

    def test_component_src(self):
        # A part built on its own, such as a kernel, keeps a src/ of its own.
        self.clean("int x;\n", path="kernel/src/main.c")

    def test_tests_outside_src(self):
        self.clean("int x;\n", path="tests/main.c")

    def test_source_library_outside_source_dir(self):
        self.check("int x;\n", [(1, 1, "include.source-dir")], path="lib/hid.c",
                   config=SRC_LIB)

    def test_public_header_outside_src(self):
        self.clean(PUBLIC_HID, path="include/foo/hid.h", config=LIB)

    def test_unselected_file_outside_src(self):
        # Only the files that the configuration selects are the project's.
        self.clean("int x;\n", path="vendor/x.c", config={
            "files": {"include": ["src/**"]}, "build": {"flags": ["-I", "src"]},
        })

    def test_header_shadows_standard_header(self):
        self.check(code("""
            #ifndef LIMITS_H
            #define LIMITS_H

            #endif
        """), [(1, 1, "include.shadow")], path="src/limits.h")

    def test_header_shadows_library_header(self):
        self.check(code("""
            #ifndef CAIRO_H
            #define CAIRO_H

            #endif
        """), [(1, 1, "include.shadow")], path="src/cairo.h", config={
            "files": {"include": ["src/**"]},
            "build": {"flags": ["-I", "src", "-isystem", "deps"]},
        }, files={"deps/cairo.h": ""})

    def test_header_in_directory_shadows_nothing(self):
        self.clean(code("""
            #ifndef LIB__LIMITS_H
            #define LIB__LIMITS_H

            #endif
        """), path="src/lib/limits.h")

    def test_quotes(self):
        self.check('#include "lib/print.h"\n', [(1, 10, "include.form")],
                   files={"src/lib/print.h": ""})

    def test_relative_angled(self):
        self.check("#include <../print.h>\n", [(1, 10, "include.form")])

    def test_source_library_internal(self):
        self.clean(code("""
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            #include <stdint.h>
            #include <foo/hid.h>

            #include "internal.h"
        """), path="src/hid.c", config=SRC_LIB,
            files={"include/foo/hid.h": "", "src/internal.h": ""})

    def test_source_library_internal_by_place(self):
        self.clean(code("""
            #include <foo/hid.h>

            #include "../hid.h"
        """), path="src/class/serial.c", config=SRC_LIB,
            files={"include/foo/hid.h": "", "src/hid.h": ""})

    def test_source_library_unresolved_quoted(self):
        self.check(code("""
            #include <foo/hid.h>

            #include "generated.h"
            #include "serial_internal.h"
        """), [(3, 10, "include.form"), (4, 10, "include.form")], path="src/hid.c",
            config=SRC_LIB, files={"include/foo/hid.h": ""})

    def test_internal_without_empty_line(self):
        self.check(code("""
            #include <foo/hid.h>
            #include "../hid.h"
        """), [(2, 1, "include.order")], path="src/class/serial.c", config=SRC_LIB,
            files={"include/foo/hid.h": "", "src/hid.h": ""})

    def test_internal_after_two_empty_lines(self):
        self.check(code("""
            #include <foo/hid.h>


            #include "../hid.h"
        """), [(4, 1, "include.order")], path="src/class/serial.c", config=SRC_LIB,
            files={"include/foo/hid.h": "", "src/hid.h": ""})

    def test_internal_before_angled(self):
        self.check(code("""
            #include "../hid.h"
            #include <foo/hid.h>
        """), [(2, 1, "include.order")], path="src/class/serial.c", config=SRC_LIB,
            files={"include/foo/hid.h": "", "src/hid.h": ""})

    def test_own_internal_header_first(self):
        self.clean(code("""
            #include <stddef.h>
            #include <foo/hid.h>

            #include "serial.h"
            #include "../ring_buffer.h"
        """), path="src/class/serial.c", config=SRC_LIB, files={
            "include/foo/hid.h": "", "src/class/serial.h": "", "src/ring_buffer.h": "",
        })

    def test_own_internal_header_after_another(self):
        self.check(code("""
            #include <foo/hid.h>

            #include "../ring_buffer.h"
            #include "serial.h"
        """), [(4, 1, "include.order")], path="src/class/serial.c", config=SRC_LIB, files={
            "include/foo/hid.h": "", "src/class/serial.h": "", "src/ring_buffer.h": "",
        })

    def test_source_library_public_quoted(self):
        self.check(code("""
            #include "../../include/foo/hid.h"
        """), [(1, 10, "include.form")], path="src/class/serial.c", config=SRC_LIB,
            files={"include/foo/hid.h": ""})


class Guards(LintCase):
    rules = ["guard.*"]
    config = PROJECT

    def test_project_guard(self):
        self.clean(code("""
            #ifndef DRIVERS__SERIAL_PORT_H
            #define DRIVERS__SERIAL_PORT_H

            void serial_init(void);

            #endif
        """), path="src/drivers/serial_port.h")

    def test_wrong_name(self):
        self.check(code("""
            #ifndef SERIAL_PORT_H
            #define SERIAL_PORT_H

            #endif
        """), [(1, 9, "guard.name")], path="src/drivers/serial_port.h")

    def test_project_guard_defined_to_one(self):
        self.check(code("""
            #ifndef DRIVERS__SERIAL_PORT_H
            #define DRIVERS__SERIAL_PORT_H 1

            #endif
        """), [(2, 9, "guard.name")], path="src/drivers/serial_port.h")

    def test_pragma_once(self):
        self.check("#pragma once\nint x;\n", [(1, 1, "guard.form"), (1, 1, "guard.form")],
                   path="src/a.h")

    def test_if_not_defined(self):
        self.check(code("""
            #if !defined(A_H)
            #define A_H
            #endif
        """), [(1, 1, "guard.form")], path="src/a.h")

    def test_library_guard(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #endif
        """), path="include/foo/hid.h", config=LIB)

    def test_library_guard_defined_to_nothing(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H

            #endif
        """), [(2, 9, "guard.name")], path="include/foo/hid.h", config=LIB)

    def test_internal_header_guard(self):
        self.check(code("""
            #ifndef FOO_CLASS_SERIAL_H
            #define FOO_CLASS_SERIAL_H 1

            #endif
        """), [], path="src/class/serial.h", config=SRC_LIB,
            rules=["guard.*"])

    def test_internal_guard_clash(self):
        self.clean(code("""
            #ifndef FOO_HID_H_INTERNAL
            #define FOO_HID_H_INTERNAL 1

            #endif
        """), path="src/hid.h", config=SRC_LIB, files={"include/foo/hid.h": PUBLIC_HID})

    def test_internal_guard_clash_unmarked(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #endif
        """), [(1, 9, "guard.name")],
            path="src/hid.h", config=SRC_LIB, files={"include/foo/hid.h": PUBLIC_HID})

    def test_pointless_internal_guard(self):
        self.check(code("""
            #ifndef FOO_SERIAL_H_INTERNAL
            #define FOO_SERIAL_H_INTERNAL 1

            #endif
        """), [(1, 9, "guard.name")], path="src/serial.h", config=SRC_LIB,
            files={"include/foo/hid.h": PUBLIC_HID})

    def test_code_outside_guard(self):
        self.check(code("""
            int x;
            #ifndef A_H
            #define A_H
            #endif
        """), [(1, 1, "guard.form")], path="src/a.h")

    def test_unique(self):
        self.check(code("""
            #ifndef A_H
            #define A_H
            #endif
        """), [(1, 9, "guard.unique"), ("src/b.h", 1, 9, "guard.unique"),
               ("src/b.h", 1, 9, "guard.name")],
            path="src/a.h", files={"src/b.h": "#ifndef A_H\n#define A_H\n#endif\n"})


class Messages(LintCase):
    rules = ["pp.message"]
    config = {"project": {"standards": ["c11"]}}

    def test_sentences(self):
        self.clean(code("""
            #if !defined(__STDC_VERSION__)
            #   error "Foo needs C99 or later."
            #endif
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif
            #warning "efi_main() takes the image handle first."
            _Static_assert(sizeof(int) == 4, "Foo needs a 32-bit int.");
            _Static_assert(sizeof(long) >= 4, "Foo needs a long of " "32 bits or more.");
        """))

    def test_not_sentences(self):
        self.check(code("""
            #if !defined(__STDC_VERSION__)
            #   error "foo needs C99 or later"
            #endif
            #warning "Deprecated"
            _Static_assert(sizeof(int) == 4, "sizes differ.");
        """), [(2, 11, "pp.message"), (4, 10, "pp.message"), (5, 34, "pp.message")])

    def test_unquoted(self):
        self.check(code("""
            #ifdef __cplusplus
            #   error This file is C, not C++.
            #endif
        """), [(2, 11, "pp.message")])

    def test_assertion_without_message(self):
        self.clean("static_assert(sizeof(int) == 4);\n",
                   config={"project": {"standards": ["c23"]}})


class DirectiveIndent(LintCase):
    rules = ["pp.indent"]

    def test_guide_example(self):
        self.clean(code("""
            #ifndef ARCH__CPU_H
            #define ARCH__CPU_H

            #if defined(__x86_64__) || defined(__i386__)
            #   define ARCH_HAS_IO_PORTS 1
            #   if defined(__x86_64__)
            #       define ARCH_BITS 64
            #   else
            #       define ARCH_BITS 32
            #   endif
            #endif

            #if ARCH_HAS_IO_PORTS
            #define PORT_COUNT 65536

            uint8_t inb(uint16_t port);
            #else
            #   define PORT_COUNT 0
            #endif

            #endif
        """), path="src/arch/cpu.h")

    def test_directive_branch_beside_code_branch(self):
        self.clean(code("""
            #if X
            int z;
            #else
            #   error "This needs X."
            #endif
        """))

    def test_unindented_branch_beside_code_branch(self):
        self.check(code("""
            #if !defined(X)
            #error "This needs X."
            #else
            int z;
            #endif
        """), [(2, 2, "pp.indent")])

    def test_code_branch_beside_directive_branch(self):
        self.check(code("""
            #if X
            #   define Y 1
            int z;
            #else
            #   define Y 0
            #endif
        """), [(2, 5, "pp.indent")])

    def test_branch_with_code_nested_in_it(self):
        self.clean(code("""
            #if A
            #if B
            int z;
            #endif
            #else
            #   define C 1
            #endif
        """))

    def test_comment_at_the_directives_level(self):
        self.clean(code("""
            #if defined(__x86_64__) || defined(__i386__)
            #   define ARCH_HAS_IO_PORTS 1
                // The width of the general-purpose registers.
            #   if defined(__x86_64__)
                    /* Long mode. */
            #       define ARCH_BITS 64
            #   endif
            #endif
        """))

    def test_comment_at_column_zero_among_directives(self):
        self.check(code("""
            #if defined(__x86_64__)
            // The width of the general-purpose registers.
            #   define ARCH_BITS 64
            #endif
        """), [(2, 1, "pp.indent")])

    def test_comment_in_a_branch_of_code(self):
        self.clean(code("""
            #if defined(__x86_64__)
            // The width of the general-purpose registers.
            int bits = 64;
            #endif
        """))

    def test_trailing_comment_among_directives(self):
        self.clean(code("""
            #if defined(__x86_64__)
            #   define ARCH_BITS 64 // Long mode.
            #endif
        """))

    def test_unindented_in_directive_block(self):
        self.check(code("""
            #if defined(X)
            #define Y 1
            #endif
        """), [(2, 2, "pp.indent")])

    def test_indented_in_code_block(self):
        self.check(code("""
            #if defined(X)
            #   define Y 1
            int z;
            #endif
        """), [(2, 5, "pp.indent")])

    def test_hash_not_at_column_zero(self):
        self.check("void f(void) {\n    #if X\n    #endif\n}\n",
                   [(2, 5, "pp.indent"), (3, 5, "pp.indent")])


class BranchBlankLines(LintCase):
    rules = ["pp.blank-lines"]

    def test_guide_example(self):
        self.check(code("""
            #if defined(__x86_64__)

            #   define ARCH_BITS 64

            #endif
        """), [(2, 1, "pp.blank-lines"), (4, 1, "pp.blank-lines")])
        self.clean(code("""
            #if defined(__x86_64__)
            #   define ARCH_BITS 64
            #endif
        """))

    def test_every_branch(self):
        self.check(code("""
            #ifdef __cplusplus
            #   include <a.h>
            #else

            #   include <b.h>
            #endif
        """), [(4, 1, "pp.blank-lines")])

    def test_blank_lines_inside_the_branch(self):
        self.clean(code("""
            #if defined(X)
            #   define A 1
            #   define B 2

            #   define C 3
            #endif
        """))

    def test_branch_of_code_keeps_them(self):
        self.clean(code("""
            #ifndef __cplusplus

            int x;

            #else
            #   include <c.h>
            #endif
        """))

    def test_checks_that_wrap_the_header(self):
        # Their #else counts as no level, whatever it holds, and sets it
        # apart by one blank line at each end.
        self.clean(code("""
            #ifndef A_H
            #define A_H 1

            #if A_REVISION < 201112L
            #   error "A needs C11 or later."
            #else

            #undef noreturn
            #define noreturn _Noreturn

            #endif

            #endif
        """), path="src/a.h", rules=["pp.blank-lines", "pp.indent"])
        self.check(code("""
            #ifndef A_H
            #define A_H 1

            #if A_REVISION < 201112L
            #   error "A needs C11 or later."
            #else
            #   undef noreturn
            #   define noreturn _Noreturn
            #endif

            #endif
        """), [(6, 1, "pp.blank-lines"), (7, 5, "pp.indent"), (8, 5, "pp.indent"),
               (9, 1, "pp.blank-lines")], path="src/a.h", rules=["pp.blank-lines", "pp.indent"])

    def test_checks_that_do_not_wrap_the_header(self):
        # A block that something follows in the guard wraps none of it.
        self.clean(code("""
            #ifndef A_H
            #define A_H 1

            #if A_REVISION < 201112L
            #   error "A needs C11 or later."
            #else
            #   define A_MODERN 1
            #endif

            #define A_SIZE 8

            #endif
        """), path="src/a.h", rules=["pp.blank-lines", "pp.indent"])

    def test_include_guard_keeps_them(self):
        self.clean(code("""
            #ifndef A_H
            #define A_H 1

            #define A_SIZE 8

            #endif
        """), path="src/a.h")


class ConditionComments(LintCase):
    rules = ["pp.endif-comment"]

    def long_block(self, opener, middle, closer):
        lines = [opener] + ["int a%d;" % n for n in range(11)] + [middle] + [
            "int b%d;" % n for n in range(11)] + [closer]
        return "\n".join(lines) + "\n"

    def test_bare_whatever_the_length(self):
        self.clean(self.long_block("#if defined(__x86_64__)", "#else", "#endif"))
        self.clean("#if A\nint x;\n#else\nint y;\n#endif\n")

    def test_comments(self):
        self.check(self.long_block("#if defined(__x86_64__)", "#else // defined(__x86_64__)",
                                   "#endif // defined(__x86_64__)"),
                   [(13, 7, "pp.endif-comment"), (25, 8, "pp.endif-comment")])
        self.check("#if A\nint x;\n#else /* not A */\nint y;\n#endif // A\n",
                   [(3, 7, "pp.endif-comment"), (5, 8, "pp.endif-comment")])

    def test_guard_stays_bare(self):
        self.check("#ifndef A_H\n#define A_H\nint x;\n#endif // A_H\n",
                   [(4, 8, "pp.endif-comment")], path="src/a.h")


class ConditionWrap(LintCase):
    rules = ["pp.condition-wrap"]

    def test_guide_example(self):
        self.clean(code("""
            #if defined(__x86_64__) || defined(__aarch64__) || defined(__powerpc64__) \\
             || (defined(__riscv) && __riscv_xlen == 64) || defined(__loongarch64)
            #endif
        """))

    def test_misaligned(self):
        self.check(code("""
            #if defined(__x86_64__) || defined(__aarch64__) || defined(__powerpc64__) \\
                || (defined(__riscv) && __riscv_xlen == 64) || defined(__loongarch64)
            #endif
        """), [(2, 5, "pp.condition-wrap")])


class MacroParens(LintCase):
    rules = ["macro.parens"]

    def test_extension_statement_expression(self):
        self.clean(code("""
            #define F(x) __extension__ ({ \\
                __typeof__(x) F_x = (x); \\
                F_x; \\
            })
        """))

    def test_good(self):
        self.clean(code("""
            #define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))
            #define PAGE_SIZE ((size_t)0x1000)
            #define STR(x) #x
            #define CAT(a, b) a##b
            #define CALL(f) f(1)
            #define DECLARE(type, name) static type name;
            #define CONTAINER_OF(ptr, type, member) ((type *)((char *)(ptr) - offsetof(type, member)))
            #define WRAP(x) g(x, 1)
            #define OP(a, op, b) ((a) op (b))
            #define FIELD(s, f) ((s).f)
            #define LOG(...) printf(__VA_ARGS__)
            #define ONE 1
            #define NAME foo
        """))

    def test_unparenthesised_body(self):
        self.check("#define SUM 1 + 2\n#define CAST (size_t)0x1000\n#define NEG -1\n",
                   [(1, 13, "macro.parens"), (2, 14, "macro.parens"), (3, 13, "macro.parens")])

    def test_unparenthesised_parameter(self):
        self.check("#define DOUBLE(x) (x * 2)\n#define GET(p) (p->field)\n",
                   [(1, 20, "macro.parens"), (2, 17, "macro.parens")])


class StatementMacros(LintCase):
    rules = ["macro.statement", "macro.locals"]
    config = GNU11

    def test_guide_examples(self):
        self.clean(code("""
            #define WRITE_REG(dev, offset, value) do { \\
                __auto_type WRITE_REG_dev = (dev); \\
                __auto_type WRITE_REG_offset = (offset); \\
                __auto_type WRITE_REG_value = (value); \\
                mmio_write32(WRITE_REG_dev->base + WRITE_REG_offset, WRITE_REG_value); \\
            } while (0)

            #define MIN(a, b) ({ \\
                __auto_type MIN_a = (a); \\
                __auto_type MIN_b = (b); \\
                MIN_a < MIN_b ? MIN_a : MIN_b; \\
            })
        """))

    def test_bare_statements(self):
        self.check("#define F(x) g(x); h(x)\n#define G(x) if (x) g()\n",
                   [(1, 14, "macro.statement"), (2, 14, "macro.statement")])

    def test_semicolon_after_while(self):
        self.check("#define F() do { g(); } while (0);\n", [(1, 34, "macro.statement")])

    def test_missing_local(self):
        self.check(code("""
            #define F(x) do { \\
                g(x); \\
                h(x); \\
            } while (0)
        """), [(1, 9, "macro.locals")])

    def test_parameter_used_after_local(self):
        self.check(code("""
            #define F(x) do { \\
                __auto_type F_x = (x); \\
                g(F_x); \\
                h(x); \\
            } while (0)
        """), [(4, 7, "macro.locals")])

    def test_parameter_stringised_after_local(self):
        self.clean(code("""
            #define CHECK(cond) do { \\
                __auto_type CHECK_cond = (cond); \\
                if (!CHECK_cond) { \\
                    fail("failed: " #cond); \\
                } \\
            } while (0)
        """))

    def test_parameter_pasted_after_local(self):
        self.clean(code("""
            #define SAVE(kind, value) do { \\
                __auto_type SAVE_value = (value); \\
                save(kind ## value, SAVE_value); \\
            } while (0)
        """))

    def test_strict_mode_uses_typeof(self):
        self.check(code("""
            #define F(x) do { \\
                __auto_type F_x = (x); \\
                g(F_x); \\
            } while (0)
        """), [(2, 5, "macro.locals")], config=C99)

    def test_statement_expression_in_strict_mode(self):
        self.check("#define F(x) ({ __typeof__(x) F_x = (x); F_x; })\n",
                   [(1, 14, "macro.statement")], config=C99)

    def test_extension_statement_expression_in_strict_mode(self):
        self.clean(code("""
            #define F(x) __extension__ ({ \\
                __typeof__(x) F_x = (x); \\
                F_x; \\
            })
        """), config=C99)


class Evaluation(LintCase):
    rules = ["macro.locals", "macro.evaluation"]

    def test_gnu_dialects_use_statement_expressions(self):
        self.check(code("""
            #define MIN(a, b) ((a) < (b) ? (a) : (b))
            #define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))
            #define PLUS_ONE(x) ((x) + 1)
            #define MAX(a, b) ({ \\
                __auto_type MAX_a = (a); \\
                __auto_type MAX_b = (b); \\
                MAX_a > MAX_b ? MAX_a : MAX_b; \\
            })
        """), [(1, 9, "macro.locals")], config={"project": {"standards": ["gnu11"]}})

    def test_strict_modes_as_a_last_resort(self):
        self.check(code("""
            #define MIN(a, b) ((a) < (b) ? (a) : (b))
            #define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))
        """), [(1, 9, "macro.evaluation")], config={"project": {"standards": ["c11"]}})

    def test_types_are_not_evaluated(self):
        self.clean(code("""
            #include <stddef.h>

            #define CONTAINER_OF(ptr, type, member) \\
                ((type *)(void *)((char *)(ptr) - offsetof(type, member)))
            #define AS_CONST(type, ptr) ((const type *const)(ptr) + sizeof(type))
        """), config={"project": {"standards": ["c11"]}})

    def test_a_product_is_not_a_cast(self):
        self.check(code("""
            #define SQUARE_PLUS(a, b) ((a * a) + (b))
        """), [(1, 9, "macro.evaluation")], config={"project": {"standards": ["c11"]}})

    def test_any_compiler_statement_macros(self):
        self.check(code("""
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            #define FOO_TWICE(x) do { \\
                foo_use(x); \\
                foo_use(x); \\
            } while (0)
        """), [(5, 9, "macro.evaluation")], path="src/twice.c", config={"project": {
            "name": "foo", "kind": "source-library", "standards": ["c99"],
        }})


class HeaderPlaces(LintCase):
    rules = ["include.place"]

    def test_next_to_their_sources(self):
        self.clean("int x;\n", path="src/drivers/serial_port.h",
                   files={"src/drivers/serial_port.c": "int y;\n"})

    def test_a_separate_include_directory(self):
        self.check("int x;\n", [(1, 1, "include.place")], path="include/drivers/serial_port.h",
                   files={"src/drivers/serial_port.c": "int y;\n"})

    def test_away_from_their_source(self):
        self.check("int x;\n", [(1, 1, "include.place")], path="src/headers/serial_port.h",
                   files={"src/drivers/serial_port.c": "int y;\n"})

    def test_libraries(self):
        self.clean("int x;\n", path="include/foo/hid.h",
                   config={"project": {"name": "foo", "kind": "library"}})


class EvaluationOfArgumentLists(LintCase):
    rules = ["macro.locals", "macro.evaluation"]

    def test_a_body_that_gives_several_arguments(self):
        self.check(
            "#define PCI_ADDRESS_ARGS(a) (a).bus, (a).devfn >> 3, (a).devfn & 7\n",
            [(1, 9, "macro.evaluation")], config={"project": {"standards": ["gnu11"]}},
        )


class EvaluationInConstantExpressions(LintCase):
    rules = ["macro.locals", "macro.evaluation"]
    config = {"project": {"standards": ["gnu11"]}}

    def test_a_macro_that_an_array_size_uses(self):
        self.check(code("""
            #define MIN(a, b) ((a) < (b) ? (a) : (b))
            #define MAX(a, b) ((a) > (b) ? (a) : (b))
            #define BUFFER_SIZE MIN(64, 128)

            static unsigned char buffer[BUFFER_SIZE];

            int f(int x, int y) {
                switch (x) {
                    case MAX(1, 2): {
                        return y;
                    }
                    default: {
                        return MIN(x, y);
                    }
                }
            }
        """), [(1, 9, "macro.evaluation"), (2, 9, "macro.evaluation")])

    def test_a_macro_used_only_at_run_time(self):
        self.check(code("""
            #define MIN(a, b) ((a) < (b) ? (a) : (b))

            int f(int x, int y) {
                return MIN(x, y);
            }
        """), [(1, 9, "macro.locals")])
