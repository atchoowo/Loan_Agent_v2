# 여신 상담 AI Agent API 명세

통합 Agent(Supervisor + rag / calc / recommend Agent)를 HTTP로 호출하는 FastAPI 서비스입니다.

## 서버 실행

프로젝트 최상위 폴더에서 가상환경을 켠 뒤 실행합니다. MCP 서버(`mcp_server/loan_server.py`)는 API 서버가 켜질 때 자동으로 함께 실행되므로 따로 켜지 않아도 됩니다.

```bash
source .venv/bin/activate              # fish: source .venv/bin/activate.fish / Windows: .venv\Scripts\activate
uvicorn api.main:app --port 8000
```

- Swagger 문서: http://localhost:8000/docs
- 서버가 켜져 있는 동안 대화 기록(thread_id)과 고객 조건(user_id)을 기억합니다. 서버를 다시 켜면 초기화됩니다.

## Endpoint 요약

| Method | Path | 설명 | LLM 사용 |
|---|---|---|---|
| GET | `/health` | 서버 상태 확인 | X |
| POST | `/chat` | 상담 질문 → 통합 Agent 답변 | O |
| GET | `/customers/{customer_id}/eligibility` | 고객번호로 상품 3종 자격 · 예상 한도 판정 | X |

---

## GET /health

서버 상태를 확인합니다.

**Response 200**
```json
{"status": "ok"}
```

---

## POST /chat

통합 Agent에게 질문하고 답변을 받습니다.

**Request body**

| 필드 | 타입 | 필수 | 설명 |
|---|---|---|---|
| `user_id` | string | O | 고객 식별자. 같은 user_id면 대화(thread)가 바뀌어도 고객이 말한 조건을 기억합니다 (Long-term Memory) |
| `thread_id` | string | O | 대화 식별자. 같은 thread_id면 이전 대화 맥락을 이어받습니다 (Short-term Memory) |
| `message` | string | O | 고객 질문 |

**Response 200**

| 필드 | 타입 | 설명 |
|---|---|---|
| `user_id` | string | 요청한 user_id |
| `thread_id` | string | 요청한 thread_id |
| `answer` | string | 통합 Agent의 최종 답변 |
| `agents` | string[] | 이번 질문을 처리한 Agent (호출 순서) |

```json
{
  "user_id": "u-api",
  "thread_id": "a1",
  "answer": "1,000만원을 연 5%로 12개월 원리금균등상환하면 월 상환액은 856,075원입니다. ...",
  "agents": ["calc_agent"]
}
```

**오류**

| 상태 코드 | 경우 |
|---|---|
| 422 | 필수 값(`user_id`, `thread_id`, `message`)이 없거나 빈 문자열 |
| 500 | 상담 처리 중 오류 (LLM 호출 실패 등) |

---

## GET /customers/{customer_id}/eligibility

고객번호로 상품 3종(직장인 신용대출, 전세자금대출, 아파트 담보대출)의 가입 자격과 예상 최대 한도를 판정합니다. LLM 없이 판정 함수(`src/rules.py`)만 사용합니다.

**Path parameter**

| 이름 | 설명 |
|---|---|
| `customer_id` | 고객번호 (C001 ~ C006) |

**Response 200** (`/customers/C001/eligibility`)
```json
{
  "customer_id": "C001",
  "name": "김민준",
  "results": [
    {"product": "직장인 신용대출", "eligible": true, "max_limit": 50000000, "reasons": []},
    {"product": "전세자금대출", "eligible": true, "max_limit": 200000000, "reasons": []},
    {"product": "아파트 담보대출", "eligible": false, "max_limit": 0, "reasons": ["아파트 구입·보유 계획 없음"]}
  ]
}
```

**Response 404** (`/customers/C999/eligibility`)
```json
{"detail": "고객을 찾을 수 없습니다: C999"}
```

---

## 호출 예시

### curl

```bash
curl http://localhost:8000/health

curl http://localhost:8000/customers/C001/eligibility

curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "u-api", "thread_id": "a1", "message": "1,000만원을 연 5%로 12개월 빌리면 월 얼마야?"}'

# 같은 thread_id로 이어서 질문하면 이전 조건(1,000만원 / 5%)을 이어받습니다
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"user_id": "u-api", "thread_id": "a1", "message": "그럼 24개월이면?"}'
```

### Python (requests)

```python
import requests

BASE = "http://localhost:8000"

requests.get(f"{BASE}/health").json()
# {'status': 'ok'}

requests.get(f"{BASE}/customers/C002/eligibility").json()

r = requests.post(f"{BASE}/chat", json={
    "user_id": "u-api",
    "thread_id": "a1",
    "message": "C003 고객이 신용대출을 최대 한도로 연 4.2%에 5년 빌리면 월 얼마야?",
})
print(r.json()["answer"])   # 한도 1억원 → 월 1,850,691원
print(r.json()["agents"])   # ['recommend_agent', 'calc_agent']
```

같은 호출을 묶어 둔 확인 스크립트: `python scripts/check_api.py` (서버를 먼저 켜 둔 상태에서 실행)
