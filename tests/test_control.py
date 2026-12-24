from helpers import LintCase, code

C23 = {"project": {"standards": ["c23"]}}
# A source library that any compiler builds.
ANY = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"]}}
# One that GCC and Clang alone build.
GNU_ONLY = {"project": {"name": "foo", "kind": "source-library", "standards": ["c99"],
                        "any_compiler": False}}


def fn(text):
    lines = code(text).splitlines()
    return "void f(int x) {\n" + "".join("    " + ln + "\n" if ln else "\n" for ln in lines) + "}\n"


class Switches(LintCase):
    rules = ["flow.*"]

    def test_guide_example(self):
        self.clean(fn("""
            switch (variable) {
                case 'A': {
                    func();
                    break;
                }
                case 'B':
                case 'C': {
                    other_func();
                    break;
                }
                case 'D': {
                    prepare();
                    __attribute__((fallthrough));
                }
                default: {
                    something_else();
                    break;
                }
            }
        """))

    def test_guide_example_where_any_compiler_builds(self):
        self.clean(fn("""
            switch (variable) {
                case 'D': {
                    prepare();
                }
                // FALLTHROUGH
                default: {
                    something_else();
                    break;
                }
            }
        """), config=ANY)

    def test_guide_example_in_c23(self):
        self.clean(fn("""
            switch (variable) {
                case 'D': {
                    prepare();
                    [[fallthrough]];
                }
                default: {
                    something_else();
                    break;
                }
            }
        """), config=C23)

    def test_c23_fallthrough(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                    [[fallthrough]];
                }
                case 2: {
                    g();
                    __attribute__((fallthrough));
                }
                default: {
                    break;
                }
            }
        """), [(9, 13, "flow.fallthrough")], config=C23)

    def test_case_without_block(self):
        self.check(fn("""
            switch (x) {
                case 1:
                    g();
                    break;
                default: {
                    break;
                }
            }
        """), [(4, 13, "flow.case-block"), (5, 13, "flow.case-block")])

    def test_break_after_block(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                }
                break;
            }
        """), [(6, 9, "flow.case-block")])

    def test_missing_fallthrough(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                }
                case 2: {
                    return;
                }
                case 3: {
                    if (x) {
                        return;
                    } else {
                        break;
                    }
                }
                case 4: {
                    abort();
                }
                default: {
                    g();
                }
            }
        """), [(5, 9, "flow.fallthrough")])

    def test_fallthrough_not_last(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    __attribute__((fallthrough));
                    g();
                }
                default: {
                    break;
                }
            }
        """), [(4, 13, "flow.fallthrough"), (6, 9, "flow.fallthrough")])


class FallthroughAttribute(LintCase):
    rules = ["flow.fallthrough"]

    def test_the_comment_in_a_program(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                }
                // FALLTHROUGH
                default: {
                    break;
                }
            }
        """), [(6, 9, "flow.fallthrough")])

    def test_the_comment_inside_the_block_of_a_program(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                    // FALLTHROUGH
                }
                default: {
                    break;
                }
            }
        """), [(5, 13, "flow.fallthrough"), (6, 9, "flow.fallthrough")])

    def test_the_standard_attribute_before_c23(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                    [[fallthrough]];
                }
                default: {
                    break;
                }
            }
        """), [(5, 13, "flow.fallthrough")])

    def test_a_library_that_gcc_and_clang_alone_build(self):
        self.clean(fn("""
            switch (x) {
                case 1: {
                    g();
                    __attribute__((fallthrough));
                }
                default: {
                    break;
                }
            }
        """), config=GNU_ONLY)


class FallthroughComments(LintCase):
    rules = ["flow.fallthrough"]
    config = ANY

    def test_the_comment_after_the_block(self):
        self.clean(fn("""
            switch (x) {
                case 1: {
                    g();
                }
                // FALLTHROUGH
                default: {
                    break;
                }
            }
        """))

    def test_the_comment_inside_the_block(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                    // FALLTHROUGH
                }
                default: {
                    break;
                }
            }
        """), [(5, 13, "flow.fallthrough"), (6, 9, "flow.fallthrough")])

    def test_other_spellings_and_places(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                } // FALLTHROUGH
                case 2: {
                    g();
                }
                // FALLTHRU
                case 3: {
                    g();
                }
                    // FALLTHROUGH
                default: {
                    break;
                }
            }
        """), [(5, 11, "flow.fallthrough"), (9, 9, "flow.fallthrough"),
               (13, 13, "flow.fallthrough")])

    def test_the_attribute_before_c23(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                    __attribute__((fallthrough));
                }
                // FALLTHROUGH
                default: {
                    break;
                }
            }
        """), [(5, 13, "flow.fallthrough")])

    def test_a_comment_where_nothing_falls_through(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    break;
                }
                // FALLTHROUGH
                default: {
                    break;
                }
            }
        """), [(6, 9, "flow.fallthrough")])

    def test_the_comment_in_c23(self):
        self.check(fn("""
            switch (x) {
                case 1: {
                    g();
                }
                // FALLTHROUGH
                default: {
                    break;
                }
            }
        """), [(6, 9, "flow.fallthrough")], config=C23)


class Loops(LintCase):
    rules = ["flow.*"]

    def test_forever(self):
        self.check(fn("""
            while (1) {}
            while (true) {}
            do {
                g();
            } while (1);
            for (;;) {}
        """), [(2, 5, "flow.forever"), (3, 5, "flow.forever"), (4, 5, "flow.forever")])

    def test_labels(self):
        self.check(code("""
            void f(void) {
            done:;
            }
            void g(void) {
            done: ;
            }
            void h(void) {
            done:
                ;
            }
        """), [(5, 7, "flow.label"), (9, 5, "flow.label")])
