# 여신 상담 AI Agent 서비스화 프로젝트 레포트

- 작성자: 박상욱
- 과정: KB ACE Academy 실전 AI Agent 최종과제

## 1. 프로젝트 개요

중간과제에서는 질문을 분류해서 상품 문서를 찾아 답하거나 상환액을 계산하는 상담 Agent를 노트북 안에서 만들었다. 이번 과제는 이 Agent를 실제 업무에서 쓸 수 있는 형태로 확장하는 것이 목표였다.

확장한 내용은 세 가지다.

- 계산, 문서 검색, 고객 조회, 자격 판정 Tool을 MCP 서버로 분리했다. Agent는 MCP client로 Tool을 불러와 쓰기 때문에, 같은 Tool을 다른 Agent나 도구에서도 그대로 쓸 수 있다.
- 고객 조건으로 상품 자격과 예상 한도를 판정하는 추천 Agent를 추가했고, 고객이 말한 조건을 user_id별로 기억해서 대화가 바뀌어도 이어서 상담하도록 했다.
- 상품 문의, 계산, 추천 Agent를 Supervisor로 묶고, 이 통합 Agent를 FastAPI로 감싸 HTTP로 호출할 수 있게 했다.

중간과제에서 정했던 원칙은 그대로 가져갔다. 계산과 자격 판정은 LLM이 아니라 코드(순수 함수)가 하고, LLM은 어떤 Tool을 어떤 값으로 부를지만 판단한다. 문서에 없거나 고객이 말하지 않은 값은 가정하지 않고 되묻는다.

## 2. 설치 및 실행 방법

### 실행 환경

| 항목 | 버전 |
|---|---|
| Python | 3.11.18 (macOS) |
| langchain / langchain-core | 0.3.21 / 0.3.56 |
| langchain-openai | 0.3.11 |
| langgraph / langgraph-supervisor | 0.3.20 / 0.0.22 |
| mcp | 1.4.1 |
| langchain-mcp-adapters | 0.0.6 |
| fastapi / uvicorn | 0.115.12 / 0.34.0 |
| chromadb / langchain-chroma | 0.6.3 / 0.2.3 |
| LLM / 임베딩 | gpt-6-luna (reasoning_effort="none") / text-embedding-3-small |

강의 실습 저장소의 requirements.txt와 같은 버전(LangChain 0.3, LangGraph 0.3, langchain-mcp-adapters 0.0.x 계열)을 사용했고, 이번 과제에 필요한 패키지만 남겨 버전을 고정했다. 개발은 PC에 설치되어 있던 Python 3.10.2로 시작했는데, 제출 전에 명세서 기준인 3.11과 맞지 않는다는 걸 확인했다. 그래서 3.11.18로 가상환경을 새로 만들어 pytest, MCP 확인 스크립트, 노트북 전체를 다시 실행했고 결과가 같은 것을 확인했다. 제출한 노트북은 3.11에서 실행한 결과다. 3.10에서 개발하면서 겪은 문제는 9장에 정리했다.

### 설치

프로젝트 최상위 폴더에서 실행한다.

```bash
python3.11 -m venv .venv
source .venv/bin/activate          # fish 셸은 activate.fish, Windows는 .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # .env에 OPENAI_API_KEY 입력
```

### 실행 순서

MCP 서버는 따로 켜지 않는다. 노트북이나 API 서버가 시작될 때 mcp_server/loan_server.py를 자식 프로세스(stdio)로 실행하고 연결한다.

1. 테스트 (LLM 없음, 선택)
   ```bash
   python -m pytest -q tests        # 19 passed
   ```
   폴더 경로에 대괄호가 있으면 pytest가 경로를 잘못 읽으므로 tests 폴더를 꼭 지정한다.
2. API 서버 실행 (터미널 하나를 계속 켜 둔다)
   ```bash
   uvicorn api.main:app --port 8000
   ```
   http://localhost:8000/docs 에서 Swagger 문서를 확인할 수 있다.
3. main.ipynb 실행: 커널을 .venv로 선택하고 Run All. 5.5 시나리오가 2번에서 켠 API 서버를 호출한다.

자세한 내용과 확인용 스크립트 사용법은 README.md에 정리했다.

## 3. 전체 구조 설명

```
[호출하는 쪽: main.ipynb · Swagger(/docs) · curl]
        | HTTP
[FastAPI  api/main.py]  GET /health · POST /chat · GET /customers/{id}/eligibility
        |
[Supervisor 통합 Agent  src/supervisor.py, src/agents.py]
   checkpointer = MemorySaver   (thread_id별 대화 기억)
   store        = InMemoryStore (user_id별 고객 조건 기억)
   rag_agent / calc_agent / recommend_agent
        | MCP (stdio)
[MCP 서버  mcp_server/loan_server.py]
   calc_loan · search_product_docs · get_customer_profile · check_eligibility
        |
[src/finance.py · src/rules.py · src/rag.py]  ->  data/docs/*.md (ChromaDB) · data/customers.json
```

코드를 Tool, 판단, 서비스 세 층으로 나눴다.

| 층 | 폴더 | 역할 | 이렇게 나눈 이유 |
|---|---|---|---|
| 로직 | src/finance.py, rules.py, rag.py | 상환 계산, 자격 판정, 문서 검색 | LLM 없이 테스트할 수 있는 순수 함수로 두어 정답을 먼저 확정했다 |
| Tool | mcp_server/loan_server.py | 위 함수를 MCP Tool로 등록 | Agent 코드와 분리해서, 판정 기준이 바뀌어도 src만 고치면 된다. 같은 서버를 다른 Agent나 Cursor에서도 쓸 수 있다 |
| 판단 | src/agents.py, supervisor.py | 어떤 Agent가 어떤 Tool을 쓸지 결정 | Agent별로 필요한 Tool만 줘서 역할을 좁혔다 |
| 서비스 | api/main.py | 통합 Agent를 HTTP로 제공 | 노트북 밖의 시스템이 호출할 수 있게 했다 |

MCP 서버 파일은 로직을 갖고 있지 않고 src의 함수를 감싸기만 한다. 그래서 같은 판정 함수 하나를 MCP Tool(check_eligibility)과 API(/customers/{id}/eligibility)가 함께 쓰고, 어느 쪽으로 물어도 결과가 같다.

FastAPI는 서버가 켜질 때(lifespan) MCP 서버를 연결하고 그래프를 한 번만 만들어 두고, /chat 요청마다 재사용한다. 요청마다 그래프를 새로 만들면 MCP 서버를 매번 켜야 하고 메모리도 초기화되어, 같은 thread에서 이전 조건을 이어받을 수 없기 때문이다. Request와 Response는 Pydantic 모델로 정의해서 Swagger에 자동으로 표시되고, 필수 값이 빠진 요청은 422로 응답한다.

![Swagger](docs/images/swagger_docs.png)

## 4. 통합 그래프 설명

![graph](docs/graph.png)

langgraph-supervisor의 create_supervisor로 Supervisor와 Agent 3개를 묶었다. 그림에서 맨 위 supervisor가 질문을 받아 아래 Agent 중 하나에게 넘기고, Agent가 일을 마치면 다시 supervisor로 돌아온다. 각 Agent 안의 agent와 tools는 LLM이 판단하고 Tool을 실행하는 과정을 반복하는 ReAct 구조(create_react_agent)다.

| Agent | 역할 | 받은 Tool |
|---|---|---|
| Supervisor | 질문을 보고 담당 Agent에게 넘기고, 결과를 모아 최종 답변. 범위 밖 질문은 위임하지 않고 안내 | Agent로 넘기는 handoff Tool (자동 생성) |
| rag_agent | 상품 조건 문의. 검색된 내용만 근거로 답하고 출처 표시 | search_product_docs |
| calc_agent | 상환액 계산. 값이 빠지면 되묻고, 후속 질문은 이전 조건을 이어받음 | calc_loan |
| recommend_agent | 가입 가능 상품, 예상 한도, 불가 사유 안내. 고객 조건 저장과 조회 | get_customer_profile, check_eligibility, save_customer_profile, load_customer_profile |

Agent에게 Tool을 전부 주지 않고 필요한 것만 나눠 준 이유는, 역할을 좁혀야 엉뚱한 Tool을 부르지 않기 때문이다. 4주차에 배운 "Agent 하나에 모든 일을 맡기면 판단이 흐려진다"는 내용을 그대로 적용했다.

여러 단계가 필요한 질문은 Supervisor 프롬프트에 규칙으로 넣었다. 고객의 한도를 알아야 계산할 수 있으면 recommend_agent에서 한도를 확인한 뒤 calc_agent에게 넘기고, 고객이 받을 수 있는 상품 중 특정 조건을 물으면 recommend_agent에서 가입 가능 상품을 확인한 뒤 rag_agent에게 넘긴다. 실제로 "C003 고객이 신용대출을 최대 한도로 연 4.2%에 5년 빌리면 월 얼마야?"는 recommend_agent가 한도 1억원을 확인하고, calc_agent가 1억 / 4.2% / 60개월로 계산해 1,850,691원을 답했다.

check_eligibility는 고객번호로도, 대화에서 들은 조건 값으로도 호출할 수 있게 만들었다. 고객번호가 없는 고객(시나리오 5.3의 u-kim)도 같은 Tool과 같은 판정 함수로 처리하기 위해서다. 조건은 중첩된 dict 하나로 받지 않고 나이, 재직기간, 연소득 같은 값을 하나씩 받도록 했는데, LLM이 평평한 인자 목록을 더 정확하게 채우기 때문이다.

## 5. Long-term Memory 설계

| 구분 | 저장소 | 키 | 기억 범위 |
|---|---|---|---|
| Short-term Memory | MemorySaver (checkpointer) | thread_id | 같은 대화 안의 이전 메시지 |
| Long-term Memory | InMemoryStore (store) | user_id | 대화가 바뀌어도 유지되는 고객 조건 |

무엇을 저장하는가: 고객이 대화에서 직접 말한 본인 조건이다. 나이, 재직기간(개월), 연소득, 무주택 여부, 세대주 여부, 전세 계약 여부·지역·보증금, 아파트 구입/보유 목적·시세·선순위 채권·생애최초 여부를 check_eligibility와 같은 이름으로 저장해서, 불러온 값을 그대로 판정에 넘길 수 있게 했다.

어디에 저장하는가: Store의 ("profile", user_id) 네임스페이스에 "conditions" 키 하나로 저장한다. 그래프를 실행할 때 config의 configurable에 user_id를 함께 넘기고, 메모리 Tool이 이 값을 읽는다.

언제 저장하는가: 고객이 본인 조건을 말했을 때만 save_customer_profile을 호출한다. 이미 저장된 조건이 있으면 새로 말한 값만 덮어쓴다. 고객번호(C001 등)로 조회하는 경우는 그 고객의 조건이 아니라 상담 대상의 정보이므로 저장하지 않는다.

언제 꺼내 쓰는가: 고객번호 없이 "제가 받을 수 있는 …"처럼 본인 기준으로 물으면 load_customer_profile로 저장된 조건을 먼저 불러와 check_eligibility에 넘긴다. 저장된 조건이 없으면 임의로 가정하지 않고 필요한 항목을 되묻는다.

메모리 Tool 두 개는 MCP 서버가 아니라 Agent 쪽(src/agents.py)에 정의했다. MCP 서버는 별도 프로세스라 그래프의 Store에 접근할 수 없기 때문이다.

시나리오 5.3에서 u-kim이 t1에서 조건을 말하자 Store에 8개 항목이 저장됐고, 새 대화 t2에서 "제가 받을 수 있는 신용대출 최대 금액을 연 5%로 36개월 빌리면?"이라고 묻자 저장된 조건을 불러와 한도 5,000만원을 확인한 뒤 1,498,545원을 계산했다. 저장된 조건이 없는 u-new는 재직기간, 연소득, 주택 보유 여부 등을 되물었다.

## 6. 시나리오 테스트 결과

main.ipynb에서 5장 시나리오를 모두 실행했고, 필수 항목은 전부 통과했다.

| 항목 | 결과 | 확인 내용 |
|---|---|---|
| 5.1 MCP 서버 | 통과 | Tool 4개 조회, calc_loan 856,075원, C001 조회, C999는 서버가 멈추지 않고 안내 반환, C001 판정, 전세 중도상환수수료 "없음" 검색 |
| 5.2 자격 · 한도 판정 | 6/6 통과 | 고객 6명의 가능 여부, 한도, 불가 사유 일치. 추천 Agent도 C002를 같은 결과로 안내 |
| 5.3 Long-term Memory | 3/3 통과 | t2(새 대화)에서 저장된 조건으로 1,498,545원, u-new는 되묻기, Store 내용 출력 |
| 5.4 Supervisor | 7/7 통과 | 위임 순서 일치. 여러 단계 질문 2개(recommend -> calc, recommend -> rag)와 범위 밖 안내 포함 |
| 5.5 FastAPI | 6/6 통과 | 200, 200, 404, 856,075원, 같은 thread에서 438,714원, 422 |
| 5.6 테스트 코드 | 통과 | 판정 함수(고객 6명)와 월 상환액 5개 assert 통과 |

미통과 항목은 없다. 각 시나리오에서 Supervisor가 어느 Agent에게 넘겼는지와 Agent가 어떤 Tool을 어떤 인자로 호출했는지를 노트북 출력에 함께 남겼다.

## 7. 구현한 고급 기능

명세서 2장의 선택 구현사항 중 네 가지를 구현했다. 고급 기능은 기본 동작과 시나리오 결과에 영향을 주지 않도록, 새 endpoint를 추가하거나 옵션을 켤 때만 동작하게 만들었다. 실행 결과는 main.ipynb의 고급 기능 섹션에 있다.

- pytest + FastAPI TestClient 자동 테스트 (2-3 서비스 품질): tests 폴더에 19개 테스트를 만들었다. 고객 6명의 한도, 불가 사유 문구, 없는 고객 조회, 시나리오에 나오는 월 상환액 5개, 잘못된 입력(0원, 0개월, 음수 금리) 처리를 LLM 없이 확인한다. API는 TestClient로 /health, C001 판정, C999 404, message 누락 422를 확인한다. TestClient를 with 없이 쓰면 lifespan이 실행되지 않아 MCP 연결 없이도 테스트할 수 있다. 스트리밍 endpoint를 추가한 뒤에는 /chat/stream에 message가 없을 때 422가 나오는지도 확인하도록 테스트를 하나 더 넣었다.

- Streaming endpoint POST /chat/stream (2-3 서비스 품질): /chat은 답변이 다 만들어진 뒤에 한 번에 돌려주기 때문에, recommend_agent와 calc_agent를 차례로 거치는 질문은 몇 초 동안 아무 반응이 없다. 그래서 같은 그래프를 실행하면서 진행 상황과 답변을 Server-Sent Events로 바로바로 보내는 endpoint를 따로 만들었다. graph.astream에 updates와 messages 두 가지 모드를 같이 걸고, updates에서는 Supervisor가 transfer_to_로 일을 넘기는 순간을 찾아 agent 이벤트를, messages에서는 Supervisor가 만드는 최종 답변 토큰만 골라 token 이벤트로 보낸다. 노트북에서 C003 신용대출 질문(5.4의 5번)을 보냈을 때 recommend_agent, calc_agent 순서로 진행 표시가 먼저 오고, 답변은 77개 조각으로 나뉘어 도착했다. 금액은 /chat 결과와 같았다.

- Human-in-the-loop, 한도 1억원 이상이면 상담원 승인 (2-3 서비스 품질): src/agents.py의 with_approval이 MCP의 check_eligibility Tool을 감싼다. 판정은 그대로 MCP 서버가 하고, 결과에 1억원 이상 한도가 있으면 interrupt로 그래프를 멈춘다. 상담원이 Command(resume=...)로 승인하면 한도를 그대로 안내하고, 거절하면 1억원 이상 상품의 한도는 말하지 않고 영업점 상담원이 따로 안내한다고 답한다. 멈춘 상태는 checkpointer에 저장되기 때문에 같은 thread_id로 이어서 실행할 수 있다. 시나리오 고객 대부분이 1억원 이상 한도를 갖고 있어서 이 기능을 항상 켜 두면 필수 시나리오가 전부 승인 대기에서 멈춘다. 그래서 build_graph(tools, hitl=True)로 만든 그래프에서만 동작하게 하고 기본값은 꺼 두었다. 노트북에서 C006(1억 미만, 바로 안내), C003(멈춤 후 승인, 신용대출 1억원과 아파트 담보대출 6억 3천만원 안내), C004(멈춤 후 거절, 아파트 담보대출 한도 안내 보류) 세 경우를 확인했다. 이번 과제에서는 상담원의 승인을 노트북 셀에서 코드로 넘겼는데, 실제 서비스라면 /chat이 승인 대기 상태를 돌려주고 상담원 화면에서 승인 API를 호출하는 식으로 연결하면 될 것 같다.

- MCP 서버를 Claude Desktop에 연결 (2-2 MCP · Agent 구조 심화): Tool을 MCP 서버로 분리한 이유가 다른 Agent나 도구에서도 같은 Tool을 쓰기 위해서였기 때문에, 실제로 그게 되는지 확인해 봤다. Claude Desktop 설정 파일의 mcpServers에 loan-tools라는 이름으로 이 프로젝트의 .venv 파이썬과 loan_server.py 경로를 등록하고 앱을 다시 켰더니, 코드를 한 줄도 고치지 않고 Tool 4개가 인식됐다. Claude 대화창에서 "C002 고객이 받을 수 있는 대출을 판정해줘"라고 물어보니 check_eligibility가 호출되어 노트북과 같은 결과(전세자금대출 1억 2천만원 가능, 신용대출은 재직 8개월이라 불가)가 나왔다. 설정 예시는 docs/claude_desktop_config.example.json, 실행 화면은 docs/images/claude_desktop_mcp.png에 있다.

![Claude Desktop에서 loan-tools 호출](docs/images/claude_desktop_mcp.png)

## 8. AI와 협업한 방식

이번 과제도 Claude를 활용해서 진행했다. 코드는 대부분 Claude가 작성했다. 나는 진행 방식과 순서를 정하고, 내 PC에서 직접 실행해 결과를 확인하고, 문제가 보이면 원인 분석과 수정을 요청하는 역할을 했다.

이번에는 git을 써서 진행하고 싶어서, 시작할 때 폴더 구조와 .gitignore를 먼저 만들고 GitHub 비공개 저장소에 연결했다. 그다음 단계(미션)를 나눠서 한 단계가 끝나고 동작을 확인할 때마다 커밋했다. 확인 전인 파일은 커밋에서 빼고, 확인한 다음에 따로 커밋했다.

```
고급 기능 추가 (Streaming, Human-in-the-loop, Claude Desktop MCP 연결)
README 기록 작성
시나리오 실행 결과 노트북 및 그래프 구조 이미지 추가   (실제로는 레포트와 프롬프트 정리 커밋인데 메시지를 잘못 재사용함)
시나리오 실행 결과 노트북 및 그래프 구조 이미지 추가
FastAPI 상담 서비스 구현 (endpoint 3개) 및 API 명세 추가
Agent 3종, Long-term Memory, Supervisor 통합 그래프 구현
MCP 서버 구현 (Tool 4개) 및 확인 스크립트 추가
중간과제 코드 이전 및 자격·한도 판정 함수 추가
pytest 추가
프로젝트 구조 및 환경 설정
```

받은 코드는 그대로 넘기지 않고 loan_server.py, build_agents 함수, api/main.py를 파일 단위로 읽으면서 Tool이 어디서 정의되고 어떤 Agent에 배분되는지, API 서버가 언제 MCP 서버를 띄우는지 확인했다.

검증은 단계마다 확인용 스크립트(scripts/check_mcp.py, check_graph.py, check_api.py)로 먼저 했다. 스크립트 결과를 터미널에서 스크롤로 보기 어려워서 check_graph.py는 결과를 로그 파일로도 저장하도록 바꿨고, 그 로그를 시나리오 정답과 하나씩 대조했다.

실행 결과를 보고 찾은 문제와 수정 내용은 아래와 같다.

- 새 대화(t2)에서 저장된 고객 조건을 못 불러오고, Supervisor가 recommend_agent를 계속 다시 호출함. 로그 마지막의 Store 출력이 비어 있었음  
  → 메모리 Tool이 get_store() 대신 InjectedStore로 Store를 주입받도록 변경 (9장)

- 고객번호로 조회했는데 save_customer_profile을 빈 값으로 호출  
  → recommend_agent 프롬프트에 "고객번호로 조회한 경우 저장하지 않는다" 추가

- 저장된 조건 중 일부만 check_eligibility에 넘김  
  → "불러온 값을 빠짐없이 넘긴다" 규칙 추가

- 고급 기능용 만기일시상환 Tool을 서버에 넣었더니 Tool 목록이 5개가 됨  
  → 시나리오 5.1 기준(4개)에 맞추기 위해 제외

- /chat 응답의 agents에 같은 Agent가 두 번 들어감  
  → Supervisor로 돌아가는 handoff 메시지를 제외하고 연속된 같은 이름은 한 번만 세도록 수정

- 노트북 5.5에서 첫 질문인데 "앞서와 같이"로 답함  
  → 확인 스크립트로 같은 thread를 먼저 사용해서 기록이 남아 있던 것. API 서버를 새로 켜고 다시 실행

- /chat/stream에서 답변 토큰은 오는데 "어느 Agent로 넘어갔는지" 진행 표시가 안 나옴  
  → handoff 메시지는 LLM 토큰이 아니어서 messages 모드에 안 잡힘. updates 모드를 같이 받아서 Supervisor의 transfer_to_ 메시지를 찾도록 수정

- 진행 표시를 넣었더니 같은 handoff가 두 번 찍힘  
  → handoff마다 tool_call_id를 기억해 두고 한 번만 보내도록 수정

- HITL 그래프에서 C003, C004가 멈추지 않고 "판정 도구에 오류가 발생했다"고 답함  
  → async Tool 안에서 interrupt()가 그래프 config를 못 찾아 에러가 났고, ToolNode가 그 에러를 도구 오류 메시지로 바꿔 Agent에게 넘긴 것. Tool이 config를 주입받아 직접 컨텍스트에 넣도록 수정 (9장)

주요 프롬프트와 Agent별 시스템 프롬프트는 docs/prompts.md에 정리했다.

## 9. 어려웠던 점과 해결 방법

환경 설정에서 시간이 꽤 걸렸다. PyCharm으로 프로젝트를 처음 열었을 때 맥 공용 파이썬의 패키지를 전부 색인하느라 화면이 멈춰서 아무것도 클릭할 수 없었다. 프로젝트 전용 가상환경(.venv)을 터미널에서 먼저 만들고 인터프리터를 바꾸니 색인이 금방 끝났다. 그 과정에서 터미널이 fish 셸이라 가상환경 활성화 명령이 activate.fish여야 한다는 것, 폴더 경로의 대괄호 때문에 pytest는 tests 폴더를 직접 지정해야 한다는 것도 알게 되어 README에 적어 두었다.

가장 오래 걸린 문제는 Long-term Memory였다. 강의 코드처럼 메모리 Tool 안에서 get_store()로 Store를 꺼냈는데, 판정은 정상으로 나오는데도 새 대화에서 조건을 불러오지 못했다. 로그를 보니 저장 자체가 되지 않아 Store가 비어 있었다. 원인은 get_store()가 비동기 Tool 안에서는 Python 3.11 이상에서만 동작한다는 점이었다. MCP Tool이 비동기라 그래프 전체를 비동기로 실행하는데, 내 환경이 Python 3.10이라 조용히 실패하고 있었다. 메모리 Tool이 store 인자를 InjectedStore로 직접 주입받도록 바꾸니 버전과 상관없이 동작했다. 에러 없이 결과만 틀리는 문제라 원인을 찾기 어려웠는데, Store 내용을 출력해 보는 한 줄이 결정적이었다.

MCP 서버를 만들면서 별도 프로세스로 실행된다는 점 때문에 신경 쓸 것이 있었다. 서버가 src 폴더를 찾을 수 있도록 서버 파일에서 프로젝트 경로를 직접 추가했고, API 키도 서버가 .env에서 직접 읽게 했다. stdio 방식은 표준 출력으로 MCP 메시지를 주고받기 때문에 서버 코드에서 print를 쓰면 연결이 깨진다는 점도 주의했다. 없는 고객번호를 조회하면 예외를 내지 않고 error가 담긴 결과를 돌려주도록 해서, 서버가 멈추지 않고 Agent가 그 내용을 고객에게 안내할 수 있게 했다.

고급 기능의 Human-in-the-loop에서 같은 문제를 한 번 더 만났다. 승인 대기로 멈춰야 할 C003, C004가 멈추지 않고 "판정 도구에 오류가 발생했다"는 답변이 나왔다. 노트북에는 에러가 하나도 없어서 처음에는 프롬프트 문제인 줄 알았다. 그런데 interrupt()도 내부에서 get_store()처럼 현재 그래프의 config를 꺼내 쓰기 때문에, Python 3.10의 비동기 Tool 안에서는 config를 찾지 못해 예외가 났던 것이다. 이 예외를 ToolNode가 잡아서 도구 오류 메시지로 바꿔 Agent에게 넘겼고, Agent는 그걸 그대로 고객에게 안내했다. Tool이 config를 인자로 주입받아 직접 컨텍스트에 넣어 주도록 고치니 C003은 승인 후 안내, C004는 거절 후 한도 보류까지 의도대로 동작했다. 메모리 때 겪은 원인을 기억하고 있어서 이번에는 빨리 찾을 수 있었다.

두 문제 모두 Python 3.10이라서 생긴 문제였다. 명세서가 3.11을 기준으로 한 데는 이런 이유도 있었을 것 같다. 제출 전에 3.11로 가상환경을 다시 만들어 전체를 돌려 봤고, 두 수정 방식(InjectedStore, config 직접 주입)은 3.11에서도 그대로 동작했다. 처음 환경을 만들 때 명세서의 버전 조건을 먼저 확인했으면 시간을 아낄 수 있었을 것이다.

노트북에서는 마지막에 MCP 연결을 닫는 셀에서 에러가 났다. Jupyter에서 연결을 연 작업과 닫는 작업이 달라서 생기는 문제였다. MCP 서버는 커널의 자식 프로세스라 커널을 종료하면 함께 종료되므로, 닫는 셀을 지우고 안내 문구로 바꿨다.

이번 과제를 하면서 Tool을 MCP로 분리하고 Agent를 API로 여는 구조가 왜 필요한지 이해하게 됐다. 처음에는 Tool을 굳이 서버로 빼는 게 번거롭게 느껴졌는데, 판정 함수 하나를 MCP Tool과 API가 함께 쓰는 것을 보면서, 규칙이 바뀌어도 한 곳만 고치면 되는 구조라는 점이 와닿았다. 또 LLM의 판단이 들어가는 부분은 한 번에 원하는 대로 동작하지 않아서, Agent 호출 순서와 Tool 인자를 출력해 두고 결과를 대조하는 과정이 중요하다는 것을 다시 느꼈다.
