"""mochi doctor: each check reports problems with a concrete fix."""
import json

from mochi import config, doctor


def test_report_runs_everywhere_and_formats():
    checks = doctor.run_all(inside_app=False)
    names = {c.name for c in checks}
    assert {"Settings", "Database", "Data privacy", "Encryption"} & names
    text = doctor.format_report(checks)
    assert text.strip().splitlines()[-1].startswith(("All good", "0 problem", "1 problem", "2 problem")) or "problem" in text


def test_broken_settings_file_is_explained(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    (tmp_path / "config.json").write_text('{"focus_keywords": ["a" "b"]\\n}')
    bad = [c for c in doctor.check_data() if c.name == "Settings"][0]
    assert bad.status == doctor.FAIL and "line" in bad.detail and "comma" in bad.fix


def test_valid_settings_pass(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "CONFIG_PATH", tmp_path / "config.json")
    (tmp_path / "config.json").write_text(json.dumps(config.DEFAULTS))
    ok = [c for c in doctor.check_data() if c.name == "Settings"][0]
    assert ok.status == doctor.OK


def test_ollama_down_is_a_warning_not_a_failure():
    checks = doctor.check_ollama({**config.DEFAULTS, "ollama_url": "http://127.0.0.1:9"})
    assert checks[0].status == doctor.WARN and "ollama" in checks[0].fix.lower()


def test_anaconda_is_detected(monkeypatch):
    monkeypatch.setenv("CONDA_PREFIX", "/opt/anaconda3")
    c = doctor.check_python()
    assert c.status == doctor.WARN and "conda deactivate" in c.fix
