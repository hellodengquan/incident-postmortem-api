from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import JSONResponse, Response, StreamingResponse, FileResponse
from sqlalchemy.orm import Session
from datetime import datetime
from typing import Optional, Generator, Tuple
import json
import re

from app.database import get_db
from app.auth import get_current_user, require_role, log_audit
from app.utils.timezone import format_datetime_local
from app.utils.export_cleanup import (
    create_temp_file,
    cleanup_old_temp_files,
    list_temp_files,
    get_temp_file,
)
from app.config import settings
from app import models, schemas

router = APIRouter(tags=["报告导出"])


def parse_range_header(range_header: Optional[str], total_size: int) -> Optional[Tuple[int, int]]:
    if not range_header:
        return None
    match = re.match(r"bytes=(\d*)-(\d*)", range_header)
    if not match:
        return None
    start_str, end_str = match.groups()
    if not start_str and not end_str:
        return None

    if start_str == "":
        suffix_len = int(end_str)
        start = max(0, total_size - suffix_len)
        end = total_size - 1
    elif end_str == "":
        start = int(start_str)
        end = total_size - 1
    else:
        start = int(start_str)
        end = int(end_str)

    if start > end or start >= total_size:
        raise HTTPException(
            status_code=status.HTTP_416_RANGE_NOT_SATISFIABLE,
            detail=f"Invalid Range: valid range is 0-{total_size - 1}"
        )
    end = min(end, total_size - 1)
    return (start, end)


def apply_range(content: bytes, range_info: Optional[Tuple[int, int]]) -> Tuple[bytes, int, str]:
    total_size = len(content)
    if not range_info:
        return content, total_size, f"bytes */{total_size}"
    start, end = range_info
    chunk = content[start: end + 1]
    content_range = f"bytes {start}-{end}/{total_size}"
    return chunk, len(chunk), content_range


def generate_markdown_report(incident: models.Incident, use_local_tz: bool = True) -> str:
    tz = incident.timezone if use_local_tz else None
    lines = []

    lines.append(f"# 事故复盘报告：{incident.title}")
    lines.append("")
    if tz:
        lines.append(f"> 时区: {tz}")
        lines.append("")

    lines.append("## 基本信息")
    lines.append("")
    lines.append(f"- **事故 ID**: {incident.id}")
    lines.append(f"- **状态**: {incident.status.value if hasattr(incident.status, 'value') else incident.status}")
    lines.append(f"- **严重级别**: {incident.severity.value if hasattr(incident.severity, 'value') else incident.severity}")
    lines.append(f"- **责任团队**: {incident.responsible_team}")
    lines.append(f"- **创建时间**: {format_datetime_local(incident.created_at, tz)}")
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
    lines.append(f"- **告警触发时间**: {format_datetime_local(incident.alert_triggered_at, tz)}")
    lines.append(f"- **确认响应时间**: {format_datetime_local(incident.acknowledged_at, tz)}")
    lines.append(f"- **故障开始时间**: {format_datetime_local(incident.started_at, tz)}")
    lines.append(f"- **故障恢复时间**: {format_datetime_local(incident.resolved_at, tz)}")
    lines.append(f"- **事故关闭时间**: {format_datetime_local(incident.closed_at, tz)}")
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
            lines.append(f"### {format_datetime_local(timeline.occurred_at, tz)} - {timeline.event_type}")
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
                lines.append(f"   - 截止日期: {format_datetime_local(action.due_date, tz)}")
            lines.append(f"   - 优先级: {action.priority}")
            if action.completed_evidence:
                lines.append(f"   - 完成证据: {action.completed_evidence}")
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
    lines.append(f"*报告生成时间: {format_datetime_local(datetime.utcnow(), tz)}*")

    return "\n".join(lines)


def generate_json_report(incident: models.Incident, use_local_tz: bool = True) -> dict:
    tz = incident.timezone if use_local_tz else None

    def fmt(dt):
        return format_datetime_local(dt, tz) if dt else None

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
        "timezone": tz,
        "timeline": {
            "alert_triggered_at": fmt(incident.alert_triggered_at),
            "acknowledged_at": fmt(incident.acknowledged_at),
            "started_at": fmt(incident.started_at),
            "resolved_at": fmt(incident.resolved_at),
            "closed_at": fmt(incident.closed_at),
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
                "occurred_at": fmt(t.occurred_at),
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
                "due_date": fmt(a.due_date),
                "original_due_date": fmt(a.original_due_date),
                "completed_at": fmt(a.completed_at),
                "completed_evidence": a.completed_evidence,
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
        "created_at": fmt(incident.created_at),
        "updated_at": fmt(incident.updated_at),
    }


def stream_markdown_chunks(
    incidents: list,
    use_local_tz: bool = True,
    chunk_size: int = 8192
) -> Generator[str, None, None]:
    buffer = ""
    for i, incident in enumerate(incidents):
        report = generate_markdown_report(incident, use_local_tz)
        if i > 0:
            buffer += "\n\n---\n\n"
        buffer += report

        while len(buffer) >= chunk_size:
            yield buffer[:chunk_size]
            buffer = buffer[chunk_size:]

    if buffer:
        yield buffer


def stream_json_chunks(
    incidents: list,
    use_local_tz: bool = True,
    chunk_size: int = 8192
) -> Generator[str, None, None]:
    yield '{"count": ' + str(len(incidents)) + ', "incidents": ['

    for i, incident in enumerate(incidents):
        report = generate_json_report(incident, use_local_tz)
        json_str = json.dumps(report, ensure_ascii=False)
        if i > 0:
            json_str = "," + json_str

        buffer = json_str
        while len(buffer) >= chunk_size:
            yield buffer[:chunk_size]
            buffer = buffer[chunk_size:]
        if buffer:
            yield buffer

    yield "]}"


@router.get("/incidents/{incident_id}/export/markdown")
async def export_incident_markdown(
    incident_id: int,
    request: Request,
    stream: bool = Query(False, description="是否使用流式导出，适合大文件"),
    use_local_tz: bool = Query(True, description="是否使用事故本地时区显示时间"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    filename = f"incident_{incident_id}_postmortem.md"

    if stream:
        content = generate_markdown_report(incident, use_local_tz).encode("utf-8")
        range_header = request.headers.get("range")
        total = len(content)
        range_info = parse_range_header(range_header, total) if range_header else None
        chunk, send_len, content_range = apply_range(content, range_info)

        def gen(data: bytes):
            yield data

        resp_status = status.HTTP_206_PARTIAL_CONTENT if range_info else status.HTTP_200_OK
        return StreamingResponse(
            gen(chunk),
            status_code=resp_status,
            media_type="text/markdown; charset=utf-8",
            headers={
                "Content-Disposition": f"attachment; filename={filename}",
                "Accept-Ranges": "bytes",
                "Content-Length": str(send_len),
                "Content-Range": content_range,
            }
        )

    markdown_content = generate_markdown_report(incident, use_local_tz).encode("utf-8")
    range_header = request.headers.get("range")
    range_info = parse_range_header(range_header, len(markdown_content)) if range_header else None
    chunk, send_len, content_range = apply_range(markdown_content, range_info)
    resp_status = status.HTTP_206_PARTIAL_CONTENT if range_info else status.HTTP_200_OK

    return Response(
        content=chunk,
        status_code=resp_status,
        media_type="text/markdown; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(send_len),
            "Content-Range": content_range,
        }
    )


@router.get("/incidents/{incident_id}/export/json")
async def export_incident_json(
    incident_id: int,
    request: Request,
    use_local_tz: bool = Query(True, description="是否使用事故本地时区显示时间"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    report_data = generate_json_report(incident, use_local_tz)
    filename = f"incident_{incident_id}_postmortem.json"
    payload = json.dumps(report_data, ensure_ascii=False).encode("utf-8")

    range_header = request.headers.get("range")
    range_info = parse_range_header(range_header, len(payload)) if range_header else None
    chunk, send_len, content_range = apply_range(payload, range_info)
    resp_status = status.HTTP_206_PARTIAL_CONTENT if range_info else status.HTTP_200_OK

    return Response(
        content=chunk,
        status_code=resp_status,
        media_type="application/json; charset=utf-8",
        headers={
            "Content-Disposition": f"attachment; filename={filename}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(send_len),
            "Content-Range": content_range,
        }
    )


@router.get("/incidents/export/batch")
async def export_incidents_batch(
    status: schemas.IncidentStatus = None,
    severity: schemas.IncidentSeverity = None,
    export_format: str = Query("json", pattern="^(json|markdown)$"),
    stream: bool = Query(False, description="是否使用流式导出"),
    use_local_tz: bool = Query(True, description="是否使用本地时区"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    query = db.query(models.Incident)
    if status:
        query = query.filter(models.Incident.status == status)
    if severity:
        query = query.filter(models.Incident.severity == severity)

    if stream:
        incidents = query.yield_per(100)
    else:
        incidents = query.order_by(models.Incident.created_at.desc()).all()

    if export_format == "markdown":
        filename = "incidents_postmortem_batch.md"
        if stream:
            return StreamingResponse(
                stream_markdown_chunks(incidents, use_local_tz),
                media_type="text/markdown; charset=utf-8",
                headers={
                    "Content-Disposition": f"attachment; filename={filename}"
                }
            )
        else:
            contents = []
            for incident in incidents:
                contents.append(generate_markdown_report(incident, use_local_tz))
                contents.append("\n\n---\n\n")
            content = "".join(contents)
            return Response(
                content=content,
                media_type="text/markdown; charset=utf-8",
                headers={
                    "Content-Disposition": f"attachment; filename={filename}"
                }
            )
    else:
        filename = "incidents_postmortem_batch.json"
        if stream:
            return StreamingResponse(
                stream_json_chunks(incidents, use_local_tz),
                media_type="application/json; charset=utf-8",
                headers={
                    "Content-Disposition": f"attachment; filename={filename}"
                }
            )
        else:
            reports = [generate_json_report(incident, use_local_tz) for incident in incidents]
            return JSONResponse(
                content={"count": len(reports), "incidents": reports},
                headers={
                    "Content-Disposition": f"attachment; filename={filename}"
                }
            )


@router.get("/incidents/{incident_id}/report/preview")
async def preview_report(
    incident_id: int,
    format: str = Query("markdown", pattern="^(markdown|json)$"),
    use_local_tz: bool = Query(True, description="是否使用本地时区"),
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
            "timezone": incident.timezone if use_local_tz else "UTC",
            "content": generate_markdown_report(incident, use_local_tz)
        }
    else:
        return generate_json_report(incident, use_local_tz)


@router.get("/export/temp-files")
async def list_export_temp_files(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    files = list_temp_files()
    return {
        "temp_dir": settings.EXPORT_TEMP_DIR,
        "max_age_hours": settings.EXPORT_TEMP_MAX_AGE_HOURS,
        "large_file_threshold_bytes": settings.EXPORT_LARGE_FILE_THRESHOLD_BYTES,
        "total_files": len(files),
        "total_size_bytes": sum(f["size_bytes"] for f in files),
        "files": files,
    }


@router.post("/export/cleanup")
async def cleanup_export_temp_files(
    max_age_hours: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    deleted = cleanup_old_temp_files(max_age_hours)
    log_audit(
        db=db,
        actor_id=current_user.id,
        action="export_cleanup",
        detail=f"Cleaned up {deleted} temp export files, max_age_hours={max_age_hours or settings.EXPORT_TEMP_MAX_AGE_HOURS}",
        success=True,
    )
    db.commit()
    return {
        "message": "清理完成",
        "deleted_files": deleted,
        "max_age_hours": max_age_hours or settings.EXPORT_TEMP_MAX_AGE_HOURS,
    }


@router.get("/export/temp/{filename}")
async def get_temp_export_file(
    request: Request,
    filename: str,
    current_user: models.User = Depends(get_current_user)
):
    file_path = get_temp_file(filename)
    if not file_path:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="File not found"
        )
    total_size = file_path.stat().st_size
    range_header = request.headers.get("range")
    range_info = parse_range_header(range_header, total_size)
    content = file_path.read_bytes()
    chunk, chunk_size, content_range = apply_range(content, range_info)

    media_type = "application/octet-stream"
    if filename.endswith(".md"):
        media_type = "text/markdown; charset=utf-8"
    elif filename.endswith(".json"):
        media_type = "application/json"

    if range_info:
        return Response(
            content=chunk,
            status_code=status.HTTP_206_PARTIAL_CONTENT,
            media_type=media_type,
            headers={
                "Content-Range": content_range,
                "Accept-Ranges": "bytes",
                "Content-Length": str(chunk_size),
                "Content-Disposition": f"attachment; filename={filename}",
            }
        )
    return FileResponse(
        path=str(file_path),
        media_type=media_type,
        filename=filename,
    )
