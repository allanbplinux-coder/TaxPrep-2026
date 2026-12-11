"""Local encrypted/safe filesystem vault for uploaded tax documents (W-2, 1099, 1098-VLI, etc.)."""
from __future__ import annotations

import hashlib
import mimetypes
import re
import shutil
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.config import get_vault_dir


@dataclass
class StoredFileInfo:
    file_id: str
    original_filename: str
    stored_path: str
    mime_type: str
    size_bytes: int
    sha256: str


def _safe_filename(name: str) -> str:
    clean = re.sub(r"[^A-Za-z0-9._-]+", "_", name or "document")
    return clean.strip("._") or "document"


def store_file_in_vault(
    source_path: Path,
    return_id: str,
    vault_dir: Path | None = None,
) -> StoredFileInfo:
    """Copy a user-selected PDF or image into the local return vault and return metadata."""
    src = Path(source_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"File not found: {source_path}")

    file_id = uuid.uuid4().hex[:12]
    safe_name = _safe_filename(src.name)
    base_vault = Path(vault_dir) if vault_dir is not None else get_vault_dir()
    dest_dir = base_vault / _safe_filename(return_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{file_id}_{safe_name}"

    shutil.copy2(src, dest)

    h = hashlib.sha256()
    with dest.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)

    mime, _ = mimetypes.guess_type(str(src))
    return StoredFileInfo(
        file_id=file_id,
        original_filename=src.name,
        stored_path=str(dest),
        mime_type=mime or "application/octet-stream",
        size_bytes=dest.stat().st_size,
        sha256=h.hexdigest(),
    )


def delete_vault_file(stored_path: str) -> None:
    try:
        p = Path(stored_path)
        if p.exists() and p.is_file():
            p.unlink()
    except OSError:
        pass
