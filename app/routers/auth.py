from fastapi import APIRouter, Depends, HTTPException, status, Body, Request, Header
from fastapi.security import OAuth2PasswordRequestForm
from datetime import timedelta
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.auth import (
    authenticate_user,
    create_access_token,
    create_refresh_token,
    create_user,
    get_current_user,
    get_user_by_username,
    get_user_by_email,
    change_user_password,
    store_refresh_token,
    revoke_all_refresh_tokens,
    revoke_single_refresh_token,
    revoke_device_refresh_tokens,
    validate_refresh_token,
    update_token_last_used,
    log_audit,
)
from app.config import settings
from app import schemas, models
from datetime import datetime

router = APIRouter(prefix="/auth", tags=["认证"])


@router.post("/login", response_model=schemas.LoginResponse)
async def login(
    request: Request,
    form_data: OAuth2PasswordRequestForm = Depends(),
    x_device_id: Optional[str] = Header(None),
    x_device_name: Optional[str] = Header(None),
    db: Session = Depends(get_db)
):
    user = authenticate_user(db, form_data.username, form_data.password)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="用户名或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    user.last_login_at = datetime.utcnow()
    db.commit()
    db.refresh(user)

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username, "role": user.role.value},
        expires_delta=access_token_expires,
        password_changed_at=user.last_password_change_at,
    )
    refresh_token = create_refresh_token(
        data={"sub": user.username},
        password_changed_at=user.last_password_change_at,
    )
    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    store_refresh_token(db, user.id, refresh_token, device_id=x_device_id, device_name=x_device_name)
    db.commit()

    must_change = (
        settings.FORCE_DEFAULT_PASSWORD_CHANGE
        and user.is_default_password
    )

    return schemas.LoginResponse(
        access_token=access_token,
        token_type="bearer",
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        must_change_password=must_change,
        user=user,
        device_id=x_device_id,
        device_name=x_device_name,
    )


@router.post("/register", response_model=schemas.UserResponse, status_code=status.HTTP_201_CREATED)
async def register(
    user: schemas.UserCreate,
    db: Session = Depends(get_db)
):
    db_user = get_user_by_username(db, username=user.username)
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户名已被注册"
        )
    db_user = get_user_by_email(db, email=user.email)
    if db_user:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="邮箱已被注册"
        )
    db_user = create_user(db=db, user=user, is_default_password=False)
    db.commit()
    db.refresh(db_user)
    return db_user


@router.get("/me", response_model=schemas.UserResponse)
async def get_me(current_user: models.User = Depends(get_current_user)):
    return current_user


@router.post("/refresh", response_model=schemas.Token)
async def refresh_token(
    request: Request,
    body: schemas.RefreshTokenRequest = Body(...),
    db: Session = Depends(get_db)
):
    user = validate_refresh_token(db, body.refresh_token)
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效的刷新令牌",
            headers={"WWW-Authenticate": "Bearer"},
        )

    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    update_token_last_used(db, body.refresh_token, client_ip, user_agent)
    db.flush()

    access_token_expires = timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    access_token = create_access_token(
        data={"sub": user.username, "role": user.role.value},
        expires_delta=access_token_expires,
        password_changed_at=user.last_password_change_at,
    )
    db.commit()

    return schemas.Token(
        access_token=access_token,
        token_type="bearer",
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        must_change_password=user.is_default_password and settings.FORCE_DEFAULT_PASSWORD_CHANGE
    )


@router.post("/logout")
async def logout(
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    count = revoke_all_refresh_tokens(db, current_user.id, current_user.id)
    db.commit()
    return {"message": "登出成功", "revoked_sessions": count}


@router.get("/sessions")
async def list_sessions(
    user_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    target_user_id = user_id or current_user.id
    if target_user_id != current_user.id:
        if current_user.role.value != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="只有管理员可以查看其他用户的会话"
            )
    target = db.query(models.User).filter(models.User.id == target_user_id).first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    tokens = db.query(models.RefreshToken).filter(
        models.RefreshToken.user_id == target_user_id
    ).order_by(models.RefreshToken.created_at.desc()).all()

    result = []
    for t in tokens:
        result.append({
            "id": t.id,
            "user_id": t.user_id,
            "device_id": t.device_id,
            "device_name": t.device_name,
            "created_at": t.created_at,
            "expires_at": t.expires_at,
            "last_used_at": t.last_used_at,
            "client_ip": t.client_ip,
            "user_agent": t.user_agent,
            "is_revoked": t.is_revoked,
            "revoked_at": t.revoked_at,
            "revoked_by": t.revoked_by,
        })
    return {
        "user_id": target_user_id,
        "total_sessions": len(tokens),
        "active_sessions": sum(1 for t in tokens if not t.is_revoked),
        "sessions": result
    }


@router.post("/devices/{device_id}/revoke")
async def revoke_device_sessions(
    device_id: str,
    user_id: Optional[int] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    target_user_id = user_id or current_user.id
    if target_user_id != current_user.id:
        if current_user.role.value != "admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="只有管理员可以吊销其他用户的设备会话"
            )
    count = revoke_device_refresh_tokens(db, target_user_id, device_id, current_user.id)
    db.commit()
    return {
        "message": f"设备 {device_id} 会话已吊销",
        "user_id": target_user_id,
        "device_id": device_id,
        "revoked_sessions": count
    }


@router.post("/sessions/{token_id}/revoke")
async def revoke_session(
    token_id: int,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    token = db.query(models.RefreshToken).filter(models.RefreshToken.id == token_id).first()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Session not found"
        )
    if token.user_id != current_user.id and current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只能吊销自己的会话，或由管理员操作"
        )
    if token.is_revoked:
        return {"message": "会话已被吊销", "token_id": token_id, "already_revoked": True}
    revoked = revoke_single_refresh_token(db, token_id, current_user.id)
    db.commit()
    return {"message": "会话已吊销", "token_id": token_id, "revoked": revoked}


@router.post("/users/{user_id}/kick")
async def kick_user_sessions(
    request: Request,
    user_id: int,
    reason: str = Body("管理员强制下线", embed=True),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有管理员可以踢用户下线"
        )
    target = db.query(models.User).filter(models.User.id == user_id).first()
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )
    if target.role.value == "admin" and current_user.id != user_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="不能踢其他管理员下线"
        )
    count = revoke_all_refresh_tokens(db, user_id, current_user.id)
    db.flush()

    target.last_password_change_at = datetime.utcnow()
    db.flush()

    client_ip = request.client.host if request.client else None
    user_agent = request.headers.get("user-agent")
    log_audit(
        db=db,
        actor_id=current_user.id,
        action="kick_user",
        target_type="user",
        target_id=user_id,
        detail=f"Kicked user {target.username}, revoked {count} sessions. Reason: {reason}",
        client_ip=client_ip,
        user_agent=user_agent,
        success=True,
    )
    db.commit()
    return {
        "message": f"用户 {target.username} 已被强制下线，共吊销 {count} 个会话",
        "user_id": user_id,
        "username": target.username,
        "revoked_sessions": count
    }


@router.get("/audit-logs", response_model=schemas.AuditLogListResponse)
async def list_audit_logs(
    page: int = 1,
    page_size: int = 50,
    action: Optional[str] = None,
    actor_id: Optional[int] = None,
    target_type: Optional[str] = None,
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if current_user.role.value != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="只有管理员可以查看审计日志"
        )
    q = db.query(models.AuditLog)
    if action:
        q = q.filter(models.AuditLog.action == action)
    if actor_id:
        q = q.filter(models.AuditLog.actor_id == actor_id)
    if target_type:
        q = q.filter(models.AuditLog.target_type == target_type)
    total = q.count()
    items = q.order_by(models.AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size).all()

    result = []
    for item in items:
        item_dict = {c.name: getattr(item, c.name) for c in item.__table__.columns}
        if item.actor:
            item_dict["actor_username"] = item.actor.username
        result.append(item_dict)
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": result
    }


@router.post("/change-password")
async def change_password(
    request: schemas.ChangePasswordRequest = Body(...),
    db: Session = Depends(get_db),
    current_user: models.User = Depends(get_current_user)
):
    if len(request.new_password) < 8:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码长度至少为8位"
        )
    if request.old_password == request.new_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="新密码不能与旧密码相同"
        )

    success = change_user_password(
        db=db,
        user=current_user,
        old_password=request.old_password,
        new_password=request.new_password
    )
    if not success:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="旧密码错误"
        )

    revoke_all_refresh_tokens(db, current_user.id)
    db.commit()

    return {"message": "密码修改成功，请重新登录"}
