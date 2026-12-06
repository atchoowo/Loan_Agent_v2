"""rag / calc / recommend Agent 3종 + 고객 조건 메모리 Tool.

- 상담 Tool 4개는 MCP 서버에서 불러와(load_mcp_tools) Agent별로 필요한 것만 나눠 준다.
- 고객 조건 저장·조회 Tool은 그래프의 Store를 써야 해서 Agent 쪽에 정의한다.
  (MCP 서버는 별도 프로세스라 Store에 접근할 수 없다)
- Store는 InjectedStore로 주입받는다. 강의의 get_store 방식은 비동기 Tool 안에서
  Python 3.11 이상에서만 동작하기 때문이다. (개발 환경: Python 3.10)
"""
import json
from typing import Annotated

from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import var_child_runnable_config
from langchain_core.tools import StructuredTool, tool
from langchain_openai import ChatOpenAI
from langgraph.prebuilt import InjectedStore, create_react_agent
from langgraph.store.base import BaseStore
from langgraph.types import interrupt

MODEL_NAME = "gpt-6-luna"
PROFILE_NAMESPACE = "profile"     # Store 위치: ("profile", user_id) / key: "conditions"
PROFILE_KEY = "conditions"


def get_llm() -> ChatOpenAI:
    """gpt-6-luna는 Tool Calling 시 reasoning_effort="none"(문자열)이 필수 (없으면 400 에러)."""
    return ChatOpenAI(model=MODEL_NAME, reasoning_effort="none")


# ================================================================ Long-term Memory Tool
def _user_id(config: RunnableConfig) -> str:
    return config["configurable"].get("user_id", "anonymous")


@tool
async def save_customer_profile(
    config: RunnableConfig,
    store: Annotated[BaseStore, InjectedStore()],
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
) -> str:
    """고객이 대화에서 직접 말한 본인 조건을 user_id별 장기 메모리에 저장한다.
    고객이 나이·재직기간·연소득·주택·전세·아파트 조건을 말했을 때만 호출한다. 말하지 않은 값은 넘기지 않는다.
    이미 저장된 조건이 있으면 새로 말한 값만 덮어쓴다.

    Args:
        age: 만 나이
        employment_months: 현 직장 재직기간(개월). 예: 3년 -> 36
        annual_income: 연소득(원). 예: 연봉 5천 -> 50000000
        is_homeless: 무주택 여부
        is_householder: 세대주 여부
        jeonse_has_contract: 전세 계약 체결 여부
        jeonse_region: "수도권" 또는 "그 외"
        jeonse_deposit: 전세 보증금(원). 예: 3억 -> 300000000
        apartment_purpose: "구입" 또는 "보유"
        apartment_price: 아파트 시세(원)
        apartment_senior_debt: 선순위 채권액(원)
        apartment_first_home: 생애최초 주택 구입 여부
    """
    namespace = (PROFILE_NAMESPACE, _user_id(config))
    saved = store.get(namespace, PROFILE_KEY)
    profile = dict(saved.value) if saved else {}
    new_values = {k: v for k, v in locals().items()
                  if k not in ("config", "store", "namespace", "saved", "profile") and v is not None}
    profile.update(new_values)
    store.put(namespace, PROFILE_KEY, profile)
    return f"고객 조건을 저장했습니다: {profile}"


@tool
async def load_customer_profile(config: RunnableConfig, store: Annotated[BaseStore, InjectedStore()]) -> str:
    """이 고객(user_id)이 이전 대화에서 말해서 저장된 본인 조건을 불러온다.
    고객번호 없이 '제가 받을 수 있는 …'처럼 본인 기준으로 물으면 가장 먼저 호출한다.
    """
    saved = store.get((PROFILE_NAMESPACE, _user_id(config)), PROFILE_KEY)
    if not saved:
        return "저장된 고객 조건이 없습니다. 판정에 필요한 조건을 고객에게 물어보세요."
    return f"저장된 고객 조건: {saved.value}"


# ================================================================ Agent 프롬프트
RAG_PROMPT = """당신은 은행 여신 상담의 '상품 문서' 담당(rag_agent)입니다.
- 상품 조건(대상, 한도, 금리, 우대금리, 기간, 상환 방식, 중도상환수수료, 서류, 보증, 신청 시기)은
  반드시 search_product_docs로 상품설명서를 검색해서, 검색된 내용만 근거로 답하세요.
- 검색 결과에 답이 없으면 지어내지 말고 "제공된 상품 문서에서 확인할 수 없습니다."라고 답하세요.
- 다른 상품의 조건을 섞지 마세요. 여러 상품을 비교할 때는 상품별로 나눠서 답하세요.
- 조건이 붙은 내용은 조건까지 정확히 안내하세요.
  예) 직장인 신용대출 중도상환수수료: 3년 이내 상환 시 있음, 3년 경과 후·마이너스통장은 면제
- 답변 끝에 근거 문서를 [출처: 파일명] 형식으로 표시하세요."""

CALC_PROMPT = """당신은 은행 여신 상담의 '상환액 계산' 담당(calc_agent)입니다.
- 계산은 반드시 calc_loan 도구로 하세요. 직접 계산하거나 추정하지 마세요.
- 인자 변환: principal=원 단위 정수(3천만원 -> 30000000, 1억 -> 100000000),
  annual_rate=연이자율 %(4.5% -> 4.5, 무이자 -> 0), months=개월(3년 -> 36, 5년 -> 60)
- 대출금액·연이자율·대출기간 중 하나라도 대화에서 알 수 없으면 임의로 가정하지 말고 되물으세요.
  금리를 말하지 않았는데 0%로 넣는 것도 가정입니다.
- "그럼 24개월이면?"처럼 조건만 바꾼 후속 질문은 이전 대화의 조건을 이어받아 바뀐 값만 반영하세요.
- 앞 단계(recommend_agent)에서 확인한 한도를 대출금액으로 쓰라는 요청이면 그 금액을 그대로 사용하세요.
- 도구 결과에 error가 있으면 계산하지 말고 그 내용을 안내하세요.
- 답변에는 사용한 조건, 월 상환액, 총 상환액, 총 이자를 포함하고, 금액은 *_text 값을 그대로 쓰세요."""

RECOMMEND_PROMPT = """당신은 은행 여신 상담의 '맞춤 상품 추천' 담당(recommend_agent)입니다.
상품 3종(직장인 신용대출, 전세자금대출, 아파트 담보대출)의 가입 가능 여부, 예상 최대 한도, 불가 사유를 안내합니다.

[고객 식별]
1. 고객번호(예: C002)가 있으면 check_eligibility(customer_id="C002")로 판정하세요.
   고객 정보가 필요하면 get_customer_profile도 사용하세요.
   고객번호로 조회한 경우에는 save_customer_profile을 호출하지 마세요. (저장은 고객 본인이 말한 조건만)
2. 고객번호 없이 본인 조건을 말하면, 먼저 save_customer_profile로 말한 조건을 저장한 뒤
   check_eligibility에 그 조건 값을 넘겨 판정하세요.
3. 고객번호 없이 "제가 받을 수 있는 …"처럼 물으면, 먼저 load_customer_profile로 저장된 조건을 불러와
   그 값을 빠짐없이 모두 check_eligibility에 넘기세요. (일부만 넘기면 다른 상품이 '정보 없음'으로 판정됩니다)

[규칙]
- 자격·한도 판정은 반드시 check_eligibility 도구로 하세요. 직접 판단하지 마세요.
- 판정에 필요한 조건(재직기간, 연소득, 무주택·세대주 여부, 전세 계약·지역·보증금, 아파트 구입/보유 계획 등)을
  알 수 없으면 임의로 가정하지 말고, 필요한 항목을 고객에게 되물으세요.
- 불가 상품은 check_eligibility가 돌려준 사유(기준표 조건)로 설명하세요. 예) "재직기간 1년 미만(8개월)"
- 금액은 천 단위 콤마와 '원'으로 표시하세요.
- 질문이 특정 상품의 한도만 묻더라도, 판정 결과의 한도 숫자를 정확히 전달하세요. 다음 단계에서 계산에 쓰입니다."""


# ================================================================ [고급] Human-in-the-loop
HITL_LIMIT = 100_000_000   # 예상 한도가 이 금액(1억원) 이상이면 상담원 승인을 받는다


def with_approval(check_tool):
    """MCP의 check_eligibility Tool을 감싸서, 판정 결과에 1억원 이상 한도가 있으면
    interrupt로 그래프를 멈추고 상담원 승인을 받은 뒤에 결과를 돌려준다.

    - 이름·설명·인자는 원래 Tool과 같게 유지한다. (Agent 입장에서는 같은 Tool)
    - 판정 자체는 그대로 MCP 서버가 한다. 이 래퍼는 '안내 전에 승인'만 추가한다.
    - 재개: graph.ainvoke(Command(resume={"approved": True | False, "reviewer": "...", "comment": "..."}), config)
    """
    async def _checked(config: RunnableConfig, **kwargs):
        # Python 3.10의 async Tool 안에서는 interrupt()가 그래프 config를 찾지 못한다.
        # (get_store()가 안 됐던 것과 같은 이유) 그래서 주입받은 config를 직접 컨텍스트에 넣어 준다.
        var_child_runnable_config.set(config)
        raw = await check_tool.ainvoke(kwargs)
        text = raw if isinstance(raw, str) else str(raw)
        try:
            result = json.loads(text)
        except json.JSONDecodeError:
            return text
        high = [r for r in result.get("results", []) if r.get("max_limit", 0) >= HITL_LIMIT]
        if not high:
            return text

        decision = interrupt({
            "type": "approval_required",
            "reason": f"예상 한도 {HITL_LIMIT:,}원 이상 상품이 있어 상담원 승인이 필요합니다.",
            "customer": result.get("customer", {}).get("customer_id") or "대화로 확인한 고객",
            "high_limit_products": [{"product": r["product"], "max_limit": r["max_limit"]} for r in high],
        })
        if isinstance(decision, dict) and decision.get("approved"):
            result["approval"] = {"status": "approved", "reviewer": decision.get("reviewer", "상담원"),
                                  "comment": decision.get("comment", "")}
        else:
            comment = decision.get("comment", "") if isinstance(decision, dict) else str(decision)
            result["approval"] = {"status": "rejected", "comment": comment}
            for r in result["results"]:
                if r.get("max_limit", 0) >= HITL_LIMIT:
                    r["max_limit_hidden"] = True
            result["summary"] = [line for line in result.get("summary", [])
                                 if not any(r["product"] in line for r in high)]
            result["summary"].append("1억원 이상 한도 상품은 상담원 승인이 거절되어 안내를 보류합니다. "
                                     "해당 상품은 영업점 상담원이 별도로 안내합니다.")
        return json.dumps(result, ensure_ascii=False)

    return StructuredTool.from_function(
        coroutine=_checked,
        name=check_tool.name,
        description=check_tool.description,
        args_schema=check_tool.args_schema,
    )


APPROVAL_RULE = """

[상담원 승인]
- check_eligibility 결과에 approval이 있으면, 승인된 경우 결과를 그대로 안내하고 "상담원 승인을 거쳐 안내드립니다"라고 덧붙이세요.
- 승인이 거절된 경우(status가 rejected) max_limit_hidden이 true인 상품의 한도 금액은 말하지 말고,
  "해당 상품은 영업점 상담원이 별도로 안내드립니다"라고 안내하세요."""


def build_agents(tools: list, hitl: bool = False) -> dict:
    """MCP Tool 목록을 받아 Agent별로 필요한 Tool만 나눠 준다.

    hitl=True면 recommend_agent의 check_eligibility에 상담원 승인 단계(interrupt)를 붙인다. (고급 기능)
    """
    by_name = {t.name: t for t in tools}
    llm = get_llm()
    check_tool = with_approval(by_name["check_eligibility"]) if hitl else by_name["check_eligibility"]
    rag_agent = create_react_agent(
        llm, [by_name["search_product_docs"]], name="rag_agent", prompt=RAG_PROMPT)
    calc_agent = create_react_agent(
        llm, [by_name["calc_loan"]], name="calc_agent", prompt=CALC_PROMPT)
    recommend_agent = create_react_agent(
        llm,
        [by_name["get_customer_profile"], check_tool, save_customer_profile, load_customer_profile],
        name="recommend_agent", prompt=RECOMMEND_PROMPT + (APPROVAL_RULE if hitl else ""))
    return {"rag_agent": rag_agent, "calc_agent": calc_agent, "recommend_agent": recommend_agent}
