from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional
from datetime import datetime, timedelta

from app.database import get_db
from app.auth import get_current_user, require_role
from app import models, schemas

router = APIRouter(tags=["催办提醒"])


@router.get("/incidents/{incident_id}/reminders", response_model=List[schemas.ReminderResponse])
async def list_reminders(
    incident_id: int,
    is_sent: Optional[bool] = None,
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

    return query.order_by(models.Reminder.scheduled_at.desc()).all()


@router.post("/incidents/{incident_id}/reminders", response_model=schemas.ReminderResponse, status_code=status.HTTP_201_CREATED)
async def create_reminder(
    incident_id: int,
    reminder: schemas.ReminderCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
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

    db_reminder = models.Reminder(
        incident_id=incident_id,
        user_id=reminder.user_id,
        message=reminder.message,
        reminder_type=reminder.reminder_type,
        scheduled_at=reminder.scheduled_at
    )
    db.add(db_reminder)
    db.commit()
    db.refresh(db_reminder)
    return db_reminder


@router.delete("/reminders/{reminder_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_reminder(
    reminder_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    reminder = db.query(models.Reminder).filter(models.Reminder.id == reminder_id).first()
    if not reminder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reminder not found"
        )
    db.delete(reminder)
    db.commit()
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
    reminder = db.query(models.Reminder).filter(models.Reminder.id == reminder_id).first()
    if not reminder:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Reminder not found"
        )

    reminder.is_sent = True
    reminder.sent_at = datetime.utcnow()
    db.commit()
    db.refresh(reminder)
    return reminder


@router.post("/incidents/{incident_id}/reminders/auto-generate", response_model=List[schemas.ReminderResponse])
async def auto_generate_reminders(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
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
        reminder_24h = models.Reminder(
            incident_id=incident_id,
            user_id=incident.creator_id,
            message=f"事故「{incident.title}」已超过24小时未关闭，请及时跟进处理。",
            reminder_type="progress",
            scheduled_at=now + timedelta(hours=24)
        )
        reminders.append(reminder_24h)
        db.add(reminder_24h)

    pending_actions = db.query(models.ActionItem).filter(
        models.ActionItem.incident_id == incident_id,
        models.ActionItem.status == models.ActionItemStatus.PENDING
    ).all()

    for action in pending_actions:
        if action.due_date and action.assignee_id:
            due_reminder = models.Reminder(
                incident_id=incident_id,
                user_id=action.assignee_id,
                message=f"改进措施「{action.title}」即将到期（{action.due_date.strftime('%Y-%m-%d')}），请及时处理。",
                reminder_type="action_item_due",
                scheduled_at=action.due_date - timedelta(days=1)
            )
            reminders.append(due_reminder)
            db.add(due_reminder)

    db.commit()
    for r in reminders:
        db.refresh(r)

    return reminders


@router.post("/incidents/{incident_id}/urge", response_model=schemas.ReminderResponse)
async def urge_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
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

    db_reminder = models.Reminder(
        incident_id=incident_id,
        user_id=incident.creator_id,
        message=f"您负责的事故「{incident.title}」被催办，请尽快更新事故进展。",
        reminder_type="urge",
        scheduled_at=datetime.utcnow(),
        is_sent=True,
        sent_at=datetime.utcnow()
    )
    db.add(db_reminder)
    db.commit()
    db.refresh(db_reminder)
    return db_reminder
