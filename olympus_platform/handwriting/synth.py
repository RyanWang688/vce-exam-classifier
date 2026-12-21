"""SIMULATED handwritten answer pages for system acceptance (never presented as real student work).

Handwriting is imitated with handwriting-style fonts installed with Windows (Ink Free, Segoe Print, Lucida
Handwriting, Comic Sans), per-glyph jitter, slant, ink colour and size variation, two-dimensional mathematics
(stacked fractions, radicals, superscripts), struck-out lines, boxed final answers and phone-photo distortion
(rotation, perspective, shading, noise, JPEG). Every page carries a visible SIMULATED SAMPLE mark.

Text markup (what a simulated student writes): plain linear maths where (a)/(b) and simple a/b are drawn as stacked
fractions, sqrt(...) as a radical and ^(...) or ^x as a superscript.
"""

from __future__ import annotations

import io
import math
import random
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

FONTS = Path("C:/Windows/Fonts")
WRITERS = {
    "inkfree": ("Inkfree.ttf", 34, -0.18, (22, 38, 120)),
    "segoeprint": ("segoepr.ttf", 26, -0.05, (25, 25, 30)),
    "lucida": ("LHANDW.TTF", 24, -0.12, (15, 30, 95)),
    "comic": ("comic.ttf", 28, 0.0, (40, 40, 48)),
}
PRINT = FONTS / "arial.ttf"
PRINT_B = FONTS / "arialbd.ttf"
W, H = 1240, 1754  # A4 at 150 dpi


@dataclass
class Writer:
    name: str
    seed: int
    jitter: float = 2.0
    photo: bool = False

    def __post_init__(self):
        f, size, slant, ink = WRITERS[self.name]
        self.rng = random.Random(self.seed)
        self.size = size + self.rng.randint(-2, 2)
        self.slant = slant + self.rng.uniform(-0.04, 0.04)
        self.ink = tuple(max(0, min(255, c + self.rng.randint(-12, 12))) for c in ink)
        self.font_path = str(FONTS / f)

    def font(self, scale=1.0):
        return ImageFont.truetype(self.font_path, max(10, int(self.size * scale)))


# ------------------------------------------------------------------------------------------- maths layout
def _match(s: str, i: int) -> int:
    """index of the bracket closing s[i] == '('"""
    d = 0
    for j in range(i, len(s)):
        d += s[j] == "("
        d -= s[j] == ")"
        if d == 0:
            return j
    return len(s) - 1


def parse(s: str):
    """-> list of ('t', str) | ('frac', a, b) | ('sqrt', a) | ('sup', a)"""
    out, i, buf = [], 0, ""

    def flush():
        nonlocal buf
        if buf:
            out.append(("t", buf))
            buf = ""

    while i < len(s):
        if s.startswith("sqrt(", i):
            flush()
            j = _match(s, i + 4)
            out.append(("sqrt", parse(s[i + 5:j])))
            i = j + 1
            continue
        if s[i] == "^":
            flush()
            if i + 1 < len(s) and s[i + 1] == "(":
                j = _match(s, i + 1)
                out.append(("sup", parse(s[i + 2:j])))
                i = j + 1
            else:
                j = i + 1
                while j < len(s) and (s[j].isalnum() or s[j] in "-'") and (j == i + 1 or s[j].isalnum()):
                    j += 1
                out.append(("sup", parse(s[i + 1:j])))
                i = j
            continue
        if s[i] == "_" and i + 1 < len(s) and s[i + 1].isalnum():
            flush()
            out.append(("sub", [("t", s[i + 1])]))
            i += 2
            continue
        if s[i] == "(":
            j = _match(s, i)
            if s[j + 1:j + 3] == "/(":
                k = _match(s, j + 2)
                flush()
                out.append(("frac", parse(s[i + 1:j]), parse(s[j + 3:k])))
                i = k + 1
                continue
        if s[i] == "/" and buf and (buf[-1].isalnum()) and i + 1 < len(s) and s[i + 1].isalnum():
            k = len(buf)
            while k > 0 and buf[k - 1].isalnum():
                k -= 1
            num, buf = buf[k:], buf[:k]
            flush()
            j = i + 1
            while j < len(s) and s[j].isalnum():
                j += 1
            out.append(("frac", [("t", num)], [("t", s[i + 1:j])]))
            i = j
            continue
        buf += s[i]
        i += 1
    flush()
    return out


def _text(w: Writer, s: str, scale: float):
    f = w.font(scale)
    asc, desc = f.getmetrics()
    width = int(sum(f.getlength(ch) for ch in s) * 1.09) + 3
    im = Image.new("RGBA", (max(width, 1), asc + desc + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    x = 2.0
    for ch in s:
        dy = w.rng.uniform(-w.jitter, w.jitter) * scale
        d.text((x, 4 + dy), ch, font=f, fill=w.ink + (255,))
        x += f.getlength(ch) * w.rng.uniform(0.94, 1.08)
    return im, asc + 4


def _row(w: Writer, nodes, scale: float):
    pieces = []
    for nd in nodes:
        if nd[0] == "t":
            pieces.append(_text(w, nd[1], scale))
        elif nd[0] == "sup":
            im, base = _row(w, nd[1], scale * 0.62)
            pieces.append((im, base + int(w.size * scale * 0.42)))
        elif nd[0] == "sub":
            im, base = _row(w, nd[1], scale * 0.6)
            pieces.append((im, base - int(w.size * scale * 0.22)))
        elif nd[0] == "sqrt":
            im, base = _row(w, nd[1], scale)
            pad = int(14 * scale)
            out = Image.new("RGBA", (im.width + pad + 4, im.height + 6), (0, 0, 0, 0))
            out.alpha_composite(im, (pad, 6))
            d = ImageDraw.Draw(out)
            hgt, lw = out.height, max(2, int(2 * scale))
            d.line([(0, hgt * 0.62), (pad * 0.35, hgt * 0.55), (pad * 0.6, hgt - 2), (pad * 0.95, 3), (out.width - 2, 3 + w.rng.uniform(-2, 2))],
                   fill=w.ink + (255,), width=lw, joint="curve")
            pieces.append((out, base + 6))
        elif nd[0] == "frac":
            a, _ = _row(w, nd[1], scale * 0.86)
            b, _ = _row(w, nd[2], scale * 0.86)
            wd = max(a.width, b.width) + 10
            out = Image.new("RGBA", (wd, a.height + b.height + 8), (0, 0, 0, 0))
            out.alpha_composite(a, ((wd - a.width) // 2, 0))
            out.alpha_composite(b, ((wd - b.width) // 2, a.height + 8))
            y = a.height + 3
            ImageDraw.Draw(out).line([(1, y + w.rng.uniform(-1.5, 1.5)), (wd - 1, y + w.rng.uniform(-1.5, 1.5))], fill=w.ink + (255,),
                                     width=max(2, int(2 * scale)))
            pieces.append((out, y + int(w.size * scale * 0.33)))
    if not pieces:
        return Image.new("RGBA", (1, int(w.size * scale)), (0, 0, 0, 0)), int(w.size * scale * 0.8)
    up = max(b for _, b in pieces)
    down = max(im.height - b for im, b in pieces)
    out = Image.new("RGBA", (sum(im.width for im, _ in pieces) + 2, up + down), (0, 0, 0, 0))
    x = 0
    for im, b in pieces:
        out.alpha_composite(im, (x, up - b))
        x += im.width
    return out, up


def line_image(w: Writer, text: str):
    im, base = _row(w, parse(text), 1.0)
    shear = w.slant
    wd = im.width + int(abs(shear) * im.height) + 4
    return im.transform((wd, im.height), Image.AFFINE, (1, shear, -shear * im.height if shear < 0 else 0, 0, 1, 0),
                        resample=Image.BICUBIC), base


# ------------------------------------------------------------------------------------------- pages
def _new_page(title: str, n: int, student_label: str, w: Writer):
    page = Image.new("RGB", (W, H), (252, 251, 247))
    d = ImageDraw.Draw(page)
    fp, fb = ImageFont.truetype(str(PRINT), 20), ImageFont.truetype(str(PRINT_B), 22)
    d.text((70, 40), f"OLYMPUS answer booklet  -  {title}", font=fb, fill=(20, 20, 20))
    d.text((W - 220, 40), f"Page {n}", font=fp, fill=(20, 20, 20))
    d.text((70, 82), "Name:", font=fp, fill=(20, 20, 20))
    d.line([(140, 104), (560, 104)], fill=(60, 60, 60), width=1)
    nm, _ = line_image(w, student_label)
    page.paste(nm, (150, 64), nm)
    d.text((W - 470, 1700), "SIMULATED SAMPLE - synthetic handwriting for system testing", font=ImageFont.truetype(str(PRINT), 15),
           fill=(150, 30, 30))
    for y in range(160, H - 80, 46):
        d.line([(60, y), (W - 60, y)], fill=(214, 224, 236), width=1)
    return page


def render(entries: list[dict], *, title: str, student_label: str, writer: Writer) -> list[Image.Image]:
    """entries: [{"question": "3", "part": "b", "lines": [(text, crossed_out)], "final": text, "box_final": bool}]"""
    pages, n = [], 1
    page = _new_page(title, n, student_label, writer)
    y = 170
    fb = ImageFont.truetype(str(PRINT_B), 22)
    for e in entries:
        need = 60 + 58 * (len(e["lines"]) + 1)
        if y + min(need, 600) > H - 100:
            pages.append(page)
            n += 1
            page = _new_page(title, n, student_label, writer)
            y = 170
        ImageDraw.Draw(page).text((70, y), f"Question {e['question']}" + (f"  {e['part']}." if e["part"] else ""), font=fb, fill=(10, 10, 10))
        y += 44
        for text, crossed in e["lines"]:
            if y > H - 130:
                pages.append(page)
                n += 1
                page = _new_page(title, n, student_label, writer)
                y = 170
            im, _base = line_image(writer, text)
            if im.width > W - 200:
                im = im.resize((W - 200, int(im.height * (W - 200) / im.width)))
            x = 130 + writer.rng.randint(-6, 10)
            page.paste(im, (x, y), im)
            if crossed:
                d = ImageDraw.Draw(page)
                pts = [(x - 6 + k * 18, y + im.height * 0.5 + writer.rng.uniform(-6, 6)) for k in range(im.width // 18 + 2)]
                d.line(pts, fill=writer.ink, width=3)
            if e.get("box_final") and text == e.get("final") and not crossed:
                ImageDraw.Draw(page).rectangle([x - 8, y - 4, x + im.width + 6, y + im.height + 4], outline=writer.ink, width=2)
            y += max(54, im.height + 12)
        y += 26
    pages.append(page)
    return [photo(p, writer) for p in pages] if writer.photo else [scan(p, writer) for p in pages]


def scan(page: Image.Image, w: Writer) -> Image.Image:
    return page.rotate(w.rng.uniform(-0.6, 0.6), resample=Image.BICUBIC, fillcolor=(255, 255, 255))


def photo(page: Image.Image, w: Writer) -> Image.Image:
    rng = w.rng
    p = page.rotate(rng.uniform(-2.5, 2.5), resample=Image.BICUBIC, expand=True, fillcolor=(90, 84, 78))
    wd, ht = p.size
    m = 0.03
    quad = (rng.uniform(0, m) * wd, rng.uniform(0, m) * ht, rng.uniform(0, m) * wd, ht - rng.uniform(0, m) * ht,
            wd - rng.uniform(0, m) * wd, ht - rng.uniform(0, m) * ht, wd - rng.uniform(0, m) * wd, rng.uniform(0, m) * ht)
    p = p.transform((wd, ht), Image.QUAD, quad, resample=Image.BICUBIC)
    shade = Image.linear_gradient("L").resize((wd, ht)).rotate(rng.choice([0, 90, 180, 270]), expand=False)
    shade = shade.point(lambda v: 200 + int(v * 55 / 255))
    p = Image.composite(p, Image.new("RGB", p.size, (40, 36, 32)), shade)
    noise = Image.effect_noise(p.size, 10).convert("RGB")
    p = Image.blend(p, noise, 0.05).filter(ImageFilter.GaussianBlur(0.6))
    buf = io.BytesIO()
    p.save(buf, "JPEG", quality=68)
    return Image.open(io.BytesIO(buf.getvalue()))


def to_pdf(pages: list[Image.Image]) -> bytes:
    buf = io.BytesIO()
    pages[0].convert("RGB").save(buf, "PDF", resolution=150, save_all=True, append_images=[p.convert("RGB") for p in pages[1:]])
    return buf.getvalue()


def jpeg(page: Image.Image) -> bytes:
    buf = io.BytesIO()
    page.convert("RGB").save(buf, "JPEG", quality=85)
    return buf.getvalue()


def demo(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    entries = [{"question": "1", "part": "a", "lines": [("f'(x) = 3x^2 e^(2x) + 2x^3 e^(2x)", False), ("f'(1) = 5e^2", False)],
                "final": "f'(1) = 5e^2", "box_final": True},
               {"question": "2", "part": "b", "lines": [("x = (1)/(2) log_e(5)", True), ("2x = log_e(5) - log_e(2)", False),
                                                       ("x = (1)/(2)log_e(5/2)", False), ("sqrt(x+4) = 3", False)],
                "final": "x = (1)/(2)log_e(5/2)", "box_final": False}]
    for i, name in enumerate(WRITERS):
        pages = render(entries, title="Demo", student_label="Student A", writer=Writer(name, i, photo=i % 2 == 1))
        pages[0].save(out / f"demo-{name}.jpg", quality=85)
    return math.nan
