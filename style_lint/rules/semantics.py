"""The rules that need Clang's view of the types."""

from ..findings import register
from . import file_check
from .types import SIZEOF_TYPE

S = "Types and literals"

TRUTH = register("type.truth", S,
                 "Only truth values are used as truth values: pointers are compared with NULL "
                 "and anything else is compared too.")
BOOL = register("type.bool", S, "Truth values are bool, never int or another type standing in "
                "for it.")
SIZEOF = SIZEOF_TYPE
ADDRESS = register("type.address", S,
                   "Addresses kept in integers are uintptr_t, never a hardcoded fixed-width "
                   "type.", judgement=True)
VLA = register("type.vla", S, "No variable-length arrays, nor any other variably modified "
               "type, such as a parameter declared as one or a pointer to one.")
SUCCESS = register("type.success", S,
                   "A function that only succeeds or fails returns bool, true for success.",
                   judgement=True)
REGISTER_VALUE = register("asm.register-value", "Inline assembly",
                          "A register variable is initialised and assigned only values that "
                          "need no code that could call a function or a library routine: "
                          "names, constants, addresses, loads, and conversions between integer, "
                          "enumeration, and pointer types of these.")
REGISTER_PLACE = register("asm.register-place", "Inline assembly",
                          "The register variables of an asm statement are declared, or "
                          "assigned, together immediately before it, and each is one of its "
                          "operands.")
REGISTER_QUALIFIER = register("asm.register-qualifier", "Inline assembly",
                              "A register variable is neither const nor volatile.")
REGISTER_INPUT = register("asm.register-input", "Inline assembly",
                          "A register variable that an asm statement with instructions takes "
                          "only as an input is checked by hand to have its register left as it "
                          "was by those instructions, as the compiler takes an input-only "
                          "operand to hold the same value after the statement.", judgement=True)
REGISTER_CARRY = register("asm.register-carry", "Inline assembly",
                          "An asm statement without instructions that takes register variables, "
                          "which may be there to leave values in their registers for later "
                          "code, as GCC does not support, is checked by hand to have no code "
                          "rely on that.", judgement=True)
IWYU = register("include.what-you-use", "Preprocessor and headers",
                "Every file includes each header that declares or defines something it uses, "
                "unless that header is meant as an umbrella over others.")
UNUSED = register("include.unused", "Preprocessor and headers",
                  "A file includes no header but those that declare or define something it uses, "
                  "umbrellas over them, and the header of a .c file itself.")


@file_check
def check(ctx):
    sem = ctx.semantic
    if sem is None:
        return
    for rule, line, col, message in sem.pending:
        ctx.report(rule, (line, col), message)
