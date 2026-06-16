import requests
import json
from datetime import datetime, timedelta

BASE = "http://localhost:9002/api/v1"


def run():
    print("=" * 60)
    print("[TEST] 1. 登录 (admin/admin123) -> 强制改密")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"})
    print(f"  status={resp.status_code}")
    d = resp.json()
    print(f"  must_change_password={d.get('must_change_password')}")
    token1 = d["access_token"]
    refresh1 = d["refresh_token"]
    h = {"Authorization": f"Bearer {token1}"}

    print()
    print("=" * 60)
    print("[TEST] 2. 强制改密（联动 token 失效）")
    resp = requests.post(f"{BASE}/auth/change-password", headers=h, json={
        "old_password": "admin123",
        "new_password": "admin456",
        "confirm_password": "admin456"
    })
    print(f"  status={resp.status_code}, msg={resp.json()}")

    print()
    print("=" * 60)
    print("[TEST] 3. 旧 token 立即失效 (401)")
    resp = requests.get(f"{BASE}/auth/me", headers=h)
    print(f"  status={resp.status_code}, detail={resp.json().get('detail')}")

    print()
    print("=" * 60)
    print("[TEST] 4. 旧 refresh_token 也失效 (401)")
    resp = requests.post(f"{BASE}/auth/refresh", json={"refresh_token": refresh1})
    print(f"  status={resp.status_code}, detail={resp.json().get('detail')}")

    print()
    print("=" * 60)
    print("[TEST] 5. 新密码登录")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin456"})
    print(f"  status={resp.status_code}")
    d = resp.json()
    token2 = d["access_token"]
    refresh2 = d["refresh_token"]
    h = {"Authorization": f"Bearer {token2}"}
    print(f"  must_change_password={d.get('must_change_password')}")

    print()
    print("=" * 60)
    print("[TEST] 6. 创建测试事故")
    start = (datetime.utcnow() - timedelta(hours=72)).isoformat() + "Z"
    resolved = (datetime.utcnow() - timedelta(hours=24)).isoformat() + "Z"
    resp = requests.post(f"{BASE}/incidents", headers=h, json={
        "title": "事故A - 数据库连接池耗尽",
        "description": "高峰期连接池耗尽，连接等待超时。",
        "status": "resolved",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "核心交易系统不可用，影响全平台用户",
        "root_cause": "连接池 max_connections 配置过小 + 慢查询占用连接",
        "lessons_learned": "需完善连接池监控和慢查询治理",
        "alert_triggered_at": start,
        "acknowledged_at": start,
        "started_at": start,
        "resolved_at": resolved,
        "timezone": "Asia/Shanghai",
        "tags": ["数据库", "连接池", "性能"]
    })
    inc1 = resp.json()
    print(f"  status={resp.status_code}, id={inc1.get('id')}")
    inc_id = inc1["id"]

    resp = requests.post(f"{BASE}/incidents", headers=h, json={
        "title": "事故B - 缓存击穿",
        "description": "热点 key 同时过期，DB 压力大",
        "status": "resolved",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "首页响应慢",
        "root_cause": "热点数据缓存策略不合理",
        "lessons_learned": "永不过期 + 互斥锁",
        "timezone": "Asia/Shanghai",
        "tags": ["缓存", "Redis", "性能"]
    })
    print(f"  事故B: status={resp.status_code}, id={resp.json().get('id')}")

    resp = requests.post(f"{BASE}/incidents", headers=h, json={
        "title": "事故C - 数据库慢查询",
        "description": "订单查询未走索引，慢查询导致连接池被占满",
        "status": "in_progress",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "订单查询超时",
        "root_cause": "连接池耗尽和慢查询共同作用",
        "timezone": "Asia/Shanghai",
        "tags": ["数据库", "性能", "索引"]
    })
    print(f"  事故C(相似A): status={resp.status_code}, id={resp.json().get('id')}")

    print()
    print("=" * 60)
    print("[TEST] 7. 语义相似度查询（事故A vs 其他）")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/find-similar?min_similarity=0.05&use_semantic=true", headers=h)
    print(f"  status={resp.status_code}, 命中={len(resp.json())}")
    for s in resp.json():
        title = s["incident"]["title"]
        score = s["similarity_score"]
        det = s.get("detail") or {}
        print(f"    - {title}: total={score}, semantic={det.get('semantic_score')}, tags={s['common_tags']}")

    print()
    print("=" * 60)
    print("[TEST] 8. 相似度配置查询")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/similarity-config", headers=h)
    print(f"  {json.dumps(resp.json(), ensure_ascii=False)}")

    print()
    print("=" * 60)
    print("[TEST] 9. timezone DST 信息查询")
    resp = requests.get(f"{BASE}/timezone/info", headers=h)
    print(f"  status={resp.status_code}, {json.dumps(resp.json(), ensure_ascii=False)}")

    resp = requests.get(f"{BASE}/timezone/info?tz_name=America/New_York", headers=h)
    print(f"  America/New_York: status={resp.status_code}, {json.dumps(resp.json(), ensure_ascii=False)}")

    print()
    print("=" * 60)
    print("[TEST] 10. 创建改进措施(已过期73h -> 将触发SLA自动升级到L3)")
    due_old = (datetime.utcnow() - timedelta(hours=73)).isoformat() + "Z"
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items", headers=h, json={
        "title": "SLA测试: 数据库连接池升级",
        "description": "采购新连接池软件",
        "status": "pending",
        "priority": 1,
        "due_date": due_old
    })
    print(f"  status={resp.status_code}, ai_id={resp.json().get('id')}, escalation_level={resp.json().get('escalation_level')}")
    ai_id = resp.json()["id"]

    print()
    print("=" * 60)
    print("[TEST] 11. SLA 信息 & 手动触发升级")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/action-items/sla/info", headers=h)
    print(f"  sla-info status={resp.status_code}")
    data = resp.json()
    for ai in data["action_items"]:
        print(f"    - {ai['title']}: 当前L{ai['current_escalation_level']} / 目标L{ai['target_sla_level']} / 超期{ai['overdue_hours']}h / 需升级={ai['needs_escalation']}")

    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/sla/run-escalation", headers=h)
    print(f"  run-escalation status={resp.status_code}, {json.dumps(resp.json(), ensure_ascii=False)}")

    print()
    print("=" * 60)
    print("[TEST] 12. 催办自适应 - 创建提醒 + 响应确认")
    resp = requests.post(f"{BASE}/incidents/{inc_id}/reminders", headers=h, json={
        "user_id": 1,
        "message": "请处理连接池改进措施",
        "reminder_type": "action_item",
        "scheduled_at": datetime.utcnow().isoformat() + "Z",
        "incident_id": inc_id,
        "related_entity_id": ai_id,
        "related_entity_type": "action_item"
    })
    rem = resp.json()
    rem_id = rem["id"]
    print(f"  创建提醒 status={resp.status_code}, id={rem_id}, adaptive_factor={rem.get('adaptive_factor')}")

    resp = requests.post(f"{BASE}/reminders/{rem_id}/send", headers=h)
    print(f"  发送: {resp.status_code}")

    resp = requests.post(f"{BASE}/reminders/{rem_id}/acknowledge", headers=h)
    print(f"  确认响应: {resp.status_code}, acknowledged={resp.json().get('acknowledged')}, response_time={resp.json().get('response_time_seconds')}s")

    resp = requests.get(f"{BASE}/reminders/1/adaptive-stats", headers=h)
    print(f"  用户自适应统计: status={resp.status_code}")
    print(f"  {json.dumps(resp.json(), ensure_ascii=False, indent=2)}")

    print()
    print("=" * 60)
    print("[TEST] 13. 报告导出断点续传 (Range 0-50)")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/export/markdown",
                        headers={"Authorization": f"Bearer {token2}", "Range": "bytes=0-50"})
    print(f"  Range 0-50: status={resp.status_code}, Content-Range={resp.headers.get('Content-Range')}, len={len(resp.content)}")
    print(f"  content: {resp.content[:50]}")

    print()
    print("=" * 60)
    print("[TEST] 14. 会话管理 - 当前会话列表")
    resp = requests.get(f"{BASE}/auth/sessions", headers=h)
    print(f"  status={resp.status_code}")
    d = resp.json()
    print(f"  total={d['total_sessions']}, active={d['active_sessions']}")
    for s in d["sessions"][:2]:
        print(f"    - id={s['id']}, revoked={s['is_revoked']}, ip={s.get('client_ip')}")

    print()
    print("=" * 60)
    print("[TEST] 15. 创建第二个会话（模拟多终端），再踢用户下线")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin456"})
    token3 = resp.json()["access_token"]
    refresh3 = resp.json()["refresh_token"]
    h3 = {"Authorization": f"Bearer {token3}"}
    print(f"  第二次登录 token3 OK")

    resp = requests.get(f"{BASE}/auth/sessions", headers=h3)
    d = resp.json()
    print(f"  会话数: total={d['total_sessions']}, active={d['active_sessions']}")

    print()
    print("[TEST] 15b. 踢用户下线 (kick admin)")
    resp = requests.post(f"{BASE}/auth/users/1/kick", headers=h3)
    print(f"  kick: status={resp.status_code}, {json.dumps(resp.json(), ensure_ascii=False)}")

    print()
    print("=" * 60)
    print("[TEST] 16. 踢下线后，所有 token 失效 (含 token3)")
    resp = requests.get(f"{BASE}/auth/me", headers=h3)
    print(f"  token3 -> 401: {resp.status_code}, {resp.json().get('detail')}")

    resp = requests.post(f"{BASE}/auth/refresh", json={"refresh_token": refresh3})
    print(f"  refresh3 -> 401: {resp.status_code}, {resp.json().get('detail')}")

    print()
    print("=" * 60)
    print("[TEST] 17. 重新登录 -> 再次验证恢复")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin456"})
    print(f"  重新登录: {resp.status_code}")
    new_token = resp.json()["access_token"]
    nh = {"Authorization": f"Bearer {new_token}"}
    resp = requests.get(f"{BASE}/auth/me", headers=nh)
    print(f"  me: {resp.status_code}, username={resp.json().get('username')}")

    print()
    print("=" * 60)
    print("[TEST] 18. 自适应退避策略信息")
    resp = requests.get(f"{BASE}/reminders/backoff-info", headers=nh)
    d = resp.json()
    print(f"  adaptive_enabled={d['adaptive_enabled']}")
    print(f"  档位: accelerated/standard/relaxed")
    for i in range(min(3, len(d['schedules']['standard']))):
        std = d['schedules']['standard'][i]
        acc = d['schedules']['accelerated'][i]
        rel = d['schedules']['relaxed'][i]
        print(f"    retry {i}: acc={acc['backoff_hours']}h / std={std['backoff_hours']}h / rel={rel['backoff_hours']}h")

    print()
    print("=" * 60)
    print("[TEST] 19. 改进措施追责总览")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/action-items/overdue/summary", headers=nh)
    print(f"  {json.dumps(resp.json(), ensure_ascii=False, indent=2)}")

    print()
    print("=" * 60)
    print("✅ 所有测试流程完成")
    print("=" * 60)


try:
    run()
except Exception as e:
    import traceback
    traceback.print_exc()
