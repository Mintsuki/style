"""A linter for the rules of C_STYLE.md and ASM_STYLE.md."""

__all__ = ["main"]


def main(argv=None):
    from .cli import main as cli_main

    return cli_main(argv)
