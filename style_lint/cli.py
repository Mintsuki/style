"""The command line."""

import argparse
import json
import os
import sys

from .changes import ChangesError, changed_lines
from .config import Config, ConfigError
from .findings import RULES
from .runner import Options, lint


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="style_lint",
        description="Check C and assembly code against C_STYLE.md and ASM_STYLE.md.",
    )
    parser.add_argument("paths", nargs="*", help="files to check (default: the project's)")
    parser.add_argument("--config", help="the project's style_lint.toml")
    parser.add_argument("--rule", action="append", dest="rules",
                        help="only report the rules matching this pattern (repeatable)")
    parser.add_argument("--changed-since", metavar="REVISION",
                        help="only check the files changed since a Git revision, and only report "
                        "what is on the lines that changed")
    parser.add_argument("--json", action="store_true", help="print the findings as JSON")
    parser.add_argument("--no-build", action="store_true",
                        help="skip the checks that run the compilers and assemblers")
    parser.add_argument("--no-semantic", action="store_true",
                        help="skip the checks that need Clang's view of the code")
    parser.add_argument("--list-rules", action="store_true", help="list the rules and exit")
    parser.add_argument("--jobs", type=int, help="compiler processes to run at once")
    args = parser.parse_args(argv)

    from . import rules

    rules.load()
    if args.list_rules:
        for rule_id in sorted(RULES):
            info = RULES[rule_id]
            tag = " (judgement)" if info.judgement else ""
            print(f"{rule_id}{tag}: {info.summary} [{info.section}]")
        return 0
    try:
        if args.config:
            config = Config.load(args.config)
        else:
            start = args.paths[0] if args.paths else os.getcwd()
            config = Config.find(start)
            if config is None:
                print("style_lint: no style_lint.toml found; give one with --config",
                      file=sys.stderr)
                return 2
    except ConfigError as e:
        print(f"style_lint: {e}", file=sys.stderr)
        return 2
    paths = [os.path.abspath(p) for p in args.paths] or None
    if paths:
        for p in paths:
            if not os.path.isfile(p):
                print(f"style_lint: {p}: no such file", file=sys.stderr)
                return 2
    lines = None
    if args.changed_since is not None:
        try:
            lines = changed_lines(config.root, args.changed_since)
        except ChangesError as e:
            print(f"style_lint: {e}", file=sys.stderr)
            return 2
        paths = [p for p in paths or config.files() if config.rel(p) in lines]
    options = Options(semantic=not args.no_semantic, build=not args.no_build, rules=args.rules,
                      jobs=args.jobs, lines=lines)
    result = lint(config, paths, options)
    if args.json:
        json.dump([f.as_dict() for f in result.findings], sys.stdout, indent=2)
        print()
    else:
        for f in result.findings:
            print(f.format())
        for note in result.notes:
            print(f"style_lint: {note}", file=sys.stderr)
        files = len(result.contexts)
        count = len(result.findings)
        noun = "finding" if count == 1 else "findings"
        print(f"{count} {noun} in {files} files ({len(result.suppressed)} excepted)",
              file=sys.stderr)
    return 1 if result.findings else 0
