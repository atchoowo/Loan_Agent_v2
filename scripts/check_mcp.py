"""MCP 서버 동작 확인 (시나리오 5.1). 실행: python scripts/check_mcp.py

LLM 없이 MCP client로 서버에 연결해서 Tool 목록을 조회하고, 각 Tool을 직접 호출한다.
(search_product_docs는 처음 실행 시 임베딩을 만들기 때문에 OPENAI_API_KEY가 필요하다)
"""
import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent.parent
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

SERVER = StdioServerParameters(command=sys.executable, args=[str(ROOT / "mcp_server" / "loan_server.py")])


def show(title, result):
    print(f"\n▶ {title}")
    for c in result.content:
        text = getattr(c, "text", str(c))
        try:
            print(json.dumps(json.loads(text), ensure_ascii=False, indent=2)[:1500])
        except json.JSONDecodeError:
            print(text[:1500])


async def main():
    async with stdio_client(SERVER) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            tools = await session.list_tools()
            print("Tool 목록:", [t.name for t in tools.tools])

            show("calc_loan(10000000, 5.0, 12)",
                 await session.call_tool("calc_loan", {"principal": 10_000_000, "annual_rate": 5.0, "months": 12}))
            show('get_customer_profile("C001")', await session.call_tool("get_customer_profile", {"customer_id": "C001"}))
            show('get_customer_profile("C999")', await session.call_tool("get_customer_profile", {"customer_id": "C999"}))
            show('check_eligibility(customer_id="C001")', await session.call_tool("check_eligibility", {"customer_id": "C001"}))
            show('search_product_docs("전세자금대출 중도상환수수료")',
                 await session.call_tool("search_product_docs", {"query": "전세자금대출 중도상환수수료"}))


if __name__ == "__main__":
    asyncio.run(main())
