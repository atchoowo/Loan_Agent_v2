"""대출 상환 계산 순수 함수 (중간과제 src/tools.py의 계산 로직을 재사용).

LLM·LangChain에 의존하지 않는 순수 함수만 둔다.
MCP 서버(mcp_server/loan_server.py)가 이 함수를 Tool로 감싸서 제공한다.
"""


def won(x: float) -> str:
    """금액을 '1,234,567원' 형식으로 표시."""
    return f"{round(x):,}원"


def validate(principal: float, annual_rate: float, months: float) -> str | None:
    """잘못된 입력이면 안내 메시지, 정상이면 None."""
    if principal <= 0:
        return "대출금액은 0원보다 커야 합니다."
    if months <= 0:
        return "대출기간은 1개월 이상이어야 합니다."
    if int(months) != months:
        return "대출기간은 개월 단위의 정수여야 합니다."
    if annual_rate < 0:
        return "연이자율은 0% 이상이어야 합니다."
    return None


def equal_payment_schedule(principal: int, annual_rate: float, months: int) -> list[dict]:
    """원리금균등상환: 매달 같은 금액(원 단위 반올림), 마지막 회차에서 끝전 정리."""
    r = annual_rate / 100 / 12
    if r == 0:
        payment = round(principal / months)
    else:
        payment = round(principal * r * (1 + r) ** months / ((1 + r) ** months - 1))

    balance, schedule = principal, []
    for i in range(1, months + 1):
        interest = round(balance * r)
        principal_part = balance if i == months else payment - interest   # 마지막 회차는 남은 원금 전부
        balance -= principal_part
        schedule.append({"회차": i, "상환액": principal_part + interest,
                         "원금": principal_part, "이자": interest, "잔액": balance})
    return schedule


def bullet_schedule(principal: int, annual_rate: float, months: int) -> list[dict]:
    """만기일시상환: 매달 이자만 내고, 마지막 회차에 원금 전액 상환. (고급 기능용)"""
    r = annual_rate / 100 / 12
    interest = round(principal * r)
    return [{"회차": i, "상환액": (principal if i == months else 0) + interest,
             "원금": principal if i == months else 0, "이자": interest,
             "잔액": 0 if i == months else principal}
            for i in range(1, months + 1)]


def summarize(kind: str, principal: int, annual_rate: float, months: int, schedule: list[dict]) -> dict:
    """회차별 내역을 결과 dict로 정리."""
    first, last = schedule[0], schedule[-1]
    total = sum(s["상환액"] for s in schedule)

    def fmt(s):
        return (f"{s['회차']}회차: 상환액 {won(s['상환액'])} "
                f"(원금 {won(s['원금'])} + 이자 {won(s['이자'])}), 잔액 {won(s['잔액'])}")

    return {
        "repayment_type": kind,
        "principal": principal,
        "annual_rate": annual_rate,
        "months": months,
        "monthly_payment": first["상환액"],
        "monthly_payment_text": won(first["상환액"]),
        "total_payment": total,
        "total_payment_text": won(total),
        "total_interest": total - principal,
        "total_interest_text": won(total - principal),
        "first_installment": fmt(first),
        "last_installment": fmt(last),
    }


def monthly_schedule(principal: int, annual_rate: float, months: int) -> dict:
    """원리금균등상환 계산 결과. 잘못된 입력이면 {"error": ...}."""
    error = validate(principal, annual_rate, months)
    if error:
        return {"error": f"계산할 수 없습니다: {error}"}
    principal, months = int(principal), int(months)
    return summarize("원리금균등상환", principal, annual_rate, months,
                     equal_payment_schedule(principal, annual_rate, months))


def bullet_summary(principal: int, annual_rate: float, months: int) -> dict:
    """만기일시상환 계산 결과. 잘못된 입력이면 {"error": ...}."""
    error = validate(principal, annual_rate, months)
    if error:
        return {"error": f"계산할 수 없습니다: {error}"}
    principal, months = int(principal), int(months)
    return summarize("만기일시상환", principal, annual_rate, months,
                     bullet_schedule(principal, annual_rate, months))
