from helpers import LintCase, code

C99 = {"project": {"standards": ["c99"]}}
C11 = {"project": {"standards": ["c11"]}}
C23 = {"project": {"standards": ["c23"]}}
GNU11 = {"project": {"standards": ["gnu11"]}}
STRICT_AND_GNU = {"project": {"standards": ["c11", "gnu11"]}}


class Keywords(LintCase):
    rules = ["std.keyword"]

    def test_gnu_dialect(self):
        self.check(code("""
            void f(void) {
                __asm__ volatile ("nop");
                asm volatile ("nop");
                __typeof__(f) *g = f;
            }
        """), [(2, 5, "std.keyword"), (4, 5, "std.keyword")], config=GNU11)

    def test_strict_mode(self):
        self.check(code("""
            void f(void) {
                __asm__ volatile ("nop");
                asm volatile ("nop");
                __typeof__(f) *g = f;
                typeof(f) *h = f;
            }
        """), [(3, 5, "std.keyword"), (5, 5, "std.keyword")], config=C11)

    def test_several_standards(self):
        self.check("void f(void) {\n    asm volatile (\"nop\");\n}\n", [(2, 5, "std.keyword")],
                   config=STRICT_AND_GNU)


class Revisions(LintCase):
    rules = ["std.revision"]

    def test_c23_forms_before_c23(self):
        self.check(code("""
            constexpr int a = 1;
            [[nodiscard]] int f(void);
            int *p = nullptr;
            struct s v = {};
        """), [(1, 1, "std.revision"), (2, 1, "std.revision"), (3, 10, "std.revision"),
               (4, 14, "std.revision")], config=C11)

    def test_c11_forms_in_c99(self):
        self.check(code("""
            _Static_assert(1, "x");
            _Alignas(16) char buf[16];
        """), [(1, 1, "std.revision"), (2, 1, "std.revision")], config=C99)

    def test_forms_under_a_condition_for_their_standard(self):
        self.clean(code("""
            #if (defined(__cplusplus) && __cplusplus >= 201103L) \\
             || (!defined(__cplusplus) && defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L)
            static_assert(sizeof(long long) == 8, "Foo needs a 64-bit long long.");
            #elif !defined(__cplusplus) && defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
            _Static_assert(sizeof(long long) == 8, "Foo needs a 64-bit long long.");
            #endif
        """), config={"project": {"standards": ["c11", "c17", "c23"], "freestanding": True}})

    def test_forms_in_macros_under_a_condition_for_their_standard(self):
        self.clean(code("""
            #if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L
            #   define FOO_NULL nullptr
            #else
            #   define FOO_NULL ((void *)0)
            #endif
        """), config={"project": {"standards": ["c11", "c23"]}})

    def test_forms_in_macros_without_a_condition(self):
        self.check("#define FOO_NULL nullptr\n", [(1, 18, "std.revision")], config=C11)

    def test_names_that_later_standards_take_for_keywords(self):
        # Strict C11 has no constexpr, typeof, or asm, so a file may name
        # things so, and no rule takes them for the keywords.
        self.clean(code("""
            int main(void) {
                int typeof = 1;
                int constexpr = 2;
                int asm = 3;
                return typeof + constexpr + asm;
            }
        """), config=C11, rules=["std.*", "decl.specifier-order", "space.keyword-paren",
                                 "tool.parse"])

    def test_forms_under_other_conditions(self):
        self.check(code("""
            #ifdef FOO_CHECKS
            _Static_assert(sizeof(long long) == 8, "Foo needs a 64-bit long long.");
            #endif
        """), [(2, 1, "std.revision")], config=C99)

    def test_c23_writes_its_own_forms(self):
        self.check(code("""
            #include <stdbool.h>
            int *p = NULL;
            _Static_assert(1, "x");
            struct s v = { 0 };
        """), [(1, 1, "std.revision"), (2, 10, "std.revision"), (3, 1, "std.revision"),
               (4, 14, "std.revision")], config=C23)

    def test_c11_gnu_attributes(self):
        self.check("__attribute__((noreturn)) void halt(void);\n", [(1, 1, "std.revision")],
                   config=C11)

    def test_c11_gnu_attributes_in_public_headers(self):
        # A public header keeps the GNU forms for code that C++ builds too,
        # but not for code of C alone.
        self.check(code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L)
            #   error "Foo needs C11 or later."
            #endif

            extern __attribute__((__aligned__(16))) char foo_shared[16];
            #define FOO_ALIGNMENT __alignof__(long double)

            #ifndef __cplusplus
            extern __attribute__((__aligned__(16))) char foo_buffer[16];
            #   define FOO_C_ALIGNMENT __alignof__(long double)
            #endif
        """), [(9, 8, "std.revision"), (10, 28, "std.revision")], path="include/foo/a.h",
            config={"project": {"name": "foo", "kind": "library", "standards": ["c11"]}})

    def test_header_first_takes_nothing_from_itself(self):
        # The library's own <stdint.h> defines int8_t from __INT8_TYPE__.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c99"],
                              "freestanding": True},
                  "build": {"flags": ["-ffreestanding", "-nostdinc", "-isystem", "include"],
                            "file": [{"paths": ["include/*.h"], "minimum": "c99"}]}}
        self.clean("typedef __INT8_TYPE__ int8_t;\n", path="include/stdint.h",
                   rules=["std.header-first"], config=config)
        self.check("typedef __INT8_TYPE__ foo_byte;\n", [(1, 9, "std.header-first")],
                   path="include/foo.h", files={"include/stdint.h": "\n"},
                   rules=["std.header-first"], config=config)

    def test_c11_header_takes_nothing_from_itself(self):
        # The header is the <stdnoreturn.h> that -isystem include finds.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c11"]},
                  "build": {"flags": ["-isystem", "include"], "file": [
                      {"paths": ["include/*.h"], "minimum": "c11", "cxx_minimum": False},
                  ]}}
        self.clean("#define noreturn _Noreturn\n", path="include/stdnoreturn.h",
                   config=config)
        self.check("#define FOO_NORETURN _Noreturn\n", [(1, 22, "std.revision")],
                   path="include/foo.h", files={"include/stdnoreturn.h": "\n"}, config=config)


FREESTANDING_SOURCE_LIBRARY = {"project": {
    "name": "foo", "kind": "source-library", "standards": ["c99", "c11", "c17", "c23"],
    "freestanding": True,
}}
FREESTANDING_C23_SOURCE_LIBRARY = {"project": {
    "name": "foo", "kind": "source-library", "standards": ["c23"], "freestanding": True,
}}
FREESTANDING_LIBRARY = {"project": {
    "name": "foo", "kind": "library", "standards": ["c11"], "freestanding": True,
}}


class Freestanding(LintCase):
    rules = ["std.freestanding"]
    path = "src/copy.c"

    def test_headers_that_no_standard_makes_freestanding(self):
        self.check(code("""
            #include <stdatomic.h>
            #include <stdbool.h>
            #include <stdckdint.h>
            #include <stddef.h>
            #include <string.h>
        """), [(1, 10, "std.freestanding"), (3, 10, "std.freestanding"),
               (5, 10, "std.freestanding")], config=FREESTANDING_SOURCE_LIBRARY)

    def test_a_later_standards_header_under_its_condition(self):
        self.clean(code("""
            #include <stddef.h>
            #if __STDC_VERSION__ >= 202311L
            #   include <stdbit.h>
            #endif
        """), config=FREESTANDING_SOURCE_LIBRARY)

    def test_c23_makes_string_h_freestanding_but_not_stdlib_h(self):
        self.check(code("""
            #include <stdlib.h>
            #include <string.h>
        """), [(1, 10, "std.freestanding")], config=FREESTANDING_C23_SOURCE_LIBRARY)

    def test_functions_that_need_a_support_library(self):
        self.check(code("""
            #include <string.h>

            size_t foo_length(const char *text, void *dest, size_t count) {
                memcpy(dest, text, count);
                return strlen(text);
            }
        """), [(5, 12, "std.freestanding")], config=FREESTANDING_C23_SOURCE_LIBRARY)

    def test_stdbit_functions_rather_than_their_macros(self):
        self.check(code("""
            #include <stdbit.h>

            unsigned int foo_ones(unsigned int mask) {
                unsigned int (*count)(unsigned int) = stdc_count_ones_ui;
                return (stdc_count_ones_ui)(mask) + stdc_count_ones_ui(mask) + count(mask);
            }
        """), [(4, 43, "std.freestanding"), (5, 13, "std.freestanding")],
                   config=FREESTANDING_C23_SOURCE_LIBRARY)

    def test_stdbit_macros_named_in_directives(self):
        # These name the macros, and use no function.
        self.clean(code("""
            #include <stdbit.h>

            #undef stdc_count_ones_ui
            #define stdc_count_ones_ui(value) __builtin_popcount(value)
            #ifdef stdc_bit_width
            #   define FOO_WIDTH(x) stdc_bit_width(x)
            #elif defined(stdc_bit_floor) || defined stdc_bit_ceil
            #   define FOO_WIDTH(x) 0
            #endif
        """), config=FREESTANDING_C23_SOURCE_LIBRARY)

    def test_a_function_the_library_defines(self):
        self.clean(code("""
            #include <stddef.h>

            size_t strlen(const char *text) {
                size_t length = 0;
                while (text[length] != 0) {
                    length++;
                }
                return length;
            }

            size_t foo_length(const char *text) {
                return strlen(text);
            }
        """), config=FREESTANDING_SOURCE_LIBRARY)

    def test_public_headers_do_without_the_memory_functions(self):
        self.check(code("""
            #ifndef FOO_COPY_H
            #define FOO_COPY_H 1

            #include <stddef.h>

            static inline void foo_copy(void *dest, const void *src, size_t count) {
                __builtin_memcpy(dest, src, count);
            }

            #endif
        """), [(7, 5, "std.freestanding")], path="include/foo/copy.h",
                   config=FREESTANDING_LIBRARY)

    def test_compiled_library_sources_and_programs_choose_their_own(self):
        self.clean("#include <stdatomic.h>\n#include <string.h>\n", path="src/copy.c",
                   config=FREESTANDING_LIBRARY)
        self.clean("#include <stdatomic.h>\n#include <string.h>\n",
                   config={"project": {"standards": ["c11"], "freestanding": True}})

    def test_hosted_libraries(self):
        self.clean("#include <stdio.h>\n", config={"project": {
            "name": "foo", "kind": "source-library", "standards": ["c11"],
        }})


class ScopeAdditions(LintCase):
    def test_extension_in_strict_mode(self):
        text = "int f(int *p) {\n    return __extension__ ({ int t = *p; t + 1; });\n}\n"
        self.check(text, [(2, 12, "std.extension")], rules=["std.extension"], config=C11)
        self.clean(text, rules=["std.extension"], config=GNU11)

    def test_extension_in_libraries(self):
        self.clean("int foo_f(int *p) {\n    return __extension__ ({ int t = *p; t + 1; });\n}\n",
                   rules=["std.extension"], path="src/f.c", config={"project": {
                       "name": "foo", "kind": "source-library", "standards": ["c11"],
                       "any_compiler": False,
                   }})

    def test_alternate_keywords(self):
        self.check(code("""
            static __inline__ void f(void) {
                __asm__ __volatile__ ("hlt");
            }
            int *__restrict p;
        """), [(1, 8, "std.alternate-keyword"), (2, 13, "std.alternate-keyword"),
               (4, 6, "std.alternate-keyword")], rules=["std.alternate-keyword"], config=C11)

    def test_alternate_keywords_in_public_headers(self):
        # A public header keeps one where a language or a standard that
        # compiles it lacks the keyword, as C++ lacks restrict.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
        self.check(code("""
            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            static __inline__ int foo_count(void) {
                __asm__ __volatile__ ("" ::: "memory");
                return 0;
            }

            #if !defined(__cplusplus)
            #   define FOO_RESTRICT restrict
            #elif defined(__GNUC__)
            #   define FOO_RESTRICT __restrict
            #else
            #   define FOO_RESTRICT
            #endif
        """), [(5, 8, "std.alternate-keyword"), (6, 13, "std.alternate-keyword")],
            path="include/foo/a.h", rules=["std.alternate-keyword"], config=config)
        # C89, which a header without that check builds as, lacks inline.
        self.check(code("""
            #if defined(__GNUC__)
            #   define FOO_INLINE __inline__
            #   define FOO_BARRIER() __asm__ __volatile__ ("" ::: "memory")
            #endif
        """), [(3, 34, "std.alternate-keyword")], path="include/foo/b.h",
            rules=["std.alternate-keyword"], config=config)

    def test_past_a_check_that_another_file_decides(self):
        # The check's #error branch, which reads FOO_REVISION as 0, stops
        # the builds that would take it, so the code past it is C99's and
        # later's alone, where restrict is a keyword.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]},
                  "build": {"file": [{"paths": ["include/foo/a.h"], "minimum": "c99",
                                      "cxx_minimum": "c++11"}]}}
        self.check(code("""
            #include <foo/revision.h>

            #if FOO_REVISION < 199901L
            #   error "Foo needs C99 or C++11 or later."
            #else
            #ifndef __cplusplus
            void foo_copy(void *__restrict dest, const void *__restrict src);
            #endif
            #endif
        """), [(7, 21, "std.alternate-keyword"), (7, 50, "std.alternate-keyword")],
            path="include/foo/a.h", rules=["std.alternate-keyword"], config=config)

    def test_va_opt_before_c23(self):
        self.check(code("""
            #define LOG(format, ...) printf(format __VA_OPT__(,) __VA_ARGS__)
        """), [(1, 40, "std.revision")], rules=["std.revision"], config=GNU11)

    def test_gnu_comma_in_c23(self):
        self.check(code("""
            #define LOG(format, ...) printf(format, ## __VA_ARGS__)
            #define LOG2(format, ...) printf(format __VA_OPT__(,) __VA_ARGS__)
        """), [(1, 41, "std.revision")], rules=["std.revision"], config=C23)

    def test_c99_static_assertions_under_a_condition(self):
        self.check(code("""
            #if __STDC_VERSION__ >= 201112L
            _Static_assert(sizeof(int) >= 2, "An int has 16 bits at least.");
            #endif
        """), [(2, 1, "std.revision")], rules=["std.revision"], config=C99)

    def test_the_negative_array_trick(self):
        self.clean("typedef char int_has_16_bits[sizeof(int) >= 2 ? 1 : -1];\n",
                   rules=["std.revision", "decl.typedef-place"], config=C99)
        self.clean("typedef char int_has_16_bits[sizeof(int) >= 2 ? 1 : -1];\n",
                   rules=["std.revision", "decl.typedef-place"], config=C23)
        self.check(code("""
            void f(void) {
                typedef char int_has_16_bits[sizeof(int) >= 2 ? 1 : -1];
            }
        """), [(2, 5, "std.revision")], rules=["std.revision"], config=C99)


class FreestandingConditions(LintCase):
    rules = ["std.freestanding"]
    path = "src/atomic.c"

    def test_an_include_under_has_include(self):
        self.check(code("""
            #if defined(__has_include)
            #   if __has_include(<stdatomic.h>)
            #       include <stdatomic.h>
            #   endif
            #endif
        """), [(3, 17, "std.freestanding")], config=FREESTANDING_SOURCE_LIBRARY)
