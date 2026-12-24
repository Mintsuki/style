from helpers import LintCase, code

C23 = {"project": {"standards": ["c23"]}}
C99 = {"project": {"standards": ["c99"]}}


class Types(LintCase):
    rules = ["type.*"]

    def test_bare_unsigned(self):
        self.check(code("""
            unsigned x;
            unsigned int y;
            unsigned long z;
            long unsigned int w;
            int f(unsigned v);
            int g = (unsigned)1;
        """), [(1, 1, "type.unsigned"), (4, 15, "type.int-spelling"), (5, 7, "type.unsigned"),
               (6, 10, "type.unsigned")])

    def test_int_spellings(self):
        self.check(code("""
            long a;
            long int b;
            unsigned long long int c;
            short int d;
            signed int e;
            signed f;
            signed long g;
            signed char h;
            unsigned int i;
        """), [(2, 6, "type.int-spelling"), (3, 20, "type.int-spelling"),
               (4, 7, "type.int-spelling"), (5, 1, "type.int-spelling"),
               (6, 1, "type.int-spelling"), (7, 1, "type.int-spelling")])

    def test_enum(self):
        self.check(code("""
            enum color {
                RED
            };
            enum color c;
        """), [(1, 1, "type.enum")])

    def test_enum_that_the_standard_requires(self):
        # C23's 7.17.1 makes memory_order an enumerated type.
        config = {"project": {"name": "foo", "kind": "library", "standards": ["c11"]}}
        text = "typedef enum {\n    memory_order_relaxed\n} memory_order;\n"
        self.clean(text, path="include/stdatomic.h", rules=["type.enum"], config=config)
        self.check(text.replace("memory_order", "foo_order"), [(1, 9, "type.enum")],
                   path="include/foo.h", rules=["type.enum"], config=config)

    def test_bitfield(self):
        self.check(code("""
            struct s {
                uint32_t flag : 1;
                uint32_t rest;
            };
        """), [(2, 19, "type.bitfield")])

    def test_sizeof_qualifiers(self):
        self.check(code("""
            size_t a = sizeof(const struct something *);
            size_t b = sizeof(struct something *const);
            size_t c = sizeof(_Atomic(uint64_t));
            size_t d = sizeof(volatile uint32_t);
        """), [(1, 19, "type.sizeof-qualifier"), (2, 37, "type.sizeof-qualifier"),
               (4, 19, "type.sizeof-qualifier")])

    def test_sizeof_dereference(self):
        self.check(code("""
            void f(struct s *ptr) {
                size_t n = sizeof(*ptr);
                size_t m = sizeof(struct s);
            }
            #define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))
            #define SIZE_OF(p) sizeof(*(p))
        """), [(2, 16, "type.sizeof")])

    def test_loop_iterators(self):
        self.check(code("""
            void f(size_t n) {
                for (int i = 0; i < 4; i++) {}
                for (uint8_t j = 0; j < 4; j++) {}
                for (size_t k = 0; k < n; k++) {}
                for (uintptr_t a = 0; a < n; a += 4096) {}
                for (struct node *p = head; p != NULL; p = p->next) {}
            }
        """), [(2, 14, "type.size-t"), (3, 18, "type.size-t")])

    def test_counts(self):
        self.check(code("""
            struct buffer {
                void *data;
                int count;
                size_t length;
            };
            struct regs {
                uint32_t count;
            };
            void g(unsigned int index, uint8_t vector);
        """), [(3, 9, "type.size-t"), (9, 21, "type.size-t")])

    def test_interface_value(self):
        self.clean(code("""
            void f(char *buf) {
                int len = snprintf(buf, 4, "%d", 1);
            }
        """))

    def test_constexpr_static(self):
        self.check("static constexpr size_t page_size = 0x1000;\nconstexpr size_t b = 1;\n",
                   [(1, 1, "type.constexpr")], config=C23)

    def test_c23_macro_constant(self):
        self.check(code("""
            #define PAGE_SIZE ((size_t)0x1000)
            #define MSR_EFER 0xc0000080
            #if MSR_EFER
            #endif
        """), [(1, 9, "type.constexpr")], config=C23)


class Literals(LintCase):
    rules = ["literal.*", "std.revision"]

    def test_hex_case(self):
        self.check("int a = 0xFF;\nint b = 0XFF;\nint c = 0xff;\nint d = 0xAb;\n",
                   [(1, 9, "literal.hex"), (2, 9, "literal.hex"), (4, 9, "literal.hex")])

    def test_binary(self):
        self.check("int a = 0B1010;\nint b = 0b1010;\n",
                   [(1, 9, "literal.hex")], config=C23)

    def test_binary_before_c23(self):
        self.check("int b = 0b1010;\n", [(1, 9, "std.revision")])

    def test_separators(self):
        self.clean(code("""
            uint64_t a = 0xffff'8000'0000'0000;
            int b = 0b1010'0101;
            int c = 1'000'000;
            int d = 12'345;
        """), config=C23)

    def test_bad_separators(self):
        self.check(code("""
            int c = 10'00'000;
            int d = 1234'5;
        """), [(1, 9, "literal.separators"), (2, 9, "literal.separators")], config=C23)

    def test_other_bases_group_as_they_read_best(self):
        self.clean(code("""
            uint64_t a = 0xff'ff;
            uint64_t b = 0xffffffff'80000000;
            uint64_t c = 0xffff'ffff'80000000;
            int d = 0b10'10'01'01;
            int e = 0b1'010'0101;
            int f = 0'777;
        """), config=C23)

    def test_hex_escapes(self):
        self.check(code("""
            const char *a = "\\x1B[2J";
            const char *b = "\\x1b[2J";
            const char c = '\\xFF';
            const char *d = "\\\\xFF";
            const char *e = "\\u00E9";
        """), [(1, 17, "literal.hex"), (3, 16, "literal.hex"), (5, 17, "literal.hex")])

    def test_separators_before_c23(self):
        self.check("int c = 1'000'000;\n", [(1, 9, "std.revision")])

    def test_suffixes(self):
        self.check(code("""
            uint64_t a = 0x1000ull;
            uint32_t b = 1u << 31;
            long c = 5L;
            double d = 1.5f;
            #if __STDC_VERSION__ < 199901L
            #endif
            #if __STDC_VERSION__ >= 202311L
            #endif
            #if defined(__cplusplus) && __cplusplus >= 201103L
            #endif
        """), [(1, 14, "literal.suffix"), (2, 14, "literal.suffix"), (3, 10, "literal.suffix")])

    def test_version_shaped_suffixes(self):
        # A value standing in for a version of the standards keeps its suffix.
        self.check(code("""
            #define C_VERSION 198900L
            #if C_VERSION < 199901L
            #endif
            long d = 198913L;
        """), [(4, 10, "literal.suffix")])

    def test_pasted_numbers_are_no_literals(self):
        self.clean("#define F(x) __aeabi_##x##2iz\n")

    def test_plain_for_preprocessor(self):
        self.check(code("""
            #define MSR_EFER ((uint32_t)0xc0000080)
            #define LIMIT 10u
            #define FLAG 0x80
            #if MSR_EFER > 0 && LIMIT > 1 && FLAG
            #endif
            #if defined(OTHER)
            #endif
            #define OTHER ((uint8_t)1)
        """), [(1, 19, "literal.plain"), (2, 15, "literal.plain"), (2, 15, "literal.suffix")])
