import re
import uuid
from pathlib import Path

from app.core.config import settings

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def safe_filename(name: str, default: str = "file") -> str:
    cleaned = _SAFE_NAME.sub("_", (name or "").strip()).strip("._")
    if not cleaned:
        cleaned = default
    return cleaned[:120]


def org_directory(org_id: int, *parts: str) -> Path:
    directory = settings.storage_path / f"org-{int(org_id)}"
    for part in parts:
        directory = directory / safe_filename(part)
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def store_bytes(org_id: int, category: str, filename: str, data: bytes) -> str:
    directory = org_directory(org_id, category)
    target = directory / f"{uuid.uuid4().hex[:12]}-{safe_filename(filename)}"
    target.write_bytes(data)
    return str(target.relative_to(settings.storage_path)).replace("\\", "/")


def resolve(relative_path: str | None) -> Path | None:
    if not relative_path:
        return None
    root = settings.storage_path
    candidate = (root / relative_path).resolve()
    if root not in candidate.parents and candidate != root:
        return None
    return candidate if candidate.is_file() else None


def remove(relative_path: str | None) -> None:
    target = resolve(relative_path)
    if target is not None:
        try:
            target.unlink()
        except OSError:
            pass
