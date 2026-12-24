from helpers import LintCase, code


def body(text):
    """Code inside a function."""
    lines = code(text).splitlines()
    return "void f(void) {\n" + "".join("    " + ln + "\n" if ln else "\n" for ln in lines) + "}\n"


class KeywordParen(LintCase):
    rules = ["space.keyword-paren"]

    def test_if_without_space(self):
        self.check(body("""
            if(x) {
                g();
            }
        """), [(2, 7, "space.keyword-paren")])

    def test_while_for_switch_return(self):
        self.check(body("""
            while(x) {}
            for(;;) {}
            switch(x) {
            }
            return(x);
        """), [(2, 10, "space.keyword-paren"), (3, 8, "space.keyword-paren"),
               (4, 11, "space.keyword-paren"), (6, 11, "space.keyword-paren")])

    def test_pragma_operator(self):
        self.clean(code("""
            _Pragma("GCC diagnostic push")
            int x;
            _Pragma("GCC diagnostic pop")
        """))
        self.check(code("""
            _Pragma ("GCC diagnostic push")
            int x;
        """), [(1, 8, "space.keyword-paren")])

    def test_extension(self):
        self.clean(code("""
            #define F(x) __extension__ ({ \\
                __typeof__(x) F_x = (x); \\
                F_x; \\
            })
        """))
        self.check(code("""
            #define F(x) __extension__({ \\
                __typeof__(x) F_x = (x); \\
                F_x; \\
            })
        """), [(1, 27, "space.keyword-paren")])

    def test_two_spaces_is_alignment(self):
        self.check(body("""
            if  (x) {}
        """), [(2, 7, "layout.alignment")], rules=["space.*", "layout.alignment"])

    def test_sizeof_with_space(self):
        self.check(body("""
            n = sizeof (struct x);
            n = _Alignof (int);
            n = __alignof__ (int);
        """), [(2, 15, "space.keyword-paren"), (3, 17, "space.keyword-paren"),
               (4, 20, "space.keyword-paren")])

    def test_macro_names(self):
        # These name the macros, as a <stdalign.h> before C23 defines them.
        self.clean(code("""
            #undef alignof
            #define alignof _Alignof
            #if defined(alignof)
            #endif
            #ifdef alignof
            #endif
        """), config={"project": {"standards": ["c11"]}})

    def test_sizeof_without_parentheses(self):
        self.check(body("""
            n = sizeof x;
        """), [(2, 9, "space.keyword-paren")])

    def test_no_space_keywords(self):
        self.clean(body("""
            n = sizeof(struct x) + alignof(int) + _Alignof(int) + __alignof__(int);
            typeof(x) y = x;
            __typeof__(x) z = x;
            static_assert(sizeof(int) == 4, "int");
            _Static_assert(1, "x");
            n = _Generic(x, int: 1, default: 0);
            _Atomic(int) a;
            _BitInt(7) b;
            alignas(16) int c;
        """))

    def test_typeof_and_generic_with_space(self):
        self.check(body("""
            typeof (x) y = x;
            n = _Generic (x, int: 1, default: 0);
            _Atomic (int) a;
            static_assert (1, "x");
        """), [(2, 11, "space.keyword-paren"), (3, 17, "space.keyword-paren"),
               (4, 12, "space.keyword-paren"), (5, 18, "space.keyword-paren")])

    def test_attribute_with_space(self):
        self.check("struct gdtr {\n    int x;\n} __attribute__ ((packed));\n",
                   [(3, 16, "space.keyword-paren")])

    def test_asm_takes_a_space(self):
        self.check(body("""
            asm volatile("cli");
            __asm__("hlt");
            asm volatile ("nop");
        """), [(2, 17, "space.keyword-paren"), (3, 12, "space.keyword-paren")])

    def test_asm_label_takes_a_space(self):
        self.check('void f(void) __asm__("g");\nvoid h(void) __asm__ ("i");\n',
                   [(1, 21, "space.keyword-paren")])

    def test_function_call_takes_no_space(self):
        self.check(body("""
            g (1);
            x = h (2) + k(3);
        """), [(2, 6, "space.keyword-paren"), (3, 10, "space.keyword-paren")])

    def test_function_declaration_takes_no_space(self):
        self.check("void g (int x);\n", [(1, 7, "space.keyword-paren")])

    def test_defined(self):
        self.check(code("""
            #if defined (X)
            #endif
            #if defined X
            #endif
            #if defined(X) || !defined(Y)
            #endif
        """), [(1, 12, "space.keyword-paren"), (3, 5, "space.keyword-paren")])

    def test_object_like_macro_with_parenthesised_body(self):
        self.clean("#define X (1 + 2)\n#define F(a) ((a) + 1)\n")


class Operators(LintCase):
    rules = ["space.operator", "layout.alignment"]

    def test_binary_operators(self):
        self.check(body("""
            x = y+z;
            x = y +z;
            x=y;
            x = a&&b;
            x = a<<2;
            x += 1;
            x-=1;
        """), [(2, 10, "space.operator"), (3, 12, "space.operator"),
               (4, 6, "space.operator"), (5, 10, "space.operator"),
               (6, 10, "space.operator"), (8, 6, "space.operator")])

    def test_ternary(self):
        self.check(body("""
            x = a?b:c;
            x = a ? b:c;
        """), [(2, 10, "space.operator"), (2, 12, "space.operator"),
               (3, 14, "space.operator")])

    def test_unary_operators(self):
        self.check(body("""
            x = - y;
            x = ! done;
            x = * ptr;
            x = & var;
            x = ~ mask;
            i ++;
            ++ i;
        """), [(2, 10, "space.operator"), (3, 10, "space.operator"),
               (4, 10, "space.operator"), (5, 10, "space.operator"),
               (6, 10, "space.operator"), (7, 6, "space.operator"),
               (8, 7, "space.operator")])

    def test_good_operators(self):
        self.clean(body("""
            x = y + z * -w;
            x = !done && *ptr != &var;
            i++;
            --i;
            x = a ? b : c;
            x = (uint32_t)~mask;
            x = a - -b;
            x = -1;
            return -x;
            x = a < b && c >= d;
        """))

    def test_multiplication_and_dereference(self):
        self.clean(body("""
            x = a * *b;
            y = (a) * b;
        """))

    def test_label_and_case_colons(self):
        self.check(body("""
            switch (x) {
                case 1 : {
                    break;
                }
                default : {
                    break;
                }
            }
        done :;
        """), [(3, 19, "space.operator"), (6, 20, "space.operator"),
               (10, 9, "space.operator")])

    def test_preprocessor_condition(self):
        self.check("#if X==1\n#endif\n#if X == 1 && Y\n#endif\n", [(1, 6, "space.operator")])


class Commas(LintCase):
    rules = ["space.comma"]

    def test_space_before_comma(self):
        self.check(body("""
            g(a , b);
        """), [(2, 8, "space.comma")])

    def test_no_space_after_comma(self):
        self.check(body("""
            g(a,b);
            int i,j;
        """), [(2, 9, "space.comma"), (3, 11, "space.comma")])

    def test_empty_macro_arguments(self):
        self.clean(body("""
            F(a, );
            F(a, , b);
            F(, b);
        """))

    def test_empty_macro_argument_without_space(self):
        self.check(body("""
            F(a,);
            F(a,, b);
        """), [(2, 9, "space.comma"), (3, 9, "space.comma")])

    def test_comma_at_end_of_line(self):
        self.clean(body("""
            g(
                a,
                b
            );
        """))


class Inside(LintCase):
    rules = ["space.inside"]

    def test_inside_parentheses(self):
        self.check(body("""
            g( a);
            g(a );
            x = ( a + b);
            x = arr[ i];
            x = arr[i ];
        """), [(2, 7, "space.inside"), (3, 8, "space.inside"), (4, 10, "space.inside"),
               (5, 13, "space.inside"), (6, 14, "space.inside")])

    def test_empty_parentheses(self):
        self.check(body("""
            g( );
        """), [(2, 7, "space.inside")])

    def test_member_access(self):
        self.check(body("""
            x = p -> field;
            x = s . field;
            x = p->field + s.field;
        """), [(2, 10, "space.inside"), (3, 10, "space.inside")])

    def test_subscript(self):
        self.check(body("""
            x = arr [i];
        """), [(2, 12, "space.inside")])

    def test_designators(self):
        self.check("struct p v = { . x = 1, .y = 2 };\n", [(1, 17, "space.inside")])

    def test_attributes_are_fine(self):
        self.clean("[[gnu::packed]] struct s;\nstruct [[gnu::packed]] t {\n    int x;\n};\n")


class Casts(LintCase):
    rules = ["space.cast"]

    def test_space_after_cast(self):
        self.check(body("""
            x = (uint32_t) value;
            (void) context;
        """), [(2, 19, "space.cast"), (3, 11, "space.cast")])

    def test_good_cast(self):
        self.clean(body("""
            x = (uint32_t)value;
            (void)context;
            y = (struct something *)ptr;
        """))


class Pointers(LintCase):
    rules = ["space.pointer"]

    def test_left_aligned(self):
        self.check(body("""
            char* p;
            char * q;
            char *r;
        """), [(2, 9, "space.pointer"), (3, 11, "space.pointer")])

    def test_double_pointer(self):
        self.check(body("""
            char **a;
            char * *b;
        """), [(3, 11, "space.pointer")])

    def test_cast_and_parameter(self):
        self.check("void g(char* s, char *t);\nvoid *h(void);\nint *x = (int*)0;\n",
                   [(1, 12, "space.pointer"), (3, 14, "space.pointer")])

    def test_function_pointer(self):
        self.clean("typedef void (*irq_handler)(struct irq_frame *frame);\n")

    def test_const_pointer(self):
        self.clean("char *const p = 0;\nunsigned int *volatile r = 0;\nchar *const *table;\n")

    def test_qualifier_after_a_space(self):
        self.check("char * const p = 0;\nunsigned int * volatile r = 0;\n",
                   [(1, 7, "space.pointer"), (2, 15, "space.pointer")])


class Braces(LintCase):
    rules = ["space.braces"]

    def test_list_spacing(self):
        self.check(code("""
            int a[] = {1, 2};
            int b[] = { 1, 2};
            int c[] = { 1, 2 };
            int d[1] = { 0 };
            struct s e = {};
        """), [(1, 12, "space.braces"), (1, 16, "space.braces"), (2, 17, "space.braces")])

    def test_empty_list_with_space(self):
        self.check("struct s e = { };\n", [(1, 15, "space.braces")])

    def test_compound_literal(self):
        self.check(body("""
            p = (struct point) { .x = 1, .y = 2 };
            q = (struct point){ .x = 1, .y = 2 };
            r = (struct point){.x = 1};
        """), [(2, 23, "space.braces"), (4, 24, "space.braces"), (4, 30, "space.braces")])

    def test_block_brace_spacing(self):
        self.check(code("""
            void f(void){
                if (x){
                }
                do{
                } while (x);
            }
            struct s{
                int x;
            };
        """), [(1, 13, "space.braces"), (2, 11, "space.braces"),
               (4, 7, "space.braces"), (7, 9, "space.braces")], rules=["space.braces"])

    def test_else_spacing(self):
        self.check(body("""
            if (x) {
                g();
            }else {
                h();
            }
        """), [(4, 6, "space.braces")])

    def test_statement_expression(self):
        self.clean("#define M(a) ({ \\\n    __auto_type M_a = (a); \\\n    M_a; \\\n})\n")


class Semicolons(LintCase):
    rules = ["space.semicolon"]

    def test_space_before_semicolon(self):
        self.check(body("""
            g() ;
            return ;
        """), [(2, 8, "space.semicolon"), (3, 11, "space.semicolon")])

    def test_for_parts(self):
        self.check(body("""
            for (i = 0;i < n; i++) {}
            for ( ; i < n; i++) {}
            for (size_t j = 0;; j++) {}
            for (size_t k = 0; k < n;) {}
            for ( ;; ) {}
        """), [(2, 16, "space.semicolon"), (3, 10, "space.semicolon"),
               (4, 23, "space.semicolon"), (5, 30, "space.semicolon"),
               (6, 10, "space.semicolon")],
            rules=["space.semicolon"])

    def test_good_for_parts(self):
        self.clean(body("""
            for (; i < count; i++) {}
            for (size_t i = 0; ; i++) {}
            for (size_t i = 0; i < count; ) {}
            for (size_t i = n; i-- > 0; ) {}
            for (;;) {}
        """))

    def test_forever_with_spaces(self):
        self.check(body("""
            for (; ; ) {}
        """), [(2, 11, "space.semicolon")], rules=["space.semicolon"])


class Padding(LintCase):
    rules = ["layout.alignment", "space.backslash", "space.trailing-comment"]

    def test_padded_macros(self):
        self.check(code("""
            #define REG_STATUS  0x00
            #define REG_CONTROL 0x04
        """), [(1, 19, "layout.alignment")])

    def test_padded_declarations(self):
        self.check(body("""
            uint32_t base   = 0;
            uint64_t length = 0;
        """), [(2, 18, "layout.alignment")])

    def test_padded_trailing_comments(self):
        self.check(body("""
            x = 1;   // One.
            yy = 2;  // Two.
        """), [(2, 11, "layout.alignment"), (3, 12, "layout.alignment")])

    def test_trailing_comment_without_space(self):
        self.check(body("""
            x = 1;// One.
        """), [(2, 11, "space.trailing-comment")])

    def test_directive_gap_after_hash(self):
        self.clean(code("""
            #if defined(X)
            #   define Y 1
            #endif
        """))

    def test_aligned_backslashes(self):
        self.check(code("""
            #define F(x)  \\
                g(x);     \\
                h(x)
        """), [(1, 13, "layout.alignment"), (2, 10, "layout.alignment")])

    def test_backslash_without_space(self):
        self.check("#define F(x)\\\n    g(x)\n", [(1, 13, "space.backslash")])

    def test_good_backslashes(self):
        self.clean("#define F(x) do { \\\n    g(x); \\\n} while (0)\n")
