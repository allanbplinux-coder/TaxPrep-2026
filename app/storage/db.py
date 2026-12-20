"""Local SQLite storage for multi-profile 2026 tax returns, vaulted documents, and settings."""
from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from app.config import get_app_data_dir
from app.engine.models import TaxReturnInput
from app.storage.crypto import LocalCrypto, get_crypto


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class TaxDatabase:
    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path) if db_path else (get_app_data_dir() / "taxprep.db")
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.crypto: LocalCrypto = get_crypto(self.db_path.parent)
        self._local = threading.local()
        self._conn_lock = threading.Lock()
        self._conns: list[sqlite3.Connection] = []
        self._closed = False
        self._init_schema()
        self._migrate_plaintext_to_encrypted()

    def _connect(self) -> sqlite3.Connection:
        conn: Optional[sqlite3.Connection] = getattr(self._local, "conn", None)
        if conn is not None:
            return conn
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        conn.execute("PRAGMA synchronous = NORMAL;")
        conn.execute("PRAGMA temp_store = MEMORY;")
        self._local.conn = conn
        with self._conn_lock:
            self._conns.append(conn)
        return conn

    def close(self) -> None:
        """Close all cached thread-local SQLite connections."""
        if self._closed:
            return
        self._closed = True
        with self._conn_lock:
            conns, self._conns = self._conns, []
        for c in conns:
            try:
                c.close()
            except sqlite3.Error:
                pass
        if hasattr(self._local, "conn"):
            try:
                delattr(self._local, "conn")
            except AttributeError:
                pass

    def __del__(self) -> None:
        try:
            self.close()
        except Exception:
            pass

    def _init_schema(self) -> None:
        with self._connect() as conn:
            try:
                conn.execute("PRAGMA journal_mode = WAL;")
            except sqlite3.Error:
                pass
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS returns (
                    id TEXT PRIMARY KEY,
                    profile_name TEXT NOT NULL,
                    tax_year INTEGER NOT NULL DEFAULT 2026,
                    filing_status TEXT NOT NULL DEFAULT 'single',
                    input_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id TEXT PRIMARY KEY,
                    return_id TEXT NOT NULL,
                    doc_type TEXT NOT NULL,
                    original_filename TEXT NOT NULL,
                    stored_path TEXT NOT NULL,
                    mime_type TEXT NOT NULL,
                    size_bytes INTEGER NOT NULL DEFAULT 0,
                    sha256 TEXT NOT NULL DEFAULT '',
                    parse_status TEXT NOT NULL DEFAULT 'needs_manual_review',
                    extracted_json TEXT NOT NULL DEFAULT '{}',
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(return_id) REFERENCES returns(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS profile_tools (
                    return_id TEXT NOT NULL,
                    tool_key TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY(return_id, tool_key),
                    FOREIGN KEY(return_id) REFERENCES returns(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_returns_updated_at
                    ON returns(updated_at DESC);

                CREATE INDEX IF NOT EXISTS idx_documents_return_created
                    ON documents(return_id, created_at DESC);
                """
            )
            conn.execute(
                "INSERT OR IGNORE INTO settings(key, value) VALUES ('language', 'en');"
            )

    def _migrate_plaintext_to_encrypted(self) -> None:
        """Transparently upgrade any legacy plaintext SQLite rows to AES-256-GCM."""
        migrated = False
        with self._connect() as conn:
            ret_rows = conn.execute("SELECT id, input_json FROM returns;").fetchall()
            for r in ret_rows:
                raw_val = str(r["input_json"] or "")
                if raw_val and not self.crypto.is_encrypted_text(raw_val):
                    enc_val = self.crypto.encrypt_text(raw_val, aad=f"returns:{r['id']}:input_json")
                    conn.execute("UPDATE returns SET input_json = ? WHERE id = ?;", (enc_val, r["id"]))
                    migrated = True

            doc_rows = conn.execute("SELECT id, extracted_json FROM documents;").fetchall()
            for d in doc_rows:
                raw_val = str(d["extracted_json"] or "")
                if raw_val and not self.crypto.is_encrypted_text(raw_val):
                    enc_val = self.crypto.encrypt_text(raw_val, aad=f"documents:{d['id']}:extracted_json")
                    conn.execute("UPDATE documents SET extracted_json = ? WHERE id = ?;", (enc_val, d["id"]))
                    migrated = True

            tool_rows = conn.execute("SELECT return_id, tool_key, data_json FROM profile_tools;").fetchall()
            for tr in tool_rows:
                raw_val = str(tr["data_json"] or "")
                if raw_val and not self.crypto.is_encrypted_text(raw_val):
                    enc_val = self.crypto.encrypt_text(
                        raw_val, aad=f"profile_tools:{tr['return_id']}:{tr['tool_key']}"
                    )
                    conn.execute(
                        "UPDATE profile_tools SET data_json = ? WHERE return_id = ? AND tool_key = ?;",
                        (enc_val, tr["return_id"], tr["tool_key"]),
                    )
                    migrated = True

        if migrated:
            try:
                conn = self._connect()
                conn.commit()
                conn.execute("VACUUM;")
            except sqlite3.Error:
                pass

    # --- Settings ---
    def get_setting(self, key: str, default: str = "") -> str:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
            return str(row["value"]) if row else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value;",
                (key, value),
            )

    # --- Returns (Multi-profile) ---
    def list_returns(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, profile_name, tax_year, filing_status, created_at, updated_at FROM returns ORDER BY updated_at DESC;"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_return(self, return_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM returns WHERE id = ?;", (return_id,)).fetchone()
            if not row:
                return None
            raw_input = self.crypto.decrypt_text(row["input_json"], aad=f"returns:{row['id']}:input_json")
            return {
                "id": row["id"],
                "profile_name": row["profile_name"],
                "tax_year": row["tax_year"],
                "filing_status": row["filing_status"],
                "input": json.loads(raw_input),
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
            }

    def create_return(self, inp: Optional[TaxReturnInput] = None, profile_name: Optional[str] = None) -> dict[str, Any]:
        model = inp or TaxReturnInput()
        if profile_name:
            model.profile_name = profile_name
        rid = uuid.uuid4().hex[:12]
        now = _now_iso()
        normalized = model.to_dict()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO returns(id, profile_name, tax_year, filing_status, input_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    rid,
                    model.profile_name,
                    model.tax_year,
                    model.filing_status.value,
                    self.crypto.encrypt_text(json.dumps(normalized), aad=f"returns:{rid}:input_json"),
                    now,
                    now,
                ),
            )
        return {
            "id": rid,
            "profile_name": model.profile_name,
            "tax_year": model.tax_year,
            "filing_status": model.filing_status.value,
            "input": normalized,
            "created_at": now,
            "updated_at": now,
        }

    def save_return_model(self, return_id: str, model: TaxReturnInput) -> dict[str, Any]:
        now = _now_iso()
        normalized = model.to_dict()
        with self._connect() as conn:
            row = conn.execute(
                """
                UPDATE returns
                SET profile_name = ?, tax_year = ?, filing_status = ?, input_json = ?, updated_at = ?
                WHERE id = ?
                RETURNING created_at;
                """,
                (
                    model.profile_name,
                    model.tax_year,
                    model.filing_status.value,
                    self.crypto.encrypt_text(json.dumps(normalized), aad=f"returns:{return_id}:input_json"),
                    now,
                    return_id,
                ),
            ).fetchone()
        if not row:
            raise KeyError(f"Return profile not found: {return_id}")
        return {
            "id": return_id,
            "profile_name": model.profile_name,
            "tax_year": model.tax_year,
            "filing_status": model.filing_status.value,
            "input": normalized,
            "created_at": row["created_at"],
            "updated_at": now,
        }

    def save_return(self, return_id: str, input_dict: dict[str, Any]) -> dict[str, Any]:
        model = TaxReturnInput.from_dict(input_dict)
        return self.save_return_model(return_id, model)

    def delete_return(self, return_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM returns WHERE id = ?;", (return_id,))
        try:
            conn = self._connect()
            conn.commit()
            conn.execute("VACUUM;")
        except sqlite3.Error:
            pass

    def ensure_default_return(self) -> dict[str, Any]:
        existing = self.list_returns()
        if existing:
            return self.get_return(existing[0]["id"])  # type: ignore[return-value]
        return self.create_return(TaxReturnInput(profile_name="2026 Federal Return"))

    # --- Documents ---
    def add_document_record(
        self,
        doc_id: str,
        return_id: str,
        doc_type: str,
        original_filename: str,
        stored_path: str,
        mime_type: str,
        size_bytes: int,
        sha256: str,
        parse_status: str,
        extracted_fields: dict[str, Any],
    ) -> dict[str, Any]:
        now = _now_iso()
        fields_copy = dict(extracted_fields)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO documents(
                    id, return_id, doc_type, original_filename, stored_path,
                    mime_type, size_bytes, sha256, parse_status, extracted_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    doc_id,
                    return_id,
                    doc_type,
                    original_filename,
                    stored_path,
                    mime_type,
                    size_bytes,
                    sha256,
                    parse_status,
                    self.crypto.encrypt_text(json.dumps(fields_copy), aad=f"documents:{doc_id}:extracted_json"),
                    now,
                ),
            )
        return {
            "id": doc_id,
            "return_id": return_id,
            "doc_type": doc_type,
            "original_filename": original_filename,
            "stored_path": stored_path,
            "mime_type": mime_type,
            "size_bytes": size_bytes,
            "sha256": sha256,
            "parse_status": parse_status,
            "extracted_fields": fields_copy,
            "created_at": now,
        }

    def get_document(self, doc_id: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM documents WHERE id = ?;", (doc_id,)).fetchone()
            if not row:
                return None
            out = dict(row)
            raw_ext = self.crypto.decrypt_text(out.pop("extracted_json", "{}"), aad=f"documents:{doc_id}:extracted_json")
            out["extracted_fields"] = json.loads(raw_ext)
            return out

    def list_documents(self, return_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM documents WHERE return_id = ? ORDER BY created_at DESC;",
                (return_id,),
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                raw_ext = self.crypto.decrypt_text(d.pop("extracted_json", "{}"), aad=f"documents:{d['id']}:extracted_json")
                d["extracted_fields"] = json.loads(raw_ext)
                out.append(d)
            return out

    def delete_document(self, doc_id: str) -> Optional[dict[str, Any]]:
        doc = self.get_document(doc_id)
        if not doc:
            return None
        with self._connect() as conn:
            conn.execute("DELETE FROM documents WHERE id = ?;", (doc_id,))
        return doc

    def update_document_type(self, doc_id: str, doc_type: str) -> Optional[dict[str, Any]]:
        with self._connect() as conn:
            conn.execute("UPDATE documents SET doc_type = ? WHERE id = ?;", (doc_type, doc_id))
        return self.get_document(doc_id)

    # --- Encrypted Per-Profile Tools State (Notes, TextoDocx, Adder, Pending Docs) ---
    def get_profile_tools(self, return_id: str) -> dict[str, Any]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT tool_key, data_json FROM profile_tools WHERE return_id = ?;",
                (return_id,),
            ).fetchall()
            out: dict[str, Any] = {}
            for r in rows:
                tk = str(r["tool_key"])
                raw = self.crypto.decrypt_text(str(r["data_json"] or "{}"), aad=f"profile_tools:{return_id}:{tk}")
                try:
                    out[tk] = json.loads(raw)
                except json.JSONDecodeError:
                    out[tk] = None
            return out

    def save_profile_tool(self, return_id: str, tool_key: str, payload: Any) -> None:
        now = _now_iso()
        enc = self.crypto.encrypt_text(
            json.dumps(payload, ensure_ascii=False),
            aad=f"profile_tools:{return_id}:{tool_key}",
        )
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO profile_tools(return_id, tool_key, data_json, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(return_id, tool_key) DO UPDATE SET
                    data_json = excluded.data_json,
                    updated_at = excluded.updated_at;
                """,
                (return_id, tool_key, enc, now),
            )

    def delete_profile_tool(self, return_id: str, tool_key: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM profile_tools WHERE return_id = ? AND tool_key = ?;",
                (return_id, tool_key),
            )
