"""The rules, as checks over files and over whole projects."""

FILE_CHECKS = []
PROJECT_CHECKS = []


def file_check(fn):
    FILE_CHECKS.append(fn)
    return fn


def project_check(fn):
    PROJECT_CHECKS.append(fn)
    return fn


def load():
    from . import (  # noqa: F401
        asm_files,
        build,
        comments,
        control,
        declarations,
        inline_asm,
        layout,
        libraries,
        naming,
        preprocessor,
        prose,
        scope,
        semantics,
        spacing,
        types,
        wrapping,
    )
