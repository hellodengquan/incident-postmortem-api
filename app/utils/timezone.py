from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple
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


def is_dst(dt: datetime = None, tz_name: str = None) -> bool:
    if dt is None:
        dt = now_local(tz_name)
    elif dt.tzinfo is None:
        dt = utc_to_local(dt, tz_name)
    if dt.tzinfo is None:
        return False
    dst = dt.dst()
    return dst is not None and dst.total_seconds() != 0


def get_dst_info(tz_name: str = None) -> dict:
    tz = get_timezone(tz_name)
    now = datetime.now(tz)
    offset = now.utcoffset()
    dst = now.dst()
    offset_minutes = int(offset.total_seconds() / 60) if offset else 0
    dst_seconds = int(dst.total_seconds()) if dst else 0

    std_offset = offset_minutes
    if dst and dst_seconds > 0:
        std_offset = int((offset.total_seconds() - dst_seconds) / 60)

    return {
        "timezone": str(tz),
        "is_dst_now": is_dst(now_local(tz_name), tz_name),
        "utc_offset_minutes": offset_minutes,
        "dst_offset_minutes": int(dst_seconds / 60) if dst else 0,
        "standard_offset_minutes": std_offset,
    }


def safe_localize(dt: datetime, tz_name: str = None, is_dst: Optional[bool] = None) -> datetime:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(get_timezone(tz_name))
    tz = get_timezone(tz_name)
    return dt.replace(tzinfo=tz)


def add_hours_safe(dt: datetime, hours: int, tz_name: str = None) -> datetime:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = safe_localize(dt, tz_name)
    result = dt + timedelta(hours=hours)
    if result.tzinfo is None:
        result = safe_localize(result, tz_name)
    return result.astimezone(timezone.utc)


def next_dst_transition(tz_name: str = None) -> Optional[Tuple[datetime, bool]]:
    from datetime import date
    tz = get_timezone(tz_name)
    now = now_local(tz_name)
    current_dst = now.dst()
    current_dst_active = bool(current_dst and current_dst.total_seconds() != 0)

    for delta_days in range(1, 366 * 2):
        candidate = now + timedelta(days=delta_days)
        cand_dst = candidate.dst()
        cand_active = bool(cand_dst and cand_dst.total_seconds() != 0)
        if cand_active != current_dst_active:
            return (candidate.astimezone(timezone.utc), cand_active)
    return None
