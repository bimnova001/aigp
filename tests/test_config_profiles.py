import json
from pathlib import Path

from gameplayer.config import (
    ALLOWED_KEYS_DEFAULT,
    AppConfig,
    data_dir,
    load_config,
    save_config,
)
from gameplayer.profiles import (
    BUILTIN_PROFILES,
    DEFAULT_BINDINGS,
    Profile,
    ProfileStore,
)


def test_defaults_pinned():
    c = AppConfig()
    assert c.ollama_url == "http://127.0.0.1:11434"
    assert c.model == "qwen3.5:4b"
    assert c.think is False
    assert c.temperature == 0.2
    assert c.num_ctx == 8192
    assert c.image_width == 1024
    assert c.jpeg_quality == 80
    assert c.grid_overlay is True
    assert c.history_steps == 8
    assert c.image_history == 1
    assert c.max_steps == 300
    assert c.max_job_minutes == 30
    assert c.intent_max_seconds == 15.0
    assert c.look_max_ms == 5000
    assert c.wait_max_seconds == 30.0
    assert c.cycle_min_delay_ms == 300
    assert c.max_actions_per_turn == 4
    assert c.stop_hotkey == "f9"
    assert c.stop_hotkey_enabled is True
    assert c.preview_fps == 5
    assert c.dry_run is False
    assert c.runs_to_keep == 20
    assert c.always_on_top is True
    assert c.compact_mode is False
    assert c.request_timeout_s == 60.0
    assert c.window_geometry == ""
    assert c.compact_geometry == ""

    keys = set(ALLOWED_KEYS_DEFAULT)
    for ch in "abcdefghijklmnopqrstuvwxyz0123456789":
        assert ch in keys
    for k in ("space", "shift", "ctrl", "tab", "enter", "backspace", "esc", "up", "down", "left", "right"):
        assert k in keys
    for forbidden in ("win", "alt", "printscreen"):
        assert forbidden not in keys


def test_roundtrip_and_unknown_keys(tmp_path: Path):
    p = tmp_path / "config.json"
    c = AppConfig(model="other:latest", always_on_top=False, max_steps=12, temperature=0.7)
    save_config(p, c)
    raw = json.loads(p.read_text(encoding="utf-8"))
    raw["some_future_key"] = 123
    p.write_text(json.dumps(raw), encoding="utf-8")
    loaded = load_config(p)
    assert loaded.model == "other:latest"
    assert loaded.always_on_top is False
    assert loaded.max_steps == 12
    assert loaded.temperature == 0.7
    assert loaded.intent_max_seconds == 15.0
    assert not hasattr(loaded, "some_future_key")


def test_corrupt_config_falls_back_to_defaults(tmp_path: Path):
    p = tmp_path / "config.json"
    p.write_text("{not json", encoding="utf-8")
    assert load_config(p) == AppConfig()
    assert load_config(tmp_path / "missing.json") == AppConfig()


def test_profile_roundtrip_and_effective_bindings():
    prof = Profile(id="x", name="X", bindings={"forward": "up"})
    assert prof.effective_bindings()["forward"] == "up"
    assert prof.effective_bindings()["jump"] == DEFAULT_BINDINGS["jump"]
    data = prof.to_dict()
    again = Profile.from_dict(data)
    assert again.id == "x" and again.name == "X"
    assert again.bindings == {"forward": "up"}
    assert again.packs == ["generic"]
    assert again.allow_raw_keys is True


def test_store_seeds_builtins_and_persists_edits(tmp_path: Path):
    store = ProfileStore(tmp_path / "profiles")
    profs = store.load_all()
    ids = {p.id for p in profs}
    assert {"generic", "minecraft"} <= ids
    assert (tmp_path / "profiles" / "generic.json").exists()
    mc = store.get("minecraft")
    assert mc is not None
    assert mc.process_match == "javaw.exe"
    assert "minecraft" in mc.packs and "generic" in mc.packs
    mc.title_contains = "Minecraft*"
    store.save(mc)
    again = ProfileStore(tmp_path / "profiles").get("minecraft")
    assert again.title_contains == "Minecraft*"
    assert {p.id for p in BUILTIN_PROFILES()} == {"generic", "minecraft"}


def test_delete_builtin_refused_user_allowed(tmp_path: Path):
    store = ProfileStore(tmp_path / "profiles")
    store.load_all()
    assert store.delete("generic") is False
    store.save(Profile(id="mine", name="Mine"))
    assert store.delete("mine") is True
    assert store.get("mine") is None


def test_suggest_by_process_and_title(tmp_path: Path):
    store = ProfileStore(tmp_path / "profiles")
    store.load_all()
    assert store.suggest_for_process("javaw.exe", "Minecraft 1.21").id == "minecraft"
    assert store.suggest_for_process("notepad.exe", "Untitled - Notepad") is None
    custom = Profile(id="browser", name="Browser", process_match="chrome.exe", title_contains="chess")
    store.save(custom)
    assert store.suggest_for_process("CHROME.EXE", "Chess Online").id == "browser"
    assert store.suggest_for_process("chrome.exe", "News") is None


def test_data_dir_uses_localappdata(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    d = data_dir()
    assert "AIGamePlayer" in str(d)
    assert str(d).startswith(str(tmp_path))
