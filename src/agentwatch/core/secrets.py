from __future__ import annotations

import base64
import ctypes
import logging
import platform
import subprocess
from ctypes import wintypes
from typing import Any

logger = logging.getLogger(__name__)

DPAPI_PREFIX = "dpapi:"
KEYCHAIN_PREFIX = "keychain:"
KEYCHAIN_SERVICE = "AgentWatch"

# Sensitive fields stored in config.yaml as (section, field_name)
SECRET_FIELDS: tuple[tuple[str, str], ...] = (
    ("dsh_quota", "api_key"),
    ("dsh_quota", "custom_http_header_value"),
    ("notifications", "webhook_url"),
)


def get_secret_storage_backend() -> str:
    sys_name = platform.system()
    if sys_name == "Windows":
        return "windows_dpapi"
    if sys_name == "Darwin":
        return "macos_keychain"
    return "plain"


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_byte))]


def _dpapi_protect(plaintext: str) -> str | None:
    if platform.system() != "Windows":
        return None
    try:
        raw = plaintext.encode("utf-8")
        if not raw:
            return ""
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        out_blob = _DATA_BLOB()
        # CRYPTPROTECT_UI_FORBIDDEN = 0x1
        ok = ctypes.windll.crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "AgentWatchSecret",
            None,
            None,
            None,
            0x01,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            enc = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return DPAPI_PREFIX + base64.b64encode(enc).decode("ascii")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception as exc:
        logger.debug("DPAPI protect skipped: %s", exc)
        return None


def _dpapi_unprotect(token: str) -> str | None:
    if platform.system() != "Windows" or not token.startswith(DPAPI_PREFIX):
        return None
    try:
        enc = base64.b64decode(token[len(DPAPI_PREFIX) :].encode("ascii"))
        buf = ctypes.create_string_buffer(enc, len(enc))
        in_blob = _DATA_BLOB(len(enc), ctypes.cast(buf, ctypes.POINTER(ctypes.c_byte)))
        out_blob = _DATA_BLOB()
        ok = ctypes.windll.crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0x01,
            ctypes.byref(out_blob),
        )
        if not ok:
            return None
        try:
            dec = ctypes.string_at(out_blob.pbData, out_blob.cbData)
            return dec.decode("utf-8")
        finally:
            ctypes.windll.kernel32.LocalFree(out_blob.pbData)
    except Exception as exc:
        logger.warning("DPAPI unprotect failed: %s", exc)
        return ""


def _keychain_set(account: str, secret: str) -> str | None:
    if platform.system() != "Darwin":
        return None
    try:
        res = subprocess.run(
            ["security", "add-generic-password", "-U", "-s", KEYCHAIN_SERVICE, "-a", account, "-w", secret],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0:
            return KEYCHAIN_PREFIX + account
    except Exception as exc:
        logger.debug("macOS Keychain write skipped: %s", exc)
    return None


def _keychain_get(token: str) -> str | None:
    if platform.system() != "Darwin" or not token.startswith(KEYCHAIN_PREFIX):
        return None
    account = token[len(KEYCHAIN_PREFIX) :]
    try:
        res = subprocess.run(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        if res.returncode == 0:
            return res.stdout.rstrip("\r\n")
    except Exception as exc:
        logger.warning("macOS Keychain read failed: %s", exc)
    return ""


def encrypt_secret(value: str, account_key: str) -> str:
    """Protect a non-empty secret with the OS native credential store."""
    if not value:
        return ""
    if value.startswith(DPAPI_PREFIX) or value.startswith(KEYCHAIN_PREFIX):
        return value
    backend = get_secret_storage_backend()
    if backend == "windows_dpapi":
        enc = _dpapi_protect(value)
        if enc is not None:
            return enc
    elif backend == "macos_keychain":
        ref = _keychain_set(account_key, value)
        if ref is not None:
            return ref
    return value


def decrypt_secret(value: str) -> str:
    """Decrypt a DPAPI/Keychain-protected secret back to plaintext in memory."""
    if not value:
        return ""
    if value.startswith(DPAPI_PREFIX):
        dec = _dpapi_unprotect(value)
        return dec if dec is not None else ""
    if value.startswith(KEYCHAIN_PREFIX):
        dec = _keychain_get(value)
        return dec if dec is not None else ""
    return value


def protect_config_dict(cfg_dict: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of cfg_dict with sensitive credential fields encrypted for disk persistence."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in cfg_dict.items()}
    for section, field in SECRET_FIELDS:
        sec = out.get(section)
        if isinstance(sec, dict) and isinstance(sec.get(field), str) and sec[field]:
            sec = dict(sec)
            sec[field] = encrypt_secret(sec[field], f"{section}.{field}")
            out[section] = sec
    return out


def unprotect_config_dict(cfg_dict: dict[str, Any]) -> dict[str, Any]:
    """Return a copy of cfg_dict with DPAPI/Keychain fields decrypted for in-memory use."""
    out = {k: (dict(v) if isinstance(v, dict) else v) for k, v in cfg_dict.items()}
    for section, field in SECRET_FIELDS:
        sec = out.get(section)
        if isinstance(sec, dict) and isinstance(sec.get(field), str) and sec[field]:
            sec = dict(sec)
            sec[field] = decrypt_secret(sec[field])
            out[section] = sec
    return out
