"""Inline assembly."""

import re

from .. import cst
from ..findings import register
from ..lexer import STRING
from . import file_check

S = "Inline assembly"

ONE_LINE = register("asm.one-line", S,
                    "An asm statement of one instruction that fits stays on one line, adjacent "
                    "colons written together.")
LAYOUT = register("asm.layout", S,
                  "Any other asm statement is laid out like a call: its template one "
                  "instruction to a line, each operand section on a line of its own.")
TEMPLATE = register("asm.template", S,
                    "Each instruction of a template is a literal of its own, on a line of its "
                    "own, each but the last ending with \\n\\t.")
CONSTRAINT = register("asm.constraint", S,
                      "A constraint is followed by its operand's parenthesis with no space.")
SECTIONS = register("asm.section-wrap", S,
                    "An operand section too long for its line goes on over the lines after it, "
                    "lined up just past its ': ', its operands the same number to each line, "
                    "the most that fit on every line.")
VOLATILE = register("asm.volatile", S, "Every asm statement in a function is volatile.")
MEMORY = register("asm.memory", S,
                  "An asm statement in a function clobbers \"memory\", unless careful "
                  "consideration shows that it need not.", judgement=True)
LABELS = register("asm.labels", S,
                  "Local labels in an asm statement in a function are relative numbered ones, "
                  "and file-scope asm uses .L names.")
MACRO_LABELS = register("asm.macro-labels", S,
                        "File-scope asm that a macro builds keeps numbered labels only where "
                        "there is a reason, rather than .L names.", judgement=True)
NAMED = register("asm.named-operands", S,
                 "Each operand of an asm statement takes a name, [name] \"constraint\"(value), "
                 "by which its template refers to it, %[name], rather than by its number.")

NAKED = register("asm.naked", S,
                "A naked function holds basic asm statements alone, with no operands, no "
                "clobbers, and no other statement.")
UNSEEN = register("asm.register-unchecked", S,
                  "A register variable that Clang's pass did not see, in a branch that none "
                  "of the configured targets builds, in a macro, or in a file the pass could "
                  "not read, has the rules on register variables checked by hand.",
                  judgement=True)

DIRECTIVE_FORM = register("asm.directive-form", S,
                          "The directives of an asm template take the spellings that assembly "
                          "files do: .globl, .short, .long, .quad, .asciz, .space, .set, "
                          ".balign, .section .text, '%' section and symbol types, .float, .if, "
                          "and .ifndef.")

# A label that an instruction of a template defines.
LABEL_RE = re.compile(r"^([A-Za-z_.$][\w.$%=]*|\d+):")
GLOBAL_RE = re.compile(r"^\.glob(?:a)?l\s+([A-Za-z_.$][\w.$]*)")


def _literal_body(tok):
    text = tok.text
    q = text.index('"')
    return text[q + 1 : -1]


def _instructions(body):
    """How many instructions a literal holds, a Hexagon packet counting as
    one."""
    depth = 0
    count = 0
    current = ""
    i = 0
    while i < len(body):
        ch = body[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth = max(depth - 1, 0)
        if body.startswith("\\n", i) and depth == 0:
            if current.strip(" \\t"):
                count += 1
            current = ""
            i += 2
            continue
        if ch == ";" and depth == 0:
            if current.strip(" \\t"):
                count += 1
            current = ""
            i += 1
            continue
        current += ch
        i += 1
    if current.strip(" \\t").replace("\\t", "").strip():
        count += 1
    return count


def _pieces(template):
    if isinstance(template, cst.StringLit):
        return list(template.pieces)
    if template is None:
        return []
    return [template]


def _macro_instructions(ctx, name):
    """How many instructions a macro of a template stands for."""
    m = ctx.pp.macro(name) if ctx.pp is not None else None
    if m is None:
        return 1
    lits = [t for t in m.body if t.kind == STRING]
    if len(lits) > 1:
        return len(lits)
    if len(lits) == 1:
        return max(_instructions(_literal_body(lits[0])), 1)
    return 1


def _count(ctx, pieces):
    """How many instructions a template holds: pieces that build one
    instruction together, as in "ldi %0, hh8(" symbol ")", count once."""
    total = 0
    for run in _runs(ctx, pieces):
        text = ""
        macros = 0
        for p in run:
            if isinstance(p, cst.Node):
                m = ctx.pp.macro(p.first.text)
                if m is not None and any(t.kind == STRING for t in m.body):
                    macros += _macro_instructions(ctx, p.first.text)
                else:
                    text += "x"
            else:
                text += _literal_body(p)
        total += max(_instructions(text), 1 if text.strip() else 0) + macros
    return total


@file_check
def check(ctx):
    if not ctx.is_c:
        return
    roots = list(ctx.roots())
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is not None:
            roots.append(body.node)
    for root in roots:
        for node in root.walk():
            if isinstance(node, cst.AsmStmt):
                _statement(ctx, node, isinstance(node.parent, cst.FileAsm))
                _directive_forms(ctx, node)
                _named_operands(ctx, node)
    for root in list(ctx.roots()):
        for node in root.walk():
            if isinstance(node, cst.AsmStmt):
                _qualities(ctx, node, isinstance(node.parent, cst.FileAsm))
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is None:
            continue
        scope = _macro_scope(ctx, m)
        for node in body.node.walk():
            if isinstance(node, cst.AsmStmt):
                if scope is None:
                    # A macro this file never uses: basic asm may well be
                    # meant for file scope, extended asm for a function.
                    scope = not node.sections
                # A statement in a function that the macro defines is in a
                # function, wherever the macro is used.
                here = scope and not any(isinstance(a, (cst.FunctionDef, cst.Block))
                                         for a in node.ancestors())
                _qualities(ctx, node, here, in_macro=True)
    _unseen_register_variables(ctx)
    _naked_functions(ctx)
    _template_macros(ctx)


def _macro_scope(ctx, m):
    """Whether this file uses a macro at file scope, in a function, or not
    at all (None)."""
    depth = 0
    found = None
    for tok in ctx.lexed.code:
        if tok.is_punct("{"):
            depth += 1
        elif tok.is_punct("}"):
            depth = max(depth - 1, 0)
        elif tok.text == m.name and tok.directive < 0:
            if depth == 0:
                return True
            found = False
    return found


def _qualities(ctx, node, file_scope, in_macro=False):
    """An asm statement in a function is volatile and clobbers memory, and
    the local labels of its template are numbered, while file-scope asm
    uses .L names."""
    pieces = _pieces(node.template)
    if not file_scope:
        if not any(q.text in ("volatile", "__volatile__", "__volatile") for q in node.quals):
            ctx.report(VOLATILE, node.kw, "every asm statement in a function is volatile")
        clobbers = node.sections[2].operands if len(node.sections) > 2 else []
        if not any(ctx.source.text[o.first.start:o.last.end] == '"memory"' for o in clobbers):
            ctx.report(MEMORY, node.kw, "an asm statement in a function clobbers \"memory\", "
                       "unless careful consideration shows that the compiler may move memory "
                       "accesses across it")
    _labels(ctx, pieces, file_scope, in_macro)


def _naked_functions(ctx):
    """A naked function holds basic asm statements alone."""
    roots = list(ctx.roots())
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is not None:
            roots.append(body.node)
    for root in roots:
        for node in root.walk():
            if not isinstance(node, cst.FunctionDef) or node.body is None:
                continue
            toks = ctx.lexed.tokens[node.first.index : node.body.first.index]
            if not _holds_naked(_expanded(ctx, [t.text for t in toks])):
                continue
            for item in node.body.items:
                if isinstance(item, cst.Empty) or _basic_asm(ctx, item):
                    continue
                if isinstance(item, cst.AsmStmt):
                    ctx.report(NAKED, item.kw, "an asm statement in a naked function is basic "
                               "asm, with no operands or clobbers, as GCC supports nothing else "
                               "there (\"Only basic asm statements can safely be included in "
                               "naked functions\")")
                else:
                    ctx.report(NAKED, item.first, "a naked function holds basic asm statements "
                               "alone, as GCC supports nothing else there (\"Only basic asm "
                               "statements can safely be included in naked functions\"), and "
                               "Clang refuses other code")


def _basic_asm(ctx, item):
    """Whether a statement is basic asm, or a macro that stands for it."""
    if isinstance(item, cst.AsmStmt):
        return not item.sections
    name = None
    if isinstance(item, cst.MacroStmt) and item.call is not None:
        name = item.call.first.text
    elif isinstance(item, cst.ExprStmt):
        e = item.expr
        if isinstance(e, cst.Call) and isinstance(e.callee, cst.Name):
            name = e.callee.tok.text
        elif isinstance(e, cst.Name):
            name = e.tok.text
    if name is not None and ctx.pp is not None:
        m = ctx.pp.macro(name)
        body = ctx.macro_body(m) if m is not None else None
        node = body.node if body is not None else None
        stmts = node.items if isinstance(node, cst.StmtSeq) else [node]
        return bool(stmts) and all(isinstance(n, cst.AsmStmt) and not n.sections
                                   for n in stmts)
    return False


def _expanded(ctx, words, depth=0):
    """Words with the bodies of the macros among them put in after them."""
    out = []
    for w in words:
        out.append(w)
        m = ctx.pp.macro(w) if ctx.pp is not None and depth < 8 else None
        if m is not None:
            out += _expanded(ctx, [t.text for t in m.body], depth + 1)
    return out


def _holds_naked(words):
    for i, w in enumerate(words):
        if w in ("__attribute__", "__attribute"):
            depth = 0
            for v in words[i + 1:]:
                if v == "(":
                    depth += 1
                elif v == ")":
                    depth -= 1
                    if depth == 0:
                        break
                elif v in ("naked", "__naked__"):
                    return True
        elif w == "[" and words[i + 1 : i + 2] == ["["]:
            for v in words[i + 2:]:
                if v == "]":
                    break
                if v in ("naked", "__naked__"):
                    return True
    return False


def _unseen_register_variables(ctx):
    """The register variables, in functions in every branch and in macros,
    that Clang's pass did not see, where it ran."""
    if not getattr(ctx.project, "semantic_wanted", False):
        return
    seen = ctx.semantic.register_lines if ctx.semantic is not None else set()
    # A macro's body is taken as code of a function: a register variable is
    # never anything else.
    roots = [(r, False) for r in ctx.roots()]
    for m in ctx.pp.macros:
        body = ctx.macro_body(m)
        if body.node is not None:
            roots.append((body.node, True))
    done = set()
    for root, in_macro in roots:
        for node in root.walk():
            if not isinstance(node, cst.Declaration) or node.first.line in done:
                continue
            if not in_macro and not any(isinstance(a, cst.Block) for a in node.ancestors()):
                continue
            if not any(it.category == "storage" and it.first.text == "register"
                       for it in node.specs.items):
                continue
            labelled = [i.declarator for i in node.declarators
                        if getattr(i, "declarator", None) is not None
                        and i.declarator.asm_label is not None]
            if not labelled or node.first.line in seen:
                continue
            done.add(node.first.line)
            names = ", ".join(d.name.text for d in labelled if d.name is not None)
            _report_unseen(ctx, node.first, names)
    # The bodies of macros that the parser keeps as tokens: a register
    # variable there is register, then an asm label before the next ;.
    for m in ctx.pp.macros:
        toks = list(m.body)
        for i, t in enumerate(toks):
            if t.text != "register" or t.line in done or t.line in seen:
                continue
            j = i + 1
            while j + 2 < len(toks) and toks[j].text != ";":
                if toks[j].text in ("asm", "__asm__", "__asm") and toks[j + 1].text == "(" \
                        and toks[j + 2].kind == STRING:
                    done.add(t.line)
                    _report_unseen(ctx, t, toks[j - 1].text)
                    break
                j += 1


def _report_unseen(ctx, tok, names):
    why = ("Clang's pass did not run on this file" if ctx.semantic is None else
           "Clang's pass did not see it, in a branch that none of the configured targets "
           "builds or in a macro not used where it is built")
    ctx.report(UNSEEN, tok, f"register variable {names} goes unchecked, as {why}: check by "
               "hand that its value needs nothing called, that it is declared right before "
               "the asm statement that takes it, that it is neither const nor volatile, that "
               "an asm statement with instructions that takes it only as an input leaves its "
               "register alone, and that no code relies on its register after an asm "
               "statement without instructions")


# A reference to an operand or a label by its number, with any modifier, as
# %0, %w1, or %l2, once %% escapes are taken out.
NUMBERED_RE = re.compile(r"%[A-Za-z]*\d")


def _named_operands(ctx, node):
    """The operands of extended asm take names, which the template uses."""
    if not node.sections:
        return
    for sec in node.sections[:2]:
        for op in sec.operands:
            if isinstance(op, cst.AsmOperand) and op.lp is not None and op.name is None:
                ctx.report(NAMED, op.constraint.first, "an operand takes a name, [name] "
                           "\"constraint\"(value), by which the template refers to it")
    for p in _pieces(node.template):
        if isinstance(p, cst.Node) or p.kind != STRING:
            continue
        body = _literal_body(p).replace("%%", "")
        if NUMBERED_RE.search(body):
            ctx.report(NAMED, p, "the template refers to an operand by its number: it takes "
                       "the operand's name, %[name], with any modifier before the bracket")


def _directive_forms(ctx, node):
    """A template's directives take the spellings that assembly files do."""
    from .asm_files import directive_form

    for tok, text in _instruction_texts(_pieces(node.template)):
        if LABEL_RE.match(text):
            text = text[LABEL_RE.match(text).end():].strip()
        form = directive_form(text) if text else None
        if form is not None:
            ctx.report(DIRECTIVE_FORM, tok, form)


def _instruction_texts(pieces):
    """The instructions of a template's literals, with their tokens."""
    for p in pieces:
        if isinstance(p, cst.Node):
            continue
        body = _literal_body(p)
        for part in re.split(r"\\n|;", body):
            text = part.replace("\\t", " ").strip()
            if text:
                yield p, text


def _labels(ctx, pieces, file_scope, in_macro=False):
    instructions = list(_instruction_texts(pieces))
    globals_ = set()
    for _, text in instructions:
        m = GLOBAL_RE.match(text)
        if m:
            globals_.add(m.group(1))
    for tok, text in instructions:
        m = LABEL_RE.match(text)
        if m is None:
            continue
        name = m.group(1)
        if not file_scope:
            if not name.isdigit():
                ctx.report(LABELS, tok, f"'{name}:' in an asm statement in a function is a "
                           "relative numbered label, such as '1:', as the compiler may "
                           "duplicate the statement")
        elif name.isdigit() and in_macro:
            ctx.report(MACRO_LABELS, tok, f"'{name}:' in file-scope asm that a macro builds is a "
                       ".L label, unless there is a reason, such as .L names that each "
                       "expansion would have to paste together")
        elif name.isdigit():
            ctx.report(LABELS, tok, f"'{name}:' in file-scope asm is a .L label, as in "
                       "assembly files")
        elif not name.startswith(".L") and name not in globals_:
            ctx.report(LABELS, tok, f"'{name}:' is local to file-scope asm, so it is a .L "
                       "label")


def _statement(ctx, node, file_scope):
    pieces = _pieces(node.template)
    count = _count(ctx, pieces)
    lines = node.lp.line != node.rp.line
    _constraints(ctx, node)
    _colons(ctx, node)
    for p in pieces:
        if not isinstance(p, cst.Node):
            body = _literal_body(p)
            if _instructions(body) > 1:
                ctx.report(TEMPLATE, p, "each instruction of a template is a literal of its own")
    if count <= 1 and not lines:
        return
    if count <= 1 and lines:
        joined = _joined_width(ctx, node)
        if joined is not None and joined <= ctx.config.code_width:
            ctx.report(ONE_LINE, node, "an asm statement of one instruction that fits stays on one "
                       "line")
            return
    _layout(ctx, node, pieces, count)


def _runs(ctx, pieces):
    """The template's instructions: runs of pieces, each ending with a
    literal that ends its instruction, or a macro of whole instructions."""
    runs = []
    current = []
    for p in pieces:
        current.append(p)
        if isinstance(p, cst.Node):
            name = p.first.text
            m = ctx.pp.macro(name)
            if m is not None and any(t.kind == STRING and _literal_body(t).endswith("\\n\\t")
                                     for t in m.body):
                runs.append(current)
                current = []
            continue
        body = _literal_body(p)
        if body.endswith("\\n\\t") or body.endswith("\\n") or body.endswith(";"):
            runs.append(current)
            current = []
    if current:
        runs.append(current)
    return runs


def _joined_width(ctx, node):
    toks = [t for t in ctx.lexed.code if node.first.index <= t.index <= node.last.index]
    if not toks:
        return None
    width = toks[0].col
    prev = None
    for t in toks:
        if prev is not None:
            if prev.end_line == t.line:
                width += t.col - prev.end_col
            elif not (prev.is_punct("(") or t.is_punct(")", ",", ";")):
                width += 1
        width += len(t.text)
        prev = t
    return width


def _layout(ctx, node, pieces, count):
    base = _line_indent(ctx, node.first.line)
    lp, rp = node.lp, node.rp
    first = pieces[0] if pieces else None
    first_tok = first.first if isinstance(first, cst.Node) else first
    if first_tok is not None and first_tok.line == lp.line:
        ctx.report(LAYOUT, first_tok, "a multi-line asm statement breaks after its opening "
                   "parenthesis")
        return
    prev_line = lp.line
    runs = _runs(ctx, pieces)
    for k, run in enumerate(runs):
        head = run[0]
        tok = head.first if isinstance(head, cst.Node) else head
        if tok.line == prev_line and k > 0:
            ctx.report(TEMPLATE, tok, "each instruction of a template goes on a line of its own")
        elif tok.col != base + 4:
            ctx.report(LAYOUT, tok, f"an asm template is indented one level: column {base + 5}, "
                       f"not {tok.col + 1}")
        tail = run[-1]
        prev_line = (tail.last if isinstance(tail, cst.Node) else tail).end_line
        if isinstance(tail, cst.Node):
            continue
        body = _literal_body(tail)
        last = k == len(runs) - 1
        if not last and not body.endswith("\\n\\t") and count > 1:
            ctx.report(TEMPLATE, tail, "each instruction but the last ends with \\n\\t")
        if last and (body.endswith("\\n\\t") or body.endswith("\\n") or body.endswith(";")):
            if not isinstance(node.parent, cst.FileAsm) and node.first.directive < 0:
                ctx.report(TEMPLATE, tail, "the last instruction ends with no separator")
    for sec in node.sections:
        colon = sec.colon
        if not _first_on_line(ctx, colon):
            ctx.report(LAYOUT, colon, "each operand section of a multi-line asm statement starts "
                       "a line of its own")
            continue
        if colon.col != base + 4:
            ctx.report(LAYOUT, colon, f"an asm statement's operand sections are indented one "
                       f"level: column {base + 5}, not {colon.col + 1}")
        _section_wrap(ctx, sec)
    if not _first_on_line(ctx, rp):
        ctx.report(LAYOUT, rp, "a multi-line asm statement's closing parenthesis goes on a line "
                   "of its own")
    elif rp.col != base:
        ctx.report(LAYOUT, rp, f"a multi-line asm statement's closing parenthesis lines up with "
                   f"its start: column {base + 1}, not {rp.col + 1}")


def _section_wrap(ctx, sec):
    if not sec.operands:
        return
    first = sec.operands[0]
    col = first.first.col
    if first.first.line == sec.colon.line and col != sec.colon.col + 2:
        ctx.report(SECTIONS, first, "an operand section's operands follow its ': '")
    for op in sec.operands[1:]:
        if _first_on_line(ctx, op.first) and op.first.col != col:
            ctx.report(SECTIONS, op, f"an operand section that goes on over lines lines up its "
                       f"operands just past its ': ': column {col + 1}, not {op.first.col + 1}")
    _section_packing(ctx, sec, col)


def _section_packing(ctx, sec, col):
    """An operand section's operands go the same number to each line, the
    last line taking those left over, the most that fit on every line."""
    from .wrapping import Layout, _count, _item_rows, _most_per_line, _uneven

    ops = sec.operands
    if len(ops) < 2:
        return
    rows = _item_rows(ops)
    if len(rows) < 2:
        return
    lay = Layout(ctx, list(ctx.lexed.tokens))
    if _uneven(lay, rows, lambda k: ops[k].first, SECTIONS, "operands"):
        return
    if any(o.first.line != o.last.end_line for o in ops):
        return
    splice = 2 if ops[0].first.directive >= 0 else 0

    def width(i, j):
        comma = 1 if j < len(ops) - 1 else 0
        return col + lay.joined(ops[i].first, ops[j].last) + comma + splice

    most = _most_per_line(lay, len(ops), width)
    if most > len(rows[0]):
        tok = ops[rows[1][0]].first
        ctx.report(SECTIONS, tok, f"{_count(most, 'operands')} fit on every line, so every line "
                   f"but the last holds {most}")


def _first_on_line(ctx, tok):
    prev = None
    for t in ctx.lexed.tokens[max(tok.index - 1, 0) : tok.index]:
        prev = t
    return prev is None or prev.end_line < tok.line


def _line_indent(ctx, line):
    raw = ctx.source.line(line)
    return len(raw) - len(raw.lstrip(" "))


def _constraints(ctx, node):
    for sec in node.sections:
        for op in sec.operands:
            if op.constraint is not None and op.lp is not None:
                if op.lp.start != op.constraint.last.end:
                    ctx.report(CONSTRAINT, op.lp, "no space between a constraint and its "
                               "operand's parenthesis")


def _colons(ctx, node):
    if node.lp.line != node.rp.line:
        # A multi-line statement gives each section a line of its own.
        return
    secs = node.sections
    for a, b in zip(secs, secs[1:]):
        if not a.operands and b.colon.line == a.colon.line and b.colon.start != a.colon.end:
            ctx.report(ONE_LINE, b.colon, "adjacent colons are written together")


def _template_macros(ctx):
    """Macros that build templates keep one piece to a line."""
    for m in ctx.pp.macros:
        lits = [t for t in m.body if t.kind == STRING]
        if not lits or not any("\\n\\t" in t.text for t in lits):
            continue
        for a, b in zip(m.body, m.body[1:]):
            if a.kind == STRING and b.kind == STRING and a.end_line == b.line:
                ctx.report(TEMPLATE, b, "each piece of a template that a macro builds goes on a "
                           "line of its own")
                break
        for t in lits:
            if _instructions(_literal_body(t)) > 1:
                ctx.report(TEMPLATE, t, "each instruction of a template is a literal of its own")


_ = re
