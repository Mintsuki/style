"""Clang's view of the code, through libclang.

For each file it records what the parser needs to know (typedef names,
macros, the branches the compiler takes), and checks what only types can
settle: truth values, sizeof operands, casts of addresses, VLAs, and the
headers that declare what the file uses.
"""

import ctypes
import multiprocessing
import os
import re
import subprocess
import sys

from .config import standard_year

try:
    import clang.cindex as ci
except ImportError:  # pragma: no cover - without libclang, these checks skip
    ci = None

_ROOT = [os.getcwd()]


def _abs(name):
    """A path libclang gives, which is relative to the project's root
    where the include path is."""
    if os.path.isabs(name):
        return os.path.normpath(name)
    return os.path.normpath(os.path.join(_ROOT[0], name))


UNARY_LNOT = 10
UNARY_DEREF = 6
UNARY_ADDROF = 5
# +x, -x, ~x, and !x, which a constant expression may hold.
UNARY_CONSTANT = {7, 8, 9, 10}
COMPARISONS = {"LT", "GT", "LE", "GE", "EQ", "NE", "LAnd", "LOr"}
_resource_dir = None
_ctypes_ready = False


class FileSemantic:
    def __init__(self):
        # The lines of the register variables that the checks saw.
        self.register_lines = set()
        self.typedefs = set()
        self.values = set()
        self.macros = {}
        self.skipped = None
        self.global_variables = set()
        # The functions and typedefs that the file's headers declare.
        self.header_functions = set()
        self.header_typedefs = set()
        self.noreturn = set()
        self.pending = []
        # The names in the file that nothing declares, as clang reports them:
        # (line, column, name), the column 1-based.
        self.undeclared = []
        self.includes = set()
        # For each word, the macros whose bodies hold it, such as the
        # macros that stand for static or for an asm label.
        self.macro_words = {}

    def add(self, rule, line, col, message):
        self.pending.append((rule, line, col, message))


def available():
    return ci is not None


def resource_dir():
    global _resource_dir
    if _resource_dir is None:
        try:
            _resource_dir = subprocess.run(
                ["clang", "-print-resource-dir"], capture_output=True, text=True, timeout=30
            ).stdout.strip()
        except (OSError, subprocess.SubprocessError):
            _resource_dir = ""
    return _resource_dir


def _setup_ctypes():
    global _ctypes_ready
    if _ctypes_ready:
        return
    lib = ci.conf.lib

    class SourceRangeList(ctypes.Structure):
        _fields_ = [("count", ctypes.c_uint), ("ranges", ctypes.POINTER(ci.SourceRange))]

    lib.clang_getSkippedRanges.restype = ctypes.POINTER(SourceRangeList)
    lib.clang_getSkippedRanges.argtypes = [ci.TranslationUnit, ci.File]
    lib.clang_disposeSourceRangeList.argtypes = [ctypes.POINTER(SourceRangeList)]
    lib.clang_getCursorUnaryOperatorKind.restype = ctypes.c_int
    lib.clang_getCursorUnaryOperatorKind.argtypes = [ci.Cursor]
    lib.clang_Cursor_isMacroFunctionLike.restype = ctypes.c_uint
    lib.clang_Cursor_isMacroFunctionLike.argtypes = [ci.Cursor]
    lib.clang_Cursor_isMacroBuiltin.restype = ctypes.c_uint
    lib.clang_Cursor_isMacroBuiltin.argtypes = [ci.Cursor]
    lib.clang_getSpellingLocation.argtypes = [
        ci.SourceLocation, ctypes.POINTER(ctypes.c_void_p), ctypes.POINTER(ctypes.c_uint),
        ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
    ]
    lib.clang_getSpellingLocation.restype = None
    lib.clang_getFileName.argtypes = [ctypes.c_void_p]
    _ctypes_ready = True


def parse_args(ctx, run=None):
    """The arguments of the libclang pass over a file, for one of the runs
    that the configuration gives: (target, flags)."""
    cfg = ctx.config
    target, extra = run if run is not None else (cfg.target, [])
    flags = list(cfg.flags_for(ctx.rel)) + list(extra)
    if not any(f.startswith("-std=") for f in flags):
        std = _min_standard(ctx)
        flags.append(f"-std={std}")
    # Of the warnings, only the one for a function that nothing declares,
    # which include.what-you-use reads, and as a warning, as the probes of
    # macros take errors for failures.
    args = ["-x", "c"] + flags + [f"-working-directory={cfg.root}", "-ferror-limit=0",
                                  "-Wno-everything", "-Wimplicit-function-declaration",
                                  "-Wno-error=implicit-function-declaration"]
    rd = resource_dir()
    if rd:
        args += ["-resource-dir", rd]
    if target:
        args += [f"--target={target}"]
    return args


def _min_standard(ctx):
    """The oldest standard that builds a file: the minimum that the
    configuration gives it, else the oldest of its own standards, in the
    project's spelling where it has one, as a build below a header's minimum
    stops at its #error and leaves the rest of it unread."""
    if getattr(ctx, "configured_minimum", None):
        return ctx.configured_minimum
    stds = ctx.config.standards
    best = stds[0]
    order = {89: 0, 99: 1, 11: 2, 17: 3, 23: 4}
    for s in stds:
        if order[standard_year(s)] < order[standard_year(best)]:
            best = s
    year = getattr(ctx, "min_year", standard_year(best))
    if standard_year(best) != year:
        best = next((s for s in stds if standard_year(s) == year), f"c{year}")
    return best


def analyse(project, contexts, jobs=1):
    """Give each file what Clang tells of it, from as many processes as there
    are jobs, as the files need nothing of each other here."""
    if ci is None:
        return
    _setup_ctypes()
    _ROOT[0] = project.config.root
    jobs = min(jobs, len(contexts))
    if jobs <= 1:
        for ctx in contexts:
            ctx.semantic = _analyse_file(ctx)
        return
    # The processes are forks, which have the contexts already, and what
    # resource_dir() finds, once.
    resource_dir()
    _WORK[:] = contexts
    # What is on standard output's buffer would be written by each of them.
    sys.stdout.flush()
    sys.stderr.flush()
    with multiprocessing.get_context("fork").Pool(jobs) as pool:
        for ctx, sem in zip(contexts, pool.imap(_analyse_nth, range(len(contexts)))):
            ctx.semantic = sem
    _WORK.clear()


# The contexts that the processes of analyse() work on.
_WORK = []


def _analyse_nth(k):
    return _analyse_file(_WORK[k])


def _analyse_file(ctx):
    index = ci.Index.create()
    runs = []
    for run in ctx.config.semantic_runs:
        try:
            tu = index.parse(ctx.path, args=parse_args(ctx, run),
                             options=ci.TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD)
        except ci.TranslationUnitLoadError:
            continue
        sem = FileSemantic()
        try:
            _collect(ctx, tu, sem)
            probes = _unexpanded_macros(ctx, tu)
        finally:
            del tu
        if probes:
            _probe(index, ctx, sem, probes, run)
        runs.append(sem)
    return _merged(runs) if runs else None


# Findings that tell of something a file lacks a use for, which hold only
# where every run finds them: what one target's code uses, another's may not.
_ABSENCE = {"include.unused"}


def _merged(runs):
    """What the runs of the libclang pass over a file found, as one: the
    first decides which branches are taken as built."""
    out = runs[0]
    for sem in runs[1:]:
        for name in ("register_lines", "typedefs", "values", "global_variables",
                     "header_functions", "header_typedefs", "noreturn", "includes"):
            getattr(out, name).update(getattr(sem, name))
        for name, entry in sem.macros.items():
            prev = out.macros.get(name)
            kind = entry[1] if prev is None else _macro_kind(prev[1], entry[1])
            out.macros[name] = (entry[0], kind)
        for word, names in sem.macro_words.items():
            out.macro_words.setdefault(word, set()).update(names)
        out.undeclared += [u for u in sem.undeclared if u not in out.undeclared]
    pending = []
    for sem in runs:
        for item in sem.pending:
            if item in pending:
                continue
            if item[0] in _ABSENCE and not all(item in other.pending for other in runs):
                continue
            pending.append(item)
    out.pending = pending
    return out


def _macro_kind(one, other):
    """What a macro stands for in a declaration, from what two definitions of
    it do: one that gives nothing leaves it to the other."""
    if one == other or other == "empty":
        return one
    return other if one == "empty" else None


def _unexpanded_macros(ctx, tu):
    """The function-like macros that the file defines and that nothing in its
    translation unit expands, which the checks would otherwise never see:
    (name, parameter count, whether variadic, first line, last line)."""
    lib = ci.conf.lib
    defined = {}
    expanded = set()
    for c in tu.cursor.get_children():
        if c.kind == ci.CursorKind.MACRO_INSTANTIATION:
            expanded.add(c.spelling)
        elif c.kind == ci.CursorKind.MACRO_DEFINITION:
            if c.location.file is None or _abs(c.location.file.name) != ctx.path:
                continue
            if not lib.clang_Cursor_isMacroFunctionLike(c):
                continue
            toks = [t.spelling for t in c.get_tokens()]
            count, variadic = 0, False
            for t in toks[2:]:
                if t == ")":
                    break
                if t == "...":
                    variadic = True
                elif t != ",":
                    count += 1
            defined[c.spelling] = (count, variadic, c.extent.start.line, c.extent.end.line)
    return [(name,) + info for name, info in defined.items() if name not in expanded]


def _probe(index, ctx, sem, probes, run=None):
    """Check the bodies of macros that nothing expands by expanding each in a
    function appended to the file, with long arguments, keeping what is found
    in their bodies. A macro whose expansion does not compile, as one that
    takes a type or a member's name, is left alone."""
    text = ctx.source.text
    base = text if text.endswith("\n") else text + "\n"
    first = base.count("\n") + 1
    lines = []
    probe_of = {}
    for k, (name, count, variadic, start, end) in enumerate(probes):
        n = count + (1 if variadic else 0)
        decls = "".join(f"long style_lint_arg{i} = 1; " for i in range(n))
        args = ", ".join(f"style_lint_arg{i}" for i in range(n))
        probe_of[first + k] = (start, end)
        lines.append(f"static void style_lint_probe{k}(void) {{ {decls}{name}({args}); }}")
    try:
        tu = index.parse(ctx.path, args=parse_args(ctx, run),
                         unsaved_files=[(ctx.path, base + "\n".join(lines) + "\n")],
                         options=ci.TranslationUnit.PARSE_DETAILED_PROCESSING_RECORD)
    except ci.TranslationUnitLoadError:
        return
    try:
        failed = set()
        for d in tu.diagnostics:
            if d.severity < ci.Diagnostic.Error:
                continue
            for loc in [d.location] + [n.location for n in d.children]:
                if loc.file is None or _abs(loc.file.name) != ctx.path:
                    continue
                if loc.line in probe_of:
                    failed.add(probe_of[loc.line])
                for start, end in probe_of.values():
                    if start <= loc.line <= end:
                        failed.add((start, end))
        found = FileSemantic()
        _checks(ctx, tu, found, first_line=first)
    finally:
        del tu
    sem.register_lines.update(line for line in found.register_lines
                              if not any(start <= line <= end for start, end in failed))
    have = set(sem.pending)
    for item in found.pending:
        line = item[1]
        if line >= first or any(start <= line <= end for start, end in failed):
            continue
        if item not in have:
            sem.pending.append(item)
            have.add(item)


def _main_file(cursor_location, path):
    f = cursor_location.file
    return f is not None and _abs(f.name) == path


# How clang reports a name that nothing declares: as an error, or for a
# function in C89 as a warning.
UNDECLARED_RE = re.compile(
    r"(?:unknown type name|use of undeclared identifier|call to undeclared (?:library )?function"
    r"|implicitly declaring library function|implicit declaration of function) "
    r"'([A-Za-z_][A-Za-z0-9_]*)'"
)


def _undeclared(tu, path):
    out = []
    for d in tu.diagnostics:
        loc = d.location
        if loc.file is None or _abs(loc.file.name) != path:
            continue
        m = UNDECLARED_RE.search(d.spelling)
        if m is not None:
            out.append((loc.line, loc.column, m.group(1)))
    return out


def _collect(ctx, tu, sem):
    path = ctx.path
    sem.undeclared = _undeclared(tu, path)
    sem.skipped = _skipped(tu, path)
    sem.includes = {_abs(inc.include.name) for inc in tu.get_includes()
                    if inc.depth == 1 and inc.include is not None}
    lib = ci.conf.lib
    from .pp import classify_tokens_as_specifiers

    survey = _Survey(ctx)
    for c in tu.cursor.walk_preorder():
        k = c.kind
        if k == ci.CursorKind.TYPEDEF_DECL:
            sem.typedefs.add(c.spelling)
            if not _main_file(c.location, path):
                sem.header_typedefs.add(c.spelling)
            survey.declared(c)
        elif k == ci.CursorKind.FUNCTION_DECL:
            sem.values.add(c.spelling)
            if not _main_file(c.location, path):
                sem.header_functions.add(c.spelling)
            if _is_noreturn(c):
                sem.noreturn.add(c.spelling)
            survey.declared(c)
        elif k == ci.CursorKind.VAR_DECL:
            sem.values.add(c.spelling)
            if c.semantic_parent is not None and c.semantic_parent.kind == (
                ci.CursorKind.TRANSLATION_UNIT
            ):
                sem.global_variables.add(c.spelling)
                survey.declared(c)
        elif k == ci.CursorKind.ENUM_CONSTANT_DECL:
            sem.values.add(c.spelling)
            survey.declared(c)
        elif k == ci.CursorKind.MACRO_DEFINITION:
            if c.location.file is None or lib.clang_Cursor_isMacroBuiltin(c):
                continue
            survey.declared(c)
            function_like = bool(lib.clang_Cursor_isMacroFunctionLike(c))
            toks = list(c.get_tokens())
            body = _macro_body_tokens(toks, function_like)
            for t in body:
                if t.text in ("static", "extern", "__asm__", "__asm", "asm"):
                    sem.macro_words.setdefault(t.text, set()).add(c.spelling)
            kind = classify_tokens_as_specifiers(body, lambda n: n in sem.typedefs, {})
            prev = sem.macros.get(c.spelling)
            if prev is not None:
                kind = _macro_kind(prev[1], kind)
            sem.macros[c.spelling] = (function_like, kind)
        elif k in _TAG_KINDS:
            survey.declared(c, tag=True)
        elif k == ci.CursorKind.INCLUSION_DIRECTIVE:
            survey.included(c)
        elif k in _REFERENCE_KINDS:
            survey.referenced(c)
    _checks(ctx, tu, sem)
    _includes(ctx, sem, survey)
    _unused_includes(ctx, sem, survey)


class _Tok:
    """A libclang token, as the specifier classifier reads it."""

    __slots__ = ("kind", "text")

    def __init__(self, kind, text):
        self.kind = kind
        self.text = text

    def is_punct(self, *texts):
        return self.kind == "punct" and self.text in texts


def _macro_body_tokens(toks, function_like):
    spellings = [t.spelling for t in toks]
    i = 1
    if function_like:
        while i < len(spellings) and spellings[i] != ")":
            i += 1
        i += 1
    out = []
    for t in toks[i:]:
        kind = {
            ci.TokenKind.IDENTIFIER: "ident", ci.TokenKind.KEYWORD: "ident",
            ci.TokenKind.PUNCTUATION: "punct", ci.TokenKind.LITERAL: "number",
        }.get(t.kind, "other")
        out.append(_Tok(kind, t.spelling))
    return out


def _is_noreturn(c):
    try:
        texts = [t.spelling for t in c.get_tokens()][:12]
    except Exception:  # noqa: BLE001 - tokens of a cursor from a macro
        return False
    return any(t in ("_Noreturn", "noreturn", "__noreturn__") for t in texts)


def _skipped(tu, path):
    lib = ci.conf.lib
    try:
        f = ci.File.from_name(tu, path)
    except Exception:  # noqa: BLE001 - a file the TU does not know
        return None
    lst = lib.clang_getSkippedRanges(tu, f)
    out = []
    try:
        for i in range(lst.contents.count):
            r = lst.contents.ranges[i]
            out.append((r.start.line, r.end.line))
    finally:
        lib.clang_disposeSourceRangeList(lst)
    out.sort()
    return out


# Checks.

def _strip(c):
    """Look through parentheses and implicit casts."""
    while c is not None and c.kind in (ci.CursorKind.PAREN_EXPR, ci.CursorKind.UNEXPOSED_EXPR):
        kids = list(c.get_children())
        if len(kids) != 1:
            break
        if c.kind == ci.CursorKind.UNEXPOSED_EXPR and not kids[0].kind.is_expression():
            break
        c = kids[0]
    return c


def _token_at(ctx, c):
    """The source text a cursor starts with, in this file."""
    loc = c.extent.start
    if loc.file is None or _abs(loc.file.name) != ctx.path:
        return None
    return ctx.source.text[loc.offset:c.extent.end.offset] if ctx.source.text.isascii() else None


def is_truth(ctx, c):
    c = _strip(c)
    if c is None:
        return True
    k = c.kind
    canonical = c.type.get_canonical().kind
    if canonical == ci.TypeKind.BOOL:
        return True
    if k == ci.CursorKind.BINARY_OPERATOR:
        op = c.binary_operator.name
        if op in COMPARISONS:
            return True
        if op == "Comma":
            kids = list(c.get_children())
            return is_truth(ctx, kids[-1]) if kids else False
        return False
    if k == ci.CursorKind.UNARY_OPERATOR:
        if ci.conf.lib.clang_getCursorUnaryOperatorKind(c) == UNARY_LNOT:
            kid = _strip(next(iter(c.get_children()), None))
            if kid is not None and kid.kind == ci.CursorKind.UNARY_OPERATOR and (
                ci.conf.lib.clang_getCursorUnaryOperatorKind(kid) == UNARY_LNOT
            ):
                return True
            return is_truth(ctx, kid)
        return False
    if k == ci.CursorKind.CONDITIONAL_OPERATOR:
        kids = list(c.get_children())
        return len(kids) == 3 and is_truth(ctx, kids[1]) and is_truth(ctx, kids[2])
    if k == ci.CursorKind.CXX_BOOL_LITERAL_EXPR:
        return True
    if k == ci.CursorKind.INTEGER_LITERAL:
        text = _token_at(ctx, c)
        return text in ("true", "false")
    if k == ci.CursorKind.CALL_EXPR:
        if c.spelling in ("__builtin_expect", "__builtin_expect_with_probability"):
            kids = [x for x in c.get_children()][1:]
            return bool(kids) and is_truth(ctx, kids[0])
        return False
    return False


def _report_at(ctx, sem, c, rule, message, at_name=False):
    loc = c.location if at_name else c.extent.start
    if loc.file is None or _abs(loc.file.name) != ctx.path:
        return
    line, col = loc.line, loc.column - 1
    sem.add(rule, line, col, message)


def _what(c):
    canonical = _strip(c).type.get_canonical().kind if _strip(c) is not None else None
    if canonical == ci.TypeKind.POINTER:
        return "compare the pointer with NULL (nullptr in C23)"
    return "compare it, as in '!= 0'"


def _checks(ctx, tu, sem, first_line=None):
    """The checks that need types. With first_line, only the code from that
    line on, where the probes of unexpanded macros are."""
    from .rules import semantics as rules

    path = ctx.path
    functions = []
    double_negations = set()
    registers = _RegisterVariables()
    for c in tu.cursor.walk_preorder():
        loc = c.location
        if loc.file is None or _abs(loc.file.name) != path:
            continue
        if first_line is not None and loc.line < first_line:
            continue
        k = c.kind
        if k in (ci.CursorKind.IF_STMT, ci.CursorKind.WHILE_STMT, ci.CursorKind.DO_STMT):
            kids = list(c.get_children())
            cond = kids[0] if k != ci.CursorKind.DO_STMT else (kids[1] if len(kids) > 1 else None)
            if cond is not None:
                _truth(ctx, sem, cond, f"a condition of '{_keyword(k)}'", c)
        elif k == ci.CursorKind.FOR_STMT:
            _for_condition(ctx, sem, c)
        elif k == ci.CursorKind.CONDITIONAL_OPERATOR:
            kids = list(c.get_children())
            if kids:
                _truth(ctx, sem, kids[0], "the condition of '?:'", c)
        elif k == ci.CursorKind.BINARY_OPERATOR and c.binary_operator.name in ("LAnd", "LOr"):
            op = "&&" if c.binary_operator.name == "LAnd" else "||"
            for kid in c.get_children():
                _truth(ctx, sem, kid, f"an operand of '{op}'", c)
        elif k == ci.CursorKind.UNARY_OPERATOR and ci.conf.lib.clang_getCursorUnaryOperatorKind(
            c
        ) == UNARY_LNOT:
            if c.extent.start.offset in double_negations:
                # The inner ! of !!x, which makes a truth value of anything.
                continue
            kid = next(iter(c.get_children()), None)
            inner = _strip(kid)
            if inner is not None and inner.kind == ci.CursorKind.UNARY_OPERATOR and (
                ci.conf.lib.clang_getCursorUnaryOperatorKind(inner) == UNARY_LNOT
            ):
                double_negations.add(inner.extent.start.offset)
                continue
            _truth(ctx, sem, kid, "the operand of '!'", c)
        elif k in (ci.CursorKind.PARM_DECL, ci.CursorKind.TYPEDEF_DECL) and _variably_modified(
            c.type
        ):
            _report_at(ctx, sem, c, rules.VLA, f"'{c.spelling}' has a variably modified type",
                       at_name=True)
        elif k == ci.CursorKind.VAR_DECL:
            if c.type.kind == ci.TypeKind.VARIABLEARRAY:
                _report_at(ctx, sem, c, rules.VLA, f"'{c.spelling}' is a variable-length array",
                           at_name=True)
            elif _variably_modified(c.type):
                _report_at(ctx, sem, c, rules.VLA, f"'{c.spelling}' has a variably modified type",
                           at_name=True)
            if c.type.get_canonical().kind == ci.TypeKind.BOOL:
                init = [x for x in c.get_children() if x.kind.is_expression()]
                if init and not is_truth(ctx, init[-1]):
                    _report_at(ctx, sem, init[-1], rules.TRUTH,
                               f"'{c.spelling}' is a bool, so it takes a truth value: "
                               f"{_what(init[-1])}")
        if k == ci.CursorKind.COMPOUND_STMT:
            registers.block(c)
        elif k == ci.CursorKind.VAR_DECL and _register_variable(c):
            registers.declared.append(c)
        elif k == ci.CursorKind.BINARY_OPERATOR and _register_assignment(c) is not None:
            registers.assigned.append(c)
        elif k == ci.CursorKind.ASM_STMT:
            registers.asms.append(c)
        if k == ci.CursorKind.CXX_UNARY_EXPR:
            _sizeof(ctx, sem, c)
        elif k == ci.CursorKind.CSTYLE_CAST_EXPR:
            _cast(ctx, sem, c)
        elif k == ci.CursorKind.FUNCTION_DECL and c.is_definition():
            functions.append(c)
    for f in functions:
        _bool_returns(ctx, sem, f)
    registers.check(ctx, sem)


def _register_variable(c):
    """A local variable that names its register: register, with an asm
    label."""
    return (c.storage_class == ci.StorageClass.REGISTER
            and any(x.kind == ci.CursorKind.ASM_LABEL_ATTR for x in c.get_children()))


_ASM_API = []


def _asm_api():
    """libclang's functions that read an asm statement's template and
    operands, or None where it is older than LLVM 21, which added them."""
    if not _ASM_API:
        lib = ci.conf.lib
        try:
            lib.clang_Cursor_getGCCAssemblyTemplate.argtypes = [ci.Cursor]
            lib.clang_Cursor_getGCCAssemblyTemplate.restype = ci._CXString
            for which in ("Output", "Input"):
                count = getattr(lib, f"clang_Cursor_getGCCAssemblyNum{which}s")
                count.argtypes = [ci.Cursor]
                count.restype = ctypes.c_uint
                read = getattr(lib, f"clang_Cursor_getGCCAssembly{which}")
                read.argtypes = [ci.Cursor, ctypes.c_uint, ctypes.POINTER(ci._CXString),
                                 ctypes.POINTER(ci.Cursor)]
                read.restype = ctypes.c_uint
            _ASM_API.append(lib)
        except AttributeError:
            _ASM_API.append(None)
    return _ASM_API[0]


def _asm_template(lib, asm):
    return ci._CXString.from_result(lib.clang_Cursor_getGCCAssemblyTemplate(asm))


def _asm_operands(lib, asm, which):
    """An asm statement's outputs or inputs: (constraint, expression)."""
    out = []
    for i in range(getattr(lib, f"clang_Cursor_getGCCAssemblyNum{which}s")(asm)):
        constraint = ci._CXString()
        expr = ci.Cursor()
        if getattr(lib, f"clang_Cursor_getGCCAssembly{which}")(asm, i, ctypes.byref(constraint),
                                                                ctypes.byref(expr)):
            expr._tu = asm._tu
            out.append((ci._CXString.from_result(constraint), expr))
    return out


def _named_register_variable(e):
    """The register variable an operand is, where it is one by its name."""
    while e is not None and e.kind in (ci.CursorKind.PAREN_EXPR, ci.CursorKind.UNEXPOSED_EXPR):
        kids = _expression_kids(e)
        if len(kids) != 1:
            return None
        e = kids[0]
    if e is not None and e.kind == ci.CursorKind.DECL_REF_EXPR:
        r = e.referenced
        if r is not None and r.kind == ci.CursorKind.VAR_DECL and _register_variable(r):
            return r
    return None


# A matching constraint, which puts an input in the register of an output.
_MATCHING_RE = re.compile(r"\s*(?:\d+|\[[A-Za-z_]\w*\])\s*")


def _register_assignment(c):
    """The register variable that an assignment assigns, if any."""
    if c.binary_operator.name != "Assign":
        return None
    kids = list(c.get_children())
    left = _strip_parens(kids[0]) if kids else None
    if left is not None and left.kind == ci.CursorKind.DECL_REF_EXPR:
        r = left.referenced
        if r is not None and r.kind == ci.CursorKind.VAR_DECL and _register_variable(r):
            return r
    return None


def _strip_parens(c):
    while c is not None and c.kind == ci.CursorKind.PAREN_EXPR:
        c = next((x for x in c.get_children() if x.kind.is_expression()), None)
    return c


def _expression_kids(c):
    return [x for x in c.get_children() if x.kind.is_expression()]


_FLOATING = {"FLOAT", "DOUBLE", "LONGDOUBLE", "FLOAT128", "FLOAT16", "HALF", "BFLOAT16",
             "IBM128"}


def _kind(t):
    return t.get_canonical().kind


def _scalar_class(t):
    """What a type is, for conversions: an integer, a pointer (which an
    array or a function decays to), bool, or something else."""
    k = _kind(t)
    if k == ci.TypeKind.BOOL:
        return "bool"
    if k in _integer_kinds() or k == ci.TypeKind.ENUM:
        return "integer"
    if k in (ci.TypeKind.POINTER, ci.TypeKind.CONSTANTARRAY, ci.TypeKind.INCOMPLETEARRAY,
             ci.TypeKind.FUNCTIONPROTO, ci.TypeKind.FUNCTIONNOPROTO):
        return "pointer"
    return None


def _quiet_conversion(dst, src):
    """Whether a conversion needs no code that could call anything: none at
    all, or one between integer, enumeration, and pointer types, to bool
    only from bool."""
    if dst.get_canonical().spelling == src.get_canonical().spelling:
        return _kind(dst) != ci.TypeKind.ATOMIC
    a, b = _scalar_class(dst), _scalar_class(src)
    if a is None or b is None:
        return False
    return a != "bool" or b == "bool"


def _constant_expression(c):
    """An expression of literals, enumerators, and sizeof alone, which the
    compiler works out itself."""
    c = _strip_parens(c)
    if c is None:
        return False
    k = c.kind
    if k in (ci.CursorKind.INTEGER_LITERAL, ci.CursorKind.FLOATING_LITERAL,
             ci.CursorKind.CHARACTER_LITERAL, ci.CursorKind.IMAGINARY_LITERAL,
             ci.CursorKind.CXX_UNARY_EXPR):
        return True
    if k == ci.CursorKind.DECL_REF_EXPR:
        r = c.referenced
        return r is not None and r.kind == ci.CursorKind.ENUM_CONSTANT_DECL
    if k == ci.CursorKind.UNARY_OPERATOR:
        if ci.conf.lib.clang_getCursorUnaryOperatorKind(c) not in UNARY_CONSTANT:
            return False
        return all(_constant_expression(x) for x in _expression_kids(c))
    if k == ci.CursorKind.BINARY_OPERATOR:
        if c.binary_operator.name in ("Assign", "Comma") or c.binary_operator.name.endswith(
                "Assign"):
            return False
        return all(_constant_expression(x) for x in _expression_kids(c))
    if k in (ci.CursorKind.CONDITIONAL_OPERATOR, ci.CursorKind.CSTYLE_CAST_EXPR,
             ci.CursorKind.UNEXPOSED_EXPR):
        kids = _expression_kids(c)
        return bool(kids) and all(_constant_expression(x) for x in kids)
    return False


def _place(c):
    """An lvalue whose address needs no code that could call anything: a
    name, a member of one, or an element of one at a constant index."""
    c = _strip_parens(c)
    if c is None:
        return False
    k = c.kind
    if k == ci.CursorKind.DECL_REF_EXPR:
        r = c.referenced
        return r is not None and r.kind in (ci.CursorKind.VAR_DECL, ci.CursorKind.PARM_DECL,
                                            ci.CursorKind.FUNCTION_DECL)
    if k == ci.CursorKind.MEMBER_REF_EXPR:
        r = c.referenced
        if r is not None and r.kind == ci.CursorKind.FIELD_DECL and r.is_bitfield():
            return False
        kids = _expression_kids(c)
        if not kids:
            return False
        base = kids[0]
        # p->m takes p's value, s.m s's place.
        return _quiet_value(base) if _kind(base.type) == ci.TypeKind.POINTER else _place(base)
    if k == ci.CursorKind.ARRAY_SUBSCRIPT_EXPR:
        kids = _expression_kids(c)
        return len(kids) == 2 and _constant_expression(kids[1]) and _quiet_value(kids[0])
    if k == ci.CursorKind.UNARY_OPERATOR and ci.conf.lib.clang_getCursorUnaryOperatorKind(
            c) == UNARY_DEREF:
        kids = _expression_kids(c)
        return len(kids) == 1 and _quiet_value(kids[0])
    return False


def _access_may_call(c):
    """Whether reading an object may take a library routine on some target:
    one in another address space, of a type aligned below its size, or a
    member, at any depth, of a packed structure or union."""
    while c is not None:
        t = c.type
        try:
            if t.get_address_space() != 0:
                return True
        except (AttributeError, ci.LibclangError):
            pass
        # An array or a function is not read here: its name gives its address.
        size, align = t.get_size(), t.get_align()
        if _kind(t) not in _NOT_READ and size > 1 and 0 < align < size:
            return True
        if c.kind == ci.CursorKind.MEMBER_REF_EXPR:
            r = c.referenced
            # A byte is never misaligned.
            if r is not None and r.kind == ci.CursorKind.FIELD_DECL and size > 1 and (
                    _packed(r) or _packed(r.semantic_parent)):
                return True
            kids = _expression_kids(c)
            # s.m is read at its place in s, p->m wherever p points.
            c = _strip_parens(kids[0]) if kids and _kind(kids[0].type) != ci.TypeKind.POINTER \
                else None
        elif c.kind == ci.CursorKind.ARRAY_SUBSCRIPT_EXPR:
            kids = _expression_kids(c)
            base = _strip_parens(kids[0]) if kids else None
            while base is not None and base.kind == ci.CursorKind.UNEXPOSED_EXPR:
                inner = _expression_kids(base)
                base = _strip_parens(inner[0]) if inner else None
            c = base if base is not None and base.kind in (
                ci.CursorKind.MEMBER_REF_EXPR, ci.CursorKind.ARRAY_SUBSCRIPT_EXPR,
                ci.CursorKind.DECL_REF_EXPR) else None
        else:
            c = None
    return False


_NOT_READ = {ci.TypeKind.CONSTANTARRAY, ci.TypeKind.INCOMPLETEARRAY, ci.TypeKind.VARIABLEARRAY,
             ci.TypeKind.DEPENDENTSIZEDARRAY, ci.TypeKind.FUNCTIONPROTO,
             ci.TypeKind.FUNCTIONNOPROTO, ci.TypeKind.RECORD}


def _packed(c):
    return c is not None and any(x.kind == ci.CursorKind.PACKED_ATTR for x in c.get_children())


def _quiet_value(c):
    """Whether working out a value needs no code that could call a function
    or a library routine."""
    c = _strip_parens(c)
    if c is None:
        return False
    if _kind(c.type) == ci.TypeKind.RECORD:
        # A copy, which may be a call of memcpy.
        return False
    if _constant_expression(c):
        return True
    k = c.kind
    if k in (ci.CursorKind.UNEXPOSED_EXPR, ci.CursorKind.CSTYLE_CAST_EXPR):
        kids = _expression_kids(c)
        if len(kids) != 1:
            return False
        return _quiet_conversion(c.type, kids[0].type) and _quiet_value(kids[0])
    if k == ci.CursorKind.STRING_LITERAL:
        return True
    if k == ci.CursorKind.DECL_REF_EXPR:
        r = c.referenced
        if r is None:
            return False
        if r.kind in (ci.CursorKind.ENUM_CONSTANT_DECL, ci.CursorKind.FUNCTION_DECL):
            return True
        if r.kind not in (ci.CursorKind.VAR_DECL, ci.CursorKind.PARM_DECL):
            return False
        if r.kind == ci.CursorKind.VAR_DECL and _register_variable(r):
            return False
        return _kind(c.type) != ci.TypeKind.ATOMIC and not _access_may_call(c)
    if k == ci.CursorKind.UNARY_OPERATOR and ci.conf.lib.clang_getCursorUnaryOperatorKind(
            c) == UNARY_ADDROF:
        kids = _expression_kids(c)
        return len(kids) == 1 and _place(kids[0])
    if k in (ci.CursorKind.MEMBER_REF_EXPR, ci.CursorKind.ARRAY_SUBSCRIPT_EXPR,
             ci.CursorKind.UNARY_OPERATOR):
        # A load, through a place that needs nothing called, of no atomic.
        return _kind(c.type) != ci.TypeKind.ATOMIC and _place(c) and not _access_may_call(c)
    return False


def _value_problem(c):
    """What makes a value one that may need a call, for a finding."""
    c = _strip_parens(c)
    if c is None or _quiet_value(c):
        return None
    k = c.kind
    if _kind(c.type) == ci.TypeKind.RECORD:
        return "a copy of a structure or union"
    if k in (ci.CursorKind.DECL_REF_EXPR, ci.CursorKind.MEMBER_REF_EXPR,
             ci.CursorKind.ARRAY_SUBSCRIPT_EXPR, ci.CursorKind.UNARY_OPERATOR) \
            and _kind(c.type) != ci.TypeKind.ATOMIC and _access_may_call(c) \
            and (k == ci.CursorKind.DECL_REF_EXPR or _place(c)):
        return ("a read of an object in another address space, of a type aligned below its "
                "size, or in a packed structure or union")
    if k in (ci.CursorKind.UNEXPOSED_EXPR, ci.CursorKind.CSTYLE_CAST_EXPR):
        kids = _expression_kids(c)
        if len(kids) != 1:
            return "an expression"
        if _quiet_conversion(c.type, kids[0].type):
            return _value_problem(kids[0])
        names = {_kind(c.type).name, _kind(kids[0].type).name}
        if names & _FLOATING:
            return "a conversion to or from a floating type"
        if ci.TypeKind.ATOMIC.name in names:
            return "a read of an _Atomic object"
        if _scalar_class(c.type) == "bool":
            return "a conversion to bool"
        return "a conversion to or from a type other than an integer or a pointer"
    if k == ci.CursorKind.CALL_EXPR:
        return "a function's result"
    if k == ci.CursorKind.DECL_REF_EXPR:
        r = c.referenced
        if r is not None and r.kind == ci.CursorKind.VAR_DECL and _register_variable(r):
            return f"register variable '{r.spelling}'"
        if _kind(c.type) == ci.TypeKind.ATOMIC:
            return "a read of an _Atomic object"
        return "a name of something other than a variable, a parameter, an enumerator, or a "\
            "function"
    if k == ci.CursorKind.BINARY_OPERATOR:
        return "arithmetic or a comparison on a value that is not a constant"
    if k == ci.CursorKind.UNARY_OPERATOR:
        op = ci.conf.lib.clang_getCursorUnaryOperatorKind(c)
        kids = _expression_kids(c)
        if op in (UNARY_ADDROF, UNARY_DEREF) and kids:
            return _place_problem(kids[0]) if op == UNARY_ADDROF else _value_problem(kids[0])
        return "arithmetic on a value that is not a constant"
    if k in (ci.CursorKind.ARRAY_SUBSCRIPT_EXPR, ci.CursorKind.MEMBER_REF_EXPR):
        if _kind(c.type) == ci.TypeKind.ATOMIC:
            return "a read of an _Atomic object"
        return _place_problem(c)
    if k == ci.CursorKind.CONDITIONAL_OPERATOR:
        return "a conditional on a value that is not a constant"
    if k == ci.CursorKind.COMPOUND_LITERAL_EXPR:
        return "a compound literal"
    return "an expression"


def _place_problem(c):
    c = _strip_parens(c)
    if c is None or _place(c):
        return "an expression"
    k = c.kind
    if k == ci.CursorKind.ARRAY_SUBSCRIPT_EXPR:
        kids = _expression_kids(c)
        if len(kids) == 2 and not _constant_expression(kids[1]):
            return "an element at an index that is not a constant"
        return _value_problem(kids[0]) if kids else "an expression"
    if k == ci.CursorKind.MEMBER_REF_EXPR:
        r = c.referenced
        if r is not None and r.kind == ci.CursorKind.FIELD_DECL and r.is_bitfield():
            return "a bit-field"
        kids = _expression_kids(c)
        if not kids:
            return "an expression"
        base = kids[0]
        if _kind(base.type) == ci.TypeKind.POINTER:
            return _value_problem(base) or "an expression"
        return _place_problem(base)
    if k == ci.CursorKind.UNARY_OPERATOR:
        kids = _expression_kids(c)
        return (_value_problem(kids[0]) or "an expression") if kids else "an expression"
    return _value_problem(c) or "an expression"


def _value_message(name, how, value):
    what = _value_problem(value)
    if what.startswith("register variable"):
        return (f"register variable '{name}' is {how} {what}, whose register holds nothing "
                "guaranteed outside the asm statement that takes it: copy it through an "
                "ordinary local")
    return (f"register variable '{name}' is {how} {what}, which may call a function or a "
            "library routine that clobbers the registers of other register variables: work "
            "it out into an ordinary local first")


class _RegisterVariables:
    """The register variables of a file, and the statements before asm
    statements that declare or assign them."""

    def __init__(self):
        self.declared = []
        self.assigned = []
        self.asms = []
        # The declarations and assignments that a block shows to lead to an
        # asm statement that takes their variables as operands.
        self.placed = set()

    @staticmethod
    def _key(c):
        e = c.extent.start
        return (e.file.name if e.file else None, e.offset, c.kind.value)

    def _statement(self, s):
        """The register variables a statement declares or assigns, or None
        for a statement that does anything else."""
        if s.kind == ci.CursorKind.DECL_STMT:
            decls = [x for x in s.get_children() if x.kind == ci.CursorKind.VAR_DECL]
            if decls and all(_register_variable(x) for x in decls):
                return decls
            return None
        if s.kind == ci.CursorKind.BINARY_OPERATOR:
            r = _register_assignment(s)
            return [r] if r is not None else None
        return None

    def block(self, c):
        stmts = list(c.get_children())
        i = 0
        while i < len(stmts):
            if self._statement(stmts[i]) is None:
                i += 1
                continue
            j = i
            group = []
            while j < len(stmts):
                vs = self._statement(stmts[j])
                if vs is None:
                    break
                group.append((stmts[j], vs))
                j += 1
            asm = stmts[j] if j < len(stmts) else None
            if asm is not None and asm.kind == ci.CursorKind.ASM_STMT:
                operands = set()
                for x in asm.walk_preorder():
                    if x.kind == ci.CursorKind.DECL_REF_EXPR and x.referenced is not None:
                        operands.add(self._key(x.referenced))
                for s, vs in group:
                    if all(self._key(v) in operands for v in vs):
                        if s.kind == ci.CursorKind.DECL_STMT:
                            for v in vs:
                                self.placed.add(self._key(v))
                        else:
                            self.placed.add(self._key(s))
            i = max(j, i + 1)

    def _operands(self, ctx, sem):
        """An asm statement without instructions takes no register variable
        that code relies on after it, and one with instructions leaves the
        registers of those it takes only as inputs alone, which only a
        reading of its instructions tells."""
        from .rules import semantics as rules

        lib = _asm_api()
        for asm in self.asms:
            if lib is None:
                names = sorted({r.spelling for r in (x.referenced for x in asm.walk_preorder()
                                                     if x.kind == ci.CursorKind.DECL_REF_EXPR)
                                if r is not None and r.kind == ci.CursorKind.VAR_DECL
                                and _register_variable(r)})
                if names:
                    _report_at(ctx, sem, asm, rules.REGISTER_INPUT,
                               f"this libclang, older than LLVM 21, cannot read the operands of "
                               f"an asm statement that takes register variables "
                               f"({', '.join(names)}): check by hand that its instructions "
                               "leave the registers of those it takes only as inputs alone, "
                               "and that, without instructions, no code relies on their "
                               "registers after it")
                continue
            outputs = []
            for _, e in _asm_operands(lib, asm, "Output"):
                r = _named_register_variable(e)
                if r is not None:
                    outputs.append(r)
            inputs = []
            for constraint, e in _asm_operands(lib, asm, "Input"):
                r = _named_register_variable(e)
                if r is not None and not _MATCHING_RE.fullmatch(constraint):
                    inputs.append(r)
            if not _asm_template(lib, asm).strip():
                names = list(dict.fromkeys(r.spelling for r in outputs + inputs))
                if names:
                    _report_at(ctx, sem, asm, rules.REGISTER_CARRY,
                               "an asm statement without instructions takes register variables "
                               f"({', '.join(names)}): GCC does not support relying on their "
                               "registers holding those values after it (\"Passing parameters "
                               "to or from Extended asm without using input or output "
                               "operands\"), so check by hand that no code does, and record "
                               "that with an exception in the configuration")
                continue
            written = {self._key(r) for r in outputs}
            only = list(dict.fromkeys(r.spelling for r in inputs if self._key(r) not in written))
            if only:
                what = (f"register variable '{only[0]}' only as an input" if len(only) == 1 else
                        f"register variables ({', '.join(only)}) only as inputs")
                _report_at(ctx, sem, asm, rules.REGISTER_INPUT,
                           f"an asm statement with instructions takes {what}, and the compiler "
                           "takes an input-only operand to hold the same value after it (\"Do "
                           "not modify the contents of input-only operands\"), so later code may "
                           "use the variable's register as it was: check by hand that the "
                           "instructions leave it as it was, as one that returns its result in "
                           "that register would not, else make the variable an output too, "
                           "with +, and record the check with an exception in the "
                           "configuration")

    def check(self, ctx, sem):
        from .rules import semantics as rules

        for v in self.declared:
            path, line, _ = _spelling(v)
            if path is not None and _abs(path) == ctx.path:
                sem.register_lines.add(line)
            if v.type.is_const_qualified() or v.type.is_volatile_qualified():
                _report_at(ctx, sem, v, rules.REGISTER_QUALIFIER,
                           f"register variable '{v.spelling}' is const or volatile: with const, "
                           "the compiler may put its value in the operand's place, in another "
                           "register", at_name=True)
            init = _expression_kids(v)
            if init and not _quiet_value(init[-1]):
                _report_at(ctx, sem, init[-1], rules.REGISTER_VALUE,
                           _value_message(v.spelling, "initialised with", init[-1]))
            if self._key(v) not in self.placed:
                _report_at(ctx, sem, v, rules.REGISTER_PLACE,
                           f"register variable '{v.spelling}' is not declared immediately "
                           "before the asm statement that takes it as an operand, with only "
                           "other register variables between them", at_name=True)
        self._operands(ctx, sem)
        for a in self.assigned:
            kids = list(a.get_children())
            var = _register_assignment(a)
            if len(kids) == 2 and not _quiet_value(kids[1]):
                _report_at(ctx, sem, kids[1], rules.REGISTER_VALUE,
                           _value_message(var.spelling, "assigned", kids[1]))
            if self._key(a) not in self.placed:
                _report_at(ctx, sem, a, rules.REGISTER_PLACE,
                           f"register variable '{var.spelling}' is not assigned immediately "
                           "before the asm statement that takes it as an operand, with only "
                           "other register variables between them")


def _keyword(kind):
    return {ci.CursorKind.IF_STMT: "if", ci.CursorKind.WHILE_STMT: "while",
            ci.CursorKind.DO_STMT: "do"}.get(kind, "if")


def _spelling(c):
    """Where a cursor's code is spelled: (path, line, column), the column
    1-based as libclang gives it."""
    lib = ci.conf.lib
    f = ctypes.c_void_p()
    line = ctypes.c_uint()
    col = ctypes.c_uint()
    off = ctypes.c_uint()
    lib.clang_getSpellingLocation(c.extent.start, ctypes.byref(f), ctypes.byref(line),
                                  ctypes.byref(col), ctypes.byref(off))
    path = None
    if f.value:
        path = ci._CXString.from_result(lib.clang_getFileName(f))
    return path, line.value, col.value


def _in_macro_body(c):
    """Whether a cursor's code is spelled in a macro's body, rather than
    where the macro is used."""
    _, line, col = _spelling(c)
    exp = c.extent.start
    return line != exp.line or col != exp.column


def _truth(ctx, sem, c, where, owner):
    from .rules import semantics as rules

    inner = _strip(c)
    if inner is None:
        return
    if inner.kind == ci.CursorKind.INTEGER_LITERAL and (
        where.startswith("a condition of") or where.startswith("the condition of 'for'")
    ):
        # do { } while (0), and loops that run forever, have rules of their
        # own.
        return
    if is_truth(ctx, c):
        return
    if inner.kind == ci.CursorKind.UNARY_OPERATOR and (
        ci.conf.lib.clang_getCursorUnaryOperatorKind(inner) == UNARY_LNOT
    ):
        # '!' of something else: its operand is the one reported.
        return
    message = (f"only truth values are used as truth values, as {where} is: {_what(c)}")
    if _in_macro_body(owner):
        # The condition is a macro's own: it is reported in the macro's
        # body, where this file defines the macro. A macro that another
        # file defines, such as a library's g_assert_no_error(), is that
        # file's to answer for, even where the condition is an argument
        # spelled here.
        owner_path, _, _ = _spelling(owner)
        if owner_path is None or _abs(owner_path) != ctx.path:
            return
        path, line, col = _spelling(inner)
        if path is not None and _abs(path) == ctx.path and line > 0:
            sem.add(rules.TRUTH, line, col - 1, message)
        return
    _report_at(ctx, sem, inner, rules.TRUTH, message)


def _for_condition(ctx, sem, c):
    """The condition of a for statement: the expression between its
    semicolons, which libclang does not label."""
    tokens = list(c.get_tokens())
    depth = 0
    semis = []
    for t in tokens:
        if t.spelling == "(":
            depth += 1
        elif t.spelling == ")":
            depth -= 1
            if depth == 0:
                break
        elif t.spelling == ";" and depth == 1:
            semis.append(t.extent.start.offset)
    if len(semis) < 2:
        return
    lo, hi = semis[0], semis[1]
    for kid in c.get_children():
        start = kid.extent.start.offset
        if lo < start < hi and kid.kind.is_expression():
            _truth(ctx, sem, kid, "the condition of 'for'", c)
            return


def _sizeof(ctx, sem, c):
    from .rules import semantics as rules

    try:
        first = next(iter(c.get_tokens()), None)
    except Exception:  # noqa: BLE001
        return
    if first is None or first.spelling != "sizeof":
        return
    kids = [x for x in c.get_children() if x.kind.is_expression()]
    if not kids:
        return
    if _in_macro_body(c):
        # A generic macro, which cannot name the type.
        return
    operand = kids[0]
    t = operand.type.get_canonical()
    if t.kind in (ci.TypeKind.CONSTANTARRAY, ci.TypeKind.INCOMPLETEARRAY,
                  ci.TypeKind.VARIABLEARRAY, ci.TypeKind.DEPENDENTSIZEDARRAY):
        return
    spelling = operand.type.spelling
    if "(unnamed" in spelling or "(anonymous" in spelling:
        return
    inner = _strip(operand)
    if inner is not None and inner.kind == ci.CursorKind.STRING_LITERAL:
        return
    _report_at(ctx, sem, c, rules.SIZEOF, f"take sizeof of the type, as in "
               f"'sizeof({_plain_type(operand.type.spelling)})', not of a variable")


def _plain_type(spelling):
    for q in ("const ", "volatile ", "restrict "):
        spelling = spelling.replace(q, "")
    return spelling.replace(" const", "").replace(" volatile", "")


INTEGER_KINDS = None


def _integer_kinds():
    global INTEGER_KINDS
    if INTEGER_KINDS is None:
        T = ci.TypeKind
        INTEGER_KINDS = {T.CHAR_U, T.UCHAR, T.CHAR16, T.CHAR32, T.USHORT, T.UINT, T.ULONG,
                         T.ULONGLONG, T.UINT128, T.CHAR_S, T.SCHAR, T.WCHAR, T.SHORT, T.INT,
                         T.LONG, T.LONGLONG, T.INT128}
    return INTEGER_KINDS


def _cast(ctx, sem, c):
    from .rules import semantics as rules

    kids = [x for x in c.get_children() if x.kind.is_expression()]
    if not kids:
        return
    src = kids[-1].type
    dst = c.type
    src_kind = src.get_canonical().kind
    dst_kind = dst.get_canonical().kind
    dst_name = dst.spelling
    if src_kind == ci.TypeKind.POINTER and dst_kind in _integer_kinds():
        if dst_name not in ("uintptr_t", "intptr_t", "ptrdiff_t"):
            _report_at(ctx, sem, c, rules.ADDRESS, f"an address kept in an integer is a "
                       f"uintptr_t, not {dst_name}, unless the hardware gives it its width")
    elif dst_kind == ci.TypeKind.POINTER and src_kind in _integer_kinds():
        inner = _strip(kids[-1])
        if inner is not None and inner.kind == ci.CursorKind.INTEGER_LITERAL:
            return
        name = src.spelling
        if name in ("uint64_t", "uint32_t", "uint16_t", "int64_t", "int32_t"):
            _report_at(ctx, sem, c, rules.ADDRESS, f"an address kept in an integer is a "
                       f"uintptr_t, not {name}, unless the hardware gives it its width")


def _variably_modified(t):
    """Whether a type is a variable-length array, or reaches one through
    pointers and arrays, as a parameter declared as one decays to a pointer
    to one."""
    for _ in range(16):
        kind = t.kind
        if kind == ci.TypeKind.VARIABLEARRAY:
            return True
        if kind == ci.TypeKind.POINTER:
            t = t.get_pointee()
        elif kind in (ci.TypeKind.CONSTANTARRAY, ci.TypeKind.INCOMPLETEARRAY):
            t = t.element_type
        elif kind in (ci.TypeKind.ELABORATED, ci.TypeKind.TYPEDEF):
            t = t.get_canonical()
        elif kind == getattr(ci.TypeKind, "DECAYED", None):
            t = t.get_canonical()
        else:
            return False
    return False


def _return_constants(ctx, returns):
    """The values of a function's returns, where each is an integer
    literal, negated or not, or None."""
    values = []
    for r in returns:
        toks = [x.spelling for x in r.get_tokens()]
        sign = 1
        if toks[:1] == ["-"]:
            sign = -1
            toks = toks[1:]
        if len(toks) != 1:
            return None
        try:
            values.append(sign * int(toks[0].rstrip("uUlL"), 0))
        except ValueError:
            return None
    return values


def _bool_returns(ctx, sem, f):
    """A function that returns only truth values as an integer."""
    from .rules import semantics as rules

    rt = f.result_type.get_canonical().kind
    if rt not in _integer_kinds():
        return
    returns = []
    for c in f.walk_preorder():
        if c.kind == ci.CursorKind.RETURN_STMT:
            kids = [x for x in c.get_children() if x.kind.is_expression()]
            if kids:
                returns.append(kids[0])
    if not returns:
        return
    if all(is_truth(ctx, r) for r in returns):
        _report_at(ctx, sem, f, rules.BOOL, f"{f.spelling} returns only truth values, so it "
                   "returns bool", at_name=True)
        return
    # A count that happens to be 0 or 1 is no truth value: only an int
    # function stands in for one.
    if f.result_type.spelling != "int":
        return
    values = _return_constants(ctx, returns)
    if values is None or len(set(values)) != 2:
        return
    if set(values) == {0, 1}:
        _report_at(ctx, sem, f, rules.BOOL, f"{f.spelling} returns only 0 and 1, a truth "
                   "value, so it returns bool", at_name=True)
    else:
        shown = " and ".join(str(v) for v in sorted(set(values), reverse=True))
        _report_at(ctx, sem, f, rules.SUCCESS, f"{f.spelling} returns only {shown}: a function "
                   "that only succeeds or fails returns bool, true for success", at_name=True)


# Include what you use.

if ci is not None:
    _TAG_KINDS = (ci.CursorKind.STRUCT_DECL, ci.CursorKind.UNION_DECL, ci.CursorKind.ENUM_DECL)
    _REFERENCE_KINDS = (ci.CursorKind.DECL_REF_EXPR, ci.CursorKind.TYPE_REF,
                        ci.CursorKind.MACRO_INSTANTIATION, ci.CursorKind.MEMBER_REF_EXPR,
                        ci.CursorKind.MEMBER_REF)
    _WHAT_YOU_USE_KINDS = _REFERENCE_KINDS[:3]

_INCLUDE_DIRECTIVES = ("include", "include_next", "import", "embed")


class _Survey:
    """What a file's headers declare and include, and what the file's own
    code refers to, gathered in one walk over the translation unit."""

    def __init__(self, ctx):
        self.path = ctx.path
        # For each header, the names it declares or defines, and its tags, and
        # those of the file itself.
        self.names = {}
        self.tags = {}
        self.own_names = set()
        self.own_tags = set()
        # For each file, the files its #include directives name, those the
        # compiler skipped as already included among them.
        self.graph = {}
        # The headers the file's own #include lines name, by line.
        self.included_at = {}
        # The references that the file's code makes, where it expands.
        self.references = []
        # The file's own macros, as other files expand them.
        self._own_macros = {m.name for m in ctx.pp.macros}
        self._expansions = []

    def _file(self, c):
        f = c.location.file
        return None if f is None else _abs(f.name)

    def declared(self, c, tag=False):
        where = self._file(c)
        name = c.spelling
        if where is None or not name.isidentifier():
            return
        if where == self.path:
            (self.own_tags if tag else self.own_names).add(name)
            return
        (self.tags if tag else self.names).setdefault(where, set()).add(name)

    def included(self, c):
        source = self._file(c)
        try:
            header = c.get_included_file()
        except Exception:  # noqa: BLE001 - a header the compiler did not find
            return
        if source is None or header is None:
            return
        header = _abs(header.name)
        self.graph.setdefault(source, set()).add(header)
        if source == self.path:
            self.included_at[c.location.line] = header

    def referenced(self, c):
        where = self._file(c)
        if where == self.path:
            self.references.append(c)
        elif c.kind == ci.CursorKind.MACRO_INSTANTIATION and c.spelling in self._own_macros:
            self._expansions.append((where, c))

    def macro_users(self):
        """The files that expand the file's own macros, as the lists that X
        macros make do."""
        out = set()
        for where, c in self._expansions:
            target = c.referenced
            if target is not None and target.location.file is not None and _abs(
                target.location.file.name
            ) == self.path:
                out.add(where)
        return out


def _reaches(graph, start, target):
    seen = set()
    stack = [start]
    while stack:
        f = stack.pop()
        if f == target:
            return True
        if f in seen:
            continue
        seen.add(f)
        stack.extend(graph.get(f, ()))
    return False


def _reach(graph, start, stop=None):
    """A file and the files it includes, at any depth, short of those that
    stop picks out."""
    seen = {start}
    stack = [start]
    while stack:
        for f in graph.get(stack.pop(), ()):
            if f not in seen and (stop is None or not stop(f)):
                seen.add(f)
                stack.append(f)
    return seen


def _umbrella(ctx, path, graph):
    """Whether a header is meant as an umbrella over others: one the project
    names so, or one that only includes others."""
    cfg = ctx.config
    # Each name is a path from a directory on the include path.
    dirs = [d for _, d in ctx.project.include_dirs(ctx)]
    if cfg.is_library:
        dirs.append(os.path.join(cfg.root, cfg.include_dir))
    for name in cfg.umbrella_headers:
        if any(os.path.normpath(os.path.join(d, name)) == os.path.normpath(path) for d in dirs):
            return True
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            text = f.read()
    except OSError:
        return False
    import re

    body = re.sub(r"/\*.*?\*/|//[^\n]*", "", text, flags=re.S)
    guard = None
    for line in body.splitlines():
        s = line.strip()
        if not s:
            continue
        if s.startswith("#"):
            parts = s[1:].strip().split()
            word = parts[0] if parts else ""
            if word == "ifndef" and guard is None and len(parts) > 1:
                guard = parts[1]
                continue
            # Only the include guard's #define: a header that defines macros
            # of its own does more than include others.
            if word == "define" and len(parts) > 1 and parts[1] == guard:
                continue
            if word in ("include", "ifndef", "endif", "if", "ifdef", "else", "elif", "pragma",
                        "error"):
                continue
        if s in ('extern "C" {', "}"):
            continue
        return False
    return bool(graph.get(path))


def _includes(ctx, sem, survey):
    from .rules import semantics as rules
    from .stdsymbols import headers_of, preferred_header

    path = ctx.path
    graph = {f: set(headers) for f, headers in survey.graph.items()}
    # The headers the file's own directives name, in every branch.
    direct = set()
    for inc in ctx.pp.includes:
        resolved = ctx.project.resolve_include(ctx, inc)
        if resolved is not None:
            direct.add(os.path.normpath(resolved))
    graph.setdefault(path, set()).update(direct)
    # A header provides its own names, as a standard library's <stdint.h> does.
    direct_names = {inc.path for inc in ctx.pp.includes if inc.path is not None}
    direct_names |= ctx.include_names()
    system_dirs = [d for opt, d in ctx.project.include_dirs(ctx) if opt == "-isystem"]
    forward = _forward_declared(ctx)
    reported = set()
    for c in survey.references:
        if c.kind not in _WHAT_YOU_USE_KINDS:
            continue
        spelled, line, col = _spelling(c)
        if spelled is None or _abs(spelled) != path:
            continue
        target = c.referenced
        if target is None or target.location.file is None:
            continue
        decl = _abs(target.location.file.name)
        if decl == path or decl in direct:
            continue
        # A struct's first declaration may be another header's forward
        # declaration: the header that defines it serves as well.
        definition = target.get_definition()
        if definition is not None and definition.location.file is not None:
            defined = _abs(definition.location.file.name)
            if defined == path or defined in direct:
                continue
            if c.kind == ci.CursorKind.TYPE_REF:
                decl = defined
        name = target.spelling
        if c.kind == ci.CursorKind.TYPE_REF and name.split()[-1] in forward:
            continue
        if any(_umbrella(ctx, d, graph) and _reaches(graph, d, decl) for d in direct):
            continue
        standard = headers_of(name.split()[-1] if c.kind == ci.CursorKind.TYPE_REF else name)
        system = any(decl.startswith(d + os.sep) for d in system_dirs) or not decl.startswith(
            ctx.config.root + os.sep
        )
        if standard is not None and system:
            if standard & direct_names:
                continue
            wanted = preferred_header(name.split()[-1] if c.kind == ci.CursorKind.TYPE_REF
                                      else name)
            key = (name, wanted)
            if key in reported:
                continue
            reported.add(key)
            sem.add(rules.IWYU, line, col - 1, f"'{name}' comes from <{wanted}>, which this file "
                    "does not include itself")
            continue
        if system:
            # A system header's own names: the standard table does not know
            # them, so the header the compiler found them in cannot say.
            continue
        if any(_umbrella(ctx, d, graph) and _reaches(graph, d, decl) for d in direct):
            continue
        rel = os.path.relpath(decl, ctx.config.root)
        key = (name, rel)
        if key in reported:
            continue
        reported.add(key)
        sem.add(rules.IWYU, line, col - 1, f"'{name}' is declared in {rel}, which this file "
                "includes only through another header")
    # A standard name that nothing declares has no reference to follow:
    # clang reports it instead, and the standard table knows its header.
    for line, col, name in sem.undeclared:
        standard = headers_of(name)
        if standard is None or standard & direct_names:
            continue
        wanted = preferred_header(name)
        key = (name, wanted)
        if key in reported:
            continue
        reported.add(key)
        sem.add(rules.IWYU, line, col - 1, f"'{name}' comes from <{wanted}>, which this file "
                "does not include itself")
    _macro_bodies(ctx, sem, survey, graph, direct, direct_names, system_dirs, forward, reported)


def _macro_bodies(ctx, sem, survey, graph, direct, direct_names, system_dirs, forward, reported):
    """What the file's own macros name in their bodies that headers declare:
    the preprocessing record shows no expansion inside another's, and none at
    all of a macro that nothing expands."""
    from .keywords import keyword_wherever_compiled
    from .rules import semantics as rules
    from .stdsymbols import headers_of, preferred_header

    root = ctx.config.root + os.sep

    def system(f):
        return any(f.startswith(d + os.sep) for d in system_dirs) or not f.startswith(root)

    by_name = {}
    by_tag = {}
    for f, names in survey.names.items():
        for n in names:
            by_name.setdefault(n, set()).add(f)
    for f, tags in survey.tags.items():
        for n in tags:
            by_tag.setdefault(n, set()).add(f)
    umbrellas = [d for d in direct if _umbrella(ctx, d, graph)]
    for m in ctx.pp.macros:
        params = set(m.param_names()) | {"__VA_ARGS__", "__VA_OPT__", "defined"}
        body = m.body
        for i, t in enumerate(body):
            if t.kind != "ident" or t.text in params:
                continue
            prev = body[i - 1].text if i > 0 else None
            after = body[i + 1].text if i + 1 < len(body) else None
            # Members, and names that stringizing or pasting makes something
            # else of.
            if prev in ("#", "##", ".", "->") or after == "##":
                continue
            tag = prev in ("struct", "union", "enum")
            name = t.text
            if name in (survey.own_tags if tag else survey.own_names) or (tag and name in forward):
                continue
            files = (by_tag if tag else by_name).get(name) or set()
            if files & direct:
                continue
            if any(_reaches(graph, u, f) for u in umbrellas for f in files):
                continue
            # A standard name: one that only system headers declare, or that
            # nothing here declares at all, which the standard table knows.
            if all(system(f) for f in files):
                standard = None if tag else headers_of(name)
                if standard is None or standard & direct_names:
                    continue
                if keyword_wherever_compiled(ctx, t):
                    continue
                wanted = preferred_header(name)
                key = (name, wanted)
                if key not in reported:
                    reported.add(key)
                    sem.add(rules.IWYU, t.line, t.col, f"'{name}' comes from <{wanted}>, which this "
                            "file does not include itself")
                continue
            rel = os.path.relpath(sorted(f for f in files if not system(f))[0], ctx.config.root)
            key = (name, rel)
            if key not in reported:
                reported.add(key)
                sem.add(rules.IWYU, t.line, t.col, f"'{name}' is declared in {rel}, which this file "
                        "includes only through another header")


def _unused_includes(ctx, sem, survey):
    """The headers a file includes that declare or define nothing it uses."""
    from .rules import semantics as rules
    from .stdsymbols import STANDARD_HEADERS

    path = ctx.path
    graph = survey.graph
    if _umbrella(ctx, path, graph):
        # Its includes are what it is for.
        return
    system_dirs = sorted((d for opt, d in ctx.project.include_dirs(ctx) if opt == "-isystem"),
                         key=len, reverse=True)
    root = ctx.config.root + os.sep

    def system(f):
        return any(f.startswith(d + os.sep) for d in system_dirs) or not f.startswith(root)

    def standard(f):
        for d in system_dirs:
            if f.startswith(d + os.sep):
                return os.path.relpath(f, d) in STANDARD_HEADERS
        return False

    uses = None
    words = _words(ctx)
    own = None if ctx.is_header else os.path.splitext(os.path.basename(path))[0]
    macro_users = None
    for inc in ctx.pp.includes:
        if inc.directive.name != "include" or inc.path is None:
            continue
        header = survey.included_at.get(inc.line, survey.included_at.get(inc.tok.line))
        if header is None or not header.endswith(".h"):
            # Not a header the compiler read here, or a file of code or data
            # that the include pastes in.
            continue
        if own is not None and os.path.splitext(os.path.basename(header))[0] == own:
            continue
        if uses is None:
            uses = _uses(survey)
        if inc.path in STANDARD_HEADERS and system(header):
            if _standard_used(inc.path, _reach(graph, header), survey, uses, words):
                continue
        else:
            if system(header) or _umbrella(ctx, header, graph):
                provides = _reach(graph, header, standard)
            else:
                provides = {header}
            if _used(provides, survey, uses, words):
                continue
        if macro_users is None:
            macro_users = survey.macro_users()
        if header in macro_users or _inside_braces(ctx, sem, inc.line):
            continue
        sem.add(rules.UNUSED, inc.tok.line, inc.tok.col, f"{inc.tok.text} declares or defines "
                "nothing this file uses")


def _uses(survey):
    """The files that declare or define what the file's own code refers to,
    with the names it refers to them by. What another header's macro refers
    to counts only where that header does not include it itself."""
    path = survey.path
    real = {}
    out = []
    for c in survey.references:
        target = c.referenced
        if target is None or target.location.file is None:
            continue
        decl = _abs(target.location.file.name)
        if decl == path:
            continue
        files = {decl}
        definition = target.get_definition()
        if definition is not None and definition.location.file is not None:
            files.add(_abs(definition.location.file.name))
        spelled = _spelling(c)[0]
        spelled = _abs(spelled) if spelled is not None else path
        if spelled != path:
            if spelled not in real:
                real[spelled] = os.path.isfile(spelled)
            if not real[spelled]:
                # Code that pasting tokens made, which no file spells.
                spelled = path
        name = target.spelling.split()[-1] if target.spelling else ""
        for f in files:
            if f != path and (spelled == path or not _reaches(survey.graph, spelled, f)):
                out.append((f, name))
    return out


def _words(ctx):
    """The names a file's tokens give, but for its #include lines and the
    members that follow '.' and '->': the tags that follow struct, union, and
    enum, and the rest."""
    names = set()
    tags = set()
    tokens = ctx.lexed.tokens
    directives = ctx.lexed.directives
    for i, t in enumerate(tokens):
        if t.kind != "ident":
            continue
        if t.directive >= 0:
            d = directives[t.directive]
            if t is d.name_tok or d.name in _INCLUDE_DIRECTIVES:
                continue
        prev = tokens[i - 1] if i > 0 and tokens[i - 1].directive == t.directive else None
        if prev is not None and prev.text in (".", "->"):
            continue
        if prev is not None and prev.text in ("struct", "union", "enum"):
            tags.add(t.text)
        else:
            names.add(t.text)
    return names, tags


def _used(provides, survey, uses, words):
    names, tags = words
    if any(f in provides for f, _ in uses):
        return True
    return any(names & survey.names.get(f, set()) or tags & survey.tags.get(f, set())
               for f in provides)


def _standard_used(header, reach, survey, uses, words):
    """Whether a standard header gives the file something: a name the
    standard puts in it, or one of its own that the standard does not
    know."""
    from .stdsymbols import headers_of

    names, tags = words
    if any(header in (headers_of(n) or ()) for n in names):
        return True
    for f in reach:
        if tags & survey.tags.get(f, set()):
            return True
        if any(headers_of(n) is None for n in names & survey.names.get(f, set())):
            return True
    return any(f in reach and headers_of(n) is None for f, n in uses)


def _inside_braces(ctx, sem, line):
    """Whether a line is inside braces, as an include that pastes in an
    initialiser's values is."""
    skipped = sem.skipped or []
    depth = 0
    for t in ctx.lexed.code:
        if t.line >= line:
            break
        if any(s <= t.line <= e for s, e in skipped):
            continue
        if t.text == "{":
            depth += 1
        elif t.text == "}":
            depth -= 1
    return depth > 0


def _forward_declared(ctx):
    """The struct and union tags a file declares itself, as 'struct x;'."""
    out = set()
    for t in range(len(ctx.lexed.code) - 2):
        a, b, c = ctx.lexed.code[t], ctx.lexed.code[t + 1], ctx.lexed.code[t + 2]
        if a.text in ("struct", "union") and b.kind == "ident" and c.text == ";":
            out.add(b.text)
    return out
