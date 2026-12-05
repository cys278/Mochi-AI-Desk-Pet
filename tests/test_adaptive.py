"""Adaptive capture: look often while you type, back off while you read, are away, or on low battery."""
import tempfile
from pathlib import Path

from mochi import capture
from mochi.config import DEFAULTS
from mochi.db import DB
from mochi.engine import Watcher


def _watcher(monkeypatch, battery):
    monkeypatch.setattr(capture, "battery", lambda: battery)
    return Watcher(dict(DEFAULTS), DB(Path(tempfile.mkdtemp()) / "a.db"), lambda *a: None, lambda *a: None)


def test_intervals_follow_what_you_are_doing(monkeypatch):
    w = _watcher(monkeypatch, (80, False))
    assert w.choose_interval(2) == ("active", 5.0)
    assert w.choose_interval(45) == ("reading", 15.0)
    assert w.choose_interval(DEFAULTS["idle_threshold_sec"] + 1) == ("away", 30.0)


def test_low_battery_switches_to_saver(monkeypatch):
    w = _watcher(monkeypatch, (15, False))
    assert w.choose_interval(2) == ("saver", 15.0)
    plugged = _watcher(monkeypatch, (15, True))
    assert plugged.choose_interval(2) == ("active", 5.0)


def test_desktop_macs_without_battery(monkeypatch):
    assert _watcher(monkeypatch, None).choose_interval(2) == ("active", 5.0)
