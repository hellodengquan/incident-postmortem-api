from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from typing import Optional

from app.database import get_db
from app.auth import get_current_user
from app.utils.timezone import get_dst_info, is_dst, next_dst_transition, get_offset_minutes, get_timezone_implementation
from app.config import settings
from app import models

router = APIRouter(tags=["时区工具"])


@router.get("/timezone/info")
async def timezone_info(
    tz_name: str = Query(None, description="时区名称，如 Asia/Shanghai, America/New_York"),
    current_user: models.User = Depends(get_current_user)
):
    tz = tz_name or settings.DEFAULT_TIMEZONE
    info = get_dst_info(tz)
    transition = next_dst_transition(tz)
    return {
        "timezone": tz,
        "implementation": get_timezone_implementation(),
        **info,
        "offset_minutes": get_offset_minutes(tz),
        "next_dst_transition": {
            "utc_at": transition[0].isoformat() if transition else None,
            "will_be_dst": transition[1] if transition else None,
        } if transition else None,
    }


@router.get("/timezone/list")
async def list_common_timezones(
    current_user: models.User = Depends(get_current_user)
):
    common = [
        "Asia/Shanghai",
        "Asia/Tokyo",
        "Asia/Singapore",
        "Asia/Hong_Kong",
        "Asia/Seoul",
        "Asia/Kolkata",
        "Asia/Dubai",
        "Europe/London",
        "Europe/Berlin",
        "Europe/Paris",
        "Europe/Moscow",
        "America/New_York",
        "America/Chicago",
        "America/Denver",
        "America/Los_Angeles",
        "America/Sao_Paulo",
        "Australia/Sydney",
        "UTC",
    ]
    result = []
    for tz in common:
        info = get_dst_info(tz)
        result.append({
            "name": tz,
            "offset_minutes": info["utc_offset_minutes"],
            "is_dst": info["is_dst_now"],
            "dst_offset_minutes": info["dst_offset_minutes"],
        })
    return {
        "count": len(result),
        "default": settings.DEFAULT_TIMEZONE,
        "timezones": result
    }
