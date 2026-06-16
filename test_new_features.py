import requests
import json

BASE = "http://localhost:9001/api/v1"

def run():
    print("=" * 60)
    print("1. 测试登录（默认账号 + 强制改密）")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin123"})
    print(f"登录: {resp.status_code}")
    data = resp.json()
    print(f"  must_change_password: {data.get('must_change_password')}")
    print(f"  has access_token: {'access_token' in data}")
    print(f"  has refresh_token: {'refresh_token' in data}")
    access_token = data["access_token"]
    refresh_token = data.get("refresh_token", "")
    headers = {"Authorization": f"Bearer {access_token}"}

    print()
    print("=" * 60)
    print("2. 测试修改密码（用默认密码登录必须改密）")
    resp = requests.post(f"{BASE}/auth/change-password", headers=headers, json={
        "old_password": "admin123",
        "new_password": "admin456",
        "confirm_password": "admin456"
    })
    print(f"改密: {resp.status_code}")
    print(f"  response: {resp.json()}")

    print()
    print("=" * 60)
    print("3. 重新登录测试")
    resp = requests.post(f"{BASE}/auth/login", data={"username": "admin", "password": "admin456"})
    print(f"新密码登录: {resp.status_code}")
    data2 = resp.json()
    print(f"  must_change_password: {data2.get('must_change_password')}")
    new_access = data2["access_token"]
    new_refresh = data2.get("refresh_token", "")
    headers = {"Authorization": f"Bearer {new_access}"}

    print()
    print("=" * 60)
    print("4. 测试 Token 刷新（会话续期）")
    resp = requests.post(f"{BASE}/auth/refresh", json={"refresh_token": new_refresh})
    print(f"刷新 Token: {resp.status_code}")
    r = resp.json()
    print(f"  new access token: {'access_token' in r}")
    if "access_token" in r:
        # 刷新 token 后使用新 token
        headers = {"Authorization": f"Bearer {r['access_token']}"}

    from datetime import datetime, timedelta
    start = (datetime.utcnow() - timedelta(hours=2)).isoformat() + "Z"
    ack = (datetime.utcnow() - timedelta(hours=1, minutes=50)).isoformat() + "Z"
    resolved = datetime.utcnow().isoformat() + "Z"

    print()
    print("=" * 60)
    print("5. 测试创建事故（含时区字段）")
    resp = requests.post(f"{BASE}/incidents", headers=headers, json={
        "title": "测试事故 - 数据库连接异常",
        "description": "生产环境数据库连接池耗尽",
        "status": "resolved",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "影响全平台用户登录",
        "root_cause": "连接池配置过小 + 慢查询",
        "lessons_learned": "需加强连接池监控",
        "alert_triggered_at": start,
        "acknowledged_at": ack,
        "started_at": start,
        "resolved_at": resolved,
        "timezone": "Asia/Shanghai",
        "tags": ["数据库", "连接池", "性能"]
    })
    print(f"创建事故1: {resp.status_code}")
    if resp.status_code != 201:
        print(f"  ERROR: {resp.json()}")
    inc1 = resp.json()
    print(f"  id: {inc1.get('id')}, timezone: {inc1.get('timezone')}")
    inc_id = inc1["id"]

    resp = requests.post(f"{BASE}/incidents", headers=headers, json={
        "title": "测试事故 - 缓存击穿",
        "description": "热点 key 过期导致缓存击穿",
        "status": "resolved",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "商品详情页响应缓慢",
        "root_cause": "热点数据未设置合理过期策略",
        "lessons_learned": "使用互斥锁 + 永不过期",
        "timezone": "Asia/Shanghai",
        "tags": ["缓存", "Redis", "性能"]
    })
    print(f"创建事故2: {resp.status_code}, id={resp.json().get('id')}")

    resp = requests.post(f"{BASE}/incidents", headers=headers, json={
        "title": "测试事故 - 数据库慢查询",
        "description": "索引未命中导致慢查询",
        "status": "in_progress",
        "severity": "sev3",
        "responsible_team": "平台组",
        "impact_scope": "订单查询接口超时",
        "root_cause": "连接池+慢查询",
        "timezone": "Asia/Shanghai",
        "tags": ["数据库", "性能", "索引"]
    })
    print(f"创建事故3: {resp.status_code}, id={resp.json().get('id')}")

    print()
    print("=" * 60)
    print("6. 测试相似事故查询（阈值过滤）")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/find-similar?min_similarity=0.1", headers=headers)
    print(f"相似事故查询(阈值0.1): {resp.status_code}")
    sims = resp.json()
    print(f"  找到 {len(sims)} 个相似事故")
    for s in sims:
        print(f"    - {s['incident']['title']}: score={s['similarity_score']}, common={s['common_tags']}")

    resp = requests.get(f"{BASE}/incidents/{inc_id}/find-similar?min_similarity=0.5", headers=headers)
    print(f"相似事故查询(阈值0.5): {resp.status_code}")
    print(f"  找到 {len(resp.json())} 个相似事故")

    print()
    print("=" * 60)
    print("7. 测试创建改进措施（事务 + 追责闭环）")
    due = (datetime.utcnow() + timedelta(days=3)).isoformat() + "Z"
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items", headers=headers, json={
        "title": "优化连接池配置",
        "description": "调整 max_connections 并增加监控告警",
        "status": "pending",
        "priority": 1,
        "due_date": due
    })
    print(f"创建改进措施: {resp.status_code}")
    if resp.status_code != 201:
        print(f"  ERROR: {resp.json()}")
    act = resp.json()
    print(f"  id: {act.get('id')}, status: {act.get('status')}")
    act_id = act["id"]

    print()
    print("=" * 60)
    print("8. 测试改进措施延期申请")
    ext_date = (datetime.utcnow() + timedelta(days=10)).isoformat() + "Z"
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/{act_id}/request-extension", headers=headers, json={
        "extension_due_date": ext_date,
        "extension_reason": "需要走采购流程，预计延期1周"
    })
    print(f"延期申请: {resp.status_code}")
    act_ext = resp.json()
    print(f"  status: {act_ext.get('status')}")

    print()
    print("=" * 60)
    print("9. 测试改进措施延期审批")
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/{act_id}/review-extension", headers=headers, json={
        "approved": True,
        "review_notes": "同意延期"
    })
    print(f"延期审批: {resp.status_code}")
    act_appr = resp.json()
    print(f"  status: {act_appr.get('status')}")

    print()
    print("=" * 60)
    print("10. 测试完成改进措施 + 验收")
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/{act_id}/complete", headers=headers, json={
        "evidence": "已调整连接池配置，监控已配置"
    })
    print(f"完成改进: {resp.status_code}")

    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/{act_id}/review-completion", headers=headers, json={
        "approved": True,
        "review_notes": "验收通过"
    })
    print(f"验收改进: {resp.status_code}")
    print(f"  reviewed_by: {resp.json().get('reviewed_by')}")

    print()
    print("=" * 60)
    print("11. 测试追责历史查询")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/action-items/{act_id}/history", headers=headers)
    print(f"历史查询: {resp.status_code}")
    history = resp.json()
    print(f"  共 {len(history)} 条记录")
    for h in history:
        print(f"    - {h['action_type']} by user {h.get('changed_by', h.get('user_id', 'N/A'))}")

    print()
    print("=" * 60)
    print("12. 测试改进措施升级")
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items", headers=headers, json={
        "title": "测试待升级任务",
        "description": "测试升级功能",
        "status": "in_progress",
        "priority": 1,
        "due_date": (datetime.utcnow() - timedelta(days=1)).isoformat() + "Z"
    })
    act2 = resp.json()
    act2_id = act2["id"]
    resp = requests.post(f"{BASE}/incidents/{inc_id}/action-items/{act2_id}/escalate", headers=headers, json={
        "reason": "任务已超期且无法联系到负责人",
    })
    print(f"升级: {resp.status_code}")
    act_escalated = resp.json()
    print(f"  status: {act_escalated.get('status')}, level: {act_escalated.get('escalation_level')}")

    print()
    print("=" * 60)
    print("13. 测试催办提醒退避策略")
    resp = requests.post(f"{BASE}/incidents/{inc_id}/reminders", headers=headers, json={
        "user_id": 1,
        "message": "请尽快处理改进措施",
        "reminder_type": "action_item",
        "scheduled_at": datetime.utcnow().isoformat() + "Z",
        "incident_id": inc_id,
        "related_entity_id": act2_id,
        "related_entity_type": "action_item"
    })
    print(f"创建提醒: {resp.status_code}")
    rem = resp.json()
    rem_id = rem.get("id")
    print(f"  rem_id: {rem_id}")

    resp = requests.post(f"{BASE}/reminders/{rem_id}/send", headers=headers)
    print(f"发送提醒(1): {resp.status_code}")

    resp = requests.post(f"{BASE}/reminders/{rem_id}/send", headers=headers)
    print(f"重复发送(2 - 退避拦截): {resp.status_code}")
    if resp.status_code != 200:
        err = resp.json()
        print(f"  detail: {err.get('detail', err)}")

    resp = requests.get(f"{BASE}/reminders/backoff-info", headers=headers)
    print(f"退避配置查询: {resp.status_code}")
    print(f"  config: {json.dumps(resp.json(), ensure_ascii=False)}")

    print()
    print("=" * 60)
    print("14. 测试改进措施追责总览")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/action-items/overdue/summary", headers=headers)
    print(f"追责总览: {resp.status_code}")
    print(f"  summary: {json.dumps(resp.json(), ensure_ascii=False, indent=2)}")

    print()
    print("=" * 60)
    print("15. 测试报告导出 + 流式导出 + 时区")
    resp = requests.get(f"{BASE}/incidents/{inc_id}/export/markdown", headers=headers)
    print(f"Markdown 导出: {resp.status_code}, size={len(resp.content)}")

    resp = requests.get(f"{BASE}/incidents/{inc_id}/export/markdown?stream=true", headers=headers)
    print(f"Markdown 流式导出: {resp.status_code}, size={len(resp.content)}")

    resp = requests.get(f"{BASE}/incidents/{inc_id}/export/json", headers=headers)
    print(f"JSON 导出: {resp.status_code}")
    data = resp.json()
    print(f"  timezone in export: {data.get('timezone')}")
    print(f"  alert_time: {data.get('timeline', {}).get('alert_triggered_at')}")

    resp = requests.get(f"{BASE}/incidents/export/batch?export_format=markdown&stream=true", headers=headers)
    print(f"批量 Markdown 流式导出: {resp.status_code}, size={len(resp.content)}")

    resp = requests.get(f"{BASE}/incidents/export/batch?export_format=json&stream=true", headers=headers)
    print(f"批量 JSON 流式导出: {resp.status_code}, size={len(resp.content)}")

    resp = requests.get(f"{BASE}/incidents/{inc_id}/report/preview", headers=headers)
    print(f"报告预览: {resp.status_code}")

    print()
    print("=" * 60)
    print("16. 测试登出（会话失效）")
    resp = requests.post(f"{BASE}/auth/logout", headers=headers)
    print(f"登出: {resp.status_code}")

    resp = requests.get(f"{BASE}/incidents", headers=headers)
    print(f"登出后访问(应该401): {resp.status_code}")

    print()
    print("=" * 60)
    print("✅ 所有功能测试完成！")
    print("=" * 60)

try:
    run()
except Exception as e:
    import traceback
    traceback.print_exc()
