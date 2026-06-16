from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import List, Optional

from app.database import get_db
from app.auth import get_current_user, require_role
from app.config import settings
from app.utils.similarity import semantic_similarity, semantic_similarity_lsa, combine_similarity
from app import models, schemas

router = APIRouter(tags=["相似事故关联"])


@router.get("/incidents/{incident_id}/related", response_model=List[schemas.IncidentRelationResponse])
async def list_related_incidents(
    incident_id: int,
    relation_type: str = "similar",
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    relations = db.query(models.IncidentRelation).filter(
        (models.IncidentRelation.incident_id == incident_id) |
        (models.IncidentRelation.related_incident_id == incident_id),
        models.IncidentRelation.relation_type == relation_type
    ).all()

    return relations


@router.post("/incidents/{incident_id}/related", response_model=schemas.IncidentRelationResponse, status_code=status.HTTP_201_CREATED)
async def add_related_incident(
    incident_id: int,
    relation: schemas.IncidentRelationCreate,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    related_incident = db.query(models.Incident).filter(
        models.Incident.id == relation.related_incident_id
    ).first()
    if not related_incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Related incident not found"
        )

    if incident_id == relation.related_incident_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot relate incident to itself"
        )

    existing = db.query(models.IncidentRelation).filter(
        ((models.IncidentRelation.incident_id == incident_id) &
         (models.IncidentRelation.related_incident_id == relation.related_incident_id)) |
        ((models.IncidentRelation.incident_id == relation.related_incident_id) &
         (models.IncidentRelation.related_incident_id == incident_id)),
        models.IncidentRelation.relation_type == relation.relation_type
    ).first()

    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Relation already exists"
        )

    db_relation = models.IncidentRelation(
        incident_id=incident_id,
        related_incident_id=relation.related_incident_id,
        relation_type=relation.relation_type
    )
    db.add(db_relation)
    db.commit()
    db.refresh(db_relation)
    return db_relation


@router.delete("/incidents/{incident_id}/related/{relation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_related_incident(
    incident_id: int,
    relation_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    relation = db.query(models.IncidentRelation).filter(
        models.IncidentRelation.id == relation_id,
        (models.IncidentRelation.incident_id == incident_id) |
        (models.IncidentRelation.related_incident_id == incident_id)
    ).first()

    if not relation:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Relation not found"
        )

    db.delete(relation)
    db.commit()
    return None


@router.get("/incidents/{incident_id}/find-similar", response_model=List[schemas.SimilarIncidentResult])
async def find_similar_incidents(
    incident_id: int,
    limit: int = Query(10, ge=1, le=50),
    min_similarity: float = Query(None, ge=0.0, le=1.0, description="最小相似度阈值，默认使用配置"),
    use_semantic: bool = Query(None, description="是否启用语义聚类（TF-IDF），默认读取配置"),
    use_lsa: bool = Query(False, description="是否启用 LSA 降维"),
    lsa_dimensions: int = Query(None, description="LSA 降维维度，默认读取配置"),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    threshold = min_similarity if min_similarity is not None else settings.SIMILARITY_THRESHOLD
    use_sem = use_semantic if use_semantic is not None else settings.SIMILARITY_USE_SEMANTIC
    lsa_dims = lsa_dimensions if lsa_dimensions else settings.SIMILARITY_LSA_DIMENSIONS

    current_tags = db.query(models.IncidentTag).filter(
        models.IncidentTag.incident_id == incident_id
    ).all()
    current_tag_set = {tag.tag for tag in current_tags}

    all_incidents = db.query(models.Incident).filter(
        models.Incident.id != incident_id
    ).all()

    corpus_texts = []
    for inc in all_incidents:
        combined = " ".join(filter(None, [
            inc.title, inc.description, inc.root_cause,
            inc.impact_scope, inc.lessons_learned
        ]))
        corpus_texts.append(combined)
    current_combined = " ".join(filter(None, [
        incident.title, incident.description, incident.root_cause,
        incident.impact_scope, incident.lessons_learned
    ]))

    similar_results = []
    for idx, other_incident in enumerate(all_incidents):
        tag_score = 0.0
        common_tags = []

        other_tags = db.query(models.IncidentTag).filter(
            models.IncidentTag.incident_id == other_incident.id
        ).all()
        other_tag_set = {tag.tag for tag in other_tags}

        common_tag_set = current_tag_set & other_tag_set
        if common_tag_set:
            common_tags = list(common_tag_set)
            tag_score = len(common_tag_set) / max(len(current_tag_set), 1)

        team_score = 1.0 if other_incident.responsible_team == incident.responsible_team else 0.0
        sev_score = 1.0 if other_incident.severity == incident.severity else 0.0

        semantic_score = 0.0
        if use_sem:
            other_combined = corpus_texts[idx] if idx < len(corpus_texts) else ""
            if use_lsa and len(corpus_texts) >= 3:
                semantic_score = semantic_similarity_lsa(
                    current_combined, other_combined, corpus_texts, n_components=lsa_dims
                )
            else:
                semantic_score = semantic_similarity(
                    current_combined, other_combined, corpus_texts + [current_combined]
                )
        else:
            if other_incident.root_cause and incident.root_cause:
                semantic_score = _calculate_text_similarity(
                    incident.root_cause, other_incident.root_cause
                )

        final_score = combine_similarity(
            tag_score=tag_score,
            team_score=team_score,
            sev_score=sev_score,
            root_cause_semantic=semantic_score,
        )

        if final_score >= threshold:
            detail = schemas.SimilarityDetail(
                tag_score=round(tag_score, 4),
                team_score=round(team_score, 4),
                severity_score=round(sev_score, 4),
                semantic_score=round(semantic_score, 4),
                semantic_enabled=use_sem,
            )
            similar_results.append(
                schemas.SimilarIncidentResult(
                    incident=other_incident,
                    similarity_score=round(final_score, 4),
                    common_tags=common_tags,
                    detail=detail,
                )
            )

    similar_results.sort(key=lambda x: x.similarity_score, reverse=True)
    return similar_results[:limit]


@router.get("/incidents/{incident_id}/similarity-config")
async def get_similarity_config():
    return {
        "default_threshold": settings.SIMILARITY_THRESHOLD,
        "use_semantic_by_default": settings.SIMILARITY_USE_SEMANTIC,
        "weights": {
            "tags": 0.3,
            "team": 0.15,
            "severity": 0.05,
            "semantic": 0.5
        },
        "lsa": {
            "default_dimensions": settings.SIMILARITY_LSA_DIMENSIONS,
            "enabled": True,
            "description": "潜在语义分析 (LSA) - 基于协方差矩阵的特征值分解，将高维 TF-IDF 向量投影到低维潜在语义空间"
        }
    }


def _calculate_text_similarity(text1: str, text2: str) -> float:
    if not text1 or not text2:
        return 0.0

    words1 = set(text1.lower().split())
    words2 = set(text2.lower().split())

    if not words1 or not words2:
        return 0.0

    intersection = words1 & words2
    union = words1 | words2

    return len(intersection) / len(union)


@router.post("/incidents/{incident_id}/tags", response_model=List[schemas.IncidentTagResponse])
async def add_tags(
    incident_id: int,
    tags: List[str],
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    incident = db.query(models.Incident).filter(models.Incident.id == incident_id).first()
    if not incident:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Incident not found"
        )

    added_tags = []
    for tag in tags:
        existing = db.query(models.IncidentTag).filter(
            models.IncidentTag.incident_id == incident_id,
            models.IncidentTag.tag == tag
        ).first()
        if not existing:
            db_tag = models.IncidentTag(incident_id=incident_id, tag=tag)
            db.add(db_tag)
            added_tags.append(db_tag)

    db.commit()
    for tag in added_tags:
        db.refresh(tag)

    return added_tags


@router.delete("/incidents/{incident_id}/tags/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_tag(
    incident_id: int,
    tag_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(require_role(["admin", "editor"]))
):
    tag = db.query(models.IncidentTag).filter(
        models.IncidentTag.id == tag_id,
        models.IncidentTag.incident_id == incident_id
    ).first()

    if not tag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found"
        )

    db.delete(tag)
    db.commit()
    return None
