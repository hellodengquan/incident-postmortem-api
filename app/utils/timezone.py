from datetime import datetime, timezone, timedelta
from typing import Optional
from zoneinfo import ZoneInfo

from app.config import settings


def get_timezone(tz_name: str = None) -> ZoneInfo:
    tz = tz_name or settings.DEFAULT_TIMEZONE
    try:
        return ZoneInfo(tz)
    except Exception:
        return ZoneInfo(settings.DEFAULT_TIMEZONE)


def utc_to_local(dt: datetime, tz_name: str = None) -> datetime:
    if dt is None:
        return None
    tz = get_timezone(tz_name)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(tz)


def local_to_utc(dt: datetime, tz_name: str = None) -> datetime:
    if dt is None:
        return None
    tz = get_timezone(tz_name)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_local(tz_name: str = None) -> datetime:
    tz = get_timezone(tz_name)
    return datetime.now(tz)


def format_datetime_local(dt: datetime, tz_name: str = None, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    if dt is None:
        return "未设置"
    local_dt = utc_to_local(dt, tz_name)
    return local_dt.strftime(fmt)


def get_offset_minutes(tz_name: str = None) -> int:
    tz = get_timezone(tz_name)
    now = datetime.now(tz)
    offset = now.utcoffset()
    return int(offset.total_seconds() / 60) if offset else 0
