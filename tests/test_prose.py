from helpers import LintCase, code


class British(LintCase):
    rules = ["prose.british"]

    def test_comments(self):
        self.check(code("""
            // Initialize the color table.
            int x;
        """), [(1, 4, "prose.british"), (1, 19, "prose.british")])

    def test_exceptions(self):
        self.clean(code("""
            // The license is centered on the size of the page, which we resize.
            // Every build artifact keeps the name its recipe gives it.
            // Key enrollment needs Setup Mode.
            int x;
        """))

    def test_identifiers(self):
        self.check("void initialize_color_table(void);\nint romsize;\n",
                   [(1, 6, "prose.british-name")], rules=["prose.*"])

    def test_strings(self):
        self.check('const char *s = "Initializing";\n', [(1, 18, "prose.british")])

    def test_british_is_fine(self):
        self.clean("// Initialise the colour table's behaviour.\nint x;\n")

    def test_licence_notices_follow_the_rules(self):
        self.check("// SPDX-License-Identifier: MIT\n// Copyright the authors, who organized it.\n",
                   [(2, 31, "prose.british")])

    def test_code_spans_and_names(self):
        self.clean("// See `initialize()` and uacpi_initialize.\nint x;\n")


class Oxford(LintCase):
    rules = ["prose.oxford"]

    def test_missing(self):
        self.check("// It reads, writes, flushes and resets.\nint x;\n",
                   [(1, 29, "prose.oxford")])

    def test_present(self):
        self.clean("// It reads, writes, flushes, and resets.\nint x;\n")

    def test_pair(self):
        self.clean("// It reads and writes.\nint x;\n")


class Ascii(LintCase):
    rules = ["prose.ascii"]

    def test_em_dash(self):
        self.check("// One — two.\nint x;\n", [(1, 8, "prose.ascii")])

    def test_document(self):
        self.check("# Title\n\nCafé.\n", [(3, 4, "prose.ascii")], path="README.md")

    def test_change_log(self):
        # Its entries are indented, which makes them no examples of code, as
        # it is not Markdown.
        entry = "    - " + "word " * 15 + "\n"
        rules = ["prose.doc-width", "prose.british"]
        self.clean(entry, path="NEWS.md", rules=rules)
        self.check(entry, [(1, 80, "prose.doc-width")], path="ChangeLog", rules=rules)
        self.clean("    - https://example.org/" + "a" * 80 + "\n", path="ChangeLog", rules=rules)
        self.check("    - Set the color.\n", [(1, 15, "prose.british")], path="ChangeLog",
                   rules=rules)


class Documents(LintCase):
    rules = ["prose.doc-width"]
    path = "docs/guide.md"

    def test_long_line(self):
        self.check("word " * 17 + "\n", [(1, 80, "prose.doc-width")])

    def test_code_block_and_link(self):
        self.clean("```c\n" + "int x = 1;" * 10 + "\n```\n\nSee [the guide](https://example.com/" +
                   "a" * 80 + ").\n")


class SpecificationNames(LintCase):
    rules = ["prose.british"]

    def test_title_case_name(self):
        self.clean("// The Color Select register.\nint x;\n")

    def test_sentence_start(self):
        self.check("// Color the table.\nint x;\n", [(1, 4, "prose.british")])


class Unbreakable(LintCase):
    def test_capitals_are_names(self):
        self.clean("// The RTM_ALWAYS_ABORT, SERIALIZE, and TSXLDTRK flags.\nint x;\n",
                   rules=["prose.british"])

    def test_heading(self):
        self.clean("#### `uint8_t pci_read8(void *ctx, uint16_t offset)`, and `read16`, `read32`, "
                   "`write8` alike\n", path="docs/api.md", rules=["prose.doc-width"])


class Punctuation(LintCase):
    rules = ["prose.punctuation", "prose.quote-punctuation"]

    def test_parentheses(self):
        self.check(code("""
            // The register reads as zero (see the datasheet).
            // The register reads as zero (see the datasheet.)
            // The flags go first (the datasheet says so. We follow it).
            // Commas, colons, and so on (a, b, etc.) stay.
            // An ellipsis (as in f(...)) is no full stop.
        """), [(2, 49, "prose.punctuation")])

    def test_parentheses_that_are_sentences(self):
        # As English has it, a parenthesis that is a sentence of its own, or
        # several, keeps its full stop inside, wherever it wraps.
        self.check(code("""
            // (The datasheet says so. We therefore follow it.)
            // (The datasheet says so. We therefore follow it).
            // The flags go first. (The datasheet says so.)
            // The flags go first. (The datasheet says
            // so.)
            // The flags go first, e.g. (as the datasheet says.)
        """), [(2, 51, "prose.punctuation"), (6, 51, "prose.punctuation")])

    def test_quotations(self):
        self.check(code("""
            // The datasheet calls it "the holding register".
            // The datasheet calls it "the holding register."
            // The prompt asks "continue anyway?" first.
            // It prints 'done.' at the end.
        """), [(2, 48, "prose.quote-punctuation"), (4, 19, "prose.quote-punctuation")])

    def test_documentation(self):
        self.check('The register reads as zero (see the datasheet.)\n'
                   'Code spans such as `"Foo needs C99 or later."` are code.\n',
                   [(1, 46, "prose.punctuation")], path="docs/notes.md")


class Citation(LintCase):
    rules = ["prose.citation"]

    def test_version_before_part(self):
        self.clean(code("""
            // USB 3.2 revision 1.1, Table 7-12 and section 7.5, and xHCI 1.2, 4.19.1.1.2,
            // give the times.
            int x;
        """))

    def test_part_of_version(self):
        self.check(code("""
            // The link trains for up to 540 ms (Table 7-12 of USB 3.2 revision 1.1).
            int x;
        """), [(1, 38, "prose.citation")])

    def test_wrapped(self):
        self.check(code("""
            // The request is laid out as section 9.4.5 of the USB 2.0 specification has
            // it.
            int x;
        """), [(1, 31, "prose.citation")])

    def test_version_in_parentheses(self):
        self.check(code("""
            // The options sit in wIndex (Table 9-9 (revision 1.1)).
            int x;
        """), [(1, 31, "prose.citation")])

    def test_version_after_part(self):
        self.check(code("""
            // The ring wraps as xHCI section 4.9.2, revision 1.2, says.
            int x;
        """), [(1, 27, "prose.citation")])

    def test_look_alikes(self):
        self.clean(code("""
            // Page 0 of the 4 KiB window, and table 1 of 2, are free.
            int x;
        """))

    def test_document(self):
        self.check(code("""
            # Timing

            The link trains for up to 540 ms, as Table 7-12 of
            USB 3.2 revision 1.1 says.
        """), [(3, 38, "prose.citation")], path="README.md")

    def test_document_fence(self):
        self.clean(code("""
            # Timing

            ```text
            Table 7-12 of USB 3.2 revision 1.1
            ```
        """), path="README.md")
