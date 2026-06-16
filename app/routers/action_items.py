from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.auth import get_current_user, require_role
from app import models, schemas

router = APIRouter(prefix="/incidents/{incident_id}/action-items", tags=["改进措施"])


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

    return query.order_by(models.ActionItem.priority, models.ActionItem.created_at.desc()).all()


@router.post("", response_model=schemas.ActionItemResponse, status_code=status.HTTP_201_CREATED)
async def create_action_item(
    incident_id: int,
    action_item: schemas.ActionItemCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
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
        assignee_id=action_item.assignee_id
    )
    db.add(db_action_item)
    db.commit()
    db.refresh(db_action_item)
    return db_action_item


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
    return action_item


@router.put("/{action_item_id}", response_model=schemas.ActionItemResponse)
async def update_action_item(
    incident_id: int,
    action_item_id: int,
    action_item_update: schemas.ActionItemUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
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

    update_data = action_item_update.dict(exclude_unset=True)
    for key, value in update_data.items():
        setattr(db_action_item, key, value)

    db.commit()
    db.refresh(db_action_item)
    return db_action_item


@router.delete("/{action_item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_action_item(
    incident_id: int,
    action_item_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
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
    return None
