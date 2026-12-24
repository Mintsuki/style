from helpers import LintCase, code

WRAP = ["wrap.*", "layout.indent", "macro.layout", "space.trailing-comma"]


def narrow(width):
    """A configuration whose code width makes a shortened example too long
    for one line, as the guide asks its readers to assume."""
    return {"limits": {"code": width}}


def fn(text, header="void f(void) {"):
    lines = code(text).splitlines()
    return header + "\n" + "".join("    " + ln + "\n" if ln else "\n" for ln in lines) + "}\n"


class Indentation(LintCase):
    rules = ["layout.indent"]

    def test_good_nesting(self):
        self.clean(code("""
            void f(int x) {
                if (x) {
                    for (;;) {
                        g();
                    }
                } else {
                    h();
                }
                switch (x) {
                    case 1: {
                        g();
                        break;
                    }
                    default: {
                        break;
                    }
                }
            done:
                return;
            }
        """))

    def test_two_space_indent(self):
        self.check(code("""
            void f(void) {
              g();
            }
        """), [(2, 3, "layout.indent")])

    def test_closing_brace(self):
        self.check(code("""
            void f(int x) {
                if (x) {
                    g();
                  }
            }
        """), [(4, 7, "layout.indent")])

    def test_indented_label(self):
        self.check(code("""
            void f(void) {
                g();
                done:
                return;
            }
        """), [(3, 5, "layout.indent")])

    def test_struct_members(self):
        self.check(code("""
            struct point {
                int x;
                  int y;
            };
        """), [(3, 7, "layout.indent")])

    def test_extern_c_block(self):
        self.clean(code("""
            #ifdef __cplusplus
            extern "C" {
            #endif

            void f(void);

            #ifdef __cplusplus
            }
            #endif
        """), path="src/t.h")

    def test_inactive_branch(self):
        self.check(code("""
            void f(void) {
            #if defined(NEVER_DEFINED)
                g();
            #else
                  h();
            #endif
            }
        """), [(5, 7, "layout.indent")])


class Hanging(LintCase):
    rules = WRAP

    def test_guide_condition(self):
        self.clean(fn("""
            if (whatever && whatever_else
             && whatever_else_2) {
                g();
            }
            if (csm.compat16->table_length
             >= offsetof(struct csm_compat16_table, boot_order_pointer)) {
                g();
            }
        """), config=narrow(70))

    def test_guide_initialisers(self):
        self.clean(fn("""
            bool changed = old != new_value || flags_changed
                        || size_changed;
            const char *name = kind == KIND_BLOCK_DEVICE
                             ? "block device"
                             : "character device";
            size_t total = (header_size + entry_size)
                         * entry_count;
        """), config=narrow(60))

    def test_guide_assignment(self):
        self.clean(fn("""
            mask |= enabled_bits << ENABLE_SHIFT
                  | (pending & PENDING_MASK) << PENDING_SHIFT;
        """), config=narrow(60))

    def test_guide_parts(self):
        self.clean(fn("""
            size_t total = header_size
                         + entry_count
                             * sizeof(struct table_entry);
            if (device != NULL
             && (device->flags & DEVICE_PRESENT_MASK)
                 == DEVICE_PRESENT_VALUE) {
                g();
            }
        """), config=narrow(55))

    def test_guide_groups(self):
        self.clean(fn("""
            uint8_t status = (uint8_t)(output_level | null_count_flag
                                     | access_mode << ACCESS_SHIFT);
            bool usable = enabled
                       && (first_condition
                        || second_condition);
        """), config=narrow(64))

    def test_guide_item_hangs_left(self):
        self.clean(fn("""
            size_t sizes[] = {
                (count != 0 ? count : 1)
              * sizeof(struct item),
                sizeof(struct header)
            };
        """), config=narrow(40))

    def test_misaligned_hang(self):
        self.check(fn("""
            if (whatever && whatever_else
                && whatever_else_2) {
                g();
            }
        """), [(3, 9, "wrap.hang")], config=narrow(40))

    def test_part_not_indented(self):
        self.check(fn("""
            size_t total = header_size
                         + entry_count
                         * sizeof(struct table_entry);
        """), [(4, 18, "wrap.hang")], config=narrow(50))

    def test_flat_nested_chain(self):
        self.check(fn("""
            const char *name = error != NULL
                             ? error->name
                             : warning != NULL
                             ? warning->name
                             : "none";
        """), [(4, 24, "wrap.ternary-nested"), (5, 22, "wrap.hang"), (6, 22, "wrap.hang")],
                   config=narrow(40))

    def test_break_after_operator(self):
        self.check(fn("""
            if (whatever && whatever_else &&
                whatever_else_2) {
                g();
            }
        """), [(3, 9, "wrap.break")], config=narrow(40))

    def test_break_after_assignment(self):
        self.check(fn("""
            uint32_t value =
                compute(a, b);
        """), [(3, 9, "wrap.break")], config=narrow(30))


class Packing(LintCase):
    rules = WRAP

    def test_guide_packing(self):
        self.clean(fn("""
            bool usable = region_count != 0
                       && region_base_address + region_size_in_bytes * region_count <= physical_memory_limit;
            size_t total_size = header_size
                              + compute_payload_size(descriptor, descriptor_count, alignment_in_bytes);
        """))

    def test_unpacked(self):
        self.check(fn("""
            bool usable = first_condition_value
                       && second_condition_value
                       && a_third_condition_that_is_long_enough_to_need_a_line_of_its_own_here;
        """), [(3, 16, "wrap.pack")])

    def test_fits_may_break_earlier(self):
        self.clean(fn("""
            bool usable = first
                       && second
                       && third;
        """))

    def test_terms_unevenly_spread(self):
        self.check(code("""
            #if __has_builtin(__builtin_stdc_leading_zeros) && __has_builtin(__builtin_stdc_leading_ones) \\
             && __has_builtin(__builtin_stdc_first_leading_zero) \\
             && __has_builtin(__builtin_stdc_first_leading_one)
            #endif
        """), [(2, 2, "wrap.pack")])

    def test_one_term_to_each_line(self):
        self.clean(code("""
            #if __has_builtin(__builtin_stdc_leading_zeros) \\
             && __has_builtin(__builtin_stdc_leading_ones) \\
             && __has_builtin(__builtin_stdc_first_leading_zero) \\
             && __has_builtin(__builtin_stdc_first_leading_one)
            #endif
        """))

    def test_two_terms_to_each_line(self):
        self.clean(code("""
            #if defined(__x86_64__) || defined(__aarch64__) \\
             || defined(__powerpc64__) || defined(__riscv) \\
             || defined(__loongarch64)
            #endif
        """), config=narrow(52))

    def test_fewer_terms_than_fit(self):
        self.check(code("""
            #if defined(__x86_64__) \\
             || defined(__aarch64__) \\
             || defined(__powerpc64__)
            #endif
        """), [(2, 2, "wrap.pack")], config=narrow(52))

    def test_terms_unevenly_spread_in_code(self):
        self.check(fn("""
            bool usable = first_condition && second_condition
                       && third_condition_that_is_rather_long_indeed
                       && fourth && fifth;
        """), [(3, 16, "wrap.pack")], config=narrow(60))

    def test_terms_evenly_spread_in_code(self):
        self.clean(fn("""
            bool usable = first_condition && second_condition
                       && third_condition && fourth_condition
                       && fifth;
        """), config=narrow(60))

    def test_break_inside_part_that_fits(self):
        self.check(fn("""
            bool usable = enabled_and_ready_to_take_part_in_the_transfers_that_follow
                       || first_value
                          + second_value == third_value;
        """), [(4, 19, "wrap.loosest")])


class Ternaries(LintCase):
    rules = WRAP

    def test_breaks_before_only_one(self):
        self.check(fn("""
            const char *name = kind == KIND_BLOCK_DEVICE ? "block device"
                             : "character device";
        """), [(2, 50, "wrap.ternary-break")], config=narrow(66))

    def test_nested_in_middle_branch(self):
        self.check(fn("""
            x = a ? (b ? c : d) : e;
        """), [(2, 14, "wrap.ternary-nested")])

    def test_chain_in_last_branch(self):
        self.check(fn("""
            x = a ? b : c ? d : e;
        """), [(2, 17, "wrap.ternary-nested")])

    def test_nested_at_any_depth(self):
        self.check(fn("""
            x = a ? f(b ? c : d) : e;
            y = (a ? b : c) ? d : e;
        """), [(2, 15, "wrap.ternary-nested"), (3, 10, "wrap.ternary-nested")])

    def test_chain_of_constants(self):
        self.check(fn("""
            const char *name = kind == KIND_A
                             ? "a"
                             : kind == KIND_B
                                 ? "b"
                                 : kind == KIND_C
                                     ? "c"
                                     : "d";
        """), [(2, 24, "wrap.ternary-switch")], config=narrow(40))

    def test_two_constants(self):
        self.check(fn("""
            const char *name = kind == A
                             ? "a"
                             : kind == B
                                 ? "b"
                                 : "c";
        """), [(2, 24, "wrap.ternary-switch")], config=narrow(34))

    def test_chain_that_fits(self):
        self.check(fn("""
            const char *name = kind == A ? "a" : kind == B ? "b" : "c";
        """), [(2, 24, "wrap.ternary-switch")])

    def test_chain_of_different_values(self):
        self.check(fn("""
            const char *name = error != NULL
                             ? error->name
                             : warning != NULL
                                 ? warning->name
                                 : "none";
        """), [(4, 24, "wrap.ternary-nested")], config=narrow(40))

    def test_ternary_among_arguments(self):
        self.check(fn("""
            status = submit(
                controller, request_is_urgent
                          ? REQUEST_FLAG_URGENT
                          : REQUEST_FLAG_NONE, timeout
            );
        """), [(3, 21, "wrap.ternary-in-call")], config=narrow(50))


class Declarations(LintCase):
    rules = ["wrap.*"]

    def test_break_after_type(self):
        self.clean(code("""
            struct protocol {
                register_connect_complete_callback
                    register_link_connect_complete_callback;
            };
        """), config=narrow(60))

    def test_break_after_type_with_unbreakable_initialiser(self):
        self.clean(fn("""
            register_connect_complete_callback
                register_link_connect_complete_callback = (handler);
        """), config=narrow(60))

    def test_break_after_type_with_breakable_initialiser(self):
        self.check(fn("""
            register_connect_complete_callback
                register_link_connect_complete_callback = make_handler(a, b);
        """), [(3, 9, "wrap.break")], config=narrow(60))

    def test_break_after_type_that_fits(self):
        self.check(code("""
            struct protocol {
                connect_callback
                    connect;
            };
        """), [(3, 9, "wrap.declaration")], config=narrow(60))

    def test_break_after_type_misplaced(self):
        self.check(code("""
            struct protocol {
                register_connect_complete_callback
                register_link_connect_complete_callback;
            };
        """), [(3, 5, "wrap.declaration")], config=narrow(60))

    def test_declarators_after_a_comma(self):
        self.clean(code("""
            struct context {
                uint64_t r1, r2, r3, r4, r5, r6, r7, r8,
                         r9, r10, r11;
            };
        """), config=narrow(46))

    def test_declarators_misaligned(self):
        self.check(code("""
            struct context {
                uint64_t r1, r2, r3, r4, r5, r6, r7, r8,
                    r9, r10, r11;
            };
        """), [(3, 9, "wrap.declaration")], config=narrow(46))

    def test_declarators_packed(self):
        self.check(code("""
            struct context {
                uint64_t r1, r2, r3, r4,
                         r5, r6, r7;
            };
        """), [(3, 14, "wrap.declaration")], config=narrow(50))

    def test_declarators_unevenly_spread(self):
        self.check(code("""
            struct context {
                uint64_t r1, r2, r3,
                         r4, r5,
                         r6, r7, r8;
            };
        """), [(3, 14, "wrap.declaration")], config=narrow(30))


class Calls(LintCase):
    rules = WRAP

    def test_guide_calls(self):
        self.clean(fn("""
            int status = some_function(
                first_argument, second_argument,
                third_argument
            );
            size_t size = (count != 0 ? count : 1)
                        * sizeof(struct item);
            status = copy_items(destination, size);
        """), config=narrow(45))

    def test_guide_signature(self):
        self.clean(code("""
            static bool map_range(
                struct address_space *space,
                uintptr_t virtual_address,
                size_t length
            ) {
                return true;
            }
        """), config=narrow(75))

    def test_packed_signature(self):
        self.check(code("""
            static bool map_range(
                struct address_space *space, uintptr_t virtual_address, size_t length
            ) {
                return true;
            }
        """), [(2, 34, "wrap.call-layout")], config=narrow(75))

    def test_call_that_fits(self):
        self.check(fn("""
            int status = some_function(
                first_argument, second_argument
            );
        """), [(2, 18, "wrap.call-fits")])

    def test_signature_that_fits(self):
        # Wrapping it all the same is its author's judgement.
        self.clean(code("""
            static bool map_range(
                struct address_space *space,
                size_t length
            ) {
                return true;
            }
        """))

    def test_not_broken_after_paren(self):
        self.check(fn("""
            int status = some_function(first_argument,
                                       second_argument);
        """), [(2, 32, "wrap.call-layout"), (3, 47, "wrap.call-layout")], config=narrow(50))

    def test_arguments_unevenly_spread(self):
        self.check(fn("""
            int status = some_function(
                first_argument,
                second_argument, third_argument
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_arguments_evenly_spread(self):
        self.clean(fn("""
            int status = some_function(
                first_argument, second_argument, third_argument,
                fourth_argument, fifth_argument, sixth_argument,
                seventh_argument
            );
        """), config=narrow(60))

    def test_fewer_arguments_than_fit(self):
        self.check(fn("""
            int status = some_function(
                first_argument, second_argument,
                third_argument, fourth_argument,
                fifth_argument, sixth_argument
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(60))

    def test_arguments_indent(self):
        self.check(fn("""
            int status = some_function(
                    first_argument, second_argument
            );
        """), [(3, 13, "wrap.call-layout")], config=narrow(50))

    def test_unpacked_arguments(self):
        self.check(fn("""
            int status = some_function(
                first_argument,
                second_argument
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_closing_paren(self):
        self.check(fn("""
            int status = some_function(
                first_argument, second_argument
                );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_call_in_header(self):
        self.check(fn("""
            if (submit_request(
                controller, request
            ) == 0) {
                g();
            }
        """), [(2, 9, "wrap.call-in-header"), (2, 9, "wrap.call-in-expression")],
            config=narrow(30))

    def test_call_in_expression(self):
        self.check(fn("""
            return submit_request(
                controller, request, REQUEST_FLAG_WAIT | REQUEST_FLAG_RETRY, timeout
            ) == STATUS_OK;
        """), [(2, 12, "wrap.call-in-expression")], config=narrow(80))

    def test_guide_call_on_continuation_line(self):
        self.clean(fn("""
            bool placed = slot_cpu != NULL
                       || place_in_slot(
                              &slot, target_processor, PLACE_FLAG_EXCLUSIVE
                          );

            bool failed = acpi
                       && !copy_rsdp(
                              low_base, image_base, image_size, rsdp
                          );
        """), config=narrow(60))

    def test_call_after_unary_operator(self):
        self.clean(fn("""
            bool rsdp_failed = acpi
                            && !csm_copy_rsdp(
                                   layout_low(base), base, image_size, rsdp
                               );
        """), config=narrow(60))

    def test_call_after_unary_operator_from_name(self):
        self.check(fn("""
            bool rsdp_failed = acpi
                            && !csm_copy_rsdp(
                                    layout_low(base), base, image_size, rsdp
                                );
        """), [(4, 29, "wrap.call-layout"), (5, 25, "wrap.call-layout")], config=narrow(60))

    def test_call_on_continuation_line_misindented(self):
        self.check(fn("""
            bool placed = slot_cpu != NULL
                       || place_in_slot(
                &slot, target_processor, PLACE_FLAG_EXCLUSIVE
            );
        """), [(4, 9, "wrap.call-layout"), (5, 5, "wrap.call-layout")], config=narrow(60))


class Subscripts(LintCase):
    rules = WRAP

    def test_guide_subscript(self):
        self.clean(fn("""
            uint8_t glyph = planes[FONT_PLANE][
                (font_base(attribute) + character * FONT_STRIDE + row) & PLANE_MASK
            ];
        """), config=narrow(80))

    def test_broken_inside(self):
        self.check(fn("""
            uint8_t glyph = planes[FONT_PLANE][(font_base(attribute) + character * FONT_STRIDE
                                              + row) & PLANE_MASK];
        """), [(2, 40, "wrap.subscript"), (3, 58, "wrap.subscript")], config=narrow(82))


class StatementArguments(LintCase):
    rules = WRAP

    def test_guide_example(self):
        self.clean(code("""
            DEFINE_ROUTINE(
                exchange_4, uint32_t, (volatile void *ptr, uint32_t value), (ptr, value),
                uint32_t old = load_4(ptr);
                store_4(ptr, value);
                return old;
            )
        """), config=narrow(80))

    def test_statements_share_a_line(self):
        self.check(code("""
            DEFINE_ROUTINE(
                exchange_4, uint32_t, (volatile void *ptr, uint32_t value), (ptr, value),
                uint32_t old = load_4(ptr); store_4(ptr, value);
                return old;
            )
        """), [(3, 33, "wrap.statement-argument")], config=narrow(80))


class Strings(LintCase):
    rules = WRAP

    def test_guide_split(self):
        self.clean(fn("""
            const char *message = "the controller did not answer before the timeout, "
                                  "retrying with a slower clock";
        """), config=narrow(80))

    def test_misaligned_pieces(self):
        self.check(fn("""
            const char *message = "the controller did not answer before the timeout, "
                "retrying with a slower clock";
        """), [(3, 9, "wrap.string")], config=narrow(80))

    def test_space_starts_later_piece(self):
        self.check(fn("""
            const char *message = "the controller did not answer before the timeout,"
                                  " retrying with a slower clock";
        """), [(3, 27, "wrap.string")], config=narrow(80))

    def test_split_inside_word(self):
        self.check(fn("""
            const char *message = "the controller did not answer before the time"
                                  "out, retrying with a slower clock";
        """), [(3, 27, "wrap.string")], config=narrow(76))

    def test_pieces_that_fit(self):
        self.check(fn("""
            const char *message = "the controller did not answer, "
                                  "retrying";
        """), [(3, 27, "wrap.string")])

    def test_adjacent_on_one_line(self):
        self.check(fn("""
            const char *message = "the controller " "did not answer";
        """), [(2, 45, "wrap.string")])

    def test_macro_piece(self):
        self.clean(fn("""
            printf("%" PRIu64 " bytes\\n", size);
        """))

    def test_guide_display_lines(self):
        self.clean(fn("""
            printf(
                "usage: convert [-v] input output\\n"
                "  -v  describe each step\\n"
            );
        """), config=narrow(45))

    def test_display_lines_sharing_a_line(self):
        self.check(fn("""
            printf("usage: convert [-v] input output\\n" "  -v  describe each step\\n");
        """), [(2, 49, "wrap.display-line")])

    def test_two_display_lines_in_one_literal(self):
        self.check(fn("""
            printf("usage: convert [-v] input output\\n  -v  describe each step\\n");
        """), [(2, 12, "wrap.display-line")])

    def test_guide_display_lines_ending_in_a_prompt(self):
        self.clean(fn("""
            printf(
                "the disk is full\\n"
                "continue anyway? "
            );
        """))

    def test_prompt_sharing_a_line(self):
        self.check(fn("""
            printf("the disk is full\\n" "continue anyway? ");
        """), [(2, 33, "wrap.display-line")])

    def test_piece_without_newline_before_the_last(self):
        self.check(fn("""
            const char *message = "the disk is full, "
                                  "continue anyway?\\n";
        """), [(3, 27, "wrap.string")])


class AttributeLines(LintCase):
    rules = WRAP

    def test_guide_attribute_line(self):
        self.clean(code("""
            __attribute__((used, section(".limine_requests")))
            static volatile uint64_t limine_base_revision[] = LIMINE_BASE_REVISION(6);
        """))

    def test_attribute_line_above_an_initialiser(self):
        self.clean(code("""
            __attribute__((used, section(".limine_requests")))
            static volatile struct limine_framebuffer_request framebuffer_request = {
                .id = LIMINE_FRAMEBUFFER_REQUEST_ID,
                .revision = 0
            };
        """))

    def test_attribute_line_above_a_function(self):
        self.clean(code("""
            __attribute__((format(printf, 2, 3)))
            static void log_line(struct log_buffer *buffer, const char *format, ...) {
                (void)buffer;
            }
        """))

    def test_attributes_that_fit(self):
        self.check(code("""
            __attribute__((used))
            static int counter;
        """), [(2, 1, "wrap.break")])

    def test_misaligned_declaration_below_attributes(self):
        self.check(code("""
            __attribute__((used, section(".limine_requests")))
                static volatile uint64_t limine_base_revision[] = LIMINE_BASE_REVISION(6);
        """), [(2, 5, "layout.indent")])


class Lists(LintCase):
    rules = WRAP

    def test_guide_table(self):
        self.clean(code("""
            static const struct mass_storage_quirk quirks[] = {
                // Shuttle eUSB.
                {
                    0x04e6, 0x0001, 0x0000, 0xffff,
                    MQ_WIRE_CBI | MQ_CMD_ATAPI | MQ_NO_TEST_UNIT_READY | MQ_NO_START_STOP | MQ_SHUTTLE_INIT
                },
                // Century EX35QUAT.
                {
                    0x07f7, 0x011e, 0x0000, 0xffff,
                    MQ_WIRE_BBB | MQ_CMD_SCSI | MQ_NO_START_STOP | MQ_IGNORE_RESIDUE
                }
            };
        """))

    def test_item_that_fits(self):
        self.check(code("""
            static const struct quirk quirks[] = {
                {
                    0x04e6, 0x0001
                }
            };
        """), [(2, 5, "wrap.list-item")])

    def test_rows_break_alike(self):
        self.clean(code("""
            static const struct quirk quirks[] = {
                {
                    0x04e6, 0x0001
                },
                {
                    0x07f7, 0x011e, 0x0000, 0xffff,
                    MQ_WIRE_CBI | MQ_CMD_ATAPI | MQ_NO_TEST_UNIT_READY | MQ_NO_START_STOP | MQ_SHUTTLE_INIT
                }
            };
        """))

    def test_rows_that_all_fit(self):
        self.check(code("""
            static const struct quirk quirks[] = {
                { 0x04e6, 0x0001 },
                {
                    0x07f7, 0x011e
                }
            };
        """), [(3, 5, "wrap.list-item")])

    def test_one_row_breaks_so_all_do(self):
        self.check(code("""
            static const struct quirk quirks[] = {
                { 0x04e6, 0x0001 },
                {
                    0x07f7, 0x011e, 0x0000, 0xffff,
                    MQ_WIRE_CBI | MQ_CMD_ATAPI | MQ_NO_TEST_UNIT_READY | MQ_NO_START_STOP | MQ_SHUTTLE_INIT
                }
            };
        """), [(2, 5, "wrap.list-item")])

    def test_declarations_in_a_row_break_alike(self):
        self.check(code("""
            static const uint8_t vendor_ids[] = { 0x04, 0x07, 0x0a };
            static const uint8_t device_ids[] = {
                0x01, 0x04
            };
        """), [(1, 37, "wrap.declaration-lists")])

    def test_declarations_in_a_row_with_a_comment_between(self):
        self.check(code("""
            static const uint8_t device_ids[] = {
                0x01, 0x04
            };
            // The vendors.
            static const uint8_t vendor_ids[] = { 0x04, 0x07, 0x0a };
        """), [(5, 37, "wrap.declaration-lists")])

    def test_declarations_in_a_row_in_a_block(self):
        self.check(code("""
            void f(void) {
                static const uint8_t vendor_ids[] = { 0x04, 0x07, 0x0a };
                static const uint8_t device_ids[] = {
                    0x01, 0x04
                };
            }
        """), [(2, 41, "wrap.declaration-lists")])

    def test_declarations_in_a_row_that_break_alike(self):
        self.clean(code("""
            static const uint8_t vendor_ids[] = {
                0x04, 0x07, 0x0a
            };
            static const uint8_t device_ids[] = {
                0x01, 0x04
            };
            static const uint8_t flags[] = { 0x01 }, masks[] = { 0x02 };
        """))

    def test_declarations_apart(self):
        self.clean(code("""
            static const uint8_t vendor_ids[] = { 0x04, 0x07, 0x0a };

            static const uint8_t device_ids[] = {
                0x01, 0x04
            };
            static const uint16_t product_ids[] = { 0x04, 0x07, 0x0a };
            static int count;
            static const uint8_t class_ids[] = { 0x04, 0x07, 0x0a };
        """))

    def test_trailing_comma(self):
        self.check(code("""
            static const int table[] = {
                1,
                2,
            };
        """), [(3, 6, "space.trailing-comma")])

    def test_items_indent(self):
        self.check(code("""
            static const int table[] = {
              1, 2
            };
        """), [(2, 3, "layout.indent")])


class TernaryBranches(LintCase):
    rules = WRAP

    def test_branch_breaks(self):
        self.check(fn("""
            bool skip = mode != BY_NAME
                      ? (mask & bit) != 0
                      : number == 0
                         && product != NULL;
        """), [(4, 17, "wrap.ternary-branch")], config=narrow(40))

    def test_branches_whole(self):
        self.clean(fn("""
            bool skip = mode != BY_NAME
                      ? (mask & bit) != 0
                      : number == 0;
        """), config=narrow(40))

    def test_branch_left_out(self):
        self.clean(fn("""
            name = given ?: "none";
        """), config=narrow(40))

    def test_branch_breaks_with_the_other_left_out(self):
        self.check(fn("""
            bool skip = by_name ?: number == 0
                                    && product != NULL;
        """), [(2, 28, "wrap.ternary-branch")], config=narrow(40))


class ArgumentBreaks(LintCase):
    rules = WRAP

    def test_breaking_argument_with_arguments_after_it(self):
        # It leaves the arguments a line each, so it goes into a local.
        self.check(fn("""
            setup_request(
                net,
                REQ_OUT,
                FILTER_DIRECTED | FILTER_BROADCAST
              | FILTER_ALL_MULTICAST,
                0
            );
        """), [(5, 9, "wrap.argument-break")], config=narrow(40))

    def test_breaking_last_argument(self):
        # The last argument breaks no more than any other.
        self.check(fn("""
            hc_write32(
                hc, off,
                (hc_read32(hc, off) & ~MASK)
              | ENABLE_BIT
            );
        """), [(4, 9, "wrap.argument-break")], config=narrow(40))

    def test_string_among_arguments(self):
        self.clean(fn("""
            log_printf(
                LOG_LEVEL_WARNING,
                "the controller did not answer before the timeout, "
                "retrying with a slower clock",
                attempts
            );
        """), config=narrow(60))


class StringArguments(LintCase):
    rules = WRAP

    def test_guide_strings(self):
        self.clean(fn("""
            log_printf(
                LOG_LEVEL_WARNING,
                "the controller did not answer before the timeout, "
                "retrying with a slower clock"
            );
            log_error(
                "error: %s\\n"
                "hint: %s\\n",
                error, hint
            );
        """), config=narrow(60))

    def test_arguments_sharing_the_strings_lines(self):
        self.check(fn("""
            log_printf(
                LOG_LEVEL_WARNING, "the controller did not answer before the timeout, "
                                   "retrying with a slower clock"
            );
            log_error(
                "error: %s\\n"
                "hint: %s\\n", error, hint
            );
        """), [(3, 28, "wrap.string-argument"), (8, 23, "wrap.string-argument")],
                   config=narrow(80))

    def test_string_filling_its_line(self):
        # A string that leaves no room on its line for the argument after it
        # takes the line alone, as one over several lines does, and the
        # arguments after it spread evenly among themselves.
        self.clean(fn("""
            log_info(
                "interface %u has no usable address, using %02x:%02x:%02x",
                interface, mac[0], mac[1], mac[2]
            );
        """), config=narrow(70))

    def test_string_filling_its_line_then_uneven_arguments(self):
        self.check(fn("""
            log_info(
                "interface %u has no usable address, using %02x:%02x:%02x",
                interface,
                mac[0], mac[1], mac[2]
            );
        """), [(5, 9, "wrap.call-layout")], config=narrow(70))

    def test_string_filling_its_line_then_spread_out_arguments(self):
        # The arguments after it take the most that fit on every line, so
        # spreading them out a line each is reported.
        self.check(fn("""
            log_info(
                "interface %u has no usable address, using %02x:%02x:%02x",
                interface,
                mac[0],
                mac[1],
                mac[2]
            );
        """), [(5, 9, "wrap.call-layout")], config=narrow(70))

    def test_string_with_room_counts(self):
        # One that leaves room for the next argument, and is no format
        # string, counts as any other.
        self.check(fn("""
            log_line(
                "the interface is ready",
                interface, speed
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_newline_is_no_template(self):
        # Only literals that end their instruction with \n\t are a template's.
        self.check(fn("""
            log_line(
                "the interface is ready\\n",
                interface, speed
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_format_string_ends_its_line(self):
        self.clean(fn("""
            log_info(
                "interface %u is ready",
                interface, speed
            );
        """), config=narrow(50))
        self.check(fn("""
            log_info(
                "interface %u is ready", interface,
                speed
            );
        """), [(3, 34, "wrap.format-string")], config=narrow(50))

    def test_arguments_before_a_format_string(self):
        self.clean(fn("""
            log_printf(
                LOG_INFO, "interface %u is ready at %u Mb/s",
                interface, speed
            );
        """), config=narrow(60))

    def test_scanf_format_string(self):
        self.check(fn("""
            int count = sscanf(
                text, "%d %d", &first,
                &second
            );
        """), [(3, 24, "wrap.format-string")], config=narrow(40))

    def test_format_string_of_inttypes_macros(self):
        self.check(fn("""
            printf(
                "value %" PRIx64 "\\n", value,
                other_value, third_value
            );
        """), [(3, 32, "wrap.format-string")], config=narrow(50))

    def test_percent_in_prose_is_no_conversion(self):
        self.check(fn("""
            log_line(
                "100% done, 0% left",
                interface, speed
            );
        """), [(4, 9, "wrap.call-layout")], config=narrow(50))

    def test_template_pieces_keep_their_lines(self):
        self.clean(fn("""
            ASM_ROUTINE(
                "pushq %rbp\\n\\t",
                "movq %rsp, %rbp\\n\\t",
                "ret"
            );
        """), config=narrow(60))


class ForHeaders(LintCase):
    rules = WRAP

    def test_guide_for(self):
        self.clean(fn("""
            for (size_t page = first_address / PAGE_SIZE;
                 page <= (first_address + bytes - 1) / PAGE_SIZE;
                 page++) {
                g();
            }
            for (size_t i = first_index + second_offset
                          + third_offset;
                 i < count;
                 i++) {
                g();
            }
        """), config=narrow(68))

    def test_uneven(self):
        # Once one part has a line of its own, each has one.
        self.check(fn("""
            for (size_t page = first_address / PAGE_SIZE;
                 page <= (first_address + bytes - 1) / PAGE_SIZE; page++) {
                g();
            }
            for (size_t i = first_index + second_offset
                          + third_offset; i < count; i++) {
                g();
            }
        """), [(3, 10, "wrap.for-header"), (7, 35, "wrap.for-header")], config=narrow(68))

    def test_the_last_line_takes_those_left_over(self):
        self.clean(fn("""
            for (size_t page = first_address / PAGE_SIZE; page <= last_page;
                 page++) {
                g();
            }
        """), config=narrow(68))

    def test_the_most_that_fit_on_every_line(self):
        self.check(fn("""
            for (size_t page = first_address / PAGE_SIZE;
                 page <= last_page;
                 page++) {
                g();
            }
        """), [(3, 10, "wrap.for-header")], config=narrow(68))

    def test_misaligned(self):
        self.check(fn("""
            for (size_t page = first_address / PAGE_SIZE;
                page <= (first_address + bytes - 1) / PAGE_SIZE;
                page++) {
                g();
            }
        """), [(3, 9, "wrap.for-header"), (4, 9, "wrap.for-header")], config=narrow(68))


class Macros(LintCase):
    rules = WRAP

    def test_wrapped_parameters(self):
        self.clean(code("""
            #if defined(__GNUC__)
            #   define FOO_EXCHANGE( \\
                    object, \\
                    expected, \\
                    desired \\
                ) __extension__ ({ \\
                    __typeof__(object) FOO_EXCHANGE_object = (object); \\
                    FOO_EXCHANGE_object; \\
                })
            #endif
        """))

    def test_wrapped_parameters_packed(self):
        self.check(code("""
            #define FOO_EXCHANGE( \\
                object, expected, desired \\
            ) do { \\
                g(object); \\
            } while (0)
        """), [(2, 13, "macro.layout")])

    def test_wrapped_parameters_not_broken_after_paren(self):
        self.check(code("""
            #define FOO_EXCHANGE(object, \\
                expected \\
            ) do { \\
                g(object); \\
            } while (0)
        """), [(1, 22, "macro.layout")])

    def test_wrapped_parameters_misaligned(self):
        self.check(code("""
            #define FOO_EXCHANGE( \\
                  object, \\
                  expected \\
                ) do { \\
                g(object); \\
            } while (0)
        """), [(2, 7, "macro.layout")])

    def test_wrapped_parameters_body_on_its_own_line(self):
        self.check(code("""
            #define FOO_EXCHANGE( \\
                object, \\
                expected \\
            ) \\
            do { \\
                g(object); \\
            } while (0)
        """), [(5, 1, "macro.layout")])

    def test_extension_statement_expression(self):
        self.clean(code("""
            #if defined(__GNUC__)
            #   define FOO_MIN(a, b) __extension__ ({ \\
                    __typeof__(a) FOO_MIN_a = (a); \\
                    __typeof__(b) FOO_MIN_b = (b); \\
                    FOO_MIN_a < FOO_MIN_b ? FOO_MIN_a : FOO_MIN_b; \\
                })
            #endif
        """))

    def test_extension_statement_expression_misindented(self):
        self.check(code("""
            #define FOO_MIN(a, b) __extension__ ({ \\
                    __typeof__(a) FOO_MIN_a = (a); \\
                FOO_MIN_a; \\
            })
        """), [(2, 9, "layout.indent")])

    def test_guide_macros(self):
        self.clean(code("""
            #define WRITE_REG(dev, offset, value) do { \\
                __auto_type WRITE_REG_dev = (dev); \\
                __auto_type WRITE_REG_offset = (offset); \\
                __auto_type WRITE_REG_value = (value); \\
                mmio_write32(WRITE_REG_dev->base + WRITE_REG_offset, WRITE_REG_value); \\
            } while (0)

            #define MIN(a, b) ({ \\
                __auto_type MIN_a = (a); \\
                __auto_type MIN_b = (b); \\
                MIN_a < MIN_b ? MIN_a : MIN_b; \\
            })

            #if defined(__GNUC__)
            #   define SWAP(a, b) do { \\
                    __auto_type SWAP_a = (a); \\
                    __auto_type SWAP_b = (b); \\
                    __auto_type SWAP_value = *SWAP_a; \\
                    *SWAP_a = *SWAP_b; \\
                    *SWAP_b = SWAP_value; \\
                } while (0)
            #endif
        """))

    def test_guide_long_macro(self):
        self.clean(code("""
            #define LIMB_COUNT(bits, power, words) \\
                (MAX_BITS(bits, 27 * (words)) + POWER_BITS(power) * 7 / 3)
        """), config=narrow(76))

    def test_do_on_next_line(self):
        self.check(code("""
            #define F(x) \\
                do { \\
                    g(x); \\
                } while (0)
        """), [(2, 5, "macro.layout")])

    def test_body_misindented(self):
        self.check(code("""
            #define F(x) do { \\
                    g(x); \\
            } while (0)
        """), [(2, 9, "layout.indent")])

    def test_nested_define_body(self):
        self.check(code("""
            #if defined(__GNUC__)
            #   define F(x) do { \\
                g(x); \\
            } while (0)
            #endif
        """), [(3, 5, "layout.indent"), (4, 1, "layout.indent")])

    def test_long_macro_body_on_define_line(self):
        self.check(code("""
            #define LIMB_COUNT(bits, power, words) (MAX_BITS((bits), 27 * (words)) \\
                + POWER_BITS(power, words) * 7 / 3)
        """), [(1, 40, "macro.layout")], config=narrow(76))

    def test_macro_that_fits(self):
        self.clean(code("""
            #define LIMB_COUNT(bits) \\
                ((bits) * 7 / 3)
            #define LIMB_WORDS(bits) ((bits) / 32)
        """))
