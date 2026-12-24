# C style rules

Exceptions to these rules can be made where there is a good rationale for them.
Code taken from a template keeps the template's form, unless that is broken or
has undefined behaviour.

The linter's configuration for a project (see `STYLE_LINT.md`) is kept out of
the project's tree by default, and committed in the project only where the user
says so.

## Scope and standards

- These rules cover C, hosted or freestanding, on any architecture. Code
  builds with both GCC, with GNU as, and Clang, with its integrated
  assembler, and never relies on what only one of them accepts. Public
  headers and source libraries go further, and build with any compiler (see
  Public headers and libraries).
- Freestanding projects can be test-built against the headers from
  `https://github.com/osdev0/freestanding-c-hdrs`.
- A freestanding source library, and a freestanding compiled library's
  public headers, cannot know what freestanding headers and support libraries
  the programs that use them build with. They include no header that the C
  standard does not make freestanding, under each standard they build as, even
  where `freestanding-c-hdrs` or a compiler's own headers provide it (e.g.
  `<stdatomic.h>`, which no standard makes freestanding, or `<stdckdint.h>`,
  which C23 does not), and they rely on nothing in those headers that needs a
  support library: neither the `<string.h>` functions and `memalignment()`
  that C23 makes freestanding, nor its floating-point headers and functions,
  nor a `<stdbit.h>` function called as a function rather than through its
  macro (e.g. `(stdc_count_ones_ui)(mask)`, or its address). `memcpy()`,
  `memmove()`, `memset()`, and `memcmp()` are the exception outside public
  headers, as GCC and Clang ask every freestanding environment to provide
  them, and call them by themselves (see below). Freestanding programs, and
  compiled libraries but for their public headers, choose their own headers
  and support libraries, and may use whatever these provide. The standard's
  freestanding headers are:
  - C89: `<float.h>`, `<limits.h>`, `<stdarg.h>`, and `<stddef.h>`.
  - C99: those of C89, `<iso646.h>`, `<stdbool.h>`, and `<stdint.h>`.
  - C11 and C17: those of C99, `<stdalign.h>`, and `<stdnoreturn.h>`.
  - C23: those of C17, `<stdbit.h>`, and `<string.h>` but for `strcoll()`,
    `strdup()`, `strerror()`, `strndup()`, `strtok()`, and `strxfrm()`, with
    `memalignment()` from `<stdlib.h>`, and, where `__STDC_IEC_60559_BFP__`
    or `__STDC_IEC_60559_DFP__` is defined, `<fenv.h>`, `<math.h>`, and the
    floating-point `strto*()` functions of `<stdlib.h>`.
- Code is written for strict C99, C11, C17, or C23, or for a GNU dialect of
  one of them, while public headers build as C89 too, where they can (see
  Public headers and libraries).
- Code builds with GCC and Clang without warnings under `-Wall -Wextra`, and
  strict-mode code under `-pedantic` too (`-Wpedantic` is the same), C and
  C++ alike, with each header built as one (`-x c-header`, or
  `-x c++-header` as C++), as the code that includes it builds it, and that
  is all it heeds: what only further warnings flag, such as those that
  Clang's `-Weverything` or GCC's `-Wconversion` turns on, is never changed
  for them.
- Strict-mode code builds without warnings under `-pedantic`, so it uses no GNU
  extension beyond the double-underscore keywords and attributes that
  `-pedantic` accepts (e.g. `__attribute__`, `__asm__`, `__typeof__`), and
  never `__extension__`, which silences `-pedantic` for whatever follows it.
  Public headers and source libraries, which also build under the strict
  standards whatever their users' dialect, may use it: freely where only GCC
  and Clang build them, and where other compilers do too, only where it is
  guarded as their other GNU features are (see Public headers and libraries).
- `asm` and `typeof` are written plainly where the dialect has them (the GNU
  dialects, and C23 for `typeof`), and as `__asm__` and `__typeof__` in strict
  modes, where GCC and Clang reject `asm` in every standard and `typeof`
  before C23.
- Standard keywords keep their standard spellings, never GNU's alternate
  ones (e.g. `volatile`, not `__volatile__`; `inline`, not `__inline__`;
  likewise `const`, `signed`, and `restrict`), but in a public header that
  needs one for a language or a standard that lacks the keyword (e.g.
  `__restrict` in C++, see Public headers and libraries).
- Code that must build under several standards uses only forms that all of
  them accept, except under an `#if` that selects a later standard, where that
  standard's forms may be used (e.g. a `static_assert` under
  `#if __STDC_VERSION__ >= 202311L`). The forms a standard introduces are for
  code whose minimum is that standard:
  - C23: `nullptr`; `bool`, `true`, and `false` without `<stdbool.h>`;
    `static_assert`, whose message may be left out; `alignas`, `alignof`, and
    `typeof`; `[[...]]` attributes, with `[[gnu::...]]` for GCC's own; `= {}`
    to zero-initialise; `()` for an empty parameter list; `constexpr`
    constants; `#elifdef` and `#elifndef`; binary literals and digit
    separators; `__VA_OPT__`, rather than GNU's `, ## __VA_ARGS__`; and
    `auto`, wherever it reads better.
  - C11 and C17: `static_assert`, `alignas`, `alignof`, and `noreturn` from
    `<assert.h>`, `<stdalign.h>`, and `<stdnoreturn.h>`, where those headers
    are available (in freestanding code, only where the freestanding headers
    provide them, and in the freestanding libraries above never `<assert.h>`,
    which no standard makes freestanding), else `_Static_assert`, `_Alignas`,
    `_Alignof`, and `_Noreturn`, never GNU attributes in their place, but in
    public headers, for code that C++ or a standard before C11 builds too,
    which spell those forms otherwise or lack them (behind a prefixed macro
    where the header builds with any compiler, see Public headers and
    libraries).
  - C99: static assertions only by the negative-array trick, never
    `_Static_assert` or `static_assert`, even under an `#if` that selects a
    later standard. The trick, which code of any standard may use, is a
    `typedef`, at file scope, of a `char` array whose size is `-1` where the
    assertion fails, named after what it asserts (e.g.
    `typedef char gdtr_is_10_bytes[sizeof(struct gdtr) == 10 ? 1 : -1];`), as
    `-Wall` warns about a `typedef` in a block that nothing uses. For
    alignment and `noreturn`, C99 code uses the GNU forms
    (`__attribute__((aligned(n)))`, `__alignof__`, and
    `__attribute__((noreturn))`), the one place where they stand in for
    standard ones.
- What a standard header provides comes before builtins, predefined macros,
  and attributes that do the same, wherever the freestanding or hosted
  headers in use have it and the code may use it (see the freestanding
  libraries above), as `<stdatomic.h>` does for atomics, `<stdbit.h>` for
  bit counts, and `<limits.h>` for `CHAR_BIT`, rather than `__CHAR_BIT__`,
  unless the revision's own keywords or attributes are what the rules above
  ask for, or there is a good reason for the builtin. In the freestanding
  libraries above, builtins stand in for what they may not include (e.g.
  `__atomic_load_n()`, `__builtin_popcount()`, `__builtin_memcpy()`), but code
  that builds with compilers other than GCC and Clang declares `memcpy()`,
  `memmove()`, `memset()`, and `memcmp()` itself rather than including their
  header, and may hand them to their builtins under a condition that only GCC
  and Clang meet, through a macro named after the function (see Naming). The
  declaration comes before the macro, which would otherwise turn it into one
  of the builtin:

  ```c
  void *memcpy(void *dest, const void *src, size_t count);

  #if defined(__GNUC__)
  #   define memcpy __builtin_memcpy
  #endif
  ```

  Their public headers never use those four, declared or not, nor their
  builtins, and find other ways to do without them, as a declaration of one
  in a public header clashes with that of `<cstring>` in a C++ user's code.

## Layout and braces

- No hard tabs. Spaces for indentation and alignment, 4 per indentation
  level.
- Never align separate lines into columns, whether statements, declarations,
  macro values, trailing comments, or line-continuation backslashes, so that
  a change never forces its neighbours to change too. Lining up a statement's
  own continuation lines, as Line length and wrapping requires, is the one
  exception:

  ```c
  // Banned: separate lines padded into columns.
  #define REG_STATUS  0x00
  #define REG_CONTROL 0x04
  uint32_t base   = 0;
  uint64_t length = 0;

  // Allowed: one statement's continuation lines.
  bool changed = old != new_value
              || size_changed;
  ```

- An opening brace goes on the same line as what it opens, functions,
  `struct`s, and `union`s included (e.g. `if (...) {`, `void func(void) {`,
  `struct name {`).
- A closing brace shares its line with whatever continues the statement (e.g.
  `} else {`, `} else if (...) {`, `} while (...);`).
- Blocks are always used for `if`, `else`, `for`, `while`, `do`, and similar,
  `else if` being the one chained form. This means no blockless constructs
  such as:

  ```c
  if (condition)
      func();
  ```

  Instead, this should always be:

  ```c
  if (condition) {
      func();
  }
  ```

- A block's body goes on its own lines, except in a one-line macro body such as
  `do { ... } while (0)`. No blank line follows a block's `{` or comes before
  its `}`. An empty block is `{}` (e.g.
  `while ((inb(STATUS_PORT) & STATUS_BUSY) != 0) {}`), but a block that holds
  only a comment is not empty: the comment goes on its own line inside it.
- No trailing whitespace, a newline at the end of every file, no runs of blank
  lines, and one blank line between functions.

## Line length and wrapping

The examples in this section are shortened: assume that whatever they wrap
would not fit on one line.

- Lines of code are at most 99 columns long, while comments never run past
  column 79 (see Comments).
- A call is wrapped only when it does not fit, while a function signature may
  also be wrapped where it would fit, as its author judges best. A condition
  or other expression may break earlier, where that reads better.
- An expression breaks before an operator: first at the one that binds
  loosest, and inside one of its parts only when that part alone still does
  not fit. Where both an expression and a call in it could break, the
  expression breaks first. Where operators bind alike in an expression too
  long for one line, their terms go the same number to each line, the most
  that fit on every line (see below):

  ```c
  bool usable = region_count != 0
             && region_base_address + region_size_in_bytes * region_count <= physical_memory_limit;

  size_t total_size = header_size
                    + compute_payload_size(descriptor, descriptor_count, alignment_in_bytes);
  ```

- The operator a line breaks before starts the continuation line, hanging so
  that what follows it lines up with the start of the expression it
  continues, parentheses included. In the condition of an `if`, `else if`, or
  `while`, that is just inside the opening parenthesis:

  ```c
  if (whatever && whatever_else
   && whatever_else_2) {

  if (csm.compat16->table_length
   >= offsetof(struct csm_compat16_table, boot_order_pointer)) {

  bool changed = old != new_value || flags_changed
              || size_changed;

  const char *name = kind == KIND_BLOCK_DEVICE
                   ? "block device"
                   : "character device";

  size_t total = (header_size + entry_size)
               * entry_count;
  ```

- In an assignment, the expression that a line continues is its right-hand
  side, as it is the initialiser in a declaration:

  ```c
  mask |= enabled_bits << ENABLE_SHIFT
        | (pending & PENDING_MASK) << PENDING_SHIFT;
  ```

- A line that continues inside one part of an expression rather than the
  expression itself (an operand of `&&` or `||`, or a term of an operator that
  binds more tightly) still starts with its hanging operator, but what follows
  that operator goes 4 columns past the start of that part:

  ```c
  size_t total = header_size
               + entry_count
                   * sizeof(struct table_entry);

  if (device != NULL
   && (device->flags & DEVICE_PRESENT_MASK)
       == DEVICE_PRESENT_VALUE) {
  ```

- What a parenthesised group holds, whatever comes before its `(` (a cast,
  `&&`, `||`, or any other operator), is laid out as an expression of its
  own: what follows a hanging operator inside it lines up just inside the
  `(`, as in an `if`'s condition:

  ```c
  uint8_t status = (uint8_t)(output_level | null_count_flag
                           | access_mode << ACCESS_SHIFT);

  bool usable = enabled
             && (first_condition
              || second_condition);
  ```

- A `?:` is never nested in another, in its condition or in any of its
  branches, at any depth, chains included: the code is written as `if` and
  `else` instead.

- A `?:` too long for its line breaks before both its `?` and its `:`, never
  before only one of them, each then starting a line of its own.

- A `?:` whose branch would break over lines is written as `if` and `else`
  instead:

  ```c
  // Banned: the second branch breaks over lines.
  bool skip = mode != SKIP_BY_NAME
            ? (mask & bit) != 0
            : number == 0
                && product != NULL;

  // Allowed.
  bool skip;
  if (mode != SKIP_BY_NAME) {
      skip = (mask & bit) != 0;
  } else {
      skip = number == 0
          && product != NULL;
  }
  ```

- What would be a chain of `?:` comparing one value with two or more
  constants is written as a `switch`, rather than as `if` and `else`.

- A `?:` that would break among a call's arguments goes into a local before
  the call, which takes the local instead, as a call that would wrap inside a
  larger expression does.

- An expression that starts its line, such as a list item, hangs its
  operators the same way, even where that puts them left of its indentation:

  ```c
  size_t sizes[] = {
      (count != 0 ? count : 1)
    * sizeof(struct item),
      sizeof(struct header)
  };
  ```

- A `for` statement's header that does not fit on one line breaks after its
  `;`s, its parts the same number to each line (see below), and its
  continuation lines line up just inside the opening parenthesis. A part still
  too long breaks like any other expression, what follows a hanging operator in
  an initialiser lining up with the start of the initialiser, as in a
  declaration:

  ```c
  for (size_t page = first_address / PAGE_SIZE;
       page <= (first_address + bytes - 1) / PAGE_SIZE;
       page++) {

  for (size_t i = first_index + second_offset
                + third_offset;
       i < count;
       i++) {
  ```

- A call never wraps inside the header of an `if`, `while`, or `for`: where it
  would, its result goes into a local before the statement instead, the code
  rearranged as needed. The same goes for a call that would wrap inside a
  larger expression, which would leave a lone `)` with a hanging operator:

  ```c
  int status = submit_request(
      controller, request, REQUEST_FLAG_WAIT | REQUEST_FLAG_RETRY, timeout
  );
  return status == STATUS_OK;
  ```

- A call that opens on a continuation line indents its arguments one level
  past the start of its operand, the unary operators and casts before its
  name included, its closing parenthesis under that start:

  ```c
  bool placed = slot_cpu != NULL
             || place_in_slot(
                    &slot, target_processor, PLACE_FLAG_EXCLUSIVE
                );

  bool failed = acpi
             && !copy_rsdp(
                    low_base, image_base, image_size, rsdp
                );
  ```

- A subscript too long for its line breaks after its `[`, as a call does after
  its `(`: the index one level in, and the `]` on its own line:

  ```c
  uint8_t glyph = planes[FONT_PLANE][
      (font_base(attribute) + character * FONT_STRIDE + row) & PLANE_MASK
  ];
  ```

- A wrapped call breaks after its opening parenthesis, with its arguments the
  same number to each line, the most that fit on every line (see below),
  indented one level, and its closing parenthesis on its own line. No argument
  breaks over lines but a string literal (see below): one that would goes into
  a local before the call, which takes the local instead:

  ```c
  int status = some_function(
      first_argument, second_argument,
      third_argument
  );

  size_t size = (count != 0 ? count : 1)
              * sizeof(struct item);
  status = copy_items(destination, size);
  ```

- A wrapped function signature, whether of a prototype, a definition, or a
  function pointer type, breaks after its opening parenthesis too, but puts
  each parameter on a line of its own, never packing them, indented one
  level, and its closing parenthesis on its own line, followed by ` {` in a
  definition:

  ```c
  static bool map_range(
      struct address_space *space,
      uintptr_t virtual_address,
      size_t length
  ) {
  ```

- A declaration too long for its line that has nowhere else to break, such as
  one of a long type and a long name, puts its declarator on the next line,
  one level in. An initialiser that cannot break itself, a name or a literal,
  bare or in parentheses, gives it nowhere else to break either, and goes
  along with its declarator:

  ```c
  struct foo_hid_driver {
      foo_hid_register_report_complete_callback
          register_report_complete_callback;
  };

  __typeof__((void)0, *FOO_STORE_object)
      FOO_STORE_desired_value = (desired);
  ```

- A declaration of several declarators too long for its line breaks after a
  comma, with its declarators the same number to each line, the most that fit
  on every line (see below), and lines up those of each further line with its
  first:

  ```c
  uint64_t r1, r2, r3, r4, r5, r6, r7, r8, r9, r10, r11, r12, r13, r14,
           r15, r16, r17, r18, r19, r20;
  ```

- What these rules spread over lines, the terms of operators that bind alike, a
  call's arguments, a declaration's declarators, a `for` header's parts, and an
  `asm` operand section's operands (see Inline assembly), goes the same number
  to each line, never more on some lines than on others: the most that fit on
  every line, the last line taking those left over, so that where one of them
  needs a line of its own, each of them gets one. One that breaks over lines
  counts on the line where it starts. A call's arguments, a declaration's
  declarators, and an `asm` section's operands that belong together, such as
  a point's coordinates, may instead go to lines by what belongs together, as
  a judgement call made with a reason, which the linter's configuration
  records as an exception:

  ```c
  // Banned: two terms on some lines and one on others.
  #if __has_builtin(__builtin_stdc_leading_zeros) && __has_builtin(__builtin_stdc_leading_ones) \
   && __has_builtin(__builtin_stdc_first_leading_zero) \
   && __has_builtin(__builtin_stdc_first_leading_one)

  // Allowed: two terms do not fit on every line, so each line holds one.
  #if __has_builtin(__builtin_stdc_leading_zeros) \
   && __has_builtin(__builtin_stdc_leading_ones) \
   && __has_builtin(__builtin_stdc_first_leading_zero) \
   && __has_builtin(__builtin_stdc_first_leading_one)

  // Allowed: three arguments to a line, the last line taking the one left over.
  int status = some_function(
      first_argument, second_argument, third_argument,
      fourth_argument, fifth_argument, sixth_argument,
      seventh_argument
  );

  // Allowed, as an exception: lines of what belongs together.
  fill_rect(
      surface,
      x, y,
      width, height,
      colour
  );
  ```

- A declaration that does not fit on one line with its leading attributes
  may put them on a line of their own above it, at its indentation:

  ```c
  __attribute__((used, section(".limine_requests")))
  static volatile uint64_t limine_base_revision[] = LIMINE_BASE_REVISION(6);
  ```

- A macro argument that is statements, as in a macro that defines
  functions, starts on a line of its own and is laid out as code, one
  statement to a line, while the arguments before it share lines as usual:

  ```c
  DEFINE_ROUTINE(
      exchange_4, uint32_t, (volatile void *ptr, uint32_t value), (ptr, value),
      uint32_t old = load_4(ptr);
      store_4(ptr, value);
      return old;
  )
  ```

- A string literal too long for its line is split at word boundaries into
  adjacent literals, one per line, the space at each split ending the earlier
  piece (or starting the later one, where the earlier piece is a macro), and
  each later piece lined up under the first. Adjacent literals that would fit
  on one line are one literal:

  ```c
  const char *message = "the controller did not answer before the timeout, "
                        "retrying with a slower clock";
  ```

- A message made of display lines, each ending in `\n` but for the last,
  which may leave the cursor at its end, as a prompt does, keeps one display
  line to each literal instead, each on a line of its own, even where two
  would fit on one line:

  ```c
  printf(
      "usage: convert [-v] input output\n"
      "  -v  describe each step\n"
  );

  printf(
      "the disk is full\n"
      "continue anyway? "
  );
  ```

- A call's argument that is a string over several lines, split or made of
  display lines, starts on a line of its own, and the arguments after it
  start another. So does a string that starts its line and leaves no room on
  it for the argument after it. The arguments before such a string and those
  after it go the same number to each line, each among themselves (see
  above):

  ```c
  log_printf(
      LOG_LEVEL_WARNING,
      "the controller did not answer before the timeout, "
      "retrying with a slower clock"
  );

  log_error(
      "error: %s\n"
      "hint: %s\n",
      error, hint
  );
  ```

- A wrapped call that takes a format string, as `printf()`, `scanf()`, and the
  like do, puts nothing after the format string on its line: the arguments
  before it, such as a log level, may share its line, where they fit there,
  and those after it start the next, going the same number to each line
  among themselves (see above). What makes a string a format string is what
  it holds, its conversions, whatever the function that takes it:

  ```c
  log_info(
      "interface %u has no address, using %02x:%02x:%02x:%02x:%02x:%02x",
      interface, mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
  );

  log_printf(
      LOG_LEVEL_INFO, "VT-d unit %zu: DMA fault from %02x:%02x.%x at %#llx\n",
      unit, bus, device, function, (unsigned long long)address
  );
  ```

- A brace-enclosed list item too long for its line, such as a table row,
  breaks after its `{`, with its contents indented one level and its closing
  `}` on its own line, and where one item of a list breaks so, every other
  brace-enclosed item of the list breaks alike, so that the list stays even,
  while where none has to break, none does:

  ```c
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
  ```

- Declarations in a row, with no blank line between them, that have the same
  specifiers and whose initialisers are brace-enclosed lists break these alike
  as well: where one's list is over several lines, so is every other's, so
  that they stay even:

  ```c
  // Banned: one list on one line, and the other over several.
  static const uint8_t vendor_ids[] = { 0x04, 0x07, 0x0a };
  static const uint8_t device_ids[] = {
      0x01, 0x04, 0x09, 0x10, 0x13, 0x18, 0x1d, 0x22, 0x27, 0x2c, 0x31, 0x36, 0x3b, 0x40, 0x45,
      0x4a, 0x4f
  };

  // Allowed: both over several lines.
  static const uint8_t vendor_ids[] = {
      0x04, 0x07, 0x0a
  };
  static const uint8_t device_ids[] = {
      0x01, 0x04, 0x09, 0x10, 0x13, 0x18, 0x1d, 0x22, 0x27, 0x2c, 0x31, 0x36, 0x3b, 0x40, 0x45,
      0x4a, 0x4f
  };
  ```

## Spacing

- **Never** do things such as `if()`, `while()`, ... - **Always** put a space
  between a keyword (as opposed to a function or function pointer) and its
  parenthesis. The exceptions are `sizeof`, `alignof`, `alignas`, `typeof`,
  `typeof_unqual`, `static_assert`, `_Generic`, `_Atomic` as a type
  specifier, `_BitInt`, `__attribute__`, and the preprocessor's `defined` and
  `_Pragma`, which are written without the space, and always with parentheses
  (e.g. `sizeof(x)`, `_Atomic(int)`, `defined(X)`,
  `_Pragma("GCC diagnostic push")`), in all their spellings (e.g. `_Alignof`,
  `__alignof__`, `__typeof__`, `_Static_assert`). `asm` and `__asm__` are not
  among them: they take the space, in statements and in labels of
  declarations alike (e.g. `asm volatile ("nop");`,
  `void f(void) __asm__ ("g");`). Nor is `__extension__`, which takes it
  before the parenthesis of what it applies to (e.g. `__extension__ ({`).
- Binary and ternary operators have a space on each side (e.g. `x + y`,
  `a = b`, `c ? d : e`), unary ones none (e.g. `i++`, `-x`, `!done`, `*ptr`,
  `&var`).
- A comma takes one space after it and none before. Member access (`.`, `->`)
  takes no spaces, and neither does the inside of parentheses or brackets
  (e.g. `f(a, b)`, `array[i]`, `ptr->field`). An empty macro argument keeps
  the space after the comma before it (e.g. `F(a, )`, `F(a, , b)`).
- A cast has no space between its closing parenthesis and what it casts (e.g.
  `(uint32_t)value`, not `(uint32_t) value`).
- Pointers are right-aligned (e.g. `struct something *ptr`), a qualifier of
  the pointer following its `*` with no space between them (e.g.
  `char *const name`, `uint32_t *volatile reg`).
- Brace-enclosed lists, such as initialisers, have spaces inside the braces
  (e.g. `{ item1, item2 }`, `{ 0 }`), and the last item of a multi-line one
  takes no trailing comma. A compound literal's brace follows its type's
  closing parenthesis with no space (e.g. `(struct point){ .x = 1, .y = 2 }`).
  `{ 0 }` zero-initialises any aggregate, whatever the type of its first
  member.

## Naming

- All lowercase snake case for non-macro identifiers, `constexpr` constants
  included, else all uppercase snake case for macros. A macro's locals are an
  exception, named after it (see Preprocessor and headers), and so are its
  parameters, which may also be a single capital letter, as a type's often is
  (e.g. `#define CAST_TO(T, value) ((T)(value))`). So is a macro that stands
  in for a standard function, which keeps the function's name (e.g.
  `#define memcpy __builtin_memcpy`, which hands calls to the compiler's
  builtin in freestanding code).
- File names are lowercase snake case too (e.g. `serial_port.c`), but for a
  file named after its project, which keeps the project's name (e.g.
  `freestanding-lgrt.c`).
- A library's public identifiers, which are all that its public headers
  declare or define, their `static inline` functions included, start with its
  name (e.g. `foo_hid_init()`, `struct foo_hid_device`,
  `FOO_HID_MAX_REPORTS`), as do a source library's
  functions and variables with external linkage, internal ones included, since
  they share the names of the program they are built into, but for those
  reserved to the implementation that an ABI gives (e.g. `__udivdi3()`). A
  library whose identifiers take a prefix other than its name (e.g. `efi_` for
  a UEFI library) uses that prefix wherever these rules speak of the library's
  name, its include directory and its guards included.
- A header that is itself one of a standard's headers, as a C library's
  `<stdint.h>` is, defines the names that the standard gives it as the standard
  spells them, whatever these rules say of their prefix, their case, and their
  form (e.g. `int8_t`, `INT8_MAX`, `stdc_leading_zeros_uc`, `and_eq`, `bool`).
  Every other name it defines, its include guard and its macros' locals
  included, takes the library's name in the form reserved to the
  implementation, as a program may define a macro of any other name: two
  underscores, then the name in capitals for a macro (e.g. `__FOO_STDINT_H`,
  `__FOO_JOIN()`) and in lowercase for the rest (e.g. `__foo_value`).
- In a program, what a file shares with other files starts with the file's
  name, as a library's public identifiers start with the library's: all that
  a header declares or defines, its `static inline` functions, types, and
  macros included, but for its include guard, and a source file's functions
  and variables with external linkage (e.g. `serial_port_open()`,
  `struct serial_port_line`, and `SERIAL_PORT_BAUD` for `serial_port.h`). A
  file named after its project keeps the project's names instead, and a
  program's entry points keep those that the C standard or their platform
  fixes: `main()`, which the linter knows, and others, such as `efi_main()`
  for a UEFI application's entry stub, which its configuration lists. Where
  there is a good reason, a shared name goes without the prefix, and the
  linter's reports of it are ignored: names that a specification gives (e.g.
  `MSR_IA32_PAT`, `PCI_COMMAND`), standard and idiomatic ones (e.g.
  `memcpy()`, `printf()`, `kmalloc()`, `PAGE_SIZE`, `ARRAY_COUNT()`, and
  `rdmsr()`, named after its instruction), and those that another program's
  interface names (e.g. `uacpi_kernel_alloc()`). A file's own statics and
  macros need no prefix, and may share names with other files'.
- No shadowing: never declare a variable or parameter with the name of another
  variable or parameter, or of a function or a `typedef`, visible in an
  enclosing scope, globals and what headers declare included.

## Declarations

- No pointless `typedef`s, especially for `struct`s and `union`s: always use
  the full `struct name var;` and `union name var;` declaration styles. A
  `typedef` that earns its place, such as one for a function pointer type,
  takes no suffix:

  ```c
  typedef void (*irq_handler)(struct irq_frame *frame);

  void set_handler(uint8_t vector, irq_handler handler);
  ```

- Local variables are declared at their first use or at the top of their
  block, whichever reads better, and one declaration may declare several
  (e.g. `size_t i, j;`).
- An empty parameter list is `(void)`, except in code whose minimum is C23,
  which writes `()`.
- A parameter is always named, in a function's prototypes as in its
  definition, and an unused one is cast to `void`, in every standard, C23
  included, which would let it go unnamed:

  ```c
  int on_irq(struct irq_frame *frame, void *context);

  int on_irq(struct irq_frame *frame, void *context) {
      (void)context;
      return frame->vector;
  }

  // Banned: an unnamed parameter, in a prototype or a definition.
  int on_irq(struct irq_frame *frame, void *);

  int on_irq(struct irq_frame *frame, void *) {
      return frame->vector;
  }
  ```

- A prototype gives each parameter the type and the name that the function's
  definition gives it, token for token, but in a library's public header,
  where a name may take a `__` prefix (e.g. `__dest` for `dest`), out of the
  way of the macros that the code including it may define:

  ```c
  // include/foo/hid.h
  size_t foo_hid_read(struct foo_hid *__hid, void *__buffer, size_t __count);

  // src/hid.c
  size_t foo_hid_read(struct foo_hid *hid, void *buffer, size_t count) {

  // Banned: names, or a type, other than the definition's.
  int on_irq(struct irq_frame *f, void *ctx);
  int on_irq(struct irq_frame *frame, const void *context);
  ```

- Only an unused parameter, or a call's result discarded on purpose (e.g.
  `(void)read_status();`), is cast to `void`: a parameter or local variable
  that its function uses needs no cast (e.g. no `(void)count;` in a function
  that reads `count`), and an unused local variable goes.

- An array parameter is declared as a pointer, as an array without a size,
  `[]`, or as `[static N]`, which says that the caller passes at least N
  elements, wherever the standard permits it, from C99 on and never in what
  C++ builds, but never with a bare size, `[N]`, which promises nothing, as
  the parameter is a pointer whatever its size says. Only the parameter's own
  size is meant, the one that decays to a pointer: the sizes of the arrays in
  it are part of the type that it points to, and stay. As `[]` says no more
  than a pointer does, it needs a reason, such as an array of arrays, whose
  pointer form reads worse: where the function needs at least some number of
  elements, `[static N]` says so, wherever the standard has it, and where it
  needs none in particular, a pointer says as much:

  ```c
  void hash(const uint8_t *data, size_t length);
  void read_name(uint16_t name[static NAME_LENGTH]);
  void fill(int matrix[][4]);

  // Banned: a size that promises nothing.
  void read_name(uint16_t name[NAME_LENGTH]);
  ```

- A function defined in a header is `static inline`: a plain `inline` one
  needs a matching external definition in exactly one source file, without
  which the calls that the compiler does not inline fail to link.
- A type attribute follows the closing brace before C23, and `struct` or
  `union` in C23, the only place where it works there. A function or
  variable attribute, or a macro that stands for attributes, leads its
  declaration, in prototypes and definitions alike, and among the
  declaration's specifiers, the storage class comes first, then `inline` and
  `noreturn`, or `alignas` for an object, then the type (e.g.
  `static inline noreturn void halt(void);`,
  `static alignas(16) uint8_t stack[0x4000];`), as C11 makes any other place
  for a storage class obsolescent:

  ```c
  struct gdtr {
      uint16_t limit;
      uint64_t base;
  } __attribute__((packed));

  __attribute__((format(printf, 1, 2))) void log_printf(const char *format, ...);
  ```

  In C23:

  ```c
  struct [[gnu::packed]] gdtr {
      uint16_t limit;
      uint64_t base;
  };

  [[gnu::format(printf, 1, 2)]] void log_printf(const char *format, ...);
  ```

- A type is defined in one place only. Types local to `.c` files may still
  share a name, as long as none is a public interface or clashes with one.
- An array defined with an initialiser that gives all its members leaves its
  size to the compiler, which counts them, unless something else gives the
  size, such as a macro or another declaration of the array, as a public
  header's: then the definition takes that size too, so that the compiler
  checks the two against each other. An array that its initialiser does not
  fill keeps its size, and so does every dimension but the first, which no
  standard lets a definition leave out:

  ```c
  static const uint8_t primes[] = { 2, 3, 5, 7 };
  static const char name[] = "foo";
  static uint8_t buffer[64] = { 0 };

  // foo/hid.h declares it with the same size.
  const char *const foo_hid_names[FOO_HID_COUNT] = { "keyboard", "mouse" };
  ```

## Types and literals

- Fixed-width `<stdint.h>` types are for values meant to have a fixed size;
  plain `int`, `unsigned int`, and so on are fine for the rest. Never use bare
  `unsigned`: write `unsigned int`, while `long`, `short`, and their
  combinations take no `int` (e.g. `long`, `unsigned long long`, not
  `long int`), and `signed int` and bare `signed` are written `int`
  (`signed char` stays, as a type of its own).
- Loop iterators, counts, and indices into arrays and the like are `size_t`,
  unless there is a good reason not to, in locals, struct fields, and
  parameters alike, except in structures with a fixed layout (hardware,
  firmware, or binary interfaces), which keep their fixed-width types. Sizes
  in bytes are counts too. A number that hardware defines (an interrupt
  vector, a register's number) keeps its width in parameters and fields even
  where it indexes an array, but a loop iterating over such numbers is
  `size_t`. A loop counting down to 0 is written
  `for (size_t i = n; i-- > 0; )`.
- Addresses kept in integers are `uintptr_t`, or `intptr_t` or `ptrdiff_t`
  where those make sense (a signed address, a difference between two), never a
  hardcoded fixed-width type, except in structures with a fixed layout. A loop
  iterator that is an address is a `uintptr_t` too.
- A hardware register's value, and an address in a device's own address space
  rather than in memory, keep the width the hardware gives them, as numbers
  that hardware defines do (e.g. `uint32_t` for an MSI message's address
  register, `uint8_t` for an address in an embedded controller's registers).
- Values given to or taken from an interface, a library's or the firmware's,
  keep the types it gives them, as does what `snprintf()` returns, an `int`.
- Truth values are `bool`, never `int` or another type standing in for it,
  except in structures with a fixed layout, which keep the width their
  interface gives and are compared with `!= 0`.
- A function that only succeeds or fails returns `bool`: `true` for success,
  `false` for failure.
- Only truth values are used as truth values: `bool`s, `true` and `false`, and
  the results of the operators that give one (`==`, `!=`, `<`, `>`, `<=`, `>=`,
  `&&`, `||`, `!` of a truth value, and a `?:` whose branches are both truth
  values). A pointer is compared with `NULL` (`nullptr` in C23), and anything
  else is compared too: `if (p != NULL)`, `if ((flags & FLAG) != 0)`,
  `if (count == 0)`, never `if (p)`, `if (flags & FLAG)`, or `if (!count)`.
  There are two exceptions: `!!x` is a truth value, whatever `x` is, and
  statement macros keep the `0` of `do { ... } while (0)`.
- Do not use C `enum`s, C23's with a fixed underlying type included: use
  macros, or `constexpr` objects in C23, and integers instead, for return
  codes and everything else. Their values are `int` for return codes and
  states (a value that is only compared is one, even where hardware numbers
  it), `size_t` where they index arrays, and a fixed-width type where the
  value has a size given by hardware or a table, which a number that hardware
  defines keeps even where it indexes an array (e.g.
  `#define VECTOR_TIMER ((uint8_t)0x20)`, used as `handlers[VECTOR_TIMER]`).
- In code whose minimum is C23, constants are `constexpr` objects rather than
  macros wherever that works, declared without `static`, as a file-scope
  `constexpr` already has internal linkage (e.g.
  `constexpr size_t page_size = 0x1000;`). Constants that `#if` or assembly
  also uses stay macros, as `#if` silently reads a `constexpr` name as 0 and
  assembly cannot see one at all, and so do those in headers that must also
  build under older standards.
- Hex digits are lowercase, in literals and in the escapes of strings and
  characters alike, the `0x` included (e.g. `0xff`, `"\x1b[2J"`, `'\u00e9'`,
  not `0xFF`, `0XFF`, or `"\x1B[2J"`), as is the `0b` of a binary literal.
  Digit separators group decimal digits by 3, counting from the right (e.g.
  `1'000'000`), and the digits of other bases however reads best (e.g.
  `0xffff'8000'0000'0000`, `0xffffffff'80000000`, `0b1010'0101`).
- Never give an integer literal a type with a suffix (`u`, `ul`, `ull`, ...),
  which does not guarantee the size assumed: cast it to the fixed-width type
  instead (e.g. `(uint64_t)0x1000`, not `0x1000ull`; `(uint32_t)1 << 31`, not
  `1u << 31`). The `<stdint.h>` macros that give a literal its suffix, such as
  `UINT32_C()`, are no stand-in for the cast, in a public header that C++
  builds too (e.g. `(uint32_t)1 << 31`, not `UINT32_C(1) << 31`). Values that
  the C and C++ standards define with a suffix keep it, written as the
  standards write them (e.g. `__STDC_VERSION__ < 199901L`,
  `__cplusplus >= 201103L`), and so does a value standing in for one of them
  (e.g. `198900L` for C89, which has no `__STDC_VERSION__`). A macro whose
  whole body is such a cast puts it in parentheses (e.g.
  `#define PAGE_SIZE ((size_t)0x1000)`). Beware that a cast to a type narrower
  than `int` does not survive arithmetic, which promotes the value straight
  back to `int`:

  ```c
  #define FLAG ((uint8_t)0x80)

  uint32_t mask = ~FLAG; // 0xffffff7f, as ~ works on an int.
  uint8_t low = (uint8_t)~FLAG; // 0x7f.
  ```

- Constants that `#if` or assembly also uses are plain literals, with neither
  cast nor suffix, as neither can parse a cast (e.g.
  `#define MSR_EFER 0xc0000080`).
- Always take `sizeof` of the type, not of the variable (e.g.
  `sizeof(struct something)`, not `sizeof(*ptr)` or `sizeof(var)`), without
  qualifiers, which are pointless there (e.g. `sizeof(struct something *)`,
  not `sizeof(const struct something *)`). Arrays are the exception:
  `sizeof(array)` is fine for them. So are variables whose type has no name
  (an anonymous `struct` or `union`), and generic macros, which cannot name
  the type (e.g. `#define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))`).
  `_Atomic` is the one qualifier that stays there, as C11 lets an atomic type
  differ from its plain one in size and alignment (e.g.
  `sizeof(_Atomic(uint64_t))` for an array of atomic values).
- No bit-fields: use fixed-width integers with masks and shifts instead.
- No variable-length arrays, nor any other variably modified type, such as a
  parameter declared as a variable-length array, or a pointer to one.

## Control flow

- For `switch`/`case` constructs, the indentation should look like this, with
  every case a brace-enclosed block, labels that share a body stacked above
  one block, and a case that falls through into the next marked as such by its
  block's last statement, `[[fallthrough]];` in C23 and
  `__attribute__((fallthrough));` before:

  ```c
  switch (variable) {
      case 'A': {
          func();
          break;
      }
      case 'B':
      case 'C': {
          other_func();
          break;
      }
      case 'D': {
          prepare();
          [[fallthrough]];
      }
      default: {
          something_else();
          break;
      }
  }
  ```

  Before C23:

  ```c
  switch (variable) {
      case 'D': {
          prepare();
          __attribute__((fallthrough));
      }
      default: {
          something_else();
          break;
      }
  }
  ```

  Before C23, code that compilers other than GCC and Clang build too, as a
  source library's or a public header's may be, marks a fall through by a
  `// FALLTHROUGH` comment instead, as those compilers need not know the
  attribute: on a line of its own between its block's closing brace and the
  next label, at the labels' indentation, the one place where GCC honours it:

  ```c
  switch (variable) {
      case 'D': {
          prepare();
      }
      // FALLTHROUGH
      default: {
          something_else();
          break;
      }
  }
  ```

- `goto` is ABSOLUTELY NOT banned: its use is encouraged wherever it makes
  sense, especially, but not only, in function cleanup code. `goto` labels are
  never indented. A label that needs an empty statement after it to work uses
  the `label:;` form, on a single line.
- An empty part of a `for` statement leaves a space where it would be, except
  for the first, which gets none (e.g. `for (; i < count; i++)`,
  `for (size_t i = 0; ; i++)`, `for (size_t i = 0; i < count; )`). A loop that
  runs forever is the exception, written `for (;;)`, never `while (1)` or
  `while (true)`.
- `do { ... } while (...)` loops are kept to where they are needed, or where
  they avoid duplicating code or read better than a `while` or `for` loop
  would.

## Preprocessor and headers

- The `<>` includes come in groups, each sorted by path in byte order (the
  order `LC_ALL=C sort` gives): the standard headers, then the headers of the
  libraries the project uses, then the header of the `.c` file itself, where
  it has one among them, then the rest of the project's headers, in one block
  with no empty lines between the groups. A source library's internal
  headers, included with `""`, follow that block (see below). For
  `drivers/serial_port.c`:

  ```c
  #include <stdbool.h>
  #include <stddef.h>
  #include <stdint.h>
  #include <flanterm/flanterm.h>
  #include <drivers/serial_port.h>
  #include <lib/print.h>
  #include <mm/pmm.h>
  ```

- A source library's internal headers (see Public headers and libraries) come
  after every `<>` include, set apart by one empty line, as a group of their
  own, sorted as the others are but for the `.c` file's own header, which
  leads them where it is one of them. For `src/class/serial.c` in a library
  `foo`:

  ```c
  #include <stddef.h>
  #include <foo/hid.h>

  #include "serial.h"
  #include "../ring_buffer.h"
  ```

- Headers are included with `<>`, by their paths from a directory on the
  include path, except a source library's internal headers (see Public
  headers and libraries).
- A program's headers, all of them internal to it, sit in its source tree
  next to the `.c` files they belong to, as a library's internal headers do,
  never in a separate include directory.
- A project's sources and headers sit in its `src/` directory, at any depth,
  but for a library's public headers, in `include/` (see Public headers and
  libraries), and its tests, in `tests/`. A part of a project that builds on
  its own, such as a kernel beside the tools that build it, may keep a `src/`
  of its own (e.g. `kernel/src/`). The `src/` of a program or of a compiled
  library is on the include path, which reaches its headers by their paths
  from it (e.g. `<drivers/serial_port.h>` for `src/drivers/serial_port.h`).
- No header of a project shares its path, from a directory on the include
  path, with another header that the include path reaches, whether a
  standard header, one of the system's, or a library's: whichever comes first
  on the include path hides the other from every file that includes it, the
  libraries' own headers among them (e.g. a `src/limits.h` under `-I src`,
  which stands in for `<limits.h>`). Such a header takes another name, or a
  directory of its own (e.g. `src/lib/limits.h`, included as
  `<lib/limits.h>`).
- Every file, header or source, includes each header that declares or defines
  something it uses, never relying on another header to include it, unless that
  header is meant as an umbrella over others. It includes no other header, but
  for the header of a `.c` file itself. A file that uses a `struct` only
  through pointers may declare it instead (e.g. `struct something;`).
- Include guards are macros, never `#pragma once`, tested with `#ifndef` and
  shaped after the header's path as it is included, from its include root. A
  project's own headers follow the project scheme, which separates the path's
  directories and file name with `__` and defines the macro to nothing, as in
  `DIRECTORY1__SUBDIRECTORY2__FILENAME_H` (e.g. `DRIVERS__SERIAL_PORT_H` for
  `<drivers/serial_port.h>`). Headers that other projects compile follow the
  library scheme instead (see Public headers and libraries).
- A header that assembly includes holds nothing but macros, or keeps the rest
  under `#ifndef __ASSEMBLER__`, which GCC and Clang define for assembly, and
  the constants it shares with assembly are plain literals (see Types and
  literals):

  ```c
  #ifndef ARCH__MSR_H
  #define ARCH__MSR_H

  #define MSR_EFER 0xc0000080

  #ifndef __ASSEMBLER__
  #include <stdint.h>

  uint64_t msr_read(uint32_t msr);
  #endif

  #endif
  ```

- Directives nested in a branch of a conditional block (what follows its
  `#if`, `#ifdef`, `#ifndef`, `#elif`, or `#else`, up to the next of these or
  its `#endif`) that holds nothing but other directives are indented after the
  `#`, by 4 columns per level, the `#` counting towards the first. A branch
  that holds code, at any depth, counts as no level, whatever its block's
  other branches hold, as does an include guard, and the directives in it are
  never indented:

  ```c
  #ifndef ARCH__CPU_H
  #define ARCH__CPU_H

  #include <stdint.h>

  #if defined(__x86_64__) || defined(__i386__)
  #   define ARCH_HAS_IO_PORTS 1
  #   if defined(__x86_64__)
  #       define ARCH_BITS 64
  #   else
  #       define ARCH_BITS 32
  #   endif
  #endif

  #if defined(ARCH_HAS_IO_PORTS)
  #define PORT_COUNT 65536

  uint8_t inb(uint16_t port);
  #else
  #   define PORT_COUNT 0
  #endif

  #endif
  ```

- As an exception, the `#else` of checks that wrap the rest of a header counts
  as no level too, as an include guard does, whatever it holds: a block whose
  branches but the last hold an `#error` alone, and whose last, an `#else`,
  holds all that follows them in the include guard. What it holds is set apart
  by one blank line after the `#else` and one before its `#endif`:

  ```c
  #ifndef FOO_ATOMIC_H
  #define FOO_ATOMIC_H 1

  #include <foo/revision.h>

  #if FOO_REVISION < 201112L
  #   error "Foo needs C11 or later."
  #else

  #if FOO_REVISION >= 202311L
  #   define FOO_ALIGNAS alignas
  #else
  #   define FOO_ALIGNAS _Alignas
  #endif

  #endif

  #endif
  ```

- A comment among the directives of a branch that holds nothing but
  directives sits at their level, where their names start, 4 columns per
  level, as a comment in a block of code sits at the code's indentation:

  ```c
  #if defined(__x86_64__) || defined(__i386__)
  #   define ARCH_HAS_IO_PORTS 1
      // The width of the general-purpose registers.
  #   if defined(__x86_64__)
  #       define ARCH_BITS 64
  #   else
  #       define ARCH_BITS 32
  #   endif
  #endif
  ```

- A branch whose directives are indented, as it holds nothing but directives,
  takes no blank line after the directive that opens it, nor before the one
  that ends it, any more than a block of code does after its `{` or before
  its `}`:

  ```c
  // Banned: blank lines at the ends of a branch of directives.
  #if defined(__x86_64__)

  #   define ARCH_BITS 64

  #endif

  // Allowed.
  #if defined(__x86_64__)
  #   define ARCH_BITS 64
  #endif
  ```

- A condition of `#if` or `#elif` too long for its line breaks as an
  expression does, each line but the last ending with a backslash, its
  hanging operators lined up on the start of the condition:

  ```c
  #if defined(__x86_64__) || defined(__aarch64__) || defined(__powerpc64__) \
   || (defined(__riscv) && __riscv_xlen == 64) || defined(__loongarch64)
  ```

- Whether a single macro is tested with `#ifdef` and `#ifndef` or with
  `#if defined(...)` is a judgement call, made to fit the surrounding code,
  except for include guards, which always use `#ifndef`.
- An `#else` or `#endif` takes no comment, whatever the length of its block.

- The messages of `#error` and `#warning`, and those of static assertions,
  are sentences in string literals, with a capital letter and a full stop
  (e.g. `#error "Foo needs C99 or later."`).

- A macro puts parentheses around each use of its parameters, and around its
  whole body when that is an expression (e.g.
  `#define ARRAY_COUNT(a) (sizeof(a) / sizeof((a)[0]))`), except where C
  takes none or they change nothing: a body that gives several arguments; a
  use that is stringised, pasted with `##`, or a piece of a string literal
  or an `asm` template; a type, a name, or a declarator in a declaration
  that the macro makes; the function or macro that a use calls; an operator
  or a statement passed as an argument; a whole argument of a call or of
  another macro, which its commas already delimit, and which another macro
  may need bare; the member designator of `offsetof()`; and a body that is a
  statement expression, `({ ... })`, which brings its own, `__extension__`
  before it included.
- A macro whose body is statements wraps them in `do { ... } while (0)`, so
  that it acts as one statement, and in the GNU dialects, one that gives a
  value may use a statement expression, `({ ... })`, which one that gives a
  value and uses an argument more than once must, unless a constant
  expression uses it, such as an array's size, a `case` label, or a static
  initialiser, where no statement expression can stand. Such a macro evaluates
  each argument only once: before anything else, it assigns each argument to
  a local of the argument's type, named after the macro and the parameter
  (`MACRONAME_argname`), and from then on uses only that local, but where it
  stringises the parameter with `#` or pastes it with `##`, which evaluate
  nothing (e.g. `panic("Assertion failed: " #cond)` after
  `auto ASSERT_cond = (cond);`). The locals are declared with `auto` in C23,
  `__auto_type` in the GNU dialects before C23, and `__typeof__` in strict
  modes before C23, where Clang's `-pedantic` warns about `__auto_type`. A
  macro that must work where none of these exist, as one that gives a value
  must in a strict mode or in a constant expression, may do without the locals
  and evaluate an argument more than once, but only as a last resort, once
  everything else has been tried, a `static inline` function included. A macro
  used in its own arguments would shadow its own locals, so the inner result
  goes into a variable first. Its other locals, nested ones such as a loop's
  counter included, are named after it too (`MACRONAME_name`), while those of
  a function that a macro defines are the function's, and take ordinary
  names, which its arguments may use.
- A multi-line macro opens its `do {` or `({` on its `#define` line, indents
  its body one level past the `#define`'s own indentation, and closes with
  `} while (0)` or `})` at that indentation, with one space before each
  backslash (a `#define` at the top level has its body one level in and its
  close at column 0, and one nested a level deep has them a level further).
  A statement expression that builds in strict modes, as in a public header
  or a source library, puts `__extension__` before its `({`, on the same line:

  ```c
  #define WRITE_REG(dev, offset, value) do { \
      __auto_type WRITE_REG_dev = (dev); \
      __auto_type WRITE_REG_offset = (offset); \
      __auto_type WRITE_REG_value = (value); \
      mmio_write32(WRITE_REG_dev->base + WRITE_REG_offset, WRITE_REG_value); \
  } while (0)

  #define MIN(a, b) ({ \
      __auto_type MIN_a = (a); \
      __auto_type MIN_b = (b); \
      MIN_a < MIN_b ? MIN_a : MIN_b; \
  })

  #if defined(__GNUC__)
  #   define SWAP(a, b) do { \
          __auto_type SWAP_a = (a); \
          __auto_type SWAP_b = (b); \
          __auto_type SWAP_value = *SWAP_a; \
          *SWAP_a = *SWAP_b; \
          *SWAP_b = SWAP_value; \
      } while (0)
  #endif

  #if defined(__GNUC__)
  #   define FOO_MIN(a, b) __extension__ ({ \
          __typeof__(a) FOO_MIN_a = (a); \
          __typeof__(b) FOO_MIN_b = (b); \
          FOO_MIN_a < FOO_MIN_b ? FOO_MIN_a : FOO_MIN_b; \
      })
  #endif
  ```

- Any other macro too long for its line puts its body on the lines after its
  `#define`, indented one level past the `#define`'s own indentation, and
  breaks it as code:

  ```c
  #define LIMB_COUNT(bits, power, words) \
      (MAX_BITS(bits, 27 * (words)) + POWER_BITS(power) * 7 / 3)
  ```

- A `#define` whose parameters do not fit on its line breaks them as a wrapped
  function signature does: after its opening parenthesis, each parameter on a
  line of its own, never packing them, one level past the `#define`'s own
  indentation, and its closing parenthesis on a line of its own, at that
  indentation. What would follow that parenthesis on the `#define`'s line
  follows it on its own, such as the `do {` or `({` that a multi-line macro
  opens:

  ```c
  #define FOO_EXCHANGE_PAIR( \
      pair, \
      expected_first, \
      expected_second, \
      desired_first, \
      desired_second \
  ) do { \
      ...
  } while (0)
  ```

## Public headers and libraries

- A library's public headers are those that code outside it includes. A
  source library is one that the projects using it build from its sources,
  as part of themselves, and a compiled library one that is built on its
  own, for them to link against.
- A source library keeps its public headers in a directory named after it in
  `include/`, and its internal headers in its source directory with its `.c`
  files. Its public headers are always reached through the include path and
  included with `<>`, never by paths relative to the including file, by the
  library itself too, while its internal headers are included by paths relative
  to the including file, in `""`. The source directory is on no include path,
  so nothing but those relative paths reaches an internal header, and its name
  takes no `internal` to set it apart from a public one.
- Headers only ever compiled within their own project follow the project
  scheme for include guards (see Preprocessor and headers). Those compiled in
  other projects, which are every library's public headers and all of a
  source library's headers, follow the library scheme: their guards separate
  the path's directories and file name with `_` instead, start with the
  library's name, and define the macro to 1, since C++, which may include
  them, reserves every identifier that contains `__`. Public headers' guards
  follow their paths from `include/`, so that the library's name is not
  repeated (e.g. `FOO_HID_H` for `include/foo/hid.h`, included as
  `<foo/hid.h>`), and a source library's internal headers' guards follow their
  paths from its source directory, after the library's name (e.g.
  `FOO_CLASS_SERIAL_H` for `src/class/serial.h`), never clashing with a public
  header's: a guard that would clash ends in `_INTERNAL`, after the `_H`, as it
  is no part of the file's name (e.g. `FOO_HID_H_INTERNAL` for `src/hid.h`
  beside `include/foo/hid.h`), and no other guard does.
- In a public header that C++ builds, what takes a language linkage, the
  declarations of functions and of variables with external linkage, sits in an
  `extern "C"` block, opened and closed under `#ifdef __cplusplus`, but where
  only C builds it, as under `#ifndef __cplusplus`. Nothing else needs the
  block: macros, types, typedefs, and `static` functions may sit in it or out
  of it, while `#include`s stay out of it, as the C++ headers that they may
  bring in cannot take a C linkage. A header may have more than one such
  block, each opening and closing in the same branch:

  ```c
  #ifndef FOO_HID_H
  #define FOO_HID_H 1

  #include <stdint.h>

  #define FOO_HID_VERSION 2

  #ifdef __cplusplus
  extern "C" {
  #endif

  uint32_t foo_hid_version(void);
  extern int foo_hid_errors;

  #ifdef __cplusplus
  }
  #endif

  #ifdef __cplusplus
  #   include <foo/hid.hpp>
  #endif

  #endif
  ```

- Public headers are valid C++ too: they avoid what C++ lacks, such as
  `restrict` (spelled through a macro, as below), `_Static_assert`, `_Alignas`,
  `_Noreturn`, `noreturn` from `<stdnoreturn.h>`, compound literals, and
  implicit conversions from `void *`. Their static assertions use the
  negative-array trick (see Scope and standards), the one form that every
  standard of both languages accepts. No member of their structures is named
  after a typedef that the structure uses, as C++ rejects the member for
  changing what the name means inside the structure:

  ```c
  typedef void (*foo_hid_handler)(struct foo_hid_report *report);

  // Banned: rejected as C++.
  struct foo_hid_driver {
      foo_hid_handler foo_hid_handler;
  };

  // Allowed.
  struct foo_hid_driver {
      foo_hid_handler handler;
  };
  ```

- Public headers name nothing after a keyword of either language, counting
  every standard of each and their GNU dialects, which GCC and Clang compile
  by default, nor does the rest of a source library, which C alone builds,
  after one of C: such a name takes another name, or keeps the keyword's with
  a trailing underscore in the language whose keyword it is and only there,
  under `#ifdef __cplusplus` where one of the two lacks it. `class` is a
  keyword of C++ alone and `restrict` one of C alone, while `default` is one
  of both, and so are `bool`, which C23 made one, and `typeof`, which C23,
  GNU C, and GNU C++ have:

  ```c
  struct foo_hid_report {
  #ifdef __cplusplus
      uint8_t class_;
      uint8_t restrict;
  #else
      uint8_t class;
      uint8_t restrict_;
  #endif
      uint8_t default_;
      uint8_t bool_;
      uint8_t typeof_;
  };
  ```

- A compiled library's public headers build as every C standard from C89
  on, or from C99 where the library cannot work without a C99 feature, such
  as fixed-width integers. A source library, its public headers included,
  builds as every C standard from its minimum on, which is C99 at least. A
  public header that needs C99, and every header of a source library, stops
  C89 builds with an `#error` that leaves C++ builds alone, as public headers
  stay valid C++, and a library whose minimum is a later standard stops the
  builds below it alike, its `#error` naming that standard:

  ```c
  #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
  #   error "Foo needs C99 or later."
  #endif
  ```

  For a minimum of C11:

  ```c
  #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 201112L)
  #   error "Foo needs C11 or later."
  #endif
  ```

- Public headers build as every C++ standard from C++98 on, or from a later
  one where the library cannot work without one of its features, which the
  header then asks for with an `#error` that leaves C builds alone:

  ```c
  #if defined(__cplusplus) && __cplusplus < 201103L
  #   error "Foo needs C++11 or later."
  #endif
  ```

- Building as C++ asks of a public header what building as C asks of all code
  (see Scope and standards): no errors, and no warnings under `-Wall -Wextra`,
  and `-pedantic` strictly, built as a header, and nothing more. A public
  header is C code that C++ also builds, not C++ code: what only further
  warnings flag, such as those that Clang's `-Weverything` turns on, or GCC's
  `-Wold-style-cast` and `-Wuseless-cast`, which take what is ordinary C for a
  fault in C++, is never changed for them. Its casts stay C ones, never C++
  casts, and never a `<stdint.h>` macro such as `UINT32_C()` in place of a cast
  (see Types and literals):

  ```c
  #define FOO_HID_ENABLED ((uint32_t)1 << 31)

  // Banned: rewritten for warnings that C++ builds need not heed.
  #define FOO_HID_ENABLED (UINT32_C(1) << 31)
  #define FOO_HID_ENABLED (static_cast<uint32_t>(1) << 31)
  ```

- A header that cannot test the standard in those forms, such as a header of
  the C standard library, which C++ builds against the revision of C that
  another header works out for each C++ standard, tests it as it must, still
  with an `#error` alone in its branch, and its project's linter configuration
  gives its minimums (see `STYLE_LINT.md`):

  ```c
  #include <foo/revision.h>

  #if FOO_REVISION < 199901L
  #   error "Foo needs C99 or C++11 or later."
  #endif
  ```

- Public headers and source libraries switch on the C or C++ standard only
  where they cannot do without it, beyond the `#error`s that stop builds as a
  standard too old for them, and write instead the forms that every standard
  they build as accepts (e.g. a static assertion by the negative-array trick,
  rather than `_Static_assert` under `#if __STDC_VERSION__ >= 201112L`).

- Every `.c` file of a source library, though never a header, stops C++
  builds with an `#error`, whatever its message, in a block of its own or at
  the head of a chain of conditions:

  ```c
  #ifdef __cplusplus
  #   error "This file is C, not C++."
  #endif
  ```

- What comes before the `#error`s that stop builds as a standard too old for
  a public header or a file of a source library builds as the oldest
  standards of both languages, C89 and C++98, strictly and without warnings,
  so that every build gets as far as the `#error` that says what it needs.
  The only comments before them are the license header and the notices after
  it, which take the form of `/* */` ones (see Comments), as C89 has no `//`,
  even where the file's other comments are `//` ones. Every other comment,
  such as the overview that opens a file, comes after the checks:

  ```c
  /* SPDX-License-Identifier: 0BSD
   *
   * Copyright (C) 2026 Example Author
   * ...
   */

  #ifdef __cplusplus
  #   error "This file is C, not C++."
  #elif !defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L
  #   error "Foo needs C99 or later."
  #endif

  // The file's overview, as every comment after the checks, is a // one.
  ```

- Public headers build with any C or C++ compiler, and the rest of a source
  library with any C compiler, unless their project says otherwise. The GNU
  features they use go through prefixed macros, defined to the feature under
  a condition that only GCC and Clang meet, such as `#if defined(__GNUC__)`,
  which both define, or the `#else` of `#ifndef __GNUC__`, and to nothing
  elsewhere, and only where their absence is harmless, as for `noreturn` in
  public headers. Exact layouts come from `#pragma pack(push, 1)` and
  `#pragma pack(pop)` rather than `packed`.
- Attribute names in public headers and source libraries take double
  underscores, as do format archetypes and C23 vendor prefixes, so that no
  macro of their users can clash with them (e.g.
  `__attribute__((__format__(__printf__, 1, 2)))`, `[[__nodiscard__]]`,
  `[[__gnu__::__format__(__printf__, 1, 2)]]`):

  ```c
  #ifndef FOO_HID_H
  #define FOO_HID_H 1

  #if !defined(__cplusplus) && (!defined(__STDC_VERSION__) || __STDC_VERSION__ < 199901L)
  #   error "Foo needs C99 or later."
  #endif

  #include <stddef.h>
  #include <stdint.h>

  #if defined(__GNUC__)
  #   define FOO_NORETURN __attribute__((__noreturn__))
  #else
  #   define FOO_NORETURN
  #endif

  #if !defined(__cplusplus)
  #   define FOO_RESTRICT restrict
  #elif defined(__GNUC__)
  #   define FOO_RESTRICT __restrict
  #else
  #   define FOO_RESTRICT
  #endif

  #ifdef __cplusplus
  extern "C" {
  #endif

  #pragma pack(push, 1)
  struct foo_hid_report_header {
      uint8_t id;
      uint16_t length;
  };
  #pragma pack(pop)

  FOO_NORETURN void foo_hid_panic(const char *message);
  size_t foo_hid_read(void *FOO_RESTRICT buffer, size_t size);

  #ifdef __cplusplus
  }
  #endif

  #endif
  ```

## Inline assembly

- `asm` statements are written `asm` in the GNU dialects and `__asm__` in
  strict modes (see Scope and standards), with a space before the parenthesis
  (see Spacing).
- Every `asm` statement in a function is `volatile`, so that all of them read
  alike and adding an operand later never changes what the compiler may drop
  or move, while file-scope `asm`, which takes no qualifier, never is.
- An `asm` statement in a function clobbers `"memory"`, unless careful
  consideration shows that the compiler may keep values in registers and move
  memory accesses across it (e.g. `pause`, or a `cpuid` whose results are all
  operands).
- Each operand of an `asm` statement takes a name,
  `[name] "constraint"(value)`, usually that of what it holds, by which its
  template refers to it, `%[name]`, with any modifier before the bracket (e.g.
  `%w[port]`), never by its number, which shifts whenever an operand comes or
  goes and says nothing of what the operand is. Only a very good reason keeps
  numbers, as an exception that the linter's configuration records with that
  reason.
- A local register variable, a variable that names its register
  (`register uintptr_t value asm ("a0")`, `__asm__` in strict modes), exists
  only to carry a value into or out of one extended `asm` statement, as one of
  its operands. GCC's manual gives that as its only supported use, and the
  contents of the register as not guaranteed anywhere else, as declaring the
  variable does not reserve the register. Its warning is the reason for the
  rules below: "a register (for example r0) can be call-clobbered by
  subsequent code, including function calls and library calls for arithmetic
  operators on other variables (for example the initialization of p2)".
  Code that works against these rules works by happenstance, and may stop
  working with any change around it or any new compiler:
  - The value that a register variable is initialised with, or assigned, needs
    no code that could call a function or a library routine. It is one of
    these, with any conversion between integer, enumeration, and pointer
    types: a variable or a parameter, but not another register variable or an
    `_Atomic` object; a constant or a constant expression, which the compiler
    works out itself; an enumerator; the address of a variable or a function;
    a load through a pointer, or of a member that is not a bit-field, of any
    of these; or an element of an array at a constant index. Anything else is
    worked out into an ordinary local first, whose name the register variable
    then takes: arithmetic on a variable, a comparison, a conversion to or
    from a floating type or to `bool`, a call, and an element at a variable
    index all may call a library routine (e.g. a division, a 64-bit
    multiplication, or a floating conversion on a core without the
    instruction), which may change the registers that the register variables
    before it were given. A load is one of those only where what it reads has
    a type aligned at least at its size, lies in no other address space, and,
    wider than a byte, lies in no packed structure or union, at any depth: on
    a core without unaligned accesses, or for another address space such as
    AVR's flash, such a load is itself a call (e.g. `__aeabi_uread4` or
    `__xload_2`). A structure or a union is never the value, as its copy may
    be a call of `memcpy`.
  - The register variables of an `asm` statement are declared together,
    immediately before it, with nothing else between them and it, and each is
    one of its operands. Where a register variable is used again, it is
    assigned likewise, immediately before the `asm` statement that takes it.
  - A register variable is neither `const` nor `volatile`: with `const`, the
    compiler may put its initialiser in the operand's place, in another
    register.

  ```c
  uintptr_t address = (uintptr_t)buffer + offset;
  register uintptr_t extension asm ("a7") = SBI_EXTENSION_DEBUG_CONSOLE;
  register uintptr_t function asm ("a6") = SBI_DEBUG_CONSOLE_WRITE;
  register uintptr_t length asm ("a0") = count;
  register uintptr_t base asm ("a1") = address;
  register uintptr_t base_high asm ("a2") = 0;
  asm volatile (
      "ecall"
      : [length] "+r"(length), [base] "+r"(base)
      : [extension] "r"(extension), [function] "r"(function), [base_high] "r"(base_high)
      : "memory"
  );

  // Banned: arithmetic as the value of a register variable, which may call a
  // library routine after a0 was given its value.
  register uintptr_t length asm ("a0") = count;
  register uintptr_t base asm ("a1") = (uintptr_t)buffer + offset;
  ```

- An `asm` statement in a function trades values with C only through its
  operands, and declares everything else it does, as all the compiler knows
  of its instructions is what its operands and clobbers say:
  - Every register whose value from C its instructions read is an input
    operand's, and they leave an input operand's register as it was. GCC's
    manual: "Do not modify the contents of input-only operands (except for
    inputs tied to outputs). The compiler assumes that on exit from the asm
    statement these operands contain the same values as they had before
    executing the statement." A register that they read and then change is
    an input and output operand (`+`), or an input tied to an output by a
    matching constraint.
  - Every register they leave a value in for C is an output operand's, and
    one they write before they read the last input is early-clobbered (`=&`),
    as GCC "may allocate the output operand in the same register as an
    unrelated input operand, on the assumption that the assembler code
    consumes its inputs before producing outputs".
  - Every other register they change, by name or as instructions such as
    `syscall` or `cpuid` do without naming it, is a clobber, but for those
    that the compiler never allocates, such as the stack pointer, the zero
    register, and system and control registers. Memory they read or change is
    an operand's (`m`), or the `"memory"` clobber covers it (see above), and
    flags they change are clobbered as `"cc"`, which GCC takes on every
    machine.
  - Nothing else passes between them and C: a register outside the operands
    holds whatever the compiler left there, and a register changed without a
    word may be one where it keeps a value. GCC's manual lists, as uses of
    register variables that are explicitly not supported, "Passing parameters
    to or from Basic asm", "Passing parameters to or from Extended asm
    without using input or output operands", and "Passing parameters to or
    from routines written in assembler (or other languages) using
    non-standard calling conventions", and the same holds without register
    variables. So such a statement never takes a parameter of its function
    from the register that the calling convention passed it in, rather than
    as an input operand, never leaves a result in a register for its
    function's caller, and never exists only to leave values in registers for
    later code. A function whose parameters or result go in registers that C
    does not use for them is an entry in assembly, at file scope or naked,
    that calls a C core.
  - Basic `asm` in a function, which has no operands or clobbers, uses no
    register that the compiler allocates.

  File-scope `asm` stands outside these rules: it runs in no function of the
  compiler's, so it reads and writes global objects by their symbols, and the
  entries it defines follow their calling conventions themselves. A naked
  function stands outside them too, its `asm` being the whole function, with
  all registers its own by its calling convention.

- A naked function holds basic `asm` statements alone, with no operands, no
  clobbers, and no other statement, as GCC's manual supports nothing else
  there: "Only basic asm statements can safely be included in naked
  functions. While using extended asm or a mixture of basic asm and C code
  may appear to work, they cannot be depended upon to work reliably and are
  not supported." Clang takes operands there, but refuses any other C code
  and any use of the parameters.

  ```c
  // Banned: the double comes in $f16 and the result goes back in $f0, and
  // neither is an operand: the compiler may have changed $f16 already, and
  // may change $f0 before the function returns.
  uint64_t convert(void) {
      uint64_t bits;

      asm volatile ("stt $f16, %[bits]" : [bits] "=m"(bits) :: "memory");
      bits = widen(bits);
      asm volatile ("ldt $f0, %[bits]" :: [bits] "m"(bits) : "memory");
      return bits;
  }
  ```

- Local labels in an `asm` statement in a function are relative numbered ones
  (e.g. `1:`, jumped to as `1b` or `1f`), as a named one is defined twice
  wherever the compiler duplicates the statement, as it does when it inlines
  its function twice, while file-scope `asm` uses `.L` names, which the
  assembler keeps out of the object's symbols. File-scope `asm` that a macro
  builds anew for each of its uses may keep numbered labels where there is a
  reason, such as `.L` names that each expansion would otherwise have to paste
  together, as an exception that the linter's configuration records with that
  reason.
- An `asm` statement that fits on one line and has a single instruction stays
  on one line, with adjacent colons written together. A macro that stands for
  several instructions counts as several:

  ```c
  asm volatile ("cli" ::: "memory");
  asm volatile ("outb %[value], %[port]" :: [value] "a"(value), [port] "Nd"(port) : "memory");
  ```

- Any other `asm` statement is laid out like a call: it breaks after the
  opening parenthesis, with its template one instruction per line and each
  operand section on a line of its own, an empty one being a lone `:`,
  indented one level, and the closing parenthesis on its own line. The
  template's literals stay one instruction each, even where they would fit on
  one line together, and each but the last ends its instruction with `\n\t`,
  never with `;` or anything else. A constraint is followed by its operand's
  parenthesis with no space between them (e.g. `"r"(value)`, not
  `"r" (value)`):

  ```c
  asm volatile (
      "vmreadq %[field], %[value]\n\t"
      "setab %[ok]"
      : [value] "=r"(value), [ok] "=qm"(ok)
      : [field] "r"(field)
      : "cc"
  );

  asm volatile (
      "lgdtq %[gdtr]\n\t"
      "ltrw %[selector]"
      :
      : [gdtr] "m"(*gdtr), [selector] "r"(selector)
      : "memory"
  );
  ```

- An operand section too long for its line goes on over the lines after it,
  with its operands the same number to each line, the most that fit on every
  line (see Line length and wrapping), those of each further line lined up
  with those of the first, just past its `: `:

  ```c
  asm volatile (
      "cpuid"
      : [eax] "=a"(leaf_registers->eax), [ebx] "=b"(leaf_registers->ebx),
        [ecx] "=c"(leaf_registers->ecx), [edx] "=d"(leaf_registers->edx)
      : [leaf] "a"(leaf), [subleaf] "c"(subleaf)
  );
  ```

- An `asm` of more than one instruction, whether a statement or at file
  scope, never puts them on one line or in one string literal, even where
  they would fit: each instruction is a literal of its own, on a line of its
  own, and so is each piece, literal or macro, of a template that a macro
  builds or takes as an argument. An argument that only names a macro of
  instructions shares lines as other arguments do (e.g.
  `STUB("entry", SAVE_REGISTERS, RESTORE_REGISTERS)`). A Hexagon packet, the
  instructions that issue together, counts as one instruction, written on one
  line as its assembly has it (e.g. `"{ r0 = add(r1, r2); jumpr r31 }"`):

  ```c
  // Banned: two instructions in one literal, or on one line.
  asm volatile ("cli\n\thlt");
  asm volatile ("cli\n\t" "hlt");

  // Allowed.
  asm volatile (
      "cli\n\t"
      "hlt"
      :
      :
      : "memory"
  );
  ```

- On x86, every instruction of a template that has an operand size takes its
  size suffix (e.g. `movq`, `setab`, `ltrw`): without one, GNU as guesses 32
  bits with only a warning where Clang refuses to assemble, and `iret`,
  `sysret`, and `lret` silently assemble to their 32-bit forms in 64-bit
  code.
- The directives of a template take the spellings that assembly files settle
  on among equivalent ones (see `ASM_STYLE.md`), such as `.globl` rather than
  `.global`, `.short` rather than `.word` or `.hword`, `.balign` rather than
  `.p2align`, and `%progbits` rather than `@progbits`.

## Comments

- Comments are sparse: explain a non-obvious *why*, never restate the *what*.
  Don't narrate; avoid useless comments. Be as terse as possible, in full
  sentences, with a capital letter and a full stop, but for a sentence that
  starts with a name from code, which keeps the name's case (e.g.
  `// memcpy() is not available here, so copy by hand.`).
- A comment that describes the code below it sits right above that code, with
  no blank line between them. One that describes no single block below it may
  take one: a note that something is left out, the comment that opens a file at
  its very top, one that covers several blocks below it, such as a section's
  title or overview, and the license header and the notices after it.
- `//` comments, with one space after the `//`, are allowed, and preferred to
  `/* */` ones, for every comment but those in a public header that builds as
  C89, which has no `//`, those before the `#error`s that stop builds as a
  standard too old for a public header or a file of a source library, which C89
  builds too (see Public headers and libraries), those inside the body of a
  macro, where the backslash that ends a line would join the next one to a `//`
  comment, and short notes inside a line of code, which need not be sentences
  (e.g. `set_mode(device, /* blocking */ true);`). A comment on part of a
  macro's body goes inside the body, on lines of its own.
- A file that has a license header, as the files of a project that uses them
  do, opens with it, a comment like any other, which follows these rules: its
  SPDX license identifier, then its copyright lines and license text, with an
  empty `//` line, never a blank one, wherever a line separates them. The
  notices of code drawn from other projects follow it, as comments of their
  own. No file needs one where its project does without them:

  ```c
  // SPDX-License-Identifier: BSD-2-Clause AND ISC
  //
  // Copyright (C) 2026 Example Author
  //
  // Redistribution and use in source and binary forms, with or without
  // modification, are permitted provided that the following conditions are met:
  // ...

  // Parts of this file are derived from OpenBSD's sys/dev/usb/if_urndis.c:
  //
  // Copyright (c) 2010 Another Author <another@example.org>
  //
  // Permission to use, copy, modify, and distribute this software for any
  // ...
  ```

- A file whose comments are `/* */` ones, such as a public header that builds
  as C89, and a file whose license header comes before the `#error`s that stop
  builds as a standard too old for it, as in public headers and source
  libraries, give their license headers the same form in one `/* */` comment:
  its SPDX license identifier on its first line, then its copyright lines and
  license text, an empty ` *` line wherever a line separates them, its lines
  after the first starting with a `*` under the `*` of its `/*`, and a space
  before any text, and its `*/` on a line of its own, under it too. The notices
  of code drawn from other projects take the same form. Their text fills its
  lines as any comment's does, up to column 79, the ` * ` that starts each line
  counting towards it:

  ```c
  /* SPDX-License-Identifier: 0BSD
   *
   * Copyright (C) 2026 Example Author
   *
   * Permission to use, copy, modify, and/or distribute this software for any
   * purpose with or without fee is hereby granted.
   * ...
   */
  ```

- A file has at most one SPDX license identifier, the one that opens its
  license header, as the tools that read them expect: the licenses of code
  drawn from other projects join it in one expression (e.g.
  `BSD-2-Clause AND ISC`), and their notices keep none of their own.
- A comment that labels an entry of a table, gives what bytes encode, titles
  the section of code below it or a group of definitions, notes what a field
  holds, or is a file's SPDX license identifier or a copyright line need not
  be a sentence (e.g. `// Valve Steam Deck (Jupiter)`, `// Transfers`,
  `// bmRequestType`, `// 5 to 8`, `// SPDX-License-Identifier: 0BSD`,
  `// Copyright (C) 2026 Example Author`). A copyright line stays a line of
  its own, as do the lines indented under it that continue it, and a sentence
  may introduce copyright lines with a colon, as a notice of code drawn from
  another project does.
- A marker that brackets code drawn from another project (e.g.
  `// BEGIN FreeBSD sys/dev/usb/usb.h`, and the `// END` that closes it) is a
  tag, not a sentence: it stays whole on a line of its own, even past column
  79, so that a search finds it, and it may sit directly above or below
  another comment without joining it. So is the `// FALLTHROUGH` that marks a
  case falling through into the next, in code that compilers other than GCC
  and Clang build too (see Control flow).
- The `BEGIN` and `END` markers bracket derived code, with any comments on it,
  never comments alone: what is taken with no code of its own, such as a check
  left out, gets a comment saying where it comes from and no markers.
- A `/* */` comment that spans several lines continues its text under the
  text of its first line, without stars, but for those of a license header
  and of notices (see above):

  ```c
  /* The buffer must stay valid until the transfer completes, as the controller
     reads it by DMA. */
  ```

- Comments wrap to fill their lines up to column 79, comment markers and
  indentation included, which they never run past, even where the code beside
  them may. Only what cannot be broken, such as a long URL, may run past it. A
  quotation that does not fit on what is left of a line goes whole onto the
  next, where it fits there, rather than breaking. The `*/` that closes a
  `/* */` comment counts too, so a last word that would fit on the line before
  only without it goes on a line of its own, with it:

  ```c
  /* Workaround: Clang 6 to 19, all targets: it does not define __INT8_C() and
     the others, only the suffixes that they append, which GCC does not
     define. */
  ```
- A trailing comment that would run past column 79 goes on its own line above
  the code instead, and where it is one of a list or a repeated pattern (the
  fields of a structure, the items of a list, a run of definitions or of like
  statements), so does every trailing comment of it, so that they stay alike:

  ```c
  // The controller ignores writes for 2 ms after a reset.
  write_register(controller, REG_RESET, 1);

  struct usb_setup_packet {
      // bmRequestType
      uint8_t request_type;
      // bRequest
      uint8_t request;
      // wLength, the most bytes that the data stage transfers
      uint16_t length;
  };
  ```

- Comments describe the code as it is, never its history: they are not a
  changelog. No "previously", "now", "fixed", or "changed to" about the code's
  past, though "now" about run time (at that point, or from then on) and
  "fixed" as a term (a fixed delivery mode, fixed-range MTRRs) are fine.
  Saying why an obvious alternative isn't used is fine too:

  ```c
  // Allowed: why the obvious alternative isn't used.
  // rep movsb faults on some early CPUs, so copy by words.

  // Banned: history.
  // Previously used rep movsb; changed after the fault bug was found.
  ```

## Prose

- Use British spelling everywhere, in prose, comments, and identifiers alike,
  C's own terms included (e.g. "initialiser", "behaviour",
  `initialise_colour_table()`), except for "license", which is conventionally
  spelled that way even as a noun, and for "center", "artifact", and
  "enrollment". What a specification or an interface defines, such as its
  functions, registers, fields, flags, and values, keeps the spelling it gives
  it, identifiers named after it included (e.g. `COLOR_SELECT` for a register
  that a datasheet calls Color Select), while its general terms take British
  spelling, as C's own do (e.g. a signalling NaN, though
  `__builtin_issignaling()` keeps its name).
- Use the Oxford comma whenever possible, that is, before the conjunction of a
  list's last item: a list with no conjunction there needs none.
- A sentence's own punctuation goes after a closing quotation mark, while
  what belongs to the quotation stays inside it (e.g.
  `the datasheet calls it "the holding register".`,
  `the prompt asks "continue anyway?" first.`), and after a closing
  parenthesis, whatever the parenthesis holds (e.g. `(see the datasheet).`,
  `(the datasheet says so; we follow it).`), but for a parenthesis that is a
  sentence of its own, or several, standing between sentences, which keeps
  its full stop inside, as English has it (e.g.
  `(The datasheet says so. We therefore follow it.)`).
- A citation of part of a document, such as a specification, a datasheet, or
  another project's file, names the document's version, whatever form that
  takes (a revision, a release, a date, a document number, a commit), before
  the part it points to, whatever that is (a section, a table, a page, a
  paragraph), never after it (e.g. `USB 3.2 revision 1.1, Table 7-12` and
  `xHCI 1.2, 4.19.1.1.2`, not `Table 7-12 of USB 3.2 revision 1.1` or
  `xHCI section 4.19.1.1.2 (revision 1.2)`).
- Documentation files keep their lines to 79 columns, as comments do, wherever
  possible: what cannot be broken, such as a Markdown link or a line of an
  example's code, may run past it.
- Stick to ASCII: avoid em-dashes and other non-ASCII characters in code,
  comments, and documentation, unless the non-ASCII character is essential to
  the work.
