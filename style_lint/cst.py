"""The nodes of the concrete syntax tree that the parser builds.

Every node knows the first and last token it spans, and the tokens know
where they are in the file, so that rules can check layout as well as
structure.
"""


class Node:
    _fields = ()
    __slots__ = ("first", "last", "parent")

    def __init__(self, first, last, **fields):
        self.first = first
        self.last = last
        self.parent = None
        for name in self._fields:
            setattr(self, name, fields.get(name))

    def __repr__(self):
        return f"{type(self).__name__}({self.first.line}:{self.first.col}-{self.last.line})"

    @property
    def kind(self):
        return type(self).__name__

    @property
    def line(self):
        return self.first.line

    @property
    def end_line(self):
        return self.last.end_line

    def children(self):
        for name in self._fields:
            value = getattr(self, name)
            if isinstance(value, Node):
                yield value
            elif isinstance(value, list):
                for item in value:
                    if isinstance(item, Node):
                        yield item

    def walk(self):
        stack = [self]
        while stack:
            node = stack.pop()
            yield node
            kids = list(node.children())
            kids.reverse()
            stack.extend(kids)

    def set_parents(self):
        for node in self.walk():
            for child in node.children():
                child.parent = node

    def ancestors(self):
        node = self.parent
        while node is not None:
            yield node
            node = node.parent

    def spans_lines(self):
        return self.first.line != self.last.end_line


def _node(name, fields, base=Node):
    cls = type(name, (base,), {"_fields": tuple(fields), "__slots__": tuple(fields)})
    globals()[name] = cls
    return cls


class Expr(Node):
    __slots__ = ()


class Stmt(Node):
    __slots__ = ()


# Expressions.
_node("Name", ["tok"], Expr)
_node("Literal", ["tok"], Expr)
# Adjacent string literals, with the macros that join them (tokens or nodes).
_node("StringLit", ["pieces"], Expr)
_node("Paren", ["lp", "expr", "rp"], Expr)
_node("Unary", ["op", "operand"], Expr)
_node("SizeofType", ["op", "lp", "type", "rp"], Expr)
_node("Cast", ["lp", "type", "rp", "operand"], Expr)
_node("CompoundLit", ["lp", "type", "rp", "init"], Expr)
_node("PostIncDec", ["operand", "op"], Expr)
_node("Call", ["callee", "lp", "args", "commas", "rp"], Expr)
_node("Index", ["base", "lb", "index", "rb"], Expr)
_node("Member", ["base", "op", "name"], Expr)
_node("Binary", ["op", "left", "right"], Expr)
_node("Cond", ["cond", "q", "then", "colon", "other"], Expr)
_node("Assign", ["op", "left", "right"], Expr)
_node("CommaExpr", ["items", "commas"], Expr)
_node("StmtExpr", ["lp", "block", "rp"], Expr)
_node("Generic", ["kw", "lp", "control", "assocs", "commas", "rp"], Expr)
_node("GenericAssoc", ["type", "colon", "value"], Node)
_node("InitList", ["lb", "items", "commas", "rb"], Expr)
_node("Designated", ["designators", "eq", "value"], Node)
_node("Designator", ["open", "value", "close", "name"], Node)
_node("TypeName", ["specs", "declarator"], Node)
# Tokens the parser could not make sense of, such as an operator passed to
# a macro.
_node("Raw", [], Expr)
# Statements passed to a macro as one argument.
_node("StmtSeq", ["items"], Node)
_node("AsmOperand", ["name", "constraint", "lp", "expr", "rp"], Node)
_node("AsmSection", ["colon", "operands", "commas"], Node)

# Statements.
_node("Block", ["lb", "items", "rb"], Stmt)
_node("If", ["kw", "lp", "cond", "rp", "then", "else_kw", "other"], Stmt)
_node("While", ["kw", "lp", "cond", "rp", "body"], Stmt)
_node("DoWhile", ["kw", "body", "while_kw", "lp", "cond", "rp", "semi"], Stmt)
_node("For", ["kw", "lp", "init", "semi1", "cond", "semi2", "step", "rp", "body"], Stmt)
_node("Switch", ["kw", "lp", "cond", "rp", "body"], Stmt)
_node("Case", ["kw", "value", "ellipsis", "value2", "colon", "stmt"], Stmt)
_node("Default", ["kw", "colon", "stmt"], Stmt)
_node("Label", ["name", "attrs", "colon", "stmt"], Stmt)
_node("Goto", ["kw", "target", "semi"], Stmt)
_node("Jump", ["kw", "semi"], Stmt)
_node("Return", ["kw", "value", "semi"], Stmt)
_node("ExprStmt", ["expr", "semi"], Stmt)
_node("Empty", ["semi"], Stmt)
_node("AsmStmt", ["kw", "quals", "lp", "template", "sections", "rp", "semi"], Stmt)
_node("MacroStmt", ["call", "body", "semi"], Stmt)
_node("AttrStmt", ["attrs", "semi"], Stmt)
_node("PragmaStmt", ["kw", "lp", "value", "rp"], Stmt)
_node("ErrorNode", ["message"], Stmt)

# Declarations.
_node("SpecItem", ["category", "node"], Node)
_node("Specs", ["items"], Node)
_node("Pointer", ["star", "quals"], Node)
_node("ArraySuffix", ["lb", "quals", "size", "rb"], Node)
_node("FuncSuffix", ["lp", "params", "commas", "rp"], Node)
_node("Param", ["specs", "declarator"], Node)
_node("Ellipsis", ["tok"], Node)
_node(
    "Declarator",
    ["pointers", "name", "lp", "inner", "rp", "suffixes", "attrs", "asm_label"],
    Node,
)
_node("InitDeclarator", ["declarator", "colon", "width", "eq", "init"], Node)
_node("Declaration", ["specs", "declarators", "commas", "semi"], Stmt)
_node("FunctionDef", ["specs", "declarator", "body"], Stmt)
_node("StructSpec", ["kw", "attrs", "tag", "lb", "members", "rb"], Node)
_node("EnumSpec", ["kw", "attrs", "tag", "colon", "base", "lb", "enumerators", "commas", "rb"], Node)
_node("Enumerator", ["name", "eq", "value"], Node)
_node("Attribute", ["kw"], Node)
_node("StaticAssert", ["kw", "lp", "args", "commas", "rp", "semi"], Stmt)
_node("FileAsm", ["stmt"], Stmt)
_node("Linkage", ["kw", "lang", "lb", "items", "rb"], Stmt)
_node("MacroDecl", ["call", "semi"], Stmt)
_node("TranslationUnit", ["items"], Node)

# A macro's body, parsed as whatever it holds.
_node("MacroBody", ["form", "node"], Node)

