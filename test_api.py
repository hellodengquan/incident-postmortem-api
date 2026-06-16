#!/usr/bin/env python3
import requests
import json

BASE_URL = "http://localhost:9000/api/v1"


def main():
    print("=== 事故复盘 API 测试 ===\n")

    print("1. 登录测试")
    resp = requests.post(
        f"{BASE_URL}/auth/login",
        data={"username": "admin", "password": "admin123"}
    )
    print(f"   状态码: {resp.status_code}")
    assert resp.status_code == 200, "登录失败"
    token = resp.json()["access_token"]
    headers = {"Authorization": f"Bearer {token}"}
    print(f"   Token 获取成功: {token[:30]}...\n")

    print("2. 获取当前用户信息")
    resp = requests.get(f"{BASE_URL}/auth/me", headers=headers)
    print(f"   状态码: {resp.status_code}")
    print(f"   用户: {resp.json()['username']}, 角色: {resp.json()['role']}\n")

    print("3. 创建事故")
    incident_data = {
        "title": "数据库连接超时事故",
        "description": "生产环境数据库连接池耗尽，导致服务响应缓慢",
        "status": "resolved",
        "severity": "sev2",
        "responsible_team": "平台组",
        "impact_scope": "影响所有用户，服务响应时间从100ms增加到5s",
        "root_cause": "数据库连接池配置过小，高峰期连接耗尽",
        "lessons_learned": "需要根据流量预估合理配置连接池大小",
        "tags": ["数据库", "连接池", "性能"]
    }
    resp = requests.post(f"{BASE_URL}/incidents", json=incident_data, headers=headers)
    print(f"   状态码: {resp.status_code}")
    assert resp.status_code == 201, f"创建事故失败: {resp.text}"
    incident = resp.json()
    incident_id = incident["id"]
    print(f"   事故ID: {incident_id}, 标题: {incident['title']}\n")

    print("4. 获取事故列表")
    resp = requests.get(f"{BASE_URL}/incidents", headers=headers)
    print(f"   状态码: {resp.status_code}")
    print(f"   总数: {resp.json()['total']}\n")

    print("5. 添加时间线事件")
    timeline_data = {
        "event_type": "告警触发",
        "description": "监控系统检测到数据库连接数飙升",
        "occurred_at": "2024-01-15T10:00:00Z"
    }
    resp = requests.post(
        f"{BASE_URL}/incidents/{incident_id}/timelines",
        json=timeline_data,
        headers=headers
    )
    print(f"   状态码: {resp.status_code}")
    print(f"   时间线事件: {resp.json()['event_type']}\n")

    print("6. 创建改进措施")
    action_data = {
        "title": "增加数据库连接池大小",
        "description": "将连接池从50增加到200",
        "status": "in_progress",
        "priority": 1,
        "due_date": "2024-01-20T00:00:00Z"
    }
    resp = requests.post(
        f"{BASE_URL}/incidents/{incident_id}/action-items",
        json=action_data,
        headers=headers
    )
    print(f"   状态码: {resp.status_code}")
    print(f"   改进措施: {resp.json()['title']}\n")

    print("7. 获取模板列表")
    resp = requests.get(f"{BASE_URL}/templates", headers=headers)
    print(f"   状态码: {resp.status_code}")
    templates = resp.json()
    print(f"   模板数量: {len(templates)}")
    for t in templates:
        print(f"     - {t['name']}")
    print()

    print("8. 催办事故")
    resp = requests.post(f"{BASE_URL}/incidents/{incident_id}/urge", headers=headers)
    print(f"   状态码: {resp.status_code}")
    print(f"   催办消息: {resp.json()['message'][:50]}...\n")

    print("9. 查找相似事故（先创建第二个事故）")
    incident2_data = {
        "title": "Redis连接池耗尽事故",
        "description": "Redis连接池满了，导致缓存服务不可用",
        "status": "open",
        "severity": "sev3",
        "responsible_team": "平台组",
        "tags": ["数据库", "性能", "Redis"]
    }
    resp = requests.post(f"{BASE_URL}/incidents", json=incident2_data, headers=headers)
    incident2_id = resp.json()["id"]

    resp = requests.get(f"{BASE_URL}/incidents/{incident_id}/find-similar", headers=headers)
    print(f"   状态码: {resp.status_code}")
    similar = resp.json()
    print(f"   找到 {len(similar)} 个相似事故")
    for s in similar:
        print(f"     - {s['incident']['title']} (相似度: {s['similarity_score']})")
    print()

    print("10. 导出 Markdown 报告")
    resp = requests.get(f"{BASE_URL}/incidents/{incident_id}/export/markdown", headers=headers)
    print(f"   状态码: {resp.status_code}")
    print(f"   内容长度: {len(resp.content)} 字符")
    print(f"   预览: {resp.text[:100]}...\n")

    print("11. 导出 JSON 报告")
    resp = requests.get(f"{BASE_URL}/incidents/{incident_id}/export/json", headers=headers)
    print(f"   状态码: {resp.status_code}")
    print(f"   报告标题: {resp.json()['title']}\n")

    print("=== 所有测试通过！ ===")


if __name__ == "__main__":
    main()
