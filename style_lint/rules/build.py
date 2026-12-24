"""Building with both compilers and both assemblers."""

import os
import re

from .. import cst, x86
from ..config import C_DIALECTS, is_gnu, standard_rank, standard_year
from ..findings import Finding, register
from ..lexer import STRING
from ..standards import C_VERSIONS, CXX_VERSIONS
from . import project_check

S = "Scope and standards"

ERROR = register("build.error", S,
                 "Code builds with both GCC and Clang, and never relies on what only one of "
                 "them accepts.")
WARNING = register("build.warning", S,
                   "Code builds without warnings under -Wall -Wextra, and no further warning "
                   "flag, with headers built as headers.")
PEDANTIC = register("build.pedantic", S,
                    "Strict-mode code builds without warnings under -pedantic.")
HEADER = register("build.header", "Preprocessor and headers",
                  "Every header builds on its own, including each header that declares what it "
                  "uses.")
C_RANGE = register("build.c-standards", "Public headers and libraries",
                   "Public headers, and the rest of a source library, build as the oldest C "
                   "standard they support and as the newest, strictly and as GNU C, without "
                   "warnings under -Wall -Wextra, and -pedantic strictly.")
CXX = register("build.cplusplus", "Public headers and libraries",
               "Public headers are valid C++ too: they build as the oldest C++ standard they "
               "support and as the newest, strictly and as GNU C++, without warnings under "
               "-Wall -Wextra, and -pedantic strictly.")
MINIMUM = register("build.minimum", "Public headers and libraries",
                   "A file whose minimum the configuration gives stops the builds below it at "
                   "an #error of its own.")
BEFORE_CHECK = register("build.before-check", "Public headers and libraries",
                        "What comes before the #errors that stop builds as a standard too old "
                        "for a public header or a file of a source library builds as C89 and "
                        "as C++98, strictly and without warnings, so that every build reaches "
                        "them.")
ASM = register("build.asm", "Assembly files",
               "Assembly assembles with both GNU as and Clang's integrated assembler.")
SUFFIX = register("asm.x86-suffix", "Instructions and directives",
                  "On x86, every instruction that has an operand size takes its size suffix.")

COMPILERS = ("gcc", "clang")
# The warnings that code heeds, C and C++ alike, with -pedantic in strict
# modes, and the only ones the builds turn on: what further flags turn on,
# such as -Weverything, -Wconversion, or, in C++, -Wold-style-cast, need not
# be heeded.
WARNINGS = ["-Wall", "-Wextra"]
# The languages a header builds as, as the code that includes it builds it,
# so that what it defines and that code may not use, such as its static
# inline functions and static const variables, warns about nothing.
HEADER_LANGUAGES = {"c": "c-header", "c++": "c++-header"}
# A -W flag that is no warning's: one that passes options to the assembler,
# the linker, or the preprocessor.
PASS_THROUGH_RE = re.compile(r"^-W[alp],")
NAMES = {"gcc": "GCC", "clang": "Clang"}


def _std_flags(cfg, flags):
    if any(f.startswith("-std=") for f in flags):
        return [None]
    return list(cfg.standards)


class Job:
    def __init__(self, ctx, compiler, std, language, extra, rule, pedantic_diff=False,
                 warnings=False, syntax_only=True, expect_stop=False, before_check=False):
        self.ctx = ctx
        self.compiler = compiler
        self.std = std
        self.language = language
        self.extra = extra
        self.rule = rule
        self.pedantic_diff = pedantic_diff
        self.warnings = warnings
        self.syntax_only = syntax_only
        # A build below a minimum that the configuration gives, which an
        # #error of the file's own stops.
        self.expect_stop = expect_stop
        # A build as C89 or C++98 whose diagnostics count only before the
        # file's standard check.
        self.before_check = before_check
        self.result = None
        self.baseline = None


def _compilers(cfg, ctx, clang_only):
    """The compilers that build a file: GCC is left out where the
    configuration gives the file Clang's flags alone."""
    if cfg.gcc_for(ctx.rel) is None:
        clang_only.append(ctx.rel)
        return ("clang",)
    return COMPILERS


def _jobs(project, contexts):
    cfg = project.config
    jobs = []
    clang_only = []
    for ctx in contexts:
        if not (ctx.is_asm or ctx.is_c):
            continue
        compilers = _compilers(cfg, ctx, clang_only)
        flags = cfg.flags_for(ctx.rel)
        if ctx.is_asm:
            for compiler in compilers:
                jobs.append(Job(ctx, compiler, None, "assembler-with-cpp", list(cfg.asm_flags),
                                ASM, warnings=True, syntax_only=False))
            continue
        if not ctx.is_c:
            continue
        stds = _std_flags(cfg, flags)
        if ctx.configured_minimum is not None:
            floor = standard_rank(ctx.configured_minimum)
            stds = [s for s in stds if s is None or standard_rank(s) >= floor]
        rule = HEADER if ctx.is_header else ERROR
        for compiler in compilers:
            for std in stds:
                extra = ([f"-std={std}"] if std else []) + WARNINGS
                strict = std is not None and not is_gnu(std)
                jobs.append(Job(ctx, compiler, std, "c", extra, rule, warnings=True))
                if strict:
                    jobs.append(Job(ctx, compiler, std, "c", extra + ["-pedantic"], PEDANTIC,
                                    pedantic_diff=True))
        if ctx.public_header or cfg.is_source_library:
            for compiler in compilers:
                for std, language, extra, rule, warnings in _range_builds(ctx):
                    if std not in stds:
                        jobs.append(Job(ctx, compiler, std, language, extra, rule,
                                        warnings=warnings))
        if ctx.standard_check is not None:
            for compiler in compilers:
                for std, language in (("c89", "c"), ("c++98", "c++")):
                    jobs.append(Job(ctx, compiler, std, language,
                                    [f"-std={std}", "-pedantic"] + WARNINGS, BEFORE_CHECK,
                                    before_check=True))
        for compiler in compilers:
            for std, language in _below_minimum(ctx):
                jobs.append(Job(ctx, compiler, std, language, [f"-std={std}"], MINIMUM,
                                expect_stop=True))
    if clang_only:
        shown = ", ".join(clang_only[:3]) + (", ..." if len(clang_only) > 3 else "")
        project.notes.append(f"Clang alone built {len(clang_only)} files that the configuration "
                             f"gives Clang's flags and no GCC ({shown}).")
    return jobs


def _range_builds(ctx):
    """The builds at both ends of the standards that other projects build a
    file under, as (standard, language, flags, rule, whether warnings
    count): its oldest and the newest, each strictly, under -pedantic, and
    as GNU C, under -Wall -Wextra alike, and for a public header that C++
    builds the same in C++."""
    out = []
    newest = list(C_VERSIONS)[-1]
    if ctx.configured_minimum is not None:
        # C95, which has no GNU dialect, leaves its GNU builds to GNU C99.
        rank = standard_rank(ctx.configured_minimum)
        strict = C_DIALECTS[rank][0]
        gnu = next(g for _, g in C_DIALECTS[rank:] if g is not None)
    else:
        strict, gnu = f"c{ctx.min_year}", f"gnu{ctx.min_year}"
    for std in dict.fromkeys((strict, f"c{newest}")):
        out.append((std, "c", [f"-std={std}", "-pedantic"] + WARNINGS, C_RANGE, True))
    for std in dict.fromkeys((gnu, f"gnu{newest}")):
        out.append((std, "c", [f"-std={std}"] + WARNINGS, C_RANGE, True))
    if ctx.cplusplus:
        cxx_ends = dict.fromkeys((ctx.cxx_floor, list(CXX_VERSIONS)[-1]))
        for year in cxx_ends:
            out.append((f"c++{year}", "c++", [f"-std=c++{year}", "-pedantic"] + WARNINGS, CXX,
                        True))
        for year in cxx_ends:
            out.append((f"gnu++{year}", "c++", [f"-std=gnu++{year}"] + WARNINGS, CXX, True))
    return out


def _flags_without_std(flags, job, cfg):
    if job.language == "c++":
        if cfg.cxx_flags is not None:
            return _without_warnings(cfg.cxx_flags)
        return _without_warnings(
            _without_system_headers([f for f in flags if not f.startswith("-std=")])
        )
    if job.language == "c":
        flags = _without_warnings(flags)
    if any(e.startswith("-std=") for e in job.extra):
        return [f for f in flags if not f.startswith("-std=")]
    return flags


def _without_warnings(flags):
    """Flags without the configuration's warning flags, so that the builds
    heed WARNINGS, and -pedantic, alone."""
    return [f for f in flags if not f.startswith("-W") or PASS_THROUGH_RE.match(f)]


def _without_system_headers(flags):
    """C flags for building as C++: the C library headers a freestanding
    project builds against may refuse C++, so the compiler's own serve."""
    out = []
    skip = False
    for f in flags:
        if skip:
            skip = False
            continue
        if f in ("-nostdinc", "-ffreestanding"):
            continue
        if f == "-isystem":
            skip = True
            continue
        if f.startswith("-isystem") and len(f) > len("-isystem"):
            continue
        out.append(f)
    return out


@project_check
def check(project, contexts, options):
    if not options.build or project.toolchain is None:
        return []
    tc = project.toolchain
    cfg = project.config
    jobs = _jobs(project, contexts)

    def run(job):
        flags = _flags_without_std(cfg.flags_for(job.ctx.rel, job.compiler), job, cfg)
        command = cfg.gcc_for(job.ctx.rel) if job.compiler == "gcc" else None
        language = job.language
        if job.ctx.is_header:
            language = HEADER_LANGUAGES.get(language, language)
        job.result = tc.compile(job.compiler, job.ctx.path, flags, language, job.syntax_only,
                                job.extra, command)
        if job.pedantic_diff:
            base = [e for e in job.extra if e != "-pedantic"]
            job.baseline = tc.compile(job.compiler, job.ctx.path, flags, language,
                                      job.syntax_only, base, command)
        return job

    tc.map(run, jobs)
    by_path = {c.path: c for c in contexts}
    grouped = {}
    # The group of each warning, by where it is, its compiler, and its message,
    # so that a warning that several builds give, under several rules, is
    # reported once, under that of the first.
    warned = {}
    unstopped = {}
    for job in jobs:
        if job.result is None:
            continue
        if job.expect_stop:
            if not _stopped(job):
                unstopped.setdefault((job.ctx, job.std), []).append(job.compiler)
            continue
        if job.before_check:
            for d in _before_check(job):
                key = (job.ctx.path, d.line, job.rule, job.compiler, d.kind, d.message)
                grouped.setdefault(key, (job.ctx, d.col, []))[2].append(job.std)
            continue
        base = set()
        if job.pedantic_diff and job.baseline is not None:
            base = {(d.path, d.line, d.message) for d in job.baseline}
        for d in job.result:
            if job.pedantic_diff:
                if (d.path, d.line, d.message) in base or d.kind != "warning":
                    continue
            elif d.kind == "warning" and not job.warnings:
                continue
            target = by_path.get(d.path, job.ctx)
            line = d.line if target is not job.ctx or d.path == job.ctx.path else 1
            where = "" if d.path in by_path else f" (in {os.path.relpath(d.path, cfg.root)})"
            rule = WARNING if d.kind == "warning" and job.rule in (ERROR, HEADER) else job.rule
            key = (target.path, line, rule, job.compiler, d.kind, d.message + where)
            if d.kind == "warning":
                key = warned.setdefault((target.path, line, job.compiler, d.message + where), key)
            grouped.setdefault(key, (target, d.col, []))[2].append(job.std)
    for (path, line, rule, compiler, kind, message), (target, col, stds) in grouped.items():
        stds = [s for s in stds if s]
        std_text = f" with -std={', '.join(dict.fromkeys(stds))}" if stds else ""
        target.report(rule, (line, max(col - 1, 0)), f"{NAMES[compiler]}{std_text}: {kind}: "
                      f"{message}")
    for (ctx, std), compilers in unstopped.items():
        names = " and ".join(NAMES[c] for c in compilers)
        ctx.report(MINIMUM, (1, 0), f"{names} with -std={std}: the build goes on past every "
                   "#error of the file's own, though the configuration gives it a later "
                   "minimum")
    _x86_suffixes(project, contexts)
    return []


def _below_minimum(ctx):
    """The builds that a minimum the configuration gives says an #error of
    the file's own stops: as the C standard just below it, and as the C++
    one just below a public header's, or as the oldest and the newest where
    the header is no C++."""
    out = []
    if ctx.configured_minimum is not None:
        rank = standard_rank(ctx.configured_minimum)
        if rank > 0:
            out.append((C_DIALECTS[rank - 1][0], "c"))
    if ctx.public_header and ctx.configured_cxx:
        years = list(CXX_VERSIONS)
        if ctx.cxx_floor is None:
            out += [(f"c++{y}", "c++") for y in dict.fromkeys((years[0], years[-1]))]
        elif ctx.cxx_floor != years[0]:
            out.append((f"c++{years[years.index(ctx.cxx_floor) - 1]}", "c++"))
    return out


def _before_check(job):
    """The diagnostics of a build as C89 or C++98 that come before the file's
    standard check, or inside it but for its own #errors."""
    ctx = job.ctx
    g = ctx.standard_check
    errors = {d.line for d in ctx.lexed.directives if d.name == "error"
              and g.opener.line <= d.line <= g.last_line}
    return [d for d in job.result
            if d.path == ctx.path and d.kind in ("error", "fatal error", "warning")
            and d.line <= g.last_line and d.line not in errors]


def _stopped(job):
    """Whether an #error of the file's own stopped a build."""
    ctx = job.ctx
    lines = {d.line for d in ctx.lexed.directives if d.name == "error"}
    return any(d.kind in ("error", "fatal error") and d.path == ctx.path and d.line in lines
               for d in job.result)


# x86 size suffixes.

def _x86_mode(project, ctx, asm=False):
    flags = project.config.flags_for(ctx.rel) + (project.config.asm_flags if asm else [])
    macros = project.toolchain.predefined_macros(
        [f for f in flags if f.startswith(("-m", "--target", "-target"))], "clang"
    )
    if "__x86_64__" in macros:
        return 64
    if "__i386__" in macros:
        return 32
    return None


def _x86_suffixes(project, contexts):
    tc = project.toolchain
    if not tc.found("llvm-mc"):
        return
    for ctx in contexts:
        if ctx.is_asm:
            mode = _x86_mode(project, ctx, asm=True)
            if mode:
                _asm_file(project, ctx, mode)
        elif ctx.is_c and ctx.tu is not None:
            mode = _x86_mode(project, ctx)
            if mode:
                _inline(project, ctx, mode)


LINE_MARKER_RE = re.compile(r'^# (\d+) "([^"]*)"')


def _asm_file(project, ctx, mode):
    tc = project.toolchain
    cfg = project.config
    gcc = cfg.gcc_for(ctx.rel)
    compiler = "gcc" if gcc is not None else "clang"
    flags = cfg.flags_for(ctx.rel, compiler) + cfg.asm_flags
    program = gcc if gcc is not None else cfg.clang
    rc, out, err = tc.run([program, "-E", "-x", "assembler-with-cpp"] + flags + [ctx.path])
    if rc != 0:
        return
    instructions = []
    where = []
    line = 0
    current = None
    code_mode = mode
    for raw in out.splitlines():
        m = LINE_MARKER_RE.match(raw)
        if m:
            line = int(m.group(1))
            current = os.path.normpath(os.path.join(cfg.root, m.group(2)))
            continue
        here = line
        line += 1
        if current != ctx.path:
            continue
        for stmt in raw.split(";"):
            s = stmt.strip()
            low = s.lower()
            if low.startswith(".code16"):
                code_mode = 16
                continue
            if low.startswith(".code32"):
                code_mode = 32
                continue
            if low.startswith(".code64"):
                code_mode = 64
                continue
            parts = x86.split_statement(s)
            if parts is None:
                continue
            prefix, mnemonic, operands = parts
            instructions.append(x86.Instruction(len(instructions), mnemonic, operands,
                                                code_mode, prefix))
            where.append(here)
    triple = "x86_64" if mode == 64 else "i386"
    found = x86.check(tc, instructions, triple)
    for k, suffix in found.items():
        inst = instructions[k]
        ctx.report(SUFFIX, (where[k], _column(ctx, where[k], inst.mnemonic)),
                   f"'{inst.mnemonic}' has an operand size, so it takes its size suffix: "
                   f"without one, it assembles as '{inst.mnemonic}{suffix}'")


def _column(ctx, line, word):
    text = ctx.source.line(line)
    m = re.search(r"\b" + re.escape(word) + r"\b", text)
    return m.start() if m else 0


def _literal_body(tok):
    text = tok.text
    q = text.index('"')
    return text[q + 1 : -1]


def _template(ctx, stmt):
    """An asm statement's template, as (text, line) of each instruction."""
    pieces = stmt.template.pieces if isinstance(stmt.template, cst.StringLit) else [
        stmt.template
    ]
    text = ""
    lines = []
    for p in pieces:
        if isinstance(p, cst.Node):
            m = ctx.pp.macro(p.first.text) if isinstance(p, cst.Name) else None
            if m is None or not m.body or not all(t.kind == STRING for t in m.body):
                return None
            for t in m.body:
                body = x86.unescape(_literal_body(t))
                lines.extend([p.first.line] * (body.count("\n") + 1))
                text += body
            continue
        if p.kind != STRING:
            return None
        body = x86.unescape(_literal_body(p))
        text += body
        lines.extend([p.line] * body.count("\n"))
    lines.append(pieces[-1].first.line if isinstance(pieces[-1], cst.Node) else pieces[-1].line)
    out = []
    for k, chunk in enumerate(text.split("\n")):
        line = lines[k] if k < len(lines) else lines[-1]
        for stmt_text in chunk.split(";"):
            out.append((stmt_text.strip(), line))
    return out


def _operands(stmt):
    out = []
    for sec in stmt.sections[:2]:
        for op in sec.operands:
            if op.constraint is None:
                continue
            c = op.constraint
            lits = [p for p in c.pieces if not isinstance(p, cst.Node)] if isinstance(
                c, cst.StringLit) else []
            constraint = "".join(_literal_body(t) for t in lits)
            out.append((op.name.text if op.name is not None else None, constraint))
    return out


def _inline(project, ctx, mode):
    tc = project.toolchain
    instructions = []
    where = []
    for node in ctx.tu.walk():
        if not isinstance(node, cst.AsmStmt):
            continue
        template = _template(ctx, node)
        if template is None:
            continue
        operands = _operands(node)
        for text, line in template:
            if not text:
                continue
            used = x86.referenced(text, operands)[:3]
            combos = [{}]
            for k in used:
                combos = [{**c, k: w} for c in combos for w in x86.WIDTHS]
            for widths in combos:
                body = x86.substitute(text, operands, widths, mode) if operands else text
                if body is None:
                    continue
                parts = x86.split_statement(body)
                if parts is None:
                    break
                prefix, mnemonic, ops = parts
                instructions.append(x86.Instruction(len(instructions), mnemonic, ops, mode,
                                                    prefix))
                where.append((line, mnemonic))
                if not used:
                    break
    triple = "x86_64" if mode == 64 else "i386"
    found = x86.check(tc, instructions, triple)
    seen = set()
    for k, suffix in found.items():
        line, mnemonic = where[k]
        if (line, mnemonic) in seen:
            continue
        seen.add((line, mnemonic))
        ctx.report(SUFFIX, (line, _column(ctx, line, mnemonic)),
                   f"'{mnemonic}' has an operand size, so it takes its size suffix, after the "
                   "size of its operands")


_ = (Finding, standard_year)
