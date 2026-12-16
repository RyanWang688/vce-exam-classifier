"""Regression for score_ab1.canon (protocol section 10). Run with the vce-paddle venv:
D:/workshop/vce-paddle/.venv/Scripts/python.exe -I -X utf8 tools/absolute/test_scorer.py
"""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import score_ab1 as S  # noqa: E402

CASES = [  # (a, b, same under v2, same under v3)
    (r'\int_0^{\pi}\sin^2(5x)dx', r'\(\int_0^\pi \sin^2(5x)\,dx.\)', False, True),
    (r'x_{\alpha}', r'x_\alpha', False, True),
    (r'e^{\pi}', r'e^{ \pi }', True, True),
    (r'\int_0^{2\pi}', r'\int_0^\pi', False, False),
    (r'e^{\pi x}', r'e^\pi x', False, False),
    (r'e^{\pix}', r'e^\pix', False, False),
    (r'\frac{1}{x^2}', r'\frac{1}{x}', False, False),
    (r'(-\infty,1)', r'(\infty,1)', False, False),
    (r'x^{\infty}', r'x^\infty', False, True),
]


def main():
    ok = True
    for v in ('v2', 'v3'):
        S.SCORER = v
        for a, b, same2, same3 in CASES:
            got = S.canon(a, False) == S.canon(b, False)
            want = same3 if v == 'v3' else same2
            good = got == want; ok &= good
            print('PASS' if good else 'FAIL', v, repr(a), repr(b), 'same' if got else 'different')
    sys.exit(0 if ok else 1)


if __name__ == '__main__':
    main()
