"""Supervisor 통합 그래프 동작 확인 (시나리오 5.3, 5.4). 실행: python scripts/check_graph.py

어떤 Agent가 어떤 순서로 호출되고, 어떤 Tool을 어떤 인자로 불렀는지 출력한다.
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from dotenv import load_dotenv  # noqa: E402

load_dotenv()

from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402

from src.supervisor import build_graph, mcp_tools  # noqa: E402

LOG_PATH = Path(__file__).resolve().parent.parent / "logs" / "check_graph.log"


class Tee:
    """화면 출력과 동시에 logs/check_graph.log 파일에도 저장한다."""
    def __init__(self, *streams):
        self.streams = streams

    def write(self, text):
        for s in self.streams:
            s.write(text)
            s.flush()

    def flush(self):
        for s in self.streams:
            s.flush()


async def ask(graph, question, user_id, thread_id):
    """질문 하나를 실행하고, Agent 호출 순서와 Tool 호출 인자를 출력한다."""
    config = {"configurable": {"thread_id": thread_id, "user_id": user_id}, "recursion_limit": 40}
    print(f"\n🙋 [user={user_id} thread={thread_id}] {question}")
    final = ""
    async for namespace, update in graph.astream(
            {"messages": [HumanMessage(question)]}, config, stream_mode="updates", subgraphs=True):
        for node, out in update.items():
            for m in (out or {}).get("messages", []):
                if not isinstance(m, AIMessage):
                    continue
                if not namespace:                       # 최상위 그래프: Supervisor의 최종 답변만 사용
                    if node == "supervisor" and m.content and not m.tool_calls:
                        final = m.content
                    continue
                where = namespace[0].split(":")[0]      # 하위 그래프 이름 = supervisor / rag_agent / ...
                for tc in m.tool_calls:
                    if tc["name"].startswith("transfer_to_"):
                        print(f"  ▶ supervisor → {tc['name'].removeprefix('transfer_to_')}")
                    elif not tc["name"].startswith("transfer_back"):
                        print(f"  ▶ [{where}] {tc['name']}({tc['args']})")
    print("🤖", final)


async def main():
    async with mcp_tools() as tools:
        print("MCP Tool:", [t.name for t in tools])
        graph = build_graph(tools)

        # 5.3 Long-term Memory
        await ask(graph, "저는 35살이고 지금 회사 다닌 지 3년, 연봉은 5천이에요. 무주택 세대주이고 수도권에 보증금 3억짜리 전세 계약했어요. 받을 수 있는 대출 알려주세요.", "u-kim", "t1")
        await ask(graph, "제가 받을 수 있는 신용대출 최대 금액을 연 5%로 36개월 빌리면 월 얼마예요?", "u-kim", "t2")
        await ask(graph, "제가 받을 수 있는 대출 추천해 주세요.", "u-new", "t3")
        print("\nStore(u-kim):", [i.value for i in graph.store.search(("profile", "u-kim"))])

        # 5.4 Supervisor
        for i, q in enumerate([
            "전세자금대출은 언제 신청할 수 있어?",
            "2천만원을 연 6%로 24개월 빌리면 월 얼마야?",
            "C002 고객이 받을 수 있는 대출 상품 추천해줘",
            "C004 고객은 왜 신용대출이 안 돼?",
            "C003 고객이 신용대출을 최대 한도로 연 4.2%에 5년 빌리면 월 얼마야?",
            "C001 고객이 받을 수 있는 상품 중에 중도상환수수료가 없는 건 뭐야?",
            "오늘 서울 날씨 어때?",
        ], 1):
            await ask(graph, q, "u-test", f"s{i}")


if __name__ == "__main__":
    LOG_PATH.parent.mkdir(exist_ok=True)
    with open(LOG_PATH, "w", encoding="utf-8") as log:
        sys.stdout = Tee(sys.__stdout__, log)
        asyncio.run(main())
    sys.stdout = sys.__stdout__
    print(f"\n결과 저장: {LOG_PATH}")
