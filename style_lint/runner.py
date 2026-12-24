"""Running the rules over a project, and applying its exceptions."""

import os

from . import rules
from .config import path_matches
from .context import FileContext, ProjectContext
from .findings import RULES, Finding, dedupe, register, rule_matches

register("config.unused-exception", "Preamble",
         "An exception in the configuration matches no finding.")
register("config.exception-count", "Preamble",
         "An exception matches a different number of findings than its count.")
register("tool.parse", "Preamble",
         "The linter could not parse some code, so rules that need its structure skipped it.")


class Options:
    def __init__(self, semantic=True, build=True, rules=None, jobs=None, lines=None):
        self.semantic = semantic
        self.build = build
        self.rules = rules
        self.jobs = jobs or os.cpu_count() or 1
        # The lines to report findings on, by their files' relative paths, or
        # None for all of them.
        self.lines = lines


class Result:
    def __init__(self, findings, suppressed, contexts, notes=()):
        self.findings = findings
        self.suppressed = suppressed
        self.contexts = contexts
        self.notes = list(notes)


def lint(config, paths=None, options=None, texts=None):
    """Lint a project's files, or the given ones.

    texts maps paths to their contents, for files that need not exist on
    disk, as in the tests.
    """
    options = options or Options()
    rules.load()
    toolchain = None
    if options.build or options.semantic:
        from .toolchain import Toolchain

        toolchain = Toolchain(config, jobs=options.jobs)
    project = ProjectContext(config, toolchain)
    project.semantic_wanted = bool(options.semantic)
    whole = paths is None
    if paths is None:
        paths = config.files() if texts is None else sorted(texts)
    contexts = []
    for path in paths:
        text = texts.get(path) if texts else None
        ctx = FileContext(project, os.path.join(config.root, path) if texts else path, text)
        contexts.append(ctx)
        project.files[ctx.rel] = ctx
    if options.semantic:
        from . import semantic

        semantic.analyse(project, [c for c in contexts if c.is_c], options.jobs)
    for ctx in contexts:
        ctx.parse()
    for ctx in contexts:
        for check in rules.FILE_CHECKS:
            check(ctx)
        _report_parse_errors(ctx)
    project_findings = []
    for check in rules.PROJECT_CHECKS:
        project_findings.extend(check(project, contexts, options) or [])
    findings = list(project_findings)
    for ctx in contexts:
        findings.extend(ctx.findings)
    findings = dedupe(findings)
    if options.rules:
        findings = [f for f in findings if any(rule_matches(p, f.rule) for p in options.rules)]
    kept, suppressed = apply_exceptions(config, findings, project, options, whole)
    if options.lines is not None:
        # What the configuration's own findings tell of is no one line's.
        kept = [f for f in kept if f.rule.startswith("config.")
                or f.line in options.lines.get(f.display, ())]
    kept.sort(key=Finding.sort_key)
    return Result(kept, suppressed, contexts, project.notes)


def _report_parse_errors(ctx):
    # An inactive branch that is not self-contained is no fault of the code,
    # so only the active code's parse errors are reported.
    seen = set()
    for err in ctx.parse_errors:
        if err.first.line in seen:
            continue
        seen.add(err.first.line)
        ctx.report("tool.parse", err, f"could not parse this code ({err.message}), so rules "
                   "that need its structure did not check it")


def apply_exceptions(config, findings, project, options, whole=True):
    kept = []
    suppressed = []
    for f in findings:
        rel = config.rel(f.path) if os.path.isabs(f.path) else f.path
        matched = None
        for entry in config.exceptions:
            if entry.applies(f, rel, f.anchor):
                matched = entry
                break
        if matched is None:
            kept.append(f)
        else:
            matched.used += 1
            suppressed.append((f, matched))
    # The project's files, where the run linted only some of them.
    files = None if whole else [config.rel(full) for full in config.files()]
    for entry in config.exceptions:
        if _judged(entry, project, options, files):
            where = config.path or os.path.join(config.root, "style_lint.toml")
            if entry.used == 0 and _shown("config.unused-exception", options):
                kept.append(Finding("config.unused-exception", where, _entry_line(config, entry),
                                    0, f"exception {entry.index} ({entry.describe()}) matches "
                                    "no finding", display=os.path.basename(where)))
            elif (entry.count is not None and entry.used != entry.count
                  and _shown("config.exception-count", options)):
                kept.append(Finding("config.exception-count", where,
                                    _entry_line(config, entry), 0,
                                    f"exception {entry.index} ({entry.describe()}) matches "
                                    f"{entry.used} findings, not {entry.count}",
                                    display=os.path.basename(where)))
    return kept, suppressed


def _rules_of(*modules):
    """The rules that rule modules report, those they take from others too."""
    return {v for m in modules for v in vars(m).values() if isinstance(v, str) and v in RULES}


def _shown(rule_id, options):
    """Whether a run's choice of rules, if it made one, takes this one."""
    return options.rules is None or any(rule_matches(p, rule_id) for p in options.rules)


def _judged(entry, project, options, files):
    """Whether a run looked at all that an exception could match, so that
    whether it matches any finding, and how many, can be told: every rule it
    names ran, with the checks those rules need, over every file it names.
    files is the project's files where the run linted only some of them."""
    from .rules import build, control, inline_asm, naming, semantics, types

    named = {r for r in RULES if rule_matches(entry.rule, r)}
    if options.rules is not None and not all(
        any(rule_matches(p, r) for p in options.rules) for r in named
    ):
        return False
    if not options.build and named & _rules_of(build):
        return False
    if not options.semantic and named & (_rules_of(semantics, control, naming, types)
                                         | {inline_asm.UNSEEN}):
        return False
    if files is None:
        return True
    linted = set(project.files)
    return not any(rel not in linted and any(path_matches(rel, p) for p in entry.files)
                   for rel in files)


def _entry_line(config, entry):
    """The line of the configuration where an exception starts."""
    if config.path is None or not os.path.exists(config.path):
        return 1
    count = 0
    with open(config.path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f, 1):
            if line.strip() == "[[exception]]":
                count += 1
                if count == entry.index:
                    return n
    return 1
