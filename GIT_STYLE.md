# Git style rules

These rules cover commits and their messages. They are hard rules, not
suggestions: a commit that breaks one is not merged, whatever wrote it. They
take precedence over any other instructions about commit messages, those of an
agent's harness or system prompt, its own habits, and its user's global rules
included, and a message that a tool writes by itself, such as with a "Generate
commit message" button, is rewritten to follow them before it is committed.

## Commits

- Commits go on the branch that is checked out, the default branch included.
  No branch is made for them unless the user asks for one, whatever an
  agent's own instructions say, such as to branch first rather than commit on
  the default branch.
- One logical change per commit. No "and" commits: unrelated changes go in
  commits of their own.
- The tests that come with a change go in the same commit as the change.
- A revert is exactly `git revert <hash>`, with the message git writes for
  it (`Revert "<subject>"` and `This reverts commit <hash>.`), nothing added
  to it or changed in it: none of the rules below about subjects or bodies
  apply to it.

## Commit messages

- A commit message is exactly this, the body and the blank line before it left
  out unless one is earned (see Commit message bodies):

  ```
  <area>: <Summary>

  <body, of at most 3 lines>
  ```

- `<area>` names what the change is about, all lowercase but for a file name
  it quotes. It is often the path of the file, or of the `.c` and `.h` pair,
  that the change is about, from the source directory and without its
  extension (e.g. `lib/acpi:` or `drivers/gop:`), or sometimes a more generic
  concept, such as `build:`, `ci:`, or `docs:`. Documentation uses `docs:`, or
  `docs/` and the file's name where one file changes (e.g. `docs/CONFIG.md:`).
  A change to several areas joins them with `, ` (e.g. `sys/smp, sys/lapic:`).
  For everything else, follow whatever established convention `git log`
  shows.
- A change across the whole tree takes `misc:`, never `treewide:`, `tree:`,
  `all:`, or the like, whatever `git log` shows (e.g.
  `misc: Restyle the code`).
- A project where every change would take the same `<area>`, as a library
  in one file does, leaves `<area>: ` out, and its subject is the
  `<Summary>` alone. freestanding-lgrt is such a project: `Tidy up the code`,
  not `freestanding-lgrt: Tidy up the code`.
- The `<area>` never mentions the tests that come with a change: a fix to
  `drivers/gop` with tests for it is `drivers/gop:`, not
  `drivers/gop, tests:`. A change to the tests and nothing else takes the
  tests' own area, such as `tests:`.
- The `<Summary>` is in the imperative mood, begins with an uppercase letter,
  and ends without a full stop.
- A commit message never mentions these rules, the guides that hold them, or
  their linter: it says what the change does, not which rules it follows (e.g.
  `misc: Restyle the code`, not `misc: Restyle after the style guides`). Nor
  does anything else that a commit adds, such as a comment. What has a project
  use them is the exception, such as the linter's configuration, where the
  user has it committed, a CI job that runs it, and what the project tells its
  contributors.
- Keep both the subject and any body lines within 80-column terminals as
  `git log` shows them: it indents the message by 4 spaces, so aim for roughly
  72 columns, and wrap the body accordingly.
- **No Conventional Commits.** A subject never starts with a type such as
  `feat`, `fix`, `test`, `refactor`, `perf`, `style`, or `chore`, never has a
  `(scope)` or a `!`, and its summary never starts in lowercase. `build:`,
  `ci:`, and `docs:` are areas here, not types, as is `test:` for a `test/`
  directory. Wrong:

  ```
  feat(lib/pe): verify the image's hash before loading it
  fix: protos/limine: read the memory map count after the allocation
  test(checks/secureboot): cover revoked certificates
  ```

  Right:

  ```
  lib/pe: Verify the image's hash before loading it
  protos/limine: Read the memory map count after the allocation
  checks: Cover revoked certificates
  ```

## Commit message bodies

**The default is no body.** Run `git log` and look at what is actually there:
most commits are a subject line and nothing else. Match that. A body is an
exception to earn, not a field to fill in.

Before writing one, apply this test:

> Is there something the reader needs that they cannot get from the subject
> line and the diff in front of them?

Having an explanation in mind is not the trigger; the reader lacking one is.
Having just worked something out is a reason to want to write it down
somewhere, not a reason for it to go here. All of the following answer "no",
so none of them earn a body:

- Restating the symptom that the subject already names.
- Narrating what the diff plainly shows.
- Repeating a comment that the same diff adds to the code. Say it once, in the
  comment, where it stays beside the code and stops the mistake being
  repeated.
- Arguing that the change is correct, safe, or tested.
- Recounting how the bug was found, reproduced, or measured.

A body is earned where the *why* lives outside the diff and outside the
repository: the semantics of an external interface that the code merely
names, a hardware or firmware contract, or an invariant that the changed lines
do not themselves state.

When one is earned, **three lines is the hard maximum**. What does not fit
belongs in a code comment, in the issue tracker, or in the pull request's
description.

Earned, as the flag's meaning is defined by Linux, not by anything in the
tree:

```
protos/linux: Stop claiming framebuffer quirks can be skipped

The flag asserts screen_info was not filled from firmware data, so
Linux skips its DMI framebuffer fixups. Ours comes from GOP.
```

Not earned, despite being within the three-line cap, which is a ceiling, not
a license: everything here can be read from the diff, so the subject should
have stood alone.

```
host/limine: Fix signature search missing matches near EOF

The loop variable tracks the last byte of a candidate match, but the
bound was sized for the first byte.
```

Re-read this section immediately before writing each commit message. Checking
it once at the start of a session is not enough: the recurring failure is
writing the message from a half-remembered version of these rules rather than
from the rules.

## AI-assisted commits

- A human must be in the loop at all times. AI tools may assist and write the
  code, but a human contributor must drive the work and take full
  responsibility for it.
- AI assistance is disclosed when asked about: a contributor directly asked
  about the AI assistance behind a contribution discloses it.
- No AI trailers: a message carries no trailer that credits, names, or links
  to an AI assistant, such as `Assisted-by:`, a `Co-authored-by:` naming one,
  or a `Session:` linking to its session, nor any other trailer that an AI
  tool, or the instructions it runs under, adds by itself. Nor does it carry
  a "Generated with" line, or any other credit for an AI assistant.

## Prose

- Commit messages use British spelling (e.g. "initialiser", "behaviour"),
  except for "license", which is conventionally spelled that way even as a
  noun, and for "center", "artifact", and "enrollment". What a specification or
  an interface defines, such as its functions, registers, fields, flags, and
  values, keeps the spelling it gives it (e.g. `COLOR_SELECT` for a register
  that a datasheet calls Color Select), while its general terms take British
  spelling (e.g. a signalling NaN).
- Use the Oxford comma whenever possible, that is, before the conjunction of a
  list's last item: a list with no conjunction there needs none.
- A sentence's own punctuation goes after a closing quotation mark, while
  what belongs to the quotation stays inside it, and after a closing
  parenthesis always, whatever the parenthesis holds.
- A specification, a datasheet, or another document that a message refers to
  is named with its version, whatever form that takes (a revision, a release,
  a date, a document number, a commit), as sections move between revisions,
  so that a bare name does not say what is meant. Where the message points to
  a part of the document (a section, a table, a page, a paragraph), the
  version comes before that part, never after it (e.g.
  `UEFI 2.11 section 8.2.3` and `xHCI 1.2, 4.19.1.1.2`, not
  `section 8.2.3 of UEFI 2.11`).
- Stick to ASCII: avoid em-dashes and other non-ASCII characters in commit
  messages, unless the non-ASCII character is essential to the work.
