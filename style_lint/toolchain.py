"""Running the compilers and assemblers."""

import concurrent.futures
import os
import re
import subprocess

DIAGNOSTIC_RE = re.compile(
    r"^(?P<path>[^:\n]+):(?P<line>\d+):(?:(?P<col>\d+):)?\s*(?P<kind>fatal error|error|warning)"
    r":\s*(?P<message>.*)$"
)


class Diagnostic:
    __slots__ = ("path", "line", "col", "kind", "message")

    def __init__(self, path, line, col, kind, message):
        self.path = path
        self.line = line
        self.col = col
        self.kind = kind
        self.message = message

    def __repr__(self):
        return f"{self.path}:{self.line}:{self.col}: {self.kind}: {self.message}"


def parse_diagnostics(text, cwd):
    out = []
    for line in text.splitlines():
        m = DIAGNOSTIC_RE.match(line)
        if not m:
            continue
        path = m.group("path")
        if not os.path.isabs(path):
            path = os.path.normpath(os.path.join(cwd, path))
        out.append(Diagnostic(path, int(m.group("line")), int(m.group("col") or 1),
                              m.group("kind"), m.group("message")))
    return out


class Toolchain:
    def __init__(self, config, jobs=None):
        self.config = config
        self.jobs = jobs or os.cpu_count() or 1
        self._cache = {}

    def run(self, argv, stdin=None, timeout=180):
        env = dict(os.environ, LC_ALL="C", LANG="C")
        try:
            p = subprocess.run(argv, input=stdin, capture_output=True, text=True,
                               cwd=self.config.root, timeout=timeout, env=env)
        except FileNotFoundError:
            return None, "", f"{argv[0]}: not found"
        except subprocess.TimeoutExpired:
            return None, "", f"{argv[0]}: timed out"
        return p.returncode, p.stdout, p.stderr

    def map(self, fn, items):
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.jobs) as pool:
            return list(pool.map(fn, items))

    def found(self, tool):
        key = ("found", tool)
        if key not in self._cache:
            rc, _, _ = self.run([tool, "--version"], timeout=30)
            self._cache[key] = rc == 0
        return self._cache[key]

    def target_flags(self, compiler):
        if compiler == "clang" and self.config.target:
            return [f"--target={self.config.target}"]
        return []

    def compiler(self, name):
        return self.config.gcc if name == "gcc" else self.config.clang

    def system_include_dirs(self):
        key = "sysdirs"
        if key in self._cache:
            return self._cache[key]
        dirs = []
        flags = [f for f in self.config.flags if f in ("-nostdinc", "-ffreestanding")]
        rc, out, err = self.run([self.config.clang, "-x", "c", "-E", "-v", "-"] + flags +
                                self.target_flags("clang"), stdin="", timeout=60)
        if rc is not None:
            inside = False
            for line in err.splitlines():
                if line.startswith("#include <...> search starts here"):
                    inside = True
                    continue
                if line.startswith("End of search list"):
                    break
                if inside:
                    d = line.strip().split(" (")[0]
                    if os.path.isdir(d):
                        dirs.append(os.path.normpath(d))
        self._cache[key] = dirs
        return dirs

    def predefined_macros(self, flags, compiler="gcc", language="c"):
        key = ("macros", tuple(flags), compiler, language)
        if key in self._cache:
            return self._cache[key]
        argv = [self.compiler(compiler), "-x", language, "-dM", "-E", "-"] + list(flags)
        argv += self.target_flags(compiler)
        rc, out, err = self.run(argv, stdin="", timeout=60)
        macros = {}
        if rc == 0:
            for line in out.splitlines():
                parts = line.split(None, 2)
                if len(parts) >= 2 and parts[0] == "#define":
                    value = parts[2] if len(parts) > 2 else ""
                    try:
                        macros[parts[1]] = int(value.rstrip("LlUu"), 0)
                    except ValueError:
                        macros[parts[1]] = 1 if value else 0
        self._cache[key] = macros
        return macros

    def compile(self, compiler, path, flags, language="c", syntax_only=True, extra=(),
                command=None):
        if language in ("c", "c-header", "assembler-with-cpp"):
            program = command or self.compiler(compiler)
        else:
            program = self._cxx(compiler, command)
        argv = [program, "-x", language]
        argv += list(flags) + list(extra) + self.target_flags(compiler)
        if syntax_only:
            argv += ["-fsyntax-only"]
        else:
            argv += ["-c", "-o", os.devnull]
        argv.append(path)
        rc, out, err = self.run(argv)
        if rc is None:
            return None
        return parse_diagnostics(err, self.config.root)

    def _cxx(self, compiler, command=None):
        name = command or self.compiler(compiler)
        if name.endswith("gcc"):
            return name[:-3] + "g++"
        if name.endswith("clang"):
            return name + "++"
        return name
