from datetime import datetime, timedelta
from typing import Optional
import secrets

import bcrypt
from jose import JWTError, jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app import models, schemas

oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_STR}/auth/login")
TOKEN_CLOCK_SKEW_SECONDS = 5


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return bcrypt.checkpw(plain_password.encode('utf-8'), hashed_password.encode('utf-8'))


def get_password_hash(password: str) -> str:
    return bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()).decode('utf-8')


def create_access_token(data: dict, expires_delta: Optional[timedelta] = None,
                         password_changed_at: Optional[datetime] = None) -> str:
    to_encode = data.copy()
    now = datetime.utcnow()
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    to_encode.update({
        "exp": expire,
        "iat": now,
        "type": "access",
        "jti": secrets.token_urlsafe(24),
    })
    if password_changed_at is not None:
        to_encode["pwd_iat"] = password_changed_at.timestamp()
    encoded_jwt = jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def create_refresh_token(data: dict, expires_delta: Optional[timedelta] = None,
                          password_changed_at: Optional[datetime] = None) -> str:
    to_encode = data.copy()
    now = datetime.utcnow()
    if expires_delta:
        expire = now + expires_delta
    else:
        expire = now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    to_encode.update({
        "exp": expire,
        "iat": now,
        "type": "refresh",
        "jti": secrets.token_urlsafe(32),
    })
    if password_changed_at is not None:
        to_encode["pwd_iat"] = password_changed_at.timestamp()
    encoded_jwt = jwt.encode(to_encode, settings.REFRESH_SECRET_KEY, algorithm=settings.ALGORITHM)
    return encoded_jwt


def decode_refresh_token(token: str) -> Optional[dict]:
    try:
        payload = jwt.decode(token, settings.REFRESH_SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "refresh":
            return None
        return payload
    except JWTError:
        return None


def get_user_by_username(db: Session, username: str) -> Optional[models.User]:
    return db.query(models.User).filter(models.User.username == username).first()


def get_user_by_email(db: Session, email: str) -> Optional[models.User]:
    return db.query(models.User).filter(models.User.email == email).first()


def authenticate_user(db: Session, username: str, password: str) -> Optional[models.User]:
    user = get_user_by_username(db, username)
    if not user:
        return None
    if not verify_password(password, user.hashed_password):
        return None
    return user


async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: Session = Depends(get_db)
) -> models.User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        if payload.get("type") != "access":
            raise credentials_exception
        username: str = payload.get("sub")
        if username is None:
            raise credentials_exception
        token_pwd_iat = payload.get("pwd_iat")
        token_data = schemas.TokenData(username=username, token_type="access")
    except JWTError:
        raise credentials_exception
    user = get_user_by_username(db, username=token_data.username)
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Inactive user"
        )
    if user.last_password_change_at is not None:
        if token_pwd_iat is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="密码已变更，请重新登录",
                headers={"WWW-Authenticate": "Bearer"},
            )
        user_pwd_ts = user.last_password_change_at.timestamp()
        token_pwd_ts = float(token_pwd_iat)
        if user_pwd_ts > token_pwd_ts + TOKEN_CLOCK_SKEW_SECONDS + 1:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="密码已变更，请重新登录",
                headers={"WWW-Authenticate": "Bearer"},
            )
    return user


def require_role(allowed_roles: list):
    def role_checker(current_user: models.User = Depends(get_current_user)) -> models.User:
        role_values = [r.value for r in allowed_roles] if hasattr(allowed_roles[0], 'value') else allowed_roles
        user_role = current_user.role.value if hasattr(current_user.role, 'value') else current_user.role
        if user_role not in role_values:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Not enough permissions"
            )
        return current_user
    return role_checker


def create_user(db: Session, user: schemas.UserCreate, is_default_password: bool = False) -> models.User:
    hashed_password = get_password_hash(user.password)
    db_user = models.User(
        username=user.username,
        email=user.email,
        full_name=user.full_name,
        hashed_password=hashed_password,
        role=user.role,
        is_default_password=is_default_password
    )
    db.add(db_user)
    db.flush()
    return db_user


def change_user_password(
    db: Session,
    user: models.User,
    old_password: str,
    new_password: str,
    invalidate_all_sessions: bool = True,
) -> bool:
    if not verify_password(old_password, user.hashed_password):
        return False
    user.hashed_password = get_password_hash(new_password)
    user.is_default_password = False
    user.last_password_change_at = datetime.utcnow()
    db.flush()
    if invalidate_all_sessions:
        revoke_all_refresh_tokens(db, user.id)
    db.flush()
    return True


def validate_refresh_token(db: Session, token: str) -> Optional[models.User]:
    payload = decode_refresh_token(token)
    if not payload:
        return None
    username = payload.get("sub")
    if not username:
        return None
    user = get_user_by_username(db, username)
    if not user or not user.is_active:
        return None
    token_pwd_iat = payload.get("pwd_iat")
    if user.last_password_change_at is not None:
        if token_pwd_iat is None:
            return None
        user_pwd_ts = user.last_password_change_at.timestamp()
        token_pwd_ts = float(token_pwd_iat)
        if user_pwd_ts > token_pwd_ts + TOKEN_CLOCK_SKEW_SECONDS + 1:
            return None
    db_token = db.query(models.RefreshToken).filter(
        models.RefreshToken.token == token,
        models.RefreshToken.is_revoked == False
    ).first()
    if not db_token:
        return None
    if db_token.expires_at.replace(tzinfo=None) < datetime.utcnow():
        return None
    return user


def store_refresh_token(
    db: Session,
    user_id: int,
    refresh_token: str,
    expires_days: int = None,
    device_id: str = None,
    device_name: str = None,
) -> models.RefreshToken:
    if expires_days is None:
        expires_days = settings.REFRESH_TOKEN_EXPIRE_DAYS
    db_token = models.RefreshToken(
        user_id=user_id,
        token=refresh_token,
        expires_at=datetime.utcnow() + timedelta(days=expires_days),
        device_id=device_id,
        device_name=device_name,
    )
    db.add(db_token)
    db.flush()
    return db_token


def revoke_all_refresh_tokens(db: Session, user_id: int, revoked_by_id: int = None) -> int:
    now = datetime.utcnow()
    updated = db.query(models.RefreshToken).filter(
        models.RefreshToken.user_id == user_id,
        models.RefreshToken.is_revoked == False
    ).update({
        "is_revoked": True,
        "revoked_at": now,
        "revoked_by": revoked_by_id,
    }, synchronize_session=False)
    return updated


def log_audit(
    db: Session,
    actor_id: int,
    action: str,
    target_type: str = None,
    target_id: int = None,
    detail: str = None,
    client_ip: str = None,
    user_agent: str = None,
    success: bool = True,
) -> models.AuditLog:
    log = models.AuditLog(
        actor_id=actor_id,
        action=action,
        target_type=target_type,
        target_id=target_id,
        detail=detail,
        client_ip=client_ip,
        user_agent=user_agent,
        success=success,
    )
    db.add(log)
    db.flush()
    return log


def revoke_single_refresh_token(db: Session, token_id: int, revoked_by_id: int = None) -> bool:
    db_token = db.query(models.RefreshToken).filter(models.RefreshToken.id == token_id).first()
    if not db_token or db_token.is_revoked:
        return False
    db_token.is_revoked = True
    db_token.revoked_at = datetime.utcnow()
    db_token.revoked_by = revoked_by_id
    db.flush()
    return True


def revoke_device_refresh_tokens(db: Session, user_id: int, device_id: str,
                                 revoked_by_id: int = None) -> int:
    now = datetime.utcnow()
    updated = db.query(models.RefreshToken).filter(
        models.RefreshToken.user_id == user_id,
        models.RefreshToken.device_id == device_id,
        models.RefreshToken.is_revoked == False
    ).update({
        "is_revoked": True,
        "revoked_at": now,
        "revoked_by": revoked_by_id,
    }, synchronize_session=False)
    return updated


def update_token_last_used(db: Session, token: str, client_ip: str = None, user_agent: str = None) -> None:
    db_token = db.query(models.RefreshToken).filter(models.RefreshToken.token == token).first()
    if not db_token:
        return
    db_token.last_used_at = datetime.utcnow()
    if client_ip:
        db_token.client_ip = client_ip
    if user_agent:
        db_token.user_agent = user_agent
    db.flush()


def add_action_item_history(
    db: Session,
    action_item_id: int,
    action_type: str,
    changed_by: int,
    old_value: str = None,
    new_value: str = None
) -> None:
    history = models.ActionItemHistory(
        action_item_id=action_item_id,
        action_type=action_type,
        old_value=old_value,
        new_value=new_value,
        changed_by=changed_by
    )
    db.add(history)
