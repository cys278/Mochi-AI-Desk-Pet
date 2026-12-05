"""Test setup: never touch the real Keychain or ~/.mochi."""
import os
import sys
import tempfile
from pathlib import Path

from cryptography.fernet import Fernet

os.environ.setdefault("MOCHI_KEY", Fernet.generate_key().decode())
os.environ.setdefault("MOCHI_NO_KEYCHAIN", "1")
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mochi import config  # noqa: E402

_tmp = Path(tempfile.mkdtemp(prefix="mochi-test-"))
config.APP_DIR = _tmp
config.DB_PATH = _tmp / "mochi.db"
config.CONFIG_PATH = _tmp / "config.json"
config.REPORTS_DIR = _tmp / "reports"
