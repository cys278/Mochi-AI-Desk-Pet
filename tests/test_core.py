import sys, time, tempfile, sqlite3
from datetime import datetime, timedelta
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mochi import timeparse, privacy, report
from mochi.config import DEFAULTS
from mochi.db import DB
from mochi.brain import Brain, rule_category

NOW = datetime(2026, 12, 1, 17, 50)  # Tuesday

def test_timeparse():
    cases = {
        "remind me to call mom in 20 minutes": ("Call mom", NOW + timedelta(minutes=20)),
        "standup tomorrow at 9:30am": ("Standup", datetime(2026,12,2,9,30)),
        "submit the report friday 3pm": ("Submit the report", datetime(2026,12,4,15,0)),
        "dentist on 2026-12-14 at 14:00": ("Dentist", datetime(2026,12,14,14,0)),
        "pay rent at 9am": ("Pay rent", datetime(2026,12,2,9,0)),
        "gym tonight": ("Gym", datetime(2026,12,1,20,0)),
        "review PR tuesday 10am": ("Review PR", datetime(2026,12,8,10,0)),
        "ship v2 next monday": ("Ship v2", datetime(2026,12,7,9,0)),
    }
    for text, (task, due) in cases.items():
        got = timeparse.parse(text, NOW)
        assert got == (task, due), (text, got)
    assert timeparse.parse("write 2 blog posts", NOW) is None

def test_privacy():
    cfg = DEFAULTS
    assert privacy.is_blocked("1Password 8", "", "", cfg)
    assert privacy.is_blocked("Google Chrome", "Chase Online Banking", "", cfg)
    assert not privacy.is_blocked("Code", "main.py", "", cfg)
    r = privacy.redact("card 4111 1111 1111 1111 mail me a@b.com key sk-abcdefghijklmnopqrstu password: hunter2")
    assert "4111" not in r and "a@b.com" not in r and "sk-abc" not in r and "hunter2" not in r, r
    assert rule_category("Google Chrome", "lofi - YouTube", "https://youtube.com", cfg["distracting_keywords"]) == "Distraction"
    assert rule_category("Code", "app.py", "", cfg["distracting_keywords"]) == "Deep work"

def test_brain_local_only():
    try:
        Brain({**DEFAULTS, "ollama_url": "https://evil.example.com"}); assert False
    except ValueError:
        pass

def test_flow():
    from mochi.engine import Scheduler
    d = Path(tempfile.mkdtemp())
    db = DB(d / "t.db")
    cfg = dict(DEFAULTS)
    brain = Brain(cfg)
    day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(hours=9)
    t = day.timestamp()
    for i in range(720):  # 1h of samples
        ts = t + i * 5
        if i < 400:   db.add_sample(ts, 5, "Code", "api.py — myproj", "", "def login(): ...")
        elif i < 500: db.add_sample(ts, 5, "Google Chrome", "lofi - YouTube", "https://youtube.com/x", "music")
        elif i < 520: db.add_sample(ts, 5, "1Password", None, None, None, private=True)
        elif i < 600: db.add_sample(ts, 5, None, None, None, None, idle=True)
        else:         db.add_sample(ts, 5, "Slack", "general", "", "hi team")
    db.add_reminder("Submit report", t + 1800); db.mark_reminder(1, "done")
    db.add_reminder("Email Sam", t + 2000)
    sch = Scheduler(cfg, db, brain, lambda m: None, lambda *a: None, lambda p: None)
    sch.ai_ok = False
    sch.maybe_summarize(force=True)
    acts = db.activities_between(t - 10, t + 99999)
    assert len(acts) >= 6, len(acts)
    assert all(r["ocr"] is None for r in db.samples_between(0, 1e12)), "OCR text must be wiped"
    path = report.generate(db, brain, cfg, d / "reports", day=day, use_ai=False)
    html = path.read_text()
    st = report.compute_stats(db, cfg, day)
    assert 32*60 < st["focus"] <= 34*60, st["focus"]
    assert st["distraction"] == 500, st["distraction"]
    assert st["done"] == ["Submit report"] and "Email Sam" in st["missed"] + st["pending"]
    print(report.stats_as_text(st)[:600]); print(path)
    db.wipe_everything()
    assert not db.q("SELECT * FROM samples")



def test_progress_and_speech():
    from mochi import progress, sounds
    assert progress.level_for(0) == 1 and progress.level_for(30) == 2 and progress.level_for(5000) == 11
    assert progress.progress(45)[2:] == (15, 60)
    assert sounds._speakable("🎯 Focused 1h 05m of 11m") == "Focused 1 hours 05 minutes of 11 minutes"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); print("ok", name)
