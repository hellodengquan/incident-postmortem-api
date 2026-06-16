import os
import tempfile
import shutil
import secrets
from datetime import datetime, timedelta
from typing import Optional, Tuple, List
from pathlib import Path

from app.config import settings


def ensure_temp_dir() -> Path:
    temp_dir = Path(settings.EXPORT_TEMP_DIR)
    temp_dir.mkdir(parents=True, exist_ok=True)
    return temp_dir


def generate_temp_filename(incident_id: int, extension: str = "md") -> str:
    salt = secrets.token_urlsafe(8)
    return f"incident_{incident_id}_{datetime.utcnow().strftime('%Y%m%d_%H%M%S')}_{salt}.{extension}"


def create_temp_file(incident_id: int, content: str, extension: str = "md") -> Tuple[Path, int]:
    temp_dir = ensure_temp_dir()
    filename = generate_temp_filename(incident_id, extension)
    file_path = temp_dir / filename
    file_path.write_text(content, encoding="utf-8")
    size = file_path.stat().st_size
    return file_path, size


def cleanup_old_temp_files(max_age_hours: int = None) -> int:
    if max_age_hours is None:
        max_age_hours = settings.EXPORT_TEMP_MAX_AGE_HOURS
    temp_dir = ensure_temp_dir()
    cutoff = datetime.utcnow() - timedelta(hours=max_age_hours)
    deleted = 0
    for file_path in temp_dir.iterdir():
        if file_path.is_file():
            try:
                mtime = datetime.fromtimestamp(file_path.stat().st_mtime)
                if mtime < cutoff:
                    file_path.unlink()
                    deleted += 1
            except Exception:
                pass
    return deleted


def list_temp_files() -> List[dict]:
    temp_dir = ensure_temp_dir()
    files = []
    for file_path in temp_dir.iterdir():
        if file_path.is_file():
            stat = file_path.stat()
            files.append({
                "name": file_path.name,
                "size_bytes": stat.st_size,
                "created_at": datetime.fromtimestamp(stat.st_mtime).isoformat(),
                "age_hours": round((datetime.utcnow() - datetime.fromtimestamp(stat.st_mtime)).total_seconds() / 3600, 2),
            })
    return sorted(files, key=lambda x: x["created_at"], reverse=True)


def get_temp_file(filename: str) -> Optional[Path]:
    temp_dir = ensure_temp_dir()
    file_path = temp_dir / filename
    if ".." in filename or "/" in filename or "\\" in filename:
        return None
    if file_path.is_file() and file_path.parent == temp_dir:
        return file_path
    return None
