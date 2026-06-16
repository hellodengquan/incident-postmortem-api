from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple, Any

from app.config import settings

try:
    from zoneinfo import ZoneInfo
    _TZ_IMPL = "zoneinfo"
except ImportError:
    try:
        from pytz import timezone as pytz_timezone, utc
        _TZ_IMPL = "pytz"
        ZoneInfo = pytz_timezone
    except ImportError:
        _TZ_IMPL = "fallback"
        ZoneInfo = None


def _create_fallback_tz(offset_minutes: int, name: str = "FallbackTZ"):
    return timezone(timedelta(minutes=offset_minutes), name)


_FALLBACK_OFFSETS = {
    "Asia/Shanghai": 480,
    "Asia/Tokyo": 540,
    "Asia/Singapore": 480,
    "Asia/Hong_Kong": 480,
    "Asia/Seoul": 540,
    "Asia/Kolkata": 330,
    "Asia/Dubai": 240,
    "Europe/London": 0,
    "Europe/Berlin": 60,
    "Europe/Paris": 60,
    "Europe/Moscow": 180,
    "America/New_York": -300,
    "America/Chicago": -360,
    "America/Denver": -420,
    "America/Los_Angeles": -480,
    "America/Sao_Paulo": -180,
    "Australia/Sydney": 600,
    "UTC": 0,
}


def get_timezone_implementation() -> str:
    return _TZ_IMPL


def get_timezone(tz_name: str = None) -> Any:
    tz = tz_name or settings.DEFAULT_TIMEZONE
    if _TZ_IMPL in ("zoneinfo", "pytz") and ZoneInfo is not None:
        try:
            return ZoneInfo(tz)
        except Exception:
            pass
    offset = _FALLBACK_OFFSETS.get(tz, 0)
    return _create_fallback_tz(offset, tz)


def utc_to_local(dt: datetime, tz_name: str = None) -> datetime:
    if dt is None:
        return None
    tz = get_timezone(tz_name)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    if _TZ_IMPL == "pytz":
        return dt.astimezone(tz)
    return dt.astimezone(tz)


def local_to_utc(dt: datetime, tz_name: str = None) -> datetime:
    if dt is None:
        return None
    tz = get_timezone(tz_name)
    if dt.tzinfo is None:
        if _TZ_IMPL == "pytz":
            dt = tz.localize(dt)
        else:
            dt = dt.replace(tzinfo=tz)
    return dt.astimezone(timezone.utc)


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_local(tz_name: str = None) -> datetime:
    tz = get_timezone(tz_name)
    return datetime.now(tz)


def get_offset_minutes(tz_name: str = None) -> int:
    tz = get_timezone(tz_name)
    now = datetime.now(tz)
    offset = now.utcoffset()
    if offset is None:
        return 0
    return int(offset.total_seconds() / 60)


def is_dst(dt: datetime = None, tz_name: str = None) -> bool:
    if dt is None:
        dt = now_local(tz_name)
    elif dt.tzinfo is None:
        dt = utc_to_local(dt, tz_name)
    if dt.tzinfo is None:
        return False
    if _TZ_IMPL == "fallback":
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


def next_dst_transition(tz_name: str = None) -> Optional[Tuple[datetime, bool]]:
    if _TZ_IMPL != "zoneinfo":
        return None
    tz = get_timezone(tz_name)
    try:
        transitions = getattr(tz, "_tz_cache", None)
        if transitions and hasattr(transitions, "items"):
            now = now_utc()
            for trans_time, utc_trans in sorted(transitions.items()):
                if trans_time > now:
                    if hasattr(utc_trans, "tm_isdst"):
                        return (trans_time, bool(utc_trans.tm_isdst))
    except Exception:
        pass
    return None


def format_datetime_local(dt: datetime, tz_name: str = None, fmt: str = "%Y-%m-%d %H:%M:%S %Z") -> str:
    if dt is None:
        return "-"
    local_dt = utc_to_local(dt, tz_name)
    return local_dt.strftime(fmt)
