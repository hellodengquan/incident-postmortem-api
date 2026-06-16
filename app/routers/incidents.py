from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.auth import get_current_user, require_role
from app import models, schemas

router = APIRouter(prefix="/incidents", tags=["事故复盘"])


@router.get("", response_model=schemas.IncidentListResponse)
async def list_incidents(
    page: int = Query(1, ge=1),
    page_size: int = Query(10, ge=1, le=100),
    status_filter: Optional[schemas.IncidentStatus] = Query(None, alias="status"),
    severity: Optional[schemas.IncidentSeverity] = None,
    responsible_team: Optional[str] = None,
    keyword: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    query = db.query(models.Incident)

    if status_filter:
        query = query.filter(models.Incident.status == status_filter)
    if severity:
        query = query.filter(models.Incident.severity == severity)
    if responsible_team:
        query = query.filter(models.Incident.responsible_team.contains(responsible_team))
    if keyword:
        query = query.filter(
            models.Incident.title.contains(keyword) |
            models.Incident.description.contains(keyword)
        )

    total = query.count()
    incidents = query.order_by(models.Incident.created_at.desc()) \
        .offset((page - 1) * page_size) \
        .limit(page_size) \
        .all()

    return schemas.IncidentListResponse(
        items=incidents,
        total=total,
        page=page,
        page_size=page_size
    )


@router.post("", response_model=schemas.IncidentResponse, status_code=status.HTTP_201_CREATED)
async def create_incident(
    incident: schemas.IncidentCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_incident = models.Incident(
            title=incident.title,
            description=incident.description,
            status=incident.status,
            severity=incident.severity,
            responsible_team=incident.responsible_team,
            impact_scope=incident.impact_scope,
            root_cause=incident.root_cause,
            summary=incident.summary,
            lessons_learned=incident.lessons_learned,
            alert_triggered_at=incident.alert_triggered_at,
            acknowledged_at=incident.acknowledged_at,
            started_at=incident.started_at,
            resolved_at=incident.resolved_at,
            closed_at=incident.closed_at,
            timezone=incident.timezone,
            creator_id=current_user.id
        )
        db.add(db_incident)
        db.flush()

        if incident.tags:
            for tag in incident.tags:
                db_tag = models.IncidentTag(incident_id=db_incident.id, tag=tag)
                db.add(db_tag)
            db.flush()

        db.commit()
        db.refresh(db_incident)
        return db_incident
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建事故失败: {str(e)}"
        )


@router.get("/{incident_id}", response_model=schemas.IncidentResponse)
async def get_incident(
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
    return incident


@router.put("/{incident_id}", response_model=schemas.IncidentResponse)
async def update_incident(
    incident_id: int,
    incident_update: schemas.IncidentUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not db_incident:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found"
            )

        update_data = incident_update.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_incident, key, value)

        db.flush()
        db.commit()
        db.refresh(db_incident)
        return db_incident
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"更新事故失败: {str(e)}"
        )


@router.delete("/{incident_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_incident(
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    try:
        db_incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
        if not db_incident:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Incident not found"
            )
        db.delete(db_incident)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除事故失败: {str(e)}"
        )
    return None


@router.get("/{incident_id}/timelines", response_model=List[schemas.TimelineResponse])
async def list_timelines(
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
    return incident.timelines


@router.post("/{incident_id}/timelines", response_model=schemas.TimelineResponse, status_code=status.HTTP_201_CREATED)
async def create_timeline(
    incident_id: int,
    timeline: schemas.TimelineCreate,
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

        db_timeline = models.Timeline(
            incident_id=incident_id,
            event_type=timeline.event_type,
            description=timeline.description,
            occurred_at=timeline.occurred_at,
            created_by=current_user.id
        )
        db.add(db_timeline)
        db.flush()
        db.commit()
        db.refresh(db_timeline)
        return db_timeline
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"创建时间线失败: {str(e)}"
        )


@router.put("/{incident_id}/timelines/{timeline_id}", response_model=schemas.TimelineResponse)
async def update_timeline(
    incident_id: int,
    timeline_id: int,
    timeline_update: schemas.TimelineUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    try:
        db_timeline = db.query(models.Timeline).filter(
            models.Timeline.id == timeline_id,
            models.Timeline.incident_id == incident_id
        ).first()
        if not db_timeline:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Timeline not found"
            )

        update_data = timeline_update.dict(exclude_unset=True)
        for key, value in update_data.items():
            setattr(db_timeline, key, value)

        db.flush()
        db.commit()
        db.refresh(db_timeline)
        return db_timeline
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"更新时间线失败: {str(e)}"
        )


@router.delete("/{incident_id}/timelines/{timeline_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_timeline(
    incident_id: int,
    timeline_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    try:
        db_timeline = db.query(models.Timeline).filter(
            models.Timeline.id == timeline_id,
            models.Timeline.incident_id == incident_id
        ).first()
        if not db_timeline:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Timeline not found"
            )
        db.delete(db_timeline)
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"删除时间线失败: {str(e)}"
        )
    return None
