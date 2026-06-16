import requests
import json

BASE = "http://localhost:9001/api/v1"

resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin456"})
data = resp.json()
token = data["access_token"]
h = {"Authorization": f"Bearer {token}"}
print("登录OK")

from datetime import datetime, timedelta

print("\n0. 先创建一个新的 AI")
resp = requests.post(f"{BASE}/incidents/1/action-items", headers=h, json={
    "title": "升级测试任务",
    "description": "测试",
    "status": "in_progress",
    "priority": 1,
    "due_date": (datetime.utcnow() - timedelta(days=1)).isoformat() + "Z"
})
print(f"创建 AI: {resp.status_code}")
ai = resp.json()
print(f"  id={ai.get('id')}, status={ai.get('status')}")
new_ai_id = ai.get('id')

print("\n1. 测试改进措施升级")
resp = requests.post(f"{BASE}/incidents/1/action-items/{new_ai_id}/escalate", headers=h, json={
    "reason": "任务已超期且无法联系到负责人",
})
print(f"状态: {resp.status_code}")
print(f"响应: {json.dumps(resp.json(), ensure_ascii=False)}")

print("\n2. 测试追责总览")
resp = requests.get(f"{BASE}/incidents/1/action-items/overdue/summary", headers=h)
print(f"状态: {resp.status_code}")
print(f"响应: {json.dumps(resp.json(), ensure_ascii=False)}")
