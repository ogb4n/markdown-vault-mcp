"""JsonLogic evaluation, with the `glob` and `regexp` operators of Obsidian's Local REST API.

Written by hand: the language is a few dozen operators, and the Python packages for it are
unmaintained. Semantics follow json-logic-js, the implementation Obsidian runs, including its
JavaScript truthiness; `regexp` uses Python's `re`, close to but not exactly JavaScript's.
"""

from __future__ import annotations

from collections.abc import Callable
from fnmatch import fnmatchcase
from functools import reduce
import math
import re
from typing import Any


class JsonLogicError(ValueError):
    """The rule is not valid JsonLogic."""


def truthy(value: Any) -> bool:
    if isinstance(value, list):
        return len(value) > 0
    if isinstance(value, dict):
        return True
    if isinstance(value, float) and math.isnan(value):
        return False
    return bool(value)


def apply(rule: Any, data: Any = None) -> Any:
    if isinstance(rule, list):
        return [apply(item, data) for item in rule]
    if not _is_operation(rule):
        return rule
    operator, raw = next(iter(rule.items()))
    arguments = raw if isinstance(raw, list) else [raw]
    if operator in _LAZY:
        return _LAZY[operator](arguments, data)
    if operator not in _EAGER:
        raise JsonLogicError(f"Unrecognized operation {operator}")
    return _EAGER[operator](*(apply(argument, data) for argument in arguments))


def _is_operation(rule: Any) -> bool:
    return isinstance(rule, dict) and len(rule) == 1 and isinstance(next(iter(rule)), str)


def _var(data: Any, path: Any = "", default: Any = None) -> Any:
    if path is None or path == "" or path == []:
        return data
    current = data
    for key in str(path).split("."):
        if isinstance(current, dict) and key in current:
            current = current[key]
        elif isinstance(current, list) and key.lstrip("-").isdigit() and -len(current) <= int(key) < len(current):
            current = current[int(key)]
        else:
            return default
    return current


def _missing(data: Any, *keys: Any) -> list[Any]:
    names = keys[0] if len(keys) == 1 and isinstance(keys[0], list) else list(keys)
    absent = object()
    return [name for name in names if _var(data, name, absent) in (absent, None, "")]


def _number(value: Any) -> float:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return 0.0
    if isinstance(value, str):
        try:
            return float(value.strip()) if value.strip() else 0.0
        except ValueError:
            return math.nan
    if isinstance(value, list) and len(value) <= 1:
        return _number(value[0]) if value else 0.0
    return math.nan


def _plain(value: float) -> int | float:
    return int(value) if value.is_integer() else value


def _loose_equal(left: Any, right: Any) -> bool:
    if left is None or right is None:
        return left is None and right is None
    if type(left) is type(right) or (isinstance(left, (int, float)) and isinstance(right, (int, float))
                                      and not isinstance(left, bool) and not isinstance(right, bool)):
        return left == right
    left_object, right_object = isinstance(left, (list, dict)), isinstance(right, (list, dict))
    if left_object and right_object:
        return left is right
    if left_object or right_object:
        # JavaScript turns the object into its string form, then compares again.
        return _loose_equal(_text(left) if left_object else left, _text(right) if right_object else right)
    if isinstance(left, str) and isinstance(right, str):
        return left == right
    return _number(left) == _number(right)


def _strict_equal(left: Any, right: Any) -> bool:
    if isinstance(left, bool) or isinstance(right, bool):
        return type(left) is type(right) and left == right
    if isinstance(left, (int, float)) and isinstance(right, (int, float)):
        return left == right
    return type(left) is type(right) and left == right


def _compare(left: Any, right: Any) -> float | None:
    """Negative, zero or positive like JavaScript's relational operators; None when they are all false."""
    if isinstance(left, str) and isinstance(right, str):
        return (left > right) - (left < right)
    a, b = _number(left), _number(right)
    if math.isnan(a) or math.isnan(b):
        return None
    return a - b


def _less(*values: Any) -> bool:
    return all((order := _compare(a, b)) is not None and order < 0 for a, b in zip(values, values[1:]))


def _less_equal(*values: Any) -> bool:
    return all((order := _compare(a, b)) is not None and order <= 0 for a, b in zip(values, values[1:]))


def _text(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return str(_plain(value)) if not math.isnan(value) else "NaN"
    if isinstance(value, list):
        return ",".join("" if item is None else _text(item) for item in value)
    if isinstance(value, dict):
        return "[object Object]"
    return str(value)


def _in(needle: Any, haystack: Any) -> bool:
    if isinstance(haystack, str):
        return _text(needle) in haystack
    if isinstance(haystack, list):
        return any(_strict_equal(needle, item) for item in haystack)
    return False


def _substr(source: Any, start: Any, length: Any = None) -> str:
    text = _text(source)
    begin = int(_number(start))
    if begin < 0:
        begin = max(0, len(text) + begin)
    if length is None:
        return text[begin:]
    size = int(_number(length))
    return text[begin:begin + size] if size >= 0 else text[begin:len(text) + size]


def _minus(left: Any, right: Any = None) -> int | float:
    return _plain(-_number(left)) if right is None else _plain(_number(left) - _number(right))


def _divide(left: Any, right: Any) -> int | float:
    a, b = _number(left), _number(right)
    if b == 0:
        return math.nan if a == 0 or math.isnan(a) else math.copysign(math.inf, a)
    return _plain(a / b)


def _modulo(left: Any, right: Any) -> int | float:
    a, b = _number(left), _number(right)
    return math.nan if b == 0 else _plain(math.fmod(a, b))


def _merge(*values: Any) -> list[Any]:
    return [item for value in values for item in (value if isinstance(value, list) else [value])]


def _glob(pattern: Any, value: Any) -> bool:
    return isinstance(pattern, str) and isinstance(value, str) and fnmatchcase(value, pattern)


def _regexp(pattern: Any, value: Any) -> bool:
    if not isinstance(pattern, str) or not isinstance(value, str):
        return False
    try:
        return re.search(pattern, value) is not None
    except re.error as error:
        raise JsonLogicError(f"Invalid regular expression {pattern!r}: {error}") from error


def _if(arguments: list[Any], data: Any) -> Any:
    for index in range(0, len(arguments) - 1, 2):
        if truthy(apply(arguments[index], data)):
            return apply(arguments[index + 1], data)
    return apply(arguments[-1], data) if len(arguments) % 2 == 1 else None


def _and(arguments: list[Any], data: Any) -> Any:
    value: Any = None
    for argument in arguments:
        value = apply(argument, data)
        if not truthy(value):
            return value
    return value


def _or(arguments: list[Any], data: Any) -> Any:
    value: Any = None
    for argument in arguments:
        value = apply(argument, data)
        if truthy(value):
            return value
    return value


def _items(arguments: list[Any], data: Any) -> list[Any]:
    scope = apply(arguments[0], data) if arguments else None
    return scope if isinstance(scope, list) else []


def _map(arguments: list[Any], data: Any) -> list[Any]:
    return [apply(arguments[1], item) for item in _items(arguments, data)]


def _filter(arguments: list[Any], data: Any) -> list[Any]:
    return [item for item in _items(arguments, data) if truthy(apply(arguments[1], item))]


def _reduce(arguments: list[Any], data: Any) -> Any:
    initial = apply(arguments[2], data) if len(arguments) > 2 else None
    return reduce(lambda accumulator, item: apply(arguments[1], {"current": item, "accumulator": accumulator}),
                  _items(arguments, data), initial)


def _all(arguments: list[Any], data: Any) -> bool:
    items = _items(arguments, data)
    return bool(items) and all(truthy(apply(arguments[1], item)) for item in items)


def _some(arguments: list[Any], data: Any) -> bool:
    return any(truthy(apply(arguments[1], item)) for item in _items(arguments, data))


def _none(arguments: list[Any], data: Any) -> bool:
    return not _some(arguments, data)


def _with_data(operation: Callable[..., Any]) -> Callable[[list[Any], Any], Any]:
    return lambda arguments, data: operation(data, *(apply(argument, data) for argument in arguments))


def _missing_some(data: Any, needed: Any, keys: Any) -> list[Any]:
    names = keys if isinstance(keys, list) else []
    absent = _missing(data, names)
    return [] if len(names) - len(absent) >= _number(needed) else absent


_LAZY: dict[str, Callable[[list[Any], Any], Any]] = {
    "if": _if, "?:": _if, "and": _and, "or": _or,
    "map": _map, "filter": _filter, "reduce": _reduce, "all": _all, "some": _some, "none": _none,
    "var": _with_data(_var), "missing": _with_data(_missing), "missing_some": _with_data(_missing_some),
}

_EAGER: dict[str, Callable[..., Any]] = {
    "==": _loose_equal,
    "!=": lambda a, b: not _loose_equal(a, b),
    "===": _strict_equal,
    "!==": lambda a, b: not _strict_equal(a, b),
    "!": lambda a=None, *_: not truthy(a),
    "!!": lambda a=None, *_: truthy(a),
    "<": _less,
    "<=": _less_equal,
    ">": lambda a, b: _less(b, a),
    ">=": lambda a, b: _less_equal(b, a),
    "max": lambda *values: _plain(max(_number(value) for value in values)) if values else None,
    "min": lambda *values: _plain(min(_number(value) for value in values)) if values else None,
    "+": lambda *values: _plain(sum(_number(value) for value in values)),
    "*": lambda *values: _plain(reduce(lambda a, b: a * b, (_number(value) for value in values), 1.0)),
    "-": _minus,
    "/": _divide,
    "%": _modulo,
    "in": _in,
    # json-logic-js joins its arguments, and Array.join writes null as nothing.
    "cat": lambda *values: "".join("" if value is None else _text(value) for value in values),
    "substr": _substr,
    "merge": _merge,
    "log": lambda value=None, *_: value,
    "glob": _glob,
    "regexp": _regexp,
}
