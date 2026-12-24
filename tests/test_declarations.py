from helpers import LintCase, code

C23 = {"project": {"standards": ["c23"]}}
GNU11 = {"project": {"standards": ["gnu11"]}}


class Naming(LintCase):
    rules = ["name.*"]

    def test_good_names(self):
        self.clean(code("""
            #define MAX_REPORTS 8
            #define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))

            struct serial_port {
                int baud_rate;
            };

            static int open_port(struct serial_port *port, int flags) {
                int result = flags;
                return result + port->baud_rate;
            }
        """))

    def test_bad_names(self):
        self.check(code("""
            #define maxReports 8
            struct SerialPort {
                int baudRate;
            };
            static int OpenPort(int Flags);
        """), [(1, 9, "name.case"), (2, 8, "name.case"), (3, 9, "name.case"),
               (5, 12, "name.case"), (5, 25, "name.case")])

    def test_macro_parameters(self):
        self.check("#define F(Value, x) ((Value) + (x))\n#define G(T, x) ((T)(x))\n"
                   "#define H(RET, x) ((RET)(x))\n",
                   [(1, 11, "name.macro-param"), (3, 11, "name.macro-param")])

    def test_macro_locals(self):
        self.clean(code("""
            #define MIN(a, b) ({ \\
                __auto_type MIN_a = (a); \\
                __auto_type MIN_b = (b); \\
                MIN_a < MIN_b ? MIN_a : MIN_b; \\
            })
        """), config=GNU11)

    def test_nested_macro_locals(self):
        self.clean(code("""
            #define SUM(array, count) ({ \\
                auto SUM_array = (array); \\
                auto SUM_count = (count); \\
                int SUM_total = 0; \\
                for (int SUM_i = 0; SUM_i < SUM_count; SUM_i++) { \\
                    int SUM_value = SUM_array[SUM_i]; \\
                    SUM_total += SUM_value; \\
                } \\
                SUM_total; \\
            })
        """), config=C23)

    def test_nested_macro_local_not_named_after_it(self):
        self.check(code("""
            #define SUM(array, count) ({ \\
                auto SUM_array = (array); \\
                auto SUM_count = (count); \\
                int SUM_total = 0; \\
                for (int i = 0; i < SUM_count; i++) { \\
                    SUM_total += SUM_array[i]; \\
                } \\
                SUM_total; \\
            })
        """), [(5, 14, "name.macro-local")], config=C23)

    def test_locals_of_a_function_a_macro_defines(self):
        # Its arguments may use them, as the function's own.
        self.clean(code("""
            #define BINARY(name, value) \\
                static int name(int a, int b) { \\
                    int x = a + 1; \\
                    \\
                    for (int i = 0; i < b; i++) { \\
                        x += i; \\
                    } \\
                    return value; \\
                }

            BINARY(add_one, x + b)
        """), config=C23)
        self.check(code("""
            #define BINARY(name, value) \\
                static int name(int a, int b) { \\
                    int Total = a + b; \\
                    \\
                    return value; \\
                }
        """), [(3, 13, "name.case")], config=C23)

    def test_macro_local_not_named_after_it(self):
        self.check(code("""
            #define MIN(a, b) ({ \\
                __auto_type x = (a); \\
                __auto_type MIN_b = (b); \\
                x < MIN_b ? x : MIN_b; \\
            })
        """), [(2, 17, "name.macro-local")], config=GNU11)

    def test_extension_macro_local_not_named_after_it(self):
        self.check(code("""
            #define MIN(a, b) __extension__ ({ \\
                __typeof__(a) x = (a); \\
                __typeof__(b) MIN_b = (b); \\
                x < MIN_b ? x : MIN_b; \\
            })
        """), [(2, 19, "name.macro-local")], config=GNU11)

    def test_file_name(self):
        self.check("static int x;\n", [(1, 1, "name.file")], path="src/SerialPort.c")

    def test_file_named_after_project(self):
        self.clean("int x;\n", path="src/freestanding-lgrt.c",
                   config={"project": {"name": "freestanding-lgrt"}})

    def test_library_prefix(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #define MAX_REPORTS 8
            #define FOO_HID_MAX_REPORTS 8

            struct report;
            struct foo_hid_device {
                int count;
            };
            void foo_hid_init(void);
            void hid_init(void);

            #endif
        """), [(4, 9, "name.prefix"), (12, 6, "name.prefix")], path="include/foo/hid.h",
            config={"project": {"name": "foo", "kind": "library"}})

    def test_source_library_linkage(self):
        self.check(code("""
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            int foo_count;
            int counter;
            static int hidden;
            extern int elsewhere;

            void foo_start(void) {
            }

            void helper(void) {
            }

            static void local(void) {
            }

            int __udivdi3(int a, int b) {
                return a / b;
            }

            #define HELPER __attribute__((__unused__)) static
            HELPER void helper_two(void) {
            }

            #define ASM_LABEL(name) __asm__ (#name)
            int atomic_load_1(int model) ASM_LABEL(__atomic_load_1);
            int atomic_load_1(int model) {
                return model;
            }
        """), [(6, 5, "name.prefix"), (13, 6, "name.prefix")], path="src/a.c",
            config={"project": {"name": "foo", "kind": "source-library"}})

    def test_file_prefix_header(self):
        self.check(code("""
            #ifndef HW__SERIAL_PORT_H
            #define HW__SERIAL_PORT_H

            #define BAUD 9600
            #define SERIAL_PORT_BAUD 9600

            struct other;
            struct serial_port_line {
                int number;
            };
            struct line {
                int number;
            };
            void serial_port_open(void);
            void open_port(void);
            static inline int serial_port_count(void) {
                return 1;
            }

            #endif
        """), [(4, 9, "name.file-prefix"), (11, 8, "name.file-prefix"),
               (15, 6, "name.file-prefix")], path="src/hw/serial_port.h",
            rules=["name.file-prefix"])

    def test_file_prefix_source(self):
        self.check(code("""
            int serial_port_count;
            int counter;
            static int hidden;

            void serial_port_open(void) {
            }

            void open_port(void) {
            }

            static void local(void) {
            }
        """), [(2, 5, "name.file-prefix"), (8, 6, "name.file-prefix")],
            path="src/serial_port.c", rules=["name.file-prefix"])

    def test_file_name_with_dots(self):
        # No identifier can hold a dot, so what comes before the first is the
        # name that prefixes the file's.
        self.check(code("""
            int disk_read(void) {
                return 0;
            }

            int read_disk(void) {
                return 0;
            }
        """), [(5, 5, "name.file-prefix")], path="src/disk.s2.c", rules=["name.file-prefix"])

    def test_macros_standing_in_for_standard_functions(self):
        self.check(code("""
            #define memcpy __builtin_memcpy
            #define strlen(s) __builtin_strlen(s)
            #define copy_bytes __builtin_memcpy
        """), [(3, 9, "name.case")], path="src/memory.h", rules=["name.case"])

    def test_file_prefix_entry_points(self):
        self.check(code("""
            int main(void) {
                return 0;
            }

            int efi_main(void) {
                return 0;
            }

            int start(void) {
                return 0;
            }
        """), [(9, 5, "name.file-prefix")], path="src/cli.c", rules=["name.file-prefix"],
            config={"project": {"entry_points": ["efi_main"]}})

    def test_file_prefix_not_in_libraries(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            void foo_hid_init(void);

            #endif
        """), path="include/foo/hid.h", rules=["name.file-prefix"],
            config={"project": {"name": "foo", "kind": "library"}})

    def test_shadowing(self):
        self.check(code("""
            static int count;

            static void f(int count) {
                int x = 1;
                {
                    int x = 2;
                }
                for (int i = 0; i < 2; i++) {
                    int i = 3;
                }
            }
        """), [(3, 19, "name.shadow"), (6, 13, "name.shadow"), (9, 13, "name.shadow")])

    def test_shadowing_functions_and_typedefs(self):
        self.check(code("""
            typedef unsigned int depth;

            static int helper(int value) {
                return value;
            }

            static void f(int helper) {
                int depth = 0;
                (void)depth;
            }

            static void later(void) {
            }
        """), [(7, 19, "name.shadow"), (8, 9, "name.shadow")])

    def test_names_declared_later_are_not_visible(self):
        self.clean(code("""
            static void f(void) {
                int later = 0;
                (void)later;
            }

            static void later(void) {
            }
        """))

    def test_shadowing_what_a_header_declares(self):
        found = self.findings(code("""
            #include <stdlib.h>

            void f(void) {
                int exit = 0;
                (void)exit;
            }
        """), semantic=True)
        self.assertIn((4, 9, "name.shadow"), [(line, col, rule) for _, line, col, rule in found])

    def test_no_shadowing_in_sibling_scopes(self):
        self.clean(code("""
            static void f(void) {
                {
                    int x = 1;
                }
                {
                    int x = 2;
                }
            }
        """))


class Typedefs(LintCase):
    rules = ["decl.typedef*"]

    def test_struct_typedef(self):
        self.check(code("""
            typedef struct point {
                int x;
            } point;
            typedef struct {
                int y;
            } other;
        """), [(3, 3, "decl.typedef"), (6, 3, "decl.typedef")])

    def test_function_pointer(self):
        self.clean("typedef void (*irq_handler)(struct irq_frame *frame);\n")

    def test_suffix(self):
        self.check("typedef void (*irq_handler_t)(int vector);\n",
                   [(1, 16, "decl.typedef-suffix")])

    def test_name_ending_in_type(self):
        self.clean("typedef int (*scsi_get_device_type)(void *device);\n")

    def test_plain_typedef_is_judgement(self):
        self.check("typedef uint32_t reg32;\n", [(1, 18, "decl.typedef-place")])


class Parameters(LintCase):
    rules = ["decl.empty-params", "decl.unused-param"]

    def test_empty_list_before_c23(self):
        self.check("int f();\nint g(void);\n", [(1, 6, "decl.empty-params")])

    def test_empty_list_in_c23(self):
        self.check("int f();\nint g(void);\n", [(2, 6, "decl.empty-params")], config=C23)

    def test_unused_before_c23(self):
        self.check(code("""
            int on_irq(struct irq_frame *frame, void *context) {
                return frame->vector;
            }
            int on_nmi(struct irq_frame *frame, void *context) {
                (void)context;
                return frame->vector;
            }
        """), [(1, 43, "decl.unused-param")])

    def test_cast_of_used_parameter(self):
        self.check(code("""
            int on_irq(int vector) {
                (void)vector;
                return vector;
            }
        """), [(2, 11, "decl.unused-param")])

    def test_unused_in_c23(self):
        self.check(code("""
            int on_irq(struct irq_frame *frame, void *context) {
                return frame->vector;
            }
            int on_nmi(struct irq_frame *frame, void *context) {
                (void)context;
                return frame->vector;
            }
        """), [(1, 43, "decl.unused-param")], config=C23)

    def test_unnamed_before_c23(self):
        self.check(code("""
            int on_irq(struct irq_frame *frame, void *) {
                return frame->vector;
            }
        """), [(1, 37, "decl.unused-param")])

    def test_unnamed_in_c23(self):
        self.check(code("""
            int on_irq(struct irq_frame *frame, void *) {
                return frame->vector;
            }
        """), [(1, 37, "decl.unused-param")], config=C23)

    def test_cast_in_c23(self):
        self.check(code("""
            int on_irq(int vector) {
                (void)vector;
                return vector;
            }
        """), [(2, 11, "decl.unused-param")], config=C23)

    def test_unnamed_in_prototype(self):
        text = "int on_irq(struct irq_frame *frame, void *);\n"
        self.check(text, [(1, 37, "decl.unused-param")])
        self.check(text, [(1, 37, "decl.unused-param")], config=C23)

    def test_named_prototype(self):
        self.clean(code("""
            int on_irq(struct irq_frame *frame, void *context);
            int version(void);
            int print(const char *format, ...);
        """))

    def test_function_pointer_parameters_left_alone(self):
        self.clean(code("""
            typedef void (*irq_handler)(struct irq_frame *);
            typedef int handler(int);
            void set_handler(unsigned vector, void (*handler)(struct irq_frame *));
            int (*table[4])(int);
            void (*signal(int sig, void (*func)(int)))(int);
        """))

    def test_unnamed_in_function_returning_a_pointer(self):
        self.check("void (*signal(int, void (*func)(int)))(int);\n",
                   [(1, 15, "decl.unused-param")])

    def test_member_access_is_no_use(self):
        self.check(code("""
            int f(int x, struct s *p) {
                return p->x;
            }
        """), [(1, 11, "decl.unused-param")])


class PrototypeMatch(LintCase):
    rules = ["decl.prototype-match"]
    LIBRARY = {"project": {"name": "foo", "kind": "library", "standards": ["c99"]}}
    DEFINITION = code("""
        int add(int a, int b) {
            return a + b;
        }
    """)

    def test_same_file(self):
        self.clean(code("""
            static int add(int a, int b);

            static int add(int a, int b) {
                return a + b;
            }
        """))

    def test_names_differ(self):
        self.check(code("""
            static int add(int x, int b);

            static int add(int a, int b) {
                return a + b;
            }
        """), [(1, 20, "decl.prototype-match")])

    def test_types_differ(self):
        self.check(code("""
            static int add(long a, int b);
            static int sub(const int a, int b);

            static int add(int a, int b) {
                return a + b;
            }

            static int sub(int a, int b) {
                return a - b;
            }
        """), [(1, 16, "decl.prototype-match"), (2, 16, "decl.prototype-match")])

    def test_counts_differ(self):
        self.check(code("""
            static int add(int a);
            static int sum(int a, ...);

            static int add(int a, int b) {
                return a + b;
            }

            static int sum(int a) {
                return a;
            }
        """), [(1, 12, "decl.prototype-match"), (2, 12, "decl.prototype-match")])

    def test_header(self):
        self.check(self.DEFINITION, [("src/add.h", 1, 13, "decl.prototype-match"),
                                     ("src/add.h", 1, 20, "decl.prototype-match")],
                   files={"src/add.h": "int add(int x, int y);\n"})
        self.clean(self.DEFINITION, files={"src/add.h": "int add(int a, int b);\n"})

    def test_prefix_in_public_header(self):
        # An allowance, which a public header takes or leaves name by name.
        self.clean(self.DEFINITION, config=self.LIBRARY,
                   files={"include/foo/add.h": "int add(int __a, int b);\n"})
        self.check(self.DEFINITION, [("include/foo/add.h", 1, 13, "decl.prototype-match")],
                   config=self.LIBRARY,
                   files={"include/foo/add.h": "int add(int __x, int b);\n"})

    def test_prefix_outside_public_header(self):
        self.check(self.DEFINITION, [("src/add.h", 1, 13, "decl.prototype-match")],
                   config=self.LIBRARY, files={"src/add.h": "int add(int __a, int b);\n"})

    def test_without_definition(self):
        self.clean("int external(int a, int b);\n")

    def test_old_style_declaration(self):
        self.clean("int add();\n\nint add(int a, int b) {\n    return a + b;\n}\n")


class VoidCasts(LintCase):
    rules = ["decl.void-cast"]

    def test_cast_of_used_local(self):
        self.check(code("""
            int f(int a) {
                int sum = a + 1;
                (void)sum;
                return sum;
            }
        """), [(3, 11, "decl.void-cast")])

    def test_cast_of_local_used_before(self):
        self.check(code("""
            int f(int a) {
                int sum;
                sum = a;
                (void)sum;
                return 0;
            }
        """), [(4, 11, "decl.void-cast")])

    def test_cast_of_unused_local(self):
        self.check(code("""
            int f(void) {
                int unused = 1;
                (void)unused;
                return 0;
            }
        """), [(3, 11, "decl.void-cast")])

    def test_member_access_is_no_use(self):
        self.check(code("""
            struct s { int x; };
            int f(struct s *p) {
                int x = 0;
                (void)x;
                return p->x;
            }
        """), [(4, 11, "decl.void-cast")])

    def test_parameters_are_unused_params(self):
        self.check(code("""
            int f(int vector) {
                (void)vector;
                return vector;
            }
        """), [])


class HeaderFunctions(LintCase):
    rules = ["decl.header-function"]
    path = "src/t.h"

    def test_static_inline(self):
        self.check(code("""
            static inline int a(void) {
                return 1;
            }
            inline int b(void) {
                return 1;
            }
            static int c(void) {
                return 1;
            }
        """), [(4, 12, "decl.header-function"), (7, 12, "decl.header-function")])


class SpecifierOrder(LintCase):
    rules = ["decl.specifier-order"]

    def test_good(self):
        self.clean(code("""
            static inline noreturn void halt(void);
            __attribute__((format(printf, 1, 2))) void log_printf(const char *format, ...);
            static const int x = 1;
            extern volatile uint32_t ticks;
        """))

    def test_bad(self):
        self.check(code("""
            inline static void a(void);
            const static int b = 1;
            int static c;
            static noreturn inline void d(void);
            static __attribute__((noinline)) void e(void);
            void f(const char *format, ...) __attribute__((format(printf, 1, 2)));
        """), [(1, 8, "decl.specifier-order"), (2, 7, "decl.specifier-order"),
               (3, 5, "decl.specifier-order"), (4, 8, "decl.specifier-order"),
               (5, 8, "decl.specifier-order"), (6, 33, "decl.specifier-order")])


class TypeAttributes(LintCase):
    rules = ["decl.type-attribute"]

    def test_before_c23(self):
        self.check(code("""
            struct __attribute__((packed)) a {
                uint16_t limit;
            };
            struct b {
                uint16_t limit;
            } __attribute__((packed));
        """), [(1, 8, "decl.type-attribute")])

    def test_c23(self):
        self.check(code("""
            struct [[gnu::packed]] a {
                uint16_t limit;
            };
            struct b {
                uint16_t limit;
            } [[gnu::packed]];
        """), [(6, 3, "decl.type-attribute")], config=C23)


class TypeOnce(LintCase):
    rules = ["decl.type-once"]

    def test_header_and_source(self):
        self.check("struct state {\n    int x;\n};\n", [
            (1, 8, "decl.type-once"), ("src/a.h", 1, 8, "decl.type-once")
        ], path="src/a.c", files={"src/a.h": "struct state {\n    int x;\n};\n"})

    def test_two_sources(self):
        self.clean("struct state {\n    int x;\n};\n", path="src/a.c",
                   files={"src/b.c": "struct state {\n    long y;\n};\n"})

    def test_types_that_the_standard_gives_several_headers(self):
        # <stdbit.h> makes size_t available, as <stddef.h> declares it, but a
        # header of the library's own does not define it again.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c23"]}}
        self.clean("typedef __SIZE_TYPE__ size_t;\n", path="include/stdbit.h",
                   files={"include/stddef.h": "typedef __SIZE_TYPE__ size_t;\n"}, config=config)
        self.check("typedef __SIZE_TYPE__ size_t;\n", [(1, 23, "decl.type-once")],
                   path="include/foo.h",
                   files={"include/stddef.h": "typedef __SIZE_TYPE__ size_t;\n"}, config=config)


class UnusedLocals(LintCase):
    rules = ["decl.unused-local", "decl.void-cast"]

    def test_unused_locals(self):
        self.check(code("""
            unsigned int read_status(void);

            void poll(void) {
                unsigned int status = read_status();
                unsigned int used = read_status();
                unsigned int cast = read_status();
                (void)cast;
                (void)read_status();
                if (used != 0) {
                    poll();
                }
            }
        """), [(4, 18, "decl.unused-local"), (7, 11, "decl.void-cast")])

    def test_uses_in_any_branch_and_in_macros(self):
        self.clean(code("""
            void f(int x);

            void g(void) {
                int a = 1;
                int b = 2;
            #if defined(FOO)
                f(a);
            #endif
            #define USE_B() f(b)
                USE_B();
            #undef USE_B
            }
        """))

    def test_declarations_that_are_not_variables(self):
        self.clean(code("""
            void g(void) {
                extern int counter;
                void helper(void);
                typedef char int_has_16_bits[sizeof(int) >= 2 ? 1 : -1];
            }
        """))


class AttributePlacement(LintCase):
    rules = ["decl.specifier-order"]

    def test_variable_attributes_lead(self):
        self.check(code("""
            __attribute__((used)) static volatile unsigned long first;
            static __attribute__((used)) volatile unsigned long second;
            static volatile unsigned long third __attribute__((used));
        """), [(2, 8, "decl.specifier-order"), (3, 37, "decl.specifier-order")])

    def test_c23_variable_attributes_lead(self):
        self.check(code("""
            [[gnu::used]] static volatile unsigned long first;
            static volatile unsigned long third [[gnu::used]];
        """), [(2, 37, "decl.specifier-order")], config={"project": {"standards": ["c23"]}})

    def test_alignas_after_the_storage_class(self):
        self.check(code("""
            static alignas(16) unsigned char first[64];
            alignas(16) static unsigned char second[64];
            static unsigned char alignas(16) third[64];
        """), [(2, 13, "decl.specifier-order"), (3, 22, "decl.specifier-order")],
                   config={"project": {"standards": ["c23"]}})


class TypeAttributeAfterBrace(LintCase):
    rules = ["decl.specifier-order"]

    def test_type_attribute_after_the_brace(self):
        self.clean(code("""
            struct gdtr {
                unsigned short limit;
                unsigned long base;
            } __attribute__((packed));
        """))


class UnusedLocalMembers(LintCase):
    rules = ["decl.unused-local"]

    def test_members_of_a_local_union(self):
        self.clean(code("""
            float f(unsigned int bits) {
                union {
                    unsigned int bits;
                    float value;
                } z;
                z.bits = bits;
                return z.value;
            }
        """))


class ArrayParameters(LintCase):
    rules = ["decl.array-parameter"]

    def test_the_three_forms(self):
        self.clean(code("""
            #include <stddef.h>
            #include <stdint.h>

            void hash(const uint8_t *data, size_t length);
            void sum(const uint8_t data[], size_t length);
            void read_name(uint16_t name[static 16]);
            void read_name_const(uint16_t name[static const 16]);
        """))

    def test_a_bare_size(self):
        self.check(code("""
            #include <stdint.h>

            void read_name(uint16_t name[16]);
            void read_unnamed(uint16_t [16]);
            void read_const(uint16_t name[const 16]);
            void define(uint16_t name[16]) {
                name[0] = 0;
            }
        """), [(3, 29, "decl.array-parameter"), (4, 28, "decl.array-parameter"),
               (5, 30, "decl.array-parameter"), (6, 26, "decl.array-parameter")])

    def test_inner_sizes_stay(self):
        self.clean(code("""
            void fill(int matrix[][4]);
            void fill_static(int matrix[static 2][4]);
            void walk(int (*rows)[4]);
            void call(void (*handler)(int code));
        """))

    def test_static_before_c99(self):
        self.check(code("""
            void read_name(unsigned short name[static 16]);
        """), [(1, 35, "decl.array-parameter")],
            config={"project": {"standards": ["c89"]}})


class ArraySizes(LintCase):
    rules = ["decl.array-size"]

    def test_size_that_the_initialiser_gives(self):
        self.check(code("""
            #include <stdint.h>

            static const uint8_t primes[4] = { 2, 3, 5, 7 };
            static const char name[4] = "abc";
            void f(void) {
                int sizes[3] = { 1, 2, 3 };

                (void)sizes;
            }
        """), [(3, 28, "decl.array-size"), (4, 23, "decl.array-size"),
               (6, 14, "decl.array-size")])

    def test_counted_by_the_compiler(self):
        self.clean(code("""
            #include <stdint.h>

            static const uint8_t primes[] = { 2, 3, 5, 7 };
            static const char name[] = "abc";
            static const uint8_t table[][2] = { { 1, 2 }, { 3, 4 } };
        """))

    def test_size_with_a_source_of_its_own(self):
        self.clean(code("""
            #include <stdint.h>

            #define FOO_COUNT 4

            extern const uint8_t foo_values[FOO_COUNT];
            const uint8_t foo_values[FOO_COUNT] = { 2, 3, 5, 7 };
            static uint8_t buffer[64] = { 0 };
            static char path[16] = "/";
            static const uint8_t picked[8] = { [0] = 1, [7] = 2 };
            static const char tab[4] = "a\\tb";
        """))


class UnsizedArrayParameters(LintCase):
    rules = ["decl.array-unsized"]

    def test_unsized(self):
        self.check(code("""
            void sum(const unsigned char data[], unsigned long length);
            void fill(int matrix[][4]);
        """), [(1, 34, "decl.array-unsized"), (2, 21, "decl.array-unsized")])

    def test_pointer_or_static(self):
        self.clean(code("""
            void sum(const unsigned char *data, unsigned long length);
            void read_name(unsigned short name[static 16]);
            void walk(int (*rows)[4]);
        """))
