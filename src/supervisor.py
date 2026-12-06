"""Supervisor 통합 그래프 조립.

[FastAPI / 노트북] -> Supervisor -> rag_agent / calc_agent / recommend_agent
                                     └ MCP(stdio) -> mcp_server/loan_server.py
  - checkpointer(MemorySaver)  : thread_id별 대화 기억 (Short-term Memory)
  - store(InMemoryStore)       : user_id별 고객 조건 기억 (Long-term Memory)

MCP Tool은 비동기라서 그래프는 await graph.ainvoke(...) / graph.astream(...)으로 실행한다.
"""
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from langchain_mcp_adapters.client import MultiServerMCPClient
from langgraph.checkpoint.memory import MemorySaver
from langgraph.store.memory import InMemoryStore
from langgraph_supervisor import create_supervisor

from src.agents import build_agents, get_llm

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MCP_CONFIG = {
    "loan": {
        "command": sys.executable,                                     # 현재 가상환경의 파이썬
        "args": [str(PROJECT_ROOT / "mcp_server" / "loan_server.py")],
        "transport": "stdio",
    }
}

SUPERVISOR_PROMPT = """당신은 은행 여신 상담 팀의 Supervisor입니다. 고객 질문을 보고 알맞은 담당 Agent에게 일을 넘깁니다.

[담당]
- rag_agent: 상품 조건 문의 (대상, 한도 규정, 금리, 기간, 중도상환수수료, 서류, 신청 시기 등)
- calc_agent: 대출금액·금리·기간이 주어진 상환액 계산, 계산 조건만 바꾼 후속 질문
- recommend_agent: 특정 고객(고객번호) 또는 고객 본인 조건으로 가입 가능 상품·예상 한도·불가 사유 안내,
  고객이 말한 본인 조건 저장, "제가 받을 수 있는 …" 처럼 본인 기준 질문

[여러 단계 질문]
- 고객의 한도를 먼저 알아야 계산할 수 있으면: recommend_agent로 한도 확인 -> 그 한도로 calc_agent에게 계산 요청
  예) "C003 고객이 신용대출을 최대 한도로 연 4.2%에 5년 빌리면 월 얼마?"
- 고객이 받을 수 있는 상품 중 특정 조건(중도상환수수료 등)을 물으면: recommend_agent로 가입 가능 상품 확인
  -> rag_agent에게 해당 상품들의 조건 확인 요청
- 한 번에 한 Agent에게만 넘기고, 결과를 받은 뒤 다음 단계가 필요하면 다시 넘기세요.

[규칙]
- 여신(대출) 상담과 관계없는 질문(날씨, 주식, 일상 대화 등)은 어떤 Agent에게도 넘기지 말고,
  "죄송합니다. 여신(대출) 상품 상담만 도와드릴 수 있습니다."라고 정중히 안내하고 끝내세요.
- 최종 답변은 Agent가 돌려준 결과(숫자, 사유, 출처)를 바꾸지 말고 그대로 근거로 삼아 정리하세요.
- 직접 계산하거나 자격을 판단하지 마세요."""


def build_graph(tools: list, checkpointer=None, store=None, hitl: bool = False):
    """MCP Tool 목록을 받아 Supervisor 통합 그래프를 compile한다.

    hitl=True: 예상 한도 1억원 이상 상품이 있으면 상담원 승인을 받은 뒤 안내 (고급 기능, 기본값 False)
    """
    agents = build_agents(tools, hitl=hitl)
    workflow = create_supervisor(
        list(agents.values()),
        model=get_llm(),
        prompt=SUPERVISOR_PROMPT,
        supervisor_name="supervisor",
        output_mode="last_message",
    )
    return workflow.compile(
        checkpointer=checkpointer or MemorySaver(),
        store=store if store is not None else InMemoryStore(),
    )


@asynccontextmanager
async def mcp_tools():
    """MCP 서버(stdio)를 실행하고 연결한 동안 Tool 목록을 제공한다.

    사용 예)
        async with mcp_tools() as tools:
            graph = build_graph(tools)
            await graph.ainvoke(...)
    """
    async with MultiServerMCPClient(MCP_CONFIG) as client:
        yield client.get_tools()


async def open_mcp_tools():
    """노트북처럼 연결을 계속 열어 둬야 할 때 사용. (client, tools)를 돌려준다. 끝나면 await client.__aexit__(None, None, None)"""
    client = MultiServerMCPClient(MCP_CONFIG)
    await client.__aenter__()
    return client, client.get_tools()
