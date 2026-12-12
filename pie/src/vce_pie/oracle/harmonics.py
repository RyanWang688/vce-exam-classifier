"""Exact trigonometric-polynomial evidence. No evaluation of user code."""

import ast
import re

import sympy as s


def parse(text):
    if not isinstance(text, str) or not 0 < len(text) <= 150 or "**" in text:
        raise ValueError("限短三角式，使用 ^ 表示乘方。")
    try:
        tree = ast.parse(text.strip().replace("^", "**"), mode="eval")
    except (SyntaxError, ValueError) as exc:
        raise ValueError("无法解析试算式。") from exc

    def require(ok):
        if not ok:
            raise ValueError(
                "仅支持整数、四则运算、小整数次幂与 sin(k*pi*t)、cos(k*pi*t)，除数须为非零常数。"
            )

    require(len(list(ast.walk(tree))) <= 100 and "#" not in text)

    def mul(a, b):
        out = {}
        for i, u in a.items():
            for j, v in b.items():
                require(abs(i + j) <= 32)
                out[i + j] = s.expand(out.get(i + j, 0) + u * v)
        return {k: v for k, v in out.items() if v != 0}

    def visit(node):
        if isinstance(node, ast.Constant):
            require(type(node.value) is int and abs(node.value) <= 100)
            return {0: s.Integer(node.value)}
        if isinstance(node, ast.Call):
            match = re.fullmatch(
                r"(sin|cos)\((?:(\d{1,2})\*)?pi\*t\)",
                ast.unparse(node).replace(" ", ""),
            )
            require(match)
            k = int(match[2] or 1)
            require(1 <= k <= 16)
            return (
                {k: -s.I / 2, -k: s.I / 2}
                if match[1] == "sin"
                else {k: s.S.Half, -k: s.S.Half}
            )
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            return mul(
                {0: -1 if isinstance(node.op, ast.USub) else 1}, visit(node.operand)
            )
        require(isinstance(node, ast.BinOp))
        a = visit(node.left)
        if isinstance(node.op, ast.Pow):
            require(
                isinstance(node.right, ast.Constant)
                and type(node.right.value) is int
                and 1 <= node.right.value <= 4
                and not any(isinstance(i, ast.Pow) for i in ast.walk(node.left))
            )
            out = {0: 1}
            for _ in range(node.right.value):
                out = mul(out, a)
            return out
        b = visit(node.right)
        if isinstance(node.op, ast.Div):
            require(set(b) == {0} and b[0] != 0)
            return mul(a, {0: s.S.One / b[0]})
        if isinstance(node.op, ast.Mult):
            return mul(a, b)
        require(isinstance(node.op, (ast.Add, ast.Sub)))
        sign = 1 if isinstance(node.op, ast.Add) else -1
        return {
            i: v
            for i in set(a) | set(b)
            if (v := a.get(i, 0) + sign * b.get(i, 0)) != 0
        }

    return visit(tree.body)


def check_mode(text, goal, extra=()):
    coeff = parse(text)

    def at(z, derive=False):
        return s.expand(
            sum(v * z**k * (k * s.I * s.pi if derive else 1) for k, v in coeff.items())
        )

    if any(k % 2 and v for k, v in coeff.items()):
        return (
            "shift",
            "存在奇数频率，无法在整个区间保持 D(t)。请比较 h(t+1) 和 h(t)。",
        )
    if at(s.S.One) != 0:
        return ("origin", f"h(0) = {at(s.S.One)}，初始位置已改变。")
    if at(s.S.One, True) != 0:
        return (
            "slope",
            f"整秒速度的变化为 {at(s.S.One, True)}。怎样让不同项的导数抵消？",
        )
    effects = {"position": at(s.I), "velocity": at(s.I, True), "mean": coeff.get(0, 0)}
    for g in extra:
        if effects[g] != 0:
            label = {
                "position": "半秒位置",
                "velocity": "半秒速度",
                "mean": "首秒平均位置",
            }[g]
            return ("evidence", f"{label}改变了 {effects[g]}，不符合附加观测。")
    if not effects[goal]:
        return ("unchanged", "保留了观测，但目标也没有改变。此例无法否定唯一性。")
    return ("witness", str(effects[goal]))
