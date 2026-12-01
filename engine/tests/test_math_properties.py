"""Property-based mathematical verification tests using Hypothesis."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from mie.data.schemas import VerificationEpistemicStatus
from mie.math_engine import MathVerificationEngine

VERIFIER = MathVerificationEngine()


@settings(max_examples=25, deadline=2000)
@given(
    a=st.integers(min_value=1, max_value=9),
    b=st.integers(min_value=-9, max_value=9),
    c=st.integers(min_value=-9, max_value=9),
)
def test_polynomial_factor_and_derivative_identities(a: int, b: int, c: int):
    # (a*x + b)^2 == a^2*x^2 + 2*a*b*x + b^2
    lhs = f"({a}*x + {b})^2"
    rhs = f"{a*a}*x^2 + {2*a*b}*x + {b*b}"
    assert VERIFIER.verify_equivalence(lhs, rhs).status == VerificationEpistemicStatus.PROVED_CORRECT

    # Derivative of a*x^3 + b*x^2 + c*x is 3*a*x^2 + 2*b*x + c
    poly = f"{a}*x^3 + {b}*x^2 + {c}*x"
    deriv = f"{3*a}*x^2 + {2*b}*x + {c}"
    assert VERIFIER.verify_derivative(poly, deriv).status == VerificationEpistemicStatus.PROVED_CORRECT
