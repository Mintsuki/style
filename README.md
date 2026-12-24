# style

Style guides for C, assembly, and Git, and a linter that checks code against
them:

- `C_STYLE.md`: C, hosted or freestanding, on any architecture.
- `ASM_STYLE.md`: assembly in the GNU assembler's syntax.
- `GIT_STYLE.md`: commits and their messages.
- `STYLE_LINT.md`: `style_lint`, the linter, its configuration, and how it
  reads the guides where they leave room.

## Using the linter

A project describes itself in a `style_lint.toml` (see `STYLE_LINT.md`), and is
linted from its directory, with this repository on Python's path:

```sh
PYTHONPATH=path/to/style python3 -m style_lint
```

Where a project has code older than the guides, `--changed-since` holds just
its changes to them, as in a CI job:

```sh
PYTHONPATH=path/to/style python3 -m style_lint --changed-since origin/trunk
```

Projects do well to use the linter at a commit of their choosing, as new rules
may find something in code that passed before.

## License

BSD-2-Clause, see `LICENSE`.
