from fastapi import APIRouter, Depends, HTTPException, Query, status, Body
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta

from app.database import get_db
from app.auth import get_current_user, require_role, add_action_item_history
from app.config import settings
from app import models, schemas

router = APIRouter(prefix="/incidents/{incident_id}/action-items", tags=["改进措施"])


def _check_and_update_overdue(db: Session, action_item: models.ActionItem) -> None:
    if action_item.due_date and action_item.status not in [
        models.ActionItemStatus.COMPLETED,
        models.ActionItemStatus.CANCELLED,
        models.ActionItemStatus.OVERDUE
    ]:
        now = datetime.utcnow()
        if action_item.due_date < now:
            old_status = action_item.status.value if hasattr(action_item.status, 'value') else action_item.status
            action_item.status = models.ActionItemStatus.OVERDUE
            action_item.overdue_count = (action_item.overdue_count or 0) + 1


def _apply_sla_level(action_item: models.ActionItem) -> int:
    if not action_item.due_date:
        return 0
    now = datetime.utcnow()
    overdue_hours = (now - action_item.due_date).total_seconds() / 3600.0
    if overdue_hours < 0:
        return 0
    level = 0
    if overdue_hours >= settings.SLA_ESCALATION_LEVEL1_HOURS:
        level = 1
    if overdue_hours >= settings.SLA_ESCALATION_LEVEL2_HOURS:
        level = 2
    if overdue_hours >= settings.SLA_ESCALATION_LEVEL3_HOURS:
        level = 3
    return level


def _check_and_apply_sla_escalation(db: Session, action_item: models.ActionItem,
                                     actor_id: int) -> int:
    if not settings.SLA_AUTO_ESCALATE:
        return 0
    if action_item.status in [
        models.ActionItemStatus.COMPLETED,
        models.ActionItemStatus.CANCELLED,
    ]:
        return 0
    target_level = _apply_sla_level(action_item)
    current_level = action_item.escalation_level or 0
    escalated = 0
    if target_level > current_level:
        for _ in range(target_level - current_level):
            current_level += 1
            action_item.status = models.ActionItemStatus.ESCALATED
            action_item.escalation_level = current_level
            action_item.escalated_at = datetime.utcnow()
            action_item.escalated_by = actor_id
            add_action_item_history(
                db, action_item.id, "auto_escalate", actor_id,
                old_value=f"level_{current_level - 1}",
                new_value=f"level_{current_level} | SLA auto-escalation"
            )
            _create_sla_escalation_reminder(db, action_item, current_level)
            escalated += 1
    return escalated


SLA_LEVEL_MESSAGES = {
    1: "【SLA L1】改进措施已超期 24 小时，请立即处理！",
    2: "【SLA L2】改进措施已超期 72 小时，升级至二级，请负责人关注！",
    3: "【SLA L3】改进措施已超期 168 小时，严重超时，升级至最高级！",
}

SLA_LEVEL_URGENCY = {
    1: "standard",
    2: "accelerated",
    3: "accelerated",
}


def _create_sla_escalation_reminder(db: Session, action_item: models.ActionItem,
                                    level: int) -> Optional[models.Reminder]:
    if not action_item.assignee_id:
        return None
    message = SLA_LEVEL_MESSAGES.get(
        level,
        f"【SLA L{level}】改进措施超时升级，请尽快处理！"
    )
    reminder = models.Reminder(
        incident_id=action_item.incident_id,
        user_id=action_item.assignee_id,
        message=message,
        reminder_type="sla_escalation",
        scheduled_at=datetime.utcnow(),
        related_entity_id=action_item.id,
        related_entity_type="action_item",
        backoff_seconds=settings.REMINDER_BACKOFF_BASE,
    )
    db.add(reminder)
    db.flush()
    return reminder


@router.get("", response_model=List[schemas.ActionItemResponse])
async def list_action_items(
    incident_id: int,
    status: Optional[schemas.ActionItemStatus] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    query = db.query(models.ActionItem).filter(models.ActionItem.incident_id == incident_id)
    if status:
        query = query.filter(models.ActionItem.status == status)

    items = query.order_by(models.ActionItem.priority, models.ActionItem.created_at.desc()).all()
    for item in items:
        _check_and_update_overdue(db, item)
        _check_and_apply_sla_escalation(db, item, current_user.id)
    db.commit()

    return items


@router.post("", response_model=schemas.ActionItemResponse, status_code=status.HTTP_201_CREATED)
async def create_action_item(
    incident_id: int,
    action_item: schemas.ActionItemCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not incident:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found"
            )

        if action_item.assignee_id:
            assignee = db.query(models.User).filter(models.User.id == action_item.assignee_id).first()
            if not assignee:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Assignee not found"
                )

        db_action_item = models.ActionItem(
            incident_id=incident_id,
            title=action_item.title,
            description=action_item.description,
            status=action_item.status,
            priority=action_item.priority,
            due_date=action_item.due_date,
            assignee_id=action_item.assignee_id,
            original_due_date=action_item.due_date
        )
        db.add(db_action_item)
        db.flush()

        add_action_item_history(
            db, db_action_item.id, "create", current_user.id,
            new_value=action_item.title
        )

        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建改进措施失败: {str(e)}"
        )


@router.get("/{action_item_id}", response_model=schemas.ActionItemResponse)
async def get_action_item(
    incident_id: int,
    action_item_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    action_item = db.query(models.ActionItem).filter(
        models.ActionItem.id == action_item_id,
        models.ActionItem.incident_id == incident_id
    ).first()
    if not action_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Action item not found"
        )
    _check_and_update_overdue(db, action_item)
    db.commit()
    db.refresh(action_item)
    return action_item


@router.put("/{action_item_id}", response_model=schemas.ActionItemResponse)
async def update_action_item(
    incident_id: int,
    action_item_id: int,
    action_item_update: schemas.ActionItemUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        if action_item_update.assignee_id:
            assignee = db.query(models.User).filter(models.User.id == action_item_update.assignee_id).first()
            if not assignee:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Assignee not found"
                )

        old_status = db_action_item.status.value if hasattr(db_action_item.status, 'value') else db_action_item.status

        update_data = action_item_update.dict(exclude_unset=True)

        if 'status' in update_data:
            new_status = update_data['status']
            if new_status == models.ActionItemStatus.COMPLETED and old_status != models.ActionItemStatus.COMPLETED:
                update_data['completed_at'] = datetime.utcnow()
                add_action_item_history(
                    db, db_action_item.id, "status_change", current_user.id,
                    old_value=old_status, new_value="completed"
                )
            elif action_item_update.completed_evidence:
                update_data['completed_evidence'] = action_item_update.completed_evidence

        for key, value in update_data.items():
            setattr(db_action_item, key, value)

        _check_and_update_overdue(db, db_action_item)

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"更新改进措施失败: {str(e)}"
        )


@router.delete("/{action_item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_action_item(
    incident_id: int,
    action_item_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )
        db.delete(db_action_item)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除改进措施失败: {str(e)}"
        )
    return None


@router.post("/{action_item_id}/request-extension", response_model=schemas.ActionItemResponse)
async def request_extension(
    incident_id: int,
    action_item_id: int,
    request: schemas.ExtensionRequest = Body(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        if db_action_item.assignee_id != current_user.id and current_user.role != models.UserRole.ADMIN:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="只有负责人或管理员可以申请延期"
            )

        if db_action_item.status == models.ActionItemStatus.COMPLETED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="已完成的改进措施无需延期"
            )

        old_due = db_action_item.due_date.isoformat() if db_action_item.due_date else None
        db_action_item.extension_due_date = request.extension_due_date
        db_action_item.extension_reason = request.extension_reason
        db_action_item.status = models.ActionItemStatus.EXTENSION_REQUESTED

        add_action_item_history(
            db, db_action_item.id, "extension_request", current_user.id,
            old_value=old_due, new_value=f"{request.extension_due_date.isoformat()} | {request.extension_reason}"
        )

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"申请延期失败: {str(e)}"
        )


@router.post("/{action_item_id}/review-extension", response_model=schemas.ActionItemResponse)
async def review_extension(
    incident_id: int,
    action_item_id: int,
    review: schemas.ExtensionReview = Body(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        if db_action_item.status != models.ActionItemStatus.EXTENSION_REQUESTED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="当前状态不允许审批延期"
            )

        if review.approved:
            db_action_item.status = models.ActionItemStatus.EXTENSION_APPROVED
            db_action_item.original_due_date = db_action_item.due_date
            db_action_item.due_date = db_action_item.extension_due_date
            db_action_item.extension_approver_id = current_user.id
            db_action_item.extension_approved_at = datetime.utcnow()

            add_action_item_history(
                db, db_action_item.id, "extension_approved", current_user.id,
                old_value="pending", new_value=f"approved: {db_action_item.extension_due_date.isoformat()}"
            )
        else:
            db_action_item.status = models.ActionItemStatus.EXTENSION_REJECTED
            db_action_item.extension_approver_id = current_user.id
            db_action_item.extension_approved_at = datetime.utcnow()

            add_action_item_history(
                db, db_action_item.id, "extension_rejected", current_user.id,
                old_value="pending", new_value=f"rejected: {review.review_notes or ''}"
            )

        if review.review_notes:
            db_action_item.review_notes = (db_action_item.review_notes or "") + f"\n延期审批: {review.review_notes}"

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"审批延期失败: {str(e)}"
        )


@router.post("/{action_item_id}/complete", response_model=schemas.ActionItemResponse)
async def complete_action_item(
    incident_id: int,
    action_item_id: int,
    evidence: Optional[str] = Body(None, embed=True),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        old_status = db_action_item.status.value if hasattr(db_action_item.status, 'value') else db_action_item.status
        db_action_item.status = models.ActionItemStatus.COMPLETED
        db_action_item.completed_at = datetime.utcnow()
        if evidence:
            db_action_item.completed_evidence = evidence

        add_action_item_history(
            db, db_action_item.id, "complete", current_user.id,
            old_value=old_status, new_value=evidence or "completed"
        )

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"完成改进措施失败: {str(e)}"
        )


@router.post("/{action_item_id}/review-completion", response_model=schemas.ActionItemResponse)
async def review_completion(
    incident_id: int,
    action_item_id: int,
    review: schemas.ActionItemReview = Body(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        if db_action_item.status != models.ActionItemStatus.COMPLETED:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="只有已完成的改进措施可以验收"
            )

        db_action_item.reviewed_by = current_user.id
        db_action_item.reviewed_at = datetime.utcnow()
        if review.review_notes:
            db_action_item.review_notes = (db_action_item.review_notes or "") + f"\n验收意见: {review.review_notes}"

        if not review.approved:
            db_action_item.status = models.ActionItemStatus.IN_PROGRESS
            add_action_item_history(
                db, db_action_item.id, "completion_rejected", current_user.id,
                old_value="completed", new_value=f"rejected: {review.review_notes or ''}"
            )
        else:
            add_action_item_history(
                db, db_action_item.id, "completion_approved", current_user.id,
                old_value="pending", new_value="approved"
            )

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"验收改进措施失败: {str(e)}"
        )


@router.get("/{action_item_id}/history", response_model=List[schemas.ActionItemHistoryResponse])
async def get_action_item_history(
    incident_id: int,
    action_item_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    action_item = db.query(models.ActionItem).filter(
        models.ActionItem.id == action_item_id,
        models.ActionItem.incident_id == incident_id
    ).first()
    if not action_item:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Action item not found"
        )

    history = db.query(models.ActionItemHistory).filter(
        models.ActionItemHistory.action_item_id == action_item_id
    ).order_by(models.ActionItemHistory.created_at.desc()).all()
    return history


@router.post("/{action_item_id}/escalate", response_model=schemas.ActionItemResponse)
async def escalate_action_item(
    incident_id: int,
    action_item_id: int,
    escalation: schemas.EscalationRequest = Body(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_action_item = db.query(models.ActionItem).filter(
            models.ActionItem.id == action_item_id,
            models.ActionItem.incident_id == incident_id
        ).first()
        if not db_action_item:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Action item not found"
            )

        if db_action_item.status in [models.ActionItemStatus.COMPLETED, models.ActionItemStatus.CANCELLED]:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="已完成或已取消的改进措施无需升级"
            )

        db_action_item.status = models.ActionItemStatus.ESCALATED
        db_action_item.escalation_level = (db_action_item.escalation_level or 0) + 1
        db_action_item.escalated_at = datetime.utcnow()
        db_action_item.escalated_by = current_user.id

        if escalation.escalate_to_id:
            target = db.query(models.User).filter(models.User.id == escalation.escalate_to_id).first()
            if not target:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail="Escalation target user not found"
                )
            db_action_item.escalated_to_id = escalation.escalate_to_id

        add_action_item_history(
            db, db_action_item.id, "escalate", current_user.id,
            old_value=f"level_{(db_action_item.escalation_level or 0) - 1}",
            new_value=f"level_{db_action_item.escalation_level} | {escalation.reason}"
        )

        db.flush()
        db.commit()
        db.refresh(db_action_item)
        return db_action_item
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"升级改进措施失败: {str(e)}"
        )


@router.get("/overdue/summary")
async def get_overdue_summary(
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

    all_items = db.query(models.ActionItem).filter(
        models.ActionItem.incident_id == incident_id
    ).all()

    for item in all_items:
        _check_and_update_overdue(db, item)
        _check_and_apply_sla_escalation(db, item, current_user.id)
    db.commit()

    items = db.query(models.ActionItem).filter(
        models.ActionItem.incident_id == incident_id
    ).all()

    total = len(items)
    completed = sum(1 for i in items if i.status == models.ActionItemStatus.COMPLETED)
    overdue = sum(1 for i in items if i.status == models.ActionItemStatus.OVERDUE)
    in_progress = sum(1 for i in items if i.status == models.ActionItemStatus.IN_PROGRESS)
    escalated = sum(1 for i in items if i.status == models.ActionItemStatus.ESCALATED)
    extension_requested = sum(1 for i in items if i.status == models.ActionItemStatus.EXTENSION_REQUESTED)

    completion_rate = (completed / total * 100) if total > 0 else 0.0

    return {
        "incident_id": incident_id,
        "total": total,
        "completed": completed,
        "in_progress": in_progress,
        "overdue": overdue,
        "escalated": escalated,
        "extension_requested": extension_requested,
        "completion_rate": round(completion_rate, 2),
        "summary": {
            "status": "on_track" if completion_rate >= 80 and overdue == 0 else
                      "needs_attention" if overdue > 0 or escalated > 0 else
                      "in_progress"
        }
    }


@router.get("/sla/info")
async def get_sla_info(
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
    items = db.query(models.ActionItem).filter(
        models.ActionItem.incident_id == incident_id
    ).all()

    per_item = []
    for item in items:
        target = _apply_sla_level(item)
        overdue_hours = 0
        if item.due_date:
            overdue_hours = round(max(0, (datetime.utcnow() - item.due_date).total_seconds() / 3600.0), 2)
        per_item.append({
            "action_item_id": item.id,
            "title": item.title,
            "status": item.status.value if hasattr(item.status, "value") else item.status,
            "due_date": item.due_date.isoformat() if item.due_date else None,
            "overdue_hours": overdue_hours,
            "current_escalation_level": item.escalation_level or 0,
            "target_sla_level": target,
            "needs_escalation": target > (item.escalation_level or 0),
        })

    return {
        "incident_id": incident_id,
        "sla_auto_escalate_enabled": settings.SLA_AUTO_ESCALATE,
        "sla_levels_hours": {
            "level_1": settings.SLA_ESCALATION_LEVEL1_HOURS,
            "level_2": settings.SLA_ESCALATION_LEVEL2_HOURS,
            "level_3": settings.SLA_ESCALATION_LEVEL3_HOURS,
        },
        "action_items": per_item,
    }


@router.post("/sla/run-escalation")
async def run_sla_escalation(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not incident:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found"
            )
        items = db.query(models.ActionItem).filter(
            models.ActionItem.incident_id == incident_id
        ).all()

        escalated_total = 0
        escalated_items = []
        for item in items:
            _check_and_update_overdue(db, item)
            count = _check_and_apply_sla_escalation(db, item, current_user.id)
            if count > 0:
                escalated_total += count
                escalated_items.append({"id": item.id, "title": item.title, "levels_escalated": count})
        db.commit()
        return {
            "incident_id": incident_id,
            "auto_escalate_enabled": settings.SLA_AUTO_ESCALATE,
            "total_levels_escalated": escalated_total,
            "escalated_items": escalated_items,
        }
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"SLA升级失败: {str(e)}"
        )


@router.get("/sla/alert-channels")
async def get_sla_alert_channels(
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
    channels = []
    for level in [1, 2, 3]:
        hours = getattr(settings, f"SLA_ESCALATION_LEVEL{level}_HOURS", 0)
        channels.append({
            "level": level,
            "threshold_hours": hours,
            "message": SLA_LEVEL_MESSAGES.get(level, f"SLA L{level} 升级告警"),
            "reminder_type": "sla_escalation",
            "urgency": SLA_LEVEL_URGENCY.get(level, "standard"),
            "backoff_seconds": settings.REMINDER_BACKOFF_BASE,
            "max_attempts": settings.REMINDER_BACKOFF_MAX_ATTEMPTS,
        })

    items = db.query(models.ActionItem).filter(
        models.ActionItem.incident_id == incident_id
    ).all()
    sla_reminders = db.query(models.Reminder).filter(
        models.Reminder.incident_id == incident_id,
        models.Reminder.reminder_type == "sla_escalation"
    ).order_by(models.Reminder.created_at.desc()).all()

    return {
        "incident_id": incident_id,
        "channels": channels,
        "escalation_stats": {
            "total_action_items": len(items),
            "items_escalated": sum(1 for i in items if (i.escalation_level or 0) > 0),
            "total_sla_reminders_sent": len(sla_reminders),
            "latest_reminders": [
                {
                    "id": r.id,
                    "action_item_id": r.related_entity_id,
                    "level": None,
                    "message": r.message,
                    "sent_at": r.sent_at.isoformat() if r.sent_at else None,
                    "acknowledged": r.acknowledged,
                }
                for r in sla_reminders[:5]
            ]
        }
    }
