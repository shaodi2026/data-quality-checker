"""Declarative rule DSL: a small YAML-style configuration language.

The parser is hand-written on the standard library only. It supports the
subset of YAML that rule files need:

- indentation-based mappings (``key: value`` and nested blocks)
- block sequences (``- item``), including ``- key: value`` map items
- flow sequences (``[a, b, c]``) of scalars
- scalars: strings (plain, single- or double-quoted), integers, floats,
  booleans (``true``/``false``) and null (``null`` / ``~``)
- ``#`` comments (a ``#`` inside quotes is literal text)
- an optional leading ``---`` document marker

Unsupported YAML features (flow mappings, block scalars ``|``/``>``,
anchors, multi-line strings) raise :class:`DSLError` with the offending
line number instead of being silently misread.

Example::

    rules:
      - type: not_null
        field: email
      - type: range
        field: age
        min: 0
        max: 120
      - type: enum
        field: status
        allowed: [active, pending, closed]
      - type: cross_field
        relation: le
        left: start
        right: end
    weights:
      validity: 0.4

Compiled rules are the exact rule objects from :mod:`.rules`, so a DSL
rule set behaves identically to the equivalent hand-written one.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Callable

from .rules import (
    CrossFieldRule,
    EnumRule,
    FormatRule,
    NotNullRule,
    RangeRule,
    RegexRule,
    Rule,
    UniqueRule,
    implies_not_null,
    normalize_date,
    numeric_le,
    strip_lower,
)
from .scorer import normalize_weights

__all__ = [
    "DSLError",
    "ParsedList",
    "ParsedMap",
    "compile_rules",
    "load_checker",
    "load_checker_file",
    "load_rules",
    "load_rules_file",
    "parse_yaml",
]


class DSLError(ValueError):
    """A DSL parse or compile error carrying the 1-based source line."""

    def __init__(self, message: str, line: int | None = None) -> None:
        self.line = line
        prefix = f"line {line}: " if line is not None else ""
        super().__init__(prefix + message)


class ParsedMap(dict):
    """A mapping node that remembers where it and its keys were written."""

    def __init__(self) -> None:
        super().__init__()
        self.line: int | None = None
        self.key_lines: dict[str, int] = {}


class ParsedList(list):
    """A sequence node that remembers its first line."""

    def __init__(self) -> None:
        super().__init__()
        self.line: int | None = None


# --------------------------------------------------------------------------
# Lexical layer: physical lines -> (line number, indent, content)
# --------------------------------------------------------------------------

class _Line:
    __slots__ = ("number", "indent", "content")

    def __init__(self, number: int, indent: int, content: str) -> None:
        self.number = number
        self.indent = indent
        self.content = content


def _strip_comment(text: str) -> str:
    in_single = False
    in_double = False
    escaped = False
    for index, char in enumerate(text):
        if in_double:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_double = False
            continue
        if in_single:
            if char == "'":
                in_single = False
            continue
        if char == '"':
            in_double = True
        elif char == "'":
            in_single = True
        elif char == "#" and (index == 0 or text[index - 1] in " \t"):
            return text[:index]
    return text


def _lex(text: str) -> list[_Line]:
    lines: list[_Line] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        raw = raw.rstrip("\r")
        stripped = raw.lstrip(" \t")
        leading = raw[: len(raw) - len(stripped)]
        if "\t" in leading:
            raise DSLError("tab character in indentation; use spaces", number)
        content = _strip_comment(stripped).rstrip()
        if content == "":
            continue
        if content == "---" and not lines:
            continue
        if content == "...":
            break
        lines.append(_Line(number, len(leading), content))
    return lines


# --------------------------------------------------------------------------
# Scalar parsing
# --------------------------------------------------------------------------

_INT_RE = re.compile(r"^[+-]?\d+$")
_FLOAT_RE = re.compile(r"^[+-]?(\d+\.\d*|\.\d+|\d+)([eE][+-]?\d+)?$")
_NULL_WORDS = {"null", "Null", "NULL", "~"}
_TRUE_WORDS = {"true", "True", "TRUE"}
_FALSE_WORDS = {"false", "False", "FALSE"}


def _parse_double_quoted(text: str, line: int) -> str:
    escapes = {"n": "\n", "t": "\t", "r": "\r", "0": "\0", "\\": "\\", '"': '"'}
    out: list[str] = []
    index = 1
    while index < len(text):
        char = text[index]
        if char == '"':
            if text[index + 1 :].strip() != "":
                raise DSLError("unexpected characters after closing quote", line)
            return "".join(out)
        if char == "\\":
            index += 1
            if index >= len(text):
                break
            esc = text[index]
            if esc == "u":
                hex_digits = text[index + 1 : index + 5]
                if len(hex_digits) != 4 or not all(c in "0123456789abcdefABCDEF" for c in hex_digits):
                    raise DSLError("invalid \\u escape in double-quoted string", line)
                out.append(chr(int(hex_digits, 16)))
                index += 5
                continue
            if esc not in escapes:
                raise DSLError(f"unknown escape \\{esc} in double-quoted string", line)
            out.append(escapes[esc])
            index += 1
            continue
        out.append(char)
        index += 1
    raise DSLError("unterminated double-quoted string", line)


def _parse_single_quoted(text: str, line: int) -> str:
    out: list[str] = []
    index = 1
    while index < len(text):
        char = text[index]
        if char == "'":
            if index + 1 < len(text) and text[index + 1] == "'":
                out.append("'")
                index += 2
                continue
            if text[index + 1 :].strip() != "":
                raise DSLError("unexpected characters after closing quote", line)
            return "".join(out)
        out.append(char)
        index += 1
    raise DSLError("unterminated single-quoted string", line)


def _split_flow_items(inner: str, line: int) -> list[str]:
    items: list[str] = []
    depth = 0
    in_single = False
    in_double = False
    escaped = False
    start = 0
    for index, char in enumerate(inner):
        if in_double:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_double = False
            continue
        if in_single:
            if char == "'":
                in_single = False
            continue
        if char == '"':
            in_double = True
        elif char == "'":
            in_single = True
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
        elif char == "," and depth == 0:
            items.append(inner[start:index])
            start = index + 1
    if in_single or in_double:
        raise DSLError("unterminated quote in flow sequence", line)
    tail = inner[start:]
    if tail.strip() != "" or items:
        items.append(tail)
    return [item.strip() for item in items]


def _parse_scalar(text: str, line: int) -> object:
    text = text.strip()
    if text == "":
        return None
    if text.startswith("["):
        if not text.endswith("]"):
            raise DSLError("flow sequence must end with ']' on the same line", line)
        inner = text[1:-1].strip()
        result = ParsedList()
        result.line = line
        if inner == "":
            return result
        for item in _split_flow_items(inner, line):
            if item.startswith("[") or item.startswith("{"):
                raise DSLError("nested flow collections are not supported", line)
            result.append(_parse_scalar(item, line))
        return result
    if text.startswith("{"):
        raise DSLError("flow mappings '{...}' are not supported; use indentation", line)
    if text[0] in "|>":
        raise DSLError("block scalars ('|' and '>') are not supported", line)
    if text.startswith('"'):
        return _parse_double_quoted(text, line)
    if text.startswith("'"):
        return _parse_single_quoted(text, line)
    if text in _NULL_WORDS:
        return None
    if text in _TRUE_WORDS:
        return True
    if text in _FALSE_WORDS:
        return False
    if _INT_RE.match(text):
        return int(text)
    if _FLOAT_RE.match(text) and ("." in text or "e" in text or "E" in text):
        return float(text)
    return text


# --------------------------------------------------------------------------
# Block structure parsing
# --------------------------------------------------------------------------

def _is_sequence_item(content: str) -> bool:
    return content == "-" or content.startswith("- ")


def _split_key(content: str, line: int) -> tuple[str, str] | None:
    """Split 'key: rest'; return None when the line is not a mapping entry."""
    in_single = False
    in_double = False
    for index, char in enumerate(content):
        if in_double:
            if char == '"':
                in_double = False
            continue
        if in_single:
            if char == "'":
                in_single = False
            continue
        if char == '"':
            in_double = True
        elif char == "'":
            in_single = True
        elif char == ":" and (index + 1 == len(content) or content[index + 1] == " "):
            key_text = content[:index].strip()
            if key_text == "":
                raise DSLError("mapping key must not be empty", line)
            if key_text.startswith(('"', "'")):
                key = _parse_scalar(key_text, line)
                if not isinstance(key, str):
                    raise DSLError("mapping key must be a string", line)
            else:
                key = key_text
            return key, content[index + 1 :].strip()
    return None


def _parse_block(lines: list[_Line], index: int, indent: int) -> tuple[object, int]:
    if index >= len(lines):
        raise DSLError("unexpected end of document", lines[-1].number if lines else 1)
    first = lines[index]
    if first.indent != indent:
        raise DSLError(
            f"inconsistent indentation: expected {indent} spaces, found {first.indent}",
            first.number,
        )
    if _is_sequence_item(first.content):
        return _parse_sequence(lines, index, indent)
    return _parse_mapping(lines, index, indent)


def _parse_mapping(lines: list[_Line], index: int, indent: int) -> tuple[ParsedMap, int]:
    result = ParsedMap()
    result.line = lines[index].number
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise DSLError(
                f"inconsistent indentation: expected {indent} spaces, found {line.indent}",
                line.number,
            )
        if _is_sequence_item(line.content):
            raise DSLError("sequence item '-' inside a mapping block", line.number)
        split = _split_key(line.content, line.number)
        if split is None:
            raise DSLError("expected 'key: value' mapping entry", line.number)
        key, rest = split
        if key in result:
            raise DSLError(f"duplicate key {key!r} in mapping", line.number)
        result.key_lines[key] = line.number
        index += 1
        if rest != "":
            result[key] = _parse_scalar(rest, line.number)
        elif index < len(lines) and lines[index].indent > indent:
            result[key], index = _parse_block(lines, index, lines[index].indent)
        else:
            result[key] = None
    return result, index


def _parse_sequence(lines: list[_Line], index: int, indent: int) -> tuple[ParsedList, int]:
    result = ParsedList()
    result.line = lines[index].number
    item_column = indent + 2
    while index < len(lines):
        line = lines[index]
        if line.indent < indent:
            break
        if line.indent > indent:
            raise DSLError(
                f"inconsistent indentation: expected {indent} spaces, found {line.indent}",
                line.number,
            )
        if not _is_sequence_item(line.content):
            break
        item_text = "" if line.content == "-" else line.content[2:].strip()
        if item_text == "":
            index += 1
            if index < len(lines) and lines[index].indent > indent:
                value, index = _parse_block(lines, index, lines[index].indent)
                result.append(value)
            else:
                result.append(None)
            continue
        if _split_key(item_text, line.number) is not None:
            # '- key: value' starts a mapping whose keys align at item_column.
            lines[index] = _Line(line.number, item_column, item_text)
            value, index = _parse_mapping(lines, index, item_column)
            result.append(value)
            continue
        result.append(_parse_scalar(item_text, line.number))
        index += 1
        if index < len(lines) and lines[index].indent > indent:
            raise DSLError(
                "unexpected indentation after a scalar sequence item",
                lines[index].number,
            )
    return result, index


def parse_yaml(text: str) -> object:
    """Parse the supported YAML subset into Python values.

    Mappings become :class:`ParsedMap` (a ``dict`` with ``.line`` and
    ``.key_lines``), sequences become :class:`ParsedList`. Raises
    :class:`DSLError` with a line number on any malformed input.
    """
    lines = _lex(text)
    if not lines:
        raise DSLError("empty document", 1)
    value, index = _parse_block(lines, 0, lines[0].indent)
    if index < len(lines):
        raise DSLError("unexpected content after end of block", lines[index].number)
    return value


# --------------------------------------------------------------------------
# Compilation to rule objects
# --------------------------------------------------------------------------

_NORMALIZERS: dict[str, tuple[Callable[[str], str], str]] = {
    "strip_lower": (strip_lower, "trimmed lowercase"),
    "date": (normalize_date, "ISO date YYYY-MM-DD"),
    "strip": (lambda text: text.strip(), "trimmed"),
    "lower": (lambda text: text.lower(), "lowercase"),
    "upper": (lambda text: text.upper(), "uppercase"),
}

_NUMERIC_RELATIONS: dict[str, Callable[[float, float], bool]] = {
    "le": lambda a, b: a <= b,
    "lt": lambda a, b: a < b,
    "ge": lambda a, b: a >= b,
    "gt": lambda a, b: a > b,
    "eq": lambda a, b: a == b,
    "ne": lambda a, b: a != b,
}

_RULE_KEYS: dict[str, set[str]] = {
    "not_null": {"type", "field", "id"},
    "unique": {"type", "field", "fields", "id"},
    "range": {"type", "field", "min", "max", "id"},
    "enum": {"type", "field", "allowed", "id"},
    "regex": {"type", "field", "pattern", "id"},
    "format": {"type", "field", "normalizer", "description", "id"},
    "cross_field": {
        "type", "relation", "left", "right", "when_field", "when_value",
        "then_field", "id",
    },
}


def _key_line(node: ParsedMap, key: str) -> int | None:
    return node.key_lines.get(key, node.line)


def _require(node: ParsedMap, key: str, rule_type: str) -> object:
    if key not in node or node[key] is None:
        raise DSLError(
            f"rule of type {rule_type!r} requires key {key!r}", node.line
        )
    return node[key]


def _require_string(node: ParsedMap, key: str, rule_type: str) -> str:
    value = _require(node, key, rule_type)
    if not isinstance(value, str) or value == "":
        raise DSLError(
            f"key {key!r} of rule type {rule_type!r} must be a non-empty string",
            _key_line(node, key),
        )
    return value


def _optional_id(node: ParsedMap, rule_type: str) -> str | None:
    if "id" not in node or node["id"] is None:
        return None
    return _require_string(node, "id", rule_type)


def _compile_rule(node: object, position: int) -> Rule:
    if not isinstance(node, ParsedMap):
        line = node.line if isinstance(node, ParsedList) else None
        raise DSLError(f"rules[{position}] must be a mapping with a 'type' key", line)
    rule_type = _require(node, "type", "<unknown>")
    if not isinstance(rule_type, str):
        raise DSLError("rule 'type' must be a string", _key_line(node, "type"))
    if rule_type not in _RULE_KEYS:
        raise DSLError(
            f"unknown rule type {rule_type!r}; expected one of {sorted(_RULE_KEYS)}",
            _key_line(node, "type"),
        )
    unknown = set(node) - _RULE_KEYS[rule_type]
    if unknown:
        bad = sorted(unknown)[0]
        raise DSLError(
            f"unknown key {bad!r} for rule type {rule_type!r}", _key_line(node, bad)
        )
    rule_id = _optional_id(node, rule_type)

    if rule_type == "not_null":
        return NotNullRule(_require_string(node, "field", rule_type), rule_id)

    if rule_type == "unique":
        has_field = "field" in node and node["field"] is not None
        has_fields = "fields" in node and node["fields"] is not None
        if has_field == has_fields:
            raise DSLError(
                "unique rule requires exactly one of 'field' or 'fields'", node.line
            )
        if has_field:
            return UniqueRule(_require_string(node, "field", rule_type), rule_id)
        fields = node["fields"]
        if not isinstance(fields, list) or not fields or not all(
            isinstance(f, str) and f for f in fields
        ):
            raise DSLError(
                "'fields' must be a non-empty list of field names",
                _key_line(node, "fields"),
            )
        return UniqueRule(list(fields), rule_id)

    if rule_type == "range":
        field = _require_string(node, "field", rule_type)
        minimum = node.get("min")
        maximum = node.get("max")
        if minimum is None and maximum is None:
            raise DSLError("range rule requires 'min' and/or 'max'", node.line)
        for key, bound in (("min", minimum), ("max", maximum)):
            if bound is not None and (
                isinstance(bound, bool) or not isinstance(bound, (int, float))
            ):
                raise DSLError(
                    f"range {key!r} must be a number", _key_line(node, key)
                )
        if minimum is not None and maximum is not None and minimum > maximum:
            raise DSLError(
                f"range min {minimum} is greater than max {maximum}",
                _key_line(node, "min"),
            )
        return RangeRule(field, minimum, maximum, rule_id)

    if rule_type == "enum":
        field = _require_string(node, "field", rule_type)
        allowed = _require(node, "allowed", rule_type)
        if not isinstance(allowed, list) or not allowed:
            raise DSLError(
                "'allowed' must be a non-empty list", _key_line(node, "allowed")
            )
        for value in allowed:
            if isinstance(value, (list, dict)):
                raise DSLError(
                    "'allowed' entries must be scalars", _key_line(node, "allowed")
                )
        return EnumRule(field, list(allowed), rule_id)

    if rule_type == "regex":
        field = _require_string(node, "field", rule_type)
        pattern = _require_string(node, "pattern", rule_type)
        try:
            re.compile(pattern)
        except re.error as error:
            raise DSLError(
                f"invalid regular expression: {error}", _key_line(node, "pattern")
            ) from error
        return RegexRule(field, pattern, rule_id)

    if rule_type == "format":
        field = _require_string(node, "field", rule_type)
        name = _require_string(node, "normalizer", rule_type)
        if name not in _NORMALIZERS:
            raise DSLError(
                f"unknown normalizer {name!r}; expected one of {sorted(_NORMALIZERS)}",
                _key_line(node, "normalizer"),
            )
        normalizer, default_description = _NORMALIZERS[name]
        description = node.get("description")
        if description is not None and not isinstance(description, str):
            raise DSLError(
                "'description' must be a string", _key_line(node, "description")
            )
        return FormatRule(field, normalizer, description or default_description, rule_id)

    # cross_field
    relation = _require_string(node, "relation", rule_type)
    if relation == "implies_not_null":
        when_field = _require_string(node, "when_field", rule_type)
        then_field = _require_string(node, "then_field", rule_type)
        if "when_value" not in node:
            raise DSLError(
                "cross_field relation 'implies_not_null' requires 'when_value'",
                node.line,
            )
        rule = implies_not_null(when_field, node["when_value"], then_field)
        if rule_id is not None:
            rule.rule_id = rule_id
        return rule
    if relation not in _NUMERIC_RELATIONS:
        raise DSLError(
            f"unknown cross_field relation {relation!r}; expected one of "
            f"{sorted(_NUMERIC_RELATIONS)} or 'implies_not_null'",
            _key_line(node, "relation"),
        )
    left = _require_string(node, "left", rule_type)
    right = _require_string(node, "right", rule_type)
    if relation == "le":
        return numeric_le(left, right, rule_id)
    compare = _NUMERIC_RELATIONS[relation]
    symbols = {"lt": "<", "ge": ">=", "gt": ">", "eq": "==", "ne": "!="}

    def predicate(row, l=left, r=right, cmp=compare) -> bool:
        # Non-numeric values are inconsistent, mirroring numeric_le.
        try:
            return cmp(float(str(row[l]).strip()), float(str(row[r]).strip()))
        except (TypeError, ValueError):
            return False

    return CrossFieldRule(
        rule_id or f"{relation}:{left}{symbols[relation]}{right}",
        (left, right),
        predicate,
        f"{left} must be {symbols[relation]} {right}",
    )


def compile_rules(document: object) -> tuple[list[Rule], dict[str, float] | None]:
    """Compile a parsed DSL document into (rules, weights-or-None)."""
    if not isinstance(document, ParsedMap):
        raise DSLError("top level of a rule file must be a mapping", 1)
    unknown = set(document) - {"rules", "weights"}
    if unknown:
        bad = sorted(unknown)[0]
        raise DSLError(
            f"unknown top-level key {bad!r}; expected 'rules' and optional 'weights'",
            _key_line(document, bad),
        )
    if "rules" not in document:
        raise DSLError("rule file requires a top-level 'rules' list", document.line)
    raw_rules = document["rules"]
    if not isinstance(raw_rules, list) or not raw_rules:
        raise DSLError(
            "'rules' must be a non-empty list", _key_line(document, "rules")
        )
    rules = [_compile_rule(node, index) for index, node in enumerate(raw_rules)]
    seen_ids: set[str] = set()
    for rule in rules:
        if rule.rule_id in seen_ids:
            raise DSLError(f"duplicate rule id {rule.rule_id!r}", document.line)
        seen_ids.add(rule.rule_id)

    weights: dict[str, float] | None = None
    if "weights" in document and document["weights"] is not None:
        raw_weights = document["weights"]
        if not isinstance(raw_weights, ParsedMap):
            raise DSLError(
                "'weights' must be a mapping of dimension to number",
                _key_line(document, "weights"),
            )
        weights = {}
        for dimension, value in raw_weights.items():
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise DSLError(
                    f"weight for {dimension!r} must be a number",
                    _key_line(raw_weights, dimension),
                )
            weights[dimension] = float(value)
        try:
            normalize_weights(weights)
        except ValueError as error:
            raise DSLError(str(error), _key_line(document, "weights")) from error
    return rules, weights


def load_rules(text: str) -> list[Rule]:
    """Parse and compile DSL text into rule objects (weights ignored)."""
    rules, _ = compile_rules(parse_yaml(text))
    return rules


def load_rules_file(path: str | Path, encoding: str = "utf-8") -> list[Rule]:
    return load_rules(Path(path).read_text(encoding=encoding))


def load_checker(text: str):
    """Parse DSL text into a ready :class:`QualityChecker` (with weights)."""
    from .engine import QualityChecker

    rules, weights = compile_rules(parse_yaml(text))
    return QualityChecker(rules, weights=weights)


def load_checker_file(path: str | Path, encoding: str = "utf-8"):
    return load_checker(Path(path).read_text(encoding=encoding))
