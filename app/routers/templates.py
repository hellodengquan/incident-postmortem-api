from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session
from typing import List
import json

from app.database import get_db
from app.auth import get_current_user, require_role
from app import models, schemas

router = APIRouter(prefix="/templates", tags=["模板管理"])


DEFAULT_TEMPLATES = [
    {
        "name": "标准事故复盘模板",
        "description": "适用于大多数线上事故的标准复盘模板",
        "template_type": "postmortem",
        "is_default": True,
        "content": json.dumps({
            "sections": [
                {
                    "title": "事故概述",
                    "fields": ["title", "description", "severity", "responsible_team", "impact_scope"]
                },
                {
                    "title": "时间线",
                    "fields": ["alert_triggered_at", "acknowledged_at", "started_at", "resolved_at", "closed_at"]
                },
                {
                    "title": "根因分析",
                    "fields": ["root_cause"]
                },
                {
                    "title": "经验教训",
                    "fields": ["lessons_learned"]
                }
            ]
        })
    },
    {
        "name": "严重事故复盘模板",
        "description": "适用于 SEV1/SEV2 级别的严重事故",
        "template_type": "postmortem_severe",
        "is_default": False,
        "content": json.dumps({
            "sections": [
                {
                    "title": "事故概述",
                    "fields": ["title", "description", "severity", "responsible_team", "impact_scope"]
                },
                {
                    "title": "时间线",
                    "fields": ["alert_triggered_at", "acknowledged_at", "started_at", "resolved_at", "closed_at"]
                },
                {
                    "title": "影响评估",
                    "fields": ["impact_scope", "summary"]
                },
                {
                    "title": "根因分析",
                    "fields": ["root_cause"]
                },
                {
                    "title": "经验教训",
                    "fields": ["lessons_learned"]
                },
                {
                    "title": "改进措施",
                    "fields": ["action_items"]
                }
            ]
        })
    }
]


def init_default_templates(db: Session):
    for tmpl in DEFAULT_TEMPLATES:
        existing = db.query(models.IncidentTemplate).filter(
            models.IncidentTemplate.template_type == tmpl["template_type"],
            models.IncidentTemplate.is_default == True
        ).first()
        if not existing:
            db_tmpl = models.IncidentTemplate(**tmpl)
            db.add(db_tmpl)
    db.commit()


@router.get("", response_model=List[schemas.TemplateResponse])
async def list_templates(
    template_type: str = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    query = db.query(models.IncidentTemplate)
    if template_type:
        query = query.filter(models.IncidentTemplate.template_type == template_type)
    return query.order_by(models.IncidentTemplate.created_at.desc()).all()


@router.post("", response_model=schemas.TemplateResponse, status_code=status.HTTP_201_CREATED)
async def create_template(
    template: schemas.TemplateCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    if template.is_default:
        db.query(models.IncidentTemplate).filter(
            models.IncidentTemplate.template_type == template.template_type,
            models.IncidentTemplate.is_default == True
        ).update({"is_default": False})

    db_template = models.IncidentTemplate(
        name=template.name,
        description=template.description,
        template_type=template.template_type,
        content=template.content,
        is_default=template.is_default,
        created_by=current_user.id
    )
    db.add(db_template)
    db.commit()
    db.refresh(db_template)
    return db_template


@router.get("/{template_id}", response_model=schemas.TemplateResponse)
async def get_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    template = db.query(models.IncidentTemplate).filter(
        models.IncidentTemplate.id == template_id
    ).first()
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )
    return template


@router.put("/{template_id}", response_model=schemas.TemplateResponse)
async def update_template(
    template_id: int,
    template_update: schemas.TemplateUpdate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    db_template = db.query(models.IncidentTemplate).filter(
        models.IncidentTemplate.id == template_id
    ).first()
    if not db_template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )

    update_data = template_update.dict(exclude_unset=True)
    if template_update.is_default and template_update.template_type:
        db.query(models.IncidentTemplate).filter(
            models.IncidentTemplate.template_type == template_update.template_type,
            models.IncidentTemplate.is_default == True,
            models.IncidentTemplate.id != template_id
        ).update({"is_default": False})

    for key, value in update_data.items():
        setattr(db_template, key, value)

    db.commit()
    db.refresh(db_template)
    return db_template


@router.delete("/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_template(
    template_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin"]))
):
    db_template = db.query(models.IncidentTemplate).filter(
        models.IncidentTemplate.id == template_id
    ).first()
    if not db_template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )
    if db_template.is_default:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete default template"
        )
    db.delete(db_template)
    db.commit()
    return None


@router.post("/apply/{template_id}/{incident_id}", response_model=schemas.IncidentResponse)
async def apply_template(
    template_id: int,
    incident_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    template = db.query(models.IncidentTemplate).filter(
        models.IncidentTemplate.id == template_id
    ).first()
    if not template:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Template not found"
        )

    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    try:
        template_content = json.loads(template.content)
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid template content"
        )

    return incident
