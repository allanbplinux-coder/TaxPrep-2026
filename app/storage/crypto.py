"""Local at-rest encryption using Windows CNG (AES-256-GCM) and Windows DPAPI.

Zero external dependencies: relies exclusively on Windows-native FIPS-validated
``bcrypt.dll`` (AES-256-GCM authenticated encryption) and ``crypt32.dll``
(``CryptProtectData`` / ``CryptUnprotectData`` bound to the current Windows user).
"""
from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes as wt
import os
import threading
from pathlib import Path
from typing import Optional

from app.config import get_app_data_dir

TEXT_PREFIX = "TXPENC1:"
VAULT_MAGIC = b"TXPVLT1\x00"
KEY_FILENAME = "master.key.dpapi"
_DPAPI_ENTROPY = b"BastidasTaxPrepLocal:MasterKey:v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01
_GCM_NONCE_LEN = 12
_GCM_TAG_LEN = 16


# --- Win32 DPAPI bindings (crypt32.dll + kernel32.dll) ---
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", wt.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


class _BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wt.ULONG),
        ("dwInfoVersion", wt.ULONG),
        ("pbNonce", ctypes.c_void_p),
        ("cbNonce", wt.ULONG),
        ("pbAuthData", ctypes.c_void_p),
        ("cbAuthData", wt.ULONG),
        ("pbTag", ctypes.c_void_p),
        ("cbTag", wt.ULONG),
        ("pbMacContext", ctypes.c_void_p),
        ("cbMacContext", wt.ULONG),
        ("cbAAD", wt.ULONG),
        ("cbData", ctypes.c_uint64),
        ("dwFlags", wt.ULONG),
    ]


_win_init_lock = threading.Lock()
_win_ready = False
_crypt32 = None
_kernel32 = None
_bcrypt = None


def _ensure_win_apis() -> None:
    global _win_ready, _crypt32, _kernel32, _bcrypt
    if _win_ready:
        return
    with _win_init_lock:
        if _win_ready:
            return
        if os.name != "nt":
            raise RuntimeError("LocalCrypto requires Windows DPAPI/CNG (os.name == 'nt').")

        c32 = ctypes.WinDLL("crypt32", use_last_error=True)
        c32.CryptProtectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            wt.LPCWSTR,
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        c32.CryptProtectData.restype = wt.BOOL

        c32.CryptUnprotectData.argtypes = [
            ctypes.POINTER(_DATA_BLOB),
            ctypes.POINTER(wt.LPWSTR),
            ctypes.POINTER(_DATA_BLOB),
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.DWORD,
            ctypes.POINTER(_DATA_BLOB),
        ]
        c32.CryptUnprotectData.restype = wt.BOOL

        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.LocalFree.argtypes = [ctypes.c_void_p]
        k32.LocalFree.restype = ctypes.c_void_p

        bc = ctypes.WinDLL("bcrypt")
        bc.BCryptOpenAlgorithmProvider.argtypes = [
            ctypes.POINTER(ctypes.c_void_p),
            wt.LPCWSTR,
            wt.LPCWSTR,
            wt.ULONG,
        ]
        bc.BCryptOpenAlgorithmProvider.restype = wt.LONG

        bc.BCryptSetProperty.argtypes = [
            ctypes.c_void_p,
            wt.LPCWSTR,
            ctypes.c_void_p,
            wt.ULONG,
            wt.ULONG,
        ]
        bc.BCryptSetProperty.restype = wt.LONG

        bc.BCryptGenerateSymmetricKey.argtypes = [
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.c_void_p,
            wt.ULONG,
            wt.ULONG,
        ]
        bc.BCryptGenerateSymmetricKey.restype = wt.LONG

        bc.BCryptEncrypt.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.POINTER(wt.ULONG),
            wt.ULONG,
        ]
        bc.BCryptEncrypt.restype = wt.LONG

        bc.BCryptDecrypt.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.c_void_p,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.c_void_p,
            wt.ULONG,
            ctypes.POINTER(wt.ULONG),
            wt.ULONG,
        ]
        bc.BCryptDecrypt.restype = wt.LONG

        bc.BCryptDestroyKey.argtypes = [ctypes.c_void_p]
        bc.BCryptDestroyKey.restype = wt.LONG

        bc.BCryptCloseAlgorithmProvider.argtypes = [ctypes.c_void_p, wt.ULONG]
        bc.BCryptCloseAlgorithmProvider.restype = wt.LONG

        _crypt32 = c32
        _kernel32 = k32
        _bcrypt = bc
        _win_ready = True


def dpapi_protect(raw_key: bytes, description: str = "TaxPrep2026-LocalMasterKey") -> bytes:
    """Wrap bytes with Windows DPAPI bound to the current Windows user account."""
    _ensure_win_apis()
    in_buf = ctypes.create_string_buffer(raw_key, len(raw_key))
    in_blob = _DATA_BLOB(len(raw_key), in_buf)
    ent_buf = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
    ent_blob = _DATA_BLOB(len(_DPAPI_ENTROPY), ent_buf)
    out_blob = _DATA_BLOB()
    ok = _crypt32.CryptProtectData(
        ctypes.byref(in_blob),
        description,
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, f"Windows DPAPI CryptProtectData failed (code {err})")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        _kernel32.LocalFree(out_blob.pbData)


def dpapi_unprotect(protected_blob: bytes) -> bytes:
    """Unwrap bytes previously protected with Windows DPAPI for the current user."""
    _ensure_win_apis()
    in_buf = ctypes.create_string_buffer(protected_blob, len(protected_blob))
    in_blob = _DATA_BLOB(len(protected_blob), in_buf)
    ent_buf = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
    ent_blob = _DATA_BLOB(len(_DPAPI_ENTROPY), ent_buf)
    out_blob = _DATA_BLOB()
    ok = _crypt32.CryptUnprotectData(
        ctypes.byref(in_blob),
        None,
        ctypes.byref(ent_blob),
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(out_blob),
    )
    if not ok:
        err = ctypes.get_last_error()
        raise OSError(err, f"Windows DPAPI CryptUnprotectData failed (code {err})")
    try:
        return ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        _kernel32.LocalFree(out_blob.pbData)


def _bcrypt_aes_gcm(
    key: bytes,
    nonce: bytes,
    data: bytes,
    aad: bytes,
    encrypt: bool,
    tag_in: bytes = b"",
) -> tuple[bytes, bytes]:
    _ensure_win_apis()
    if len(key) != 32:
        raise ValueError("AES-256-GCM requires a 32-byte key.")
    if len(nonce) != _GCM_NONCE_LEN:
        raise ValueError("AES-256-GCM requires a 12-byte nonce.")
    if not encrypt and len(tag_in) != _GCM_TAG_LEN:
        raise ValueError("AES-256-GCM decryption requires a 16-byte auth tag.")

    h_alg = ctypes.c_void_p()
    st = _bcrypt.BCryptOpenAlgorithmProvider(ctypes.byref(h_alg), "AES", None, 0)
    if st != 0:
        raise RuntimeError(f"BCryptOpenAlgorithmProvider failed: 0x{st & 0xFFFFFFFF:08X}")
    try:
        mode_bytes = "ChainingModeGCM".encode("utf-16-le") + b"\x00\x00"
        mode_buf = ctypes.create_string_buffer(mode_bytes, len(mode_bytes))
        st = _bcrypt.BCryptSetProperty(h_alg, "ChainingMode", mode_buf, len(mode_bytes), 0)
        if st != 0:
            raise RuntimeError(f"BCryptSetProperty(GCM) failed: 0x{st & 0xFFFFFFFF:08X}")

        h_key = ctypes.c_void_p()
        key_buf = ctypes.create_string_buffer(key, len(key))
        st = _bcrypt.BCryptGenerateSymmetricKey(h_alg, ctypes.byref(h_key), None, 0, key_buf, len(key), 0)
        if st != 0:
            raise RuntimeError(f"BCryptGenerateSymmetricKey failed: 0x{st & 0xFFFFFFFF:08X}")
        try:
            nonce_buf = ctypes.create_string_buffer(nonce, len(nonce))
            aad_buf = ctypes.create_string_buffer(aad, len(aad)) if aad else None
            tag_buf = (
                ctypes.create_string_buffer(tag_in, _GCM_TAG_LEN)
                if not encrypt
                else ctypes.create_string_buffer(_GCM_TAG_LEN)
            )
            auth_info = _BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO()
            auth_info.cbSize = ctypes.sizeof(_BCRYPT_AUTHENTICATED_CIPHER_MODE_INFO)
            auth_info.dwInfoVersion = 1
            auth_info.pbNonce = ctypes.addressof(nonce_buf)
            auth_info.cbNonce = len(nonce)
            if aad_buf is not None:
                auth_info.pbAuthData = ctypes.addressof(aad_buf)
                auth_info.cbAuthData = len(aad)
            auth_info.pbTag = ctypes.addressof(tag_buf)
            auth_info.cbTag = _GCM_TAG_LEN

            in_len = len(data)
            in_buf = ctypes.create_string_buffer(data, max(1, in_len))
            out_buf = ctypes.create_string_buffer(max(1, in_len))
            out_len = wt.ULONG(0)
            fn = _bcrypt.BCryptEncrypt if encrypt else _bcrypt.BCryptDecrypt
            st = fn(
                h_key,
                in_buf,
                in_len,
                ctypes.byref(auth_info),
                None,
                0,
                out_buf,
                in_len,
                ctypes.byref(out_len),
                0,
            )
            if st != 0:
                raise ValueError(f"AES-256-GCM {'encrypt' if encrypt else 'decrypt'} failed: 0x{st & 0xFFFFFFFF:08X}")
            return out_buf.raw[: out_len.value], tag_buf.raw
        finally:
            _bcrypt.BCryptDestroyKey(h_key)
    finally:
        _bcrypt.BCryptCloseAlgorithmProvider(h_alg, 0)


def aes_256_gcm_encrypt(key: bytes, nonce: bytes, plaintext: bytes, aad: bytes = b"") -> tuple[bytes, bytes]:
    """Encrypt bytes with AES-256-GCM; returns ``(ciphertext, tag_16)``."""
    return _bcrypt_aes_gcm(key, nonce, plaintext, aad, encrypt=True)


def aes_256_gcm_decrypt(key: bytes, nonce: bytes, ciphertext: bytes, tag: bytes, aad: bytes = b"") -> bytes:
    """Decrypt and authenticate AES-256-GCM bytes; raises ``ValueError`` if tampered."""
    pt, _ = _bcrypt_aes_gcm(key, nonce, ciphertext, aad, encrypt=False, tag_in=tag)
    return pt


class LocalCrypto:
    """Per-directory DPAPI-protected AES-256-GCM encryption manager."""

    def __init__(self, key_dir: Path) -> None:
        self.key_dir = Path(key_dir)
        self.key_path = self.key_dir / KEY_FILENAME
        self._lock = threading.Lock()
        self._key: Optional[bytes] = None

    def _get_master_key(self) -> bytes:
        if self._key is not None:
            return self._key
        with self._lock:
            if self._key is not None:
                return self._key
            self.key_dir.mkdir(parents=True, exist_ok=True)
            if self.key_path.exists():
                protected = self.key_path.read_bytes()
                raw = dpapi_unprotect(protected)
                if len(raw) != 32:
                    raise ValueError("Stored master encryption key has invalid length.")
                self._key = raw
                return self._key

            raw = os.urandom(32)
            protected = dpapi_protect(raw)
            tmp = self.key_path.with_suffix(".dpapi.tmp")
            tmp.write_bytes(protected)
            os.replace(tmp, self.key_path)
            self._key = raw
            return self._key

    @staticmethod
    def is_encrypted_text(value: str) -> bool:
        return isinstance(value, str) and value.startswith(TEXT_PREFIX)

    @staticmethod
    def is_encrypted_bytes(blob: bytes) -> bool:
        return isinstance(blob, (bytes, bytearray)) and bytes(blob).startswith(VAULT_MAGIC)

    def encrypt_text(self, plaintext: str, aad: str = "") -> str:
        key = self._get_master_key()
        nonce = os.urandom(_GCM_NONCE_LEN)
        ct, tag = aes_256_gcm_encrypt(key, nonce, plaintext.encode("utf-8"), aad.encode("utf-8"))
        return TEXT_PREFIX + base64.b64encode(nonce + tag + ct).decode("ascii")

    def decrypt_text(self, token: str, aad: str = "") -> str:
        if not self.is_encrypted_text(token):
            return token
        raw = base64.b64decode(token[len(TEXT_PREFIX) :].encode("ascii"))
        if len(raw) < _GCM_NONCE_LEN + _GCM_TAG_LEN:
            raise ValueError("Corrupted encrypted text envelope.")
        nonce = raw[:_GCM_NONCE_LEN]
        tag = raw[_GCM_NONCE_LEN : _GCM_NONCE_LEN + _GCM_TAG_LEN]
        ct = raw[_GCM_NONCE_LEN + _GCM_TAG_LEN :]
        pt = aes_256_gcm_decrypt(self._get_master_key(), nonce, ct, tag, aad.encode("utf-8"))
        return pt.decode("utf-8")

    def encrypt_bytes(self, plaintext: bytes, aad: bytes = b"TaxPrepVault:v1") -> bytes:
        key = self._get_master_key()
        nonce = os.urandom(_GCM_NONCE_LEN)
        ct, tag = aes_256_gcm_encrypt(key, nonce, plaintext, aad)
        return VAULT_MAGIC + nonce + tag + ct

    def decrypt_bytes(self, blob: bytes, aad: bytes = b"TaxPrepVault:v1") -> bytes:
        if not self.is_encrypted_bytes(blob):
            return blob
        header_end = len(VAULT_MAGIC)
        if len(blob) < header_end + _GCM_NONCE_LEN + _GCM_TAG_LEN:
            raise ValueError("Corrupted encrypted vault file.")
        nonce = blob[header_end : header_end + _GCM_NONCE_LEN]
        tag = blob[header_end + _GCM_NONCE_LEN : header_end + _GCM_NONCE_LEN + _GCM_TAG_LEN]
        ct = blob[header_end + _GCM_NONCE_LEN + _GCM_TAG_LEN :]
        return aes_256_gcm_decrypt(self._get_master_key(), nonce, ct, tag, aad)


_cache_lock = threading.Lock()
_crypto_cache: dict[str, LocalCrypto] = {}


def get_crypto(key_dir: Optional[Path] = None) -> LocalCrypto:
    """Return a cached ``LocalCrypto`` instance bound to ``key_dir`` (defaults to app data dir)."""
    target = (Path(key_dir) if key_dir is not None else get_app_data_dir()).resolve()
    key_str = str(target).lower()
    with _cache_lock:
        inst = _crypto_cache.get(key_str)
        if inst is None:
            inst = LocalCrypto(target)
            _crypto_cache[key_str] = inst
        return inst
