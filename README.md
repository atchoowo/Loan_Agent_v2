# 여신 상담 AI Agent 서비스

> **English summary**
>
> A multi-agent loan consultation service built with LangGraph. Consultation tools (loan repayment calculator, product document RAG, customer lookup, eligibility and limit check) run as a separate **MCP server** (FastMCP, stdio). A **Supervisor** routes each question to three agents (`rag_agent`, `calc_agent`, `recommend_agent`) that load those tools through `langchain-mcp-adapters`, and chains them for multi-step questions such as "check this customer's max limit, then calculate the monthly payment." Customer conditions are kept per `user_id` as **long-term memory** (LangGraph Store), and conversation context per `thread_id`.
>
> The graph is served over HTTP with **FastAPI** (`/chat`, `/customers/{id}/eligibility`, plus a token-streaming `/chat/stream` endpoint using Server-Sent Events). A **human-in-the-loop** option pauses the graph with `interrupt()` when a recommended limit is 100M KRW or more and resumes after a counselor approves or rejects. The same MCP server also works in **Claude Desktop** without code changes. Eligibility and repayment logic are pure Python functions covered by pytest, so the LLM only decides which tool to call.
>
> Stack: Python 3.11, LangGraph 0.3, langgraph-supervisor, MCP 1.4 / langchain-mcp-adapters 0.0.6, FastAPI, ChromaDB. Product documents and customer data are fictional, for a course project (KB ACE Academy, Practical AI Agent).

KB ACE Academy 실전 AI Agent 최종과제입니다.

중간과제에서 만든 여신 상담 Agent(상품 문서 검색, 상환액 계산)에 맞춤 상품 추천을 더하고, 상담 Tool은 MCP 서버로 분리하고, 통합 Agent는 FastAPI로 열어 다른 시스템이 HTTP로 호출할 수 있게 만들었습니다.

## 실행 환경

| 항목 | 버전 |
|---|---|
| Python | 3.11.18 (macOS, 명세서 기준 3.11. 3.10.2에서도 같은 결과 확인) |
| langchain / langchain-core | 0.3.21 / 0.3.56 |
| langchain-openai | 0.3.11 |
| langgraph / langgraph-supervisor | 0.3.20 / 0.0.22 |
| mcp | 1.4.1 (FastMCP 서버) |
| langchain-mcp-adapters | 0.0.6 |
| fastapi / uvicorn | 0.115.12 / 0.34.0 |
| chromadb / langchain-chroma | 0.6.3 / 0.2.3 |
| LLM / 임베딩 | gpt-6-luna (reasoning_effort="none") / text-embedding-3-small |

전체 패키지와 버전은 requirements.txt에 고정해 두었습니다. MCP client 사용법은 langchain-mcp-adapters 버전마다 다르기 때문에, 위 버전 그대로 설치해야 합니다.

## 설치

프로젝트 최상위 폴더(KB_박상욱_상담Agent_v2)에서 진행합니다.

```bash
# 1. 가상환경 생성
python3.11 -m venv .venv          # Windows: py -3.11 -m venv .venv

# 2. 가상환경 활성화 (셸에 맞는 것 하나)
source .venv/bin/activate          # macOS / Linux (bash, zsh)
source .venv/bin/activate.fish     # macOS / Linux (fish)
.venv\Scripts\activate             # Windows

# 3. 패키지 설치
pip install -r requirements.txt

# 4. API 키 설정: .env.example을 복사해 .env를 만들고 OPENAI_API_KEY를 입력
cp .env.example .env               # Windows: copy .env.example .env
```

.env 파일 내용은 아래와 같습니다. TAVILY_API_KEY는 사용하지 않으므로 비워 두어도 됩니다.

```
OPENAI_API_KEY=sk-...
```

## 실행 순서

MCP 서버는 따로 켜지 않아도 됩니다. Agent나 API 서버가 시작될 때 mcp_server/loan_server.py를 자식 프로세스(stdio)로 직접 실행하고 연결합니다.

### 1. 테스트 (LLM 없이 실행, 선택)

판정 함수, 계산 함수, API endpoint 일부를 확인합니다.

```bash
python -m pytest -q tests
```

19 passed가 나오면 정상입니다. 폴더 경로에 대괄호([ ])가 들어 있으면 pytest가 경로를 잘못 해석하므로, 반드시 위처럼 tests 폴더를 지정해서 실행해야 합니다.

### 2. MCP 서버 단독 확인 (선택)

```bash
python scripts/check_mcp.py
```

MCP 서버에 직접 연결해 Tool 4개 목록과 각 Tool의 호출 결과를 출력합니다. 처음 실행할 때 상품설명서 임베딩을 만들어 chroma_db 폴더가 생깁니다.

### 3. API 서버 실행

터미널 하나에서 서버를 켜 둡니다.

```bash
uvicorn api.main:app --port 8000
```

Application startup complete가 나오면 준비된 것입니다. 브라우저에서 http://localhost:8000/docs 를 열면 Swagger 문서에서 endpoint를 직접 호출해 볼 수 있습니다.

### 4. 시나리오 노트북 실행

API 서버를 켜 둔 상태에서 main.ipynb를 열고, 커널을 .venv 파이썬으로 선택한 뒤 Run All을 실행합니다. 명세서 5장 시나리오(5.1 ~ 5.6)가 순서대로 실행되고, 첫 부분에서 그래프 구조 이미지를 docs/graph.png로 저장합니다.

이전 실행의 대화 기록이 남지 않도록, 노트북을 다시 실행할 때는 API 서버도 새로 켠 뒤 실행하는 것을 권장합니다.

### 5. 스크립트로 확인 (선택)

노트북 없이 터미널에서 확인할 수도 있습니다.

```bash
python scripts/check_graph.py    # Supervisor 통합 Agent (시나리오 5.3, 5.4), 결과는 logs/check_graph.log에도 저장
python scripts/check_api.py      # FastAPI (시나리오 5.5), API 서버가 켜져 있어야 함
```

## API

| Method | Path | 설명 |
|---|---|---|
| GET | /health | 서버 상태 확인 |
| POST | /chat | user_id, thread_id, message를 받아 통합 Agent의 답변을 반환 |
| GET | /customers/{customer_id}/eligibility | 고객번호로 상품 3종의 자격과 예상 한도를 반환 (LLM 사용 안 함) |
| POST | /chat/stream | /chat과 같은 요청. 진행 상황과 답변을 Server-Sent Events로 생성되는 즉시 전송 (고급 기능) |

요청과 응답 형식, curl과 requests 호출 예시는 docs/api.md에 정리했습니다.

## 고급 기능

| 기능 | 사용 방법 |
|---|---|
| Streaming | `POST /chat/stream`. 이벤트 형식은 docs/api.md 참고 |
| Human-in-the-loop | `build_graph(tools, hitl=True)`로 만든 그래프에서만 동작. 예상 한도 1억원 이상이면 interrupt로 멈추고, `Command(resume={"approved": True 또는 False, ...})`로 재개. 기본 그래프와 API는 꺼진 상태 |
| Claude Desktop MCP 연결 | docs/claude_desktop_config.example.json의 경로를 내 PC 경로로 바꿔 Claude Desktop 설정 파일의 mcpServers에 추가하고 앱을 재시작 |

실행 결과는 main.ipynb의 고급 기능 섹션에 있습니다.

## 폴더 구조

```
KB_박상욱_상담Agent_v2/
├── README.md
├── REPORT.md                   프로젝트 레포트
├── requirements.txt
├── .env.example                키 이름만 적은 예시 파일
├── main.ipynb                  시나리오 실행 결과
├── data/
│   ├── docs/                   상품설명서 3종 (RAG 검색 대상)
│   └── customers.json          가상 고객 6명
├── docs/
│   ├── graph.png               통합 그래프 구조 이미지
│   ├── api.md                  API 명세와 호출 예시
│   ├── prompts.md              Agent별 프롬프트와 AI에게 요청한 주요 프롬프트
│   ├── claude_desktop_config.example.json   Claude Desktop MCP 등록 예시
│   └── images/                 Swagger, Claude Desktop 화면 캡처
├── mcp_server/
│   └── loan_server.py          FastMCP 서버 (Tool 4개)
├── src/
│   ├── finance.py              상환 계산 순수 함수
│   ├── rules.py                자격 · 한도 판정 순수 함수, 고객 조회
│   ├── rag.py                  문서 로드 · 분할 · ChromaDB · retriever
│   ├── agents.py               rag / calc / recommend Agent, 고객 조건 메모리 Tool, 상담원 승인(HITL)
│   └── supervisor.py           Supervisor 통합 그래프 조립, MCP 연결
├── api/
│   └── main.py                 FastAPI 앱
├── tests/                      pytest (판정 · 계산 함수, API endpoint)
└── scripts/                    MCP · 그래프 · API 동작 확인 스크립트
```

## 참고

- 대화 기록(MemorySaver)과 고객 조건(InMemoryStore)은 메모리에만 저장되므로, 노트북 커널이나 API 서버를 다시 켜면 초기화됩니다.
- Windows에서 MCP stdio 연결 오류가 나면, 실행하는 파일 맨 위에 `asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())`를 추가합니다. (scripts/check_mcp.py에는 이미 들어 있습니다)
- .env, .venv, chroma_db, logs 폴더는 제출 파일과 git 저장소에서 제외했습니다.
