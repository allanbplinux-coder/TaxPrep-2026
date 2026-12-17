"""Local AES-256-GCM encrypted filesystem vault for uploaded and generated tax documents."""
from __future__ import annotations

import hashlib
import mimetypes
import os
import re
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from app.config import get_vault_dir
from app.storage.crypto import LocalCrypto, get_crypto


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


def _resolve_crypto(crypto: Optional[LocalCrypto], fallback_dir: Optional[Path] = None) -> LocalCrypto:
    if crypto is not None:
        return crypto
    return get_crypto(fallback_dir)


def write_vault_file_bytes(
    dest_path: Path,
    raw_bytes: bytes,
    crypto: Optional[LocalCrypto] = None,
) -> None:
    """Encrypt raw bytes with AES-256-GCM and write atomically into the Vault."""
    dest = Path(dest_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    enc = _resolve_crypto(crypto).encrypt_bytes(raw_bytes)
    tmp = dest.with_name(dest.name + ".enc.tmp")
    tmp.write_bytes(enc)
    os.replace(tmp, dest)


def read_vault_file_bytes(
    stored_path: str | Path,
    crypto: Optional[LocalCrypto] = None,
) -> bytes:
    """Read and decrypt a Vault file strictly in RAM (supports legacy plaintext files)."""
    p = Path(stored_path)
    raw = p.read_bytes()
    if not LocalCrypto.is_encrypted_bytes(raw):
        return raw
    return _resolve_crypto(crypto).decrypt_bytes(raw)


def migrate_vault_file_to_encrypted(
    stored_path: str | Path,
    crypto: Optional[LocalCrypto] = None,
) -> bool:
    """Upgrade an existing unencrypted Vault file on disk to AES-256-GCM in place."""
    p = Path(stored_path)
    if not p.exists() or not p.is_file():
        return False
    raw = p.read_bytes()
    if LocalCrypto.is_encrypted_bytes(raw):
        return False
    write_vault_file_bytes(p, raw, crypto=crypto)
    return True


def store_file_in_vault(
    source_path: Path,
    return_id: str,
    vault_dir: Path | None = None,
    crypto: Optional[LocalCrypto] = None,
) -> StoredFileInfo:
    """Encrypt a user-selected PDF or image into the local return vault and return metadata."""
    src = Path(source_path)
    if not src.exists() or not src.is_file():
        raise FileNotFoundError(f"File not found: {source_path}")

    file_id = uuid.uuid4().hex[:12]
    safe_name = _safe_filename(src.name)
    base_vault = Path(vault_dir) if vault_dir is not None else get_vault_dir()
    dest_dir = base_vault / _safe_filename(return_id)
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{file_id}_{safe_name}"

    raw_bytes = src.read_bytes()
    sha256_hex = hashlib.sha256(raw_bytes).hexdigest()
    key_mgr = _resolve_crypto(crypto, fallback_dir=(base_vault.parent if vault_dir is not None else None))
    write_vault_file_bytes(dest, raw_bytes, crypto=key_mgr)

    mime, _ = mimetypes.guess_type(str(src))
    return StoredFileInfo(
        file_id=file_id,
        original_filename=src.name,
        stored_path=str(dest),
        mime_type=mime or "application/octet-stream",
        size_bytes=len(raw_bytes),
        sha256=sha256_hex,
    )


def delete_vault_file(stored_path: str) -> None:
    try:
        p = Path(stored_path)
        if p.exists() and p.is_file():
            p.unlink()
    except OSError:
        pass
