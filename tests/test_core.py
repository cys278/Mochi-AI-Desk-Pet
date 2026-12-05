import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from mochi import privacy, report, timeparse
from mochi.brain import Brain, rule_category
from mochi.config import DEFAULTS
from mochi.db import DB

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

def test_focus_sites():
    cfg = DEFAULTS
    f = cfg["focus_keywords"]
    d = cfg["distracting_keywords"]
    assert rule_category("Brave Browser", "New chat - Claude", "https://claude.ai/new", d, f) == "Deep work"
    assert rule_category("ChatGPT", "ChatGPT", "", d, f) == "Deep work"
    assert rule_category("Google Chrome", "Data Analyst | Workday", "https://acme.wd5.myworkdayjobs.com/x", d, f) == "Deep work"
    assert rule_category("Brave Browser", "lofi - YouTube", "https://youtube.com", d, f) == "Distraction"
    assert rule_category("Brave Browser", "Amazon.ca", "https://amazon.ca", d, f) == "Browsing"


def test_brain_local_only():
    import pytest
    with pytest.raises(ValueError):
        Brain({**DEFAULTS, "ollama_url": "https://evil.example.com"})

def test_flow():
    from mochi.engine import Scheduler
    d = Path(tempfile.mkdtemp())
    db = DB(d / "t.db")
    cfg = dict(DEFAULTS)
    brain = Brain(cfg)
    day = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=1) + timedelta(hours=9)
    t = day.timestamp()
    for i in range(720):  # 1h of samples
        ts = t + i * 5
        if i < 400:
            db.add_sample(ts, 5, "Code", "api.py — myproj", "", "def login(): ...")
        elif i < 500:
            db.add_sample(ts, 5, "Google Chrome", "lofi - YouTube", "https://youtube.com/x", "music")
        elif i < 520:
            db.add_sample(ts, 5, "1Password", None, None, None, private=True)
        elif i < 600:
            db.add_sample(ts, 5, None, None, None, None, idle=True)
        else:
            db.add_sample(ts, 5, "Slack", "general", "", "hi team")
    db.add_reminder("Submit report", t + 1800)
    db.mark_reminder(1, "done")
    db.add_reminder("Email Sam", t + 2000)
    sch = Scheduler(cfg, db, brain, lambda m: None, lambda *a: None, lambda p: None)
    sch.ai_ok = False
    sch.maybe_summarize(force=True)
    acts = db.activities_between(t - 10, t + 99999)
    assert len(acts) >= 6, len(acts)
    assert all(r["ocr"] is None for r in db.samples_between(0, 1e12)), "OCR text must be wiped"
    path = report.generate(db, brain, cfg, d / "reports", day=day, use_ai=False)
    assert "Mochi" in path.read_text()
    st = report.compute_stats(db, cfg, day)
    assert 32*60 < st["focus"] <= 34*60, st["focus"]
    assert st["distraction"] == 500, st["distraction"]
    assert st["done"] == ["Submit report"] and "Email Sam" in st["missed"] + st["pending"]
    db.wipe_everything()
    assert not db.q("SELECT * FROM samples")



def test_progress_and_speech():
    from mochi import progress, sounds
    assert progress.level_for(0) == 1 and progress.level_for(30) == 2 and progress.level_for(5000) == 11
    assert progress.progress(45)[2:] == (15, 60)
    assert sounds._speakable("🎯 Focused 1h 05m of 11m") == "Focused 1 hours 05 minutes of 11 minutes"


def test_deadlines():
    from mochi import insights
    cases = {
        "CMPT 410 A2 due Friday 11:59pm": ("CMPT 410 A2", datetime(2026, 12, 4, 23, 59)),
        "deadline: thesis draft dec 14 5pm": ("Thesis draft", datetime(2026, 12, 14, 17, 0)),
        "Final presentation due tomorrow": ("Final presentation", datetime(2026, 12, 2, 23, 59)),
        "lab report is due on dec 20": ("Lab report", datetime(2026, 12, 20, 23, 59)),
        "add deadline essay due in 3 days": ("Essay", NOW + timedelta(days=3)),
        # phrasings from real use
        "MATH 309 final on 20th. Add a deadline": ("MATH 309 final", datetime(2026, 12, 20, 23, 59)),
        "add a deadline for math 309 final on 20th Dec": ("MATH 309 final", datetime(2026, 12, 20, 23, 59)),
        "deadline: 309 HW due tonight": ("309 HW", datetime(2026, 12, 1, 23, 59)),
        "309 HW due tomorrow": ("309 HW", datetime(2026, 12, 2, 23, 59)),
        "lab report due 12/14 5pm": ("Lab report", datetime(2026, 12, 14, 17, 0)),
        "Set a deadline for project proposal by Dec 18th at noon": ("Project proposal", datetime(2026, 12, 18, 12, 0)),
        "deadline for CMPT 272 project: 2026-12-15": ("CMPT 272 project", datetime(2026, 12, 15, 23, 59)),
        "resume due 2nd jan": ("Resume", datetime(2027, 1, 2, 23, 59)),
    }
    for text, want in cases.items():
        got = insights.parse_deadline(text, NOW)
        assert got == want, (text, got)
    assert insights.countdown(NOW.timestamp() + 2 * 86400 + 3 * 3600, NOW.timestamp()) == "2d 3h"
    assert insights.countdown(NOW.timestamp() + 5400, NOW.timestamp()) == "1h 30m"
    assert insights.countdown(NOW.timestamp() - 5, NOW.timestamp()) == "overdue"


def test_jobs():
    from mochi import insights as I
    assert I.job_site("Careers", "https://acme.wd5.myworkdayjobs.com/en-US/x") == "Workday"
    assert I.job_site("Notes", "https://notion.so") is None
    assert I.looks_submitted("Thank you for applying! We'll be in touch.")
    assert I.looks_submitted("Your application has been submitted")
    assert not I.looks_submitted("Apply now for this role")
    assert I.guess_company_role("Job Application for Software Engineer Intern at Shopify",
                                "https://boards.greenhouse.io/shopify/jobs/1") == ("Shopify", "Software Engineer Intern")
    lever = I.guess_company_role("Acme - Backend Developer", "https://jobs.lever.co/acme/1", "Lever")
    assert lever == ("Acme", "Backend Developer")
    assert I.guess_company_role("Data Analyst", "https://boards.greenhouse.io/stripe/jobs/2") == ("Stripe", "Data Analyst")
    assert I.parse_manual_application("applied to Google for SWE intern") == ("Google", "SWE intern")
    assert I.parse_manual_application("I just applied at Shopify - Backend Developer") == ("Shopify", "Backend Developer")
    assert I.parse_manual_application("what did I do today") is None


def test_courses_and_switches():
    from mochi import insights as I
    pre = DEFAULTS["course_prefixes"]
    assert I.find_courses("CMPT 410 A2 - Google Docs | CMPT272 slides | HTTP 404", pre) == ["CMPT 272", "CMPT 410"]
    sc = I.SwitchCounter(600)
    n = 0
    for i in range(40):
        n = sc.add(1000 + i * 5, "Code" if i % 2 else "Brave Browser")
    assert n == 39
    assert sc.add(5000, "Code") <= 1


def test_week_card_and_helpers():
    from mochi import card, insights
    d = Path(tempfile.mkdtemp())
    db = DB(d / "w.db")
    cfg = dict(DEFAULTS)
    base = (datetime.now() - timedelta(days=1)).replace(hour=10, minute=0, second=0, microsecond=0)
    for i in range(1800):  # 2.5h of VS Code on CMPT 410 yesterday
        db.add_sample(base.timestamp() + i * 5, 5, "Code", "a2.py - CMPT410-A2", "", None)
    db.add_activity(base.timestamp(), base.timestamp() + 600, "Writing the A2 solver", "Deep work", "CMPT 410 A2", 4)
    db.add_deadline("CMPT 410 A2", (datetime.now() + timedelta(days=2)).timestamp())
    db.add_job("Shopify", "Backend Intern", "Greenhouse")
    wk = insights.week_summary(db, cfg)
    assert 2.4 * 3600 < wk["focus"] < 2.6 * 3600, wk["focus"]
    assert wk["goal_streak"] == 1 and wk["jobs"] == 1 and wk["courses"][0][0] == "CMPT 410", wk
    p = card.make_card(wk, 150, d, Path("assets/icon.png"))
    assert p.exists() and p.stat().st_size > 20000
    assert "Writing the A2 solver" in insights.standup_fallback(db, cfg)
    assert "CMPT 410 A2 in" in insights.briefing(db, cfg)
    assert "Code" in insights.where_was_i(db, cfg)


def test_task_updates():
    from mochi import insights as I
    items = [("reminder", 1, "submit the quiz of 322", 0), ("deadline", 2, "MATH 309 final", 0),
             ("reminder", 3, "call mom", 0), ("deadline", 4, "lab report", 0)]
    msg = "I have submitted the quiz. Pls remove it from the reminder I mean the quiz of 322"
    assert I.task_intent(msg) == "done"
    assert [x[1] for x in I.match_tasks(msg, items)] == [1]
    assert [x[1] for x in I.match_tasks("done with the 309 final", items)] == [2]
    assert I.task_intent("remove call mom") == "remove" and [x[1] for x in I.match_tasks("remove call mom", items)] == [3]
    assert I.match_tasks("I am done for today", items) == []
    # future plans and negations must not count as finished
    for t in ("I need to finish the lab report by friday", "I haven't submitted the quiz yet",
              "I will finish the lab report tonight", "still working on the lab report"):
        assert I.NOT_DONE.search(t.lower()), t


def test_config_merges_new_defaults():
    import json

    from mochi import config
    d = Path(tempfile.mkdtemp())
    config.APP_DIR, config.CONFIG_PATH = d, d / "config.json"
    old = dict(DEFAULTS)
    old["focus_keywords"] = ["mysite.com", "claude"]          # user removed most defaults, added their own
    old.pop("_defaults_seen", None)
    (d / "config.json").write_text(json.dumps(old))
    cfg = config.load()
    assert "mysite.com" in cfg["focus_keywords"]
    # first run: v8 defaults you removed stay removed, defaults added after v8 arrive
    assert "github.com" not in cfg["focus_keywords"]
    assert "myexperience.sfu.ca" in cfg["focus_keywords"] and ".pdf" in cfg["focus_keywords"]
    # ...but defaults added in a later version ARE added, once
    config.DEFAULTS["focus_keywords"] = config.DEFAULTS["focus_keywords"] + ["newsite.edu"]
    cfg = config.load()
    assert cfg["focus_keywords"][0] == "newsite.edu"
    cfg["focus_keywords"].remove("newsite.edu")
    config.save(cfg)
    assert "newsite.edu" not in config.load()["focus_keywords"]   # you removed it: stays removed
    config.DEFAULTS["focus_keywords"].remove("newsite.edu")


def test_skins():
    from mochi import skins
    for key in skins.ORDER:
        sk = skins.get(key)
        for field in ("label", "describe", "body", "edge", "pout", "sleepy", "pet_lines", "hello"):
            assert sk[field], (key, field)
    assert skins.get("unknown") is skins.SKINS["mochi"]
    assert DEFAULTS["skin"] == "mochi"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
