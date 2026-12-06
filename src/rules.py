"""자격 · 한도 판정 순수 함수 (명세서 4.3.2 기준표).

LLM 없이 동작한다. 같은 함수를 MCP Tool(check_eligibility)과
FastAPI(/customers/{id}/eligibility)가 함께 사용한다.
금액은 부동소수점 오차를 피하려고 모두 정수 연산(// 100)으로 계산한다.
"""
import json
from pathlib import Path

CUSTOMERS_PATH = Path(__file__).resolve().parent.parent / "data" / "customers.json"

CREDIT_MAX = 100_000_000          # 신용대출 최대 1억원
CREDIT_MIN_INCOME = 30_000_000    # 연소득 3,000만원 이상
CREDIT_MIN_MONTHS = 12            # 재직 12개월 이상
JEONSE_MAX = 200_000_000          # 전세대출 최대 2억원
JEONSE_DEPOSIT_CAP = {"수도권": 700_000_000, "그 외": 500_000_000}
APT_MIN_AGE = 19


def krw(amount: int) -> str:
    """사유 문구용 금액 표기. 1억 이상은 '7.5억', 미만은 '2,800만원'."""
    if amount >= 100_000_000:
        eok = amount / 100_000_000
        return f"{eok:g}억"
    return f"{amount // 10_000:,}만원"


# ---------------------------------------------------------------- 고객 조회
def load_customers() -> dict[str, dict]:
    with open(CUSTOMERS_PATH, encoding="utf-8") as f:
        return {c["customer_id"]: c for c in json.load(f)}


def get_customer(customer_id: str) -> dict | None:
    """고객번호로 고객 정보 조회. 없으면 None."""
    return load_customers().get(customer_id.strip().upper())


# ---------------------------------------------------------------- 상품별 판정
def check_credit(c: dict) -> dict:
    reasons = []
    months = c.get("employment_months")
    income = c.get("annual_income")
    if months is None or months < CREDIT_MIN_MONTHS:
        reasons.append(f"재직기간 1년 미만({months}개월)" if months is not None else "재직기간 정보 없음")
    if income is None or income < CREDIT_MIN_INCOME:
        reasons.append(f"연소득 3,000만원 미만({krw(income)})" if income is not None else "연소득 정보 없음")
    limit = 0 if reasons else min(income, CREDIT_MAX)
    return {"product": "직장인 신용대출", "eligible": not reasons, "max_limit": limit, "reasons": reasons}


def check_jeonse(c: dict) -> dict:
    reasons = []
    if c.get("is_homeless") is None:
        reasons.append("무주택 여부 정보 없음")
    elif not c["is_homeless"]:
        reasons.append("무주택 아님")
    if c.get("is_householder") is None:
        reasons.append("세대주 여부 정보 없음")
    elif not c["is_householder"]:
        reasons.append("세대주 아님")
    jeonse = c.get("jeonse")
    if not jeonse or not jeonse.get("has_contract"):
        reasons.append("전세 계약 없음")
    else:
        region = jeonse.get("region", "그 외")
        cap = JEONSE_DEPOSIT_CAP.get(region, JEONSE_DEPOSIT_CAP["그 외"])
        deposit = jeonse["deposit"]
        if deposit > cap:
            reasons.append(f"{region} 보증금 {krw(cap)}원 초과({krw(deposit)})")
    limit = 0 if reasons else min(jeonse["deposit"] * 80 // 100, JEONSE_MAX)
    return {"product": "전세자금대출", "eligible": not reasons, "max_limit": limit, "reasons": reasons}


def check_apartment(c: dict) -> dict:
    reasons = []
    age = c.get("age")
    if age is None or age < APT_MIN_AGE:
        reasons.append("만 19세 미만" if age is not None else "나이 정보 없음")
    apt = c.get("apartment")
    if not apt:
        reasons.append("아파트 구입·보유 계획 없음")
    limit = 0
    if not reasons:
        ltv = 80 if apt.get("first_home") and apt.get("purpose") == "구입" else 70
        limit = max(apt["price"] * ltv // 100 - apt.get("senior_debt", 0), 0)
    return {"product": "아파트 담보대출", "eligible": not reasons, "max_limit": limit, "reasons": reasons}


def evaluate_eligibility(customer: dict) -> list[dict]:
    """상품 3종(신용 · 전세 · 아파트 순서)의 가입 가능 여부, 예상 최대 한도, 불가 사유."""
    return [check_credit(customer), check_jeonse(customer), check_apartment(customer)]
