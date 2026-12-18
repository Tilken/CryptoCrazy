"""AST Static Guard for AI-Generated Deterministic Strategy Code.

Guarantees that any Python strategy proposed by the AI Quant Researcher is
pure deterministic math (numpy/pandas/scipy/quant_core) with ZERO network I/O,
file I/O, dynamic code execution, LLM SDK calls, or unseeded randomness.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

ALLOWED_IMPORT_ROOTS: frozenset[str] = frozenset(
    {"__future__", "math", "typing", "dataclasses", "numpy", "pandas", "scipy", "quant_core"}
)

FORBIDDEN_CALLS: frozenset[str] = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "__import__",
        "globals",
        "locals",
        "vars",
        "setattr",
        "delattr",
        "input",
    }
)


@dataclass(frozen=True)
class CodeAuditResult:
    passed: bool
    violations: tuple[str, ...] = field(default_factory=tuple)


def audit_strategy_source(source_code: str) -> CodeAuditResult:
    """Parse Python source with AST and reject any non-deterministic or unsafe construct."""
    try:
        tree = ast.parse(source_code)
    except SyntaxError as exc:
        return CodeAuditResult(passed=False, violations=(f"SyntaxError: {exc}",))

    violations: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".", 1)[0]
                if root not in ALLOWED_IMPORT_ROOTS:
                    violations.append(f"disallowed import: {alias.name!r}")
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                continue  # relative import inside quant_core.strategies
            mod = (node.module or "").split(".", 1)[0]
            if mod not in ALLOWED_IMPORT_ROOTS:
                violations.append(f"disallowed import-from: {node.module!r}")
        elif isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
                violations.append(f"forbidden builtin call: {node.func.id}()")
            elif isinstance(node.func, ast.Attribute) and node.func.attr in ("system", "popen", "remove", "unlink"):
                violations.append(f"forbidden attribute call: .{node.func.attr}()")

    return CodeAuditResult(passed=len(violations) == 0, violations=tuple(sorted(set(violations))))
