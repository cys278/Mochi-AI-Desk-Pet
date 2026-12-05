"""Field-level encryption for what Mochi saw on screen (window titles, URLs, screen text, summaries).

- Algorithm: Fernet (AES-128-CBC + HMAC-SHA256) from the `cryptography` library.
- Key: a random 32-byte key stored in the macOS Keychain (service "Mochi", account "db-key").
  Outside macOS (tests/CI) it falls back to ~/.mochi/key (mode 0600), or MOCHI_KEY if set.
- Format: "enc1:<token>". Values without the prefix are plaintext from older versions and are
  read as-is, so existing databases keep working and get encrypted as new data arrives.

Threat model (see PRIVACY.md): protects the database file if it's copied off the Mac, synced,
backed up unencrypted or read by another user account. It does not protect against malware
running as you; nothing local can.
"""
from __future__ import annotations

import os
import subprocess
import sys
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken

from . import config

PREFIX = "enc1:"
_SERVICE, _ACCOUNT = "Mochi", "db-key"


def _keychain_get() -> str | None:
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", _SERVICE, "-a", _ACCOUNT, "-w"],
                           capture_output=True, text=True, timeout=5)
        return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else None
    except (OSError, subprocess.SubprocessError):
        return None


def _keychain_set(key: str) -> bool:
    try:
        r = subprocess.run(["security", "add-generic-password", "-s", _SERVICE, "-a", _ACCOUNT, "-w", key, "-U",
                            "-l", "Mochi database key"], capture_output=True, timeout=5)
        return r.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _use_keychain() -> bool:
    return sys.platform == "darwin" and not os.environ.get("MOCHI_KEY") and not os.environ.get("MOCHI_NO_KEYCHAIN")


@lru_cache(maxsize=1)
def _key() -> bytes:
    env = os.environ.get("MOCHI_KEY")
    if env:
        return env.encode()
    if _use_keychain():
        k = _keychain_get()
        if k:
            return k.encode()
        new_key = Fernet.generate_key().decode()
        if _keychain_set(new_key):
            return new_key.encode()
    path = config.APP_DIR / "key"            # fallback: a private key file
    if path.exists():
        return path.read_bytes().strip()
    config.APP_DIR.mkdir(parents=True, exist_ok=True)
    file_key = Fernet.generate_key()
    path.write_bytes(file_key)
    os.chmod(path, 0o600)
    return file_key


@lru_cache(maxsize=1)
def _fernet() -> Fernet:
    return Fernet(_key())


def key_location() -> str:
    if os.environ.get("MOCHI_KEY"):
        return "MOCHI_KEY"
    if _use_keychain() and _keychain_get():
        return "macOS Keychain"
    return "~/.mochi/key"


def enc(value: str | None) -> str | None:
    if value is None or value == "" or value.startswith(PREFIX):
        return value
    return PREFIX + _fernet().encrypt(value.encode("utf-8")).decode("ascii")


def dec(value: str | None) -> str | None:
    if not value or not isinstance(value, str) or not value.startswith(PREFIX):
        return value                          # empty, or plaintext from before encryption
    try:
        return _fernet().decrypt(value[len(PREFIX):].encode("ascii")).decode("utf-8")
    except (InvalidToken, ValueError):
        return "[unreadable]"
