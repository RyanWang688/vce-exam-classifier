"""Student-only solution by expansion on the unit circle. No author or gateway imports."""

import re
from fractions import Fraction as F
from math import isqrt

import pymupdf as pdf


def require(x):
    if not x:
        raise ValueError("Unsupported or incomplete student evidence")


def solve(data):
    with pdf.open(stream=data, filetype="pdf") as doc:
        require(len(doc) == 1)
        page = doc[0]
        require(
            not page.rotation
            and not page.get_drawings()
            and not page.get_images()
            and not page.first_annot
        )
        require(
            all(
                t["type"] == 0
                and not any(t["color"])
                and t["opacity"] == 1
                and page.rect.contains(t["bbox"])
                for t in page.get_texttrace()
            )
        )
        lines = page.get_text().strip().splitlines()
    require(
        len(lines) == 14
        and lines[:2]
        == [
            "Mathematical Methods   /   Comparing curves",
            "All angles are in radians. For real x let",
        ]
    )
    factors = []
    freq = set()
    for name, line in zip("UV", lines[2:4], strict=True):
        m = re.fullmatch(
            name + r"\(x\) = ([1-8]) sin\(([1-5])x\) ([+-]) ([1-8]) cos\(([1-5])x\)",
            line,
        )
        require(m)
        freq.update((int(m[2]), int(m[5])))
        factors.append((int(m[1]), int(m[3] + m[4])))
    require(len(freq) == 1)
    k = freq.pop()
    require(
        lines[4:]
        == [
            "F(x) = U(x) V(x).",
            f"(a) Find R and S such that F'(x) = R cos({2 * k}x) + S sin({2 * k}x) for all x.   [3]",
            "Show your reasoning. You may use any valid method.",
            f"(b) Let G(x) = p sin({2 * k}x) + q cos({2 * k}x), with p and q real.",
            "Find the unique pair (p, q) for which F - G is constant. Prove uniqueness.   [3]",
            "(c) A student argues that equal derivatives force the two functions to be identical.",
            "Evaluate this claim for your pair by determining F(x) - G(x) exactly.   [2]",
            f"(d) On the interval 0 <= x < pi/{k}, for which real values of m does F(x) = m have",
            "exactly two distinct solutions? Explain what happens at each boundary value.   [3]",
            "Research draft     /     11 marks     /     Use extra working paper as needed.",
        ]
    )
    (a, b), (e, f) = factors
    # Evaluate at phases 0, pi/2 and pi/4. Products contain only the second harmonic and DC.
    zero = b * f
    half = a * e
    offset = F(zero + half, 2)
    p = F((a + b) * (e + f), 2) - offset
    q = zero - offset
    A = p * p + q * q
    radius = F(isqrt(A.numerator), isqrt(A.denominator))
    require(radius**2 == A and 0 < abs(offset) < radius and p and q)
    return {
        "factors": tuple(factors),
        "k": k,
        "pair": (p, q),
        "slope": (2 * k * p, -2 * k * q),
        "radius": radius,
        "offset": offset,
    }


def numbers(text, n):
    parts = text.replace("，", ",").split(",")
    if len(parts) != n or not all(
        re.fullmatch(r"-?\d{1,6}(?:/[1-9]\d{0,5})?", v.strip()) for v in parts
    ):
        raise ValueError("请用逗号分隔整数或分数。")
    return tuple(F(v.strip()) for v in parts)


def assess(data, method, working, answer, pair):
    r = solve(data)
    (a, b), (e, f) = r["factors"]
    k = r["k"]
    slope = numbers(answer, 2)
    final = numbers(pair, 2) if pair.strip() else None
    if method == "expand":
        terms = numbers(working, 3)
        setup = terms == (a * e, a * f + b * e, b * f)
        i, j, l = terms
        implied = (k * j, k * (i - l))
    elif method == "product":
        values = numbers(working, 6)
        pieces = [values[:3], values[3:]]
        # Product summands U'V and UV', in either order.
        correct = [
            (-k * b * e, k * (a * e - b * f), k * a * f),
            (-k * f * a, k * (e * a - f * b), k * e * b),
        ]
        setup = sorted(pieces) == sorted(correct)
        i, j, l = map(sum, zip(*pieces, strict=True))
        implied = (l, j / 2) if i == -l else None
    elif method == "other":
        setup = implied = None
    else:
        raise ValueError("Unknown proof route")
    right = slope == r["slope"]
    if setup is None:
        msg = "未核查推导。请补充方法或交教师审阅。"
    elif not setup:
        msg = "中间系数不成立。请分别核对两个因子的乘积项和符号。"
        if method == "expand":
            delta = (i - a * e, j - a * f - b * e, l - b * f)
            probes = (
                ("0", delta[2]),
                (f"π/{2 * k}", delta[0]),
                (f"π/{4 * k}", sum(delta) / 2),
            )
            where, difference = max(probes, key=lambda v: abs(v[1]))
            msg += f" 在 x = {where}，展开式减去原乘积为 {difference}。请用原式核算。"
            if implied == r["slope"]:
                msg += " 这个差是常数，求导会消去它。正确的导数无法证明原展开式正确。"
        else:
            if tuple(map(sum, zip(*pieces, strict=True))) == tuple(
                map(sum, zip(*correct, strict=True))
            ):
                msg += " 两项相加时误差抵消了。请单独写出两项的来源，若已重新分组需人工核查。"
    elif implied != slope:
        msg = "中间展开成立。请核对二倍角换算和频率因子。"
    else:
        msg = "中间系数与导数一致。仍需检查书面论证。"
    msg += " R、S 正确。" if right else " R、S 有误。"
    follow = None
    if final:
        follow = (2 * k * final[0], -2 * k * final[1]) == slope
        if follow and not right:
            msg += " 后续参数与所报导数相容，可单独审查后续方法分。"
        elif follow:
            msg += " 参数相容，请说明两系数为何唯一。"
        else:
            phase = "0" if 2 * k * final[0] != slope[0] else f"π/{4 * k}"
            msg += f" 参数与所报导数矛盾，请在 x = {phase} 比较两个导数。"
    return {
        "setup": setup,
        "right": right,
        "consistent": implied == slope if method != "other" else None,
        "follow": follow,
        "message": msg,
    }
