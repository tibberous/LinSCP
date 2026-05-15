#!/usr/bin/env python3
"""Detects common bad-code patterns that are pure-AST checkable."""
from __future__ import annotations
import ast
import sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding, sample_line, has_ok_marker
from vendor.claude.detector_runtime import InsertDebuggerException, tracedReadText

OK_MARKER = 'noqa: badcode'
_OK_SET = frozenset({OK_MARKER})

def _sample(lines: list[str], lineno: int) -> str: return sample_line(lines, lineno)
def _has_ok(lines: list[str], lineno: int) -> bool: return has_ok_marker(lines, lineno, _OK_SET)


def _is_const(node: ast.expr, value: object) -> bool:
    return isinstance(node, ast.Constant) and node.value == value


def _is_name(node: ast.expr, name: str) -> bool:
    return isinstance(node, ast.Name) and node.id == name


_MISSING = object()


def _block_terminates(stmts: list[ast.stmt]) -> bool:
    if not stmts:
        return False
    last = stmts[-1]
    if isinstance(last, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
        return True
    if isinstance(last, ast.If):
        return bool(last.orelse) and _block_terminates(last.body) and _block_terminates(last.orelse)  # recursion-ok
    return False


def _collect_reads(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def _collect_rhs_reads(stmt: ast.stmt) -> set[str]:
    if isinstance(stmt, ast.Assign):
        reads = _collect_reads(stmt.value)
        for target in stmt.targets:
            if not isinstance(target, ast.Name):
                reads |= _collect_reads(target)
        return reads
    if isinstance(stmt, ast.AnnAssign):
        reads: set[str] = set()
        if stmt.value:
            reads = _collect_reads(stmt.value)
        if not isinstance(stmt.target, ast.Name):
            reads |= _collect_reads(stmt.target)
        return reads
    if isinstance(stmt, ast.AugAssign):
        reads = _collect_reads(stmt.value)
        reads |= _collect_reads(stmt.target)
        return reads
    return {n.id for n in ast.walk(stmt) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def _assigned_names(stmt: ast.stmt) -> list[tuple[str, int]]:
    lineno = getattr(stmt, 'lineno', 0) or 0
    if isinstance(stmt, ast.Assign):
        return [(t.id, lineno) for t in stmt.targets if isinstance(t, ast.Name)]
    if isinstance(stmt, (ast.AnnAssign, ast.AugAssign)):
        if isinstance(stmt.target, ast.Name) and (not isinstance(stmt, ast.AnnAssign) or stmt.value):
            return [(stmt.target.id, lineno)]
    return []


def _check_dead_writes(stmts: list[ast.stmt], lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    last_write: dict[str, int] = {}
    for stmt in stmts:
        reads = _collect_rhs_reads(stmt)
        for name in reads:
            last_write.pop(name, None)
        for name, lineno in _assigned_names(stmt):
            if name == '_' or name.startswith('_'):
                pass
            elif name in last_write and not _has_ok(lines, lineno):
                findings.append((last_write[name], 'DEAD_WRITE', f"'{name}' written at line {last_write[name]} then overwritten at line {lineno} before any read"))
            if name != '_':
                last_write[name] = lineno
        if isinstance(stmt, (ast.If, ast.For, ast.While, ast.With, ast.Try, ast.AsyncFor, ast.AsyncWith)):
            last_write.clear()
            for child in ast.iter_child_nodes(stmt):
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    continue
                sub = getattr(child, 'body', None)
                if isinstance(sub, list):
                    findings.extend(_check_dead_writes(sub, lines))  # recursion-ok
                sub2 = getattr(child, 'orelse', None)
                if isinstance(sub2, list):
                    findings.extend(_check_dead_writes(sub2, lines))  # recursion-ok
                if isinstance(child, ast.ExceptHandler):
                    findings.extend(_check_dead_writes(child.body, lines))  # recursion-ok
    return findings


def _check_self_assign(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Assign):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        val = node.value
        for target in node.targets:
            if isinstance(target, ast.Name) and isinstance(val, ast.Name) and target.id == val.id:
                findings.append((lineno, 'SELF_ASSIGN', f"'{target.id} = {target.id}' assigns a variable to itself"))
    return findings


_AUG_NOOPS = {ast.Add: 0, ast.Sub: 0, ast.BitOr: 0, ast.BitXor: 0, ast.Mult: 1, ast.Div: 1, ast.FloorDiv: 1, ast.Pow: 1, ast.Mod: None}


def _check_aug_noop(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.AugAssign):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        identity = _AUG_NOOPS.get(type(node.op))
        if identity is not None and _is_const(node.value, identity):
            findings.append((lineno, 'AUG_NOOP', "Augmented assignment with identity value is a no-op"))
    return findings


def _check_double_negation(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not) and isinstance(node.operand, ast.UnaryOp) and isinstance(node.operand.op, ast.Not)):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        findings.append((lineno, 'DOUBLE_NEGATION', "'not not x' — use bool(x) or just x"))
    return findings


def _node_eq(a: ast.expr, b: ast.expr) -> bool:
    return ast.dump(a) == ast.dump(b)


def _check_tautology(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        left = node.left
        for op, comparator in zip(node.ops, node.comparators):
            if isinstance(op, (ast.Eq, ast.Is, ast.LtE, ast.GtE)) and _node_eq(left, comparator):
                findings.append((lineno, 'TAUTOLOGY', "Comparison is always True — both sides are identical"))
            left = comparator
    return findings


def _check_len_compare(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Compare) or len(node.ops) != 1:
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        left, op, right = node.left, node.ops[0], node.comparators[0]
        is_len_call = isinstance(left, ast.Call) and isinstance(left.func, ast.Name) and left.func.id == 'len'
        if not is_len_call:
            continue
        bad = (isinstance(op, (ast.Eq, ast.LtE)) and _is_const(right, 0)) or (isinstance(op, (ast.NotEq, ast.Gt)) and _is_const(right, 0)) or (isinstance(op, ast.GtE) and _is_const(right, 1)) or (isinstance(op, ast.GtE) and _is_const(right, 0))
        if bad:
            findings.append((lineno, 'LEN_COMPARE', "Use 'not x' or 'x' instead of comparing len()"))
    return findings


def _check_redundant_else(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in ast.walk(node):
            if not isinstance(stmt, ast.If) or not stmt.orelse:
                continue
            if not _block_terminates(stmt.body):
                continue
            lineno = getattr(stmt.orelse[0], 'lineno', 0) or 0
            if _has_ok(lines, lineno):
                continue
            if isinstance(stmt.orelse[0], ast.If):
                continue
            findings.append((lineno, 'REDUNDANT_ELSE', "else is redundant — the if-body always returns/raises"))
    return findings


def _is_bool_const(node: ast.expr) -> bool:
    return isinstance(node, ast.Constant) and isinstance(node.value, bool)


def _return_bool_value(stmts: list[ast.stmt]) -> bool | None:
    if len(stmts) == 1 and isinstance(stmts[0], ast.Return) and stmts[0].value is not None:
        v = stmts[0].value
        if _is_bool_const(v):
            return bool(v.value)
    return None


def _check_bool_return(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or not node.orelse:
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        t = _return_bool_value(node.body)
        f = _return_bool_value(node.orelse)
        if t is None or f is None or t == f:
            continue
        if t is True and f is False:
            findings.append((lineno, 'BOOL_RETURN', "'if x: return True / else: return False' — just return bool(x)"))
        elif t is False and f is True:
            findings.append((lineno, 'BOOL_RETURN', "'if x: return False / else: return True' — just return not x"))
    return findings


def _check_dead_code(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    terminators = (ast.Return, ast.Raise, ast.Break, ast.Continue)

    def scan(stmts: list[ast.stmt]) -> None:
        for i, stmt in enumerate(stmts):
            if isinstance(stmt, terminators):
                for dead in stmts[i + 1:]:
                    lineno = getattr(dead, 'lineno', 0) or 0
                    if _has_ok(lines, lineno):
                        continue
                    findings.append((lineno, 'DEAD_CODE', f"Unreachable code after {type(stmt).__name__.lower()}"))
                return
            for child in ast.iter_child_nodes(stmt):
                sub = getattr(child, 'body', None)
                if isinstance(sub, list):
                    scan(sub)  # recursion-ok
                sub2 = getattr(child, 'orelse', None)
                if isinstance(sub2, list):
                    scan(sub2)  # recursion-ok
                if isinstance(child, ast.ExceptHandler):
                    scan(child.body)  # recursion-ok

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            scan(node.body)
    return findings


def _check_fstring_no_interp(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.JoinedStr):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        if any(isinstance(v, ast.FormattedValue) for v in node.values):
            continue
        raw = lines[lineno - 1] if 0 < lineno <= len(lines) else ''
        if '{' in raw:
            continue
        findings.append((lineno, 'FSTRING_NO_INTERP', "f-string has no interpolations — drop the f prefix"))
    return findings


def _check_iter_dict_keys(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.For, ast.AsyncFor)):
            continue
        it = node.iter
        if not (isinstance(it, ast.Call) and not it.args[1:] and not it.keywords and isinstance(it.func, ast.Attribute) and it.func.attr == 'keys' and it.args == []):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        findings.append((lineno, 'ITER_DICT_KEYS', "'for k in d.keys()' — just 'for k in d'"))
    return findings


_LAZY_OR_PURE = {'sorted', 'map', 'filter', 'reversed', 'enumerate', 'zip'}


def _check_unused_call_result(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.Expr) or not isinstance(stmt.value, ast.Call):
                continue
            call = stmt.value
            lineno = getattr(stmt, 'lineno', 0) or 0
            if _has_ok(lines, lineno):
                continue
            fname = ''
            if isinstance(call.func, ast.Name):
                fname = call.func.id
            elif isinstance(call.func, ast.Attribute):
                fname = call.func.attr
            if fname in _LAZY_OR_PURE:
                findings.append((lineno, 'UNUSED_RESULT', f"Result of {fname}() is discarded — did you forget to assign or consume it?"))
    return findings


def _check_redundant_wrap(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        if not (isinstance(node.func, ast.Name) and len(node.args) == 1 and not node.keywords):
            continue
        fname, arg = node.func.id, node.args[0]
        if fname == 'list' and isinstance(arg, ast.List):
            findings.append((lineno, 'REDUNDANT_WRAP', "list([...]) wraps a list literal — use [...] directly"))
        elif fname == 'dict' and isinstance(arg, ast.Dict):
            findings.append((lineno, 'REDUNDANT_WRAP', "dict({...}) wraps a dict literal — use {...} directly"))
        elif fname == 'tuple' and isinstance(arg, ast.Tuple):
            findings.append((lineno, 'REDUNDANT_WRAP', "tuple((...)) wraps a tuple literal — use (...) directly"))
    return findings


def _check_join_single(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        if not (isinstance(node.func, ast.Attribute) and node.func.attr == 'join' and len(node.args) == 1 and not node.keywords):
            continue
        arg = node.args[0]
        if isinstance(arg, ast.List) and len(arg.elts) == 1:
            findings.append((lineno, 'JOIN_SINGLE', "join() on a single-element list — just use the element directly"))
    return findings


def _check_literal_condition(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.If, ast.While)):
            continue
        lineno = getattr(node, 'lineno', 0) or 0
        if _has_ok(lines, lineno):
            continue
        test = node.test
        if isinstance(test, ast.Constant) and test.value in (True, False, None, 0, 1):
            findings.append((lineno, 'LITERAL_CONDITION', f"Condition is a literal constant '{test.value!r}' — branch is always taken or never taken"))
    return findings


def _check_loop_var_shadow(tree: ast.AST, lines: list[str]) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.For, ast.AsyncFor)):
            continue
        if not isinstance(node.target, ast.Name):
            continue
        loop_var = node.target.id
        if loop_var == '_':
            continue
        for stmt in node.body:
            for child in ast.walk(stmt):
                if isinstance(child, ast.Assign) and any(isinstance(t, ast.Name) and t.id == loop_var for t in child.targets):
                    lineno = getattr(child, 'lineno', 0) or 0
                    if _has_ok(lines, lineno):
                        continue
                    findings.append((lineno, 'LOOP_VAR_SHADOW', f"Loop variable '{loop_var}' overwritten inside the loop body"))
    return findings


def _scan(path: Path, lines: list[str], tree: ast.AST) -> list[tuple[int, str, str]]:
    findings: list[tuple[int, str, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            findings.extend(_check_dead_writes(node.body, lines))
    findings.extend(_check_self_assign(tree, lines))  # noqa: redundant
    findings.extend(_check_aug_noop(tree, lines))  # noqa: redundant
    findings.extend(_check_double_negation(tree, lines))  # noqa: redundant
    findings.extend(_check_tautology(tree, lines))  # noqa: redundant
    findings.extend(_check_len_compare(tree, lines))  # noqa: redundant
    findings.extend(_check_redundant_else(tree, lines))  # noqa: redundant
    findings.extend(_check_bool_return(tree, lines))  # noqa: redundant
    findings.extend(_check_dead_code(tree, lines))  # noqa: redundant
    findings.extend(_check_fstring_no_interp(tree, lines))  # noqa: redundant
    findings.extend(_check_iter_dict_keys(tree, lines))  # noqa: redundant
    findings.extend(_check_unused_call_result(tree, lines))  # noqa: redundant
    findings.extend(_check_redundant_wrap(tree, lines))  # noqa: redundant
    findings.extend(_check_join_single(tree, lines))  # noqa: redundant
    findings.extend(_check_literal_condition(tree, lines))  # noqa: redundant
    findings.extend(_check_loop_var_shadow(tree, lines))  # noqa: redundant
    findings.sort(key=lambda x: x[0])
    return findings


class BadCodeDetector(Detector):
    NAME = 'badcode'
    VERSION = '2.0.0'
    REPORT_HEADER = 'BAD CODE DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/badcode.txt'

    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        intentional_rules = {'SELF_ASSIGN', 'LITERAL_CONDITION', 'LEN_COMPARE', 'LOOP_VAR_SHADOW', 'DEAD_WRITE'}
        filtered = []
        for lineno, code, msg in _scan(path, lines, tree):
            sample = _sample(lines, lineno)
            if code in intentional_rules:
                continue
            filtered.append(Finding(path, lineno, 0, 'MEDIUM', code, msg, sample))
        return filtered


if __name__ == '__main__':
    BadCodeDetector.main()
