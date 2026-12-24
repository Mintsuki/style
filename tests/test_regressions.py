"""Countertests for code that real projects hold, which the linter once got
wrong."""

from helpers import LintCase, code

GNU11 = {"project": {"standards": ["gnu11"]}}


class Regressions(LintCase):
    rules = None
    config = GNU11

    def clean_of(self, text, rules, **kw):
        self.check(text, [], rules=rules, **kw)

    def test_call_after_a_leading_dereference(self):
        # The '*' that starts the statement is a dereference, not an operator
        # hanging from the line before, so the call opens on the statement's
        # first line.
        self.clean_of(code("""
            void f(unsigned long *value, const unsigned long *entries, unsigned long first_index) {
                *value = load_entry(
                    entries, first_index + first_index + first_index + first_index + first_index, 0x12345678
                );
            }
        """), ["wrap.*"])

    def test_stacked_case_labels_indent(self):
        self.clean_of(code("""
            void f(int op) {
                switch (op) {
                    case 0x80:
                    case 0x81: {
                        break;
                    }
                }
            }
        """), ["layout.indent", "flow.*"])

    def test_defined_as_a_name(self):
        self.clean_of(code("""
            void f(void) {
                unsigned int defined = 1;
                g(defined);
            }
        """), ["space.*"])

    def test_initialiser_macro(self):
        self.clean_of(code("""
            #define PROTOCOL_GUID \\
                { \\
                    0x12345678, 0x1234, 0x5678, \\
                    { 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07, 0x08 } \\
                }
        """), ["macro.parens"])

    def test_type_macro_that_passes_its_argument_through(self):
        # One definition gives a type, and the other passes its argument
        # through, so the macro stands for a type in a declaration.
        self.clean_of(code("""
            #include <stdint.h>
            #ifdef NO_POINTERS
            #   define PTR(T) uint64_t
            #else
            #define PTR(T) T
            #endif
            struct file {
                uint64_t size;
                PTR(void *) address;
                PTR(struct file *) next;
            };
        """), ["tool.parse"])

    def test_macro_named_function(self):
        self.clean_of(code("""
            #define SHIFT_NAME(x) x
            #define SHIFT_ATTRIBUTE
            SHIFT_ATTRIBUTE int64_t SHIFT_NAME(__ashldi3)(int64_t a, int b) {
                return a << b;
            }
        """), ["name.*", "decl.unused-param", "tool.parse"])

    def test_operator_parameter(self):
        self.clean_of(code("""
            #define APPLY(x, op, amount) do { \\
                (x) op (amount); \\
            } while (0)
        """), ["space.*"])

    def test_juxtaposed_declaration_macros(self):
        self.clean_of(code("""
            #define FX_AFTER_QQ(m) FX_BOTH_WAYS(m, hq) FX_AFTER_HQ(m)
            #define CX_ALL(fmt) \\
                CX_BITS(fmt) \\
                CX_VALUES(fmt)
        """), ["macro.statement", "wrap.*"])

    def test_template_pieces_in_macro_arguments(self):
        self.clean_of(code("""
            CSKY_CASE(
                "___gnu_csky_case_uqi",
                "mov a1, a0\\n\\t",
                "ld.b a1, (a1, 0)\\n\\t"
            )
        """), ["wrap.*"])

    def test_one_instruction_from_pieces(self):
        self.clean_of(code("""
            #define FLASH_HIGH(high, symbol) __asm__ ("ldi %0, hh8(" symbol ")" : "=d"(high))
        """), ["asm.one-line", "asm.layout", "asm.template"])

    def test_asm_macro_labels_and_global_labels(self):
        self.clean_of(code("""
            .macro stub vector
            exc_stub_\\vector:
                pushq $\\vector
            .Lstub\\@:
            .endm
            .section .text
            .globl halt_restart_end
            .type halt, %function
            halt:
                hlt
            halt_restart_end:
                retq
            .size halt, . - halt
        """), ["asmfile.*"], path="src/a.S")

    def test_switch_that_returns_in_every_case(self):
        self.clean_of(code("""
            int f(int a, int b) {
                switch (a) {
                    case 1: {
                        switch (b) {
                            case 0: {
                                return 1;
                            }
                            default: {
                                return 2;
                            }
                        }
                    }
                    default: {
                        return 0;
                    }
                }
            }
        """), ["flow.*"])

    def test_switch_whose_cases_break_falls_through(self):
        self.check(code("""
            int f(int a, int b) {
                switch (a) {
                    case 1: {
                        switch (b) {
                            default: {
                                break;
                            }
                        }
                    }
                    default: {
                        return 0;
                    }
                }
            }
        """), [(9, 9, "flow.fallthrough")], rules=["flow.*"])

    def test_compiler_options_in_comments(self):
        self.clean_of("// With -funsafe-math-optimizations, the product loses its steps.\nint x;\n",
                      ["prose.*"])

    def test_type_parameters_take_no_locals(self):
        self.clean_of(code("""
            #define CONVERT(T, S, r) do { \\
                __auto_type CONVERT_r = (r); \\
                g((T)(S)(CONVERT_r)); \\
            } while (0)
        """), ["macro.locals"])

    def test_list_style_comment(self):
        self.clean_of(code("""
            // Memory that the devices given need handled specially, of one of three kinds:
            // - with exclusion, memory they reach untranslated and unchecked by the IOMMU
            //   (AMD IVMD exclusion ranges), readable and writable being set as well;
            // - otherwise, memory that must never be mapped for them (AMD IVMDs).
            int x;
        """), ["comment.*"])

    def test_title_comments(self):
        self.clean_of(code("""
            void f(void) {
                // Union Functional Descriptor (CDC 1.2, 5.2.3.2, Table 16)
                g();
                // AddressingReset
                h();
            }
        """), ["comment.*"])

    def test_title_of_definitions_over_two_lines(self):
        self.clean_of(code("""
            // SET_FEATURE(FUNCTION_SUSPEND) options, wIndex bits 15:8 (USB 3.2 revision
            // 1.1, Table 9-9)
            #define FUNCTION_SUSPEND_LOW_POWER 0x01
            #define FUNCTION_SUSPEND_REMOTE_WAKE 0x02
        """), ["comment.*"])

    def test_encoding_above_a_table(self):
        self.clean_of(code("""
            void f(void) {
                // IRQNoFlags () { 12 }
                static const uint8_t mouse_crs[] = { 0x22, 0x00, 0x10 };
            }
        """), ["comment.*"])

    def test_runtime_history_words(self):
        self.clean_of(code("""
            // Recomputes the table's checksum after its fields were changed.
            // Hands the registers to hook before anything else, or no longer for NULL.
            // The entries that read differently now, and what they lead to.
            int x;
        """), ["comment.history"])

    def test_interface_layout_fields(self):
        self.clean_of(code("""
            struct framebuffer {
                uint64_t base;
                uint64_t size;
                uint8_t red_size;
                bool present;
            };
        """), ["type.size-t"])

    def test_hardware_numbers(self):
        self.clean_of("static void crtc_write(uint8_t index, uint8_t value);\n", ["type.size-t"])

    def test_include_guard_counts_as_no_level(self):
        self.clean_of(code("""
            #ifndef A_H
            #define A_H

            #if defined(__GNUC__)
            #   define A_NORETURN __attribute__((__noreturn__))
            #else
            #   define A_NORETURN
            #endif

            #endif
        """), ["pp.indent"], path="src/a.h")

    def test_wrapped_attribute_and_asm_label(self):
        self.clean_of(code("""
            FE_ABI void atomic_feraiseexcept(int excepts) __asm__ (
                XSTR(__USER_LABEL_PREFIX__) "__atomic_feraiseexcept"
            );
        """), ["wrap.*"], config={"project": {"standards": ["gnu11"]}, "limits": {"code": 80}})

    def test_function_pointer_parameter_wrapping(self):
        self.clean_of(code("""
            static bool run_step(
                struct device *dev,
                int step,
                int (*op)(
                    struct controller *,
                    struct device *,
                    struct async *
                ),
                const char *what
            ) {
                return op != NULL && dev != NULL && step != 0 && what != NULL;
            }
        """), ["wrap.*"], config={"project": {"standards": ["gnu11"]}, "limits": {"code": 76}})

    def test_efi_member_function_pointers(self):
        self.clean_of(code("""
            #define EFI_API __attribute__((ms_abi))
            struct disk_info {
                EFI_STATUS(EFI_API *inquiry)(struct disk_info *self, void *data);
            };
        """), ["tool.parse"])
