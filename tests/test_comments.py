from helpers import LintCase, code


class Slashes(LintCase):
    rules = ["comment.slashes", "comment.c89", "comment.macro", "comment.before-check"]

    def test_block_comment_on_its_own_line(self):
        self.check("/* The answer. */\nint x;\n", [(1, 1, "comment.slashes")])

    def test_trailing_block_comment(self):
        self.check("int x; /* The answer. */\n", [(1, 8, "comment.slashes")])

    def test_note_inside_a_line(self):
        self.clean("void f(void) {\n    set_mode(device, /* blocking */ true);\n}\n")

    def test_licence_follows_the_rules(self):
        self.check(code("""
            /* SPDX-License-Identifier: BSD-2-Clause
             *
             * Copyright (C) 2026 Someone.
             *
             * Redistribution and use in source and binary forms, with or without
             * modification, are permitted.
             */

            int x;
        """), [(1, 1, "comment.slashes")])

    def test_slash_comment_in_c89_header(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            // The report's size.
            #define FOO_HID_SIZE 8

            #endif
        """), [(4, 1, "comment.c89")], path="include/foo/hid.h",
            config={"project": {"name": "foo", "kind": "library"}})

    def test_block_comment_in_c89_header(self):
        self.clean(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            /* The report's size. */
            #define FOO_HID_SIZE 8

            #endif
        """), path="include/foo/hid.h", config={"project": {"name": "foo", "kind": "library"}})

    def test_c99_public_header_uses_slashes(self):
        self.check(code("""
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            /* The report's size. */
            #define FOO_HID_SIZE 8

            #endif
        """), [(8, 1, "comment.slashes")], path="include/foo/hid.h",
            config={"project": {"name": "foo", "kind": "library"}})

    def test_before_the_standard_check(self):
        self.check(code("""
            // SPDX-License-Identifier: 0BSD

            /* What this file is. */
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
            #   error "Foo needs C99 or later."
            #endif

            /* After the checks. */
            int x;
        """), [(1, 1, "comment.before-check"), (3, 1, "comment.before-check"),
               (10, 1, "comment.slashes")],
            config={"project": {"name": "foo", "kind": "source-library"}})

    def test_only_the_license_header_and_notices_before_the_check(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD AND BSD-2-Clause
             *
             * Copyright (C) 2026 Someone.
             */

            // What this file is.

            /* Parts of this file are derived from FreeBSD's sys/dev/usb/usb.h:
             *
             * Copyright (c) 2008 Someone Else.
             */

            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            // What this file is.
            int x;
        """), [(6, 1, "comment.before-check")],
            config={"project": {"name": "foo", "kind": "source-library"}})

    def test_before_the_check_of_a_public_header(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD */

            // The guard.
            #ifndef FOO_HID_H
            #define FOO_HID_H 1

            #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
            #   error "Foo needs C99 or later."
            #endif

            // The report's size.
            #define FOO_HID_SIZE 8

            #endif
        """), [(3, 1, "comment.before-check")], path="include/foo/hid.h",
            config={"project": {"name": "foo", "kind": "library"}})

    def test_no_check_in_a_project(self):
        self.check(code("""
            /* The answer. */
            #ifdef __cplusplus
            #   error "This file is C, not C++."
            #endif

            int x;
        """), [(1, 1, "comment.slashes")])

    def test_slash_comment_in_macro_body(self):
        self.check(code("""
            #define F(x) do { \\
                // Why. \\
                g(x); \\
            } while (0)
        """), [(2, 5, "comment.macro")])

    def test_block_comment_in_macro_body(self):
        self.clean(code("""
            #define F(x) do { \\
                /* Why. */ \\
                g(x); \\
            } while (0)
        """))

    def test_comment_on_part_of_macro_body(self):
        self.check(code("""
            #define F(x) do { \\
                g(x); /* Why. */ \\
            } while (0)
        """), [(2, 11, "comment.macro")])

    def test_comment_after_one_line_macro(self):
        self.clean("#define PAGE_SIZE 4096 // The smallest page.\n")


class Space(LintCase):
    rules = ["comment.space"]

    def test_no_space(self):
        self.check("//Why.\nint x;\n", [(1, 3, "comment.space")])

    def test_two_spaces(self):
        self.check("//  Why.\nint x;\n", [(1, 4, "comment.space")])

    def test_empty_line_in_block(self):
        self.clean("// First paragraph.\n//\n// Second paragraph.\nint x;\n")

    def test_copyright_continuation(self):
        self.clean(code("""
            // Copyright (c) 1999 Example Author <author@example.org>,
            //                    Another Author <another@example.org>
            // All rights reserved.
            int x;
        """))

    def test_indented_continuation(self):
        self.clean(code("""
            // Memory of one of two kinds:
            // - with exclusion, memory the devices reach untranslated by the IOMMU, readable
            //   and writable being set as well;
            // - otherwise, memory to map one to one for them.
            int x;
        """))


class BlockFormat(LintCase):
    rules = ["comment.block-format"]
    path = "src/t.c"

    def test_good(self):
        self.clean(code("""
            #define F(x) do { \\
                /* The buffer must stay valid until the transfer completes, as the \\
                   controller reads it by DMA. */ \\
                g(x); \\
            } while (0)
        """))

    def test_stars(self):
        self.check(code("""
            /* The buffer must stay valid until the transfer completes, as the
             * controller reads it by DMA. */
            int x;
        """), [(2, 2, "comment.block-format")])

    def test_close_on_own_line(self):
        self.check(code("""
            /* The buffer must stay valid until the transfer completes, as the
               controller reads it by DMA.
             */
            int x;
        """), [(3, 2, "comment.block-format")])

    def test_misaligned(self):
        self.check(code("""
            /* The buffer must stay valid until the transfer completes, as the
              controller reads it by DMA. */
            int x;
        """), [(2, 3, "comment.block-format")])

    def test_text_on_next_line(self):
        self.check(code("""
            /*
               The buffer must stay valid. */
            int x;
        """), [(1, 1, "comment.block-format")])

    def test_license_header_and_notice_with_stars(self):
        self.clean(code("""
            /* SPDX-License-Identifier: 0BSD AND ISC
             *
             * Copyright (C) 2026 Example Author
             *
             * Permission to use, copy, modify, and/or distribute this software for any
             * purpose with or without fee is hereby granted.
             */

            /* Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
             *
             * Copyright (c) 2010 Another Author
             */

            int x;
        """))

    def test_license_header_without_stars(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD

               Copyright (C) 2026 Example Author

               Permission to use, copy, modify, and/or distribute this software. */

            int x;
        """), [(2, 1, "comment.block-format")])

    def test_license_header_closing_on_its_text(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD
             *
             * Copyright (C) 2026 Example Author
             *
             * Permission is hereby granted. */

            int x;
        """), [(5, 2, "comment.block-format")])

    def test_license_header_stars_out_of_line(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD
            *
            * Copyright (C) 2026 Example Author
            *
            * Permission is hereby granted.
            */

            int x;
        """), [(2, 1, "comment.block-format")])

    def test_stars_after_the_license_header(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD
             *
             * Copyright (C) 2026 Example Author
             *
             * Permission is hereby granted.
             */

            /* The buffer must stay valid until the transfer completes, as the
             * controller reads it by DMA. */
            int x;
        """), [(9, 2, "comment.block-format")])


class Sentences(LintCase):
    rules = ["comment.sentence", "comment.short"]

    def test_sentence(self):
        self.clean(code("""
            void f(void) {
                // The controller ignores writes for 2 ms after a reset.
                write_register(controller, REG_RESET, 1);
            }
        """))

    def test_no_full_stop_above_code(self):
        self.check(code("""
            void f(void) {
                // The controller ignores writes for 2 ms after a reset
                write_register(controller, REG_RESET, 1);
            }
        """), [(2, 5, "comment.short")])

    def test_lowercase_start(self):
        self.check(code("""
            void f(void) {
                // the controller ignores writes for 2 ms after a reset.
                write_register(controller, REG_RESET, 1);
            }
        """), [(2, 5, "comment.short")])

    def test_multi_line_without_full_stop(self):
        self.check(code("""
            void f(void) {
                // The controller ignores writes for 2 ms after a reset, so this waits
                // for it to settle
                write_register(controller, REG_RESET, 1);
            }
        """), [(2, 5, "comment.sentence")])

    def test_starts_with_code(self):
        self.clean(code("""
            void f(void) {
                // rep movsb faults on some early CPUs, so copy by words.
                copy_words(a, b);
                // write_register() needs the lock.
                write_register(controller, REG_RESET, 1);
                // xHCI controllers need it too.
                g();
            }
        """))

    def test_title_before_blank_line(self):
        self.clean(code("""
            // Lists

            static inline void list_init(struct list *head) {
                head->prev = head;
            }
        """))

    def test_title_of_definitions(self):
        self.clean(code("""
            // bmRequestType
            #define USB_DIR_IN 0x80
            #define USB_DIR_OUT 0x00

            // Transfers
            int transfer_submit(struct transfer *t);
        """))

    def test_table_labels_and_field_notes(self):
        self.clean(code("""
            struct quirk {
                uint16_t vendor; // idVendor
                // 5 to 8
                uint8_t flags;
            };

            static const struct quirk quirks[] = {
                // Valve Steam Deck (Jupiter)
                { 0x28de, 0x1205 }
            };
        """))

    def test_trailing_comment_on_statement(self):
        self.check(code("""
            void f(void) {
                x = 1; // the start
            }
        """), [(2, 12, "comment.short")])

    def test_trailing_value_note(self):
        self.clean(code("""
            void f(void) {
                uint32_t mask = ~FLAG; // 0xffffff7f, as ~ works on an int.
                uint8_t low = (uint8_t)~FLAG; // 0x7f.
            }
        """))

    def test_condition_comment(self):
        self.clean("#if defined(X)\nint x;\n#endif // defined(X)\n")

    def test_licence(self):
        self.clean(code("""
            // SPDX-License-Identifier: GPL-2.0-only
            // Copyright (C) 2026 Example Author
            //
            // This file is part of Foo. You should have received a copy of the GNU
            // General Public License along with Foo. If not, see
            // <https://www.gnu.org/licenses/>.

            int x;
        """))

    def test_notice_introduces_its_copyright_lines(self):
        self.clean(code("""
            // Parts of this file are derived from FreeBSD's sys/dev/usb/usb.c:
            //
            // Copyright (c) 2008 Example Author. All rights reserved.
            // Copyright (c) 2010 Another Author <another@example.org>,
            //                    Third Author <third@example.org>
            // All rights reserved.
            //
            // Redistribution and use in source and binary forms, with or without
            // modification, are permitted.

            int x;
        """))

    def test_notice_of_a_copyright_line_alone(self):
        self.clean(code("""
            // Parts of this file are derived from another project's src/usb.h:
            //
            // Copyright (c) 2024, Example Author <author@example.org>

            int x;
        """))

    def test_notice_with_stars_introduces_its_copyright_lines(self):
        # As in the // form, its tag lines stand apart, so the sentence before
        # them may end with a colon, and the comment with a copyright line.
        self.clean(code("""
            /* SPDX-License-Identifier: BSD-2-Clause
             *
             * Copyright (C) 2026 Example Author
             */

            /* Parts of this file are derived from FreeBSD's sys/dev/usb/usb.c:
             *
             * Copyright (c) 2008 Another Author. All rights reserved.
             * Copyright (c) 2010 Third Author <third@example.org>,
             *                    Fourth Author <fourth@example.org>
             * All rights reserved.
             *
             * Redistribution and use in source and binary forms, with or without
             * modification, are permitted.
             */

            /* Parts of this file are derived from another project's src/usb.h:
             *
             * Copyright (c) 2024, Example Author <author@example.org>
             */

            int x;
        """))

    def test_notice_with_stars_follows_the_rules(self):
        self.check(code("""
            /* SPDX-License-Identifier: BSD-2-Clause
             *
             * Copyright (C) 2026 Example Author
             */

            /* Parts of this file are derived from FreeBSD's sys/dev/usb/usb.c:
             *
             * Copyright (c) 2008 Another Author. All rights reserved.
             *
             * redistribution and use in source and binary forms are permitted
             */

            int x;
        """), [(10, 4, "comment.sentence")])

    def test_colon_introduces_no_tag(self):
        self.check(code("""
            void f(void) {
                // The controller ignores writes for 2 ms after a reset, so this waits
                // for it to settle:
                write_register(controller, REG_RESET, 1);
            }
        """), [(2, 5, "comment.sentence")])

    def test_licence_notices_follow_the_rules(self):
        self.check(code("""
            // This file is part of Foo.
            // Copyright (C) 2026 Example Author
            // with Foo. If not, see
            // <https://www.gnu.org/licenses/>.

            int x;
        """), [(3, 1, "comment.sentence")])


class BlankAfter(LintCase):
    rules = ["comment.blank-after"]

    def test_blank_line_after_a_comment(self):
        # Whether the comment describes the code below it is a judgement.
        self.check(code("""
            // The controller resets itself on power-up.

            void enable(void);

            // Reset.
            void reset(void);
        """), [(1, 1, "comment.blank-after")])

    def test_license_header_and_notices(self):
        self.clean(code("""
            // SPDX-License-Identifier: BSD-2-Clause AND ISC
            //
            // Copyright (C) 2026 Example Author

            // Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
            //
            // Copyright (c) 2010 Another Author <another@example.org>

            void f(void);
        """))

    def test_license_text_after_the_copyright_lines(self):
        # The tag lines split the header and the notices into several blocks,
        # the license text after the copyright line among them.
        self.clean(code("""
            // SPDX-License-Identifier: GPL-2.0-only
            //
            // This file is part of Example.
            // Copyright (C) 2026 Example Author
            //
            // Example is free software: you can redistribute it and/or modify it
            // under the terms of the GNU General Public License version 2.

            // Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
            //
            // Copyright (c) 2010 Another Author <another@example.org>
            //
            // Permission to use, copy, modify, and distribute this software for any
            // purpose with or without fee is hereby granted.

            void f(void);
        """))

    def test_comment_after_the_license_header(self):
        self.check(code("""
            // SPDX-License-Identifier: 0BSD
            //
            // Copyright (C) 2026 Example Author
            //
            // Permission to use, copy, modify, and/or distribute this software.

            // The controller resets itself on power-up.

            void enable(void);
        """), [(7, 1, "comment.blank-after")])

    def test_trailing_and_last(self):
        self.clean("int x; // A note.\n\nint y;\n\n// The end.\n")

    def test_title(self):
        # One line without a full stop titles the section below it.
        self.clean(code("""
            // Root hub

            static void port_reset(void) {}
        """))

    def test_title_and_overview(self):
        # A title, an empty line, and what the section holds cover the
        # section, as a title alone does.
        self.clean(code("""
            // Root hub
            //
            // The controller drives the ports itself, through its registers.

            static void port_reset(void) {}
        """))

    def test_title_of_several_lines(self):
        # A title is one line: a comment over several lines is a description.
        self.check(code("""
            // The ports of the root hub, which the controller itself drives
            // through its registers rather than through requests

            static void port_reset(void) {}
        """), [(1, 1, "comment.blank-after")])


class Width(LintCase):
    rules = ["comment.width"]

    def test_past_79(self):
        text = "// " + "word " * 15 + "words.\n"
        self.assertEqual(len(text.rstrip("\n")), 84)
        self.check(text + "int x;\n", [(1, 80, "comment.width")])

    def test_79_exactly(self):
        text = "// " + "a" * 75 + ".\n"
        self.assertEqual(len(text.rstrip("\n")), 79)
        self.clean(text + "int x;\n")

    def test_trailing_comment_past_79(self):
        text = "int value = 1; // " + "word " * 12 + "end.\n"
        self.check(text, [(1, 80, "comment.width")])

    def test_long_url(self):
        self.clean("// See:\n// https://example.com/" + "a" * 80 + "\nint x;\n")

    def test_url_that_would_fit_alone(self):
        self.check("// See the page at https://example.com/" + "a" * 50 + ".\nint x;\n",
                   [(1, 80, "comment.width")])

    def test_marker_past_79(self):
        self.clean("// BEGIN FreeBSD " + "x/" * 40 + "usb.h\nint x;\n// END\n")

    def test_condition_past_79(self):
        cond = " || ".join(f"defined(ARCH_{n})" for n in range(8))
        self.clean(f"#if {cond}\nint x;\n#endif // {cond}\n")


class Fill(LintCase):
    rules = ["comment.fill"]

    def test_notice_with_stars_keeps_its_copyright_lines(self):
        # A copyright line stays a line of its own, and the run of lines
        # between the tag lines fills its lines.
        self.check(code("""
            /* SPDX-License-Identifier: BSD-2-Clause
             *
             * Copyright (C) 2026 Example Author
             */

            /* Parts of this file are derived from FreeBSD's sys/dev/usb/usb_request.c
             * (commit 0123456789abcdef):
             *
             * Copyright (c) 2008 Another Author. All rights reserved.
             * Copyright (c) 2010 Third Author <third@example.org>
             * All rights reserved.
             *
             * Redistribution and use in source and binary forms, with or
             * without modification, are permitted.
             */

            int x;
        """), [(13, 62, "comment.fill")])

    def test_unfilled(self):
        self.check(code("""
            // The controller ignores writes for a while.
            // So this waits.
            int x;
        """), [(1, 46, "comment.fill")])

    def test_closing_marker_counts(self):
        self.clean(code("""
            /* Workaround: Clang 6 to 19, all targets: it does not define __INT8_C() and
               the others, only the suffixes that they append, which GCC does not
               define. */
            int x;
        """))

    def test_last_word_fits_with_the_closing_marker(self):
        self.check(code("""
            /* Workaround: Clang 6 to 19, all targets: it does not define __INT8_C() and
               the others, only the suffixes they append, which GCC does not
               define. */
            int x;
        """), [(2, 65, "comment.fill")])

    def test_closing_marker_moves_with_more_than_one_word(self):
        self.check(code("""
            /* Workaround: Clang 6 to 19, all targets: it does not define __INT8_C() and
               the others, only the suffixes that they append, which GCC does
               not define. */
            int x;
        """), [(2, 66, "comment.fill")])

    def test_starred_license_header_filled(self):
        self.clean(code("""
            /* SPDX-License-Identifier: 0BSD
             *
             * Copyright (C) 2026 Example Author
             *
             * THE SOFTWARE IS PROVIDED "AS IS" AND THE AUTHOR DISCLAIMS ALL WARRANTIES
             * WITH REGARD TO THIS SOFTWARE INCLUDING ALL IMPLIED WARRANTIES OF
             * MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR ANY
             * SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES
             * WHATSOEVER RESULTING FROM LOSS OF USE, DATA OR PROFITS, WHETHER IN AN ACTION
             * OF CONTRACT, NEGLIGENCE OR OTHER TORTIOUS ACTION, ARISING OUT OF OR IN
             * CONNECTION WITH THE USE OR PERFORMANCE OF THIS SOFTWARE.
             */
            int x;
        """))

    def test_starred_license_header_unfilled(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD
             *
             * Copyright (C) 2026 Example Author
             *
             * MERCHANTABILITY AND FITNESS. IN NO EVENT SHALL THE AUTHOR BE LIABLE FOR
             * ANY SPECIAL, DIRECT, INDIRECT, OR CONSEQUENTIAL DAMAGES OR ANY DAMAGES.
             */
            int x;
        """), [(5, 75, "comment.fill")])

    def test_copyright_lines_stay_whole(self):
        self.clean(code("""
            // Copyright (c) 2008-2022 Example Author.
            // Copyright (c) 2021-2022 Another Author.
            // All rights reserved.
            //
            // Redistribution and use in source and binary forms, with or without
            // modification, are permitted.
            int x;
        """))

    def test_filled(self):
        self.clean(code("""
            // The controller ignores writes for 2 ms after a reset, so this waits for it
            // to settle before it programs the rings.
            int x;
        """))

    def test_quotation_kept_whole(self):
        self.clean(code("""
            // The image is linked at address 0 with .pe_header first, so a
            // "symbol - .Lheader" expression gives the symbol's value.
            int x;
        """))

    def test_quotation_split(self):
        self.check(code("""
            // The image is linked at address 0 with .pe_header first, so a "symbol -
            // .Lheader" expression gives the symbol's value.
            int x;
        """), [(1, 65, "comment.fill")])

    def test_quotation_closed_before_another(self):
        # The first quotation fits on no line, and the second line, which
        # closes it, opens none.
        self.clean(code("""
            // The manual says "the controller drops every write to the ring until the
            // reset completes and the doorbell reads as zero again", and the errata,
            // "a reset can take 2 ms", which this waits out.
            int x;
        """))

    def test_quotation_over_three_lines_before_another(self):
        self.clean(code("""
            // The manual says "the controller drops every write to the ring until the
            // reset completes, the doorbell reads as zero again, the status register then
            // shows the halted bit, and the event ring is empty", and the errata,
            // "a reset can take 2 ms", which this waits out.
            int x;
        """))

    def test_quotation_split_after_another_closes(self):
        self.check(code("""
            // The manual says "the controller drops every write to the ring until the
            // reset completes and the doorbell reads as zero", and the errata, "a reset
            // can take 2 ms", which this waits out.
            int x;
        """), [(2, 69, "comment.fill")])

    def test_quotation_split_after_a_stray_quote_mark(self):
        # A quote mark that pairs with none leaves the next paragraph alone.
        self.check(code("""
            // A 3.5" drive.
            //
            // The image is linked at address 0 with .pe_header first, so a "symbol -
            // .Lheader" expression gives the symbol's value.
            int x;
        """), [(3, 65, "comment.fill")])

    def test_paragraphs_and_lists(self):
        self.clean(code("""
            // Kinds:
            // - one,
            // - two.
            //
            // Done.
            int x;
        """))


class History(LintCase):
    rules = ["comment.history"]

    def test_history(self):
        self.check(code("""
            // Previously used rep movsb; changed after the fault bug was found.
            int x;
        """), [(1, 1, "comment.history")])

    def test_why_not(self):
        self.clean(code("""
            // rep movsb faults on some early CPUs, so copy by words.
            int x;
        """))

    def test_run_time(self):
        self.clean(code("""
            // The guest draws on the screen from now on: only panics still reach it.
            // Whether the guest can take an interrupt now.
            // A fixed delivery mode, and the fixed-range MTRRs.
            // The previously mapped page stays mapped.
            int x;
        """))

    def test_code_now(self):
        self.check(code("""
            // This function now returns a bool instead.
            int x;
        """), [(1, 1, "comment.history")])

    def test_fixed_bug(self):
        self.check(code("""
            // Fixed the bug where the timer stalled.
            int x;
        """), [(1, 1, "comment.history")])


class Markers(LintCase):
    rules = ["comment.marker"]

    def test_paired(self):
        self.clean(code("""
            // BEGIN FreeBSD sys/dev/usb/usb.h
            // The descriptor's types.
            #define UDESC_DEVICE 0x01
            // END
        """))

    def test_unpaired(self):
        self.check(code("""
            // BEGIN FreeBSD sys/dev/usb/usb.h
            #define UDESC_DEVICE 0x01
        """), [(1, 1, "comment.marker")])

    def test_trailing_marker(self):
        self.check("int x; // BEGIN FreeBSD usb.h\n// END\n", [(1, 8, "comment.marker")])


class CommentAdditions(LintCase):
    rules = ["comment.*"]

    def test_tags(self):
        self.clean(code("""
            // SPDX-License-Identifier: 0BSD
            // Copyright (C) 2026 Example Author
            // The controller ignores writes for 2 ms after a reset.
            void f(int x) {
                switch (x) {
                    case 1: {
                        f(2);
                    }
                    // FALLTHROUGH
                    default: {
                        break;
                    }
                }
            }
        """))

    def test_trailing_groups(self):
        self.check(code("""
            struct usb_setup_packet {
                unsigned char request_type; // bmRequestType
                unsigned char request; // bRequest
                unsigned short length; // wLength, the most bytes that the data stage transfers
            };
        """), [(2, 33, "comment.trailing-group"), (3, 28, "comment.trailing-group"),
               (4, 80, "comment.width")])
        self.clean(code("""
            struct usb_setup_packet {
                // bmRequestType
                unsigned char request_type;
                // bRequest
                unsigned char request;
                // wLength, the most bytes that the data stage transfers
                unsigned short length;
            };
        """))

    def test_separate_runs(self):
        self.check(code("""
            void f(void) {
                g(); // Short.
            }

            void h(void) {
                g(); // A trailing comment that is long enough to run past the comment width.
            }
        """), [(6, 80, "comment.width")])

    def test_elif_comments_follow_the_rules(self):
        self.check("#if A\nint x;\n#elif B // not a sentence\nint y;\n#endif\n",
                   [(3, 9, "comment.short")])


class Spdx(LintCase):
    rules = ["comment.spdx", "comment.license-header"]

    def test_header(self):
        self.clean(code("""
            // SPDX-License-Identifier: BSD-2-Clause AND ISC
            //
            // Copyright (C) 2026 Example Author
            //
            // Redistribution and use in source and binary forms, with or without
            // modification, are permitted.

            int x;
        """))

    def test_copyright_line_straight_below(self):
        self.clean(code("""
            // SPDX-License-Identifier: GPL-2.0-only
            // Copyright (C) 2026 Example Author
            int x;
        """))

    def test_second_identifier(self):
        self.check(code("""
            // SPDX-License-Identifier: BSD-2-Clause
            //
            // Copyright (C) 2026 Example Author

            // Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
            //
            // SPDX-License-Identifier: ISC
            //
            // Copyright (c) 2010 Another Author

            int x;
        """), [(7, 4, "comment.spdx")])

    def test_identifier_below_the_top(self):
        self.check(code("""
            #include <stdint.h>

            // SPDX-License-Identifier: MIT
            int x;
        """), [(3, 4, "comment.spdx")])

    def test_blank_line_splits_the_header(self):
        self.check(code("""
            // SPDX-License-Identifier: BSD-2-Clause

            // Copyright (C) 2026 Example Author
            //
            // Redistribution and use in source and binary forms, with or without
            // modification, are permitted.

            int x;
        """), [(2, 1, "comment.license-header")])

    def test_block_comment_header(self):
        self.clean(code("""
            /* SPDX-License-Identifier: 0BSD
             *
             * Copyright (c) 2026 Example Author
             */
            int x;
        """))

    def test_block_comment_header_in_two_comments(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD */

            /* Copyright (c) 2026 Example Author */
            int x;
        """), [(3, 1, "comment.license-header")])

    def test_block_comment_header_in_two_comments_without_a_blank_line(self):
        self.check(code("""
            /* SPDX-License-Identifier: 0BSD */
            /* Copyright (c) 2026 Example Author */
            int x;
        """), [(2, 1, "comment.license-header")])

    def test_block_comment_identifier_alone_and_a_notice(self):
        # A notice of derived code, which a sentence opens, is no part of
        # the header.
        self.clean(code("""
            /* SPDX-License-Identifier: 0BSD AND ISC */

            /* Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
             *
             * Copyright (c) 2010 Another Author
             */
            int x;
        """))

    def test_description_below_a_lone_identifier(self):
        self.clean(code("""
            // SPDX-License-Identifier: MIT

            // The serial driver's ring buffer.
            int x;
        """))

    def test_assembly(self):
        self.check(code("""
            // SPDX-License-Identifier: MIT
            .section .text
            // SPDX-License-Identifier: ISC
        """), [(3, 4, "comment.spdx")], path="src/t.S")

    def test_document_quotes_one(self):
        self.clean(code("""
            # Notices

            ```text
            SPDX-License-Identifier: BSD-2-Clause

            Copyright (c) 2008 Example Author
            ```
        """), path="NOTICES.md")

    def test_document_quotes_two(self):
        self.check(code("""
            # Notices

            ```text
            SPDX-License-Identifier: BSD-2-Clause
            ```

            ```text
            SPDX-License-Identifier: ISC
            ```
        """), [(8, 1, "comment.spdx")], path="NOTICES.md")
