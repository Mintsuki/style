from helpers import LintCase, code

from style_lint.config import Config, ConfigError

LIB = {"project": {"name": "foo", "kind": "library"}}
SRC_LIB = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]},
           "build": {"flags": ["-I", "include"]}}

GUIDE_HEADER = code("""
    #ifndef FOO_HID_H
    #define FOO_HID_H 1

    #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
    #   error "Foo needs C99 or later."
    #endif

    #include <stddef.h>
    #include <stdint.h>

    #if defined(__GNUC__)
    #   define FOO_NORETURN __attribute__((__noreturn__))
    #else
    #   define FOO_NORETURN
    #endif

    #if !defined(__cplusplus)
    #   define FOO_RESTRICT restrict
    #elif defined(__GNUC__)
    #   define FOO_RESTRICT __restrict
    #else
    #   define FOO_RESTRICT
    #endif

    #ifdef __cplusplus
    extern "C" {
    #endif

    #pragma pack(push, 1)
    struct foo_hid_report_header {
        uint8_t id;
        uint16_t length;
    };
    #pragma pack(pop)

    FOO_NORETURN void foo_hid_panic(const char *message);
    size_t foo_hid_read(void *FOO_RESTRICT buffer, size_t size);

    #ifdef __cplusplus
    }
    #endif

    #endif
""")


class PublicHeaders(LintCase):
    rules = ["lib.*", "guard.*", "name.prefix", "pp.indent", "include.*"]
    path = "include/foo/hid.h"
    config = LIB

    def test_guide_header(self):
        self.clean(GUIDE_HEADER)

    def test_guide_header_in_source_library(self):
        self.clean(GUIDE_HEADER, config=SRC_LIB)

    def test_no_cxx(self):
        # A header that the configuration says is no C++ needs no extern "C",
        # and takes no C++ keyword's name for one.
        text = code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            void foo_hid_init(int class);

            #endif
        """)
        self.check(text, [(4, 1, "lib.extern-c"), (4, 23, "lib.keyword")])
        self.clean(text, config=dict(LIB, build={"file": [
            {"paths": ["include/foo/hid.h"], "minimum": "c11", "cxx_minimum": False},
        ]}))

    def test_no_extern_c_where_nothing_takes_a_linkage(self):
        # Macros, types, typedefs of function types, and static functions
        # take none.
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #define FOO_HID_VERSION 2

            struct foo_hid_report {
                int length;
            };

            typedef void (*foo_hid_handler)(struct foo_hid_report *report);

            static inline int foo_hid_length(const struct foo_hid_report *report) {
                return report->length;
            }

            #endif
        """))

    def test_macros_around_the_block(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #include <stdint.h>

            #define FOO_HID_VERSION 2

            #ifdef __cplusplus
            extern "C" {
            #endif

            uint32_t foo_hid_version(void);

            #ifdef __cplusplus
            }
            #endif

            #define FOO_HID_REVISION 1

            #endif
        """))

    def test_declarations_outside_the_block(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            int foo_hid_count(void);

            #ifdef __cplusplus
            }
            #endif

            void foo_hid_reset(void);
            extern int foo_hid_errors;

            #endif
        """), [(14, 1, "lib.extern-c"), (15, 1, "lib.extern-c")])

    def test_two_blocks(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            int foo_hid_count(void);

            #ifdef __cplusplus
            }
            #endif

            #define FOO_HID_VERSION 2

            #ifdef __cplusplus
            extern "C" {
            #endif

            void foo_hid_reset(void);

            #ifdef __cplusplus
            }
            #endif

            #endif
        """))

    def test_where_only_c_builds(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifndef __cplusplus
            void foo_hid_reset(void);
            #endif

            #endif
        """))

    def test_block_closing_in_another_branch(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #if defined(FOO_HID_RESET)
            void foo_hid_reset(void);

            #ifdef __cplusplus
            }
            #endif
            #endif

            #endif
        """), [(4, 1, "lib.extern-c")], rules=["lib.extern-c"])

    def test_includes_stay_out_of_extern_c(self):
        # As does the include of a header for C++ alone, in a block of its
        # own after the one that closes it.
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #include <stdint.h>

            uint32_t foo_hid_version(void);

            #ifdef __cplusplus
            }
            #include <stddef.h>
            #endif

            #endif
        """), [(8, 1, "lib.extern-c"), (12, 1, "lib.extern-c")], rules=["lib.extern-c"])

    def test_extern_c_inside_wrapping_checks(self):
        # Checks that wrap the rest of the header stay out of the block.
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #include <stdint.h>

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #elif defined(__cplusplus) && __cplusplus < 201103L
            #   error "Foo needs C++11 or later."
            #else

            #ifdef __cplusplus
            extern "C" {
            #endif

            uint32_t foo_hid_version(void);

            #ifdef __cplusplus
            }
            #endif

            #ifdef __cplusplus
            #   include <stddef.h>
            #endif

            #endif

            #endif
        """), rules=["lib.extern-c"])

    def test_includes_for_cxx_alone_after_extern_c(self):
        # The guide puts them there, apart from the header's other includes.
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #include <stdint.h>

            #ifdef __cplusplus
            extern "C" {
            #endif

            uint32_t foo_hid_version(void);

            #ifdef __cplusplus
            }
            #endif

            #ifdef __cplusplus
            #   include <foo/hid.hpp>
            #endif

            #endif
        """), rules=["include.order", "lib.extern-c"])

    def test_declarations_that_only_c_builds(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if defined(FOO_OLD)
            #   error "Foo needs a newer compiler."
            #elif !defined(__cplusplus)
            void foo_hid_init(void);
            #else
            #   include <foo/hid.hpp>
            #endif

            #ifdef __cplusplus
            #   include <foo/other.hpp>
            #else
            void foo_hid_stop(void);
            #endif

            #endif
        """), rules=["lib.extern-c"])

    def test_missing_extern_c(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            void foo_hid_init(void);

            #endif
        """), [(4, 1, "lib.extern-c")])

    def test_cxx_forms(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            size_t foo_hid_read(void *restrict buffer, size_t size);
            _Noreturn void foo_hid_panic(void);

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(8, 27, "lib.cxx-forms"), (9, 1, "lib.cxx-forms")])

    def test_gnu_feature_outside_gnuc(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #define FOO_NORETURN __attribute__((__noreturn__))

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(8, 22, "lib.gnu")])

    def test_packed(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #if defined(__GNUC__)
            struct foo_hid_report {
                uint8_t id;
            } __attribute__((__packed__));
            #endif

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(11, 3, "lib.pack")])

    def test_packed_for_gcc_and_clang_alone(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            struct foo_hid_report {
                uint8_t id;
            } __attribute__((__packed__));

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), config={"project": {"name": "foo", "kind": "library", "any_compiler": False}})

    def test_assertions_under_conditions_for_their_standard(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #if (defined(__cplusplus) && __cplusplus >= 201103L) \\
             || (!defined(__cplusplus) && defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L)
            static_assert(sizeof(long long) == 8, "Foo needs a 64-bit long long.");
            #elif !defined(__cplusplus) && defined(__STDC_VERSION__) && __STDC_VERSION__ >= 201112L
            _Static_assert(sizeof(long long) == 8, "Foo needs a 64-bit long long.");
            #endif

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(10, 1, "lib.cxx-forms"), (12, 1, "lib.cxx-forms")], rules=["lib.cxx-forms"])

    def test_assertions_by_the_negative_array_trick(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            typedef char foo_hid_long_long_is_8_bytes[sizeof(long long) == 8 ? 1 : -1];

            #endif
        """), rules=["lib.cxx-forms"])

    def test_member_named_after_a_typedef(self):
        rules = ["lib.cxx-member-name"]
        self.check(code("""
            typedef void (*foo_handler)(int vector);
            typedef unsigned int foo_count;
            struct foo_entry {
                foo_handler foo_handler;
            };
            struct foo_after {
                foo_count total;
                int foo_count;
            };
            struct foo_before {
                int foo_count;
                foo_count total;
            };
            struct foo_nested {
                struct {
                    foo_count total;
                } inner;
                int foo_count;
            };
            struct foo_anonymous {
                union {
                    int foo_count;
                    long other;
                };
                foo_count total;
            };
        """), [(4, 17, "lib.cxx-member-name"), (8, 9, "lib.cxx-member-name"),
               (11, 9, "lib.cxx-member-name"), (18, 9, "lib.cxx-member-name"),
               (22, 13, "lib.cxx-member-name")], rules=rules)

    def test_member_names_cxx_accepts(self):
        self.clean(code("""
            typedef unsigned int foo_count;
            struct foo_hid_report {
                int x;
            };
            struct foo_unused {
                int foo_count;
            };
            struct foo_tagged {
                struct foo_hid_report foo_hid_report;
            };
            struct foo_parameter_before {
                void (*report)(foo_count count);
                int foo_count;
            };
            struct foo_inner_member {
                struct {
                    int foo_count;
                } inner;
                foo_count total;
            };
        """), rules=["lib.cxx-member-name"])

    def test_member_named_after_a_typedef_used_in_parameters_later(self):
        self.check(code("""
            typedef unsigned int foo_count;
            struct foo_parameter_after {
                int foo_count;
                void (*report)(foo_count count);
            };
        """), [(3, 9, "lib.cxx-member-name")], rules=["lib.cxx-member-name"])

    def test_keywords_of_cxx_alone(self):
        self.check(code("""
            struct foo_hid_device {
                int class;
                int final;
                int char8_t;
                int contract_assert;
            };
            typedef void (*foo_hid_copy)(struct foo_hid_device *self, int new);
            #define FOO_HID_SIZE(this) (sizeof(this))
            #define private 1
        """), [(2, 9, "lib.keyword"), (4, 9, "lib.keyword"), (5, 9, "lib.keyword"),
               (7, 63, "lib.keyword"), (8, 22, "lib.keyword"), (9, 9, "lib.keyword")],
            rules=["lib.keyword"])

    def test_keywords_of_both_languages(self):
        # A parameter named alignas once sent the parser back to the start of
        # its list, over and over, until memory ran out.
        self.check(code("""
            struct foo_hid_device {
                uint8_t bool;
                int true;
                int alignof;
                int alignas;
                int typeof;
                int *asm;
            #ifdef __cplusplus
                int thread_local_;
            #else
                int thread_local;
            #endif
            };
            void foo_hid_reset(struct foo_hid_device *device, int inline);
            void foo_hid_align(int alignas);
            #define FOO_HID_PICK(value, default) ((value) ? (value) : (default))
        """), [(2, 13, "lib.keyword"), (3, 9, "lib.keyword"), (4, 9, "lib.keyword"),
               (5, 9, "lib.keyword"), (6, 9, "lib.keyword"), (7, 10, "lib.keyword"),
               (11, 9, "lib.keyword"), (14, 55, "lib.keyword"), (15, 24, "lib.keyword"),
               (16, 29, "lib.keyword")],
            rules=["lib.keyword"])

    def test_keywords_of_c_alone(self):
        self.check(code("""
            struct foo_hid_device {
                int restrict;
                int typeof_unqual;
            };
        """), [(2, 9, "lib.keyword"), (3, 9, "lib.keyword")],
            rules=["lib.keyword", "lib.cxx-forms"])

    def test_keywords_kept_from_the_other_language(self):
        self.clean(code("""
            struct foo_hid_device {
            #ifdef __cplusplus
                int class_;
                int restrict;
            #else
                int class;
                int restrict_;
            #endif
                int default_;
                int bool_;
            };
            typedef void (*foo_hid_copy)(
                struct foo_hid_device *self,
            #ifdef __cplusplus
                int new_
            #else
                int new
            #endif
            );
        """), rules=["lib.keyword", "lib.cxx-forms"])

    def test_keywords_used_as_themselves(self):
        self.clean(code("""
            #define FOO_IN
            #define FOO_HID_FLAG bool
            struct foo_hid_device {
                bool enabled;
                const char16_t *name;
                void (*copy)(char *restrict, const char *restrict);
                int (*size)(bool, wchar_t, unsigned int);
                struct {
                    int x;
                } inner;
            };
            void foo_hid_set(FOO_IN bool, int);
            static inline unsigned int foo_hid_count(void)
            {
                return (unsigned int)sizeof(bool);
            }
        """), rules=["lib.keyword"])

    def test_keyword_names_read_as_names(self):
        # Only lib.keyword reports a member named after a keyword: the other
        # rules read it as the name it is.
        self.check(code("""
            struct foo_hid_device {
                int constexpr;
                int alignof;
                int typeof;
            };
        """), [(2, 9, "lib.keyword"), (3, 9, "lib.keyword"), (4, 9, "lib.keyword")],
            rules=["lib.keyword", "lib.gnu", "lib.cxx-forms", "std.*", "decl.*", "space.*",
                   "tool.parse"])

    def test_keyword_names_past_types(self):
        self.check(code("""
            struct foo_hid_device {
                int const bool;
                char *volatile alignas;
            };
            enum foo_hid_mode {
                FOO_HID_MODE_IDLE,
                typeof,
                default = 2,
            };
            #define FOO_HID_FIELDS uint8_t thread_local;
            #define FOO_HID_FIELD uint8_t constexpr
        """), [(2, 15, "lib.keyword"), (3, 20, "lib.keyword"), (7, 5, "lib.keyword"),
               (8, 5, "lib.keyword"), (10, 32, "lib.keyword"), (11, 31, "lib.keyword")],
            rules=["lib.keyword"])

    def test_keywords_outside_public_headers(self):
        self.clean("struct entry {\n    int class;\n};\n", path="src/entry.h", config={},
                   rules=["lib.keyword"])

    def test_gnu_features_under_conditions_only_gnu_meets(self):
        self.clean(code("""
            #if defined __GNUC__
            #   define FOO_PACKED __attribute__((__packed__))
            #endif
            #ifndef __GNUC__
            #   define FOO_NORETURN
            #else
            #   define FOO_NORETURN __attribute__((__noreturn__))
            #endif
            #if __GNUC__ >= 5
            #   define FOO_COLD __attribute__((__cold__))
            #endif
            #ifdef FOO_TRACE
            #   if defined(__clang__)
            #       define FOO_HOT __attribute__((__hot__))
            #   endif
            #endif
        """), rules=["lib.gnu"])

    def test_gnu_features_under_conditions_others_meet(self):
        self.check(code("""
            #if __GNUC__ < 4
            #   define FOO_PACKED __attribute__((__packed__))
            #endif
            #if defined(__GNUC__) || defined(FOO_ANY)
            #   define FOO_COLD __attribute__((__cold__))
            #endif
        """), [(2, 23, "lib.gnu"), (5, 21, "lib.gnu")], rules=["lib.gnu"])

    def test_c23_forms_in_a_c11_projects_header(self):
        # Projects that include it may build as C23, whatever the library's.
        self.clean(code("""
            #if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L
            constexpr int foo_size = 4;
            #endif
        """), rules=["std.revision"],
            config={"project": {"name": "foo", "kind": "library", "standards": ["c11"]}})

    def test_cxx_floor(self):
        self.clean(code("""
            #if defined(__cplusplus) && __cplusplus < 201103L
            #   error "Foo needs C++11 or later."
            #endif

            #ifdef __cplusplus
            alignas(8) extern char foo_buffer[8];
            #endif
        """), rules=["lib.cxx-forms"])
        self.check(code("""
            #ifdef __cplusplus
            alignas(8) extern char foo_buffer[8];
            #endif
        """), [(2, 1, "lib.cxx-forms")], rules=["lib.cxx-forms"])

    def test_cxx26_conditions(self):
        self.clean(code("""
            #if defined(__cplusplus) && __cplusplus > 202302L
            alignas(8) extern char foo_buffer[8];
            #endif
        """), rules=["lib.cxx-forms"])

    def test_member_names_outside_public_headers(self):
        self.clean(code("""
            typedef unsigned int count;
            struct entry {
                count count;
            };
        """), path="src/entry.h", config={}, rules=["lib.cxx-member-name"])

    def test_attribute_names(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #if defined(__GNUC__)
            #   define FOO_FORMAT __attribute__((format(printf, 1, 2)))
            #   define FOO_NODISCARD [[nodiscard]]
            #   define FOO_GNU_FORMAT [[gnu::__format__(__printf__, 1, 2)]]
            #else
            #   define FOO_FORMAT
            #   define FOO_NODISCARD
            #   define FOO_GNU_FORMAT
            #endif

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(9, 38, "lib.attribute-names"), (9, 45, "lib.attribute-names"),
               (10, 28, "lib.attribute-names"), (11, 29, "lib.attribute-names")])


class StandardHeaders(LintCase):
    # A library whose headers are the standard's own.
    rules = ["name.*", "guard.name", "lib.keyword", "decl.*"]
    config = {"project": {"name": "foo", "kind": "library", "standards": ["c11"],
                          "any_compiler": False}}

    def test_standard_names(self):
        self.clean(code("""
            #ifndef __FOO_STDINT_H
            #define __FOO_STDINT_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            typedef __INT8_TYPE__ int8_t;
            #define INT8_MAX __INT8_MAX__
            #define __FOO_JOIN(a, b) a##b

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), path="include/stdint.h")

    def test_own_names_take_the_reserved_form(self):
        self.check(code("""
            #ifndef FOO_STDINT_H
            #define FOO_STDINT_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #define FOO_JOIN(a, b) a##b
            typedef __INT8_TYPE__ foo_byte;

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(1, 9, "guard.name"), (8, 9, "name.prefix"), (9, 23, "name.prefix"),
               (9, 23, "decl.typedef-place")], path="include/stdint.h")

    def test_keywords_and_lowercase_macros_the_standard_names(self):
        self.clean(code("""
            #ifndef __FOO_ISO646_H
            #define __FOO_ISO646_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #ifndef __cplusplus
            #   define and &&
            #   define not_eq !=
            #endif

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), path="include/iso646.h")

    def test_macro_locals(self):
        self.check(code("""
            #ifndef __FOO_STDATOMIC_H
            #define __FOO_STDATOMIC_H 1

            #ifdef __cplusplus
            extern "C" {
            #endif

            #define atomic_load(obj) __extension__ ({ \\
                __typeof__(*(obj)) __foo_value = *(obj); \\
                __foo_value; \\
            })
            #define atomic_load_explicit(obj, order) __extension__ ({ \\
                __typeof__(*(obj)) atomic_load_explicit_value = *(obj); \\
                atomic_load_explicit_value; \\
            })

            #ifdef __cplusplus
            }
            #endif

            #endif
        """), [(13, 24, "name.macro-local")], path="include/stdatomic.h")


class StandardHeaderMacroLocals(LintCase):
    rules = ["macro.locals", "name.macro-local"]
    config = {"project": {"name": "foo", "kind": "library", "standards": ["c11"],
                          "any_compiler": False}}

    def test_locals_take_the_reserved_form(self):
        # A local after the macro could clash with a program's macro.
        self.clean(code("""
            #define atomic_exchange_explicit(obj, desired) __extension__ ({ \\
                __typeof__(obj) __foo_obj = (obj); \\
                __typeof__(desired) __foo_desired = (desired); \\
                __atomic_exchange_n(__foo_obj, __foo_desired, 5); \\
            })
        """), path="include/stdatomic.h")
        self.check(code("""
            #define atomic_exchange_explicit(obj, desired) __extension__ ({ \\
                __typeof__(obj) __foo_obj = (obj); \\
                __typeof__(desired) atomic_exchange_explicit_desired = (desired); \\
                __atomic_exchange_n(__foo_obj, atomic_exchange_explicit_desired, 5); \\
            })
        """), [(1, 9, "macro.locals"), (3, 25, "name.macro-local")], path="include/stdatomic.h")


class SourceLibraries(LintCase):
    rules = ["lib.*"]
    config = SRC_LIB

    def test_c_keywords_in_own_files(self):
        # Each project that uses the library builds these files under its own
        # standard, but never as C++.
        self.check(code("""
            #ifdef __cplusplus
            #   error "Foo is C."
            #endif

            struct foo_state {
                int bool;
                int class;
            };
            static int typeof;
        """), [(6, 9, "lib.keyword"), (9, 12, "lib.keyword")], path="src/state.c",
            rules=["lib.keyword"])

    def test_cxx_error(self):
        self.clean(code("""
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            int foo_x;
        """), path="src/hid.c")

    def test_cxx_error_with_its_own_message_in_a_chain(self):
        self.clean(code("""
            #if defined(__cplusplus)
            #   error "Please do not compile foo as C++ code! Compile it as C99 or newer."
            #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
            #   error "foo must be compiled as C99 or newer."
            #endif

            int foo_x;
        """), path="src/hid.c")

    def test_missing_cxx_error(self):
        self.check("int foo_x;\n", [(1, 1, "lib.cxx-error")], path="src/hid.c")

    def test_public_header_place_after_prefix(self):
        config = {"project": {"name": "picofoo", "kind": "source-library", "prefix": "foo",
                              "standards": ["c99"]}}
        header = code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            #ifdef __cplusplus
            extern "C" {
            #endif

            #ifdef __cplusplus
            }
            #endif

            #endif
        """)
        self.clean(header, path="include/foo/hid.h", config=config, rules=["lib.layout"])
        self.check(header, [(1, 1, "lib.layout")], path="include/picofoo/hid.h", config=config,
                   rules=["lib.layout"])

    def test_source_dir_is_src(self):
        # A source library's source directory is a src/ directory, its own
        # or a component's, and never the top of its tree.
        for source_dir in (".", "source", "lib"):
            with self.assertRaises(ConfigError):
                Config("/tmp", {"project": {"kind": "source-library"},
                                "library": {"source_dir": source_dir}})
        for source_dir in ("src", "kernel/src", "src/"):
            Config("/tmp", {"project": {"kind": "source-library"},
                            "library": {"source_dir": source_dir}})

    def test_internal_header_check(self):
        self.clean(code("""
            #ifndef FOO_CLASS_SERIAL_H
            #define FOO_CLASS_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "class/serial.h needs C99 or later."
            #endif

            #endif
        """), path="src/class/serial.h")

    def test_internal_header_without_check(self):
        self.check(code("""
            #ifndef FOO_SERIAL_H
            #define FOO_SERIAL_H 1

            #endif
        """), [(1, 1, "lib.c99-check")], path="src/serial.h")

    def test_internal_header_name(self):
        self.check(code("""
            #ifndef FOO_SERIAL_INTERNAL_H
            #define FOO_SERIAL_INTERNAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "serial_internal.h needs C99 or later."
            #endif

            #endif
        """), [(1, 1, "lib.layout")], path="src/serial_internal.h")

    def test_internal_header_named_internal(self):
        self.check(code("""
            #ifndef FOO_INTERNAL_H
            #define FOO_INTERNAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "internal.h needs C99 or later."
            #endif

            #endif
        """), [(1, 1, "lib.layout")], path="src/internal.h")

    def test_internal_header_name_starting_internal(self):
        self.check(code("""
            #ifndef FOO_INTERNAL_SERIAL_H
            #define FOO_INTERNAL_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "internal_serial.h needs C99 or later."
            #endif

            #endif
        """), [(1, 1, "lib.layout")], path="src/internal_serial.h")

    def test_internal_header_name_with_internal_inside_a_word(self):
        self.clean(code("""
            #ifndef FOO_INTERNATIONAL_H
            #define FOO_INTERNATIONAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "international.h needs C99 or later."
            #endif

            #endif
        """), path="src/international.h")

    def test_sentence_message(self):
        self.clean(code("""
            #ifndef FOO_CLASS_SERIAL_H
            #define FOO_CLASS_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            #endif
        """), path="src/class/serial.h")

    def test_wrong_message(self):
        self.check(code("""
            #ifndef FOO_SERIAL_H
            #define FOO_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "needs C99"
            #endif

            #endif
        """), [(5, 1, "lib.c99-check")], path="src/serial.h")


class StandardSwitches(LintCase):
    path = "include/foo/hid.h"
    config = LIB
    rules = ["lib.std-switch"]

    def test_switches_on_the_c_standard(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if defined(__STDC_VERSION__) && __STDC_VERSION__ >= 202311L
            #   define FOO_NODISCARD [[__nodiscard__]]
            #else
            #   define FOO_NODISCARD
            #endif

            #endif
        """), [(4, 1, "lib.std-switch")])

    def test_switches_on_the_cxx_standard(self):
        self.check(code("""
            #if defined(__cplusplus) && __cplusplus >= 201103L
            #   define FOO_NOEXCEPT noexcept
            #else
            #   define FOO_NOEXCEPT
            #endif
        """), [(1, 1, "lib.std-switch")])

    def test_the_language_alone(self):
        self.clean(code("""
            #ifdef __cplusplus
            extern "C" {
            #endif
        """))

    def test_the_minimum_checks(self):
        self.clean(GUIDE_HEADER)
        self.clean(code("""
            #if defined(__cplusplus) && __cplusplus < 201103L
            #   error "Foo needs C++11 or later."
            #endif
        """))
        self.clean(code("""
            #if defined(__cplusplus)
            #   error "This file is C, not C++."
            #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
            #   error "Foo needs C99 or later."
            #endif
        """), path="src/hid.c", config=SRC_LIB)

    def test_programs(self):
        self.clean("#if __STDC_VERSION__ >= 202311L\n#   define NODISCARD [[nodiscard]]\n#endif\n",
                   path="src/hid.h", config={})


class LaterMinimums(LintCase):
    rules = ["lib.c99-check"]
    path = "src/serial.h"

    def test_a_source_library_names_its_minimum(self):
        config = {"project": {"name": "foo", "kind": "source-library",
                              "standards": ["c11", "c17", "c23"]}}
        self.clean(code("""
            #ifndef FOO_SERIAL_H
            #define FOO_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L)
            #   error "Foo needs C11 or later."
            #endif

            #endif
        """), config=config)
        self.check(code("""
            #ifndef FOO_SERIAL_H
            #define FOO_SERIAL_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            #endif
        """), [(4, 1, "lib.c99-check"), (5, 1, "lib.c99-check")], config=config)

    def test_a_minimum_the_configuration_gives(self):
        # A header that tests the standard in another form needs no check of
        # the guide's, and its C11 forms stand, where the configuration gives
        # its minimum.
        text = code("""
            #ifndef FOO_SERIAL_H
            #define FOO_SERIAL_H 1

            #include "revision.h"

            #if FOO_REVISION < 201112L
            #   error "Foo needs C11 or later."
            #endif

            extern _Alignas(16) char foo_buffer[16];

            #endif
        """)
        config = {"project": {"name": "foo", "kind": "source-library",
                              "standards": ["c99", "c11", "c17", "c23"]}}
        rules = ["lib.c99-check", "std.revision"]
        self.check(text, [(1, 1, "lib.c99-check"), (10, 8, "std.revision")], rules=rules,
                   config=config)
        self.clean(text, rules=rules, config=dict(config, build={"file": [
            {"paths": ["src/serial.h"], "minimum": "c11"},
        ]}))

    def test_a_public_header_with_a_later_minimum(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L)
            #   error "Foo needs C11 or later."
            #endif

            #endif
        """), path="include/foo/hid.h", config=LIB)
