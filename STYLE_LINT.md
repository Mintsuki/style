# style_lint

`style_lint` checks C code against the rules of `C_STYLE.md`, and assembly
code against those of `ASM_STYLE.md`. It lexes and parses the code itself, so
that it sees the code as written, every branch of every `#if` included, and
asks Clang, through libclang, about what only types can settle. It then
builds the code with GCC and Clang, and assembles it with both assemblers, as
the rules ask. It checks the documentation's prose too, but not the commits
that `GIT_STYLE.md` covers.

## Running it

```sh
python3 -m style_lint --config path/to/style_lint.toml
python3 -m style_lint src/drivers/serial_port.c
python3 -m style_lint --rule 'wrap.*' --rule 'layout.*'
python3 -m style_lint --changed-since origin/trunk
python3 -m style_lint --list-rules
```

Without `--config`, it uses the `style_lint.toml` (or `.style_lint.toml`)
found in the current directory or the nearest one above it. With no files
named, it checks every file the configuration selects. It prints one line
for each finding, as `file:line:column: [rule] message`, and exits with 1
where there are findings, 0 where there are none, and 2 for a problem with
the configuration.

`--changed-since` takes a Git revision, and reports only what the work tree
brings since it: every finding on the lines that it adds or changes, and
elsewhere those that a run over the revision does not make, such as an include
that a change leaves unused, or a prototype whose definition it changes in
another file. It is for code older than the rules, whose changes are to follow
them, as in a CI job that runs it from the commit a change starts at. The two
runs go side by side, the second over a scratch copy of the revision, with the
same configuration, beside what Git does not track in the work tree, such as
fetched headers. A finding whose line has only moved is no new one, nor is that
of a renamed file. Left out as well is what a revert brings, that is, what a
run over a commit that `git revert` made finds, and one over its parent does
not, as a revert stays as Git makes it (see `GIT_STYLE.md`).

`--no-build` skips the checks that run the compilers and assemblers, and
`--no-semantic` those that need libclang. `--json` prints the findings as
JSON, and `--jobs` sets how many compilers and passes of libclang run at once,
by default as many as there are processors.

It needs Python 3.13 or later, the Python bindings of libclang, GCC, Clang,
for the size suffixes of x86 instructions, `llvm-mc`, and, for
`--changed-since`, Git. Without libclang, the checks that need it are skipped
and the rest still run.

## The configuration

A project describes itself in a `style_lint.toml`, kept out of its tree by
default, with `root` naming the project's directory, and committed in the
project, at its root and without `root`, only where the user says so:

```toml
[project]
root = "~/foo"                    # The project's directory.
name = "foo"                      # The project's name.
kind = "source-library"           # "project", "library", or "source-library".
prefix = "foo"                    # A library's prefix (the name, by default).
standards = ["c99", "c11", "c17", "c23"]
freestanding = true
any_compiler = true               # Libraries build with any compiler.
elf = true                        # Assembly targets ELF.
umbrella_headers = ["efi.h"]      # Umbrellas, by path from the include path.
entry_points = ["efi_main"]       # A program's fixed names beside main.

[library]
include_dir = "include"           # Where the public headers are.
source_dir = "src"                # Sources and internal headers: a src/.

[files]
include = ["include/**/*.h", "src/**/*.c", "src/**/*.h", "docs/**/*.md"]
exclude = ["src/vendor/**"]
assembly = ["src/**/*.asm_x86"]   # Assembly that is not in .S files.

[build]
gcc = "gcc"
clang = "clang"
flags = ["-ffreestanding", "-nostdinc", "-isystem", "hdrs/include", "-I", "include"]
asm_flags = []                    # Extra flags for .S files.
cxx_flags = ["-I", "include"]     # For building public headers as C++.
target = "x86_64-unknown-none"    # Clang's --target, where one is needed.
# The targets that the libclang pass runs for, each in turn, by default the
# one target: for code with branches for several architectures.
targets = ["x86_64-unknown-none", { target = "avr", flags = ["-mmcu=atmega2560"] }]

[[build.file]]
paths = ["src/lib/printf.c"]
flags = ["-I", "nanoprintf"]

[[build.file]]
paths = ["src/arch/aarch64/*"]
clang_flags = ["--target=aarch64-unknown-none-elf"]
gcc = "aarch64-linux-gnu-gcc"     # Without it, Clang alone builds these.
gcc_flags = ["-mgeneral-regs-only"]

[[build.file]]
paths = ["include/foo/atomic.h"]
minimum = "c11"                   # Where an #error the linter cannot read
cxx_minimum = "c++23"             # stops the older ones; false for no C++.
```

`standards` lists every standard the code builds under: the first form a
standard introduces is for code whose minimum is that standard, and code
built under several uses only the forms that all of them accept. A
project's GNU dialects write `asm` and `typeof` plainly, and its strict ones
`__asm__` and `__typeof__`. Public headers, and the files of a source
library, count instead every standard that the projects using them may build
them under: those of C from their minimum, C89 or C99 for a compiled
library's public headers and that of `standards` for a source library, to
C23, and for public headers those of C++ from C++98, or from the one that their
`#error` asks for, to C++26, unless the configuration gives them other
minimums.

Paths are relative to the configuration's directory, or to `root` where it is
given. The flags are those the project builds with, and the compilers run from
the root, so that relative include paths work as in the build. A
`[[build.file]]` entry's `flags` go to both compilers, its `gcc_flags` and
`clang_flags` to one each, and its `gcc` names the GCC that builds those files,
such as a cross compiler; an entry with Clang's flags and no GCC leaves its
files to Clang alone, which the run notes once. Its `minimum` and `cxx_minimum`
give the oldest C and C++ standards that its files build as, for headers whose
`#error` stops the older ones in a form that the linter cannot read: the linter
builds and reads the files as those standards and the later ones alone, and
checks that an `#error` of theirs stops the standard just below each
(`build.minimum`). A `cxx_minimum` of `false` says that the files are no C++,
which the oldest and the newest C++ standards must then stop alike.

`targets` lists the targets that the checks needing libclang run for, each
in turn, as targets or as tables of a target and its own flags, so that the
branches of each architecture are read as Clang reads them: their findings
are put together, an include counts as unused only where every run finds it
so, and the first decides which branches the linter's own reading takes as
built. Without it, they run once, for `target`.

## Exceptions

Exceptions to the rules live in the configuration, and only there: no
comment in the code changes what the linter reports, and there is no way to
switch a rule off from the code itself. Each exception says why it is made:

```toml
[[exception]]
file = "src/lib/memory.c"         # A path, or a glob such as "src/**".
rule = "name.case"                # A rule, or a glob such as "comment.*".
match = "memcpy"                  # Text on the finding's line, or in its message.
reason = "The compiler calls these by their standard names."

[[exception]]
files = ["src/hw/vga.c", "src/hw/vgabios.c"]
rule = "type.size-t"
symbol = "crtc_write"             # The function or macro the finding is in.
line = 87                         # A line, for when nothing else will do.
count = 2                         # How many findings it must match.
reason = "The CRTC's register numbers are 8 bits wide."
```

An exception without a reason is an error in the configuration, as is one whose
rule matches no rule. One that matches no finding is a finding of its own,
`config.unused-exception`, and one with a `count` that matches another number
of findings is `config.exception-count`, so that exceptions never outlive the
code they were made for. A run narrowed to some rules or files, or one that
skips the build or the semantic analysis, judges only the exceptions it covers:
those whose every rule ran, with the checks it needs, over every file they
name.

## Judgement rules

Some rules ask for a judgement that no tool can make for certain, such as
whether a one-line comment is a title or a sentence missing its full stop,
or whether a `uint8_t` index is a number that hardware defines. The linter
reports those it cannot rule out as findings marked `(judgement)`, and an
exception records the judgement where the code is right as it is.
`--list-rules` marks them.

Some rules are left to the reader alone, as no finding could be right often
enough to help: whether comments explain a non-obvious why rather than
restate the what, where a local variable is declared, whether a `do` loop
reads better than a `while` loop, whether a single macro is tested with
`#ifdef` or `#if defined()`, whether a GNU feature's absence is harmless,
and whether a builtin has a good reason to stand in for a standard facility
beyond the cases the linter knows of.

## Readings of the guides

Where the guides leave room for more than one reading, the linter takes
these:

- An expression that fits on one line may still break, where that reads
  better, anywhere at its loosest operator, as long as its terms go the same
  number to each line.
- What is spread over lines, the terms of operators that bind alike, a call's
  arguments, a declaration's declarators, a `for` header's parts, and an `asm`
  operand section's operands, counts on the line where each starts: every line
  holds as many as the first, but for the last, which holds no more. Whether
  more would fit on every line is checked only where none of them breaks over
  lines, and for terms, only where their expression does not fit on one line. A
  call that takes statements or the pieces of a template, literals that end
  their instruction with `\n\t`, keeps the lines that their own rules give it,
  and is left out. A string over several lines, or one that starts its line and
  leaves no room on it for the argument after it, takes its lines alone, and
  the arguments before it and those after it are counted each among themselves.
  A format string on one line ends its line: the arguments before it are
  counted with it, and those after it among themselves. Lines grouped by what
  belongs together, the judgement call that the guide allows, are reported as
  any other uneven lines, and kept as exceptions in the configuration.
- A format string is a string whose literals hold a conversion of `printf()`'s
  or `scanf()`'s, a `%` followed by flags, a width, a precision, and a length,
  where it has them, then a conversion letter or a `[`, but for `%%` and a
  space flag, which read as often as prose ("100% done"), or that pastes in one
  of `<inttypes.h>`'s `PRI` or `SCN` macros, whatever the function that takes
  it.
- An argument breaks over lines where it spans more than one, but for a
  string literal, a macro argument that is statements, and the pieces of a
  template, which keep lines by rules of their own.
- A call opening on the first line of its statement indents its arguments
  one level past the statement's indentation.
- A macro whose body fits on its `#define` line may put it there or on the
  next line, one level in.
- A declaration has nowhere else to break where it has no initialiser, or
  only ones that cannot break themselves: names and literals, bare or in
  parentheses, cast, or under a unary operator.
- A comment after an empty block, as in `while (busy()) {} // Spin.`, is a
  trailing comment rather than a block that holds only a comment.
- Each branch of a conditional block counts on its own: one holds code
  wherever a block nested in it does, at any depth, and then counts as no
  level, whatever the other branches of its block hold. An include guard
  always counts as no level.
- A comment among a branch's directives is one that starts its line in a
  branch that holds only directives, outside any directive: trailing comments,
  and those in branches that hold code, are left to the rules for code.
- A one-line comment is a title or a label where it sits above a blank line,
  a group of definitions, or a table, sits inside a table or a structure, or
  reads as one, with no ordinary lowercase word in it. Anything else is a
  sentence, which the linter reports, as a judgement, where it lacks its
  capital letter or its full stop.
- A one-line comment without a full stop, which the linter takes for a title
  or a label where a blank line follows it, may take that blank line:
  `comment.blank-after` leaves it alone, as it does the license header, the
  notices, and markers.
- A `/* */` license header is one comment on the first line, which its SPDX
  line opens: an SPDX comment of its own, followed by one that a copyright
  line opens, is reported. It and the comments before the code that hold
  copyright lines, its notices, take stars: the linter checks where their stars
  and their `*/` stand, and fills their text as any comment's, its stars
  counting towards its width. A file without a license header is not reported.
- A copyright line is one whose text starts with `Copyright (C)`,
  `Copyright (c)`, `Copyright` and the copyright sign, or `Copyright` and a
  year, and the lines below it that are indented past its text continue it.
  Like an SPDX line, it joins no comment beside it, and a comment that ends
  with a colon right above one introduces it.
- A C or assembly file's SPDX license identifiers are those in its comments,
  the first of which must be on its first line, and a blank line between
  that one and a copyright line below it splits the license header. A
  document's are the lines that start with one, those of the notices it
  quotes included, as the tools read a document's text whole.
- A comment's history words are reported only where they tell the code's
  history, as in "previously used" or "this function now returns", since
  "now", "previously", and "no longer" are as often about run time.
- The Oxford comma is checked in lists of four or more, where nothing but a
  list can be meant.
- A parenthesis is a sentence of its own where it opens its comment or its
  paragraph, or follows a sentence's end, a `.`, `!`, or `?`, past any
  parenthesis or quotation mark that it closes, but for an ellipsis and an
  abbreviation such as `e.g.`: it keeps its full stop inside, and a full stop
  after it is reported. Any other parenthesis is reported where a full stop,
  comma, colon, or semicolon closes it from inside.
- What takes a language linkage, which a public header that C++ builds puts in
  an `extern "C"` block, is a file-scope declaration of a function that is not
  `static`, or of a variable declared `extern` or with no storage class.
  Typedefs, those of function types among them, take none, and nor does what
  sits under `#ifndef __cplusplus` or `#if !defined(__cplusplus)`, which only C
  builds.
- Code that compilers other than GCC and Clang build too, which marks a fall
  through before C23 with a `// FALLTHROUGH` comment, is a library's public
  headers and a source library's files, unless the configuration's
  `any_compiler` is false. All other code marks it with
  `__attribute__((fallthrough));`.
- An array parameter's own size is the first array suffix of a parameter's
  declarator, where no pointer comes before it: `[static N]` is allowed but
  in a file whose minimum is C89, or a public header that C++ builds, and a
  `[*]` is left to `type.vla`.
- A directive's spelling is checked on every statement of an assembly file and
  every instruction of an `asm` template that starts with a directive, and on
  a symbol given its value with `=`, but for `. =`, which moves the location
  counter. A `.word` is reported whatever its operands, as its size differs
  by architecture.
- A count, size, or index of a plain integer type, or a loop iterator of any
  integer type but `size_t` and the address types, is reported as a
  judgement. One of a fixed-width type, which a hardware or interface number
  keeps, is not, nor is a field of a structure whose integers are all fixed
  width.
- A file includes what declares each name it uses, where the name is spelled
  in the file itself, its own macros' bodies included: a header that only
  includes others counts as an umbrella, as do those `umbrella_headers` names.
  A standard name that nothing the file includes declares is reported with
  the header that the standard declares it in, rather than left to the build.
- A standard header is one of the C standard's, by its path, or one that only
  the toolchain's own directories find, as POSIX's are. One that a directory
  of the configuration's flags finds is a library's, whichever flag names the
  directory, `-isystem` included, and wherever the directory lies, as
  `/usr/include/cairo` lies within `/usr/include`.
- A project's sources and headers are the C and assembly files that its
  configuration selects, but for a library's public headers and the files in
  `tests/`: they sit in a directory named `src`, at any depth, and a source
  library's in the source directory that its configuration names, which is a
  `src/` directory too.
- A header of a project, but a library's public one, hides another where its
  path from a directory of the configuration's flags is one of the C
  standard's headers, or names a file in another directory of the include
  path, the toolchain's own included.
- A file uses a header where it names something the header declares or
  defines anywhere but on its `#include` lines (every branch of every `#if`,
  the conditions, and macros' bodies included), reads a member of a
  structure the header defines, or expands another header's macro that needs
  the header but does not include it. It uses an umbrella where it uses a
  header under it, and a standard header where it names something that the
  standard declares there. A header that expands the file's own macros, as
  an X-macro list does, or that is included inside braces, counts as used.
- Every build of C or C++ code turns on `-Wall` and `-Wextra`, and
  `-pedantic` in strict modes, and no other warning flag: the
  configuration's own `-W` flags (but `-Wa,`, `-Wl,`, and `-Wp,`) are left
  out, so that the warnings that flags such as `-Weverything`,
  `-Wconversion`, or `-Wold-style-cast` turn on are never reported. A header
  is built as one (`-x c-header`, `-x c++-header`), as the code that
  includes it builds it, so that what it defines and does not use, such as a
  `static inline` function, warns about nothing.
- A warning that several builds give is reported once, under the rule of the
  first: `build.warning` for the builds as the standards that `standards`
  lists, `build.pedantic` for what `-pedantic` alone adds to those that are
  strict, and `build.c-standards` or `build.cplusplus` for what only the
  builds at the standards' ends give.
- Public headers are built as the oldest C standard they support and as the
  newest, and likewise as C++, each strictly and as GNU, where warnings
  count alike. The rest of a source library is built as its C standards'
  ends alike, and a standard that `standards` lists is built once.
- Public headers are built as C++ against the compiler's own headers rather
  than the freestanding C ones, which may refuse C++.
- A word that a later standard or a GNU dialect makes a keyword, such as
  `typeof`, is read as a name in a file whose standards and dialects lack the
  keyword, where the file declares something by it: used otherwise, it is
  the keyword that the rules report there. A library's names that spell a
  keyword are read as names too, which `lib.keyword` alone reports.

- A freestanding library, for the rules on what it may include and rely
  on, is a source library or a compiled library's public header in a
  project whose configuration sets `freestanding`. Of the parts of
  `<stdlib.h>`, `<fenv.h>`, and `<math.h>` that C23 makes freestanding, all
  need a support library, so including those headers is reported too. A
  function that needs a support library is reported where the file names it,
  unless the file defines it, as a library that stands in for one does.
- A `<stdbit.h>` function is used as a function where its name is not
  followed by `(`: its address is taken, or a call puts its name in
  parentheses to suppress its macro.
- A header is one of the standard's when its path from the library's include
  directory, or from a directory that its flags search, is the name of one of
  the C standard's headers. The names that the standard gives it are those that
  Annex B of C11 and of C23 lists for it, with the widths of `<stdint.h>`'s
  forms taken as 8, 16, 32, and 64, the ones every implementation has.
- A public header's `extern "C"` block lives in its include guard, or in the
  `#else` of a block of checks that wraps the rest of the header, whose other
  branches hold an `#error` alone. What stays out of the block is the guard's
  `#define`, the `#include`, `#pragma`, `#error`, `#warning`, and `#line`
  directives, and the blocks that hold nothing else and no code; after it, only
  blocks of `#include`s may follow.
- Checks that wrap the rest of a header are the last block in its include
  guard, with no code after it there, whose branches but the last hold an
  `#error` alone and whose last branch is an `#else`.
- A public header needs one of GNU's alternate spellings of a keyword where a
  language or a standard that compiles it, by the `#if` conditions around it,
  lacks the keyword: C++ and C89 lack `restrict`, and C89 lacks `inline`. It
  needs GNU's forms for alignment and `noreturn` where C++ or a standard before
  C11 compiles them. A branch that holds an `#error` alone counts as taken by
  no standard, as the builds that would take it stop, though its condition
  rests on other files' macros, which read as 0. Where the conditions select
  nothing else, the header's own standards count.
- A switch on the standard, in public headers and source libraries, is a
  condition that names `__STDC_VERSION__`, or that compares `__cplusplus`
  with something. A branch that tests for a standard older than one and
  holds an `#error` alone stops the builds below a minimum, and is left out.
- A macro evaluates an argument wherever its body uses the parameter as a
  value, a whole argument of a call included, but not inside `sizeof`,
  `alignof`, `typeof`, or `offsetof()`, not as the type of a cast, pointer
  or not, not stringised or pasted, and not as the function that a use
  calls.
- A constant expression uses a macro where `#if`, an array's size, a `case`
  label, a static or file-scope initialiser, a static assertion, or a width
  names it, in any file of the project, or names another macro whose body
  does. A macro in the GNU dialects that a constant expression uses, and that
  evaluates an argument more than once, is reported as a judgement, as no
  statement expression can stand there.
- File-scope `asm` that a macro builds and that keeps numbered labels is
  reported as a judgement, for the configuration to record the reason.
- An `asm` statement in a macro's body is in a function or at file scope as
  the file uses the macro. Where the file does not use it, basic `asm` is
  taken to be meant for file scope, and `asm` with operands for a function.
- A trailing comment's list or repeated pattern is the run of lines at its
  line's indentation, ended by a blank line or another indentation. One that
  already sits above its line cannot be told from a comment about the line,
  so only one that still trails past the limit makes the others move.
- A local variable is used where its name appears in its function after its
  declaration, in any branch of an `#if` or in a macro that the function
  defines, by name alone, so that of two locals of one name in sibling
  blocks, a use of either counts for both.
- A function that only succeeds or fails, which `type.success` reports as a
  judgement, is an `int` function whose every `return` gives one of two
  literal constants, other than `0` and `1`, which `type.bool` reports as a
  truth value.
- A `ChangeLog` is documentation as any other, but not Markdown: its indented
  lines are entries rather than code, and keep to the width too.
- A file's name, where it prefixes the names that the file shares, ends at its
  first dot (e.g. `disk` for `disk.s2.c`), as no identifier holds one.
- A program's header sits away from its `.c` file where a `.c` file of the
  same name sits in another directory, and in a separate include directory
  where a directory of its path is named `include`.
- A citation names its document's version after the part it points to where
  a section, a table, a figure, a chapter, a page, a paragraph, an appendix,
  an annex, a clause, a part, or a volume, with its number, is followed by
  `of` and, within a few words, a version (a revision, a version, or a
  release with its number, or a number such as `2.0`), by such a version in
  parentheses, or by a revision, a version, or a release, all reported as
  judgements, over a comment's or a paragraph's lines as one. A part named by
  its number alone, as in `xHCI 1.2, 4.19.1.1.2`, cannot be told from other
  numbers, and is left to the reader.
- Punctuation just inside a closing quotation mark is reported as a
  judgement, since what is quoted may end with its own, and just inside a
  closing parenthesis outright, but for an ellipsis and an abbreviation's
  full stop, such as that of `etc.`
- A file's check of the standard is its first conditional block with a branch
  that tests `__STDC_VERSION__` or `__cplusplus` and holds an `#error`. What
  comes before the block, and the block's own conditions, build as C89 and as
  C++98 with `-pedantic`, where neither compiler may say anything but the
  block's own `#error`s, and the only comments before the block are the
  license header and the notices after it, `/* */` ones. The license header
  is the comment on the file's first line that its SPDX line opens, and the
  notices are the comments after it, before the code, that hold a copyright
  line; of each of them in `/* */` form, the lines between its tag lines (its
  SPDX line, and each copyright line with the lines indented under its text
  that continue it) fill their lines, and are sentences, as a comment of
  their own does, as in its `//` form.
- An array's size has a source of its own wherever it is a macro or an
  expression with names in it: only a bare number, which the members of its
  initialiser match one for one, a list without designators or a string
  literal without escapes, is reported, as a judgement.
- An array parameter declared with `[]` is reported, as a judgement, whatever
  the standard, as a pointer says as much, and `[static N]` more where the
  standard has it.
- An operand without a name is one with a value, in the outputs or the inputs
  of an `asm` statement, that has no `[name]`, and a template refers to an
  operand by its number where a literal of it holds `%`, any letters, and a
  digit, once its `%%`s are taken out.
- A register variable is a local variable declared `register` with an `asm`
  label, which libclang gives, as it does the types the rules on them need,
  so without libclang they go unchecked. Its value is that of its
  initialiser and of every assignment to it. A value needs no code that could
  call anything where, once its parentheses are taken off, it is a constant
  expression (whose operands are all literals, enumerators, and `sizeof` or
  `_Alignof` of anything); a variable's or a parameter's name, but not that
  of a register variable or of an `_Atomic` object; the name of an
  enumerator or a function; a string literal; `&` of a name, of a member, or
  of an element at a constant index; or `*` of a value, a member that is not
  a bit-field of one, or an element of one at a constant index, each
  converted, implicitly or by a cast, only between integer, enumeration, and
  pointer types, to `bool` only from `bool`. An object is read so only where
  it is in no other address space, its type is aligned at its size at least,
  and, wider than a byte, it is in no packed structure or union, at any
  depth, as such a read may take a library routine on some target. Every
  other value is reported, a structure or a union among them, whose copy may
  be a call of `memcpy`.
- The register variables before an `asm` statement are the run of statements
  just before it in its block that declare register variables or assign
  them, and nothing else: each such statement must lead, by such statements
  only, to an `asm` statement with operands that names each of its register
  variables among them, or it is reported. The block is that of the code as
  the compiler builds it, so register variables that a macro declares are
  checked where the file uses the macro.
- libclang gives each `asm` statement's template and operands (from LLVM
  21 on), through macros as the compiler expands them. A register variable
  that is an operand by its name, of an `asm` statement whose template holds
  more than white space, and that is an input only, neither an output nor an
  input matched to one, is reported as a judgement, as only a reading of the
  instructions tells whether they leave its register alone. One that is an
  operand of an `asm` statement whose template holds only white space is
  reported as a judgement too: such a statement may be there to leave values
  in registers for later code, which GCC does not support, and is fine where
  no code relies on that. An exception records either check. Where
  libclang is older, every `asm` statement that takes register variables is
  reported as a judgement, as its operands cannot be read.
- A function is naked where its declaration before its body holds the naked
  attribute, in `__attribute__` or `[[ ]]`, directly or through macros, and
  then each statement of its body must be basic `asm`, or a macro that stands
  for basic `asm` alone; an empty statement is let be.
- A register variable, in a function or a macro's body, in any branch, that
  the libclang pass did not see, as none of the configured targets builds its
  branch, or the macro is not used where it is built, or the pass could not
  parse the file, is reported as a judgement, as the rules above go
  unchecked for it. Where the semantic checks are left out on purpose, with
  `--no-semantic`, nothing is reported.

## Tests

```sh
python3 -m unittest discover -s tests
```

Each rule has tests of what it reports, to the line and column, and of what
it leaves alone, the guides' own examples among them.
