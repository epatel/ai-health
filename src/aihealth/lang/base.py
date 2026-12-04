"""Shared adapter machinery: parsing, code-line counting, error counting."""

from __future__ import annotations

import re
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from typing import ClassVar

from tree_sitter import Node
from tree_sitter_language_pack import get_parser

from aihealth.metrics import Role
from aihealth.model import Class, Function, Module


def iter_nodes(node: Node) -> Iterator[Node]:
    """Pre-order traversal without recursion (deep trees are common)."""
    stack = [node]
    while stack:
        n = stack.pop()
        yield n
        stack.extend(reversed(n.children))


# what precedes the interpreter's name in a shebang: `#!/usr/bin/`,
# `#!/path/to/.venv/bin/`, `#!/usr/bin/env `, `#!/usr/bin/env -S `
SHEBANG_PATH = rb"#![ \t]*\S*?(?:/|env[ \t]+(?:-\S+[ \t]+)*)"


def text(node: Node | None) -> str:
    return node.text.decode("utf-8", "replace") if node is not None else ""


def type_of(node: Node | None) -> str:
    return node.type if node is not None else ""


def first_child(node: Node | None, *types: str) -> Node | None:
    """First named child of one of ``types``."""
    if node is None:
        return None
    return next((c for c in node.named_children if c.type in types), None)


def start_line(node: Node) -> int:
    return node.start_point[0] + 1


def end_line(node: Node) -> int:
    return node.end_point[0] + 1


def short_label(desc: str) -> str:
    """A test description as a unit name: whitespace collapsed, at most 60
    characters."""
    desc = " ".join(desc.split())
    return desc if len(desc) <= 60 else desc[:57] + "..."


def walk_units(body: Node, visit: Callable[[Node], bool]) -> None:
    """Visit ``body``'s descendants for nested units (local functions, test
    closures). ``visit`` returns True at a unit boundary, whose insides belong
    to that unit and are not entered."""
    stack = list(body.children)
    while stack:
        n = stack.pop()
        if not visit(n):
            stack.extend(n.children)


def scan_units(
    scope: ExtractionScope, parent: Node, add_unit: Callable[[ExtractionScope, Node], bool]
) -> None:
    """Units under ``parent``: direct children in source order, deeper ones
    (inside statements and expressions) as they are found. ``add_unit``
    returns True at a unit boundary, as for `walk_units`."""
    for child in parent.named_children:
        if not add_unit(scope, child):
            walk_units(child, lambda n: add_unit(scope, n))


def names_in(body: Node, skip: frozenset[str], is_ref: Callable[[Node], bool]) -> set[str]:
    """Texts of the nodes under ``body`` that ``is_ref`` picks, not entering
    ``skip`` node types (nested declarations)."""
    names: set[str] = set()
    stack = list(body.children)
    while stack:
        n = stack.pop()
        if n.type in skip:
            continue
        if is_ref(n):
            names.add(text(n))
        stack.extend(n.children)
    return names


def member_refs_by_method(
    cls: Class,
    fields: set[str],
    names_in: Callable[[Node, set[str]], set[str]],
    unjudged: Callable[[Function], bool] | None = None,
) -> dict[str, set[str]]:
    """Per method qualname: the class members (``fields`` plus non-constructor
    method names, setters `x=` as `x`) that ``names_in(body, members)`` finds.
    Methods ``unjudged`` picks (accessors) touch nothing."""
    members = {m.name.rstrip("=") for m in cls.methods if m.kind != "constructor"} | fields
    return {
        fn.qualname: set() if unjudged and unjudged(fn) else names_in(fn.body, members)
        for fn in cls.methods
    }


def call_nesting(body: Node, is_ui_call: Callable[[Node], bool], role) -> int:
    """Deepest nesting of `call_expression` nodes ``is_ui_call`` picks
    (`VStack { Text(..) }`, `Column { Row { } }`), not entering nested units
    (``role`` STOP)."""
    best = 0
    stack = [(body, 0)]
    while stack:
        node, depth = stack.pop()
        if node.type == "call_expression" and is_ui_call(node):
            depth += 1
            best = max(best, depth)
        if node is body or role(node) is not Role.STOP:
            stack.extend((c, depth) for c in node.children)
    return best


def code_lines(root: Node, skip: Callable[[Node], bool]) -> set[int]:
    """1-based line numbers holding at least one code token.

    A leaf spanning several lines (multi-line string) marks all of them.
    Subtrees for which ``skip`` is true (comments, docstrings) are ignored.
    """
    lines: set[int] = set()
    stack = [root]
    while stack:
        n = stack.pop()
        if skip(n):
            continue
        if n.child_count == 0:
            if n.end_byte > n.start_byte:
                lines.update(range(n.start_point[0] + 1, n.end_point[0] + 2))
        else:
            stack.extend(n.children)
    return lines


def split_top(text: str, sep: str, open_ch: str, close_ch: str) -> list[str]:
    """Split on ``sep`` outside brackets: `str, dict[str, int]` -> 2 parts."""
    parts, depth, start = [], 0, 0
    for i, ch in enumerate(text):
        if ch == open_ch:
            depth += 1
        elif ch == close_ch:
            depth -= 1
        elif ch == sep and depth == 0:
            parts.append(text[start:i])
            start = i + 1
    parts.append(text[start:])
    return [p.strip() for p in parts if p.strip()]


def type_leaves(text: str, open_ch: str, close_ch: str) -> list[str]:
    """Innermost type names: a generic is judged by its arguments, so
    `list[Order]` -> [Order], `dict[str, int]` -> [str, int], bare `list` ->
    [list]; unions split, `None` / trailing `?` dropped."""
    leaves: list[str] = []
    for part in split_top(text, "|", open_ch, close_ch):
        part = part.rstrip("?")
        if part in ("", "None"):
            continue
        if open_ch in part and part.endswith(close_ch):
            name, inner = part.split(open_ch, 1)
            args = split_top(inner[:-1], ",", open_ch, close_ch)
            leaves += [x for a in args for x in type_leaves(a, open_ch, close_ch)] or [name]
        else:
            leaves.append(part)
    return leaves


# Markers that tools put at the top of files nobody should edit by hand.
_GENERATED_MARKERS = (
    b"generated by automake",
    b"generated automatically by",
    b"generated by qmake",
    b"this file was generated",
    b"this file is generated",
    b"cmake generated file",
    b"do not edit",
    b"do not modify",
    b"@generated",
    b"autogenerated",
    b"auto-generated",
    b"generated using swiftgen",
    b"generated by cmake",
    b"cmake generated",  # CTestTestfile.cmake: "CMake generated Testfile"
    b"all changes made in this file will be lost",  # Qt uic / moc / rcc
    b"a bison parser, made by",
    b"a lexical scanner generated by flex",
    b"generated by gnu autoconf",  # configure
    b"generated by configure",  # config.status, libtool
    b"generated from ltmain",  # libtool
)


# Comments that can span lines: C-style, a Python docstring, CMake brackets.
_BLOCK_COMMENTS = ((b"/*", b"*/"), (b'"""', b'"""'), (b"'''", b"'''"), (b"#[[", b"]]"))
# `#` lines that are code, not comments, yet may precede a header: C
# preprocessor directives (flex output starts with `#line`).
_DIRECTIVE = re.compile(
    rb"#(include|import|define|undef|if|ifdef|ifndef|elif|else|endif|line|pragma)\b"
)


def leading_comments(head: bytes) -> list[bytes]:
    """The comments before the first code token: `#` and `//` lines
    (shebang, encoding lines and Rust attributes such as `#![doc = ".."]`
    included) and block comments. Preprocessor lines are passed over, not
    read."""
    comments: list[bytes] = []
    rest = head.removeprefix(b"\xef\xbb\xbf").lstrip()
    while rest:
        block = next((b for b in _BLOCK_COMMENTS if rest.startswith(b[0])), None)
        if block is not None:
            comment, _, rest = rest[len(block[0]) :].partition(block[1])
        elif rest.startswith((b"#", b"//")):
            comment, _, rest = rest.partition(b"\n")
            if _DIRECTIVE.match(comment):
                comment = b""
        else:
            break
        comments.append(comment)
        rest = rest.lstrip()
    return comments


def is_generated(source: bytes) -> bool:
    """True if the file's leading comments carry a generated-code marker
    (automake, CMake, protobuf, build_runner, ...). Such files are not
    scored. Markers in code or string literals don't count (#11)."""
    head = b"\n".join(leading_comments(source[:1024])).lower()
    return any(marker in head for marker in _GENERATED_MARKERS)


def count_errors(root: Node) -> int:
    if not root.has_error:
        return 0
    return sum(1 for n in iter_nodes(root) if n.type == "ERROR" or n.is_missing)


def count_in_span(lines: set[int], start: int, end: int) -> int:
    return sum(1 for ln in lines if start <= ln <= end)


def _assign_own_loc(funcs: list[Function], lines: set[int]) -> None:
    """A function's loc counts its own *body* code lines: the signature
    (decorators, parameter list) is not counted (a long parameter list is
    Excess Arguments' concern), and lines inside nested scored functions
    (local defs, Dart test closures) belong to those."""
    sorted_lines = sorted(lines)
    ordered = sorted(funcs, key=lambda f: (f.start_line, -f.end_line))
    for i, fn in enumerate(ordered):
        body_start = fn.body.start_point[0] + 1 if fn.body is not None else fn.start_line
        lo = bisect_left(sorted_lines, body_start)
        hi = bisect_right(sorted_lines, fn.end_line)
        own = set(sorted_lines[lo:hi])
        for inner in ordered[i + 1 :]:
            if inner.start_line > fn.end_line:
                break
            if inner.end_line <= fn.end_line and (inner.start_line, inner.end_line) != (
                fn.start_line,
                fn.end_line,
            ):
                own.difference_update(range(inner.start_line, inner.end_line + 1))
        fn.loc = len(own)


def _make_qualnames_unique(module: Module) -> None:
    """Suffix repeats (`test("x")` twice, conditional redefinitions) with
    `#2`, `#3`, ... in source order, so delta can pair functions by name."""
    seen: dict[str, int] = {}
    for fn in module.all_functions():
        n = seen.get(fn.qualname, 0) + 1
        seen[fn.qualname] = n
        if n > 1:
            fn.qualname = f"{fn.qualname}#{n}"


@dataclass(frozen=True)
class ExtractionScope:
    """Where an adapter's extracted functions go and how they are named:
    the module, the enclosing class (methods) and the qualname prefix."""

    module: Module
    cls: Class | None = None
    prefix: str = ""

    def add(self, fn: Function) -> None:
        (self.cls.methods if self.cls is not None else self.module.functions).append(fn)

    def nested(self, owner: str) -> ExtractionScope:
        """Scope for units nested in ``owner`` (local functions, closures)."""
        return ExtractionScope(self.module, None, f"{owner}.")

    def in_class(self, cls: Class) -> ExtractionScope:
        """Scope for the members of ``cls`` (its name becomes the prefix)."""
        return ExtractionScope(self.module, cls, f"{cls.name}.")

    def add_class(self, name: str, kind: str, node: Node) -> Class:
        """A class spanning ``node``, named ``name`` under this scope's prefix,
        added to the module."""
        cls = Class(
            name=f"{self.prefix}{name}",
            kind=kind,
            start_line=node.start_point[0] + 1,
            end_line=node.end_point[0] + 1,
            node=node,
        )
        self.module.classes.append(cls)
        return cls


@dataclass(frozen=True)
class LanguageSmell:
    """A language-specific smell measurement; it becomes a Finding when
    ``value`` exceeds the smell's configured threshold."""

    smell: str
    level: str  # function | class | file
    line: int
    symbol: str | None
    value: float
    message: str


class LanguageAdapter:
    """Turns source into a :class:`Module` and tells the metric walker what
    each node means. Subclasses implement ``_extract`` and fill ``roles``;
    override the hooks below for roles that depend on context."""

    language: ClassVar[str]
    extensions: ClassVar[tuple[str, ...]]
    filenames: ClassVar[tuple[str, ...]] = ()  # exact names, e.g. "Makefile"
    comment_types: ClassVar[frozenset[str]] = frozenset({"comment"})
    roles: ClassVar[dict[str, Role]] = {}
    # False when the grammar rejects valid code often enough that "syntax
    # errors" would be a false alarm (see the Makefile adapter)
    reports_parse_errors: ClassVar[bool] = True
    block_types: ClassVar[frozenset[str]] = frozenset({"block"})
    # nodes between two boolean expressions that don't break the sequence
    bool_transparent: ClassVar[frozenset[str]] = frozenset({"parenthesized_expression"})
    # nodes whose boolean child is a branch condition without an IF/LOOP owner
    # (Kotlin `when` branch conditions and guards)
    condition_types: ClassVar[frozenset[str]] = frozenset()

    # --- metric hooks -------------------------------------------------------

    def role(self, node: Node) -> Role | None:
        return self.roles.get(node.type)

    def bool_token(self, node: Node) -> str | None:
        """'and' / 'or' if this node is a boolean operator token."""
        return None

    def is_recursive_call(self, node: Node, fn_name: str) -> bool:
        return False

    def statements(self, body: Node) -> list[Node]:
        """Statements directly inside a function/loop body (empty for
        expression bodies)."""
        block = body if body.type in self.block_types else None
        if block is None:
            block = next((c for c in body.named_children if c.type in self.block_types), None)
        if block is None:
            return []
        return [c for c in block.named_children if c.type not in self.comment_types]

    def unwrap_loop(self, stmt: Node) -> Node | None:
        """The body of ``stmt`` if it is a loop, else None."""
        if self.role(stmt) is not Role.LOOP:
            return None
        return stmt.child_by_field_name("body")

    def widget_depth(self, body: Node) -> int:
        return 0

    def is_alternative(self, node: Node, index: int) -> bool:
        """Is child ``index`` of an IF node its else / else-if branch?"""
        return node.field_name_for_child(index) == "alternative"

    def else_if(self, node: Node) -> Node | None:
        """For grammars that wrap an else-if (Rust `else_clause >
        if_expression`): the inner IF node of an else branch. None means the
        walker decides from the branch's own role, as for most grammars."""
        return None

    def hint(self, smell: str) -> str | None:
        """Language-specific fix hint for a smell, or None for the generic one."""
        return None

    def language_smells(self, module: Module) -> list[LanguageSmell]:
        """Smells specific to this language (default: none). Each must have a
        `smells.LABELS/HINTS/EXPLANATIONS` entry and config threshold/weight."""
        return []

    def tokens(self, root: Node, normalize: bool = False) -> Iterator[tuple[str, int]]:
        """(token key, 1-based line) for duplication detection: syntax-tree
        leaves without comments; literals collapse to their node type. With
        ``normalize`` every named leaf (identifiers, numbers) does too, so
        renamed copies match; keywords and operators are anonymous nodes and
        keep their text."""
        stack = [root]
        while stack:
            n = stack.pop()
            if n.type in self.comment_types:
                continue
            if n.child_count == 0 or n.type in self.literal_types:
                if n.end_byte > n.start_byte:
                    literal = n.type in self.literal_types or (normalize and n.is_named)
                    yield (n.type if literal else f"{n.type}:{n.text!r}"), n.start_point[0] + 1
                continue
            stack.extend(reversed(n.children))

    # --- module/class smell hooks ----------------------------------------------

    primitive_types: ClassVar[frozenset[str]] = frozenset()
    # flag types: neither primitive nor domain types for Primitive Obsession
    neutral_types: ClassVar[frozenset[str]] = frozenset({"bool"})
    # composite nodes treated as one token (and normalised) for duplication
    literal_types: ClassVar[frozenset[str]] = frozenset()

    def base_types(self, type_text: str) -> list[str] | None:
        """Base type names of a declared type, ignoring nullability and
        generics; None when the type is unknown (untyped / from a field)."""
        return None

    def is_primitive(self, type_text: str | None) -> bool | None:
        """True/False for a declared parameter type; None if unknown."""
        if type_text is None:
            return None
        bases = self.base_types(type_text)
        bases = [b for b in bases or [] if b not in self.neutral_types]
        if not bases:
            return None
        return all(b in self.primitive_types for b in bases)

    def member_refs(self, cls: Class) -> dict[str, set[str]]:
        """Per method qualname: names of the class's own members (fields and
        methods) it references. Used for LCOM4 cohesion."""
        return {}

    # --- parsing --------------------------------------------------------------

    # further grammars, for an adapter that picks one per file (`_grammar_for`)
    grammars: ClassVar[tuple[str, ...]] = ()

    def __init__(self) -> None:
        self._parser = get_parser(self.language)
        self._parsers = {self.language: self._parser} | {g: get_parser(g) for g in self.grammars}

    def parse(self, source: bytes, path: str = "<memory>") -> Module:
        language = self._grammar_for(source, path)  # a key of _parsers
        root = self._parsers[language].parse(self._prepare(source, language)).root_node
        module = Module(path=path, language=language, source=source, root=root)
        module.error_count = count_errors(root) if self.reports_parse_errors else 0
        lines = code_lines(root, self._skip_for_loc)
        module.loc = len(lines)
        self._extract(module)
        _make_qualnames_unique(module)
        _assign_own_loc(module.all_functions(), lines)
        for cls in module.classes:
            cls.loc = count_in_span(lines, cls.start_line, cls.end_line)
        return module

    def _grammar_for(self, source: bytes, path: str) -> str:
        """The grammar to parse a file with, which is also the module's
        language (`language` or one of `grammars`)."""
        return self.language

    def _prepare(self, source: bytes, language: str) -> bytes:
        """The bytes the grammar parses; same length and line breaks as
        ``source``, so node positions refer to the file (node text is the
        prepared text: read names from ``module.source`` if they differ)."""
        return source

    def _skip_for_loc(self, node: Node) -> bool:
        return node.type in self.comment_types

    def _extract(self, module: Module) -> None:
        raise NotImplementedError
