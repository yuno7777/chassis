"""Safe AST-based declarative expression evaluator (zero eval())."""

from __future__ import annotations

import ast
from typing import Any


class AttrDict(dict):
    """Dictionary wrapper supporting attribute access for declarative expressions."""

    def __getattr__(self, item: str) -> Any:
        val = self.get(item)
        if isinstance(val, dict) and not isinstance(val, AttrDict):
            return AttrDict(val)
        return val


def wrap_context(obj: Any) -> Any:
    if isinstance(obj, dict):
        return AttrDict({k: wrap_context(v) for k, v in obj.items()})
    if isinstance(obj, list):
        return [wrap_context(v) for v in obj]
    return obj


SAFE_FUNCTIONS: dict[str, Any] = {
    "abs": abs,
    "len": len,
    "round": round,
    "min": min,
    "max": max,
    "float": lambda x: float(x) if x is not None and x != "" else 0.0,
    "int": lambda x: int(float(x)) if x is not None and x != "" else 0,
    "str": lambda x: "" if x is None else str(x),
    "bool": bool,
    "lower": lambda x: str(x).lower() if x is not None else "",
    "upper": lambda x: str(x).upper() if x is not None else "",
    "any": any,
    "all": all,
    "set": set,
}


def _eval_node(node: ast.AST, env: dict[str, Any]) -> Any:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body, env)
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in SAFE_FUNCTIONS:
            return SAFE_FUNCTIONS[node.id]
        if node.id in {"true", "True"}:
            return True
        if node.id in {"false", "False"}:
            return False
        if node.id in {"none", "None", "null"}:
            return None
        return None
    if isinstance(node, ast.List):
        return [_eval_node(el, env) for el in node.elts]
    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(el, env) for el in node.elts)
    if isinstance(node, ast.Set):
        return {_eval_node(el, env) for el in node.elts}
    if isinstance(node, ast.Dict):
        return {
            _eval_node(k, env): _eval_node(v, env)
            for k, v in zip(node.keys, node.values, strict=True)
            if k is not None
        }
    if isinstance(node, ast.Attribute):
        base = _eval_node(node.value, env)
        if base is None:
            return None
        if isinstance(base, dict):
            val = base.get(node.attr)
            return wrap_context(val)
        raise ValueError(f"Attribute access not allowed on type {type(base).__name__}")
    if isinstance(node, ast.Subscript):
        base = _eval_node(node.value, env)
        key = _eval_node(node.slice, env)
        if base is None:
            return None
        try:
            return base[key]
        except (KeyError, IndexError, TypeError):
            return None
    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, env)
        if isinstance(node.op, ast.Not):
            return not bool(operand)
        if isinstance(node.op, ast.USub):
            return -(operand or 0)
        if isinstance(node.op, ast.UAdd):
            return +(operand or 0)
        raise ValueError(f"Unsupported unary operator: {type(node.op).__name__}")
    if isinstance(node, ast.BoolOp):
        if isinstance(node.op, ast.And):
            for v in node.values:
                if not _eval_node(v, env):
                    return False
            return True
        if isinstance(node.op, ast.Or):
            for v in node.values:
                if _eval_node(v, env):
                    return True
            return False
        raise ValueError(f"Unsupported bool operator: {type(node.op).__name__}")
    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, env)
        right = _eval_node(node.right, env)
        if isinstance(node.op, ast.Add):
            return (left or 0) + (right or 0)
        if isinstance(node.op, ast.Sub):
            return (left or 0) - (right or 0)
        if isinstance(node.op, ast.Mult):
            return (left or 0) * (right or 0)
        if isinstance(node.op, ast.Div):
            return (left or 0) / right if right else 0.0
        if isinstance(node.op, ast.Mod):
            return (left or 0) % right if right else 0.0
        raise ValueError(f"Unsupported binary operator: {type(node.op).__name__}")
    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, env)
        for op, comparator in zip(node.ops, node.comparators, strict=True):
            right = _eval_node(comparator, env)
            ok = _apply_compare(op, left, right)
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, ast.IfExp):
        return (
            _eval_node(node.body, env)
            if _eval_node(node.test, env)
            else _eval_node(node.orelse, env)
        )
    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_FUNCTIONS:
            raise ValueError("Only whitelisted pure functions are allowed in policy expressions")
        fn = SAFE_FUNCTIONS[node.func.id]
        args = [_eval_node(a, env) for a in node.args]
        return fn(*args)

    raise ValueError(f"Disallowed AST node in policy expression: {type(node).__name__}")


def _apply_compare(op: ast.cmpop, left: Any, right: Any) -> bool:
    if isinstance(op, ast.Eq):
        return left == right
    if isinstance(op, ast.NotEq):
        return left != right
    if isinstance(op, ast.In):
        return right is not None and left in right
    if isinstance(op, ast.NotIn):
        return right is None or left not in right
    if left is None or right is None:
        return False
    if isinstance(op, ast.Lt):
        return left < right
    if isinstance(op, ast.LtE):
        return left <= right
    if isinstance(op, ast.Gt):
        return left > right
    if isinstance(op, ast.GtE):
        return left >= right
    raise ValueError(f"Unsupported comparison operator: {type(op).__name__}")


def safe_eval_expr(expression: str, context: dict[str, Any]) -> Any:
    """Evaluate a declarative policy or derived-field expression safely via AST."""
    tree = ast.parse(expression, mode="eval")
    wrapped = wrap_context(context)
    return _eval_node(tree, wrapped)


def render_template(template: Any, context: dict[str, Any]) -> Any:
    """Render declarative argument templates where strings starting with '=' are AST expressions."""
    if isinstance(template, str):
        if template.startswith("="):
            return safe_eval_expr(template[1:].strip(), context)
        return template
    if isinstance(template, list):
        return [render_template(item, context) for item in template]
    if isinstance(template, dict):
        return {k: render_template(v, context) for k, v in template.items()}
    return template
