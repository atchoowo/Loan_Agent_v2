"""FastAPI 서비스 확인 (시나리오 5.5). 실행 전에 다른 터미널에서 서버를 켜 둔다.
    uvicorn api.main:app --port 8000
실행: python scripts/check_api.py
"""
import json

import requests

BASE = "http://localhost:8000"


def show(title, r):
    print(f"\n▶ {title}\n  status: {r.status_code}")
    print("  " + json.dumps(r.json(), ensure_ascii=False, indent=2).replace("\n", "\n  "))


show("① GET /health", requests.get(f"{BASE}/health"))
show("② GET /customers/C001/eligibility", requests.get(f"{BASE}/customers/C001/eligibility"))
show("③ GET /customers/C999/eligibility", requests.get(f"{BASE}/customers/C999/eligibility"))
show("④ POST /chat (1,000만원 / 5% / 12개월)", requests.post(f"{BASE}/chat", json={
    "user_id": "u-api", "thread_id": "a1", "message": "1,000만원을 연 5%로 12개월 빌리면 월 얼마야?"}, timeout=180))
show("⑤ POST /chat (같은 thread: 24개월)", requests.post(f"{BASE}/chat", json={
    "user_id": "u-api", "thread_id": "a1", "message": "그럼 24개월이면?"}, timeout=180))
show("⑥ POST /chat (message 없음)", requests.post(f"{BASE}/chat", json={"user_id": "u-api"}))
