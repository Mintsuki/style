import unittest

import helpers  # noqa: F401
from style_lint import cst
from style_lint.cparse import Symbols, parse_fragment
from style_lint.debug import parse_text
from style_lint.lexer import CHAR, HEADER, IDENT, NUMBER, PUNCT, STRING, lex
from style_lint.pp import PPModel
from style_lint.source import Source


def tokens(text):
    return [(t.kind, t.text) for t in lex(Source("t.c", text)).tokens]


class Lexer(unittest.TestCase):
    def test_kinds(self):
        self.assertEqual(tokens("int x = 0x1f + 'a';"), [
            (IDENT, "int"), (IDENT, "x"), (PUNCT, "="), (NUMBER, "0x1f"), (PUNCT, "+"),
            (CHAR, "'a'"), (PUNCT, ";"),
        ])

    def test_strings_with_prefixes(self):
        self.assertEqual(tokens('u8"a" L"b" u\'c\''), [
            (STRING, 'u8"a"'), (STRING, 'L"b"'), (CHAR, "u'c'"),
        ])

    def test_digit_separators(self):
        self.assertEqual(tokens("1'000'000 0xffff'0000"), [
            (NUMBER, "1'000'000"), (NUMBER, "0xffff'0000"),
        ])

    def test_longest_punctuators(self):
        self.assertEqual([t for _, t in tokens("a <<= b->c ... ## d")],
                         ["a", "<<=", "b", "->", "c", "...", "##", "d"])

    def test_splices_keep_physical_positions(self):
        lexed = lex(Source("t.c", "#define X \\\n    1\nint y;\n"))
        one = next(t for t in lexed.tokens if t.text == "1")
        self.assertEqual((one.line, one.col), (2, 4))
        self.assertEqual(lexed.directives[0].end_line, 2)
        y = next(t for t in lexed.tokens if t.text == "y")
        self.assertEqual(y.directive, -1)

    def test_comments(self):
        lexed = lex(Source("t.c", "int a; // one\n/* two\n   lines */ int b;\n"))
        self.assertEqual([c.text for c in lexed.comments], ["// one", "/* two\n   lines */"])
        self.assertEqual((lexed.comments[1].line, lexed.comments[1].end_line), (2, 3))

    def test_line_comment_spliced(self):
        lexed = lex(Source("t.c", "// a \\\nb\nint c;\n"))
        self.assertEqual(len(lexed.comments), 1)
        self.assertEqual([t.text for t in lexed.tokens], ["int", "c", ";"])

    def test_header_names(self):
        lexed = lex(Source("t.c", "#include <a/b.h>\n#include \"c.h\"\n"))
        kinds = [(t.kind, t.text) for t in lexed.tokens if t.kind in (HEADER, STRING)]
        self.assertEqual(kinds, [(HEADER, "<a/b.h>"), (STRING, '"c.h"')])

    def test_directive_after_comment(self):
        lexed = lex(Source("t.c", "/* x */ #define A 1\n"))
        self.assertEqual(lexed.directives[0].name, "define")

    def test_first_on_line(self):
        lexed = lex(Source("t.c", "int a,\n    b;\n"))
        self.assertEqual([t.first_on_line for t in lexed.tokens],
                         [True, False, False, True, False])


class Preprocessor(unittest.TestCase):
    def model(self, text):
        return PPModel(lex(Source("t.h", text)))

    def test_levels(self):
        pp = self.model("#if A\n#   define B 1\n#   if C\n#       define D 1\n#   endif\n"
                        "#endif\n#if E\nint x;\n#endif\n")
        levels = [pp.level_of(d) for d in pp.lexed.directives]
        self.assertEqual(levels, [0, 1, 1, 2, 1, 0, 0, 0])

    def test_code_counts_transitively(self):
        pp = self.model("#if A\n#   if B\nint x;\n#   endif\n#endif\n")
        self.assertTrue(pp.groups[0].guards_code)
        self.assertEqual([pp.level_of(d) for d in pp.lexed.directives], [0, 0, 0, 0])

    def test_macros(self):
        pp = self.model("#define F(a, b) ((a) + (b))\n#define G (1)\n#define H(...) h(__VA_ARGS__)\n")
        f, g, h = pp.macros
        self.assertEqual((f.function_like, f.params), (True, ["a", "b"]))
        self.assertFalse(g.function_like)
        self.assertTrue(h.variadic)
        self.assertEqual(h.param_names(), ["__VA_ARGS__"])

    def test_select(self):
        pp = self.model("#if A\nint a;\n#else\nint b;\n#endif\nint c;\n")
        first = [t.text for t in pp.select(lambda g: 0)]
        second = [t.text for t in pp.select(lambda g: 1)]
        self.assertEqual(first, ["int", "a", ";", "int", "c", ";"])
        self.assertEqual(second, ["int", "b", ";", "int", "c", ";"])


class Parser(unittest.TestCase):
    def tu(self, text, symbols=None):
        tu, errors = parse_text(text, symbols=symbols)
        self.assertEqual(errors, [], text)
        return tu

    def first(self, text, kind):
        for node in self.tu(text).walk():
            if isinstance(node, kind):
                return node
        self.fail(f"no {kind.__name__}")

    def test_precedence(self):
        b = self.first("int x = a || b && c == d + e * f;", cst.Binary)
        self.assertEqual(b.op.text, "||")
        self.assertEqual(b.right.op.text, "&&")
        self.assertEqual(b.right.right.op.text, "==")

    def test_cast_and_call(self):
        self.assertIsInstance(self.first("int x = (uint32_t)y;", cst.Cast), cst.Cast)
        call = self.first("int x = (f)(y);", cst.Call)
        self.assertIsInstance(call.callee, cst.Paren)

    def test_unknown_type_cast(self):
        cast = self.first("int x = (efi_status_code)y;", cst.Cast)
        self.assertEqual(cast.type.specs.items[0].first.text, "efi_status_code")

    def test_compound_literal(self):
        self.first("void f(void) { g((struct point){ .x = 1 }); }", cst.CompoundLit)

    def test_declaration_or_expression(self):
        tu = self.tu("void f(void) { a * b; size_t *c = 0; d(e); }")
        items = tu.items[0].body.items
        self.assertIsInstance(items[0], cst.Declaration)
        self.assertIsInstance(items[1], cst.Declaration)
        self.assertIsInstance(items[2], cst.ExprStmt)

    def test_attribute_macro_before_type(self):
        sym = Symbols()
        sym.spec_macros["FOO_NORETURN"] = "attribute"
        tu = self.tu("FOO_NORETURN void foo(void);", sym)
        specs = tu.items[0].specs.items
        self.assertEqual([s.category for s in specs], ["attribute", "type"])

    def test_function_named_by_macro(self):
        tu = self.tu("ATTR int64_t NAME(__x)(int64_t a) { return a; }")
        self.assertIsInstance(tu.items[0], cst.FunctionDef)

    def test_macro_loop(self):
        stmt = self.first("void f(void) { FOR_EACH(i, list) { g(i); } }", cst.MacroStmt)
        self.assertIsInstance(stmt.body, cst.Block)

    def test_asm(self):
        asm = self.first('void f(void) { asm volatile ("outb %0, %1" :: "a"(v), "Nd"(p)); }',
                         cst.AsmStmt)
        self.assertEqual(len(asm.sections), 2)
        self.assertEqual(len(asm.sections[1].operands), 2)

    def test_string_with_macro_pieces(self):
        s = self.first('const char *f = "%" PRIu64 " bytes";', cst.StringLit)
        self.assertEqual(len(s.pieces), 3)

    def test_stacked_cases(self):
        case = self.first("void f(int x) { switch (x) { case 1: case 2: { break; } } }",
                          cst.Case)
        self.assertIsInstance(case.stmt, cst.Case)
        self.assertIsInstance(case.stmt.stmt, cst.Block)

    def test_statement_argument(self):
        call = self.first("DEFINE(name, int, x = 1; y = 2;)", cst.Call)
        self.assertIsInstance(call.args[2], cst.StmtSeq)

    def test_empty_macro_argument(self):
        call = self.first("void f(void) { F(a, , b); }", cst.Call)
        self.assertIsNone(call.args[1])

    def test_recovery(self):
        tu, errors = parse_text("int a;\nint b = ;\nint c;\n")
        self.assertEqual(len(errors), 1)
        self.assertEqual([type(i).__name__ for i in tu.items],
                         ["Declaration", "ErrorNode", "Declaration"])


class Fragments(unittest.TestCase):
    def form(self, text):
        toks = lex(Source("t.c", "#define M " + text + "\n")).tokens[3:]
        return parse_fragment(toks).form

    def test_forms(self):
        self.assertEqual(self.form("((a) + 1)"), "expression")
        self.assertEqual(self.form("do { f(); } while (0)"), "statements")
        self.assertEqual(self.form("static int x;"), "statements")
        self.assertEqual(self.form("unsigned long"), "type")
        self.assertEqual(self.form(""), "empty")
        self.assertEqual(self.form("a op b +"), "raw")


class CallsAreNotDeclarations(unittest.TestCase):
    def test_dereferenced_argument(self):
        tu, errors = parse_text("void f(int **p) { release(*p); }")
        self.assertEqual(errors, [])
        self.assertIsInstance(tu.items[0].body.items[0], cst.ExprStmt)
