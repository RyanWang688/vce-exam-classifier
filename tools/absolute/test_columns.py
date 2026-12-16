"""Regression for paddle_reader.columns (protocol section 9).

Synthetic pages cover the cases; the two real AB1 pages that motivated v3 are checked when the evidence folder is present.
Run: D:/workshop/vce-paddle/.venv/Scripts/python.exe -I -X utf8 tools/absolute/test_columns.py
"""
import os, sys
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import paddle_reader as R  # noqa: E402

W, H = 1654, 2339


def page():
    return np.zeros((H, W), bool)


def line(p, y, x0, x1):
    p[y:y + 20, x0:x1] = True


def two_columns(right_lines):
    p = page()
    for k in range(40): line(p, 250 + k * 45, 160, 780)
    for k in range(right_lines): line(p, 250 + k * 45, 870, 1490)
    return p


def single_with_word_gap_and_marks():
    p = page()
    line(p, 250, 160, 970); line(p, 250, 1020, 1280)  # one long line whose word space sits at the centre
    for k in range(1, 8): line(p, 250 + k * 45, 160, 560)
    line(p, 250 + 8 * 45, 160, 780); line(p, 250 + 8 * 45, 1400, 1490)  # right-aligned "2 marks"
    return p


def check(name, got, want):
    ok = (len(got) == 2) == want
    print(('PASS' if ok else 'FAIL'), name, got)
    return ok


def main():
    ok = True
    ok &= check('balanced two columns', R.columns(two_columns(40)), True)
    ok &= check('right column ends early (7 lines)', R.columns(two_columns(7)), True)
    ok &= check('right column with only 2 lines', R.columns(two_columns(2)), False)
    ok &= check('single column, centred word space + right marks', R.columns(single_with_word_gap_and_marks()), False)
    ok &= check('blank page', R.columns(page()), False)
    real = {'D:/workshop/vce-evidence/absolute-2026-12-16/ab1/ab1-s8-C-ncm-times.pdf': (2, True),
            'D:/workshop/vce-evidence/absolute-2026-12-15/ab1/ab1-s6-N-cambria-scan.pdf': (3, False)}
    for f, (pg, want) in real.items():
        if not os.path.exists(f): print('SKIP (evidence absent)', f); continue
        img, _ = R.deskew(R.load_pages(f)[pg - 1])
        ok &= check(f'{os.path.basename(f)} p{pg}', R.columns(np.asarray(img) < 160), want)
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
