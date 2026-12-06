"""FastAPI endpoint 테스트 (LLM 없이 실행 가능한 것만). 실행: python -m pytest -q tests

TestClient를 with 없이 쓰면 lifespan(MCP 연결·그래프 생성)이 실행되지 않는다.
/chat 의 실제 답변은 LLM이 필요하므로 main.ipynb 5.5에서 서버를 띄워 확인한다.
"""
from fastapi.testclient import TestClient

from api.main import app

client = TestClient(app)


def test_health():
    r = client.get("/health")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_eligibility_c001():
    r = client.get("/customers/C001/eligibility")
    assert r.status_code == 200
    limits = [item["max_limit"] for item in r.json()["results"]]
    assert limits == [50_000_000, 200_000_000, 0]


def test_eligibility_not_found():
    r = client.get("/customers/C999/eligibility")
    assert r.status_code == 404
    assert "찾을 수 없습니다" in r.json()["detail"]


def test_chat_missing_message():
    r = client.post("/chat", json={"user_id": "u-api"})
    assert r.status_code == 422


def test_chat_stream_missing_message():
    r = client.post("/chat/stream", json={"user_id": "u-api", "thread_id": "x"})
    assert r.status_code == 422
