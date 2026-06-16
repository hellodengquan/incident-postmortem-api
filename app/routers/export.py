from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse, Response
from sqlalchemy.orm import Session
from datetime import datetime
import json

from app.database import get_db
from app.auth import get_current_user
from app import models, schemas

router = APIRouter(tags=["报告导出"])


def format_datetime(dt):
    if dt:
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    return "未设置"


def generate_markdown_report(incident: models.Incident) -> str:
    lines = []

    lines.append(f"# 事故复盘报告：{incident.title}")
    lines.append("")

    lines.append("## 基本信息")
    lines.append("")
    lines.append(f"- **事故 ID**: {incident.id}")
    lines.append(f"- **状态**: {incident.status.value if hasattr(incident.status, 'value') else incident.status}")
    lines.append(f"- **严重级别**: {incident.severity.value if hasattr(incident.severity, 'value') else incident.severity}")
    lines.append(f"- **责任团队**: {incident.responsible_team}")
    lines.append(f"- **创建时间**: {format_datetime(incident.created_at)}")
    if incident.creator:
        lines.append(f"- **创建人**: {incident.creator.full_name or incident.creator.username}")
    lines.append("")

    lines.append("## 事故描述")
    lines.append("")
    lines.append(incident.description or "暂无描述")
    lines.append("")

    lines.append("## 影响范围")
    lines.append("")
    lines.append(incident.impact_scope or "暂无描述")
    lines.append("")

    lines.append("## 关键时间节点")
    lines.append("")
    lines.append(f"- **告警触发时间**: {format_datetime(incident.alert_triggered_at)}")
    lines.append(f"- **确认响应时间**: {format_datetime(incident.acknowledged_at)}")
    lines.append(f"- **故障开始时间**: {format_datetime(incident.started_at)}")
    lines.append(f"- **故障恢复时间**: {format_datetime(incident.resolved_at)}")
    lines.append(f"- **事故关闭时间**: {format_datetime(incident.closed_at)}")
    lines.append("")

    if incident.started_at and incident.resolved_at:
        duration = incident.resolved_at - incident.started_at
        hours = duration.total_seconds() / 3600
        lines.append(f"**故障持续时间**: {hours:.2f} 小时")
        lines.append("")

    lines.append("## 详细时间线")
    lines.append("")
    if incident.timelines:
        for timeline in sorted(incident.timelines, key=lambda t: t.occurred_at):
            lines.append(f"### {format_datetime(timeline.occurred_at)} - {timeline.event_type}")
            lines.append("")
            lines.append(timeline.description)
            lines.append("")
    else:
        lines.append("暂无时间线记录")
        lines.append("")

    lines.append("## 根因分析")
    lines.append("")
    lines.append(incident.root_cause or "暂无根因分析")
    lines.append("")

    lines.append("## 经验教训")
    lines.append("")
    lines.append(incident.lessons_learned or "暂无经验教训")
    lines.append("")

    lines.append("## 改进措施")
    lines.append("")
    if incident.action_items:
        for i, action in enumerate(incident.action_items, 1):
            status_str = action.status.value if hasattr(action.status, 'value') else action.status
            assignee_str = ""
            if action.assignee:
                assignee_str = f" ({action.assignee.full_name or action.assignee.username})"
            lines.append(f"{i}. **{action.title}** - 状态: {status_str}{assignee_str}")
            if action.description:
                lines.append(f"   - 描述: {action.description}")
            if action.due_date:
                lines.append(f"   - 截止日期: {format_datetime(action.due_date)}")
            lines.append(f"   - 优先级: {action.priority}")
            lines.append("")
    else:
        lines.append("暂无改进措施")
        lines.append("")

    if incident.tags:
        lines.append("## 标签")
        lines.append("")
        tag_strs = [f"`{tag.tag}`" for tag in incident.tags]
        lines.append(" ".join(tag_strs))
        lines.append("")

    if incident.related_incidents:
        lines.append("## 关联事故")
        lines.append("")
        for rel in incident.related_incidents:
            rel_incident = rel.related_incident
            if rel_incident:
                lines.append(f"- [{rel_incident.title}]({rel_incident.id}) - {rel.relation_type}")
        lines.append("")

    lines.append("---")
    lines.append(f"*报告生成时间: {format_datetime(datetime.utcnow())}*")

    return "\n".join(lines)


def generate_json_report(incident: models.Incident) -> dict:
    return {
        "id": incident.id,
        "title": incident.title,
        "description": incident.description,
        "status": incident.status.value if hasattr(incident.status, 'value') else incident.status,
        "severity": incident.severity.value if hasattr(incident.severity, 'value') else incident.severity,
        "responsible_team": incident.responsible_team,
        "impact_scope": incident.impact_scope,
        "root_cause": incident.root_cause,
        "summary": incident.summary,
        "lessons_learned": incident.lessons_learned,
        "timeline": {
            "alert_triggered_at": incident.alert_triggered_at.isoformat() if incident.alert_triggered_at else None,
            "acknowledged_at": incident.acknowledged_at.isoformat() if incident.acknowledged_at else None,
            "started_at": incident.started_at.isoformat() if incident.started_at else None,
            "resolved_at": incident.resolved_at.isoformat() if incident.resolved_at else None,
            "closed_at": incident.closed_at.isoformat() if incident.closed_at else None,
        },
        "creator": {
            "id": incident.creator.id if incident.creator else None,
            "username": incident.creator.username if incident.creator else None,
            "full_name": incident.creator.full_name if incident.creator else None,
        } if incident.creator else None,
        "timelines": [
            {
                "id": t.id,
                "event_type": t.event_type,
                "description": t.description,
                "occurred_at": t.occurred_at.isoformat() if t.occurred_at else None,
            }
            for t in sorted(incident.timelines, key=lambda x: x.occurred_at)
        ],
        "action_items": [
            {
                "id": a.id,
                "title": a.title,
                "description": a.description,
                "status": a.status.value if hasattr(a.status, 'value') else a.status,
                "priority": a.priority,
                "due_date": a.due_date.isoformat() if a.due_date else None,
                "assignee": {
                    "id": a.assignee.id if a.assignee else None,
                    "username": a.assignee.username if a.assignee else None,
                } if a.assignee else None,
            }
            for a in incident.action_items
        ],
        "tags": [tag.tag for tag in incident.tags],
        "related_incidents": [
            {
                "id": rel.related_incident.id if rel.related_incident else None,
                "title": rel.related_incident.title if rel.related_incident else None,
                "relation_type": rel.relation_type,
            }
            for rel in incident.related_incidents
        ],
        "created_at": incident.created_at.isoformat() if incident.created_at else None,
        "updated_at": incident.updated_at.isoformat() if incident.updated_at else None,
    }


@router.get("/incidents/{incident_id}/export/markdown")
async def export_incident_markdown(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    markdown_content = generate_markdown_report(incident)
    filename = f"incident_{incident_id}_postmortem.md"

    return Response(
        content=markdown_content,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename={filename}"
        }
    )


@router.get("/incidents/{incident_id}/export/json")
async def export_incident_json(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    report_data = generate_json_report(incident)
    filename = f"incident_{incident_id}_postmortem.json"

    return JSONResponse(
        content=report_data,
        headers={
            "Content-Disposition": f"attachment; filename={filename}"
        }
    )


@router.get("/incidents/export/batch")
async def export_incidents_batch(
    status: schemas.IncidentStatus = None,
    severity: schemas.IncidentSeverity = None,
    export_format: str = "json",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    query = db.query(models.Incident)
    if status:
        query = query.filter(models.Incident.status == status)
    if severity:
        query = query.filter(models.Incident.severity == severity)

    incidents = query.order_by(models.Incident.created_at.desc()).all()

    if export_format == "markdown":
        contents = []
        for incident in incidents:
            contents.append(generate_markdown_report(incident))
            contents.append("\n\n---\n\n")

        content = "".join(contents)
        filename = "incidents_postmortem_batch.md"
        return Response(
            content=content,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename={filename}"
            }
        )
    else:
        reports = [generate_json_report(incident) for incident in incidents]
        filename = "incidents_postmortem_batch.json"
        return JSONResponse(
            content={"count": len(reports), "incidents": reports},
            headers={
                "Content-Disposition": f"attachment; filename={filename}"
            }
        )


@router.get("/incidents/{incident_id}/report/preview")
async def preview_report(
    incident_id: int,
    format: str = "markdown",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    if format == "markdown":
        return {
            "format": "markdown",
            "content": generate_markdown_report(incident)
        }
    else:
        return generate_json_report(incident)
