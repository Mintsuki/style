from helpers import LintCase, code


class Lines(LintCase):
    rules = ["layout.*", "length.*"]

    def test_tab(self):
        self.check("int x;\n\tint y;\n", [(2, 1, "layout.tab")])

    def test_tab_in_string(self):
        self.check('const char *s = "a\tb";\n', [(1, 19, "layout.tab")])

    def test_trailing_space(self):
        self.check("int x; \nint y;\t\n", [(1, 7, "layout.trailing-space"),
                                          (2, 7, "layout.trailing-space"),
                                          (2, 7, "layout.tab")])

    def test_trailing_space_on_blank_line(self):
        self.check("int x;\n  \nint y;\n", [(2, 1, "layout.trailing-space")])

    def test_final_newline(self):
        self.check("int x;", [(1, 7, "layout.final-newline")])

    def test_final_newline_present(self):
        self.clean("int x;\n")

    def test_empty_file(self):
        self.clean("")

    def test_blank_run(self):
        self.check("int x;\n\n\nint y;\n", [(3, 1, "layout.blank-lines")])

    def test_blank_run_of_three_reports_once(self):
        self.check("int x;\n\n\n\nint y;\n", [(3, 1, "layout.blank-lines")])

    def test_blank_run_after_license_header(self):
        self.check(code("""
            // SPDX-License-Identifier: MIT
            //
            // Copyright (C) 2026 Example Author


            int x;
        """), [(5, 1, "layout.blank-lines")])

    def test_single_blank_lines(self):
        self.clean("int x;\n\nint y;\n\nint z;\n")

    def test_code_length(self):
        line = "int x = " + "1 + " * 22 + "1;"
        self.assertEqual(len(line), 98)
        self.clean(line + "\n")
        self.check(line + " // c\n", [])
        long_line = "int x = " + "1 + " * 23 + "1;"
        self.check(long_line + "\n", [(1, 100, "length.code")])

    def test_code_length_99_exactly(self):
        line = "int xy = " + "1 + " * 22 + "1;"
        self.assertEqual(len(line), 99)
        self.clean(line + "\n")

    def test_comment_does_not_count_as_code(self):
        self.clean("int x; // " + "a" * 60 + ".\n", rules=["length.*"])


class BlockEnds(LintCase):
    rules = ["layout.block-ends"]

    def test_blank_lines_at_the_ends_of_blocks(self):
        self.check(code("""
            void f(int status) {

                if (status != 0) {
                    reset();

                }
            }

            struct foo_hid_report {

                unsigned char id;
            };
        """), [(2, 1, "layout.block-ends"), (5, 1, "layout.block-ends"),
               (10, 1, "layout.block-ends")])

    def test_after_a_comment_at_the_top_of_a_block(self):
        # The blank line follows the comment, not the brace.
        self.clean(code("""
            void f(void) {
                // The controller resets itself on power-up.

                enable();
            }
        """))

    def test_blocks_on_one_line(self):
        self.clean(code("""
            struct point { int x, y; };

            void f(void) {}

            int g(void);
        """))


class FunctionGap(LintCase):
    rules = ["layout.function-gap"]

    def test_adjacent_functions(self):
        self.check(code("""
            void f(void) {
            }
            void g(void) {
            }
        """), [(3, 1, "layout.function-gap")])

    def test_separated(self):
        self.clean(code("""
            void f(void) {
            }

            void g(void) {
            }
        """))

    def test_comment_above_counts_with_the_function(self):
        self.check(code("""
            void f(void) {
            }
            // Does g.
            void g(void) {
            }
        """), [(3, 1, "layout.function-gap")])

    def test_blank_line_before_comment(self):
        self.clean(code("""
            void f(void) {
            }

            // Does g.
            void g(void) {
            }
        """))


class Braces(LintCase):
    rules = ["layout.*"]

    def test_if_brace_on_next_line(self):
        self.check(code("""
            void f(int x) {
                if (x)
                {
                    g();
                }
            }
        """), [(3, 5, "layout.brace-open")])

    def test_function_brace_on_next_line(self):
        self.check(code("""
            void f(void)
            {
            }
        """), [(2, 1, "layout.brace-open"), (2, 1, "layout.block-lines")])

    def test_struct_brace(self):
        self.check(code("""
            struct point
            {
                int x;
            };
        """), [(2, 1, "layout.brace-open")])

    def test_initialiser_brace(self):
        self.check(code("""
            static const int table[] =
            {
                1, 2
            };
        """), [(2, 1, "layout.brace-open")])

    def test_else_on_its_own_line(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g();
                }
                else {
                    h();
                }
            }
        """), [(5, 5, "layout.brace-close")])

    def test_else_if_split(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g();
                } else
                if (y) {
                    h();
                }
            }
        """), [(5, 5, "layout.blockless")])

    def test_do_while_split(self):
        self.check(code("""
            void f(void) {
                do {
                    g();
                }
                while (x);
            }
        """), [(5, 5, "layout.brace-close")])

    def test_semicolon_after_struct_brace(self):
        self.check(code("""
            struct point {
                int x;
            }
            ;
        """), [(4, 1, "layout.brace-close")])

    def test_good_braces(self):
        self.clean(code("""
            struct point {
                int x;
            };

            static const int table[] = {
                1, 2
            };

            void f(int x) {
                if (x) {
                    g();
                } else if (y) {
                    h();
                } else {
                    i();
                }
                do {
                    g();
                } while (x);
                while (x) {}
            }
        """))


class Blockless(LintCase):
    rules = ["layout.blockless"]

    def test_if_without_block(self):
        self.check(code("""
            void f(int x) {
                if (x)
                    g();
            }
        """), [(3, 9, "layout.blockless")])

    def test_one_line_if(self):
        self.check(code("""
            void f(int x) {
                if (x) return;
            }
        """), [(2, 12, "layout.blockless")])

    def test_else_without_block(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g();
                } else
                    h();
            }
        """), [(5, 9, "layout.blockless")])

    def test_loops_without_blocks(self):
        self.check(code("""
            void f(int x) {
                while (x)
                    x--;
                for (;;)
                    g();
                do
                    g();
                while (x);
            }
        """), [(3, 9, "layout.blockless"), (5, 9, "layout.blockless"),
               (7, 9, "layout.blockless")])

    def test_else_for(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g();
                } else for (;;) {
                    h();
                }
            }
        """), [(4, 12, "layout.blockless")])

    def test_loop_macro_without_block(self):
        self.check(code("""
            void f(void) {
                LIST_FOR_EACH(it, &head)
                    g(it);
            }
        """), [(3, 9, "layout.blockless")])

    def test_loop_macro_with_block(self):
        self.clean(code("""
            void f(void) {
                LIST_FOR_EACH(it, &head) {
                    g(it);
                }
            }
        """))


class BlockLines(LintCase):
    rules = ["layout.block-lines", "layout.comment-block"]

    def test_one_line_body(self):
        self.check(code("""
            void f(int x) {
                if (x) { g(); }
            }
        """), [(2, 14, "layout.block-lines")])

    def test_one_line_function(self):
        self.check("int f(void) { return 1; }\n", [(1, 15, "layout.block-lines")])

    def test_close_brace_after_statement(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g(); }
            }
        """), [(3, 14, "layout.block-lines")])

    def test_empty_block_on_two_lines(self):
        self.check(code("""
            void f(int x) {
                while (x) {
                }
            }
        """), [(2, 15, "layout.block-lines")])

    def test_empty_block_with_space(self):
        self.check(code("""
            void f(int x) {
                while (x) { }
            }
        """), [(2, 15, "layout.block-lines")])

    def test_empty_block(self):
        self.clean(code("""
            void f(int x) {
                while ((inb(STATUS_PORT) & STATUS_BUSY) != 0) {}
            }
        """))

    def test_comment_only_block_on_one_line(self):
        self.check(code("""
            void f(int x) {
                while (x) { /* Spin. */ }
            }
        """), [(2, 17, "layout.comment-block")])

    def test_comment_only_block_on_brace_line(self):
        self.check(code("""
            void f(int x) {
                while (x) { // Spin.
                }
            }
        """), [(2, 17, "layout.comment-block")])

    def test_comment_only_block(self):
        self.clean(code("""
            void f(int x) {
                while (x) {
                    // Spin.
                }
            }
        """))

    def test_trailing_comment_after_empty_block(self):
        self.clean(code("""
            void f(int x) {
                while (x) {} // Spin.
            }
        """))

    def test_one_line_macro_body(self):
        self.clean("#define F(x) do { g(x); } while (0)\n")

    def test_comment_on_opening_line(self):
        self.check(code("""
            void f(int x) {
                if (x) { // Why.
                    g();
                }
            }
        """), [(3, 9, "layout.block-lines")])
