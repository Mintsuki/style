# Assembly style rules

Exceptions to these rules can be made where there is a good rationale for them.
Code taken from a template keeps the template's form, unless that is broken or
has undefined behaviour.

The linter's configuration for a project (see `STYLE_LINT.md`) is kept out of
the project's tree by default, and committed in the project only where the user
says so.

## Scope and standards

- These rules cover assembly, on any architecture. Assembly sources are `.S`
  files, run through the C preprocessor, written in the GNU assembler syntax
  of their architecture (AT&T syntax on x86), and assembling with both GNU as
  and Clang's integrated assembler, never relying on what only one of them
  accepts.

## Layout

- No hard tabs. Spaces for indentation and alignment, 4 per indentation level.
- Never align separate lines into columns, whether operands, directives'
  values, macro values, trailing comments, or line-continuation backslashes,
  so that a change never forces its neighbours to change too. Lining up a
  statement's own continuation lines, as Line length and wrapping requires, is
  the one exception:

  ```asm
  // Banned: separate lines padded into columns.
  #define PORT_DATA   0x60
  #define PORT_STATUS 0x64
      movq $0,   %rax
      movq $512, %rcx

  // Allowed: one statement's continuation lines.
  .short IMAGE_FILE_EXECUTABLE_IMAGE | IMAGE_FILE_LINE_NUMS_STRIPPED | IMAGE_FILE_32BIT_MACHINE \
       | IMAGE_FILE_DEBUG_STRIPPED
  ```

- Labels and directives start at column 0, and instructions are indented 4
  spaces wherever they are, inside `.macro`, `.rept`, and other block
  directives too, never further to follow a loop or other logic, as assembly
  has no structure for indentation to show. One space goes between a mnemonic
  and its operands.
- Mnemonics, registers, directives, and hex digits are lowercase, the `0x` of
  a hex literal included (e.g. `movq $0xff, %rax`, not `MOVQ $0xFF, %RAX`).
- No trailing whitespace, a newline at the end of every file, and no runs of
  blank lines.

## Line length and wrapping

- Lines of code are at most 99 columns long, while comments never run past
  column 79 (see Comments).
- A statement too long for its line goes on over the next with a backslash,
  breaking before an operator, which starts the continuation line, hanging so
  that what follows it lines up with the start of the operand it continues, or
  just inside the parenthesis it is in:

  ```asm
  .short IMAGE_FILE_EXECUTABLE_IMAGE | IMAGE_FILE_LINE_NUMS_STRIPPED | IMAGE_FILE_32BIT_MACHINE \
       | IMAGE_FILE_DEBUG_STRIPPED
  ```

## Naming

- Labels and other symbols are lowercase snake case, past a local label's
  `.L` (e.g. `wait_input_empty`, `.Lpoll`), and so are a macro's parameters,
  which may also be a single capital letter, while macros are uppercase snake
  case (e.g. `PORT_STATUS`).
- File names are lowercase snake case too (e.g. `serial_port.S`), but for a
  file named after its project, which keeps the project's name (e.g.
  `freestanding-lgrt.S`).
- A library's global symbols start with its name (e.g. `foo_hid_entry`), all
  of a source library's included, since they share the names of the program
  they are built into, but for those reserved to the implementation that an
  ABI gives (e.g. `__udivdi3`). A library whose names take a prefix other
  than its name (e.g. `efi_` for a UEFI library) uses that prefix wherever
  these rules speak of the library's name.
- In a program, the symbols that a file makes global start with the file's
  name, as a library's start with the library's (e.g. `serial_port_open` in
  `serial_port.S`). A file named after its project keeps the project's names
  instead, and a program's entry points keep those that their platform fixes
  (e.g. `_start`, or `efi_main` for a UEFI application's entry stub). Where
  there is a good reason, a global symbol goes without the prefix: names that
  a specification gives, standard and idiomatic ones (e.g. `memcpy`), and
  those that another program's interface names. A file's local labels and
  macros need no prefix, and may share names with other files'.

## Preprocessor and headers

- The `<>` includes come in groups, each sorted by path in byte order (the
  order `LC_ALL=C sort` gives): the headers of the libraries the project
  uses, then the project's own, in one block with no empty lines between the
  groups. A source library's internal headers, included with `""` by their
  paths relative to the including file, come after every `<>` include, set
  apart by one empty line, as a group of their own, sorted as the others are.
- Every file includes each header that defines something it uses, never
  relying on another header to include it, unless that header is meant as an
  umbrella over others, and it includes no other header.
- A header that assembly includes holds nothing but macros, or keeps the rest
  under `#ifndef __ASSEMBLER__`, which GCC and Clang define for assembly, and
  the constants it shares with C are plain literals, with neither cast nor
  suffix, as assembly can parse neither (e.g. `#define MSR_EFER 0xc0000080`):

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

  ```asm
  #if defined(__x86_64__)
  #   define WORD_SIZE 8
  #else
  #   define WORD_SIZE 4
  #endif

  #if defined(ARCH_HAS_IO_PORTS)
  #define PORT_STATUS 0x64

  .Lpoll:
      inb $PORT_STATUS, %al
  #else
  #   define PORT_STATUS 0
  #endif
  ```

- A comment among the directives of a branch that holds nothing but
  directives sits at their level, where their names start, 4 columns per
  level, as a comment above an instruction sits at its indentation.
- A branch whose directives are indented, as it holds nothing but directives,
  takes no blank line after the directive that opens it, nor before the one
  that ends it.

- A condition of `#if` or `#elif` too long for its line breaks before an
  operator, first at the one that binds loosest, each line but the last
  ending with a backslash, its hanging operators lined up on the start of the
  condition:

  ```asm
  #if defined(__x86_64__) || defined(__aarch64__) || defined(__powerpc64__) \
   || (defined(__riscv) && __riscv_xlen == 64) || defined(__loongarch64)
  ```

- Whether a single macro is tested with `#ifdef` and `#ifndef` or with
  `#if defined(...)` is a judgement call, made to fit the surrounding code.
- An `#else` or `#endif` takes no comment, whatever the length of its block.
- The messages of `#error` and `#warning` are sentences in string literals,
  with a capital letter and a full stop (e.g. `#error "Foo needs x86-64."`).
- A macro puts parentheses around each use of its parameters, and around its
  whole body when that is an expression (e.g.
  `#define PAGE_ALIGN_UP(x) (((x) + 0xfff) & ~0xfff)`), except where they
  change nothing, as around a use that is stringised or pasted with `##`.
- A macro too long for its line puts its body on the lines after its
  `#define`, indented one level past the `#define`'s own indentation, with
  one space before each backslash, and breaks it as code.

## Instructions and directives

- On x86, every instruction that has an operand size takes its size suffix
  (e.g. `movq`, `setab`, `ltrw`): without one, GNU as guesses 32 bits with
  only a warning where Clang refuses to assemble, and `iret`, `sysret`, and
  `lret` silently assemble to their 32-bit forms in 64-bit code.
- Every function gets `.type name, %function` and `.size name, . - name` on
  ELF targets, and every global data label `.type name, %object` and a `.size`
  after its data (e.g. `.size name, . - name`), as compilers give them.
  `%function` and `%object` work on every architecture, where `@function` and
  `@object` fail on 32-bit ARM.
- Alignment uses `.balign`, never `.align`, whose operand means bytes on some
  architectures and a power of two on others.
- A directive that has equivalent spellings takes the one these rules settle
  on, which both GNU as and Clang's integrated assembler take:
  - `.globl`, not `.global`;
  - `.short` for 2 bytes, `.long` for 4, and `.quad` for 8, not `.hword`,
    `.value`, `.2byte`, `.int`, `.4byte`, `.8byte`, `.dword`, or the `.dc`
    forms, nor `.word`, whose size differs by architecture;
  - `.asciz`, not `.string`;
  - `.space`, not `.skip` or `.zero`;
  - `.set`, not `.equ` or `name = value`;
  - `.balign`, not `.p2align`;
  - `.section .text`, `.section .data`, and `.section .bss`, not `.text`,
    `.data`, or `.bss`, as `.rodata` has no such shorthand;
  - `%progbits`, `%nobits`, `%function`, and `%object`, not their `@` forms,
    as `@` starts a comment on ARM;
  - `.float`, not `.single`;
  - `.if` and `.ifndef`, not `.ifne` and `.ifnotdef`.

  The templates of C's `asm` take the same spellings.
- Local labels are `.L` names.

An x86-64 example:

```asm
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
```

## Comments

- Comments are the C preprocessor's, `//` and `/* */`, which it strips, never
  `#` or the architecture's own comment character: a trailing `#` breaks on
  ARM and AArch64, and one at the start of a line can read as a preprocessor
  directive.
- A comment on a line of its own takes the indentation of the line it
  describes: column 0 above a label or a directive, 4 above an instruction.
- Comments are sparse: explain a non-obvious *why*, never restate the *what*.
  Don't narrate; avoid useless comments. Be as terse as possible, in full
  sentences, with a capital letter and a full stop, but for a sentence that
  starts with a name from code, which keeps the name's case (e.g.
  `// cpuid clobbers %rbx, which the caller expects to keep.`).
- A comment that describes the code below it sits right above that code, with
  no blank line between them. One that describes no single block below it may
  take one: a note that something is left out, the comment that opens a file at
  its very top, one that covers several blocks below it, such as a section's
  title or overview, and the license header and the notices after it.
- `//` comments, with one space after the `//`, are preferred to `/* */` ones,
  for every comment but those inside the body of a macro, where the backslash
  that ends a line would join the next one to a `//` comment, and short notes
  inside a line of code, which need not be sentences (e.g.
  `.long 0x1000, /* flags */ 0`). A comment on part of a macro's body goes
  inside the body, on lines of its own.
- A file that has a license header, as the files of a project that uses them
  do, opens with it, a comment like any other, which follows these rules: its
  SPDX license identifier, then its copyright lines and license text, with an
  empty `//` line, never a blank one, wherever a line separates them. The
  notices of code drawn from other projects follow it, as comments of their
  own. No file needs one where its project does without them:

  ```asm
  // SPDX-License-Identifier: BSD-2-Clause AND ISC
  //
  // Copyright (C) 2026 Example Author
  //
  // Redistribution and use in source and binary forms, with or without
  // modification, are permitted provided that the following conditions are met:
  // ...

  // Parts of this file are derived from OpenBSD's sys/arch/amd64/amd64/vector.S:
  //
  // Copyright (c) 2010 Another Author <another@example.org>
  //
  // Permission to use, copy, modify, and distribute this software for any
  // ...
  ```

- A file has at most one SPDX license identifier, the one that opens its
  license header, as the tools that read them expect: the licenses of code
  drawn from other projects join it in one expression (e.g.
  `BSD-2-Clause AND ISC`), and their notices keep none of their own.
- A comment that labels an entry of a table, gives what bytes encode, titles
  the section of code below it or a group of definitions, notes what a field
  holds, or is a file's SPDX license identifier or a copyright line need not
  be a sentence (e.g. `// DOS stub`, `// Exception vectors`, `// e_lfanew`,
  `// 5 to 8`, `// SPDX-License-Identifier: 0BSD`,
  `// Copyright (C) 2026 Example Author`). A copyright line stays a line of
  its own, as do the lines indented under it that continue it, and a sentence
  may introduce copyright lines with a colon, as a notice of code drawn from
  another project does.
- A marker that brackets code drawn from another project (e.g.
  `// BEGIN FreeBSD sys/amd64/amd64/locore.S`, and the `// END` that closes
  it) is a tag, not a sentence: it stays whole on a line of its own, even past
  column 79, so that a search finds it, and it may sit directly above or below
  another comment without joining it.
- The `BEGIN` and `END` markers bracket derived code, with any comments on it,
  never comments alone: what is taken with no code of its own, such as a check
  left out, gets a comment saying where it comes from and no markers.
- A `/* */` comment that spans several lines continues its text under the
  text of its first line, without stars, but for those of a license header and
  of notices, which take the form that the C rules give them:

  ```asm
  /* The buffer must stay valid until the transfer completes, as the controller
     reads it by DMA. */
  ```

- Comments wrap to fill their lines up to column 79, comment markers and
  indentation included, which they never run past, even where the code beside
  them may. Only what cannot be broken, such as a long URL, may run past it. A
  quotation that does not fit on what is left of a line goes whole onto the
  next, where it fits there, rather than breaking.
- A trailing comment that would run past column 79 goes on its own line above
  the code instead, and where it is one of a list or a repeated pattern (the
  fields of a table, a run of definitions or of like instructions), so does
  every trailing comment of it, so that they stay alike:

  ```asm
      // The controller ignores writes for 2 ms after a reset.
      outb %al, $0x64

  dos_header:
      // e_magic
      .short 0x5a4d
      // e_cblp, the bytes that the file's last page holds
      .short 0x0090
  ```

- Comments describe the code as it is, never its history: they are not a
  changelog. No "previously", "now", "fixed", or "changed to" about the code's
  past, though "now" about run time (at that point, or from then on) and
  "fixed" as a term (a fixed delivery mode, fixed-range MTRRs) are fine.
  Saying why an obvious alternative isn't used is fine too:

  ```asm
  // Allowed: why the obvious alternative isn't used.
  // rep movsb faults on some early CPUs, so copy by words.

  // Banned: history.
  // Previously used rep movsb; changed after the fault bug was found.
  ```

## Prose

- Use British spelling everywhere, in prose, comments, and identifiers alike,
  assembly's own terms included (e.g. "initialiser", "behaviour",
  `initialise_colour_table`), except for "license", which is conventionally
  spelled that way even as a noun, and for "center", "artifact", and
  "enrollment". What a specification or an interface defines, such as its
  instructions, registers, fields, flags, and values, keeps the spelling it
  gives it, symbols named after it included (e.g. `COLOR_SELECT` for a register
  that a datasheet calls Color Select), while its general terms take British
  spelling (e.g. a signalling NaN).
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
  paragraph), never after it (e.g. `SDM 325462-093 Vol. 3A, 13.4.1` and
  `APM 24593 rev. 3.46, 16.3.4`, not `section 13.4.1 of SDM 325462-093` or
  `APM section 16.3.4 (revision 3.46)`).
- Documentation files keep their lines to 79 columns, as comments do, wherever
  possible: what cannot be broken, such as a Markdown link or a line of an
  example's code, may run past it.
- Stick to ASCII: avoid em-dashes and other non-ASCII characters in code,
  comments, and documentation, unless the non-ASCII character is essential to
  the work.
