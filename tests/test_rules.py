"""판정 함수 · 계산 함수 테스트 (LLM 없이 실행). 실행: python -m pytest -q"""
import pytest

from src.finance import monthly_schedule
from src.rules import evaluate_eligibility, get_customer

# 명세서 5.2: (신용대출, 전세자금대출, 아파트 담보대출) 한도, 불가는 0
EXPECTED_LIMITS = {
    "C001": (50_000_000, 200_000_000, 0),
    "C002": (0, 120_000_000, 0),
    "C003": (100_000_000, 0, 630_000_000),
    "C004": (0, 0, 320_000_000),
    "C005": (65_000_000, 0, 290_000_000),
    "C006": (70_000_000, 0, 0),
}


@pytest.mark.parametrize("customer_id,limits", EXPECTED_LIMITS.items())
def test_eligibility_limits(customer_id, limits):
    result = evaluate_eligibility(get_customer(customer_id))
    assert tuple(r["max_limit"] for r in result) == limits


def test_reasons():
    assert "재직기간 1년 미만(8개월)" in evaluate_eligibility(get_customer("C002"))[0]["reasons"]
    assert "연소득 3,000만원 미만(2,800만원)" in evaluate_eligibility(get_customer("C004"))[0]["reasons"]
    assert any("7억원 초과" in r for r in evaluate_eligibility(get_customer("C006"))[1]["reasons"])


def test_unknown_customer():
    assert get_customer("C999") is None


@pytest.mark.parametrize("args,expected", [
    ((10_000_000, 5.0, 12), 856_075),
    ((50_000_000, 5.0, 36), 1_498_545),
    ((20_000_000, 6.0, 24), 886_412),
    ((100_000_000, 4.2, 60), 1_850_691),
    ((10_000_000, 5.0, 24), 438_714),
])
def test_monthly_payment(args, expected):
    assert monthly_schedule(*args)["monthly_payment"] == expected


def test_invalid_input():
    assert "error" in monthly_schedule(0, 5.0, 12)
    assert "error" in monthly_schedule(10_000_000, 5.0, 0)
    assert "error" in monthly_schedule(10_000_000, -3.0, 12)
