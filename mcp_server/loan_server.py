"""여신 상담 Tool MCP 서버 (FastMCP, stdio).

Tool 4개를 제공한다. 실제 계산·판정·검색 로직은 src/ 의 순수 함수에 있고,
이 파일은 그 함수를 MCP Tool로 등록(포장)만 한다.

  calc_loan             -> src.finance.monthly_schedule
  search_product_docs   -> src.rag.get_retriever
  get_customer_profile  -> src.rules.get_customer
  check_eligibility     -> src.rules.evaluate_eligibility

주의: stdio 방식은 표준출력(stdout)으로 MCP 메시지를 주고받으므로, 이 파일에서 print()를 쓰면 안 된다.
"""
import sys
from pathlib import Path

# 별도 프로세스로 실행되므로, 프로젝트 루트를 import 경로에 추가하고 .env를 직접 읽는다.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv  # noqa: E402
from mcp.server.fastmcp import FastMCP  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

from src.finance import monthly_schedule  # noqa: E402
from src.rules import evaluate_eligibility, get_customer  # noqa: E402

mcp = FastMCP("LoanTools")


@mcp.tool()
def calc_loan(principal: int, annual_rate: float, months: int) -> dict:
    """원리금균등상환 기준 월 상환액, 총 상환액, 총 이자, 1회차/마지막 회차 상환 내역을 계산한다.

    Args:
        principal: 대출금액(원, 정수). 예: 3천만원 -> 30000000, 1억 -> 100000000
        annual_rate: 연이자율(%). 예: 연 4.5% -> 4.5, 무이자 -> 0
        months: 대출기간(개월). 예: 3년 -> 36, 5년 -> 60

    Returns:
        계산 결과 dict. 금액 표기는 *_text 값(천 단위 콤마 + 원)을 사용한다.
        잘못된 입력(0원, 0개월, 음수 금리)이면 {"error": 안내 메시지}.
    """
    return monthly_schedule(principal, annual_rate, months)


@mcp.tool()
def search_product_docs(query: str, k: int = 4) -> list[dict]:
    """가상 대출 상품설명서 3종(직장인 신용대출, 아파트 담보대출, 전세자금대출)에서
    질문과 관련된 내용을 찾는다. 상품의 대상·한도·금리·기간·중도상환수수료·서류·신청 시기 등을 확인할 때 쓴다.

    Args:
        query: 검색할 질문. 상품명과 항목명을 함께 쓰면 정확하다. 예: "전세자금대출 중도상환수수료"
        k: 가져올 문서 조각 수 (기본 4)

    Returns:
        [{"source": 출처 파일명, "section": 섹션 제목, "content": 내용}, ...]
        답변할 때 source 파일명을 [출처: 파일명] 형식으로 표시한다.
    """
    from src.rag import get_retriever   # 벡터DB는 처음 검색할 때 불러온다

    docs = get_retriever(k=k).invoke(query)
    return [{"source": d.metadata["source"], "section": d.metadata["section"], "content": d.page_content}
            for d in docs]


@mcp.tool()
def get_customer_profile(customer_id: str) -> dict:
    """고객번호로 고객 정보를 조회한다. (나이, 재직기간, 연소득, 무주택·세대주 여부, 전세·아파트 정보)

    Args:
        customer_id: 고객번호. 예: "C001"

    Returns:
        고객 정보 dict. 없는 고객번호면 {"error": "고객을 찾을 수 없습니다: ..."}.
    """
    customer = get_customer(customer_id)
    if customer is None:
        return {"error": f"고객을 찾을 수 없습니다: {customer_id}. 고객번호(C001~C006)를 확인해 주세요."}
    return customer


def _summary_lines(results: list[dict]) -> list[str]:
    lines = []
    for r in results:
        if r["eligible"]:
            lines.append(f"{r['product']}: 가입 가능, 예상 최대 한도 {r['max_limit']:,}원")
        else:
            lines.append(f"{r['product']}: 가입 불가 (사유: {', '.join(r['reasons'])})")
    return lines


@mcp.tool()
def check_eligibility(
    customer_id: str | None = None,
    age: int | None = None,
    employment_months: int | None = None,
    annual_income: int | None = None,
    is_homeless: bool | None = None,
    is_householder: bool | None = None,
    jeonse_has_contract: bool | None = None,
    jeonse_region: str | None = None,
    jeonse_deposit: int | None = None,
    apartment_purpose: str | None = None,
    apartment_price: int | None = None,
    apartment_senior_debt: int | None = None,
    apartment_first_home: bool | None = None,
) -> dict:
    """고객 조건으로 상품 3종(직장인 신용대출, 전세자금대출, 아파트 담보대출)의 가입 자격,
    예상 최대 한도, 불가 사유를 판정한다. 자격·한도 판정은 반드시 이 도구로 한다.

    두 가지 방법 중 하나로 호출한다.
      1) 고객번호가 있으면 customer_id만 넘긴다. 예: customer_id="C002"
      2) 고객이 대화에서 말한 조건이면 아래 값을 넘긴다. (모르는 값은 넘기지 않는다)

    Args:
        customer_id: 고객번호. 예: "C001"
        age: 만 나이
        employment_months: 현 직장 재직기간(개월). 예: 3년 -> 36
        annual_income: 연소득(원). 예: 연봉 5천 -> 50000000
        is_homeless: 무주택 여부
        is_householder: 세대주 여부
        jeonse_has_contract: 전세 계약 체결(계약금 5% 이상 지급) 여부. 전세 계획이 없으면 false
        jeonse_region: 전세 지역. "수도권" 또는 "그 외"
        jeonse_deposit: 전세 임차보증금(원). 예: 3억 -> 300000000
        apartment_purpose: 아파트 담보 목적. "구입" 또는 "보유". 아파트 계획이 없으면 넘기지 않는다
        apartment_price: 아파트 시세(원)
        apartment_senior_debt: 선순위 채권액(원). 없으면 0
        apartment_first_home: 생애최초 주택 구입 여부

    Returns:
        {"customer": 판정에 사용한 고객 정보, "results": [상품별 판정], "summary": [요약 문장]}
        없는 고객번호면 {"error": ...}.
    """
    if customer_id:
        customer = get_customer(customer_id)
        if customer is None:
            return {"error": f"고객을 찾을 수 없습니다: {customer_id}. 고객번호(C001~C006)를 확인해 주세요."}
    else:
        customer = {
            "age": age,
            "employment_months": employment_months,
            "annual_income": annual_income,
            "is_homeless": is_homeless,
            "is_householder": is_householder,
            "jeonse": ({"has_contract": True, "region": jeonse_region or "그 외", "deposit": jeonse_deposit}
                       if jeonse_has_contract and jeonse_deposit else None),
            "apartment": ({"purpose": apartment_purpose or "구입", "price": apartment_price,
                           "senior_debt": apartment_senior_debt or 0, "first_home": bool(apartment_first_home)}
                          if apartment_price else None),
        }
    results = evaluate_eligibility(customer)
    return {"customer": customer, "results": results, "summary": _summary_lines(results)}


if __name__ == "__main__":
    mcp.run(transport="stdio")
