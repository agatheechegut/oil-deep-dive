"""Calculs demandés par l'analyste, exécutés par code : l'analyste ne fait jamais d'arithmétique."""
from __future__ import annotations

import ast
import operator

# --- Calculs demandés par l'analyste, exécutés par code ---------------------------------
_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}


def safe_eval(formula: str, allowed: set[float]) -> float:
    """Évalue + - * / sur des nombres. Chaque opérande doit être un chiffre sourcé
    (ou 100 / 1000 pour les conversions). Lève ValueError sinon."""
    conv = {100.0, 1000.0, 1e6}

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            v = float(node.value)
            if v not in conv and not any(abs(v - a) <= 1e-6 * max(1, abs(a)) for a in allowed):
                raise ValueError(f"opérande non sourcé : {v:g}")
            return v
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.left), ev(node.right))
        raise ValueError("expression non autorisée")

    return ev(ast.parse(formula.replace("×", "*").replace("÷", "/"), mode="eval"))
