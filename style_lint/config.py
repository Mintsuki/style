"""The project configuration, and its exceptions to the rules.

A project describes itself in style_lint.toml at its root. Exceptions to
the rules live there too, each with its reason: nothing in the code itself
changes what the linter reports.
"""

import os
import pathlib
import tomllib

from .findings import RULES, rule_matches

CONFIG_NAMES = ("style_lint.toml", ".style_lint.toml")

STANDARD_VERSIONS = {"89": 89, "90": 89, "99": 99, "11": 11, "17": 17, "18": 17, "23": 23,
                     "2x": 23}

KINDS = ("project", "library", "source-library")


class ConfigError(Exception):
    pass


def standard_year(std):
    """The revision of a -std= name, as 89, 99, 11, 17, or 23."""
    name = std.lower()
    for prefix in ("gnu", "c", "iso9899:"):
        if name.startswith(prefix):
            name = name[len(prefix):]
            break
    if name in ("1999",):
        return 99
    if name in ("2011",):
        return 11
    if name in ("2017", "2018"):
        return 17
    if name in ("199409",):
        return 89
    if name not in STANDARD_VERSIONS:
        raise ConfigError(f"unknown standard {std!r}")
    return STANDARD_VERSIONS[name]


def revision_rank(year):
    return {89: 0, 99: 1, 11: 2, 17: 3, 23: 4}[year]


# C's standards in order, as their strict -std= names and their GNU ones: C95
# has no GNU dialect of its own.
C_DIALECTS = (("c89", "gnu89"), ("iso9899:199409", None), ("c99", "gnu99"), ("c11", "gnu11"),
              ("c17", "gnu17"), ("c23", "gnu23"))
CXX_NAMES = {"98": 98, "03": 98, "11": 11, "14": 14, "17": 17, "20": 20, "23": 23, "26": 26}


def standard_rank(std):
    """A -std= name's place in C_DIALECTS: a GNU dialect takes its
    standard's, and C95 a place of its own between C89 and C99."""
    if std.lower() == "iso9899:199409":
        return 1
    return {89: 0, 99: 2, 11: 3, 17: 4, 23: 5}[standard_year(std)]


def cxx_standard_year(std):
    """The revision of a C++ -std= name, as 98, 11, ..., or 26."""
    name = std.lower()
    for prefix in ("gnu++", "c++"):
        if name.startswith(prefix) and name[len(prefix):] in CXX_NAMES:
            return CXX_NAMES[name[len(prefix):]]
    raise ConfigError(f"unknown C++ standard {std!r}")


def is_gnu(std):
    return std.lower().startswith("gnu")


class FileFlags:
    def __init__(self, paths, flags, gcc_flags=(), clang_flags=(), gcc=None, minimum=None,
                 cxx_minimum=None):
        self.paths = paths
        self.flags = flags
        self.gcc_flags = list(gcc_flags)
        self.clang_flags = list(clang_flags)
        # A GCC for these files, such as a cross compiler.
        self.gcc = gcc
        # The oldest C standard and the oldest C++ one that these files build
        # as, where an #error of theirs that the linter cannot read stops the
        # older ones: -std= names, or False for C++ where they are no C++.
        self.minimum = minimum
        self.cxx_minimum = cxx_minimum


class ExceptionEntry:
    KEYS = {"file", "files", "rule", "line", "match", "symbol", "count", "reason"}

    def __init__(self, data, index):
        unknown = set(data) - self.KEYS
        if unknown:
            raise ConfigError(f"exception {index}: unknown keys {sorted(unknown)}")
        files = data.get("files", data.get("file"))
        if files is None:
            raise ConfigError(f"exception {index}: no file")
        self.files = [files] if isinstance(files, str) else list(files)
        self.rule = data.get("rule")
        if not isinstance(self.rule, str) or not self.rule:
            raise ConfigError(f"exception {index}: no rule")
        if not any(rule_matches(self.rule, r) for r in RULES):
            raise ConfigError(f"exception {index}: rule {self.rule!r} matches no rule")
        self.line = data.get("line")
        self.match = data.get("match")
        self.symbol = data.get("symbol")
        self.count = data.get("count")
        reason = data.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise ConfigError(f"exception {index}: every exception needs a reason")
        self.reason = reason
        self.index = index
        self.used = 0

    def describe(self):
        parts = [f"rule {self.rule}", f"file {', '.join(self.files)}"]
        if self.line is not None:
            parts.append(f"line {self.line}")
        if self.match is not None:
            parts.append(f"match {self.match!r}")
        if self.symbol is not None:
            parts.append(f"symbol {self.symbol}")
        return "; ".join(parts)

    def applies(self, finding, rel_path, line_text):
        if not rule_matches(self.rule, finding.rule):
            return False
        if not any(path_matches(rel_path, pattern) for pattern in self.files):
            return False
        if self.line is not None and finding.line != self.line:
            return False
        if self.match is not None and self.match not in line_text and (
            self.match not in finding.message
        ):
            return False
        if self.symbol is not None and finding.symbol != self.symbol:
            return False
        return True


def path_matches(rel_path, pattern):
    return pathlib.PurePosixPath(rel_path).full_match(pattern)


class Config:
    def __init__(self, root, data=None, path=None):
        self.root = os.path.abspath(root)
        self.path = path
        data = data or {}
        known = {"project", "library", "files", "build", "exception", "limits"}
        unknown = set(data) - known
        if unknown:
            raise ConfigError(f"unknown sections {sorted(unknown)}")
        project = data.get("project", {})
        self.name = project.get("name", os.path.basename(self.root))
        self.kind = project.get("kind", "project")
        if self.kind not in KINDS:
            raise ConfigError(f"project kind must be one of {', '.join(KINDS)}")
        default_prefix = self.name.lower().replace("-", "_")
        self.prefix = project.get("prefix", default_prefix)
        self.standards = list(project.get("standards", ["gnu11"]))
        if not self.standards:
            raise ConfigError("project.standards is empty")
        for std in self.standards:
            standard_year(std)
        self.freestanding = bool(project.get("freestanding", False))
        self.any_compiler = bool(project.get("any_compiler", self.kind != "project"))
        self.elf = bool(project.get("elf", True))
        self.umbrella_headers = list(project.get("umbrella_headers", []))
        self.entry_points = list(project.get("entry_points", []))
        library = data.get("library", {})
        self.include_dir = library.get("include_dir", "include")
        self.source_dir = library.get("source_dir", "src").strip("/")
        if os.path.basename(self.source_dir) != "src":
            raise ConfigError("library.source_dir is a src/ directory, such as \"src\" or "
                              "\"kernel/src\"")
        files = data.get("files", {})
        self.include = list(files.get("include", ["**/*.c", "**/*.h", "**/*.S"]))
        self.exclude = list(files.get("exclude", []))
        # The files that are assembly though their extension does not say so.
        self.assembly = list(files.get("assembly", []))
        build = data.get("build", {})
        self.gcc = build.get("gcc", "gcc")
        self.clang = build.get("clang", "clang")
        self.flags = list(build.get("flags", []))
        self.asm_flags = list(build.get("asm_flags", []))
        # Flags for building public headers as C++, which freestanding C
        # headers may refuse: by default, the C flags without them.
        self.cxx_flags = build.get("cxx_flags")
        self.target = build.get("target")
        # The targets the libclang pass runs for, each in turn, with their own
        # flags, its findings merged: by default, the one target.
        self.semantic_runs = []
        for entry in build.get("targets", []):
            if isinstance(entry, str):
                self.semantic_runs.append((entry, []))
            elif isinstance(entry, dict) and isinstance(entry.get("target"), str):
                self.semantic_runs.append((entry["target"], list(entry.get("flags", []))))
            else:
                raise ConfigError('build.targets holds targets, as "x86_64-unknown-none", or '
                                  'tables of a target and its flags, as { target = "avr", '
                                  'flags = ["-mmcu=atmega2560"] }')
        if not self.semantic_runs:
            self.semantic_runs = [(self.target, [])]
        self.file_flags = []
        for entry in build.get("file", []):
            paths = entry.get("paths", [])
            if isinstance(paths, str):
                paths = [paths]
            minimum = entry.get("minimum")
            if minimum is not None:
                if not isinstance(minimum, str):
                    raise ConfigError('build.file minimum is a C standard, such as "c99"')
                standard_rank(minimum)
            cxx_minimum = entry.get("cxx_minimum")
            if cxx_minimum is not None and cxx_minimum is not False:
                if not isinstance(cxx_minimum, str):
                    raise ConfigError('build.file cxx_minimum is a C++ standard, such as '
                                      '"c++11", or false')
                cxx_standard_year(cxx_minimum)
            self.file_flags.append(FileFlags(
                paths, list(entry.get("flags", [])), entry.get("gcc_flags", []),
                entry.get("clang_flags", []), entry.get("gcc"), minimum, cxx_minimum,
            ))
        limits = data.get("limits", {})
        self.code_width = int(limits.get("code", 99))
        self.comment_width = int(limits.get("comment", 79))
        self.exceptions = [ExceptionEntry(e, n + 1) for n, e in enumerate(data.get("exception", []))]

    @classmethod
    def load(cls, path):
        try:
            with open(path, "rb") as f:
                data = tomllib.load(f)
        except tomllib.TOMLDecodeError as e:
            raise ConfigError(f"{path}: {e}") from e
        except OSError as e:
            raise ConfigError(f"{path}: {e.strerror}") from e
        here = os.path.dirname(os.path.abspath(path))
        # A configuration kept outside its project names the project's root.
        root = data.get("project", {}).get("root")
        root = os.path.join(here, os.path.expanduser(root)) if root else here
        try:
            return cls(root, data, path)
        except ConfigError as e:
            raise ConfigError(f"{path}: {e}") from e

    @classmethod
    def find(cls, start):
        directory = os.path.abspath(start)
        if os.path.isfile(directory):
            directory = os.path.dirname(directory)
        while True:
            for name in CONFIG_NAMES:
                candidate = os.path.join(directory, name)
                if os.path.isfile(candidate):
                    return cls.load(candidate)
            parent = os.path.dirname(directory)
            if parent == directory:
                return None
            directory = parent

    # Paths.

    def rel(self, path):
        return os.path.relpath(os.path.abspath(path), self.root).replace(os.sep, "/")

    def selects(self, rel_path):
        if any(path_matches(rel_path, p) for p in self.exclude):
            return False
        return any(path_matches(rel_path, p) for p in self.include)

    def is_assembly(self, rel_path):
        return any(path_matches(rel_path, p) for p in self.assembly)

    def files(self):
        out = []
        for dirpath, dirnames, filenames in os.walk(self.root):
            dirnames.sort()
            dirnames[:] = [d for d in dirnames if d != ".git"]
            for name in sorted(filenames):
                full = os.path.join(dirpath, name)
                rel = self.rel(full)
                if self.selects(rel):
                    out.append(full)
        return out

    # Standards.

    @property
    def years(self):
        return sorted({standard_year(s) for s in self.standards}, key=revision_rank)

    @property
    def min_year(self):
        return self.years[0]

    @property
    def all_gnu(self):
        return all(is_gnu(s) for s in self.standards)

    @property
    def any_strict(self):
        return any(not is_gnu(s) for s in self.standards)

    def flags_for(self, rel_path, compiler="clang"):
        """A file's flags for a compiler: libclang takes Clang's."""
        flags = list(self.flags)
        for entry in self.file_flags:
            if any(path_matches(rel_path, p) for p in entry.paths):
                flags.extend(entry.flags)
                flags.extend(entry.gcc_flags if compiler == "gcc" else entry.clang_flags)
        return flags

    def minimum_for(self, rel_path):
        """The oldest C standard that a file builds as, as a -std= name, where
        the configuration gives one, or None."""
        found = None
        for entry in self.file_flags:
            if entry.minimum is not None and any(path_matches(rel_path, p)
                                                 for p in entry.paths):
                found = entry.minimum
        return found

    def cxx_minimum_for(self, rel_path):
        """The oldest C++ standard that a public header builds as, as a
        revision such as 11, where the configuration gives one, False where
        it says that the header is no C++, or None."""
        found = None
        for entry in self.file_flags:
            if entry.cxx_minimum is not None and any(path_matches(rel_path, p)
                                                     for p in entry.paths):
                found = entry.cxx_minimum
        if found is None or found is False:
            return found
        return cxx_standard_year(found)

    def gcc_for(self, rel_path):
        """The GCC that builds a file, or None where its flags are Clang's
        alone, with no GCC named for it."""
        command = self.gcc
        for entry in self.file_flags:
            if not any(path_matches(rel_path, p) for p in entry.paths):
                continue
            if entry.gcc:
                command = entry.gcc
            elif entry.clang_flags and not entry.gcc_flags:
                return None
        return command

    # Roles.

    @property
    def is_library(self):
        return self.kind in ("library", "source-library")

    @property
    def is_source_library(self):
        return self.kind == "source-library"

    def is_public_header(self, rel_path):
        if not self.is_library or not rel_path.endswith(".h"):
            return False
        prefix = self.include_dir.rstrip("/") + "/"
        return rel_path.startswith(prefix)

    def public_include_path(self, rel_path):
        """How code includes a public header: its path from include/."""
        prefix = self.include_dir.rstrip("/") + "/"
        return rel_path[len(prefix):]

    def in_source_dir(self, rel_path):
        prefix = self.source_dir.rstrip("/") + "/"
        return rel_path.startswith(prefix)

    def source_relative(self, rel_path):
        prefix = self.source_dir.rstrip("/") + "/"
        if rel_path.startswith(prefix):
            return rel_path[len(prefix):]
        return rel_path
