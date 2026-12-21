"""Monochrome vector editions. Each page is also a standalone blind handoff."""

import re
from math import cos, pi, sin

import pymupdf as pdf

from .applications import Diagram
from .choices import Choice
from .local_law import Contact


def render(items, teacher=False):
    doc = pdf.open()
    fonts = {
        name: pdf.Font(fontfile="C:/Windows/Fonts/" + path)
        for name, path in [("Body", "cambria.ttc"), ("Bold", "cambriab.ttf")]
    }
    for number, item in enumerate(items, 1):
        page = doc.new_page(width=595, height=842)

        for face, f in fonts.items():
            page.insert_font(fontname=face, fontbuffer=f.buffer)

        def put(x, y, text, size=12, bold=False, page=page):
            font = "Bold" if bold else "Body"
            text = (
                str(text).replace(">=", "≥").replace("<=", "≤").replace("sqrt(", "√(")
            )
            text = re.sub(r"(?<![A-Za-z])pi(?![A-Za-z])", "π", text)
            text = text.replace("u^1", "u")
            text = re.sub(r"\^([12345])", lambda match: " ¹²³⁴⁵"[int(match[1])], text)
            line = ""
            for word in str(text).split():
                if fonts[font].text_length(line + word, fontsize=size) > 540 - x:
                    page.insert_text(
                        (x, y), line.rstrip(), fontsize=size, fontname=font
                    )
                    y += size * 1.35
                    line = ""
                line += word + " "
            page.insert_text((x, y), line.rstrip(), fontsize=size, fontname=font)
            return y + size * 1.35 + 6

        def curve(points, page=page):
            page.draw_polyline(points, color=(0,), width=1.6)

        def axis(x, y, xmax, ymax, page=page):
            page.draw_line((x, y), (xmax, y), width=0.65)
            page.draw_line((x, y), (x, ymax), width=0.65)

        mc = isinstance(item, Choice)
        section = "A" if mc else "B"
        exam1 = isinstance(item, Contact)
        title = (
            "EXAM 1"
            if exam1 or (not mc and item.intent.category == "short-retry")
            else "EXAM 2     /     SECTION " + section
        )
        put(48, 42, "MATHEMATICAL METHODS     /     " + title, 9, True)
        put(470, 42, "TEACHER" if teacher else "STUDENT", 9, True)
        page.draw_line((48, 54), (540, 54))
        marks = sum(item.marks) if exam1 else 1 if mc else item.marks
        put(48, 84, f"Question {number}", 18, True)
        put(480, 84, "1 mark" if mc else f"{marks} marks", 11, True)
        y = put(48, 115, item.stem if mc else item.context)
        if exam1:
            if item.line:
                m, c = item.line
                lo, hi = min(c, 0) - 2, max(5 * m + c, 0) + 2
                scale = 176 / (hi - lo)
                y += 36 + hi * scale
                axis(145, y, 444, y - hi * scale)
                page.draw_line((145, y), (145, y - lo * scale), width=0.65)
                curve([(145, y - c * scale), (395, y - (5 * m + c) * scale)])
                for X, Y in ((0, c), (5, 5 * m + c)):
                    x, level = 145 + 50 * X, y - scale * Y
                    page.draw_circle((x, level), 2, fill=(0,))
                    put(x + 9 if X else x - 52, level + 4, f"({X}, {Y})", 10)
                put(449, y + 4, "x", 10)
                put(130, y - hi * scale, "y", 10)
                y += 62 - lo * scale
            for i, (prompt, marks) in enumerate(
                zip(item.prompts, item.marks, strict=True)
            ):
                y = put(48, y, f"({'abc'[i]})   {prompt} [{marks}]")
                if teacher:
                    y = put(68, y, item.keys[i], 12, True)
                    y = put(68, y, "  ".join("[1] " + s for s in item.scheme[i]), 10)
                y += 34
        elif mc:
            a = item.scale
            if item.channel == "probability":
                y += 92
                page.draw_rect((108, y - 80, 488, y + 85))
                for x, label in [(238, "Art"), (326, "Music")]:
                    page.draw_circle((x, y), 64)
                    put(x - 11, y - 39, label, 11)
                for x, n in [(207, 12 - a), (279, a), (351, 10 - a)]:
                    put(x, y + 4, n, 12)
                put(450, y + 64, 8 + a)
                y += 105
            elif item.channel == "binomial":
                y += 90
                page.draw_circle((282, y), 75)
                page.draw_polyline(
                    [(282, y)]
                    + [
                        (282 + 75 * cos(i * pi / 90), y - 75 * sin(i * pi / 90))
                        for i in range(61)
                    ],
                    closePath=True,
                    fill=(0.72,),
                )
                put(278, y - 26, "120 deg", 10)
                y += 105
            elif item.channel == "derivative":
                y += 150
                axis(130, y, 420, y - 145)
                curve([(130, y - 14), (370, y - 14 * (a + 1))])
                put(95, y - 17, "(0, 1)", 10)
                put(375, y - 14 * (a + 1), f"(1, {a + 1})", 10)
                put(424, y + 3, "x", 10)
                y += 35
            elif item.channel == "periodic":
                y += 108
                axis(128, y, 468, y - 91)
                curve([(128 + i, y - 64 * cos(i * pi / 128)) for i in range(321)])
                for j, label in enumerate(["0", f"pi/{a}", f"2pi/{a}"]):
                    X = 128 + 128 * j
                    page.draw_line((X, y - 3), (X, y + 3))
                    put(X + 4, y + 14, label, 10)
                put(471, y + 4, "x", 10)
                y += 97
            elif item.scale:
                y += 98
                axis(110, y, 422, y - 90)
                for i in range(10):
                    page.draw_line((110 + i * 32, y - 2), (110 + i * 32, y + 2))
                    put(107 + i * 32, y + 14, i, 9)
                put(425, y + 4, "x", 10)
                curve([(110, y - 10 * item.scale), (398, y + 10 * (9 - item.scale))])
                y += 85
            for i, opt in enumerate(item.options):
                if isinstance(opt, tuple):
                    a, b = opt
                    y += 60
                    page.draw_line((135, y), (350, y), width=0.65)
                    page.draw_line((240, y + 43), (240, y - 55), width=0.65)
                    put(130, y - 18, "ABCDE"[i], 11, True)
                    put(355, y + 4, "x", 9)
                    put(247, y - 47, "y", 9)
                    X, Y = 240 + 8 * a, y - 6 * b
                    curve([(X - 32, Y - 24), (X, Y), (X + 32, Y - 24)])
                    page.draw_line((X, Y), (X, y), dashes="[2 2] 0", width=0.5)
                    page.draw_line((X, Y), (240, Y), dashes="[2 2] 0", width=0.5)
                    put(X - 4 if a else 227, y + (12 if b > 0 else -5), a, 9)
                    put(244 if a < 0 else 220, Y + 3, b, 9)
                    y += 52
                else:
                    put(55, y + 20, "ABCDE"[i], 12, True)
                    y = put(90, y + 20, opt, 13) + 12
            if teacher:
                y = put(
                    48,
                    y + 8,
                    "Key  " + "ABCDE"[item.key] + "    " + item.reasons[item.key],
                    10,
                    True,
                )
                y = put(
                    48,
                    y,
                    "   /   ".join(
                        f"{'ABCDE'[i]}  {s}"
                        for i, s in enumerate(item.reasons)
                        if i != item.key
                    ),
                    9,
                )
        else:
            c = item.model.figure
            if isinstance(c, Diagram) and not teacher:
                y += 148
                if c.kind == "masses":
                    axis(155, y, 425, y - 136)
                    put(116, y - 138, "Relative mass", 10)
                    for j, v in enumerate((c.size, c.level)):
                        pos = 220 + 128 * j
                        h = 106 * v / c.level
                        page.draw_rect((pos - 32, y - h, pos + 32, y), fill=(0.82,))
                        put(pos - 3, y - h - 6, v, 11)
                        put(pos - 3, y + 16, j, 10)
                    put(429, y + 4, "X", 10)
                elif c.kind in ("polynomial", "periodic", "inverse", "composition"):
                    axis(135, y, 454, y - 135)

                    def point(t, kind=c.kind, y=y):
                        z = t * t if kind == "inverse" else t
                        height = {
                            "periodic": sin(pi * z / 2),
                            "polynomial": z * z,
                            "inverse": t,
                            "composition": z**3,
                        }[kind]
                        return 135 + 270 * z, y - 108 * height

                    curve([point(j / 160) for j in range(161)])
                    page.draw_circle((405, y - 108), 2, fill=(0,))
                    put(410, y - 112, f"({c.size}, {c.level})", 11)
                    put(110, y - 128, "f(x)", 10)
                    put(457, y + 4, "x", 10)
                    put(124, y + 12, "0", 10)
                elif c.kind == "motion":
                    axis(135, y - 90, 460, y - 135)
                    page.draw_line((135, y - 90), (135, y), width=0.65)
                    curve([(135, y - 10), (405, y - 90)])
                    put(99, y - 8, -c.level, 11)
                    put(403, y - 75, c.size, 11)
                    put(460, y - 85, "t", 11)
                    put(120, y - 134, "v", 11)
                elif c.kind == "density":
                    axis(135, y, 453, y - 135)
                    pts = [(135 + 2 * i, y - 120 * (i / 140) ** 2) for i in range(141)]
                    page.draw_polyline(
                        pts[:71] + [(275, y)], closePath=True, fill=(0.84,), width=0.5
                    )
                    curve(pts)
                    page.draw_line((415, y - 120), (415, y), width=0.8)
                    put(100, y - 127, "f(x)", 11)
                    put(126, y + 15, "0", 10)
                    put(413, y + 15, c.size, 11)
                    put(452, y + 4, "x", 11)
                else:
                    page.draw_line((100, y - 110), (455, y - 110), width=4)
                    curve(
                        [(137, y - 110), (137, y - 15), (412, y - 15), (412, y - 110)]
                    )
                    put(252, y - 122, "wall", 11)
                    put(118, y - 60, "x", 11)
                    put(425, y - 60, "x", 11)
                    put(190, y + 5, f"Total fence length = {4 * c.size} m", 11)
                y += 48
            elif c and not teacher:
                y += 168
                axis(135, y, 453, y - 153)
                put(110, y + 4, "0", 10)
                put(455, y + 4, "t", 11)
                put(100, y - 157, "Inflow rate", 10)
                for i in (1, 2):
                    put(100, y - 66 * i + 3, c.height * i, 10)
                    page.draw_line((131, y - 66 * i), (139, y - 66 * i))
                for i in range(1, c.duration + 1):
                    X = 135 + 280 * i / c.duration
                    put(X - 3, y + 16, i, 10)
                    page.draw_line((X, y - 3), (X, y + 3))
                page.draw_line(
                    (135, y - 66), (415, y - 66), dashes="[3 3] 0", width=0.6
                )
                page.draw_line((415, y - 66), (415, y), dashes="[3 3] 0", width=0.6)
                curve(
                    [
                        (135 + i * 2, y - 66 * c.value(i * c.duration / 140) / c.height)
                        for i in range(141)
                    ]
                )
                y += 48
            for i, (p, key) in enumerate(
                zip(item.assessment.parts, item.assessment.teacher, strict=True)
            ):
                name = "abcdef"[i]
                put(48, y, f"({name})", 11, True)
                if teacher:
                    y = put(77, y, str(key.answer), 12, True)
                    y = put(77, y, "    ".join("[1] " + s for s in key.scheme), 10)
                    y = put(77, y, "Alternative: " + key.alternative, 10) + 5
                else:
                    y = put(77, y, f"{p.text}  [{p.marks}]", 11.5) + 14
        if y > 798:
            raise ValueError(f"Page overflow {number} at {y:.1f}")
        page.draw_line((48, 801), (540, 801), width=0.6)
        put(
            48,
            819,
            "ATHENA     /     DEVELOPMENT DRAFT                                      "
            + str(number),
            9,
        )
    doc.subset_fonts()
    return doc.tobytes(deflate=True, garbage=4)
