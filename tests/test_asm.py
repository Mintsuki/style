from helpers import LintCase, code

GNU11 = {"project": {"standards": ["gnu11"]}}


def fn(text):
    lines = code(text).splitlines()
    return "void f(void) {\n" + "".join("    " + ln + "\n" if ln else "\n" for ln in lines) + "}\n"


# The layout of asm statements, leaving their qualities to InlineAsmQualities.
LAYOUT_RULES = ["asm.one-line", "asm.layout", "asm.template", "asm.constraint",
                "asm.section-wrap", "asm.x86-suffix"]


class InlineAsm(LintCase):
    rules = LAYOUT_RULES
    config = GNU11

    def test_guide_examples(self):
        self.clean(fn("""
            asm volatile ("cli" ::: "memory");
            asm volatile ("outb %0, %1" :: "a"(value), "Nd"(port) : "memory");
            asm volatile (
                "vmreadq %2, %0\\n\\t"
                "setab %1"
                : "=r"(value), "=qm"(ok)
                : "r"(field)
                : "cc"
            );
            asm volatile (
                "lgdtq %0\\n\\t"
                "ltrw %1"
                :
                : "m"(*gdtr), "r"(selector)
                : "memory"
            );
            asm volatile (
                "cpuid"
                : "=a"(leaf_registers->eax), "=b"(leaf_registers->ebx), "=c"(leaf_registers->ecx),
                  "=d"(leaf_registers->edx)
                : "a"(leaf), "c"(subleaf)
            );
            asm volatile (
                "cli\\n\\t"
                "hlt"
            );
        """))

    def test_operands_unevenly_spread(self):
        self.check(fn("""
            asm volatile (
                "cpuid"
                : "=a"(leaf_registers->eax),
                  "=b"(leaf_registers->ebx), "=c"(leaf_registers->ecx)
                : "a"(leaf), "c"(subleaf)
            );
        """), [(5, 11, "asm.section-wrap")])

    def test_fewer_operands_than_fit(self):
        self.check(fn("""
            asm volatile (
                "cpuid"
                : "=a"(leaf_registers->eax),
                  "=b"(leaf_registers->ebx)
                : "a"(leaf), "c"(subleaf)
            );
        """), [(5, 11, "asm.section-wrap")])

    def test_two_instructions_in_one_literal(self):
        self.check(fn("""
            asm volatile ("cli\\n\\thlt");
        """), [(2, 19, "asm.template"), (2, 19, "asm.layout")])

    def test_two_literals_on_one_line(self):
        self.check(fn("""
            asm volatile ("cli\\n\\t" "hlt");
        """), [(2, 19, "asm.layout")])

    def test_single_instruction_that_fits(self):
        self.check(fn("""
            asm volatile (
                "cli"
                :
                :
                : "memory"
            );
        """), [(2, 5, "asm.one-line")])

    def test_spaced_colons(self):
        self.check(fn("""
            asm volatile ("cli" : : : "memory");
        """), [(2, 27, "asm.one-line"), (2, 29, "asm.one-line")])

    def test_constraint_space(self):
        self.check(fn("""
            asm volatile ("outb %0, %1" :: "a" (value), "Nd"(port));
        """), [(2, 40, "asm.constraint")])

    def test_semicolon_separator(self):
        self.check(fn("""
            asm volatile (
                "cli;"
                "hlt"
            );
        """), [(3, 9, "asm.template")])

    def test_last_ends_with_separator(self):
        self.check(fn("""
            asm volatile (
                "cli\\n\\t"
                "hlt\\n\\t"
            );
        """), [(4, 9, "asm.template")])

    def test_sections_on_one_line(self):
        self.check(fn("""
            asm volatile (
                "lgdtq %0\\n\\t"
                "ltrw %1"
                : : "m"(*gdtr), "r"(selector)
            );
        """), [(5, 11, "asm.layout")])

    def test_hexagon_packet(self):
        self.clean(fn("""
            asm volatile ("{ r0 = add(r1, r2); jumpr r31 }");
        """))

    def test_macro_template(self):
        self.check(code("""
            #define SAVE_REGISTERS "push %rax\\n\\t" "push %rbx\\n\\t"
        """), [(1, 40, "asm.template")])


ASM_FILE = code("""
    .section .text
    .globl wait_input_empty
    .type wait_input_empty, %function
    .balign 16
    wait_input_empty:
    .Lpoll:
        // Bit 1 of the status port stays set while the input buffer is full.
        inb $0x64, %al
        testb $0x02, %al
        jnz .Lpoll
        retq
    .size wait_input_empty, . - wait_input_empty
""")


class AsmFiles(LintCase):
    rules = ["asmfile.*", "comment.*", "layout.*"]
    path = "src/t.S"

    def test_guide_example(self):
        self.clean(ASM_FILE)

    def test_extension(self):
        self.check(ASM_FILE, [(1, 1, "asmfile.extension")], path="src/t.s",
                   rules=["asmfile.extension"])

    def test_other_extensions(self):
        # Files of other extensions are assembly where the configuration says
        # so, and are no code of the linter's otherwise.
        text = code("""
            .globl wait
                hlt
        """)
        rules = ["asmfile.extension", "asmfile.type-size"]
        found = [(1, 1, "asmfile.extension")]
        self.clean(text, path="src/t.asm_x86_64", rules=rules)
        self.check(text, found, path="src/t.asm_x86_64", rules=rules,
                   config={"files": {"assembly": ["src/*.asm_x86_64"]}})
        self.clean("# A comment\n", path="src/t.asm_x86_64", rules=["asmfile.comments"])
        self.check("# A comment\n", [(1, 1, "asmfile.comments")], path="src/t.asm_x86_64",
                   rules=["asmfile.comments"],
                   config={"files": {"assembly": ["src/*.asm_x86_64"]}})

    def test_columns(self):
        self.check(code("""
            .text
              .global f
            .type f, %function
            f:
              movq %rax, %rbx
            movq  %rax, %rbx
            .size f, . - f
        """), [(2, 3, "asmfile.columns"), (5, 3, "asmfile.columns"), (6, 1, "asmfile.columns"),
               (6, 5, "asmfile.columns")],
            rules=["asmfile.columns"])

    def test_continuation(self):
        self.check(code("""
            .data
            .short FLAG_EXECUTABLE | FLAG_STRIPPED | FLAG_32BIT \\
                 | FLAG_DEBUG_STRIPPED | 0XFF
              .short 0
        """), [(3, 30, "asmfile.case"), (4, 3, "asmfile.columns")],
            rules=["asmfile.columns", "asmfile.case"])

    def test_case(self):
        self.check(code("""
            .TEXT
            .type f, %function
            f:
                MOVQ %RAX, %rbx
                movq $0xFF, %rax
            .size f, . - f
        """), [(1, 1, "asmfile.case"), (4, 5, "asmfile.case"), (4, 10, "asmfile.case"),
               (5, 11, "asmfile.case")], rules=["asmfile.case"])

    def test_hash_comments(self):
        self.check(code("""
            .text
            # A comment.
            .type f, %function
            f:
                movq %rax, %rbx # trailing
            .size f, . - f
        """), [(2, 1, "asmfile.comments"), (5, 21, "asmfile.comments")],
            rules=["asmfile.comments"])

    def test_type_and_size(self):
        self.check(code("""
            .text
            .type f, @function
            f:
                retq
            .size f, .-f
            g:
                retq
        """), [(2, 1, "asmfile.type-size"), (5, 1, "asmfile.type-size"),
               (6, 1, "asmfile.type-size")], rules=["asmfile.type-size"])

    def test_data_labels(self):
        self.check(code("""
            .section .header, "ax"
            .globl header_size
            .hidden header_size
            header_size:
            .long 4096
            .data
            .globl table
            table:
            .long 1, 2
            local_table:
            .long 3
            .globl typed
            .type typed, %object
            typed:
            .quad 0
            .size typed, . - typed
            .globl unsized
            .type unsized, @object
            unsized:
            .quad 0
        """), [(4, 1, "asmfile.type-size"), (8, 1, "asmfile.type-size"),
               (18, 1, "asmfile.type-size"), (19, 1, "asmfile.type-size")],
            rules=["asmfile.type-size"])

    def test_data_labels_named_together(self):
        self.check(code("""
            .globl first, second
            .section .first, "aw"
            first:
            .section .second, "aw"
            second:
        """), [(3, 1, "asmfile.type-size"), (5, 1, "asmfile.type-size")],
            rules=["asmfile.type-size"])

    def test_comment_indentation(self):
        self.check(code("""
            // Above a directive.
            .text
            .globl f
            .type f, %function
            f:
                // Above an instruction.
                pushq %rbx
            // Above a label.
            .Lloop:
                // Misplaced, above an instruction.
                decq %rcx
                jnz .Lloop
                // Misplaced, above a directive.
            .size f, . - f
        """.replace("    // Misplaced, above an instruction.", "// Misplaced, above an instruction.")),
            [(10, 1, "asmfile.columns"), (13, 5, "asmfile.columns")],
            rules=["asmfile.columns"])

    def test_continuation_layout(self):
        self.check(code("""
            .data
            .short FLAG_EXECUTABLE | FLAG_STRIPPED | FLAG_32BIT \\
                 | FLAG_DEBUG_STRIPPED
            .short FLAG_EXECUTABLE | FLAG_STRIPPED | \\
                FLAG_DEBUG_STRIPPED
            .short FLAG_EXECUTABLE | FLAG_STRIPPED | FLAG_32BIT \\
                | FLAG_DEBUG_STRIPPED
            .long (FLAG_EXECUTABLE | FLAG_STRIPPED \\
                 | FLAG_DEBUG_STRIPPED)
        """), [(4, 40, "asmfile.wrap"), (7, 5, "asmfile.wrap")], rules=["asmfile.wrap"])

    def test_align(self):
        self.check(".text\n.align 16\n", [(2, 1, "asmfile.align")], rules=["asmfile.align"])

    def test_gnu_as_macros(self):
        self.check(code("""
            // A function in a section of its own.
            .macro FUNCTION name
            .section .text.\\name, "ax", %progbits
            .globl \\name
            .type \\name, %function
            \\name:
            .endm

            .macro SAVE_PAIR first, second
                pushq \\first
                pushq \\second
            .endm

            // Above the use of a macro of directives.
            FUNCTION f
                // Above the use of a macro of instructions.
                SAVE_PAIR %rbx, %rbp
                FUNCTION g
            SAVE_PAIR %rbx, %rbp
                retq
            .size f, . - f
        """), [(18, 5, "asmfile.columns"), (19, 1, "asmfile.columns")],
            rules=["asmfile.columns", "asmfile.case"])

    def test_gnu_as_macros_of_conditions(self):
        # What a macro expands to starts past the conditions of its body, and
        # its labels may end a parameter with \\().
        self.check(code("""
            .macro ALIGNED n, label
            .if \\n > 1
                testb $(\\n - 1), %dil
                jnz \\label
            .endif
            .endm

            .macro LOAD n
            .Lload_\\n\\()_retry:
                ALIGNED \\n, .Lload_\\n\\()_retry
            ALIGNED \\n, .Lload_\\n\\()_retry
            .endm
        """), [(11, 1, "asmfile.columns")],
            rules=["asmfile.columns", "asmfile.case"])

    def test_gnu_as_macros_of_unwind_information(self):
        # Unwind information describes the code around it, which the use of a
        # macro goes by.
        self.check(code("""
            .macro LEAVE
            .cfi_remember_state
                popq %rbx
            .cfi_restore %rbx
                retq
            .cfi_restore_state
            .endm

                LEAVE
            LEAVE
        """), [(10, 1, "asmfile.columns")],
            rules=["asmfile.columns", "asmfile.case"])

    def test_wrapped_condition(self):
        # A condition over several lines is checked as in C.
        self.check(code("""
            #if defined(_WIN64) || defined(__CYGWIN__) || defined(__UEFI__) \\
             || defined(FORCE_MS_ABI)
            #   define MS_ABI 1
            #endif
            #if defined(_WIN64) || defined(__CYGWIN__) || defined(__UEFI__) \\
                || defined(FORCE_MS_ABI)
            #   define MS_ABI 1
            #endif
        """), [(6, 5, "pp.condition-wrap")], rules=["pp.condition-wrap"])

    def test_local_labels(self):
        self.check(code("""
            .text
            .type f, %function
            f:
            1:
                jmp 1b
            inner:
                retq
            .size f, . - f
        """), [(4, 1, "asmfile.local-labels"), (6, 1, "asmfile.local-labels")],
            rules=["asmfile.local-labels"])


class GasMacroNames(LintCase):
    rules = ["name.case", "name.macro-param"]
    path = "src/t.S"

    def test_names(self):
        self.check(code("""
            .macro FUNCTION name, Kind, T=1, align:req
            .endm
            .macro save_pair first, second
            .endm
        """), [(1, 23, "name.macro-param"), (3, 8, "name.case")])


class InlineAsmQualities(LintCase):
    rules = ["asm.volatile", "asm.memory", "asm.labels"]
    config = GNU11

    def test_volatile_and_memory(self):
        self.check(fn("""
            asm volatile ("cli" ::: "memory");
            asm ("cli" ::: "memory");
            asm volatile ("pause");
        """), [(3, 5, "asm.volatile"), (4, 5, "asm.memory")])

    def test_file_scope(self):
        self.clean(code("""
            asm (
                ".globl entry\\n\\t"
                "entry:\\n\\t"
                ".Lagain:\\n\\t"
                "jmp .Lagain"
            );
        """))

    def test_labels_in_functions(self):
        self.check(fn("""
            asm volatile (
                "1:\\n\\t"
                "pause\\n\\t"
                "jne 1b"
                :
                :
                : "memory"
            );
            asm volatile (
                ".Lspin%=:\\n\\t"
                "pause\\n\\t"
                "jne .Lspin%="
                :
                :
                : "memory"
            );
        """), [(11, 9, "asm.labels")])

    def test_labels_at_file_scope(self):
        self.check(code("""
            asm (
                ".globl entry\\n\\t"
                "entry:\\n\\t"
                "1:\\n\\t"
                "again:\\n\\t"
                "jmp 1b"
            );
        """), [(4, 5, "asm.labels"), (5, 5, "asm.labels")])

    def test_numbered_labels_that_a_macro_builds_at_file_scope(self):
        self.check(code("""
            #define STUB(name) asm ( \\
                ".globl " name "\\n\\t" \\
                name ":\\n\\t" \\
                "1:\\n\\t" \\
                "jmp 1b" \\
            )

            STUB("entry");
        """), [(4, 5, "asm.macro-labels")], rules=["asm.labels", "asm.macro-labels"])

    def test_macros_by_where_they_are_used(self):
        self.check(code("""
            #define STUB(name) asm (".globl " name "\\n\\t" name ":\\n\\t" "iretq")
            #define BARRIER() asm ("" ::: "memory")

            STUB("entry");

            void f(void) {
                BARRIER();
            }
        """), [(2, 19, "asm.volatile")])


class AssemblyHeaders(LintCase):
    rules = ["asmfile.header"]
    path = "src/arch/msr.h"
    config = {"project": {"standards": ["gnu11"]}, "build": {"flags": ["-I", "src"]}}

    def test_guide_example(self):
        self.clean(code("""
            #ifndef ARCH__MSR_H
            #define ARCH__MSR_H

            #define MSR_EFER 0xc0000080

            #ifndef __ASSEMBLER__
            #include <stdint.h>

            uint64_t msr_read(uint32_t msr);
            #endif

            #endif
        """), files={"src/entry.S": "#include <arch/msr.h>\n"})

    def test_c_outside_the_guard(self):
        self.check(code("""
            #ifndef ARCH__MSR_H
            #define ARCH__MSR_H

            #define MSR_EFER 0xc0000080

            uint64_t msr_read(uint32_t msr);

            #endif
        """), [(6, 1, "asmfile.header")], files={"src/entry.S": "#include <arch/msr.h>\n"})

    def test_headers_that_assembly_does_not_include(self):
        self.clean("unsigned long long msr_read(unsigned int msr);\n",
                   files={"src/entry.c": "#include <arch/msr.h>\n"})


class DirectiveForms(LintCase):
    rules = ["asmfile.directive-form", "asm.directive-form"]
    path = "src/t.S"

    def test_settled_spellings(self):
        self.clean(code("""
            .section .rodata
            .globl table
            .type table, %object
            table:
            .byte 1
            .short 2
            .long 3
            .quad 4
            .asciz "name"
            .space 16
            .float 1.5
            .size table, . - table
            .set table_size, 34
            .section .note.GNU-stack, "", %progbits
            .if 1
            .endif
            .ifndef SYMBOL
            .endif
            .balign 16
        """))

    def test_other_spellings(self):
        self.check(code("""
            .text
            .global entry
            .word 2
            .hword 2
            .value 2
            .2byte 2
            .int 4
            .4byte 4
            .8byte 8
            .dword 8
            .string "name"
            .skip 16
            .zero 16
            .equ size, 4
            size_2 = 4
            .p2align 4
            .single 1.5
            .ifne 1
            .endif
            .ifnotdef SYMBOL
            .endif
            .section .note.GNU-stack, "", @progbits
            .data
            .bss
        """), [(n, 1, "asmfile.directive-form") for n in (1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12,
                                                           13, 14, 15, 16, 17, 18, 20, 22, 23,
                                                           24)])

    def test_location_counter(self):
        # '. =' moves the location counter, which .set does not.
        self.clean(code("""
            .section .text
            . = 0x1fe
            .short 0xaa55
        """))

    def test_inline_asm(self):
        self.check(code("""
            __asm__ (
                ".section .text\\n"
                ".global entry\\n"
                "entry:\\n"
                ".p2align 4\\n"
            );

            void f(void) {
                asm volatile (
                    "1: .word 0\\n\\t"
                    ".section .note.example, \\"a\\", @note\\n\\t"
                    ".previous"
                    ::: "memory"
                );
            }
        """), [(3, 5, "asm.directive-form"), (5, 5, "asm.directive-form"),
               (10, 9, "asm.directive-form"), (11, 9, "asm.directive-form")], path="src/t.c")


class NamedOperands(LintCase):
    rules = ["asm.named-operands"]

    def test_numbered_operands(self):
        self.check(code("""
            void out(unsigned char value, unsigned short port) {
                __asm__ volatile ("outb %0, %1" :: "a"(value), "Nd"(port) : "memory");
            }
        """), [(2, 23, "asm.named-operands"), (2, 40, "asm.named-operands"),
               (2, 52, "asm.named-operands")])

    def test_named_operands(self):
        self.clean(code("""
            void out(unsigned char value, unsigned short port) {
                __asm__ volatile (
                    "outb %b[value], %w[port]\\n\\t"
                    "movl %%eax, %%eax"
                    :
                    : [value] "a"(value), [port] "Nd"(port)
                    : "memory"
                );
            }

            __asm__ (".globl entry\\n\\t" "entry:\\n\\t" "movl %eax, %eax");
        """))


class AsmInGeneratedFunctions(LintCase):
    rules = ["asm.volatile"]

    def test_function_that_a_macro_defines(self):
        self.check(code("""
            #define HIDDEN(name) \\
                unsigned int name(unsigned int x) { \\
                    __asm__ ("" : [x] "+r"(x)); \\
                    return x; \\
                }

            HIDDEN(hide)
        """), [(3, 9, "asm.volatile")])


class Naked(LintCase):
    rules = ["asm.naked"]
    config = GNU11

    def test_basic_asm_alone(self):
        self.check(code("""
            #define NAKED __attribute__((naked))
            #define RETURN() asm volatile ("ret")
            void helper(void);
            __attribute__((__naked__)) void a(void) {
                asm volatile ("jmp helper");
            }
            NAKED void b(void) {
                RETURN();
            }
            __attribute__((naked)) void c(void) {
                asm volatile ("call %P[f]\\n\\tret" :: [f] "i"(helper));
            }
            __attribute__((naked)) void d(void) {
                helper();
                asm volatile ("ret");
            }
            void naked(int naked) {
                asm volatile ("nop" ::: "memory");
            }
        """), [(11, 5, "asm.naked"), (14, 5, "asm.naked")])
