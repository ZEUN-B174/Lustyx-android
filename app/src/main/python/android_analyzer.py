"""Static analyzer and syntax checker for Lustyx-android.

Mirrors the upstream Lustyx VS Code / web playground analyzer rules
(ZEUN-B174/Lustyx `lustyx-vscode/analyzer.js`, `src/lexer.js`, `src/calls.js`,
and `languageData.js`) while delegating authoritative parsing to
`lustyx.parser.Parser` and keeping `lustyx/*.py` untouched for sync safety.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional

from lustyx.ast_nodes import (
    AssignStmt,
    BegPunishStmt,
    BinaryExpr,
    CallExpr,
    CaressStmt,
    ClimaxStmt,
    CompoundAssignStmt,
    ContractDecl,
    DeeperStmt,
    DictExpr,
    ExprStmt,
    FantasyStmt,
    FitsExpr,
    ForeplayStmt,
    FromInviteStmt,
    IndexExpr,
    InviteStmt,
    KeywordArg,
    ListExpr,
    LiteralExpr,
    LockedDeclStmt,
    MemberExpr,
    MoanStringExpr,
    OneNightExpr,
    PositionDecl,
    PostfixMutateStmt,
    ProbeStmt,
    PunishClause,
    RangeExpr,
    RoleDecl,
    RoleFieldDecl,
    RoleMethodDecl,
    SafewordStmt,
    SceneBranch,
    SpankStmt,
    TernaryExpr,
    ThrustStmt,
    UnaryExpr,
    VarDeclStmt,
    VarExpr,
)
from lustyx.containers import LustBuiltin, ParamSpec
from lustyx.errors import (
    BUILTIN_TYPE_NAMES,
    RESERVED_GLOBAL_TYPE_NAMES,
    RUNTIME_ERROR_TYPES,
    LustSyntaxError,
    OverstimulatedError,
)
from lustyx.i18n import msg, normalize_lang, use_lang
from lustyx.interpreter import Interpreter
from lustyx.lexer import (
    KEYWORDS,
    MAX_INT_LITERAL_BITS,
    MAX_SYNTAX_DEPTH,
    MULTI_OPS,
    SINGLE_OPS,
    _SIMPLE_ESCAPES,
    _is_ascii_digit,
    _scan_block_comment_end,
    _scan_moan_expr_end,
)
from lustyx.parser import Parser
from lustyx.spec import ALL_BUILTINS, ALL_ERROR_NAMES, ALL_KEYWORDS


# =============================================================================
# 1. SSOT Metadata & Upstream-Aligned Diagnostic Tables
# =============================================================================

_KEYWORD_SET: frozenset[str] = frozenset(ALL_KEYWORDS)
_ALL_BUILTIN_SET: frozenset[str] = frozenset(ALL_BUILTINS)
_BUILTIN_TYPE_SET: frozenset[str] = frozenset(BUILTIN_TYPE_NAMES)
_ALL_ERROR_SET: frozenset[str] = frozenset(ALL_ERROR_NAMES)
_KNOWN_GLOBALS: frozenset[str] = _ALL_BUILTIN_SET | _BUILTIN_TYPE_SET | _ALL_ERROR_SET

_CAST_TYPE_NAMES: frozenset[str] = frozenset({"Number", "String", "Bool", "List", "Dict"})
_NON_CALLABLE_BUILTIN_TYPES: frozenset[str] = frozenset(
    {
        "Dry",
        "Harem",
        "Pose",
        "Role",
        "Contract",
        "Scar",
        "Module",
        "Cuffs",
        "Partner",
        "Orgy",
        "Type",
        "ErrorType",
    }
)
_STDLIB_CONSTANTS: frozenset[tuple[str, str]] = frozenset(
    {
        ("std/pleasure", "PI"),
        ("std/pleasure", "E"),
        ("std/pleasure", "PHI"),
    }
)


@dataclass(slots=True)
class _CallSpec:
    label: str
    params: tuple[tuple[str, bool, bool], ...]  # (name, has_default, pos_only)
    min_pos: int
    max_pos: Optional[int]  # None == unlimited
    allow_kw: bool = True
    allow_any_kw: bool = False
    non_callable: bool = False
    non_callable_msg_ko: str = ""
    non_callable_msg_en: str = ""


def _fixed_spec(
    label: str,
    params: list[tuple[str, bool, bool]],
    *,
    allow_kw: bool = True,
) -> _CallSpec:
    min_pos = sum(1 for _, has_def, _ in params if not has_def)
    return _CallSpec(
        label=label,
        params=tuple(params),
        min_pos=min_pos,
        max_pos=len(params),
        allow_kw=allow_kw,
    )


def _var_spec(
    label: str,
    min_pos: int,
    max_pos: Optional[int] = None,
    *,
    allow_kw: bool = False,
    allow_any_kw: bool = False,
) -> _CallSpec:
    return _CallSpec(
        label=label,
        params=(),
        min_pos=min_pos,
        max_pos=max_pos,
        allow_kw=allow_kw,
        allow_any_kw=allow_any_kw,
    )


def _non_callable_spec(label: str, ko: str, en: str) -> _CallSpec:
    return _CallSpec(
        label=label,
        params=(),
        min_pos=0,
        max_pos=0,
        allow_kw=False,
        non_callable=True,
        non_callable_msg_ko=ko,
        non_callable_msg_en=en,
    )


# Matches upstream lustyx-vscode/src/calls.js and lustyx/interpreter.py
_BUILTIN_CALL_SPECS: dict[str, _CallSpec] = {
    "moan": _var_spec("moan", 0, None),
    "whimper": _var_spec("whimper", 0, None),
    "whisper": _var_spec("whisper", 0, None),
    "swallow": _fixed_spec("swallow", [("prompt", True, False)]),
    "refractory": _fixed_spec("refractory", [("ms", False, False)]),
    "taste": _fixed_spec("taste", [("value", False, False)]),
    "harem": _fixed_spec("harem", [("items", True, False)]),
    "swear": _fixed_spec("swear", [("cond", False, False), ("message", True, False)]),
    "cuffs": _fixed_spec("cuffs", []),
    "partner": _var_spec("partner", 1, None, allow_kw=True, allow_any_kw=True),
    "orgy": _fixed_spec("orgy", [("n_or_names", True, False)]),
}

_STDLIB_CACHE: Optional[dict[str, dict[str, Optional[_CallSpec]]]] = None


def _get_stdlib_modules() -> dict[str, dict[str, Optional[_CallSpec]]]:
    """Discover stdlib module exports directly from lustyx.interpreter (SSOT)."""
    global _STDLIB_CACHE
    if _STDLIB_CACHE is not None:
        return _STDLIB_CACHE

    import inspect

    interp = Interpreter()
    result: dict[str, dict[str, Optional[_CallSpec]]] = {}

    overrides: dict[tuple[str, str], _CallSpec] = {
        ("std/pleasure", "smooth"): _fixed_spec(
            "pleasure.smooth", [("x", False, False), ("digits", True, True)]
        ),
        ("std/pleasure", "bottom"): _var_spec("pleasure.bottom", 1, None),
        ("std/pleasure", "peak"): _var_spec("pleasure.peak", 1, None),
        ("std/afterglow", "pulse"): _fixed_spec("afterglow.pulse", []),
    }

    for mod_path, mod in interp._module_cache.items():
        alias = mod_path.split("/")[-1]
        members: dict[str, Optional[_CallSpec]] = {}
        for name, val in mod.exports.items():
            ov = overrides.get((mod_path, name))
            if ov is not None:
                members[name] = ov
                continue
            label = f"{alias}.{name}"
            if (mod_path, name) in _STDLIB_CONSTANTS or not isinstance(val, LustBuiltin):
                members[name] = _non_callable_spec(
                    label,
                    f"LustTypeError: '{label}' 상수는 호출할 수 없습니다.",
                    f"LustTypeError: Constant '{label}' is not callable.",
                )
                continue
            try:
                sig = inspect.signature(val.fn)
            except (TypeError, ValueError):
                members[name] = None
                continue
            params: list[tuple[str, bool, bool]] = []
            has_varargs = False
            has_varkw = False
            for p in sig.parameters.values():
                if p.kind == inspect.Parameter.VAR_POSITIONAL:
                    has_varargs = True
                    continue
                if p.kind == inspect.Parameter.VAR_KEYWORD:
                    has_varkw = True
                    continue
                has_def = p.default is not inspect.Parameter.empty
                pos_only = p.kind == inspect.Parameter.POSITIONAL_ONLY
                params.append((p.name, has_def, pos_only))
            if has_varargs:
                min_pos = sum(1 for _, has_def, _ in params if not has_def)
                members[name] = _var_spec(
                    label, min_pos, None, allow_kw=has_varkw, allow_any_kw=has_varkw
                )
            else:
                members[name] = _fixed_spec(label, params)
        result[mod_path] = members

    _STDLIB_CACHE = result
    return result


_FOREIGN_STMT_MAP: dict[str, tuple[str, str, str]] = {
    "def": ("pose", "'def' 대신 'pose'로 함수를 선언하세요.", "Use 'pose' instead of 'def' to declare a function."),
    "function": ("pose", "'function' 대신 'pose'로 함수를 선언하세요.", "Use 'function' instead of 'pose' to declare a function."),
    "let": ("touch", "'let' 대신 'touch'로 변수를 선언하세요.", "Use 'touch' instead of 'let' to declare a variable."),
    "var": ("touch", "'var' 대신 'touch'로 변수를 선언하세요.", "Use 'touch' instead of 'var' to declare a variable."),
    "const": ("chastity", "'const' 대신 'chastity'로 상수를 선언하세요.", "Use 'chastity' instead of 'const' to declare a constant."),
    "if": ("probe", "'if' 대신 'probe'를 사용하세요.", "Use 'probe' instead of 'if'."),
    "elif": ("deny probe", "'elif' 대신 'deny probe'를 사용하세요.", "Use 'deny probe' instead of 'elif'."),
    "else": ("deny", "'else' 대신 'deny'를 사용하세요.", "Use 'deny' instead of 'else'."),
    "while": ("thrust", "'while' 대신 'thrust'를 사용하세요.", "Use 'thrust' instead of 'while'."),
    "for": ("caress", "'for' 대신 'caress'를 사용하세요.", "Use 'caress' instead of 'for'."),
    "return": ("climax", "'return' 대신 'climax'를 사용하세요.", "Use 'climax' instead of 'return'."),
    "break": ("safeword", "'break' 대신 'safeword'를 사용하세요.", "Use 'safeword' instead of 'break'."),
    "continue": ("deeper", "'continue' 대신 'deeper'를 사용하세요.", "Use 'deeper' instead of 'continue'."),
    "try": ("beg", "'try' 대신 'beg'를 사용하세요.", "Use 'beg' instead of 'try'."),
    "catch": ("punish", "'catch' 대신 'punish'를 사용하세요.", "Use 'punish' instead of 'catch'."),
    "except": ("punish", "'except' 대신 'punish'를 사용하세요.", "Use 'punish' instead of 'except'."),
    "finally": ("soothe", "'finally' 대신 'soothe'를 사용하세요.", "Use 'soothe' instead of 'finally'."),
    "throw": ("spank", "'throw' 대신 'spank'를 사용하세요.", "Use 'spank' instead of 'throw'."),
    "raise": ("spank", "'raise' 대신 'spank'를 사용하세요.", "Use 'spank' instead of 'raise'."),
    "class": ("role", "'class' 대신 'role' (또는 상속 부모는 'dom role')을 사용하세요.", "Use 'role' (or 'dom role' for an inheritable base class) instead of 'class'."),
    "extends": ("sub", "'extends' 대신 'sub'를 사용하세요.", "Use 'sub' instead of 'extends'."),
    "implements": ("binds", "'implements' 대신 'binds'를 사용하세요.", "Use 'binds' instead of 'implements'."),
    "interface": ("contract", "'interface' 대신 'contract'를 사용하세요.", "Use 'contract' instead of 'interface'."),
    "public": ("exposed", "'public' 대신 'exposed'를 사용하세요.", "Use 'exposed' instead of 'public'."),
    "private": ("locked", "'private' 대신 'locked'를 사용하세요.", "Use 'locked' instead of 'private'."),
    "protected": ("intimate", "'protected' 대신 'intimate'를 사용하세요.", "Use 'intimate' instead of 'protected'."),
    "static": ("freeuse", "'static' 대신 'freeuse'를 사용하세요.", "Use 'freeuse' instead of 'static'."),
    "override": ("obey", "'override' 대신 'obey'를 사용하세요.", "Use 'obey' instead of 'override'."),
}

_FOREIGN_EXPR_MAP: dict[str, tuple[str, str, str]] = {
    "this": ("self", "'this' 대신 'self'를 사용하세요.", "Use 'self' instead of 'this'."),
    "super": ("master", "'super' 대신 'master'를 사용하세요.", "Use 'master' instead of 'super'."),
    "true": ("hard", "'true' 대신 'hard'를 사용하세요.", "Use 'hard' instead of 'true'."),
    "True": ("hard", "'True' 대신 'hard'를 사용하세요.", "Use 'hard' instead of 'True'."),
    "false": ("soft", "'false' 대신 'soft'를 사용하세요.", "Use 'soft' instead of 'false'."),
    "False": ("soft", "'False' 대신 'soft'를 사용하세요.", "Use 'soft' instead of 'False'."),
    "None": ("dry", "'None' 대신 'dry'를 사용하세요.", "Use 'dry' instead of 'None'."),
    "null": ("dry", "'null' 대신 'dry'를 사용하세요.", "Use 'dry' instead of 'null'."),
    "undefined": ("dry", "'undefined' 대신 'dry'를 사용하세요.", "Use 'dry' instead of 'undefined'."),
}

_FORBIDDEN_BUILTINS: dict[str, tuple[str, str, str]] = {
    "len": (".depth()", "전역 len()은 없습니다. 컬렉션/문자열 길이에는 .depth()를 사용하세요.", "There is no global len(). Use .depth() on collections/strings."),
    "typeof": ("taste", "typeof는 없습니다. 대신 taste(x) 또는 fits 연산자를 사용하세요.", "typeof is not supported. Use taste(x) or the fits operator."),
    "print": ("moan", "print() 대신 moan()을 사용하세요.", "Use moan() instead of print()."),
    "input": ("swallow", "input() 대신 swallow()를 사용하세요.", "Use swallow() instead of input()."),
    "assert": ("swear", "assert 대신 swear(cond, msg)를 사용하세요.", "Use swear(cond, msg) instead of assert."),
    "sleep": ("refractory", "sleep() 대신 refractory(ms)를 사용하세요.", "Use refractory(ms) instead of sleep()."),
    "set": ("harem", "set() 대신 harem([...])을 사용하세요.", "Use harem([...]) instead of set()."),
}

_FORBIDDEN_METHODS: dict[str, tuple[str, str, str]] = {
    "append": ("slidein", "Python의 .append()는 차단되어 있습니다. 대신 .slidein()을 사용하세요.", "Python's .append() is blocked. Use .slidein() instead."),
    "push": ("slidein", "JS의 .push()는 차단되어 있습니다. 대신 .slidein()을 사용하세요.", "JS's .push() is blocked. Use .slidein() instead."),
    "pop": ("pullout", "Python/JS의 .pop()은 차단되어 있습니다. List는 .pullout(), Dict는 .unfasten()을 사용하세요.", ".pop() is blocked. Use .pullout() on List or .unfasten() on Dict."),
    "insert": ("slipin", ".insert()는 차단되어 있습니다. 대신 .slipin(idx, item)을 사용하세요.", ".insert() is blocked. Use .slipin(idx, item) instead."),
    "remove": ("banish", ".remove()는 차단되어 있습니다. 대신 .banish()를 사용하세요.", ".remove() is blocked. Use .banish() instead."),
    "clear": ("cleanse", ".clear()는 차단되어 있습니다. 대신 .cleanse()를 사용하세요.", ".clear() is blocked. Use .cleanse() instead."),
    "sort": ("tame", ".sort()는 차단되어 있습니다. 대신 .tame()을 사용하세요.", ".sort() is blocked. Use .tame() instead."),
    "reverse": ("flip", ".reverse()는 차단되어 있습니다. 대신 .flip()을 사용하세요.", ".flip() is blocked. Use .flip() instead."),
    "map": ("dressup", ".map()은 차단되어 있습니다. 대신 .dressup(f)을 사용하세요.", ".map() is blocked. Use .dressup(f) instead."),
    "filter": ("seduce", ".filter()는 차단되어 있습니다. 대신 .seduce(f)을 사용하세요.", ".filter() is blocked. Use .seduce(f) instead."),
    "reduce": ("melt", ".reduce()는 차단되어 있습니다. 대신 .melt(f, init)를 사용하세요.", ".reduce() is blocked. Use .melt(f, init) instead."),
    "forEach": ("stroke", ".forEach()는 차단되어 있습니다. 대신 .stroke(f)를 사용하세요.", ".forEach() is blocked. Use .stroke(f) instead."),
    "indexOf": ("spot", ".indexOf()는 차단되어 있습니다. 대신 .spot(item)을 사용하세요.", ".indexOf() is blocked. Use .spot(item) instead."),
    "includes": ("holds", ".includes()는 차단되어 있습니다. 대신 .holds()를 사용하세요.", ".includes() is blocked. Use .holds() instead."),
    "join": ("lace", ".join()은 차단되어 있습니다. List는 .lace(), Partner/Orgy는 .finish()를 사용하세요.", ".join() is blocked. Use .lace() on List or .finish() on Partner/Orgy."),
    "slice": ("peel", ".slice()는 차단되어 있습니다. 대신 .peel(start, end)를 사용하세요.", ".slice() is blocked. Use .peel(start, end) instead."),
    "copy": ("mirror", ".copy()는 차단되어 있습니다. 대신 .mirror()를 사용하세요.", ".copy() is blocked. Use .mirror() instead."),
    "keys": ("kinks", ".keys()는 차단되어 있습니다. 대신 .kinks()를 사용하세요.", ".keys() is blocked. Use .kinks() instead."),
    "values": ("desires", ".values()는 차단되어 있습니다. 대신 .desires()를 사용하세요.", ".values() is blocked. Use .desires() instead."),
    "items": ("pairs", ".items()는 차단되어 있습니다. 대신 .pairs()를 사용하세요.", ".items() is blocked. Use .pairs() instead."),
    "get": ("peek", ".get()은 차단되어 있습니다. 안전 조회는 .peek(k, default)를 사용하세요.", ".get() is blocked. Use .peek(k, default) for safe lookup."),
    "update": ("absorb", ".update()는 차단되어 있습니다. 대신 .absorb() 또는 .entangle()을 사용하세요.", ".update() is blocked. Use .absorb() or .entangle() instead."),
    "add": ("claim", ".add()는 차단되어 있습니다. Harem에는 .claim()을 사용하세요.", ".add() is blocked. Use .claim() on Harem."),
    "discard": ("release", ".discard()는 차단되어 있습니다. Harem에는 .release()를 사용하세요.", ".discard() is blocked. Use .release() on Harem."),
    "union": ("entangle", ".union()은 차단되어 있습니다. 대신 .entangle()을 사용하세요.", ".union() is blocked. Use .entangle() instead."),
    "intersection": ("overlap", ".intersection()은 차단되어 있습니다. 대신 .overlap()을 사용하세요.", ".intersection() is blocked. Use .overlap() instead."),
    "difference": ("exclude", ".difference()는 차단되어 있습니다. 대신 .exclude()를 사용하세요.", ".difference() is blocked. Use .exclude() instead."),
    "upper": ("scream", ".upper()는 차단되어 있습니다. 대신 .scream()을 사용하세요.", ".upper() is blocked. Use .scream() instead."),
    "toUpperCase": ("scream", ".toUpperCase()는 차단되어 있습니다. 대신 .scream()을 사용하세요.", ".toUpperCase() is blocked. Use .scream() instead."),
    "lower": ("purr", ".lower()는 차단되어 있습니다. 대신 .purr()를 사용하세요.", ".lower() is blocked. Use .purr() instead."),
    "toLowerCase": ("purr", ".toLowerCase()는 차단되어 있습니다. 대신 .purr() instead.", ".toLowerCase() is blocked. Use .purr() instead."),
    "strip": ("undress", ".strip()은 차단되어 있습니다. 대신 .undress()를 사용하세요.", ".strip() is blocked. Use .undress() instead."),
    "trim": ("undress", ".trim()은 차단되어 있습니다. 대신 .undress()를 사용하세요.", ".trim() is blocked. Use .undress() instead."),
    "split": ("tear", ".split()은 차단되어 있습니다. 대신 .tear()를 사용하세요.", ".split() is blocked. Use .tear() instead."),
    "replace": ("swap", ".replace()는 차단되어 있습니다. 대신 .swap(old, new)를 사용하세요.", ".replace() is blocked. Use .swap(old, new) instead."),
    "startswith": ("leadswith", ".startswith()는 차단되어 있습니다. 대신 .leadswith()를 사용하세요.", ".startswith() is blocked. Use .leadswith() instead."),
    "startsWith": ("leadswith", ".startsWith()는 차단되어 있습니다. 대신 .leadswith()를 사용하세요.", ".startsWith() is blocked. Use .leadswith() instead."),
    "endswith": ("trailswith", ".endswith()는 차단되어 있습니다. 대신 .trailswith()를 사용하세요.", ".endswith() is blocked. Use .trailswith() instead."),
    "endsWith": ("trailswith", ".endsWith()는 차단되어 있습니다. 대신 .trailswith()를 사용하세요.", ".endsWith() is blocked. Use .trailswith() instead."),
    "length": ("depth", ".length는 지원되지 않습니다. 대신 .depth()를 사용하세요.", ".length is not supported. Use .depth() instead."),
}

# Fix typo in ko message for toLowerCase
_FORBIDDEN_METHODS["toLowerCase"] = (
    "purr",
    ".toLowerCase()는 차단되어 있습니다. 대신 .purr()를 사용하세요.",
    ".toLowerCase() is blocked. Use .purr() instead.",
)


# =============================================================================
# 2. OffsetMapper (Python str index <-> UTF-16 offset & line/col)
# =============================================================================


class OffsetMapper:
    """Maps Python code-point indices to UTF-16 offsets and (line, col)."""

    def __init__(self, source: str) -> None:
        self.source = source
        self.length = len(source)
        utf16: list[int] = [0] * (self.length + 1)
        line_starts: list[int] = [0]
        acc = 0
        for idx, ch in enumerate(source):
            acc += 2 if ord(ch) > 0xFFFF else 1
            utf16[idx + 1] = acc
            if ch == "\n":
                line_starts.append(idx + 1)
        self.utf16 = utf16
        self.total_utf16 = acc
        self.line_starts = line_starts

    def line_count(self) -> int:
        return len(self.line_starts)

    def line_span(self, line_1based: int) -> tuple[int, int]:
        idx = max(0, min(line_1based - 1, len(self.line_starts) - 1))
        start = self.line_starts[idx]
        if idx + 1 < len(self.line_starts):
            end = self.line_starts[idx + 1] - 1
        else:
            end = self.length
        if end > start and self.source[end - 1] == "\r":
            end -= 1
        return start, end

    def _line_col_utf16(self, py_idx: int) -> tuple[int, int]:
        py_idx = max(0, min(py_idx, self.length))
        lo, hi = 0, len(self.line_starts) - 1
        while lo < hi:
            mid = (lo + hi + 1) // 2
            if self.line_starts[mid] <= py_idx:
                lo = mid
            else:
                hi = mid - 1
        line_start = self.line_starts[lo]
        return lo + 1, self.utf16[py_idx] - self.utf16[line_start]

    def span_to_utf16(self, start: int, end: int) -> dict[str, int]:
        if self.length == 0:
            return {
                "line": 1,
                "column": 0,
                "endLine": 1,
                "endColumn": 0,
                "startOffset": 0,
                "endOffset": 0,
            }
        s = max(0, min(start, self.length))
        e = max(s, min(end, self.length))
        if e == s:
            if s < self.length:
                e = s + 1
            elif s > 0:
                s = s - 1
        line1, col0 = self._line_col_utf16(s)
        end_line1, end_col0 = self._line_col_utf16(e)
        return {
            "line": line1,
            "column": col0,
            "endLine": end_line1,
            "endColumn": end_col0,
            "startOffset": self.utf16[s],
            "endOffset": self.utf16[e],
        }

    def raw_offset_utf16(self, py_idx: int) -> int:
        return self.utf16[max(0, min(py_idx, self.length))]


# =============================================================================
# 3. Diagnostic Record & Fuzzy Suggestion
# =============================================================================


@dataclass(slots=True)
class _RawDiag:
    start: int
    end: int
    severity: str  # "error" | "warning"
    code: str
    error_type: str
    message: str
    quick_fix: Optional[tuple[str, int, int, str]] = None  # (title, py_start, py_end, text)
    line_override: Optional[int] = None


def _levenshtein(a: str, b: str) -> int:
    """Optimal String Alignment (Damerau-Levenshtein) distance."""
    if a == b:
        return 0
    la, lb = len(a), len(b)
    if la == 0:
        return lb
    if lb == 0:
        return la
    prev_prev: list[int] = []
    prev = list(range(lb + 1))
    for i in range(1, la + 1):
        ca = a[i - 1]
        cur = [i] + [0] * lb
        for j in range(1, lb + 1):
            cb = b[j - 1]
            cost = 0 if ca == cb else 1
            best = min(cur[j - 1] + 1, prev[j] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and ca == b[j - 2] and a[i - 2] == cb:
                best = min(best, prev_prev[j - 2] + 1)
            cur[j] = best
        prev_prev = prev
        prev = cur
    return prev[-1]


def _suggest_closest(word: str, candidates: set[str] | list[str]) -> Optional[str]:
    if not word or len(word) < 2:
        return None
    w_low = word.lower()
    max_allowed = 1 if len(word) <= 3 else (2 if len(word) <= 6 else 3)
    best: Optional[str] = None
    best_dist = max_allowed + 1
    seen: set[str] = set()
    for cand in candidates:
        if not cand or cand == word or cand in seen:
            continue
        seen.add(cand)
        if abs(len(cand) - len(word)) > max_allowed:
            continue
        d = _levenshtein(w_low, cand.lower())
        if d == 0:
            # Exact case mismatch should be suggested even if length is short
            return cand
        if d <= max_allowed and (
            d < best_dist or (d == best_dist and best is not None and len(cand) < len(best))
        ):
            best_dist = d
            best = cand
    return best


def _default_module_alias(mod_path: str) -> str:
    cleaned = mod_path.replace("\\", "/").strip()
    name = PurePosixPath(cleaned).name
    if name.endswith(".lx"):
        name = name[:-3]
    return name or cleaned


# =============================================================================
# 4. Offset-Aware Error-Recovering Lexer
# =============================================================================


@dataclass(slots=True)
class _SpanToken:
    kind: str
    value: Any
    line: int
    end_line: int
    start: int
    end: int


@dataclass(slots=True)
class _MoanExprSpan:
    source: str
    offset: int
    line: int


class _SpanLexer:
    """Produces offset-tagged tokens compatible with `lustyx.parser.Parser`."""

    def __init__(self, source: str, *, start_line: int = 1, base_offset: int = 0) -> None:
        self.source = source
        self.length = len(source)
        self.pos = 0
        self.line = start_line
        self.base_offset = base_offset
        self.diagnostics: list[_RawDiag] = []
        self.moan_expr_spans: dict[int, list[_MoanExprSpan]] = {}

    def _add_diag(
        self,
        start: int,
        end: int,
        message: str,
        code: str = "syntax-error",
        error_type: str = "LustSyntaxError",
        quick_fix: Optional[tuple[str, int, int, str]] = None,
    ) -> None:
        self.diagnostics.append(
            _RawDiag(
                start=self.base_offset + start,
                end=self.base_offset + max(start + 1, end),
                severity="error",
                code=code,
                error_type=error_type,
                message=message,
                quick_fix=(
                    (
                        quick_fix[0],
                        self.base_offset + quick_fix[1],
                        self.base_offset + quick_fix[2],
                        quick_fix[3],
                    )
                    if quick_fix is not None
                    else None
                ),
            )
        )

    def _peek(self, offset: int = 0) -> str:
        idx = self.pos + offset
        return self.source[idx] if 0 <= idx < self.length else "\0"

    def _advance(self) -> str:
        ch = self.source[self.pos]
        self.pos += 1
        if ch == "\n":
            self.line += 1
        return ch

    def _skip_ws_and_comments(self) -> None:
        while self.pos < self.length:
            ch = self._peek()
            if ch in (" ", "\t", "\r", "\n"):
                self._advance()
            elif ch == "/" and self._peek(1) == "/":
                while self.pos < self.length and self._peek() != "\n":
                    self._advance()
            elif ch == "/" and self._peek(1) == "*":
                start = self.pos
                end_pos = _scan_block_comment_end(self.source, self.pos)
                if end_pos < 0:
                    self._add_diag(
                        start,
                        self.length,
                        msg(
                            "닫히지 않은 블록 주석(/* ... */)입니다.",
                            "Unterminated block comment (/* ... */).",
                        ),
                    )
                    self.line += self.source.count("\n", self.pos, self.length)
                    self.pos = self.length
                    return
                self.line += self.source.count("\n", self.pos, end_pos)
                self.pos = end_pos
            else:
                break

    def _read_escape(self, start_line: int) -> str:
        esc_pos = self.pos - 1
        if self.pos >= self.length:
            self._add_diag(
                esc_pos,
                self.pos,
                msg(
                    "문자열 이스케이프 시퀀스가 끝나지 않았습니다.",
                    "Unterminated string escape sequence.",
                ),
            )
            return ""
        esc = self._advance()
        if esc in _SIMPLE_ESCAPES:
            return _SIMPLE_ESCAPES[esc]
        if esc in ("x", "u"):
            if esc == "u" and self._peek() == "{":
                self._add_diag(
                    esc_pos,
                    self.pos + 1,
                    msg(
                        "가변 길이 유니코드 이스케이프('\\u{...}')는 지원하지 않습니다.",
                        "Variable-length Unicode escape ('\\u{...}') is not supported.",
                    ),
                )
                return ""
            width = 2 if esc == "x" else 4
            hex_str = self.source[self.pos : self.pos + width]
            if len(hex_str) < width or not all(c in "0123456789abcdefABCDEF" for c in hex_str):
                self._add_diag(
                    esc_pos,
                    min(self.length, self.pos + width),
                    msg(
                        f"잘못된 '\\{esc}{'X' * width}' 이스케이프 시퀀스입니다.",
                        f"Invalid '\\{esc}{'X' * width}' escape sequence.",
                    ),
                )
                return ""
            self.pos += width
            return chr(int(hex_str, 16))
        self._add_diag(
            esc_pos,
            self.pos,
            msg(
                f"알 수 없는 문자열 이스케이프 시퀀스: '\\{esc}'",
                f"Unknown string escape sequence: '\\{esc}'.",
            ),
        )
        return esc

    def _read_string(self, quote: str, *, raw: bool = False) -> _SpanToken:
        start_pos = self.pos
        start_line = self.line
        if raw:
            self._advance()
            quote = self._advance()
        else:
            self._advance()
        chars: list[str] = []
        closed = False
        while self.pos < self.length:
            ch = self._advance()
            if ch == quote:
                closed = True
                break
            if ch == "\\":
                if raw:
                    if self.pos >= self.length:
                        self._add_diag(
                            start_pos,
                            self.pos,
                            msg(
                                "닫히지 않은 raw 문자열 리터럴입니다.",
                                "Unterminated raw string literal.",
                            ),
                        )
                        break
                    chars.append("\\" + self._advance())
                else:
                    chars.append(self._read_escape(start_line))
            else:
                chars.append(ch)
        if not closed:
            self._add_diag(
                start_pos,
                self.pos,
                msg(
                    "닫히지 않은 raw 문자열 리터럴입니다.",
                    "Unterminated raw string literal.",
                )
                if raw
                else msg(
                    "닫히지 않은 문자열 리터럴입니다.",
                    "Unterminated string literal.",
                ),
            )
        return _SpanToken(
            "STRING",
            "".join(chars),
            start_line,
            self.line,
            self.base_offset + start_pos,
            self.base_offset + self.pos,
        )

    def _read_moan_string(self) -> _SpanToken:
        start_pos = self.pos
        start_line = self.line
        self._advance()  # 'm'
        quote = self._advance()
        parts: list[tuple[str, Any]] = []
        lit_buf: list[str] = []
        expr_spans: list[_MoanExprSpan] = []

        def _flush() -> None:
            if lit_buf:
                parts.append(("lit", "".join(lit_buf)))
                lit_buf.clear()

        closed = False
        while self.pos < self.length:
            ch = self._peek()
            if ch == quote:
                self._advance()
                closed = True
                break
            if ch == "\\":
                self._advance()
                lit_buf.append(self._read_escape(start_line))
            elif ch == "{":
                lbrace_pos = self.pos
                self._advance()
                if self._peek() == "{":
                    self._advance()
                    lit_buf.append("{")
                else:
                    _flush()
                    expr_start_pos = self.pos
                    expr_start_line = self.line
                    end_pos, err_kind = _scan_moan_expr_end(self.source, expr_start_pos, _depth=1)
                    if err_kind:
                        err_messages = {
                            "depth": msg(
                                f"구문 중첩 깊이가 허용 한도({MAX_SYNTAX_DEPTH})를 초과했습니다.",
                                f"Syntax nesting depth exceeded the allowed limit ({MAX_SYNTAX_DEPTH}).",
                            ),
                            "escape": msg(
                                "문자열 이스케이프 시퀀스가 끝나지 않았습니다.",
                                "Unterminated string escape sequence.",
                            ),
                            "str": msg(
                                "닫히지 않은 문자열 리터럴입니다.",
                                "Unterminated string literal.",
                            ),
                            "moan": msg(
                                "닫히지 않은 moan-string 리터럴입니다.",
                                "Unterminated moan-string literal.",
                            ),
                            "comment": msg(
                                "닫히지 않은 블록 주석(/* ... */)입니다.",
                                "Unterminated block comment (/* ... */).",
                            ),
                            "expr": msg(
                                "moan-string 보간 '{...}'가 닫히지 않았습니다.",
                                "Unterminated moan-string interpolation '{...}'.",
                            ),
                        }
                        self._add_diag(
                            lbrace_pos,
                            max(lbrace_pos + 1, end_pos),
                            err_messages.get(err_kind, err_messages["expr"]),
                        )
                        self.line += self.source.count("\n", self.pos, max(self.pos, end_pos))
                        self.pos = max(self.pos + 1, min(self.length, end_pos))
                        if err_kind in ("expr", "moan", "str", "comment", "escape"):
                            break
                        continue
                    expr_src = self.source[expr_start_pos : end_pos - 1]
                    self.line += self.source.count("\n", expr_start_pos, end_pos)
                    self.pos = end_pos
                    if not expr_src.strip():
                        self._add_diag(
                            lbrace_pos,
                            end_pos,
                            msg(
                                "moan-string 보간 '{}' 안의 표현식이 비어 있습니다.",
                                "Empty expression inside moan-string interpolation '{}'.",
                            ),
                        )
                    else:
                        parts.append(("expr", (expr_src, expr_start_line)))
                        expr_spans.append(
                            _MoanExprSpan(
                                source=expr_src,
                                offset=self.base_offset + expr_start_pos,
                                line=expr_start_line,
                            )
                        )
            elif ch == "}":
                rbrace_pos = self.pos
                self._advance()
                if self._peek() == "}":
                    self._advance()
                    lit_buf.append("}")
                else:
                    self._add_diag(
                        rbrace_pos,
                        self.pos,
                        msg(
                            "moan-string 안에 짝이 맞지 않는 '}'가 있습니다.",
                            "Unmatched '}' inside moan-string.",
                        ),
                    )
            else:
                lit_buf.append(self._advance())

        if not closed:
            self._add_diag(
                start_pos,
                self.pos,
                msg(
                    "닫히지 않은 moan-string 리터럴입니다.",
                    "Unterminated moan-string literal.",
                ),
            )
        _flush()
        tok = _SpanToken(
            "MOAN_STRING",
            parts,
            start_line,
            self.line,
            self.base_offset + start_pos,
            self.base_offset + self.pos,
        )
        if expr_spans:
            self.moan_expr_spans[tok.start] = expr_spans
        return tok

    def _read_number(self) -> _SpanToken:
        start_pos = self.pos
        start_line = self.line
        val: int | float = 0

        if self._peek() == "0" and self._peek(1) in ("x", "X", "b", "B", "o", "O"):
            self._advance()
            prefix = self._advance().lower()
            base, valid = {
                "x": (16, "0123456789abcdefABCDEF"),
                "b": (2, "01"),
                "o": (8, "01234567"),
            }[prefix]
            digits: list[str] = []
            while self.pos < self.length and (self._peek() in valid or self._peek() == "_"):
                digits.append(self._advance())
            if self.pos < self.length and self._peek().isalnum():
                while self.pos < self.length and (self._peek().isalnum() or self._peek() == "_"):
                    self._advance()
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg(
                        f"잘못된 0{prefix} 진수 리터럴입니다.",
                        f"Invalid 0{prefix} numeric literal.",
                    ),
                )
            else:
                raw_d = "".join(digits)
                if not raw_d or raw_d.startswith("_") or raw_d.endswith("_") or "__" in raw_d:
                    self._add_diag(
                        start_pos,
                        self.pos,
                        msg(
                            f"잘못된 0{prefix} 진수 리터럴입니다.",
                            f"Invalid 0{prefix} numeric literal.",
                        ),
                    )
                else:
                    clean_d = raw_d.replace("_", "")
                    stripped = clean_d.lstrip("0")
                    bits_per_digit = {16: 4, 2: 1, 8: 3}[base]
                    if stripped and (len(stripped) - 1) * bits_per_digit >= MAX_INT_LITERAL_BITS:
                        self._add_diag(
                            start_pos,
                            self.pos,
                            msg(
                                f"정수 리터럴이 허용 크기({MAX_INT_LITERAL_BITS:,}비트)를 초과했습니다.",
                                f"Integer literal exceeded the allowed size ({MAX_INT_LITERAL_BITS:,} bits).",
                            ),
                        )
                    else:
                        val = int(clean_d, base)
            return _SpanToken(
                "NUMBER",
                val,
                start_line,
                self.line,
                self.base_offset + start_pos,
                self.base_offset + self.pos,
            )

        is_float = False
        while self.pos < self.length and (_is_ascii_digit(self._peek()) or self._peek() == "_"):
            self._advance()
        if self._peek() == "." and _is_ascii_digit(self._peek(1)):
            is_float = True
            self._advance()
            while self.pos < self.length and (_is_ascii_digit(self._peek()) or self._peek() == "_"):
                self._advance()
        if self._peek() in ("e", "E"):
            is_float = True
            self._advance()
            if self._peek() in ("+", "-"):
                self._advance()
            exp_digits: list[str] = []
            while self.pos < self.length and (_is_ascii_digit(self._peek()) or self._peek() == "_"):
                exp_digits.append(self._advance())
            exp_raw = "".join(exp_digits)
            if not exp_raw or exp_raw.startswith("_") or exp_raw.endswith("_") or "__" in exp_raw:
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg(
                        "잘못된 지수 표기 숫자 리터럴입니다.",
                        "Invalid scientific notation numeric literal.",
                    ),
                )
        if self.pos < self.length and (self._peek().isalpha() or self._peek() == "_"):
            while self.pos < self.length and (self._peek().isalnum() or self._peek() == "_"):
                self._advance()
            self._add_diag(
                start_pos,
                self.pos,
                msg(
                    "숫자 리터럴 뒤에 잘못된 문자가 이어집니다.",
                    "Invalid trailing character after numeric literal.",
                ),
            )
        else:
            raw = self.source[start_pos : self.pos]
            if (
                "__" in raw
                or raw.endswith("_")
                or "._" in raw
                or "_." in raw
                or "e_" in raw.lower()
                or "_e" in raw.lower()
            ):
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg(
                        f"잘못된 숫자 리터럴입니다: '{raw}'",
                        f"Invalid numeric literal: '{raw}'.",
                    ),
                )
            else:
                clean = raw.replace("_", "")
                if not is_float and len(clean) > 1 and clean.startswith("0"):
                    self._add_diag(
                        start_pos,
                        self.pos,
                        msg(
                            f"10진수 정수 리터럴은 불필요한 선행 0으로 시작할 수 없습니다: '{raw}' (8진수는 0o 접두어 사용)",
                            f"Decimal integer literals cannot have leading zeros: '{raw}' (use 0o prefix for octal).",
                        ),
                    )
                else:
                    try:
                        val = float(clean) if is_float else int(clean)
                    except ValueError:
                        self._add_diag(
                            start_pos,
                            self.pos,
                            msg(
                                f"잘못된 숫자 리터럴입니다: '{raw[:64]}'",
                                f"Invalid numeric literal: '{raw[:64]}'.",
                            ),
                        )

        return _SpanToken(
            "NUMBER",
            val,
            start_line,
            self.line,
            self.base_offset + start_pos,
            self.base_offset + self.pos,
        )

    def _read_ident(self) -> _SpanToken:
        start_pos = self.pos
        start_line = self.line
        while self.pos < self.length and (self._peek().isalnum() or self._peek() == "_"):
            self._advance()
        word = self.source[start_pos : self.pos]
        return _SpanToken(
            KEYWORDS.get(word, "IDENT"),
            word,
            start_line,
            self.line,
            self.base_offset + start_pos,
            self.base_offset + self.pos,
        )

    def tokenize(self) -> list[_SpanToken]:
        tokens: list[_SpanToken] = []
        # Detect UTF-8 BOM at file start cleanly
        if self.base_offset == 0 and self.source.startswith("\ufeff"):
            self._add_diag(
                0,
                1,
                msg(
                    "파일 시작에 UTF-8 BOM('\\ufeff') 문자가 있습니다.",
                    "Unexpected UTF-8 BOM ('\\ufeff') character at start of file.",
                ),
                code="utf8-bom",
                quick_fix=(
                    msg("BOM 제거", "Remove BOM"),
                    0,
                    1,
                    "",
                ),
            )
            self.pos = 1

        while True:
            self._skip_ws_and_comments()
            if self.pos >= self.length:
                tokens.append(
                    _SpanToken(
                        "EOF",
                        None,
                        self.line,
                        self.line,
                        self.base_offset + self.length,
                        self.base_offset + self.length,
                    )
                )
                return tokens

            start_pos = self.pos
            ch, nxt, line = self._peek(), self._peek(1), self.line

            if ch in ("r", "R") and nxt in ('"', "'"):
                tokens.append(self._read_string(nxt, raw=True))
                continue
            if ch == "m" and nxt in ('"', "'"):
                tokens.append(self._read_moan_string())
                continue
            if ch in ('"', "'"):
                tokens.append(self._read_string(ch))
                continue
            if _is_ascii_digit(ch):
                tokens.append(self._read_number())
                continue
            if ch.isalpha() or ch == "_":
                tokens.append(self._read_ident())
                continue

            # Foreign operators/comments matching upstream lustyx-vscode/src/lexer.js
            if ch == "#":
                self._advance()
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg(
                        "'#' 주석은 지원하지 않습니다. 한 줄 주석은 '//'를 사용하세요.",
                        "'#' comments are not supported. Use '//' for single-line comments.",
                    ),
                    code="foreign-comment",
                    quick_fix=(msg("'#'을 '//' 주석으로 변경", "Change '#' comment to '//'"), start_pos, self.pos, "//"),
                )
                while self.pos < self.length and self._peek() != "\n":
                    self._advance()
                continue
            if self.source.startswith("===", self.pos):
                self.pos += 3
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg("'===' 대신 '=='를 사용하세요.", "Use '==' instead of '==='."),
                    code="foreign-op",
                    quick_fix=(msg("'==='을 '=='로 변경", "Replace '===' with '=='"), start_pos, self.pos, "=="),
                )
                tokens.append(_SpanToken("EQ", "==", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                continue
            if self.source.startswith("!==", self.pos):
                self.pos += 3
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg("'!==' 대신 '!='를 사용하세요.", "Use '!=' instead of '!=='."),
                    code="foreign-op",
                    quick_fix=(msg("'!=='을 '!='로 변경", "Replace '!==' with '!='"), start_pos, self.pos, "!="),
                )
                tokens.append(_SpanToken("NEQ", "!=", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                continue
            if self.source.startswith("&&", self.pos):
                self.pos += 2
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg("'&&' 대신 'and' 키워드를 사용하세요.", "Use the 'and' keyword instead of '&&'."),
                    code="foreign-op",
                    quick_fix=(msg("'&&'를 'and'로 변경", "Replace '&&' with 'and'"), start_pos, self.pos, "and"),
                )
                tokens.append(_SpanToken("AND", "and", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                continue
            if self.source.startswith("||", self.pos):
                self.pos += 2
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg("'||' 대신 'or' 키워드를 사용하세요.", "Use the 'or' keyword instead of '||'."),
                    code="foreign-op",
                    quick_fix=(msg("'||'를 'or'로 변경", "Replace '||' with 'or'"), start_pos, self.pos, "or"),
                )
                tokens.append(_SpanToken("OR", "or", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                continue
            if self.source.startswith("++", self.pos) or self.source.startswith("--", self.pos):
                op = self.source[self.pos : self.pos + 2]
                prev = tokens[-1] if tokens else None
                prev_valid = (
                    prev is not None
                    and prev.end_line == line
                    and prev.kind in ("IDENT", "RBRACKET", "RPAREN")
                )
                q = self.pos + 2
                while q < self.length and self.source[q] in (" ", "\t"):
                    q += 1
                next_boundary = (
                    q >= self.length
                    or self.source[q] in ("\n", "\r", ";", "}", ")", ",")
                    or self.source.startswith("//", q)
                    or self.source.startswith("/*", q)
                )
                if prev_valid and next_boundary:
                    self.pos += 2
                    if op == "++":
                        self._add_diag(
                            start_pos,
                            self.pos,
                            msg("'++' 대신 'harder' 문장을 사용하세요.", "Use 'harder' instead of '++'."),
                            code="foreign-op",
                            quick_fix=(msg("'++'를 ' harder'로 변경", "Replace '++' with ' harder'"), start_pos, self.pos, " harder"),
                        )
                        tokens.append(_SpanToken("HARDER", "harder", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                    else:
                        self._add_diag(
                            start_pos,
                            self.pos,
                            msg("'--' 대신 'gentler' 문장을 사용하세요.", "Use 'gentler' instead of '--'."),
                            code="foreign-op",
                            quick_fix=(msg("'--'를 ' gentler'로 변경", "Replace '--' with ' gentler'"), start_pos, self.pos, " gentler"),
                        )
                        tokens.append(_SpanToken("GENTLER", "gentler", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                    continue
            if ch == "!" and nxt != "=":
                self._advance()
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg("'!' 대신 'not' 키워드를 사용하세요.", "Use the 'not' keyword instead of '!'."),
                    code="foreign-op",
                    quick_fix=(msg("'!'를 'not '으로 변경", "Replace '!' with 'not '"), start_pos, self.pos, "not "),
                )
                tokens.append(_SpanToken("NOT", "not", line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                continue

            matched = False
            for sym, kind in MULTI_OPS:
                if self.source.startswith(sym, self.pos):
                    self.pos += len(sym)
                    tokens.append(_SpanToken(kind, sym, line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
                    matched = True
                    break
            if matched:
                continue

            if ch in SINGLE_OPS:
                self._advance()
                tokens.append(_SpanToken(SINGLE_OPS[ch], ch, line, self.line, self.base_offset + start_pos, self.base_offset + self.pos))
            else:
                self._advance()
                self._add_diag(
                    start_pos,
                    self.pos,
                    msg(f"인식할 수 없는 문자입니다: {ch!r}", f"Unrecognized character: {ch!r}."),
                )


# =============================================================================
# 5. Token Locator Helper
# =============================================================================


class _TokenLocator:
    """Finds approximate/exact token spans for AST nodes carrying `.line`."""

    def __init__(self, tokens: list[_SpanToken], mapper: OffsetMapper) -> None:
        self.tokens = tokens
        self.mapper = mapper
        self.by_line: dict[int, list[int]] = {}
        self.cursor_by_line: dict[int, int] = {}
        for idx, tok in enumerate(tokens):
            if tok.kind == "EOF":
                continue
            self.by_line.setdefault(tok.line, []).append(idx)

    def reset_line_cursors(self) -> None:
        self.cursor_by_line.clear()

    def line_fallback(self, line: int) -> tuple[int, int]:
        idxs = self.by_line.get(line)
        if idxs:
            return self.tokens[idxs[0]].start, self.tokens[idxs[0]].end
        s, e = self.mapper.line_span(line)
        # Skip leading whitespace
        while s < e and self.mapper.source[s] in (" ", "\t"):
            s += 1
        return s, max(s + 1, e)

    def find_on_line(
        self,
        line: int,
        *,
        kind: Optional[str] = None,
        value: Any = None,
        consume: bool = False,
        after_pos: int = -1,
        before_pos: int = -1,
    ) -> Optional[int]:
        idxs = self.by_line.get(line)
        if not idxs:
            return None
        start_from = self.cursor_by_line.get(line, 0) if consume else 0
        for pos_i in range(start_from, len(idxs)):
            tok_idx = idxs[pos_i]
            tok = self.tokens[tok_idx]
            if after_pos >= 0 and tok.start < after_pos:
                continue
            if before_pos >= 0 and tok.start >= before_pos:
                continue
            if kind is not None and tok.kind != kind:
                continue
            if value is not None and tok.value != value:
                continue
            if consume:
                self.cursor_by_line[line] = pos_i + 1
            return tok_idx
        if consume and start_from > 0:
            # Wrap-around fallback without advancing cursor backwards unexpectedly
            for pos_i in range(0, start_from):
                tok_idx = idxs[pos_i]
                tok = self.tokens[tok_idx]
                if after_pos >= 0 and tok.start < after_pos:
                    continue
                if before_pos >= 0 and tok.start >= before_pos:
                    continue
                if kind is not None and tok.kind != kind:
                    continue
                if value is not None and tok.value != value:
                    continue
                return tok_idx
        return None

    def span_for_ident(
        self,
        name: str,
        line: int,
        *,
        after_dot: Optional[bool] = None,
        consume: bool = True,
        after_pos: int = -1,
        before_pos: int = -1,
    ) -> tuple[int, int]:
        idxs = self.by_line.get(line)
        if not idxs:
            return self.line_fallback(line)
        start_from = self.cursor_by_line.get(line, 0) if consume else 0

        def _match_at(tok_idx: int) -> bool:
            tok = self.tokens[tok_idx]
            if after_pos >= 0 and tok.start < after_pos:
                return False
            if before_pos >= 0 and tok.start >= before_pos:
                return False
            if tok.value != name or tok.kind in ("STRING", "MOAN_STRING", "NUMBER", "EOF"):
                return False
            prev_is_dot = tok_idx > 0 and self.tokens[tok_idx - 1].kind == "DOT"
            if after_dot is True and not prev_is_dot:
                return False
            if after_dot is False and prev_is_dot:
                return False
            return True

        for pos_i in range(start_from, len(idxs)):
            tok_idx = idxs[pos_i]
            if _match_at(tok_idx):
                if consume:
                    self.cursor_by_line[line] = pos_i + 1
                tok = self.tokens[tok_idx]
                return tok.start, tok.end
        for pos_i in range(0, start_from):
            tok_idx = idxs[pos_i]
            if _match_at(tok_idx):
                tok = self.tokens[tok_idx]
                return tok.start, tok.end
        return self.line_fallback(line)

    def span_for_foreplay_close(self, line: int) -> tuple[int, int]:
        fp_idx = self.find_on_line(line, kind="FOREPLAY", consume=False)
        if fp_idx is None:
            return self.line_fallback(line)
        lb_idx = None
        for i in range(fp_idx + 1, len(self.tokens)):
            if self.tokens[i].kind == "LBRACE":
                lb_idx = i
                break
            if self.tokens[i].kind == "EOF":
                break
        if lb_idx is None:
            return self.line_fallback(line)
        depth = 0
        for i in range(lb_idx, len(self.tokens)):
            k = self.tokens[i].kind
            if k == "LBRACE":
                depth += 1
            elif k == "RBRACE":
                depth -= 1
                if depth == 0:
                    return self.tokens[i].start, self.tokens[i].end
        return self.line_fallback(line)

    def span_for_string_after_keyword(self, kw_kind: str, line: int) -> tuple[int, int]:
        kw_idx = self.find_on_line(line, kind=kw_kind, consume=False)
        if kw_idx is not None and kw_idx + 1 < len(self.tokens):
            nxt = self.tokens[kw_idx + 1]
            if nxt.kind == "STRING":
                return nxt.start, nxt.end
        return self.line_fallback(line)

    def has_semi_on_line_between(self, line: int, after_start: int, before_start: int) -> bool:
        for tok_idx in self.by_line.get(line, ()):
            tok = self.tokens[tok_idx]
            if tok.kind == "SEMI" and after_start <= tok.start < before_start:
                return True
        return False

    def first_token_of_stmt(self, stmt: Any, line: int, min_offset: int = -1) -> Optional[_SpanToken]:
        kind_hint: Optional[str] = None
        val_hint: Any = None
        if isinstance(stmt, LockedDeclStmt):
            kind_hint = "LOCKED"
        elif isinstance(stmt, ForeplayStmt):
            kind_hint = "FOREPLAY"
        elif isinstance(stmt, InviteStmt):
            kind_hint = "INVITE"
        elif isinstance(stmt, FromInviteStmt):
            kind_hint = "FROM"
        elif isinstance(stmt, VarDeclStmt):
            kind_hint = "CHASTITY" if stmt.is_const else "TOUCH"
        elif isinstance(stmt, ProbeStmt):
            kind_hint = "PROBE"
        elif isinstance(stmt, FantasyStmt):
            kind_hint = "FANTASY"
        elif isinstance(stmt, ThrustStmt):
            kind_hint = "THRUST"
        elif isinstance(stmt, CaressStmt):
            kind_hint = "CARESS"
        elif isinstance(stmt, DeeperStmt):
            kind_hint = "DEEPER"
        elif isinstance(stmt, SafewordStmt):
            kind_hint = "SAFEWORD"
        elif isinstance(stmt, PositionDecl):
            kind_hint = "POSE"
        elif isinstance(stmt, ClimaxStmt):
            kind_hint = "CLIMAX"
        elif isinstance(stmt, BegPunishStmt):
            kind_hint = "BEG"
        elif isinstance(stmt, SpankStmt):
            kind_hint = "SPANK"
        elif isinstance(stmt, ContractDecl):
            kind_hint = "CONTRACT"
        elif isinstance(stmt, RoleDecl):
            kind_hint = "DOM" if stmt.is_dom else "ROLE"
        elif isinstance(stmt, ExprStmt):
            expr = stmt.expr
            if isinstance(expr, VarExpr):
                val_hint = expr.name
            elif isinstance(expr, LiteralExpr):
                if expr.value is True:
                    kind_hint = "HARD"
                elif expr.value is False:
                    kind_hint = "SOFT"
                elif expr.value is None:
                    kind_hint = "DRY"
                elif isinstance(expr.value, str):
                    kind_hint = "STRING"
                elif isinstance(expr.value, (int, float)):
                    kind_hint = "NUMBER"
            elif isinstance(expr, MoanStringExpr):
                kind_hint = "MOAN_STRING"
            elif isinstance(expr, ListExpr):
                kind_hint = "LBRACKET"
            elif isinstance(expr, DictExpr):
                kind_hint = "LBRACE"
            elif isinstance(expr, CallExpr) and isinstance(expr.callee, VarExpr):
                val_hint = expr.callee.name
        elif isinstance(stmt, (AssignStmt, CompoundAssignStmt, PostfixMutateStmt)):
            if isinstance(stmt.target, VarExpr):
                val_hint = stmt.target.name

        tok_idx = self.find_on_line(
            line,
            kind=kind_hint,
            value=val_hint,
            consume=False,
            after_pos=min_offset,
        )
        if tok_idx is not None:
            return self.tokens[tok_idx]
        # Fallback: first token on line >= min_offset
        for ti in self.by_line.get(line, ()):
            tok = self.tokens[ti]
            if min_offset < 0 or tok.start >= min_offset:
                return tok
        return None


# =============================================================================
# 6. Symbol Models & Local Module Loader
# =============================================================================


@dataclass
class _VarSym:
    name: str
    is_const: bool = False
    is_module_alias: bool = False
    module_path: Optional[str] = None
    inferred_type: Optional[str] = None
    call_spec: Optional[_CallSpec] = None
    is_role_ref: Optional[str] = None  # role name if imported/bound role


@dataclass
class _FuncSym:
    name: str
    params: list[ParamSpec]
    is_locked: bool = False

    def call_spec(self) -> _CallSpec:
        return _fixed_spec(
            self.name,
            [(p.name, p.default is not None, False) for p in self.params],
        )


@dataclass
class _FieldInfo:
    name: str
    is_const: bool
    visibility: str
    is_static: bool
    init: Any
    line: int


@dataclass
class _MethodInfo:
    name: str
    params: list[ParamSpec]
    visibility: str
    is_override: bool
    is_static: bool
    line: int

    def min_params(self) -> int:
        return sum(1 for p in self.params if p.default is None)

    def max_params(self) -> int:
        return len(self.params)

    def call_spec(self, owner: str) -> _CallSpec:
        return _fixed_spec(
            f"{owner}.{self.name}",
            [(p.name, p.default is not None, False) for p in self.params],
        )


@dataclass
class _RoleSym:
    name: str
    is_dom: bool
    parent_name: Optional[str]
    contracts: list[str]
    fields: list[_FieldInfo]
    methods: list[_MethodInfo]
    is_locked: bool = False


@dataclass
class _ContractSym:
    name: str
    methods: list[tuple[str, list[ParamSpec]]]  # (name, params)
    is_locked: bool = False


@dataclass
class _ExternalModuleInfo:
    path: str
    exports: dict[str, Any]  # name -> _VarSym | _FuncSym | _RoleSym | _ContractSym
    locked_names: set[str]
    parsed_ok: bool


def _resolve_workspace_module_key(
    mod_path: str,
    current_filename: str,
    workspace_files: dict[str, str],
) -> Optional[str]:
    norm_keys: dict[str, str] = {}
    for k in workspace_files:
        nk = PurePosixPath(k.replace("\\", "/").lstrip("/")).as_posix()
        norm_keys[nk] = k
        if nk.startswith("./"):
            norm_keys[nk[2:]] = k

    raw = mod_path.replace("\\", "/").strip()
    if not raw or "\x00" in raw:
        return None
    cur_dir = PurePosixPath(current_filename.replace("\\", "/")).parent
    candidates: list[str] = []
    if raw.startswith("./") or raw.startswith("../"):
        joined = PurePosixPath(cur_dir, raw)
        candidates.append(str(joined))
        if not joined.name.endswith(".lx"):
            candidates.append(str(joined) + ".lx")
    else:
        candidates.append(raw)
        if not raw.endswith(".lx"):
            candidates.append(raw + ".lx")
        joined = PurePosixPath(cur_dir, raw)
        candidates.append(str(joined))
        if not joined.name.endswith(".lx"):
            candidates.append(str(joined) + ".lx")

    for cand in candidates:
        parts: list[str] = []
        for seg in cand.split("/"):
            if not seg or seg == ".":
                continue
            if seg == "..":
                if parts:
                    parts.pop()
            else:
                parts.append(seg)
        norm = "/".join(parts)
        if norm in norm_keys:
            return norm_keys[norm]
    return None


def _parse_external_module(mod_key: str, content: str) -> _ExternalModuleInfo:
    lexer = _SpanLexer(content)
    tokens = lexer.tokenize()
    try:
        stmts = Parser(tokens).parse_program()
    except (LustSyntaxError, OverstimulatedError):
        return _ExternalModuleInfo(mod_key, {}, set(), parsed_ok=False)

    exports: dict[str, Any] = {}
    locked_names: set[str] = set()

    def _register(stmt: Any, is_locked: bool) -> None:
        if isinstance(stmt, LockedDeclStmt):
            _register(stmt.decl, True)
            return
        if isinstance(stmt, VarDeclStmt):
            if is_locked:
                locked_names.add(stmt.name)
            else:
                exports[stmt.name] = _VarSym(name=stmt.name, is_const=stmt.is_const)
        elif isinstance(stmt, PositionDecl):
            if is_locked:
                locked_names.add(stmt.name)
            else:
                exports[stmt.name] = _FuncSym(name=stmt.name, params=stmt.params)
        elif isinstance(stmt, RoleDecl):
            if is_locked:
                locked_names.add(stmt.name)
            else:
                exports[stmt.name] = _RoleSym(
                    name=stmt.name,
                    is_dom=stmt.is_dom,
                    parent_name=stmt.parent_name,
                    contracts=list(stmt.contracts),
                    fields=[
                        _FieldInfo(f.name, f.is_const, f.visibility, f.is_static, f.init, f.line)
                        for f in stmt.fields
                    ],
                    methods=[
                        _MethodInfo(m.name, m.params, m.visibility, m.is_override, m.is_static, m.line)
                        for m in stmt.methods
                    ],
                )
        elif isinstance(stmt, ContractDecl):
            if is_locked:
                locked_names.add(stmt.name)
            else:
                exports[stmt.name] = _ContractSym(
                    name=stmt.name,
                    methods=[(m.name, m.params) for m in stmt.methods],
                )

    for s in stmts:
        _register(s, False)
    return _ExternalModuleInfo(mod_key, exports, locked_names, parsed_ok=True)


# =============================================================================
# 7. AST Semantic & Static Analyzer
# =============================================================================


class _SemanticAnalyzer:
    def __init__(
        self,
        source: str,
        filename: str,
        tokens: list[_SpanToken],
        mapper: OffsetMapper,
        locator: _TokenLocator,
        moan_expr_spans: dict[int, list[_MoanExprSpan]],
        workspace_files: Optional[dict[str, str]],
    ) -> None:
        self.source = source
        self.filename = filename
        self.tokens = tokens
        self.mapper = mapper
        self.locator = locator
        self.moan_expr_spans = moan_expr_spans
        self.workspace_files = workspace_files
        self.stdlib = _get_stdlib_modules()
        self.ext_cache: dict[str, Optional[_ExternalModuleInfo]] = {}

        self.diagnostics: list[_RawDiag] = []
        self.scope_stack: list[dict[str, Any]] = [{}]
        self.roles_by_name: dict[str, _RoleSym] = {}
        self.contracts_by_name: dict[str, _ContractSym] = {}
        self.functions_by_name: dict[str, _FuncSym] = {}
        self.imports_by_alias: dict[str, str] = {}

        self.in_foreplay = False
        self.current_role: Optional[str] = None
        self.role_context: Optional[str] = None  # "instance" | "static" | None
        self.explicit_chastity_catch_depth = 0
        self.role_method_frame_idx = -1
        self.deferred_top_bodies: list[Callable[[], None]] = []
        self.predeclared_ids: set[int] = set()
        self._active_moan_bounds: Optional[tuple[int, int]] = None

    def _add(
        self,
        start: int,
        end: int,
        message: str,
        code: str,
        error_type: str,
        severity: str = "error",
        quick_fix: Optional[tuple[str, int, int, str]] = None,
        line_override: Optional[int] = None,
    ) -> None:
        self.diagnostics.append(
            _RawDiag(
                start=start,
                end=max(start + 1, end),
                severity=severity,
                code=code,
                error_type=error_type,
                message=message,
                quick_fix=quick_fix,
                line_override=line_override,
            )
        )

    def _define(self, name: str, sym: Any) -> None:
        self.scope_stack[-1][name] = sym

    def _lookup(self, name: str) -> Any:
        for scope in reversed(self.scope_stack):
            if name in scope:
                return scope[name]
        return None

    def _all_declared_names(self) -> set[str]:
        names: set[str] = set()
        for scope in self.scope_stack:
            names.update(scope.keys())
        names.update(self.functions_by_name.keys())
        names.update(self.roles_by_name.keys())
        names.update(self.contracts_by_name.keys())
        names.update(self.imports_by_alias.keys())
        return names

    def _get_external_module(self, mod_path: str) -> Optional[_ExternalModuleInfo]:
        if mod_path in self.stdlib or self.workspace_files is None:
            return None
        if mod_path in self.ext_cache:
            return self.ext_cache[mod_path]
        key = _resolve_workspace_module_key(mod_path, self.filename, self.workspace_files)
        if key is None:
            self.ext_cache[mod_path] = None
            return None
        info = _parse_external_module(key, self.workspace_files[key])
        self.ext_cache[mod_path] = info
        return info

    def _role_lineage(self, role_name: str) -> list[_RoleSym]:
        chain: list[_RoleSym] = []
        seen: set[str] = set()
        cur = self.roles_by_name.get(role_name)
        while cur is not None and cur.name not in seen:
            seen.add(cur.name)
            chain.append(cur)
            cur = self.roles_by_name.get(cur.parent_name) if cur.parent_name else None
        chain.reverse()
        return chain

    def _get_role_members(
        self, role_name: str, access_mode: str
    ) -> tuple[dict[str, _FieldInfo], dict[str, _MethodInfo]]:
        """access_mode: 'self' | 'master' | 'external' | 'static'."""
        lineage = self._role_lineage(role_name)
        if access_mode == "master":
            # Exclude nothing from parent lineage (caller passes parent_name)
            pass
        fields: dict[str, _FieldInfo] = {}
        methods: dict[str, _MethodInfo] = {}
        for idx, cls in enumerate(lineage):
            is_self_cls = idx == len(lineage) - 1
            for f in cls.fields:
                if access_mode == "static":
                    if not f.is_static:
                        continue
                    if f.visibility == "locked" and not is_self_cls:
                        continue
                    if f.visibility == "intimate" and self.current_role not in {c.name for c in self._role_lineage(cls.name)}:
                        # Check if caller is subclass of cls
                        if not self.current_role or cls.name not in {c.name for c in self._role_lineage(self.current_role)}:
                            continue
                elif access_mode == "external":
                    if f.visibility != "exposed":
                        continue
                elif access_mode == "master":
                    if f.is_static or f.visibility == "locked":
                        continue
                elif access_mode == "self":
                    if f.visibility == "locked" and not is_self_cls:
                        continue
                fields[f.name] = f
            for m in cls.methods:
                if access_mode == "static":
                    if not m.is_static:
                        continue
                    if m.visibility == "locked" and not is_self_cls:
                        continue
                    if m.visibility == "intimate" and (
                        not self.current_role
                        or cls.name not in {c.name for c in self._role_lineage(self.current_role)}
                    ):
                        continue
                elif access_mode == "external":
                    if m.visibility != "exposed":
                        continue
                elif access_mode == "master":
                    if m.is_static or m.visibility == "locked":
                        continue
                elif access_mode == "self":
                    if m.visibility == "locked" and not is_self_cls:
                        continue
                methods[m.name] = m
        return fields, methods

    def _is_implicit_role_member(self, name: str) -> bool:
        if not self.current_role or self.role_context != "instance":
            return False
        fields, methods = self._get_role_members(self.current_role, "self")
        return name in fields or name in methods

    def _role_defines_method(self, role_name: str, method_name: str, *, static_only: bool = False) -> bool:
        for cls in self._role_lineage(role_name):
            for m in cls.methods:
                if m.name == method_name and (not static_only or m.is_static):
                    return True
        return False

    def _ident_span(self, name: str, line: int, *, after_dot: Optional[bool] = None, consume: bool = True) -> tuple[int, int]:
        if self._active_moan_bounds is not None:
            ms, me = self._active_moan_bounds
            return self.locator.span_for_ident(
                name, line, after_dot=after_dot, consume=consume, after_pos=ms, before_pos=me
            )
        return self.locator.span_for_ident(name, line, after_dot=after_dot, consume=consume)

    def _check_definable_name(self, name: str, start: int, end: int, label_ko: str, label_en: str, *, allow_existing_var: bool = False, line: Optional[int] = None) -> None:
        if name in RESERVED_GLOBAL_TYPE_NAMES:
            self._add(
                start,
                end,
                msg(
                    f"예약된 전역 타입/예외 이름 '{name}'은(는) {label_ko} 이름으로 사용할 수 없습니다.",
                    f"Reserved global type/error name '{name}' cannot be used as a {label_en} name.",
                ),
                "chastity-violation",
                "ChastityViolationError",
                line_override=line,
            )
            return
        cur_scope = self.scope_stack[-1]
        existing = cur_scope.get(name)
        if existing is not None and not allow_existing_var:
            if isinstance(existing, _VarSym) and (existing.is_const or existing.is_module_alias):
                if id(existing) in self.predeclared_ids:
                    return
                self._add(
                    start,
                    end,
                    msg(
                        f"chastity 상수 '{name}'은(는) 같은 스코프에서 다시 선언할 수 없습니다.",
                        f"chastity constant '{name}' cannot be redeclared in the same scope.",
                    ),
                    "chastity-violation",
                    "ChastityViolationError",
                    line_override=line,
                )

    def _infer_expr_type(self, expr: Any) -> Optional[str]:
        if isinstance(expr, LiteralExpr):
            if isinstance(expr.value, bool):
                return "Bool"
            if isinstance(expr.value, (int, float)):
                return "Number"
            if isinstance(expr.value, str):
                return "String"
            if expr.value is None:
                return "Dry"
        if isinstance(expr, MoanStringExpr):
            return "String"
        if isinstance(expr, (ListExpr, RangeExpr)):
            return "List"
        if isinstance(expr, DictExpr):
            return "Dict"
        if isinstance(expr, VarExpr):
            if expr.name == "self" and self.current_role:
                return f"role:{self.current_role}"
            if expr.name == "master" and self.current_role:
                r = self.roles_by_name.get(self.current_role)
                if r and r.parent_name:
                    return f"master:{r.parent_name}"
                return None
            sym = self._lookup(expr.name)
            if isinstance(sym, _VarSym):
                if sym.is_module_alias and sym.module_path:
                    return f"module:{sym.module_path}"
                return sym.inferred_type
            if isinstance(sym, _RoleSym):
                return f"roletype:{sym.name}"
            if isinstance(sym, _FuncSym):
                return "Pose"
            if isinstance(sym, _ContractSym):
                return "Contract"
            if expr.name in _BUILTIN_TYPE_SET:
                return "Type"
            if expr.name in _ALL_ERROR_SET:
                return "ErrorType"
            return None
        if isinstance(expr, MemberExpr):
            recv = self._infer_expr_type(expr.obj)
            if recv and recv.startswith("module:"):
                mod_path = recv[len("module:") :]
                ext = self._get_external_module(mod_path)
                if ext and expr.attr in ext.exports:
                    ex_sym = ext.exports[expr.attr]
                    if isinstance(ex_sym, _RoleSym):
                        return f"roletype:{ex_sym.name}"
                    if isinstance(ex_sym, _FuncSym):
                        return "Pose"
                    if isinstance(ex_sym, _ContractSym):
                        return "Contract"
            return None
        if isinstance(expr, CallExpr):
            if isinstance(expr.callee, VarExpr):
                cname = expr.callee.name
                if cname in _CAST_TYPE_NAMES:
                    return cname
                if cname == "harem":
                    return "Harem"
                if cname == "cuffs":
                    return "Cuffs"
                if cname == "partner":
                    return "Partner"
                if cname == "orgy":
                    return "Orgy"
                if cname == "taste":
                    return "String"
                sym = self._lookup(cname)
                if isinstance(sym, _RoleSym):
                    return f"role:{sym.name}"
                if isinstance(sym, _VarSym) and sym.is_role_ref:
                    return f"role:{sym.is_role_ref}"
        return None

    def _build_role_ctor_spec(self, role: _RoleSym, extra_roles: Optional[dict[str, _RoleSym]] = None) -> _CallSpec:
        lineage = self._role_lineage(role.name)
        if not lineage:
            chain: list[_RoleSym] = []
            seen: set[str] = set()
            cur: Optional[_RoleSym] = role
            while cur is not None and cur.name not in seen:
                seen.add(cur.name)
                chain.append(cur)
                if not cur.parent_name:
                    break
                cur = (extra_roles or {}).get(cur.parent_name) or self.roles_by_name.get(cur.parent_name)
            chain.reverse()
            lineage = chain
        for cls in reversed(lineage):
            for m in cls.methods:
                if not m.is_static and m.name == "init":
                    return m.call_spec(role.name)
        # Auto-constructor collects non-static fields across lineage (parent -> child)
        field_order: list[str] = []
        field_has_def: dict[str, bool] = {}
        for cls in lineage:
            for f in cls.fields:
                if f.is_static:
                    continue
                if f.name not in field_has_def:
                    field_order.append(f.name)
                field_has_def[f.name] = True
        return _fixed_spec(
            role.name,
            [(fname, field_has_def[fname], False) for fname in field_order],
        )

    def _resolve_call_spec(self, callee: Any) -> Optional[_CallSpec]:
        if isinstance(callee, VarExpr):
            name = callee.name
            sym = self._lookup(name)
            if sym is not None:
                if isinstance(sym, _FuncSym):
                    return sym.call_spec()
                if isinstance(sym, _RoleSym):
                    return self._build_role_ctor_spec(sym)
                if isinstance(sym, _VarSym):
                    if sym.call_spec is not None:
                        return sym.call_spec
                    if sym.is_module_alias:
                        return _non_callable_spec(
                            name,
                            f"LustTypeError: 모듈 '{name}'은(는) 호출할 수 없습니다.",
                            f"LustTypeError: Module '{name}' is not callable.",
                        )
                    if sym.is_const and sym.inferred_type in _NON_CALLABLE_BUILTIN_TYPES | _CAST_TYPE_NAMES:
                        return _non_callable_spec(
                            name,
                            f"LustTypeError: '{name}' ({sym.inferred_type})은(는) 호출할 수 없습니다.",
                            f"LustTypeError: '{name}' ({sym.inferred_type}) is not callable.",
                        )
                    return None
                if isinstance(sym, _ContractSym):
                    return _non_callable_spec(
                        name,
                        f"LustTypeError: contract '{name}'은(는) 호출할 수 없습니다.",
                        f"LustTypeError: Contract '{name}' is not callable.",
                    )
                return None
            if self._is_implicit_role_member(name):
                return None
            if name in _BUILTIN_CALL_SPECS:
                return _BUILTIN_CALL_SPECS[name]
            if name in _CAST_TYPE_NAMES:
                return _var_spec(name, 0, 1, allow_kw=False)
            if name in _NON_CALLABLE_BUILTIN_TYPES or name in _ALL_ERROR_SET:
                return _non_callable_spec(
                    name,
                    f"LustTypeError: '{name}'은(는) 호출할 수 없는 타입입니다.",
                    f"LustTypeError: Type '{name}' is not callable.",
                )
            return None

        if isinstance(callee, MemberExpr):
            recv_type = self._infer_expr_type(callee.obj)
            if not recv_type:
                return None
            if recv_type.startswith("module:"):
                mod_path = recv_type[len("module:") :]
                std_mod = self.stdlib.get(mod_path)
                if std_mod is not None and callee.attr in std_mod:
                    return std_mod[callee.attr]
                ext = self._get_external_module(mod_path)
                if ext and ext.parsed_ok and callee.attr in ext.exports:
                    ex = ext.exports[callee.attr]
                    if isinstance(ex, _FuncSym):
                        return ex.call_spec()
                    if isinstance(ex, _RoleSym):
                        return self._build_role_ctor_spec(ex)
                return None
            if recv_type.startswith("role:"):
                rname = recv_type[len("role:") :]
                mode = "self" if rname == self.current_role and self.role_context == "instance" else "external"
                _, methods = self._get_role_members(rname, mode)
                if callee.attr in methods:
                    return methods[callee.attr].call_spec(rname)
                return None
            if recv_type.startswith("roletype:"):
                rname = recv_type[len("roletype:") :]
                _, methods = self._get_role_members(rname, "static")
                if callee.attr in methods:
                    return methods[callee.attr].call_spec(rname)
                return None
            if recv_type.startswith("master:"):
                pname = recv_type[len("master:") :]
                _, methods = self._get_role_members(pname, "master")
                if callee.attr in methods:
                    return methods[callee.attr].call_spec(pname)
                return None
        return None

    def _validate_call(self, expr: CallExpr) -> None:
        spec = self._resolve_call_spec(expr.callee)
        if spec is None:
            return
        if isinstance(expr.callee, MemberExpr):
            start, end = self._ident_span(expr.callee.attr, expr.callee.line, after_dot=True, consume=False)
        elif isinstance(expr.callee, VarExpr):
            start, end = self._ident_span(expr.callee.name, expr.callee.line, after_dot=False, consume=False)
        else:
            start, end = self.locator.line_fallback(expr.line)

        if spec.non_callable:
            self._add(
                start,
                end,
                msg(spec.non_callable_msg_ko, spec.non_callable_msg_en),
                "not-callable",
                "LustTypeError",
                line_override=expr.line,
            )
            return

        pos_args = [a for a in expr.args if not isinstance(a, KeywordArg)]
        kw_args = [a for a in expr.args if isinstance(a, KeywordArg)]
        pos_count = len(pos_args)

        if not kw_args and not spec.params:
            if pos_count < spec.min_pos or (spec.max_pos is not None and pos_count > spec.max_pos):
                if spec.max_pos is None:
                    range_txt_ko = f"최소 {spec.min_pos}개"
                    range_txt_en = f"at least {spec.min_pos}"
                elif spec.min_pos == spec.max_pos:
                    range_txt_ko = f"{spec.min_pos}개"
                    range_txt_en = f"{spec.min_pos}"
                else:
                    range_txt_ko = f"{spec.min_pos}~{spec.max_pos}개"
                    range_txt_en = f"{spec.min_pos}-{spec.max_pos}"
                self._add(
                    start,
                    end,
                    msg(
                        f"'{spec.label}()'은(는) {range_txt_ko}의 인자를 받지만 {pos_count}개가 전달되었습니다.",
                        f"'{spec.label}()' expects {range_txt_en} argument(s), but {pos_count} were given.",
                    ),
                    "arg-count",
                    "LustTypeError",
                    line_override=expr.line,
                )
            return

        if kw_args and not spec.allow_kw:
            kw = kw_args[0]
            k_start, k_end = self._ident_span(kw.name, kw.line, after_dot=False, consume=False)
            self._add(
                k_start,
                k_end,
                msg(
                    f"'{spec.label}()'은(는) 키워드 인자를 받지 않습니다.",
                    f"'{spec.label}()' does not accept keyword arguments.",
                ),
                "unexpected-kwarg",
                "LustTypeError",
                line_override=kw.line,
            )
            return

        if spec.params:
            if pos_count > len(spec.params):
                self._add(
                    start,
                    end,
                    msg(
                        f"'{spec.label}()'은(는) 최대 {len(spec.params)}개의 위치 인자를 받지만 {pos_count}개가 전달되었습니다.",
                        f"'{spec.label}()' accepts at most {len(spec.params)} positional argument(s), got {pos_count}.",
                    ),
                    "arg-count",
                    "LustTypeError",
                    line_override=expr.line,
                )
                return

            bound: set[str] = {spec.params[i][0] for i in range(pos_count)}
            param_map = {p[0]: (idx, p[1], p[2]) for idx, p in enumerate(spec.params)}
            for kw in kw_args:
                if kw.name not in param_map:
                    if not spec.allow_any_kw:
                        k_start, k_end = self._ident_span(kw.name, kw.line, after_dot=False, consume=False)
                        self._add(
                            k_start,
                            k_end,
                            msg(
                                f"'{spec.label}()'에 알 수 없는 키워드 인자 '{kw.name}'입니다.",
                                f"Unexpected keyword argument '{kw.name}' for '{spec.label}()'.",
                            ),
                            "unexpected-kwarg",
                            "LustTypeError",
                            line_override=kw.line,
                        )
                    continue
                _, _, pos_only = param_map[kw.name]
                if pos_only:
                    k_start, k_end = self._ident_span(kw.name, kw.line, after_dot=False, consume=False)
                    self._add(
                        k_start,
                        k_end,
                        msg(
                            f"'{spec.label}()'의 매개변수 '{kw.name}'은(는) 위치 인자로만 전달할 수 있습니다.",
                            f"Parameter '{kw.name}' of '{spec.label}()' is positional-only.",
                        ),
                        "pos-only-kwarg",
                        "LustTypeError",
                        line_override=kw.line,
                    )
                    continue
                if kw.name in bound:
                    k_start, k_end = self._ident_span(kw.name, kw.line, after_dot=False, consume=False)
                    self._add(
                        k_start,
                        k_end,
                        msg(
                            f"'{spec.label}()'의 인자 '{kw.name}'이(가) 중복 지정되었습니다.",
                            f"Duplicate argument '{kw.name}' for '{spec.label}()'.",
                        ),
                        "duplicate-kwarg",
                        "LustTypeError",
                        line_override=kw.line,
                    )
                    continue
                bound.add(kw.name)

            missing = [p_name for p_name, has_def, _ in spec.params if not has_def and p_name not in bound]
            if missing:
                self._add(
                    start,
                    end,
                    msg(
                        f"'{spec.label}()'의 필수 인자가 누락되었습니다: {', '.join(missing)}",
                        f"Missing required argument(s) for '{spec.label}()': {', '.join(missing)}.",
                    ),
                    "missing-arg",
                    "LustTypeError",
                    line_override=expr.line,
                )
        elif pos_count < spec.min_pos or (spec.max_pos is not None and pos_count > spec.max_pos):
            self._add(
                start,
                end,
                msg(
                    f"'{spec.label}()'은(는) 최소 {spec.min_pos}개의 위치 인자가 필요하지만 {pos_count}개가 전달되었습니다.",
                    f"'{spec.label}()' requires at least {spec.min_pos} positional argument(s), got {pos_count}.",
                ),
                "arg-count",
                "LustTypeError",
                line_override=expr.line,
            )

    def _check_expr(self, expr: Any, *, is_stmt_head: bool = False) -> None:
        if expr is None:
            return
        if isinstance(expr, LiteralExpr):
            return
        if isinstance(expr, MoanStringExpr):
            # Narrow locator to this MOAN_STRING token if available
            ms_idx = self.locator.find_on_line(expr.line, kind="MOAN_STRING", consume=False)
            prev_bounds = self._active_moan_bounds
            if ms_idx is not None:
                ms_tok = self.tokens[ms_idx]
                self._active_moan_bounds = (ms_tok.start, ms_tok.end)
            try:
                for kind, part in expr.parts:
                    if kind == "expr":
                        self._check_expr(part)
            finally:
                self._active_moan_bounds = prev_bounds
            return
        if isinstance(expr, ListExpr):
            for el in expr.elements:
                self._check_expr(el)
            return
        if isinstance(expr, DictExpr):
            for k, v in expr.entries:
                self._check_expr(k)
                self._check_expr(v)
            return
        if isinstance(expr, UnaryExpr):
            self._check_expr(expr.operand)
            return
        if isinstance(expr, BinaryExpr):
            self._check_expr(expr.left)
            self._check_expr(expr.right)
            return
        if isinstance(expr, TernaryExpr):
            self._check_expr(expr.condition)
            self._check_expr(expr.true_expr)
            self._check_expr(expr.false_expr)
            return
        if isinstance(expr, RangeExpr):
            self._check_expr(expr.start)
            self._check_expr(expr.end)
            if expr.step is not None:
                self._check_expr(expr.step)
            return
        if isinstance(expr, FitsExpr):
            self._check_expr(expr.expr)
            self._check_expr(expr.target)
            return
        if isinstance(expr, IndexExpr):
            self._check_expr(expr.obj)
            self._check_expr(expr.index)
            return
        if isinstance(expr, MemberExpr):
            self._check_expr(expr.obj)
            recv_type = self._infer_expr_type(expr.obj)
            attr_start, attr_end = self._ident_span(expr.attr, expr.line, after_dot=True, consume=True)

            # Check stdlib module member
            if recv_type and recv_type.startswith("module:"):
                mod_path = recv_type[len("module:") :]
                if mod_path in self.stdlib:
                    members = self.stdlib[mod_path]
                    if expr.attr not in members:
                        suggestion = _suggest_closest(expr.attr, list(members.keys()))
                        qf = (
                            (
                                msg(f"'.{suggestion}'(으)로 수정", f"Change to '.{suggestion}'"),
                                attr_start,
                                attr_end,
                                suggestion,
                            )
                            if suggestion
                            else None
                        )
                        hint = (
                            msg(f" ('{suggestion}'을(를) 의도하셨나요?)", f" (Did you mean '{suggestion}'?)")
                            if suggestion
                            else ""
                        )
                        self._add(
                            attr_start,
                            attr_end,
                            msg(
                                f"표준 모듈 '{mod_path}'에 '{expr.attr}' 멤버가 없습니다.{hint}",
                                f"Standard module '{mod_path}' has no member '{expr.attr}'.{hint}",
                            ),
                            "unknown-module-member",
                            "ModuleInviteError",
                            quick_fix=qf,
                            line_override=expr.line,
                        )
                    return
                ext = self._get_external_module(mod_path)
                if ext and ext.parsed_ok:
                    if expr.attr in ext.locked_names:
                        self._add(
                            attr_start,
                            attr_end,
                            msg(
                                f"모듈 '{mod_path}'의 비공개(locked) 멤버 '{expr.attr}'에는 접근할 수 없습니다.",
                                f"Cannot access locked (private) member '{expr.attr}' of module '{mod_path}'.",
                            ),
                            "boundary-violation",
                            "BoundaryViolationError",
                            line_override=expr.line,
                        )
                        return
                    if expr.attr not in ext.exports:
                        suggestion = _suggest_closest(expr.attr, list(ext.exports.keys()))
                        qf = (
                            (
                                msg(f"'.{suggestion}'(으)로 수정", f"Change to '.{suggestion}'"),
                                attr_start,
                                attr_end,
                                suggestion,
                            )
                            if suggestion
                            else None
                        )
                        hint = (
                            msg(f" ('{suggestion}'을(를) 의도하셨나요?)", f" (Did you mean '{suggestion}'?)")
                            if suggestion
                            else ""
                        )
                        self._add(
                            attr_start,
                            attr_end,
                            msg(
                                f"모듈 '{mod_path}'에 '{expr.attr}' 멤버가 없습니다.{hint}",
                                f"Module '{mod_path}' has no member '{expr.attr}'.{hint}",
                            ),
                            "unknown-module-member",
                            "ModuleInviteError",
                            quick_fix=qf,
                            line_override=expr.line,
                        )
                    return

            # Check forbidden methods unless receiver is a user role defining that method
            if expr.attr in _FORBIDDEN_METHODS:
                skip = False
                if recv_type and (
                    recv_type.startswith("role:")
                    or recv_type.startswith("roletype:")
                    or recv_type.startswith("master:")
                ):
                    rname = recv_type.split(":", 1)[1]
                    if self._role_defines_method(rname, expr.attr, static_only=recv_type.startswith("roletype:")):
                        skip = True
                if not skip:
                    rep, ko_msg, en_msg = _FORBIDDEN_METHODS[expr.attr]
                    self._add(
                        attr_start,
                        attr_end,
                        msg(ko_msg, en_msg),
                        "forbidden-method",
                        "LustTypeError",
                        quick_fix=(
                            msg(f"'.{rep}'(으)로 변경", f"Replace with '.{rep}'"),
                            attr_start,
                            attr_end,
                            rep,
                        ),
                        line_override=expr.line,
                    )
            return

        if isinstance(expr, CallExpr):
            is_forbidden_builtin = False
            if isinstance(expr.callee, VarExpr):
                cname = expr.callee.name
                if (
                    self._lookup(cname) is None
                    and not self._is_implicit_role_member(cname)
                    and cname in _FORBIDDEN_BUILTINS
                ):
                    is_forbidden_builtin = True
                    rep, ko_msg, en_msg = _FORBIDDEN_BUILTINS[cname]
                    c_start, c_end = self._ident_span(cname, expr.callee.line, after_dot=False, consume=True)
                    qf = (
                        None
                        if cname == "len"
                        else (msg(f"'{cname}'을(를) '{rep}'로 변경", f"Replace '{cname}' with '{rep}'"), c_start, c_end, rep)
                    )
                    self._add(
                        c_start,
                        c_end,
                        msg(ko_msg, en_msg),
                        "forbidden-builtin",
                        "LustNameError",
                        quick_fix=qf,
                        line_override=expr.callee.line,
                    )
                else:
                    self._check_expr(expr.callee, is_stmt_head=is_stmt_head)
            else:
                self._check_expr(expr.callee)
            for a in expr.args:
                if isinstance(a, KeywordArg):
                    self._check_expr(a.value)
                else:
                    self._check_expr(a)
            if not is_forbidden_builtin:
                self._validate_call(expr)
            return

        if isinstance(expr, OneNightExpr):
            self.scope_stack.append({})
            try:
                for p in expr.params:
                    if p.default is not None:
                        self._check_expr(p.default)
                    ps, pe = self._ident_span(p.name, expr.line, after_dot=False, consume=False)
                    self._check_definable_name(p.name, ps, pe, "매개변수", "parameter", line=expr.line)
                    self._define(p.name, _VarSym(name=p.name, is_const=False))
                if expr.is_block:
                    self._check_block(expr.body)
                else:
                    self._check_expr(expr.body)
            finally:
                self.scope_stack.pop()
            return

        if isinstance(expr, VarExpr):
            name = expr.name
            start, end = self._ident_span(name, expr.line, after_dot=False, consume=True)
            if name in ("self", "master"):
                if self.role_context != "instance":
                    self._add(
                        start,
                        end,
                        msg(
                            f"'{name}'는 role의 인스턴스 메서드(또는 인스턴스 필드 초기화식) 내부에서만 사용할 수 있습니다.",
                            f"'{name}' can only be used inside a role instance method (or instance field initializer).",
                        ),
                        "undefined-identifier",
                        "LustNameError",
                        line_override=expr.line,
                    )
                return

            if self._lookup(name) is not None or self._is_implicit_role_member(name):
                return

            if name in _FOREIGN_EXPR_MAP:
                rep, ko_msg, en_msg = _FOREIGN_EXPR_MAP[name]
                self._add(
                    start,
                    end,
                    msg(ko_msg, en_msg),
                    "foreign-literal",
                    "LustNameError",
                    quick_fix=(msg(f"'{name}'을(를) '{rep}'로 변경", f"Replace '{name}' with '{rep}'"), start, end, rep),
                    line_override=expr.line,
                )
                return

            if name in _FOREIGN_STMT_MAP:
                rep, ko_msg, en_msg = _FOREIGN_STMT_MAP[name]
                self._add(
                    start,
                    end,
                    msg(ko_msg, en_msg),
                    "foreign-keyword",
                    "LustNameError",
                    quick_fix=(msg(f"'{name}'을(를) '{rep}'로 변경", f"Replace '{name}' with '{rep}'"), start, end, rep),
                    line_override=expr.line,
                )
                return

            if name in _FORBIDDEN_BUILTINS:
                rep, ko_msg, en_msg = _FORBIDDEN_BUILTINS[name]
                qf = (
                    None
                    if name == "len"
                    else (msg(f"'{name}'을(를) '{rep}'로 변경", f"Replace '{name}' with '{rep}'"), start, end, rep)
                )
                self._add(
                    start,
                    end,
                    msg(ko_msg, en_msg),
                    "forbidden-builtin",
                    "LustNameError",
                    quick_fix=qf,
                    line_override=expr.line,
                )
                return

            if name in _KNOWN_GLOBALS:
                return

            candidates = set(_KNOWN_GLOBALS) | self._all_declared_names()
            if is_stmt_head:
                candidates.update(_KEYWORD_SET)
            suggestion = _suggest_closest(name, candidates)
            qf = (
                (msg(f"'{suggestion}'(으)로 수정", f"Change to '{suggestion}'"), start, end, suggestion)
                if suggestion
                else None
            )
            hint = (
                msg(f" ('{suggestion}'을(를) 의도하셨나요?)", f" (Did you mean '{suggestion}'?)")
                if suggestion
                else ""
            )
            self._add(
                start,
                end,
                msg(
                    f"정의되지 않은 이름입니다: '{name}'{hint}",
                    f"Undefined identifier: '{name}'.{hint}",
                ),
                "undefined-identifier",
                "LustNameError",
                quick_fix=qf,
                line_override=expr.line,
            )

    def _check_target_mutability(self, target: Any, line: int) -> None:
        if isinstance(target, VarExpr):
            sym = self._lookup(target.name)
            if isinstance(sym, _VarSym) and (sym.is_const or sym.is_module_alias):
                if self.explicit_chastity_catch_depth > 0:
                    return
                s, e = self._ident_span(target.name, target.line, after_dot=False, consume=False)
                if sym.is_module_alias:
                    self._add(
                        s,
                        e,
                        msg(
                            f"모듈 별칭 '{target.name}'(chastity)에는 다시 대입할 수 없습니다.",
                            f"Cannot reassign module alias '{target.name}' (chastity constant).",
                        ),
                        "chastity-violation",
                        "ChastityViolationError",
                        line_override=line,
                    )
                else:
                    self._add(
                        s,
                        e,
                        msg(
                            f"chastity 상수 '{target.name}'에는 다시 대입할 수 없습니다.",
                            f"Cannot reassign chastity constant '{target.name}'.",
                        ),
                        "chastity-violation",
                        "ChastityViolationError",
                        line_override=line,
                    )
        elif isinstance(target, MemberExpr):
            if self.explicit_chastity_catch_depth > 0:
                return
            recv_type = self._infer_expr_type(target.obj)
            if recv_type and recv_type.startswith("role:"):
                rname = recv_type[len("role:") :]
                mode = "self" if rname == self.current_role and self.role_context == "instance" else "external"
                fields, _ = self._get_role_members(rname, mode)
                fi = fields.get(target.attr)
                if fi and fi.is_const:
                    s, e = self._ident_span(target.attr, target.line, after_dot=True, consume=False)
                    self._add(
                        s,
                        e,
                        msg(
                            f"chastity 상수 필드 '{rname}.{target.attr}'에는 다시 대입할 수 없습니다.",
                            f"Cannot reassign chastity constant field '{rname}.{target.attr}'.",
                        ),
                        "chastity-violation",
                        "ChastityViolationError",
                        line_override=line,
                    )

    def _check_same_line_suspicious(self, prev_stmt: Any, cur_stmt: Any, prev_min_off: int) -> int:
        prev_line = getattr(prev_stmt, "line", -1)
        cur_line = getattr(cur_stmt, "line", -1)
        if prev_line <= 0 or cur_line != prev_line:
            return -1
        prev_tok = self.locator.first_token_of_stmt(prev_stmt, prev_line, min_offset=prev_min_off)
        if prev_tok is None:
            return -1
        cur_tok = self.locator.first_token_of_stmt(cur_stmt, cur_line, min_offset=prev_tok.end)
        if cur_tok is None:
            return prev_tok.start
        if self.locator.has_semi_on_line_between(prev_line, prev_tok.start, cur_tok.start):
            return cur_tok.start

        # Case 1: Missing parentheses on call: `moan "hi"`
        if isinstance(prev_stmt, ExprStmt) and isinstance(prev_stmt.expr, VarExpr):
            pname = prev_stmt.expr.name
            sym = self._lookup(pname)
            is_callable_name = (
                pname in _ALL_BUILTIN_SET
                or pname in _CAST_TYPE_NAMES
                or isinstance(sym, (_FuncSym, _RoleSym))
                or (isinstance(sym, _VarSym) and (sym.call_spec is not None or sym.is_role_ref is not None))
            )
            if is_callable_name and isinstance(cur_stmt, ExprStmt) and isinstance(
                cur_stmt.expr, (LiteralExpr, MoanStringExpr, VarExpr, ListExpr, DictExpr, UnaryExpr)
            ):
                self._add(
                    prev_tok.start,
                    cur_tok.end,
                    msg(
                        f"함수 호출에 괄호가 빠진 것 같습니다: '{pname}(...)' 형식으로 작성하세요.",
                        f"Possible missing parentheses for call: write '{pname}(...)'.",
                    ),
                    "suspicious-statement",
                    "SyntaxWarning",
                    severity="warning",
                    line_override=cur_line,
                )
                return cur_tok.start

        # Case 2: Missing '=' in `touch x 1`
        if isinstance(prev_stmt, VarDeclStmt) and not prev_stmt.is_const and prev_stmt.value is None:
            if isinstance(cur_stmt, ExprStmt) and isinstance(
                cur_stmt.expr, (LiteralExpr, MoanStringExpr, VarExpr, ListExpr, DictExpr, BinaryExpr, UnaryExpr, RangeExpr)
            ):
                self._add(
                    cur_tok.start,
                    cur_tok.end,
                    msg(
                        f"'touch {prev_stmt.name} = ...'에서 '='가 빠진 것 같습니다.",
                        f"Possible missing '=' in 'touch {prev_stmt.name} = ...'.",
                    ),
                    "suspicious-statement",
                    "SyntaxWarning",
                    severity="warning",
                    line_override=cur_line,
                )
                return cur_tok.start

        # Case 3: Dangling pure literal on same line without ';' or operator: `touch x = 1 2 3`
        if isinstance(cur_stmt, ExprStmt) and isinstance(
            cur_stmt.expr, (LiteralExpr, MoanStringExpr, ListExpr, DictExpr, RangeExpr)
        ):
            self._add(
                cur_tok.start,
                cur_tok.end,
                msg(
                    "같은 줄에 세미콜론(';')이나 연산자 없이 이어진 값 표현식이 있습니다.",
                    "Unexpected literal expression on the same line without ';' or an operator.",
                ),
                "suspicious-statement",
                "SyntaxWarning",
                severity="warning",
                line_override=cur_line,
            )
        return cur_tok.start

    def _check_block(self, stmts: list[Any]) -> None:
        saved_roles = dict(self.roles_by_name)
        saved_contracts = dict(self.contracts_by_name)
        saw_climax = False
        prev_stmt: Any = None
        prev_min_off = -1
        try:
            for stmt in stmts:
                if saw_climax:
                    line = getattr(stmt, "line", 1)
                    tok = self.locator.first_token_of_stmt(stmt, line)
                    s, e = (tok.start, tok.end) if tok else self.locator.line_fallback(line)
                    self._add(
                        s,
                        e,
                        msg(
                            "같은 블록 내 climax 뒤에 도달할 수 없는 코드가 있습니다.",
                            "Unreachable code after climax in the same block.",
                        ),
                        "premature-climax",
                        "PrematureClimaxError",
                        line_override=line,
                    )
                if prev_stmt is not None:
                    prev_min_off = self._check_same_line_suspicious(prev_stmt, stmt, prev_min_off)
                else:
                    line = getattr(stmt, "line", -1)
                    tok = self.locator.first_token_of_stmt(stmt, line) if line > 0 else None
                    prev_min_off = tok.start if tok else -1
                self._check_stmt(stmt, is_locked=False)
                prev_stmt = stmt
                if isinstance(stmt, ClimaxStmt):
                    saw_climax = True
        finally:
            self.roles_by_name = saved_roles
            self.contracts_by_name = saved_contracts

    def _check_position_body(self, stmt: PositionDecl) -> None:
        self.scope_stack.append({})
        try:
            for p in stmt.params:
                if p.default is not None:
                    self._check_expr(p.default)
                ps, pe = self._ident_span(p.name, stmt.line, after_dot=False, consume=False)
                self._check_definable_name(p.name, ps, pe, "매개변수", "parameter", line=stmt.line)
                self._define(p.name, _VarSym(name=p.name, is_const=False))
            self._check_block(stmt.body)
        finally:
            self.scope_stack.pop()

    def _check_role_member_bodies(self, stmt: RoleDecl) -> None:
        prev_role = self.current_role
        prev_ctx = self.role_context
        self.current_role = stmt.name
        try:
            self.role_context = "instance"
            for f in stmt.fields:
                if not f.is_static and f.init is not None:
                    self._check_expr(f.init)
            for m in stmt.methods:
                self.role_context = "static" if m.is_static else "instance"
                prev_frame = self.role_method_frame_idx
                self.role_method_frame_idx = len(self.scope_stack)
                self.scope_stack.append({})
                try:
                    for p in m.params:
                        if p.default is not None:
                            self._check_expr(p.default)
                        ps, pe = self._ident_span(p.name, m.line, after_dot=False, consume=False)
                        self._check_definable_name(p.name, ps, pe, "매개변수", "parameter", line=m.line)
                        self._define(p.name, _VarSym(name=p.name, is_const=False))
                    self._check_block(m.body)
                finally:
                    self.scope_stack.pop()
                    self.role_method_frame_idx = prev_frame
        finally:
            self.current_role = prev_role
            self.role_context = prev_ctx

    def _check_stmt(self, stmt: Any, *, is_locked: bool) -> None:
        if isinstance(stmt, LockedDeclStmt):
            self._check_stmt(stmt.decl, is_locked=True)
            return

        if isinstance(stmt, ForeplayStmt):
            if not stmt.has_aftercare:
                cs, ce = self.locator.span_for_foreplay_close(stmt.line)
                close_line, _ = self.mapper._line_col_utf16(cs)
                self._add(
                    cs,
                    ce,
                    msg(
                        "foreplay 블록 끝에 aftercare가 누락되었습니다.",
                        "Missing 'aftercare' at the end of foreplay block.",
                    ),
                    "no-aftercare",
                    "NoAftercareWarning",
                    severity="warning",
                    quick_fix=(
                        msg("aftercare 키워드 추가", "Add 'aftercare' keyword"),
                        ce,
                        ce,
                        " aftercare",
                    ),
                    line_override=close_line,
                )
            reuse_root = len(self.scope_stack) == 1
            prev_in_fp = self.in_foreplay
            if not reuse_root:
                self.scope_stack.append({})
            self.in_foreplay = True
            try:
                self._check_block(stmt.body)
            finally:
                self.in_foreplay = prev_in_fp
                if not reuse_root:
                    self.scope_stack.pop()
            return

        if isinstance(stmt, InviteStmt):
            alias = stmt.alias or _default_module_alias(stmt.module_path)
            if stmt.alias:
                a_start, a_end = self._ident_span(stmt.alias, stmt.line, after_dot=False, consume=False)
            else:
                a_start, a_end = self.locator.span_for_string_after_keyword("INVITE", stmt.line)
            self._check_definable_name(alias, a_start, a_end, "모듈 별칭", "module alias", line=stmt.line)

            # Validate module existence
            if stmt.module_path.startswith("std/"):
                if stmt.module_path not in self.stdlib:
                    ps, pe = self.locator.span_for_string_after_keyword("INVITE", stmt.line)
                    self._add(
                        ps,
                        pe,
                        msg(
                            f"표준 모듈을 찾을 수 없습니다: '{stmt.module_path}'",
                            f"Standard module not found: '{stmt.module_path}'.",
                        ),
                        "unknown-module",
                        "ModuleInviteError",
                        line_override=stmt.line,
                    )
            elif self.workspace_files is not None:
                ext = self._get_external_module(stmt.module_path)
                if ext is None:
                    ps, pe = self.locator.span_for_string_after_keyword("INVITE", stmt.line)
                    self._add(
                        ps,
                        pe,
                        msg(
                            f"모듈을 찾을 수 없습니다: '{stmt.module_path}'",
                            f"Module not found: '{stmt.module_path}'.",
                        ),
                        "unknown-module",
                        "ModuleInviteError",
                        line_override=stmt.line,
                    )

            self.imports_by_alias[alias] = stmt.module_path
            self._define(
                alias,
                _VarSym(
                    name=alias,
                    is_const=True,
                    is_module_alias=True,
                    module_path=stmt.module_path,
                    inferred_type=f"module:{stmt.module_path}",
                ),
            )
            return

        if isinstance(stmt, FromInviteStmt):
            is_std = stmt.module_path in self.stdlib
            std_mod = self.stdlib.get(stmt.module_path)
            ext: Optional[_ExternalModuleInfo] = None

            if stmt.module_path.startswith("std/") and not is_std:
                ps, pe = self.locator.span_for_string_after_keyword("FROM", stmt.line)
                self._add(
                    ps,
                    pe,
                    msg(
                        f"표준 모듈을 찾을 수 없습니다: '{stmt.module_path}'",
                        f"Standard module not found: '{stmt.module_path}'.",
                    ),
                    "unknown-module",
                    "ModuleInviteError",
                    line_override=stmt.line,
                )
            elif not is_std and self.workspace_files is not None:
                ext = self._get_external_module(stmt.module_path)
                if ext is None:
                    ps, pe = self.locator.span_for_string_after_keyword("FROM", stmt.line)
                    self._add(
                        ps,
                        pe,
                        msg(
                            f"모듈을 찾을 수 없습니다: '{stmt.module_path}'",
                            f"Module not found: '{stmt.module_path}'.",
                        ),
                        "unknown-module",
                        "ModuleInviteError",
                        line_override=stmt.line,
                    )

            for orig, bind in stmt.items:
                orig_s, orig_e = self._ident_span(orig, stmt.line, after_dot=False, consume=False)
                bind_s, bind_e = self._ident_span(bind, stmt.line, after_dot=False, consume=False)
                call_spec: Optional[_CallSpec] = None
                role_ref: Optional[str] = None
                inferred: Optional[str] = None

                if std_mod is not None:
                    if orig not in std_mod:
                        suggestion = _suggest_closest(orig, list(std_mod.keys()))
                        qf = (
                            (msg(f"'{suggestion}'(으)로 수정", f"Change to '{suggestion}'"), orig_s, orig_e, suggestion)
                            if suggestion
                            else None
                        )
                        hint = (
                            msg(f" ('{suggestion}'을(를) 의도하셨나요?)", f" (Did you mean '{suggestion}'?)")
                            if suggestion
                            else ""
                        )
                        self._add(
                            orig_s,
                            orig_e,
                            msg(
                                f"표준 모듈 '{stmt.module_path}'에 '{orig}' 멤버가 없습니다.{hint}",
                                f"Standard module '{stmt.module_path}' has no member '{orig}'.{hint}",
                            ),
                            "unknown-module-member",
                            "ModuleInviteError",
                            quick_fix=qf,
                            line_override=stmt.line,
                        )
                    else:
                        call_spec = std_mod[orig]
                        if (stmt.module_path, orig) in _STDLIB_CONSTANTS:
                            inferred = "Number"
                        elif call_spec is not None and not call_spec.non_callable:
                            inferred = "Pose"
                elif ext is not None and ext.parsed_ok:
                    if orig in ext.locked_names:
                        self._add(
                            orig_s,
                            orig_e,
                            msg(
                                f"모듈 '{stmt.module_path}'의 비공개(locked) 멤버 '{orig}'은(는) 가져올 수 없습니다.",
                                f"Cannot invite locked (private) member '{orig}' from module '{stmt.module_path}'.",
                            ),
                            "boundary-violation",
                            "BoundaryViolationError",
                            line_override=stmt.line,
                        )
                    elif orig not in ext.exports:
                        suggestion = _suggest_closest(orig, list(ext.exports.keys()))
                        hint = (
                            msg(f" ('{suggestion}'을(를) 의도하셨나요?)", f" (Did you mean '{suggestion}'?)")
                            if suggestion
                            else ""
                        )
                        self._add(
                            orig_s,
                            orig_e,
                            msg(
                                f"모듈 '{stmt.module_path}'에 '{orig}' 멤버가 없습니다.{hint}",
                                f"Module '{stmt.module_path}' has no member '{orig}'.{hint}",
                            ),
                            "unknown-module-member",
                            "ModuleInviteError",
                            line_override=stmt.line,
                        )
                    else:
                        ex_sym = ext.exports[orig]
                        if isinstance(ex_sym, _FuncSym):
                            call_spec = ex_sym.call_spec()
                            inferred = "Pose"
                        elif isinstance(ex_sym, _RoleSym):
                            call_spec = self._build_role_ctor_spec(ex_sym)
                            role_ref = ex_sym.name
                            inferred = f"roletype:{ex_sym.name}"

                self._check_definable_name(bind, bind_s, bind_e, "가져온 심볼", "imported symbol", line=stmt.line)
                self._define(
                    bind,
                    _VarSym(
                        name=bind,
                        is_const=True,
                        inferred_type=inferred,
                        call_spec=call_spec,
                        is_role_ref=role_ref,
                    ),
                )
            return

        if isinstance(stmt, VarDeclStmt):
            if stmt.value is not None:
                self._check_expr(stmt.value)
            s, e = self._ident_span(stmt.name, stmt.line, after_dot=False, consume=True)
            self._check_definable_name(
                stmt.name,
                s,
                e,
                "상수" if stmt.is_const else "변수",
                "constant" if stmt.is_const else "variable",
                allow_existing_var=not stmt.is_const,
                line=stmt.line,
            )
            inferred = self._infer_expr_type(stmt.value) if stmt.value is not None else "Dry"
            call_spec = None
            if stmt.is_const and isinstance(stmt.value, OneNightExpr):
                call_spec = _fixed_spec(
                    stmt.name,
                    [(p.name, p.default is not None, False) for p in stmt.value.params],
                )
            self._define(
                stmt.name,
                _VarSym(
                    name=stmt.name,
                    is_const=stmt.is_const,
                    inferred_type=inferred,
                    call_spec=call_spec,
                ),
            )
            return

        if isinstance(stmt, AssignStmt):
            self._check_expr(stmt.value)
            if isinstance(stmt.target, VarExpr):
                self._check_target_mutability(stmt.target, stmt.line)
                self._check_expr(stmt.target, is_stmt_head=True)
            else:
                self._check_target_mutability(stmt.target, stmt.line)
                self._check_expr(stmt.target)
            return

        if isinstance(stmt, CompoundAssignStmt):
            self._check_expr(stmt.value)
            self._check_target_mutability(stmt.target, stmt.line)
            self._check_expr(stmt.target, is_stmt_head=isinstance(stmt.target, VarExpr))
            return

        if isinstance(stmt, PostfixMutateStmt):
            self._check_target_mutability(stmt.target, stmt.line)
            self._check_expr(stmt.target, is_stmt_head=isinstance(stmt.target, VarExpr))
            return

        if isinstance(stmt, ExprStmt):
            self._check_expr(stmt.expr, is_stmt_head=True)
            return

        if isinstance(stmt, ProbeStmt):
            self._check_expr(stmt.condition)
            self.scope_stack.append({})
            try:
                self._check_block(stmt.then_body)
            finally:
                self.scope_stack.pop()
            if stmt.else_body is not None:
                self.scope_stack.append({})
                try:
                    self._check_block(stmt.else_body)
                finally:
                    self.scope_stack.pop()
            return

        if isinstance(stmt, FantasyStmt):
            self._check_expr(stmt.subject)
            for br in stmt.scenes:
                for val_expr in br.values:
                    self._check_expr(val_expr)
                self.scope_stack.append({})
                try:
                    self._check_block(br.body)
                finally:
                    self.scope_stack.pop()
            if stmt.default_body is not None:
                self.scope_stack.append({})
                try:
                    self._check_block(stmt.default_body)
                finally:
                    self.scope_stack.pop()
            return

        if isinstance(stmt, ThrustStmt):
            self._check_expr(stmt.condition)
            self.scope_stack.append({})
            try:
                self._check_block(stmt.body)
            finally:
                self.scope_stack.pop()
            return

        if isinstance(stmt, CaressStmt):
            self._check_expr(stmt.iterable)
            self.scope_stack.append({})
            try:
                fs, fe = self._ident_span(stmt.first_var, stmt.line, after_dot=False, consume=False)
                self._check_definable_name(stmt.first_var, fs, fe, "반복 변수", "loop variable", line=stmt.line)
                self._define(stmt.first_var, _VarSym(name=stmt.first_var))
                if stmt.second_var is not None:
                    ss, se = self._ident_span(stmt.second_var, stmt.line, after_dot=False, consume=False)
                    self._check_definable_name(stmt.second_var, ss, se, "반복 변수", "loop variable", line=stmt.line)
                    self._define(stmt.second_var, _VarSym(name=stmt.second_var))
                self._check_block(stmt.body)
            finally:
                self.scope_stack.pop()
            return

        if isinstance(stmt, PositionDecl):
            is_top = len(self.scope_stack) == 1 and not self.in_foreplay
            fn = self.functions_by_name.get(stmt.name) if is_top else None
            if fn is None:
                fn = _FuncSym(name=stmt.name, params=stmt.params, is_locked=is_locked)
                ns, ne = self._ident_span(stmt.name, stmt.line, after_dot=False, consume=False)
                self._check_definable_name(stmt.name, ns, ne, "함수", "function", line=stmt.line)
                if is_top:
                    self.functions_by_name[stmt.name] = fn
                self._define(stmt.name, fn)
            else:
                ns, ne = self._ident_span(stmt.name, stmt.line, after_dot=False, consume=False)
                if stmt.name in RESERVED_GLOBAL_TYPE_NAMES:
                    self._check_definable_name(stmt.name, ns, ne, "함수", "function", line=stmt.line)
            if is_top:
                self.deferred_top_bodies.append(lambda s=stmt: self._check_position_body(s))
            else:
                self._check_position_body(stmt)
            return

        if isinstance(stmt, ContractDecl):
            is_top = len(self.scope_stack) == 1 and not self.in_foreplay
            ns, ne = self._ident_span(stmt.name, stmt.line, after_dot=False, consume=False)
            self._check_definable_name(stmt.name, ns, ne, "contract", "contract", line=stmt.line)
            csym = _ContractSym(
                name=stmt.name,
                methods=[(m.name, m.params) for m in stmt.methods],
                is_locked=is_locked,
            )
            self.contracts_by_name[stmt.name] = csym
            self._define(stmt.name, csym)
            return

        if isinstance(stmt, RoleDecl):
            is_top = len(self.scope_stack) == 1 and not self.in_foreplay
            ns, ne = self._ident_span(stmt.name, stmt.line, after_dot=False, consume=False)
            self._check_definable_name(stmt.name, ns, ne, "role", "role", line=stmt.line)
            if stmt.parent_expr is not None:
                self._check_expr(stmt.parent_expr)
            for cexpr in stmt.contract_exprs:
                self._check_expr(cexpr)

            if stmt.parent_name and stmt.parent_name in self.roles_by_name:
                parent_role = self.roles_by_name[stmt.parent_name]
                if not parent_role.is_dom:
                    self._add(
                        ns,
                        ne,
                        msg(
                            f"일반 role '{stmt.parent_name}'은(는) 상속할 수 없습니다. 상위 클래스는 'dom role'로 선언하세요.",
                            f"Cannot inherit from plain role '{stmt.parent_name}'. Declare the parent class as 'dom role'.",
                        ),
                        "non-dom-inherit",
                        "LustTypeError",
                        line_override=stmt.line,
                    )

            field_infos = [
                _FieldInfo(f.name, f.is_const, f.visibility, f.is_static, f.init, f.line)
                for f in stmt.fields
            ]
            method_infos = [
                _MethodInfo(m.name, m.params, m.visibility, m.is_override, m.is_static, m.line)
                for m in stmt.methods
            ]

            # Check duplicate chastity field declarations within role & ancestors
            seen_inst: dict[str, _FieldInfo] = {}
            seen_static: dict[str, _FieldInfo] = {}
            ancestors = self._role_lineage(stmt.parent_name) if stmt.parent_name and stmt.parent_name in self.roles_by_name else []
            for f in field_infos:
                smap = seen_static if f.is_static else seen_inst
                prev_f = smap.get(f.name)
                if prev_f and prev_f.is_const:
                    fs, fe = self._ident_span(f.name, f.line, after_dot=False, consume=False)
                    self._add(
                        fs,
                        fe,
                        msg(
                            f"chastity 상수 필드 '{stmt.name}.{f.name}'을(를) 다시 선언하여 덮어쓸 수 없습니다.",
                            f"Cannot redeclare and overwrite chastity constant field '{stmt.name}.{f.name}'.",
                        ),
                        "chastity-violation",
                        "ChastityViolationError",
                        line_override=f.line,
                    )
                if ancestors and f.visibility != "locked":
                    for anc in ancestors:
                        if any(
                            pf.is_static == f.is_static and pf.visibility != "locked" and pf.name == f.name and pf.is_const
                            for pf in anc.fields
                        ):
                            fs, fe = self._ident_span(f.name, f.line, after_dot=False, consume=False)
                            self._add(
                                fs,
                                fe,
                                msg(
                                    f"chastity 상수 필드 '{anc.name}.{f.name}'을(를) 하위 role에서 재선언할 수 없습니다.",
                                    f"Cannot redeclare chastity constant field '{anc.name}.{f.name}' in a sub role.",
                                ),
                                "chastity-violation",
                                "ChastityViolationError",
                                line_override=f.line,
                            )
                            break
                smap[f.name] = f

            rsym = _RoleSym(
                name=stmt.name,
                is_dom=stmt.is_dom,
                parent_name=stmt.parent_name,
                contracts=list(stmt.contracts),
                fields=field_infos,
                methods=method_infos,
                is_locked=is_locked,
            )
            self.roles_by_name[stmt.name] = rsym
            self._define(stmt.name, rsym)

            # Method checks: voice() & obey
            for m in method_infos:
                ms, me = self._ident_span(m.name, m.line, after_dot=False, consume=False)
                if not m.is_static and m.name == "voice":
                    if m.visibility != "exposed":
                        self._add(
                            ms,
                            me,
                            msg(
                                "voice()는 exposed(공개) 메서드로 선언해야 합니다.",
                                "voice() must be declared as an exposed (public) method.",
                            ),
                            "invalid-voice",
                            "LustTypeError",
                            line_override=m.line,
                        )
                    if m.min_params() > 0:
                        self._add(
                            ms,
                            me,
                            msg(
                                f"voice()는 필수 매개변수 없이 호출될 수 있어야 합니다 ('{stmt.name}.voice').",
                                f"voice() must be callable with no required parameters ('{stmt.name}.voice').",
                            ),
                            "invalid-voice",
                            "LustTypeError",
                            line_override=m.line,
                        )
                if m.is_override:
                    if m.visibility == "locked":
                        self._add(
                            ms,
                            me,
                            msg(
                                f"locked(비공개) 메서드 '{stmt.name}.{m.name}'에는 obey를 사용할 수 없습니다.",
                                f"Cannot use 'obey' on locked (private) method '{stmt.name}.{m.name}'.",
                            ),
                            "disobedience",
                            "DisobedienceError",
                            line_override=m.line,
                        )
                    elif not stmt.parent_name:
                        self._add(
                            ms,
                            me,
                            msg(
                                f"'{stmt.name}.{m.name}'에 obey를 선언했지만 상속받은 상위 dom 클래스가 없습니다.",
                                f"'{stmt.name}.{m.name}' is marked 'obey', but this role does not inherit from a parent dom role.",
                            ),
                            "disobedience",
                            "DisobedienceError",
                            line_override=m.line,
                        )
                    elif stmt.parent_name in self.roles_by_name:
                        _, parent_methods = self._get_role_members(stmt.parent_name, "master")
                        if m.name not in parent_methods:
                            self._add(
                                ms,
                                me,
                                msg(
                                    f"상위 dom '{stmt.parent_name}'에 오버라이드 가능한 '{m.name}' 메서드가 없습니다.",
                                    f"Parent dom role '{stmt.parent_name}' has no overridable method '{m.name}'.",
                                ),
                                "disobedience",
                                "DisobedienceError",
                                line_override=m.line,
                            )

            # Contract conformance check
            lineage = self._role_lineage(stmt.name)
            all_contracts: list[str] = []
            seen_c: set[str] = set()
            for r_obj in lineage:
                for cname in r_obj.contracts:
                    if cname not in seen_c:
                        seen_c.add(cname)
                        all_contracts.append(cname)
            _, exposed_methods = self._get_role_members(stmt.name, "external")
            exposed_inst_methods = {k: v for k, v in exposed_methods.items() if not v.is_static}
            for cname in all_contracts:
                c_obj = self.contracts_by_name.get(cname)
                if c_obj is None:
                    continue
                for sig_name, sig_params in c_obj.methods:
                    sig_min = sum(1 for p in sig_params if p.default is None)
                    sig_max = len(sig_params)
                    shadowed = False
                    for r_cls in reversed(lineage):
                        if any(not f.is_static and f.visibility != "locked" and f.name == sig_name for f in r_cls.fields):
                            shadowed = True
                            break
                        if any(not m.is_static and m.visibility != "locked" and m.name == sig_name for m in r_cls.methods):
                            break
                    if shadowed:
                        self._add(
                            ns,
                            ne,
                            msg(
                                f"role '{stmt.name}'의 필드가 contract '{cname}'의 규약 메서드 '{sig_name}'를 가려 규약을 충족할 수 없습니다.",
                                f"Field in role '{stmt.name}' shadows method '{sig_name}' required by contract '{cname}'.",
                            ),
                            "contract-breach",
                            "ContractBreachError",
                            line_override=stmt.line,
                        )
                        continue
                    impl = exposed_inst_methods.get(sig_name)
                    if impl is None:
                        self._add(
                            ns,
                            ne,
                            msg(
                                f"role '{stmt.name}'이(가) contract '{cname}'의 exposed 메서드 '{sig_name}'를 구현하지 않았습니다.",
                                f"Role '{stmt.name}' does not implement exposed method '{sig_name}' required by contract '{cname}'.",
                            ),
                            "contract-breach",
                            "ContractBreachError",
                            line_override=stmt.line,
                        )
                    elif not (impl.min_params() <= sig_min and impl.max_params() >= sig_max):
                        self._add(
                            ns,
                            ne,
                            msg(
                                f"contract '{cname}'의 '{sig_name}'은(는) 매개변수 {sig_max}개 규약과 호환되지 않습니다 (구현: {impl.max_params()}개).",
                                f"Method '{sig_name}' does not match contract '{cname}' parameter count ({sig_max} expected, {impl.max_params()} implemented).",
                            ),
                            "contract-breach",
                            "ContractBreachError",
                            line_override=stmt.line,
                        )

            if is_top:
                self.deferred_top_bodies.append(lambda s=stmt: self._check_role_member_bodies(s))
            else:
                self._check_role_member_bodies(stmt)
            return

        if isinstance(stmt, ClimaxStmt):
            if stmt.value is not None:
                self._check_expr(stmt.value)
            return

        if isinstance(stmt, BegPunishStmt):
            catches_chastity = any(
                pc.err_types is not None and "ChastityViolationError" in pc.err_types
                for pc in stmt.punish_clauses
            )
            self.scope_stack.append({})
            if catches_chastity:
                self.explicit_chastity_catch_depth += 1
            try:
                self._check_block(stmt.try_body)
            finally:
                if catches_chastity:
                    self.explicit_chastity_catch_depth -= 1
                self.scope_stack.pop()
            for pc in stmt.punish_clauses:
                self.scope_stack.append({})
                try:
                    es, ee = self._ident_span(pc.err_name, pc.line, after_dot=False, consume=False)
                    self._check_definable_name(pc.err_name, es, ee, "예외 변수", "error variable", line=pc.line)
                    self._define(pc.err_name, _VarSym(name=pc.err_name, inferred_type="Scar"))
                    self._check_block(pc.body)
                finally:
                    self.scope_stack.pop()
            if stmt.soothe_body is not None:
                self.scope_stack.append({})
                try:
                    self._check_block(stmt.soothe_body)
                finally:
                    self.scope_stack.pop()
            return

        if isinstance(stmt, SpankStmt):
            if stmt.value is not None:
                self._check_expr(stmt.value)
            return

    def analyze_program(self, stmts: list[Any]) -> None:
        # Pass 1: hoist top-level pose declarations
        for stmt in stmts:
            target = stmt.decl if isinstance(stmt, LockedDeclStmt) else stmt
            is_locked = isinstance(stmt, LockedDeclStmt)
            if isinstance(target, PositionDecl):
                fn = _FuncSym(name=target.name, params=target.params, is_locked=is_locked)
                if target.name not in self.functions_by_name:
                    self.functions_by_name[target.name] = fn
                if target.name not in self.scope_stack[0]:
                    self.predeclared_ids.add(id(fn))
                    self._define(target.name, fn)

        # Pass 2: check top-level declarations first, deferring foreplay
        deferred_foreplays: list[ForeplayStmt] = []
        for stmt in stmts:
            if isinstance(stmt, ForeplayStmt):
                deferred_foreplays.append(stmt)
                continue
            self._check_stmt(stmt, is_locked=False)

        # Pass 3: execute foreplay in root scope (matching Lustyx runtime)
        for fp in deferred_foreplays:
            self._check_stmt(fp, is_locked=False)

        # Pass 4: check deferred top-level pose & role member bodies
        for run_body in self.deferred_top_bodies:
            run_body()


def _scan_foreign_tokens(tokens: list[_SpanToken], existing_starts: set[int]) -> list[_RawDiag]:
    """Scan non-string/comment tokens for foreign keywords/literals/builtins when parsing failed."""
    extra: list[_RawDiag] = []
    for idx, tok in enumerate(tokens):
        if tok.kind != "IDENT" or tok.start in existing_starts:
            continue
        prev_is_dot = idx > 0 and tokens[idx - 1].kind == "DOT"
        if prev_is_dot:
            continue
        word = tok.value
        if word in _FOREIGN_STMT_MAP:
            rep, ko_msg, en_msg = _FOREIGN_STMT_MAP[word]
            extra.append(
                _RawDiag(
                    start=tok.start,
                    end=tok.end,
                    severity="error",
                    code="foreign-keyword",
                    error_type="LustSyntaxError",
                    message=msg(ko_msg, en_msg),
                    quick_fix=(msg(f"'{word}'을(를) '{rep}'로 변경", f"Replace '{word}' with '{rep}'"), tok.start, tok.end, rep),
                    line_override=tok.line,
                )
            )
        elif word in _FOREIGN_EXPR_MAP:
            rep, ko_msg, en_msg = _FOREIGN_EXPR_MAP[word]
            extra.append(
                _RawDiag(
                    start=tok.start,
                    end=tok.end,
                    severity="error",
                    code="foreign-literal",
                    error_type="LustNameError",
                    message=msg(ko_msg, en_msg),
                    quick_fix=(msg(f"'{word}'을(를) '{rep}'로 변경", f"Replace '{word}' with '{rep}'"), tok.start, tok.end, rep),
                    line_override=tok.line,
                )
            )
        elif word in _FORBIDDEN_BUILTINS:
            rep, ko_msg, en_msg = _FORBIDDEN_BUILTINS[word]
            qf = (
                None
                if word == "len"
                else (msg(f"'{word}'을(를) '{rep}'로 변경", f"Replace '{word}' with '{rep}'"), tok.start, tok.end, rep)
            )
            extra.append(
                _RawDiag(
                    start=tok.start,
                    end=tok.end,
                    severity="error",
                    code="forbidden-builtin",
                    error_type="LustNameError",
                    message=msg(ko_msg, en_msg),
                    quick_fix=qf,
                    line_override=tok.line,
                )
            )
    return extra


# =============================================================================
# 8. Public Entry Point
# =============================================================================


def _dedupe_and_format(
    raw_diags: list[_RawDiag],
    mapper: OffsetMapper,
    filename: str,
) -> dict[str, Any]:
    seen: set[tuple[int, int, str, str]] = set()
    formatted: list[dict[str, Any]] = []

    for d in raw_diags:
        pos = mapper.span_to_utf16(d.start, d.end)
        if d.line_override is not None and d.line_override >= 1:
            line_num = d.line_override
        else:
            line_num = pos["line"]
        key = (pos["startOffset"], pos["endOffset"], d.severity, d.message)
        if key in seen:
            continue
        seen.add(key)

        qf_payload: Optional[dict[str, Any]] = None
        if d.quick_fix is not None:
            qf_title, qf_s, qf_e, qf_text = d.quick_fix
            qf_start_u16 = mapper.raw_offset_utf16(qf_s)
            qf_end_u16 = mapper.raw_offset_utf16(qf_e)
            qf_payload = {
                "title": qf_title,
                "replaceStart": qf_start_u16,
                "replaceEnd": qf_end_u16,
                "replaceText": qf_text,
            }

        formatted.append(
            {
                "severity": d.severity,
                "code": d.code,
                "errorType": d.error_type,
                "line": line_num,
                "column": pos["column"],
                "endLine": pos["endLine"],
                "endColumn": pos["endColumn"],
                "startOffset": pos["startOffset"],
                "endOffset": pos["endOffset"],
                "message": d.message,
                "quickFix": qf_payload,
            }
        )

    formatted.sort(
        key=lambda item: (
            0 if item["severity"] == "error" else 1,
            item["startOffset"],
            item["endOffset"],
        )
    )

    errors = [d for d in formatted if d["severity"] == "error"]
    warnings = [d for d in formatted if d["severity"] == "warning"]
    first_err = errors[0] if errors else None

    if first_err is not None:
        return {
            "ok": False,
            "exitCode": 1,
            "errorCount": len(errors),
            "warningCount": len(warnings),
            "errorType": first_err["errorType"],
            "line": first_err["line"],
            "file": filename,
            "message": first_err["message"],
            "fullError": f"{first_err['errorType']} [line {first_err['line']}]: {first_err['message']}",
            "diagnostics": formatted,
        }
    return {
        "ok": True,
        "exitCode": 0,
        "errorCount": 0,
        "warningCount": len(warnings),
        "errorType": None,
        "line": None,
        "file": filename,
        "message": None,
        "fullError": None,
        "diagnostics": formatted,
    }


def analyze_source(
    source: str,
    filename: str = "main.lx",
    lang: str = "ko",
    workspace_files: Optional[dict[str, str]] = None,
) -> dict[str, Any]:
    """Analyze Lustyx source code and return UTF-16-indexed diagnostics."""
    effective_lang = normalize_lang(lang, strict=False)
    with use_lang(effective_lang):
        mapper = OffsetMapper(source)
        lexer = _SpanLexer(source)
        tokens = lexer.tokenize()
        all_diags: list[_RawDiag] = list(lexer.diagnostics)

        # Parse using the authoritative Lustyx Parser
        parser = Parser(tokens)
        stmts: Optional[list[Any]] = None
        parse_err: Optional[Exception] = None
        try:
            stmts = parser.parse_program()
        except (LustSyntaxError, OverstimulatedError) as err:
            parse_err = err
        except RecursionError:
            parse_err = OverstimulatedError(
                msg(
                    "호출 또는 표현식 중첩 깊이가 한도를 초과했습니다.",
                    "Call or expression nesting depth exceeded the limit.",
                )
            )

        if parse_err is not None:
            err_line = getattr(parse_err, "line", None)
            err_msg = getattr(parse_err, "raw_message", str(parse_err))
            err_type = getattr(parse_err, "kind", parse_err.__class__.__name__)
            # Pinpoint token span
            tok_idx = min(max(0, parser.pos), len(tokens) - 1) if tokens else 0
            tok = tokens[tok_idx] if tokens else None
            if tok is not None and (err_line is None or tok.line == err_line):
                s, e = tok.start, tok.end
            elif err_line is not None:
                locator = _TokenLocator(tokens, mapper)
                s, e = locator.line_fallback(err_line)
            else:
                s, e = 0, max(1, mapper.length)

            # Avoid duplicating a lexer error that already fired on the same line
            already_lex_err = any(
                d.code in ("syntax-error", "utf8-bom")
                and err_line is not None
                and mapper.span_to_utf16(d.start, d.end)["line"] == err_line
                for d in lexer.diagnostics
            )
            if not already_lex_err:
                all_diags.append(
                    _RawDiag(
                        start=s,
                        end=max(s + 1, e),
                        severity="error",
                        code="syntax-error",
                        error_type=err_type,
                        message=err_msg,
                        line_override=err_line,
                    )
                )

            existing_starts = {
                d.start
                for d in all_diags
                if d.code in ("foreign-keyword", "foreign-literal", "forbidden-builtin", "foreign-op", "foreign-comment")
            }
            all_diags.extend(_scan_foreign_tokens(tokens, existing_starts))
        elif stmts is not None:
            locator = _TokenLocator(tokens, mapper)
            sem = _SemanticAnalyzer(
                source=source,
                filename=filename,
                tokens=tokens,
                mapper=mapper,
                locator=locator,
                moan_expr_spans=lexer.moan_expr_spans,
                workspace_files=workspace_files,
            )
            sem.analyze_program(stmts)
            all_diags.extend(sem.diagnostics)

        return _dedupe_and_format(all_diags, mapper, filename)
