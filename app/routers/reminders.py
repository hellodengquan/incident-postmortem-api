from fastapi import APIRouter, Depends, HTTPException, Query, Body, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta

from app.database import get_db
from app.auth import get_current_user, require_role
from app.config import settings
from app import models, schemas

router = APIRouter(tags=["催办提醒"])


def _calculate_backoff(
    retry_count: int,
    base_seconds: int = None,
    adaptive_factor: float = 1.0,
) -> int:
    base = base_seconds or settings.REMINDER_BACKOFF_BASE
    max_attempts = settings.REMINDER_BACKOFF_MAX_ATTEMPTS
    if retry_count >= max_attempts:
        exponential = base * (2 ** (max_attempts - 1))
    else:
        exponential = base * (2 ** retry_count)
    if settings.REMINDER_ADAPTIVE_ENABLED:
        scaled = int(exponential * adaptive_factor)
        scaled = max(settings.REMINDER_ADAPTIVE_MIN_BACKOFF, scaled)
        scaled = min(settings.REMINDER_ADAPTIVE_MAX_BACKOFF, scaled)
        return scaled
    return exponential


def _compute_ema_response_rate(db: Session, user_id: int) -> float:
    alpha = settings.REMINDER_EMA_ALPHA
    window_start = datetime.utcnow() - timedelta(days=settings.REMINDER_ADAPTIVE_WINDOW_DAYS)
    reminders = db.query(models.Reminder).filter(
        models.Reminder.user_id == user_id,
        models.Reminder.created_at >= window_start,
        models.Reminder.is_sent == True
    ).order_by(models.Reminder.created_at.asc()).all()
    if not reminders:
        return 0.5
    ema = 0.5
    first = True
    for r in reminders:
        val = 1.0 if r.acknowledged else 0.0
        if first:
            ema = val
            first = False
        else:
            ema = alpha * val + (1 - alpha) * ema
    return max(0.0, min(1.0, ema))


def _compute_user_adaptive_factor(db: Session, user_id: int) -> float:
    if not settings.REMINDER_ADAPTIVE_ENABLED:
        return 1.0
    response_rate = _compute_ema_response_rate(db, user_id)
    if response_rate >= settings.REMINDER_ADAPTIVE_HIGH_RATE:
        return 0.5
    elif response_rate <= settings.REMINDER_ADAPTIVE_LOW_RATE:
        return 2.0
    return 1.0


def _can_send_reminder(
    db: Session,
    incident_id: int,
    user_id: int,
    reminder_type: str,
    related_entity_id: int = None,
    related_entity_type: str = None,
) -> bool:
    recent = db.query(models.Reminder).filter(
        models.Reminder.incident_id == incident_id,
        models.Reminder.user_id == user_id,
        models.Reminder.reminder_type == reminder_type,
        models.Reminder.scheduled_at > datetime.utcnow() - timedelta(hours=24)
    )
    if related_entity_id is not None:
        recent = recent.filter(models.Reminder.related_entity_id == related_entity_id)
    if related_entity_type:
        recent = recent.filter(models.Reminder.related_entity_type == related_entity_type)

    last_reminder = recent.order_by(models.Reminder.scheduled_at.desc()).first()
    if not last_reminder:
        return True

    if last_reminder.is_sent and last_reminder.acknowledged:
        return True

    if last_reminder.is_sent:
        adaptive_factor = last_reminder.adaptive_factor or 1
        backoff = _calculate_backoff(last_reminder.retry_count, adaptive_factor=adaptive_factor)
        if last_reminder.sent_at is None:
            return True
        return (datetime.utcnow() - last_reminder.sent_at).total_seconds() >= backoff
    return False


@router.get("/incidents/{incident_id}/reminders", response_model=List[schemas.ReminderResponse])
async def list_reminders(
    incident_id: int,
    is_sent: Optional[bool] = None,
    acknowledged: Optional[bool] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    query = db.query(models.Reminder).filter(models.Reminder.incident_id == incident_id)
    if is_sent is not None:
        query = query.filter(models.Reminder.is_sent == is_sent)
    if acknowledged is not None:
        query = query.filter(models.Reminder.acknowledged == acknowledged)

    return query.order_by(models.Reminder.scheduled_at.desc()).all()


@router.post("/incidents/{incident_id}/reminders", response_model=schemas.ReminderResponse, status_code=status.HTTP_201_CREATED)
async def create_reminder(
    incident_id: int,
    reminder: schemas.ReminderCreate,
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

        user = db.query(models.User).filter(models.User.id == reminder.user_id).first()
        if not user:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="User not found"
            )

        adaptive_factor = _compute_user_adaptive_factor(db, reminder.user_id)

        db_reminder = models.Reminder(
            incident_id=incident_id,
            user_id=reminder.user_id,
            message=reminder.message,
            reminder_type=reminder.reminder_type,
            scheduled_at=reminder.scheduled_at,
            related_entity_id=reminder.related_entity_id,
            related_entity_type=reminder.related_entity_type,
            backoff_seconds=settings.REMINDER_BACKOFF_BASE,
            adaptive_factor=adaptive_factor
        )
        db.add(db_reminder)
        db.commit()
        db.refresh(db_reminder)
        return db_reminder
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建提醒失败: {str(e)}"
        )


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    try:
        reminder = db.query(models.Reminder).filter(models.Reminder.id == reminder_id).first()
        if not reminder:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Reminder not found"
            )
        db.delete(reminder)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除提醒失败: {str(e)}"
        )
    return None


@router.get("/reminders/pending", response_model=List[schemas.ReminderResponse])
async def get_pending_reminders(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    now = datetime.utcnow()
    reminders = db.query(models.Reminder).filter(
        models.Reminder.user_id == current_user.id,
        models.Reminder.is_sent == False,
        models.Reminder.scheduled_at <= now
    ).order_by(models.Reminder.scheduled_at.asc()).all()
    return reminders


@router.post("/reminders/{reminder_id}/send", response_model=schemas.ReminderResponse)
async def send_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        reminder = db.query(models.Reminder).filter(models.Reminder.id == reminder_id).first()
        if not reminder:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Reminder not found"
            )

        if reminder.is_sent:
            if reminder.retry_count >= settings.REMINDER_BACKOFF_MAX_ATTEMPTS:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"已达到最大重试次数 ({settings.REMINDER_BACKOFF_MAX_ATTEMPTS})"
                )

            reminder.retry_count += 1
            adaptive_factor = _compute_user_adaptive_factor(db, reminder.user_id)
            reminder.adaptive_factor = adaptive_factor
            reminder.backoff_seconds = _calculate_backoff(
                reminder.retry_count, adaptive_factor=adaptive_factor
            )
            reminder.scheduled_at = datetime.utcnow() + timedelta(seconds=reminder.backoff_seconds)
            reminder.is_sent = False
            reminder.sent_at = None
            db.flush()
            db.commit()
            db.refresh(reminder)
            return reminder

        reminder.is_sent = True
        reminder.sent_at = datetime.utcnow()
        db.flush()
        db.commit()
        db.refresh(reminder)
        return reminder
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"发送提醒失败: {str(e)}"
        )


@router.post("/reminders/{reminder_id}/acknowledge", response_model=schemas.ReminderResponse)
async def acknowledge_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    try:
        reminder = db.query(models.Reminder).filter(models.Reminder.id == reminder_id).first()
        if not reminder:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Reminder not found"
            )
        if reminder.user_id != current_user.id and current_user.role.value != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="只能确认自己的提醒"
            )
        if not reminder.is_sent:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="提醒尚未发送，无需确认"
            )
        if reminder.acknowledged:
            return reminder

        reminder.acknowledged = True
        reminder.acknowledged_at = datetime.utcnow()
        reminder.acknowledged_by = current_user.id
        if reminder.sent_at:
            response_delta = (reminder.acknowledged_at - reminder.sent_at).total_seconds()
            reminder.response_time_seconds = int(response_delta)

        db.flush()
        db.commit()
        db.refresh(reminder)
        return reminder
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"确认提醒失败: {str(e)}"
        )


@router.get("/reminders/{user_id}/adaptive-stats")
async def get_user_adaptive_stats(
    user_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.id != user_id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只能查看自己或管理员可查看全部"
        )
    window_start = datetime.utcnow() - timedelta(days=settings.REMINDER_ADAPTIVE_WINDOW_DAYS)
    reminders = db.query(models.Reminder).filter(
        models.Reminder.user_id == user_id,
        models.Reminder.created_at >= window_start,
        models.Reminder.is_sent == True
    ).all()
    total = len(reminders)
    acknowledged = sum(1 for r in reminders if r.acknowledged)
    response_rate = (acknowledged / total) if total > 0 else 0
    avg_response = None
    if acknowledged > 0:
        total_resp = sum(r.response_time_seconds for r in reminders if r.response_time_seconds)
        ack_with_resp = sum(1 for r in reminders if r.response_time_seconds)
        if ack_with_resp > 0:
            avg_response = total_resp / ack_with_resp

    ema_response_rate = _compute_ema_response_rate(db, user_id)
    current_factor = _compute_user_adaptive_factor(db, user_id)
    sample_backoff = _calculate_backoff(0, adaptive_factor=current_factor)

    return {
        "user_id": user_id,
        "adaptive_enabled": settings.REMINDER_ADAPTIVE_ENABLED,
        "window_days": settings.REMINDER_ADAPTIVE_WINDOW_DAYS,
        "ema_alpha": settings.REMINDER_EMA_ALPHA,
        "total_reminders_sent": total,
        "acknowledged": acknowledged,
        "raw_response_rate": round(response_rate, 4),
        "ema_response_rate": round(ema_response_rate, 4),
        "average_response_time_seconds": round(avg_response, 1) if avg_response else None,
        "current_adaptive_factor": current_factor,
        "sample_backoff_seconds": sample_backoff,
        "thresholds": {
            "high_response_rate": settings.REMINDER_ADAPTIVE_HIGH_RATE,
            "low_response_rate": settings.REMINDER_ADAPTIVE_LOW_RATE
        }
    }


@router.post("/incidents/{incident_id}/reminders/auto-generate", response_model=List[schemas.ReminderResponse])
async def auto_generate_reminders(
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

        if not incident.creator_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incident has no creator"
            )

        reminders = []
        now = datetime.utcnow()

        if incident.status in [models.IncidentStatus.OPEN, models.IncidentStatus.IN_PROGRESS]:
            if _can_send_reminder(db, incident_id, incident.creator_id, "progress"):
                adaptive_factor = _compute_user_adaptive_factor(db, incident.creator_id)
                reminder_24h = models.Reminder(
                    incident_id=incident_id,
                    user_id=incident.creator_id,
                    message=f"事故「{incident.title}」已超过24小时未关闭，请及时跟进处理。",
                    reminder_type="progress",
                    scheduled_at=now + timedelta(hours=24),
                    backoff_seconds=settings.REMINDER_BACKOFF_BASE,
                    adaptive_factor=adaptive_factor
                )
                reminders.append(reminder_24h)
                db.add(reminder_24h)
                db.flush()

        pending_actions = db.query(models.ActionItem).filter(
            models.ActionItem.incident_id == incident_id,
            models.ActionItem.status.in_([
                models.ActionItemStatus.PENDING,
                models.ActionItemStatus.IN_PROGRESS,
                models.ActionItemStatus.OVERDUE
            ])
        ).all()

        for action in pending_actions:
            if action.due_date and action.assignee_id:
                if _can_send_reminder(
                    db, incident_id, action.assignee_id,
                    "action_item_due",
                    related_entity_id=action.id,
                    related_entity_type="action_item"
                ):
                    due_time = action.due_date
                    reminder_time = due_time - timedelta(days=1)
                    if reminder_time < now:
                        reminder_time = now + timedelta(hours=1)

                    adaptive_factor = _compute_user_adaptive_factor(db, action.assignee_id)
                    due_reminder = models.Reminder(
                        incident_id=incident_id,
                        user_id=action.assignee_id,
                        message=f"改进措施「{action.title}」即将到期（{due_time.strftime('%Y-%m-%d')}），请及时处理。",
                        reminder_type="action_item_due",
                        scheduled_at=reminder_time,
                        related_entity_id=action.id,
                        related_entity_type="action_item",
                        backoff_seconds=settings.REMINDER_BACKOFF_BASE,
                        adaptive_factor=adaptive_factor
                    )
                    reminders.append(due_reminder)
                    db.add(due_reminder)
                    db.flush()

        db.commit()
        for r in reminders:
            db.refresh(r)

        return reminders
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"自动生成提醒失败: {str(e)}"
        )


@router.post("/incidents/{incident_id}/urge", response_model=schemas.ReminderResponse)
async def urge_incident(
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

        if not incident.creator_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Incident has no creator to urge"
            )

        if not _can_send_reminder(db, incident_id, incident.creator_id, "urge"):
            last_sent = db.query(models.Reminder).filter(
                models.Reminder.incident_id == incident_id,
                models.Reminder.user_id == incident.creator_id,
                models.Reminder.reminder_type == "urge",
                models.Reminder.is_sent == True
            ).order_by(models.Reminder.sent_at.desc()).first()

            if last_sent:
                adaptive_factor = last_sent.adaptive_factor or 1
                backoff = _calculate_backoff(last_sent.retry_count, adaptive_factor=adaptive_factor)
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"催办提醒过于频繁，请在 {backoff} 秒后再试（自适应系数 {adaptive_factor}）"
                )

        last_urge = db.query(models.Reminder).filter(
            models.Reminder.incident_id == incident_id,
            models.Reminder.user_id == incident.creator_id,
            models.Reminder.reminder_type == "urge",
            models.Reminder.is_sent == True
        ).order_by(models.Reminder.sent_at.desc()).first()

        retry_count = last_urge.retry_count + 1 if last_urge else 0
        adaptive_factor = _compute_user_adaptive_factor(db, incident.creator_id)

        db_reminder = models.Reminder(
            incident_id=incident_id,
            user_id=incident.creator_id,
            message=f"您负责的事故「{incident.title}」被催办，请尽快更新事故进展。",
            reminder_type="urge",
            scheduled_at=datetime.utcnow(),
            is_sent=True,
            sent_at=datetime.utcnow(),
            retry_count=retry_count,
            backoff_seconds=_calculate_backoff(retry_count, adaptive_factor=adaptive_factor),
            adaptive_factor=adaptive_factor
        )
        db.add(db_reminder)
        db.commit()
        db.refresh(db_reminder)
        return db_reminder
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"催办失败: {str(e)}"
        )


@router.get("/reminders/backoff-info")
async def get_backoff_info():
    max_attempts = settings.REMINDER_BACKOFF_MAX_ATTEMPTS
    base = settings.REMINDER_BACKOFF_BASE

    schedules = {
        "standard": [],
        "accelerated": [],
        "relaxed": []
    }
    for i in range(max_attempts + 1):
        seconds_std = _calculate_backoff(i, base, adaptive_factor=1)
        schedules["standard"].append({
            "retry_attempt": i,
            "backoff_seconds": seconds_std,
            "backoff_hours": round(seconds_std / 3600, 2)
        })
        seconds_fast = _calculate_backoff(i, base, adaptive_factor=0.5)
        schedules["accelerated"].append({
            "retry_attempt": i,
            "backoff_seconds": seconds_fast,
            "backoff_hours": round(seconds_fast / 3600, 2)
        })
        seconds_slow = _calculate_backoff(i, base, adaptive_factor=2)
        schedules["relaxed"].append({
            "retry_attempt": i,
            "backoff_seconds": seconds_slow,
            "backoff_hours": round(seconds_slow / 3600, 2)
        })

    return {
        "adaptive_enabled": settings.REMINDER_ADAPTIVE_ENABLED,
        "base_seconds": base,
        "max_attempts": max_attempts,
        "adaptive_window_days": settings.REMINDER_ADAPTIVE_WINDOW_DAYS,
        "min_backoff_seconds": settings.REMINDER_ADAPTIVE_MIN_BACKOFF,
        "max_backoff_seconds": settings.REMINDER_ADAPTIVE_MAX_BACKOFF,
        "high_response_rate_threshold": settings.REMINDER_ADAPTIVE_HIGH_RATE,
        "low_response_rate_threshold": settings.REMINDER_ADAPTIVE_LOW_RATE,
        "schedules": schedules
    }
