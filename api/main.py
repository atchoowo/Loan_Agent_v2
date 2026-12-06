"""여신 상담 서비스 FastAPI 앱.

실행 (프로젝트 최상위 폴더에서):
    uvicorn api.main:app --reload --port 8000
문서: http://localhost:8000/docs

[고급] POST /chat/stream : 답변을 토큰 단위로 전송 (Server-Sent Events)

- 서버가 켜질 때(lifespan) MCP 서버를 연결하고 Supervisor 그래프를 한 번만 만든다.
- /chat 은 그 그래프를 재사용한다. (MemorySaver·InMemoryStore도 서버가 켜져 있는 동안 유지)
- /customers/{id}/eligibility 는 LLM 없이 판정 함수(src/rules.py)만 사용한다.
"""
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from pydantic import BaseModel, Field

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT))
load_dotenv(PROJECT_ROOT / ".env")

from src.rules import evaluate_eligibility, get_customer  # noqa: E402
from src.supervisor import build_graph, mcp_tools  # noqa: E402

AGENT_NAMES = {"rag_agent", "calc_agent", "recommend_agent"}


# ---------------------------------------------------------------- 서버 시작/종료
@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp_tools() as tools:              # MCP 서버(stdio) 실행 + 연결
        app.state.graph = build_graph(tools)     # 그래프는 여기서 한 번만 생성
        yield                                    # 서버가 켜져 있는 동안 연결 유지
    # with 블록을 빠져나오면 MCP 서버도 함께 종료된다


app = FastAPI(
    title="여신 상담 AI Agent API",
    description="상품 문의 · 상환액 계산 · 맞춤 상품 추천을 처리하는 Supervisor 통합 Agent 서비스",
    version="1.0.0",
    lifespan=lifespan,
)


# ---------------------------------------------------------------- Request / Response 모델
class ChatRequest(BaseModel):
    user_id: str = Field(..., min_length=1, description="고객 식별자. 같은 user_id면 대화가 바뀌어도 고객 조건을 기억",
                         examples=["u-api"])
    thread_id: str = Field(..., min_length=1, description="대화 식별자. 같은 thread_id면 이전 대화 맥락을 이어받음",
                           examples=["a1"])
    message: str = Field(..., min_length=1, description="고객 질문", examples=["1,000만원을 연 5%로 12개월 빌리면 월 얼마야?"])


class ChatResponse(BaseModel):
    user_id: str
    thread_id: str
    answer: str = Field(description="통합 Agent의 최종 답변")
    agents: list[str] = Field(description="이번 질문을 처리한 Agent (호출 순서)")


class EligibilityItem(BaseModel):
    product: str = Field(description="상품명")
    eligible: bool = Field(description="가입 가능 여부")
    max_limit: int = Field(description="예상 최대 한도(원). 가입 불가면 0")
    reasons: list[str] = Field(description="가입 불가 사유 (가능하면 빈 목록)")


class EligibilityResponse(BaseModel):
    customer_id: str
    name: str
    results: list[EligibilityItem]


class HealthResponse(BaseModel):
    status: str


# ---------------------------------------------------------------- Endpoint
@app.get("/health", response_model=HealthResponse, summary="서버 상태 확인")
async def health():
    return {"status": "ok"}


@app.post("/chat", response_model=ChatResponse, summary="상담 질문 (Supervisor 통합 Agent)")
async def chat(req: ChatRequest, request: Request):
    graph = request.app.state.graph
    config = {"configurable": {"thread_id": req.thread_id, "user_id": req.user_id}, "recursion_limit": 40}
    try:
        result = await graph.ainvoke({"messages": [HumanMessage(req.message)]}, config)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(status_code=500, detail=f"상담 처리 중 오류가 발생했습니다: {e}") from e

    messages = result["messages"]
    # 이번 질문 이후에 추가된 메시지에서 답변한 Agent 순서를 뽑는다
    last_human = max(i for i, m in enumerate(messages) if isinstance(m, HumanMessage))
    agents = []
    for m in messages[last_human + 1:]:
        # Agent의 실제 답변만 센다 (Supervisor로 돌아가는 handoff 메시지는 tool_calls가 있어서 제외)
        if isinstance(m, AIMessage) and m.name in AGENT_NAMES and m.content and not m.tool_calls:
            if not agents or agents[-1] != m.name:
                agents.append(m.name)
    return ChatResponse(user_id=req.user_id, thread_id=req.thread_id,
                        answer=messages[-1].content, agents=agents)


@app.get("/customers/{customer_id}/eligibility", response_model=EligibilityResponse,
         summary="고객번호로 상품 3종 자격 · 예상 한도 판정 (LLM 없음)",
         responses={404: {"description": "고객을 찾을 수 없음"}})
async def customer_eligibility(customer_id: str):
    customer = get_customer(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail=f"고객을 찾을 수 없습니다: {customer_id}")
    return EligibilityResponse(customer_id=customer["customer_id"], name=customer["name"],
                               results=evaluate_eligibility(customer))


# ---------------------------------------------------------------- [고급] Streaming
@app.post("/chat/stream", summary="상담 질문 - 답변을 토큰 단위로 전송 (Server-Sent Events)",
          response_description="text/event-stream. 한 줄에 하나씩 `data: {JSON}` 이벤트")
async def chat_stream(req: ChatRequest, request: Request):
    """/chat과 같은 그래프를 실행하되, 진행 상황과 답변을 생성되는 즉시 흘려보낸다.

    이벤트 종류
    - {"type": "agent", "name": "calc_agent"} : Supervisor가 해당 Agent에게 일을 넘김
    - {"type": "token", "content": "..."}       : Supervisor 최종 답변의 토큰
    - {"type": "done"}                          : 답변 완료
    """
    graph = request.app.state.graph
    config = {"configurable": {"thread_id": req.thread_id, "user_id": req.user_id}, "recursion_limit": 40}

    def sse(payload: dict) -> str:
        return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"

    async def events():
        announced = set()
        try:
            # updates: 노드가 끝날 때의 상태 변경 -> Supervisor의 handoff(transfer_to_*)를 찾는다
            # messages: LLM 토큰 단위 출력 -> Supervisor의 최종 답변만 흘려보낸다
            async for namespace, mode, data in graph.astream(
                    {"messages": [HumanMessage(req.message)]}, config,
                    stream_mode=["updates", "messages"], subgraphs=True):
                if mode == "updates":
                    if namespace or not isinstance(data, dict):
                        continue
                    update = data.get("supervisor") or {}
                    msgs = update.get("messages", []) if isinstance(update, dict) else []
                    # handoff 때는 이전 대화 전체 + transfer 메시지가 함께 오므로 마지막 메시지만 본다
                    last = msgs[-1] if msgs else None
                    if (isinstance(last, ToolMessage) and (last.name or "").startswith("transfer_to_")
                            and last.tool_call_id not in announced):
                        announced.add(last.tool_call_id)   # 같은 handoff가 두 번 전달되는 경우가 있어 한 번만 보낸다
                        yield sse({"type": "agent", "name": last.name.removeprefix("transfer_to_")})
                    continue
                chunk, _meta = data
                where = namespace[0].split(":")[0] if namespace else ""
                if (isinstance(chunk, AIMessageChunk) and where == "supervisor"
                        and isinstance(chunk.content, str) and chunk.content):
                    yield sse({"type": "token", "content": chunk.content})
            yield sse({"type": "done"})
        except Exception as e:  # noqa: BLE001
            yield sse({"type": "error", "detail": str(e)})

    return StreamingResponse(events(), media_type="text/event-stream")
