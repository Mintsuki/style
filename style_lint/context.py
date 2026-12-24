"""Everything the rules know of a file and of its project."""

import bisect
import os
import re

from . import cst, ppeval
from .config import revision_rank, standard_year
from .cparse import Parser, Symbols, parse_fragment
from .findings import Finding
from .keywords import mark_names
from .lexer import IDENT, lex
from .pp import PPModel, classify_tokens_as_specifiers, join_tokens
from .source import ASM, C_HEADER, C_SOURCE, DOC, Source
from .standards import C_VERSIONS, CXX_VERSIONS

# The condition of the #error by which a header stops C builds under a
# standard older than its minimum, C99 or later.
MINIMUM_CHECK_RE = re.compile(
    r"!defined\(__cplusplus\) && \(!defined\(__STDC_VERSION__\) \|\| "
    r"__STDC_VERSION__ < (\d+)L\)"
)
# The condition of the #error by which a public header asks for a C++
# standard later than C++98.
CXX_CHECK_RE = re.compile(r"defined\(__cplusplus\) && __cplusplus < (\d+)L")

CONTAINERS = (cst.TranslationUnit, cst.Linkage, cst.Block, cst.StructSpec, cst.InitList)


def _years_from(floor):
    """Every C standard from floor on."""
    return [y for y in C_VERSIONS if revision_rank(y) >= revision_rank(floor)]


class Region:
    """An inactive branch, parsed in the context of the code around it."""

    def __init__(self, branch, context, items, errors, tokens):
        self.branch = branch
        self.context = context
        self.items = items
        self.errors = errors
        self.tokens = tokens


class FileContext:
    def __init__(self, project, path, text=None):
        self.project = project
        self.config = project.config
        self.path = os.path.abspath(path)
        self.rel = self.config.rel(path)
        if text is None:
            self.source = Source.from_file(self.path, display=self.rel)
        else:
            self.source = Source(self.path, text, display=self.rel)
        if self.config.is_assembly(self.rel):
            self.source.kind = ASM
        self.kind = self.source.kind
        self.findings = []
        self.semantic = None
        self.active_choice = None
        self.tu = None
        self.tokens = []
        self.regions = []
        self.parse_errors = []
        # The tokens that spell a keyword but that a library takes for names.
        self.keyword_names = []
        self._names_marked = False
        self._macro_bodies = {}
        self._symbol_spans = None
        self._include_names = None
        self._standard_names = None
        self.item_levels = {}
        if self.kind in (C_SOURCE, C_HEADER, ASM):
            self.lexed = lex(self.source)
            self.pp = PPModel(self.lexed)
        else:
            self.lexed = None
            self.pp = None
        self._set_role()
        if self.is_header:
            from .rules.preprocessor import _include_guard_group

            guard = _include_guard_group(self)
            if guard is not None:
                self.pp.mark_guard(guard)

    # Roles and standards.

    def _set_role(self):
        cfg = self.config
        rel = self.rel
        self.is_header = self.kind == C_HEADER
        self.is_source = self.kind == C_SOURCE
        self.is_c = self.kind in (C_SOURCE, C_HEADER)
        self.is_asm = self.kind == ASM
        self.is_doc = self.kind == DOC
        self.public_header = cfg.is_public_header(rel)
        self.library_internal_header = (
            cfg.is_source_library and self.is_header and not self.public_header
        )
        self.library_source = cfg.is_source_library and self.is_source
        # Every library's public headers, and all of a source library's
        # headers, are compiled in other projects.
        self.foreign_compiled = self.public_header or (cfg.is_source_library and self.is_header)
        self.any_compiler = cfg.any_compiler and (
            self.public_header or (cfg.is_source_library and self.is_c)
        )
        self.c99_check, self.c_floor = (
            self._find_c99_check() if self.is_header else (None, None)
        )
        # The block of #errors that stops builds as a standard too old for a
        # public header or a file of a source library, which every build
        # reaches, so what comes before it builds as C89 and C++98.
        self.standard_check = (
            self._find_standard_check()
            if self.public_header or (cfg.is_source_library and self.is_c) else None
        )
        years = list(cfg.years)
        if cfg.is_source_library and self.is_c:
            # Each project that uses it builds it under its own standard.
            years = _years_from(max(years[0], 99, key=revision_rank))
        elif self.public_header:
            years = _years_from(self.c_floor if self.c99_check else 89)
        # A minimum that the configuration gives, for a file that stops the
        # older standards with an #error which the linter cannot read.
        self.configured_minimum = cfg.minimum_for(rel) if self.is_c else None
        if self.configured_minimum is not None:
            floor = standard_year(self.configured_minimum)
            years = [y for y in years if revision_rank(y) >= revision_rank(floor)] or [floor]
        self.years = years
        self.min_year = years[0]
        cxx_minimum = cfg.cxx_minimum_for(rel) if self.public_header else None
        self.configured_cxx = cxx_minimum is not None
        if not self.public_header:
            self.cxx_floor = 98
        elif cxx_minimum is None:
            self.cxx_floor = self._find_cxx_floor()
        else:
            # None where the header is no C++ at all.
            self.cxx_floor = cxx_minimum or None
        self.gnu = cfg.all_gnu and not self.any_compiler and not self.public_header
        self.strict = not self.gnu
        # Whether C++ builds the file, as it does a public header.
        self.cplusplus = self.public_header and self.cxx_floor is not None

    def _find_c99_check(self):
        """The group of the #error that stops C builds below the header's
        minimum, and the standard that it names."""
        if self.pp is None:
            return None, None
        for g in self.pp.groups:
            if g.opener.name != "if":
                continue
            m = MINIMUM_CHECK_RE.fullmatch(join_tokens(g.opener.tokens))
            if m is None:
                continue
            wanted = int(m.group(1))
            later = [y for y, value in C_VERSIONS.items() if value is not None and value >= wanted]
            return g, (later[0] if later else 23)
        return None, None

    def _find_standard_check(self):
        """The first conditional block with a branch that tests __STDC_VERSION__
        or __cplusplus and holds an #error, or None."""
        if self.pp is None:
            return None
        for g in self.pp.groups:
            for br in g.branches:
                tests = any(t.text in ("__STDC_VERSION__", "__cplusplus")
                            for t in br.directive.tokens)
                errors = any(getattr(x, "name", None) == "error" and hasattr(x, "hash")
                             for x in br.children)
                if tests and errors:
                    return g
        return None

    def _find_cxx_floor(self):
        """The oldest C++ standard a public header supports: C++98, or the
        one that an #error under '#if defined(__cplusplus) && __cplusplus <
        ...' asks for."""
        if self.pp is None:
            return 98
        for g in self.pp.groups:
            m = CXX_CHECK_RE.fullmatch(join_tokens(g.opener.tokens))
            if g.opener.name != "if" or m is None:
                continue
            if not any(d.name == "error" and self.pp.enclosing_branch(d) is g.branches[0]
                       for d in self.lexed.directives):
                continue
            wanted = int(m.group(1))
            later = [year for year, value in CXX_VERSIONS.items() if value >= wanted]
            return later[0] if later else list(CXX_VERSIONS)[-1]
        return 98

    @property
    def is_c23(self):
        return self.min_year == 23

    def include_names(self):
        """The names by which code includes this file, from the directories
        that its flags search and, for a public header, the library's: a
        header provides its own names, as a standard library's <stdint.h>
        does."""
        if self._include_names is None:
            names = set()
            if self.public_header:
                names.add(self.config.public_include_path(self.rel))
            for _, d in self.project.include_dirs(self):
                if self.path.startswith(d + os.sep):
                    names.add(os.path.relpath(self.path, d).replace(os.sep, "/"))
            self._include_names = names
        return self._include_names

    @property
    def standard_header(self):
        """Whether this file is itself one of the standard's headers, as a C
        library's <stdint.h> is."""
        from .stdsymbols import STANDARD_HEADERS

        return bool(self.include_names() & STANDARD_HEADERS)

    def standard_names(self):
        """The names that the standard gives the standard headers this file
        is, which it spells as the standard does: none for any other file."""
        if self._standard_names is None:
            from .stdsymbols import STANDARD_HEADERS, names_of

            out = set()
            for header in self.include_names() & STANDARD_HEADERS:
                out |= names_of(header)
            self._standard_names = frozenset(out)
        return self._standard_names

    def reserved_prefix(self, macro):
        """The library's name in the form reserved to the implementation,
        which a standard header gives its own names: two underscores, then
        the name in capitals for a macro, or in lowercase."""
        prefix = self.config.prefix
        return "__" + (prefix.upper() if macro else prefix.lower()) + "_"

    # Symbols and parsing.

    def build_symbols(self):
        sym = self.project.base_symbols().copy()
        if self.semantic is not None:
            sym.typedefs |= self.semantic.typedefs
            sym.values |= self.semantic.values
            used = {t.text for t in self.lexed.code if t.kind == IDENT}
            for name, (function_like, kind) in self.semantic.macros.items():
                if function_like:
                    sym.function_macros.add(name)
                else:
                    sym.object_macros.add(name)
                # As in macro_kinds(), a macro defined to nothing stands for an
                # attribute only where code uses it.
                if kind is not None and (kind != "empty" or name in used):
                    sym.spec_macros[name] = kind
        if self.pp is not None:
            for name, defs in self.pp.macros_by_name.items():
                for m in defs:
                    if m.function_like:
                        sym.function_macros.add(name)
                    else:
                        sym.object_macros.add(name)
            spec = self.macro_kinds(sym)
            sym.spec_macros.update(spec)
        self.symbols = sym
        return sym

    def macro_kinds(self, sym):
        """What each of the file's macros stands for in a declaration, where
        it stands for specifiers or attributes."""
        out = {}
        used = {t.text for t in self.lexed.code if t.kind == IDENT}
        for name, defs in self.pp.macros_by_name.items():
            # A definition that only passes its argument through, as in
            # `#define PTR(T) T` beside `#define PTR(T) uint64_t`, stands for
            # whatever its argument does, so it leaves the kind to the others.
            given = [m for m in defs if not _passes_argument_through(m)]
            if not given:
                continue
            kinds = {
                classify_tokens_as_specifiers(m.body, sym.is_type_name, sym.spec_macros)
                for m in given
            }
            if None in kinds:
                continue
            kinds.discard("empty")
            if not kinds:
                # A macro defined to nothing stands for an attribute only
                # where code uses it: a guard or a flag macro does not.
                if name in used:
                    out[name] = "empty"
                continue
            if "type" in kinds:
                out[name] = "type"
            elif kinds == {"attribute"}:
                out[name] = "attribute"
            else:
                out[name] = "specifier"
        return out

    def choose_active(self):
        if self.semantic is not None and self.semantic.skipped is not None:
            return self._choice_from_skipped(self.semantic.skipped)
        predefined = self.project.predefined(self)
        return ppeval.active_branches(self.pp, predefined)

    def _choice_from_skipped(self, skipped):
        """Which branch of each group is active, from the line ranges the
        compiler skipped."""
        starts = [s for s, _ in skipped]
        choice = {}

        def is_skipped(line):
            k = bisect.bisect_right(starts, line) - 1
            return k >= 0 and skipped[k][0] <= line <= skipped[k][1]

        for g in self.pp.groups:
            if is_skipped(g.opener.line) and g.opener.line not in starts:
                choice[g] = None
                continue
            chosen = None
            for br in g.branches:
                lines = br.body_lines
                if len(lines) == 0:
                    probe = br.directive.line
                    if not is_skipped(probe + 1 if probe + 1 <= br.end_line else probe):
                        chosen = br.index if chosen is None else chosen
                    continue
                if not is_skipped(lines[0]):
                    chosen = br.index
                    break
            choice[g] = chosen
        return choice

    def parse(self):
        if not self.is_c:
            return
        self.build_symbols()
        if not self._names_marked:
            self.keyword_names = mark_names(self)
            self._names_marked = True
        choice = self.choose_active()
        self.active_choice = choice
        tokens = self.pp.select(lambda g: choice.get(g))
        self.tokens = tokens
        self.active_ids = {t.index for t in tokens}
        parser = Parser(tokens, self.symbols)
        self.tu = parser.parse_translation_unit()
        self.tu.set_parents()
        self.parse_errors = list(parser.errors)
        self._parse_regions()

    def _parse_regions(self):
        covered = set()
        for g in self.pp.groups:
            for br in g.branches:
                if br in covered or not br.has_code:
                    continue
                if self._branch_active(br):
                    continue
                tokens = [t for t in self.lexed.code if self._in_region(t, br)]
                if not tokens or any(t.index in self.active_ids for t in tokens):
                    continue
                self._cover(br, covered)
                context = self._context_for(g)
                if context is None:
                    continue
                items, errors = self._parse_in(context, tokens)
                for item in items:
                    item.set_parents()
                    item.parent = context
                self.regions.append(Region(br, context, items, errors, tokens))

    def _branch_active(self, br):
        while br is not None:
            if self.active_choice.get(br.group) != br.index:
                return False
            br = br.group.parent
        return True

    def _in_region(self, tok, br):
        b = self.pp.branch_of_token(tok)
        while b is not None and b is not br:
            if b.index != 0:
                return False
            b = b.group.parent
        return b is br

    def _cover(self, br, covered):
        covered.add(br)
        for child in br.children:
            if isinstance(child, type(br.group)):
                self._cover(child.branches[0], covered)

    def _context_for(self, group):
        first = group.first_line
        last = group.last_line
        best = None
        roots = [self.tu] + [it for r in self.regions for it in r.items]
        for root in roots:
            node = self._innermost_container(root, first, last)
            if node is not None:
                best = node
        return best

    def _innermost_container(self, node, first, last):
        if node is None:
            return None
        if isinstance(node, cst.TranslationUnit):
            # Even one that is empty, as where every line of code is in
            # branches the target does not build.
            inside = True
        elif node.first is None:
            return None
        else:
            inside = node.first.line < first and node.last.end_line > last
        if not inside:
            return None
        for child in node.children():
            if child.first is None:
                continue
            if child.first.line < first and child.last.end_line > last:
                found = self._innermost_container(child, first, last)
                if found is not None:
                    return found
                if not isinstance(child, CONTAINERS):
                    # The branch sits inside something that is not a list
                    # of items, such as an expression.
                    return None
        return node if isinstance(node, CONTAINERS) else None

    def _parse_in(self, context, tokens):
        parser = Parser(tokens, self.symbols)
        items = []
        if isinstance(context, (cst.TranslationUnit, cst.Linkage)):
            while parser.pos < parser.end:
                items.append(parser.parse_external())
        elif isinstance(context, cst.Block):
            while parser.pos < parser.end:
                items.append(parser.parse_block_item())
        elif isinstance(context, cst.StructSpec):
            while parser.pos < parser.end:
                items.append(parser.parse_member())
        elif isinstance(context, cst.InitList):
            try:
                while parser.pos < parser.end:
                    items.append(parser.parse_initializer())
                    if parser.at_punct(","):
                        parser.next()
            except Exception:  # noqa: BLE001 - a branch that is not self-contained
                return [], [None]
        return items, parser.errors

    def roots(self):
        """The trees to check: the active one, then each inactive branch."""
        if self.tu is not None:
            yield self.tu
        for r in self.regions:
            yield from r.items

    def nodes(self, *types):
        for root in self.roots():
            for node in root.walk():
                if not types or isinstance(node, types):
                    yield node

    def macro_body(self, macro):
        body = self._macro_bodies.get(id(macro))
        if body is None:
            body = parse_fragment(macro.body, self.symbols if hasattr(self, "symbols") else None)
            self._macro_bodies[id(macro)] = body
        return body

    # Reporting.

    def report(self, rule, where, message, col=None):
        line, column = self._locate(where)
        if col is not None:
            column = col
        anchor = self.source.line(line)
        f = Finding(rule, self.path, line, column, message, anchor, self.symbol_at(line),
                    self.rel)
        self.findings.append(f)
        return f

    def _locate(self, where):
        if isinstance(where, tuple):
            return where
        if isinstance(where, int):
            return where, 0
        if isinstance(where, cst.Node):
            return where.first.line, where.first.col
        return where.line, where.col

    def symbol_at(self, line):
        if self._symbol_spans is None:
            spans = []
            if self.tu is not None:
                for node in self.nodes(cst.FunctionDef):
                    name = function_name(node.declarator)
                    if name is not None:
                        spans.append((node.first.line, node.last.end_line, name))
            if self.pp is not None:
                for m in self.pp.macros:
                    spans.append((m.directive.line, m.directive.end_line, m.name))
            spans.sort(key=lambda s: (s[0], -s[1]))
            self._symbol_spans = spans
        best = None
        for start, end, name in self._symbol_spans:
            if start > line:
                break
            if start <= line <= end:
                best = name
        return best


def function_name(declarator):
    d = declarator
    while d is not None:
        if d.name is not None:
            return d.name.text
        d = d.inner
    return None


class ProjectContext:
    def __init__(self, config, toolchain=None):
        self.config = config
        self.toolchain = toolchain
        self._base_symbols = None
        self._predefined = {}
        self.files = {}
        # What the run did not check, said once rather than as findings.
        self.notes = []

    def include_dirs(self, ctx):
        """The directories that angled includes search, from the flags."""
        key = ("dirs", ctx.rel)
        if key in self._predefined:
            return self._predefined[key]
        flags = self.config.flags_for(ctx.rel)
        dirs = []
        i = 0
        while i < len(flags):
            f = flags[i]
            for opt in ("-I", "-isystem", "-iquote", "-idirafter"):
                if f == opt and i + 1 < len(flags):
                    dirs.append((opt, flags[i + 1]))
                    i += 1
                    break
                if f.startswith(opt) and len(f) > len(opt) and opt == "-I":
                    dirs.append((opt, f[len(opt):]))
                    break
            i += 1
        out = []
        for opt, d in dirs:
            full = d if os.path.isabs(d) else os.path.join(self.config.root, d)
            out.append((opt, os.path.normpath(full)))
        self._predefined[("configured dirs", ctx.rel)] = len(out)
        if "-nostdinc" not in flags:
            for d in self.system_dirs():
                out.append(("-isystem", d))
        self._predefined[key] = out
        return out

    def configured_include_dirs(self, ctx):
        """The directories that the configuration's flags add to the include
        path, before the toolchain's own."""
        dirs = self.include_dirs(ctx)
        return dirs[:self._predefined[("configured dirs", ctx.rel)]]

    def find_include(self, ctx, inc):
        """The file an angled include names, and whether a directory of the
        configuration's flags finds it, rather than one of the toolchain's
        own, or None."""
        if inc.path is None:
            return None
        dirs = self.include_dirs(ctx)
        configured = self._predefined[("configured dirs", ctx.rel)]
        for i, (opt, d) in enumerate(dirs):
            if opt == "-iquote":
                continue
            candidate = os.path.join(d, inc.path)
            if os.path.exists(candidate):
                return os.path.normpath(candidate), i < configured
        return None

    def system_dirs(self):
        if "system" not in self._predefined:
            dirs = []
            if self.toolchain is not None:
                dirs = self.toolchain.system_include_dirs()
            elif not self.config.freestanding:
                dirs = ["/usr/include"]
            self._predefined["system"] = dirs
        return self._predefined["system"]

    def resolve_include(self, ctx, inc):
        """The file an include names, or None."""
        if inc.path is None:
            return None
        if not inc.angled:
            here = os.path.join(os.path.dirname(ctx.path), inc.path)
            if os.path.exists(here):
                return os.path.normpath(here)
        for opt, d in self.include_dirs(ctx):
            if opt == "-iquote" and inc.angled:
                continue
            candidate = os.path.join(d, inc.path)
            if os.path.exists(candidate):
                return os.path.normpath(candidate)
        return None

    def header_available(self, ctx, header):
        key = ("header", ctx.rel, header)
        if key not in self._predefined:
            found = False
            for opt, d in self.include_dirs(ctx):
                if os.path.exists(os.path.join(d, header)):
                    found = True
                    break
            if not found and not self.include_dirs(ctx) and not self.config.freestanding:
                found = True
            self._predefined[key] = found
        return self._predefined[key]

    def base_symbols(self):
        if self._base_symbols is None:
            self._base_symbols = Symbols()
        return self._base_symbols

    def predefined(self, ctx):
        """The macros the compiler predefines, for evaluating conditions."""
        key = "default"
        if key not in self._predefined:
            values = {"__STDC__": 1, "__STDC_VERSION__": _version_macro(ctx.min_year),
                      "__GNUC__": 15, "__GNUC_MINOR__": 0, "__x86_64__": 1, "__ELF__": 1,
                      "__LP64__": 1, "__CHAR_BIT__": 8}
            if self.toolchain is not None:
                found = self.toolchain.predefined_macros(self.config.flags)
                if found:
                    values = found
            self._predefined[key] = values
        return self._predefined[key]


def _version_macro(year):
    return {89: 199409, 99: 199901, 11: 201112, 17: 201710, 23: 202311}[year]


def _passes_argument_through(macro):
    """Whether a function-like macro's body is one of its parameters alone."""
    body = macro.body
    return (
        macro.function_like and len(body) == 1 and body[0].kind == IDENT
        and body[0].text in macro.param_names()
    )
