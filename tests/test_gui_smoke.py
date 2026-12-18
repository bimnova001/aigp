"""GUI smoke tests (offscreen PySide6): construction, pins, compact mode, events."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication

from gameplayer.config import load_config
from gameplayer.gui.main_window import MainWindow
from gameplayer.models import ActiveIntentInfo
from tests.fakes import make_frame_image


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture
def window(qapp, tmp_path):
    win = MainWindow(data_dir=tmp_path)
    # Do not let the delayed capability check hit a real Ollama server during
    # unrelated GUI tests (dedicated tests call refresh_models explicitly).
    win._caps_timer.stop()
    yield win
    try:
        win._cleanup_job()
        win.close()
    except Exception:
        pass


def test_window_constructs_offline_with_builtin_profiles(window, tmp_path):
    names = [window.profile_combo.itemData(i) for i in range(window.profile_combo.count())]
    assert "generic" in names
    assert "minecraft" in names
    assert window.start_btn.isEnabled() is False
    assert window.goal_edit.text() == ""
    assert window.windowTitle() == "AI Game Player"
    assert (tmp_path / "profiles" / "generic.json").exists()
    assert (tmp_path / "profiles" / "minecraft.json").exists()
    # selecting minecraft loads its bindings and extra prompt into the form
    idx = window.profile_combo.findData("minecraft")
    window.profile_combo.setCurrentIndex(idx)
    assert window.prof_id_edit.text() == "minecraft"
    assert window.binding_edits["forward"].text() == "w"
    assert window.binding_edits["attack"].text() == "mouse_left"
    assert "Minecraft" in window.prompt_extra_edit.toPlainText()
    assert "minecraft" in [name for name, cb in window.pack_checks.items() if cb.isChecked()]
    window.close()


def test_always_on_top_flag_follows_config(window, tmp_path):
    assert window.cfg.always_on_top is True
    assert window.pin_btn.isChecked() is True
    assert bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) is True

    window.pin_btn.setChecked(False)
    assert bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) is False
    cfg = load_config(tmp_path / "config.json")
    assert cfg.always_on_top is False
    assert window.always_on_top_check.isChecked() is False

    window.always_on_top_check.setChecked(True)
    assert window.pin_btn.isChecked() is True
    assert bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) is True
    assert load_config(tmp_path / "config.json").always_on_top is True
    window.close()


def test_compact_mode_hides_panels_and_restores(window, qapp, tmp_path):
    window.show()
    qapp.processEvents()
    assert window.tabs.isVisible() is True
    assert window._compact_bar.isVisible() is False
    assert window.window_gallery_box.isVisible() is True

    window._set_compact(True)
    qapp.processEvents()
    assert window.tabs.isVisible() is False or window.tabs.isHidden() is True
    assert window.step_log.isVisible() is False or window.step_log.isHidden() is True
    assert window.intent_panel.isVisible() is False or window.intent_panel.isHidden() is True
    assert window.window_gallery_box.isHidden() is True
    assert window._compact_bar.isVisible() is True
    assert window._compact_bar.isHidden() is False
    # compact forces always-on-top
    assert bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint) is True
    cfg = load_config(tmp_path / "config.json")
    assert cfg.compact_mode is True

    window._set_compact(False)
    qapp.processEvents()
    assert window.tabs.isVisible() is True
    assert window.step_log.isVisible() is True
    assert window.intent_panel.isVisible() is True
    assert window.window_gallery_box.isVisible() is True
    assert window._compact_bar.isVisible() is False
    assert load_config(tmp_path / "config.json").compact_mode is False
    window.close()


def test_step_log_and_intent_chips_update_from_events(window):
    image = make_frame_image()
    window._on_event("frame", {"image": image, "step": 1})
    assert 1 in window._step_frames
    assert window.preview.has_frame() is True

    window._on_event("model_text", {"step": 1, "text": "I will look around", "duration_ms": 120.0})
    assert "look around" in window.model_text_label.text()

    window._on_event("tool", {"step": 1, "name": "look", "args": {"dx": -180, "dy": 0}, "result": {"ok": True}})
    window._on_event("tool", {"step": 1, "name": "jump", "args": {}, "result": {"ok": False, "error": "busy"}})
    assert window.step_log.count() == 2
    entries = window.step_log.entries()
    assert entries[0]["name"] == "look"
    assert entries[0]["result"]["ok"] is True
    assert entries[1]["name"] == "jump"
    assert entries[1]["result"]["ok"] is False
    assert "look around" in entries[0]["model_text"]

    intents = [
        ActiveIntentInfo(channel="move", tool="move", args={"direction": "forward"}, age_s=3.2, cap_remaining_s=11.8),
        ActiveIntentInfo(channel="attack", tool="attack", args={}, age_s=1.1, cap_remaining_s=None),
    ]
    window.intent_chips.set_intents(intents)
    texts = window.intent_chips.texts()
    assert window.intent_chips.chip_count() == 2
    assert "move(forward)" in texts[0] and "3.2" in texts[0] and "12" in texts[0]
    assert "attack()" in texts[1]
    window.intent_chips.set_intents([])
    assert window.intent_chips.chip_count() == 0
    assert "ไม่มี action" in window.intent_chips.texts()[0]

    window._on_event("banner", {"kind": "warn", "text": "ระวัง"})
    assert window.banner.isHidden() is False
    assert window.banner.kind() == "warn"
    window.banner.clear_banner()
    assert window.banner.isHidden() is True


def test_local_url_lists_windows_smoke(window):
    window.refresh_windows()
    assert window.window_combo.count() >= 0
    window.close()


def test_tick_renders_active_intents_into_chips_and_compact_label(window):
    intents = [
        ActiveIntentInfo(
            channel="move",
            tool="move",
            args={"direction": "forward"},
            age_s=2.5,
            cap_remaining_s=12.5,
        )
    ]

    class FakeOrch:
        def snapshot(self):
            return {
                "state": "running",
                "pause_reason": None,
                "pause_message": "",
                "steps": 3,
                "max_steps": 300,
                "active_elapsed": 4.2,
                "model_busy": False,
                "goal": "walk",
                "pending_question": None,
                "last_message": "",
            }

        def active_intents(self):
            return intents

    window._orch = FakeOrch()
    try:
        window._on_tick()
        assert "move(forward)" in window.compact_chips_label.text()
        assert window.intent_chips.chip_count() == 1
        assert window.steps_label.text().startswith("ก้าว 3/")
    finally:
        window._orch = None


def test_profile_edits_are_saved_and_duplicated(window, tmp_path):
    idx = window.profile_combo.findData("generic")
    window.profile_combo.setCurrentIndex(idx)
    window.prof_name_edit.setText("ทดสอบ")
    assert load_config  # keep import used
    import json

    saved = json.loads((tmp_path / "profiles" / "generic.json").read_text(encoding="utf-8"))
    assert saved["name"] == "ทดสอบ"
    window._on_duplicate_profile()
    ids = [window.profile_combo.itemData(i) for i in range(window.profile_combo.count())]
    assert "generic_copy" in ids
    window.close()


def test_advanced_json_apply_updates_profile(window, tmp_path):
    idx = window.profile_combo.findData("generic")
    window.profile_combo.setCurrentIndex(idx)
    window.advanced_edit.setPlainText('{"id": "ignored", "name": "From JSON", "packs": ["generic"], "bindings": {"jump": "space"}}')
    window._on_apply_json()
    assert window.prof_name_edit.text() == "From JSON"
    assert "generic" in [window.profile_combo.itemData(i) for i in range(window.profile_combo.count())]
    window.close()


def test_refresh_models_enables_start_only_for_vision_tools_model(window):
    from gameplayer.models import WindowInfo
    from tests.fake_ollama import FakeOllamaServer

    server = FakeOllamaServer()
    server.models = [
        {"name": "textonly:latest", "model": "textonly:latest"},
        {"name": "vlm:latest", "model": "vlm:latest"},
    ]
    server.show_caps = {
        "textonly:latest": ["completion"],
        "vlm:latest": ["completion", "vision", "tools"],
    }
    try:
        window.ollama_url_edit.setText(server.base_url)
        window.cfg.ollama_url = server.base_url
        window._model_name = "vlm:latest"
        window.refresh_models()
        labels = [window.model_combo.itemText(i) for i in range(window.model_combo.count())]
        assert "vlm:latest" in labels
        assert "textonly:latest (ไม่มี vision/tools)" in labels
        assert window._ollama_ok is True
        assert window._model_ok is True
        assert "✓" in window.ollama_label.text()

        window._windows = [WindowInfo(hwnd=1234, title="Game", process="game.exe")]
        window.window_combo.blockSignals(True)
        window.window_combo.clear()
        window.window_combo.addItem("Game — game.exe", 1234)
        window.window_combo.setCurrentIndex(0)
        window.window_combo.blockSignals(False)
        window.goal_edit.setText("walk forward")
        assert window.start_btn.isEnabled() is True

        # choosing a model without vision/tools disables start
        window.model_combo.setCurrentIndex(window.model_combo.findData("textonly:latest"))
        assert window._model_ok is False
        assert window.start_btn.isEnabled() is False
        window.model_combo.setCurrentIndex(window.model_combo.findData("vlm:latest"))
        assert window._model_ok is True
        assert window.start_btn.isEnabled() is True

        # empty goal disables start
        window.goal_edit.setText("")
        assert window.start_btn.isEnabled() is False
        window.goal_edit.setText("walk forward")
    finally:
        server.close()

    # unreachable Ollama: graceful failure, start disabled
    window.ollama_url_edit.setText("http://127.0.0.1:9")
    window.cfg.ollama_url = "http://127.0.0.1:9"
    window.refresh_models()
    assert window._ollama_ok is False
    assert window._model_ok is False
    assert "✗" in window.ollama_label.text()
    assert window.start_btn.isEnabled() is False
    window.close()


def test_start_flow_countdown_can_be_cancelled(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from gameplayer.models import WindowInfo

    answers = [QMessageBox.StandardButton.No]
    asked: list[str] = []

    def fake_question(parent, title, text, *args, **kwargs):
        asked.append(text)
        return answers[0]

    monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))

    window._model_ok = True
    window._windows = []
    window._on_start()
    # no window selected → warned, no countdown, no risk dialog
    assert window._countdown_left == 0
    assert window.banner.kind() == "warn"
    assert asked == []

    window._windows = [WindowInfo(hwnd=4321, title="Game", process="game.exe")]
    window.window_combo.blockSignals(True)
    window.window_combo.clear()
    window.window_combo.addItem("Game — game.exe", 4321)
    window.window_combo.setCurrentIndex(0)
    window.window_combo.blockSignals(False)
    window.goal_edit.setText("walk forward")

    # declining the online/raw-key risk confirmation does not start
    window._on_start()
    assert len(asked) == 1
    assert "anti-cheat" in asked[0]
    assert window._countdown_left == 0
    assert window._pending_start is None

    # accepting starts the 3-2-1 countdown, which can be cancelled
    answers[0] = QMessageBox.StandardButton.Yes
    window._on_start()
    assert len(asked) == 2
    assert window._countdown_left == 3
    assert window._pending_start is not None
    assert window.goal_edit.isEnabled() is False
    window._on_countdown_tick()
    assert window._countdown_left == 2
    window._on_cancel_clicked()
    assert window._countdown_left == 0
    assert window._pending_start is None
    assert window.goal_edit.isEnabled() is True
    window.close()


def test_process_picker_is_searchable_and_fills_from_selected_window(window):
    from PySide6.QtCore import Qt

    from gameplayer.models import WindowInfo

    combo = window.prof_process_combo
    assert combo.isEditable() is True
    completer = combo.completer()
    assert completer is not None
    assert completer.caseSensitivity() == Qt.CaseSensitivity.CaseInsensitive
    assert completer.filterMode() == Qt.MatchFlag.MatchContains

    window._windows = [WindowInfo(hwnd=777, title="Game", process="game.exe")]
    window.window_combo.blockSignals(True)
    window.window_combo.clear()
    window.window_combo.addItem("Game - game.exe", 777)
    window.window_combo.setCurrentIndex(0)
    window.window_combo.blockSignals(False)
    window._on_fill_process_from_window()
    assert combo.currentText() == "game.exe"
    assert window.banner.kind() == "success"

    # typing a process name is saved into the profile like before
    combo.setEditText("custom.exe")
    assert window._current_profile().process_match == "custom.exe"
    window.close()


def test_start_confirms_when_profile_process_differs_from_target_window(window, monkeypatch):
    from PySide6.QtWidgets import QMessageBox

    from gameplayer.models import WindowInfo

    asked: list[str] = []
    answers = [QMessageBox.StandardButton.No]

    def fake_question(parent, title, text, *args, **kwargs):
        asked.append(text)
        return answers[0]

    monkeypatch.setattr(QMessageBox, "question", staticmethod(fake_question))
    window._model_ok = True
    window._windows = [WindowInfo(hwnd=99, title="Explorer", process="explorer.exe")]
    window.window_combo.blockSignals(True)
    window.window_combo.clear()
    window.window_combo.addItem("Explorer - explorer.exe", 99)
    window.window_combo.setCurrentIndex(0)
    window.window_combo.blockSignals(False)
    window.goal_edit.setText("open notepad")
    window.prof_process_combo.setEditText("notepad.exe")

    window._on_start()
    assert len(asked) == 1 and "notepad.exe" in asked[0] and "explorer.exe" in asked[0]
    assert window._countdown_left == 0

    answers[0] = QMessageBox.StandardButton.Yes
    window._on_start()
    # mismatch accepted -> the raw-key risk dialog is next
    assert len(asked) == 3
    assert window._countdown_left == 3
    window._on_cancel_clicked()
    window.close()


def test_launch_job_restores_focus_before_starting(window, monkeypatch, tmp_path):
    import gameplayer.gui.job_ui as jobmod
    from gameplayer.config import AppConfig
    from gameplayer.profiles import Profile

    calls: list[tuple[str, object]] = []

    class FakeForeground:
        def restore(self, hwnd):
            calls.append(("restore", hwnd))
            return True

        def check(self, hwnd):
            return True

        def exists(self, hwnd):
            return True

    class FakeOrch:
        def __init__(self, **kwargs):
            self.kwargs = kwargs

        def start(self):
            calls.append(("orch_start", None))

        def start_job(self, goal):
            calls.append(("start_job", goal))
            return True

        def shutdown(self):
            calls.append(("shutdown", None))

    class FakeCapture:
        kind = "wgc"

        def close(self):
            pass

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(jobmod, "RealForeground", FakeForeground)
    monkeypatch.setattr(jobmod, "Orchestrator", FakeOrch)
    monkeypatch.setattr(jobmod, "make_capture", lambda hwnd: FakeCapture())
    monkeypatch.setattr(jobmod, "OllamaClient", FakeClient)

    pending = {
        "goal": "test",
        "hwnd": 1234,
        "title": "Game",
        "profile": Profile(id="p", name="P"),
        "config": AppConfig(dry_run=True, stop_hotkey_enabled=False),
    }
    window._launch_job(pending)
    names = [name for name, _ in calls]
    assert names.index("restore") < names.index("orch_start") < names.index("start_job")
    assert ("restore", 1234) in calls
    window._cleanup_job()
    window.close()


def test_window_gallery_lists_windows_with_previews(window, qapp, monkeypatch):
    import time

    from gameplayer.gui import profiles_ui
    from gameplayer.models import WindowInfo
    from tests.fakes import make_frame_image

    wins = [
        WindowInfo(hwnd=11, title="Notepad A", process="notepad.exe"),
        WindowInfo(hwnd=22, title="Game B", process="game.exe"),
    ]
    monkeypatch.setattr(profiles_ui, "list_windows", lambda exclude_pid=None: wins)
    monkeypatch.setattr(
        profiles_ui, "grab_window_thumbnail",
        lambda hwnd, max_size=(160, 90): make_frame_image(),
    )
    window.refresh_windows()
    gallery = window.window_gallery
    assert gallery.count() == 2
    assert [w.hwnd for w in gallery.windows()] == [11, 22]
    # thumbnails are fetched in the background; pump events until they arrive
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and (
        gallery.thumbnail(11) is None or gallery.thumbnail(22) is None
    ):
        qapp.processEvents()
        time.sleep(0.01)
    assert gallery.thumbnail(11) is not None
    assert gallery.thumbnail(22) is not None
    first = gallery.item(0)
    assert "Notepad A" in first.text() and "notepad.exe" in first.text()
    assert first.icon().isNull() is False
    assert first.data(Qt.ItemDataRole.UserRole).hwnd == 11

    # clicking a card selects that window in the combo
    gallery.setCurrentRow(1)
    gallery._on_item_clicked(gallery.item(1))
    assert window._selected_hwnd() == 22

    # empty list shows a non-selectable placeholder
    monkeypatch.setattr(profiles_ui, "list_windows", lambda exclude_pid=None: [])
    window.refresh_windows()
    assert gallery.count() == 1
    assert gallery.item(0).flags() == Qt.ItemFlag.NoItemFlags
    window.close()


def test_window_gallery_thumbnails_are_large_and_loaded_without_blocking_gui(
    window, qapp, monkeypatch
):
    import threading
    import time

    from gameplayer.gui import profiles_ui
    from gameplayer.gui.widgets import WindowGallery
    from gameplayer.models import WindowInfo
    from tests.fakes import make_frame_image

    assert WindowGallery.THUMB_SIZE.width() >= 240
    assert WindowGallery.THUMB_SIZE.height() >= 135

    wins = [
        WindowInfo(hwnd=33, title="Slow window", process="slow.exe"),
        WindowInfo(hwnd=44, title="No preview", process="nodraw.exe"),
    ]
    started = threading.Event()
    release = threading.Event()
    seen_sizes: list[tuple[int, int]] = []

    def slow_grab(hwnd, max_size=(160, 90)):
        if int(hwnd) == 33:
            seen_sizes.append(tuple(max_size))
            started.set()
            release.wait(2.0)
            return make_frame_image()
        return None

    monkeypatch.setattr(profiles_ui, "list_windows", lambda exclude_pid=None: wins)
    monkeypatch.setattr(profiles_ui, "grab_window_thumbnail", slow_grab)
    t0 = time.monotonic()
    window.refresh_windows()
    assert time.monotonic() - t0 < 0.25  # never waits for slow window capture
    assert started.wait(1.0)
    gallery = window.window_gallery
    assert gallery.thumbnail(33) is None
    # both cards show a placeholder icon while loading / when capture fails
    assert gallery.item(0).icon().isNull() is False
    assert gallery.item(1).icon().isNull() is False
    release.set()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and gallery.thumbnail(33) is None:
        qapp.processEvents()
        time.sleep(0.01)
    assert gallery.thumbnail(33) is not None
    assert gallery.thumbnail(44) is None
    assert seen_sizes and seen_sizes[0][0] >= 240 and seen_sizes[0][1] >= 135
    window.close()


def test_keyboard_mapper_click_binds_and_unbinds_keys(window, monkeypatch):
    from PySide6.QtWidgets import QDialog

    from gameplayer.gui import profiles_ui
    from gameplayer.gui.keyboard import BindingDialog
    from gameplayer.profiles import BINDING_NAMES

    idx = window.profile_combo.findData("generic")
    window.profile_combo.setCurrentIndex(idx)
    kb = window.keyboard
    # default bindings are visible on the keys
    assert "fwd" in kb.button_text("w")
    assert "atk" in kb.button_text("mouse_left")
    assert "left" in kb.button_text("a")
    assert "jump" in kb.button_text("space")
    assert "Z" in kb.button_text("z") and "\n" in kb.button_text("z")

    seen = {}

    class FakeDialog:
        def __init__(self, token, actions, parent=None):
            seen["token"] = token
            seen["actions"] = list(actions)
            self._choice = "jump"

        def exec(self):
            return QDialog.DialogCode.Accepted

        def chosen(self):
            return self._choice

    monkeypatch.setattr(profiles_ui, "BindingDialog", FakeDialog)
    kb.click_key("a")
    assert seen == {"token": "a", "actions": ["left"]}
    assert window.binding_edits["jump"].text() == "a"
    assert window.binding_edits["left"].text() == ""  # left no longer on a
    assert "jump" in kb.button_text("a")
    assert "jump" not in kb.button_text("space")
    saved = window.profile_store.get("generic")
    assert saved.bindings["jump"] == "a" and saved.bindings["left"] == ""
    assert "left" not in saved.effective_bindings()
    assert saved.effective_bindings()["jump"] == "a"

    # unbinding a key removes its action entirely
    window.apply_key_binding("a", None)
    assert window.binding_edits["jump"].text() == ""
    assert window.profile_store.get("generic").effective_bindings().get("jump") is None
    assert "jump" not in kb.button_text("a")

    # the real dialog lists every action plus "unbind" and preselects the bound one
    dlg = BindingDialog("w", ["forward"], window)
    assert dlg.action_list.count() == len(BINDING_NAMES) + 1
    assert dlg.action_list.currentItem().data(Qt.ItemDataRole.UserRole) == "forward"
    dlg.action_list.setCurrentRow(len(BINDING_NAMES))
    dlg._accept_current()
    assert dlg.chosen() == ""
    window.close()


def test_custom_action_can_be_typed_in_dialog_and_saved(window):
    from gameplayer.gui.keyboard import BindingDialog
    from gameplayer.profiles import BINDING_NAMES

    idx = window.profile_combo.findData("generic")
    window.profile_combo.setCurrentIndex(idx)
    kb = window.keyboard
    custom = "ใช้ skill ๆลๆ"

    # Typing custom text overrides the list selection; clicking a list item clears it.
    dlg = BindingDialog("r", [], window)
    dlg.custom_edit.setText(custom)
    dlg._accept_current()
    assert dlg.chosen() == custom

    dlg = BindingDialog("r", [custom], window)
    assert dlg.custom_edit.text() == custom  # existing custom action is prefilled
    dlg.action_list.itemClicked.emit(dlg.action_list.item(0))
    assert dlg.custom_edit.text() == ""  # picking a list item overrides typing
    dlg.custom_edit.setText("Jump")
    dlg._accept_current()
    assert dlg.chosen() == "jump"  # known action names are canonicalized

    # Bind a custom action to R: it is saved immediately and shown on the key.
    window.apply_key_binding("r", custom)
    saved = window.profile_store.get("generic")
    assert saved.bindings[custom] == "r"
    assert saved.effective_bindings()[custom] == "r"
    assert saved.bindings["forward"] == "w"
    assert "R" in kb.button_text("r")
    assert custom in kb.button("r").toolTip()
    assert kb.button("r").property("bound") is True

    # Moving the custom action to T frees R; rebinding R to a standard action works.
    window.apply_key_binding("t", custom)
    saved = window.profile_store.get("generic")
    assert saved.effective_bindings()[custom] == "t"
    assert "r" not in saved.effective_bindings().values()
    assert custom not in kb.button("r").toolTip()
    window.apply_key_binding("r", "jump")
    saved = window.profile_store.get("generic")
    assert saved.effective_bindings()["jump"] == "r"
    assert saved.effective_bindings()[custom] == "t"

    # Reloading the profile restores the custom action into the form and keyboard.
    mc_idx = window.profile_combo.findData("minecraft")
    window.profile_combo.setCurrentIndex(mc_idx)
    window.profile_combo.setCurrentIndex(window.profile_combo.findData("generic"))
    assert custom in window._custom_bindings and window._custom_bindings[custom] == "t"
    assert custom in kb.button("t").toolTip()
    assert window._collect_profile_from_form().bindings[custom] == "t"

    # Unbinding clears the custom action for good.
    window.apply_key_binding("t", None)
    saved = window.profile_store.get("generic")
    assert custom not in saved.effective_bindings()
    assert custom not in window._custom_bindings
    assert custom not in kb.button("t").toolTip()
    assert window.banner.kind() == "info"

    # Unbind choice leaves the custom edit able to fall through to "".
    dlg = BindingDialog("t", [], window)
    dlg.action_list.setCurrentRow(len(BINDING_NAMES))
    dlg._accept_current()
    assert dlg.chosen() == ""
    window.close()


def test_profile_export_and_import_buttons(window, tmp_path, monkeypatch):
    import json

    from PySide6.QtWidgets import QFileDialog

    idx = window.profile_combo.findData("generic")
    window.profile_combo.setCurrentIndex(idx)
    window.prof_name_edit.setText("ทดสอบส่งออก")
    window.binding_edits["jump"].setText("k")

    out_file = tmp_path / "exported.json"
    monkeypatch.setattr(
        QFileDialog, "getSaveFileName",
        staticmethod(lambda *a, **k: (str(out_file), "Profile JSON (*.json)")),
    )
    window._on_export_profile()
    assert out_file.exists()
    assert window.banner.kind() == "success"
    doc = json.loads(out_file.read_text(encoding="utf-8"))
    assert doc["format"] == "aigp-profile"
    assert doc["profile"]["name"] == "ทดสอบส่งออก"
    assert doc["profile"]["bindings"]["jump"] == "k"

    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(out_file), "Profile JSON (*.json)")),
    )
    window._on_import_profile()
    ids = [window.profile_combo.itemData(i) for i in range(window.profile_combo.count())]
    assert "generic-2" in ids
    assert window.prof_id_edit.text() == "generic-2"
    assert window.prof_name_edit.text() == "ทดสอบส่งออก"
    assert window.binding_edits["jump"].text() == "k"

    # importing again creates another id instead of overwriting
    window._on_import_profile()
    ids = [window.profile_combo.itemData(i) for i in range(window.profile_combo.count())]
    assert "generic-3" in ids

    # a broken file reports an error banner and leaves the list unchanged
    bad = tmp_path / "bad.json"
    bad.write_text("{oops", encoding="utf-8")
    monkeypatch.setattr(
        QFileDialog, "getOpenFileName",
        staticmethod(lambda *a, **k: (str(bad), "Profile JSON (*.json)")),
    )
    count_before = window.profile_combo.count()
    window._on_import_profile()
    assert window.banner.kind() == "error"
    assert window.profile_combo.count() == count_before

    # the text-edit fallback is hidden until toggled
    assert window.binding_text_box.isVisible() is False
    window.binding_text_toggle.setChecked(True)
    assert window.binding_text_box.isHidden() is False
    window.close()


def test_always_on_top_stays_while_job_runs(window, monkeypatch):
    import gameplayer.gui.job_ui as jobmod
    from gameplayer.config import AppConfig
    from gameplayer.profiles import Profile

    flags_at_restore: list[bool] = []

    class FakeForeground:
        def restore(self, hwnd):
            flags_at_restore.append(bool(window.windowFlags() & Qt.WindowType.WindowStaysOnTopHint))
            return True

        def check(self, hwnd):
            return True

        def exists(self, hwnd):
            return True

    class FakeOrch:
        def __init__(self, **kwargs):
            pass

        def start(self):
            pass

        def start_job(self, goal):
            return True

        def shutdown(self):
            pass

    class FakeCapture:
        kind = "wgc"

        def close(self):
            pass

    class FakeClient:
        def __init__(self, *args, **kwargs):
            pass

        def close(self):
            pass

    monkeypatch.setattr(jobmod, "RealForeground", FakeForeground)
    monkeypatch.setattr(jobmod, "Orchestrator", FakeOrch)
    monkeypatch.setattr(jobmod, "make_capture", lambda hwnd: FakeCapture())
    monkeypatch.setattr(jobmod, "OllamaClient", FakeClient)

    top = Qt.WindowType.WindowStaysOnTopHint
    assert bool(window.windowFlags() & top) is True
    pending = {
        "goal": "test",
        "hwnd": 1234,
        "title": "Game",
        "profile": Profile(id="p", name="P"),
        "config": AppConfig(dry_run=True, stop_hotkey_enabled=False),
    }
    window._launch_job(pending)
    # the app must remain visible above the game while the job runs
    assert flags_at_restore == [True]
    assert bool(window.windowFlags() & top) is True
    window._cleanup_job()
    assert bool(window.windowFlags() & top) is True
    # the click guard restores topmost on cleanup if it was left lowered
    class FakeGuard:
        restored = 0

        def force_restore(self):
            self.restored += 1

    guard = FakeGuard()
    window._topmost_guard = guard
    window._cleanup_job()
    assert guard.restored == 1
    assert window._topmost_guard is None
    window.close()
