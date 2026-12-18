"""Main window of AI Game Player (PySide6, dark theme, Thai UI).

The window is assembled from focused mixins so that each file stays reviewable:
``settings_tabs`` (the four configuration tabs), ``panels`` (layout regions),
``profiles_ui`` (profile form + target window), ``models_ui`` (Ollama models),
``job_ui`` (start flow and run controls) and ``events_ui`` (orchestrator
events, tick refresh, compact mode, close).
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from PIL import Image
from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QHBoxLayout, QMainWindow, QVBoxLayout, QWidget

from ..config import AppConfig, data_dir as default_data_dir, load_config, save_config
from ..hotkey import GlobalHotkey
from ..models import WindowInfo
from ..ollama import OllamaClient
from ..orchestrator import Orchestrator
from ..profiles import ProfileStore
from ..skills.packs import build_registry
from .events_ui import EventsMixin
from .job_ui import JobMixin
from .models_ui import ModelsMixin
from .panels import PanelsMixin
from .profiles_ui import ProfilesMixin
from .settings_tabs import SettingsTabsMixin
from .widgets import EventBridge, ThumbnailBridge


class MainWindow(
    SettingsTabsMixin,
    PanelsMixin,
    ProfilesMixin,
    ModelsMixin,
    JobMixin,
    EventsMixin,
    QMainWindow,
):
    def __init__(self, data_dir: Path | None = None) -> None:
        super().__init__()
        base = Path(data_dir) if data_dir is not None else default_data_dir()
        self.data_dir = base
        self.config_path = base / "config.json"
        self.profiles_dir = base / "profiles"
        self.packs_dir = base / "packs"
        self.runs_dir = base / "runs"
        base.mkdir(parents=True, exist_ok=True)

        self.cfg: AppConfig = load_config(self.config_path)
        self.profile_store = ProfileStore(self.profiles_dir)
        self.registry = build_registry(self.packs_dir)

        # ---- runtime state ----
        self._loading_config = False
        self._loading_profile = False
        self._current_state = "idle"
        self._pause_reason: str | None = None
        self._model_ok = False
        self._model_name = self.cfg.model
        self._model_caps: dict[str, list[str]] = {}
        self._ollama_ok = False
        self._windows: list[WindowInfo] = []
        self._orch: Orchestrator | None = None
        self._topmost_guard: Any = None
        self._client: OllamaClient | None = None
        self._capture: Any = None
        self._hotkey: GlobalHotkey | None = None
        self._step_frames: dict[int, Image.Image] = {}
        self._model_texts: dict[int, str] = {}
        self._latest_model_text = ""
        self._latest_action = "—"
        self._elapsed_now = 0.0
        self._answer_pending = False
        self._pending_question: str | None = None
        self._countdown_left = 0
        self._pending_start: dict[str, Any] | None = None
        self._confirmed_profiles: set[str] = set()
        self._compact_mode = bool(self.cfg.compact_mode)
        self._normal_geometry_b64 = self.cfg.window_geometry
        self._compact_applied = False
        self._gallery_thumbs: dict[int, Any] = {}
        self._gallery_gen = 0

        self._bridge = EventBridge(self)
        self._bridge.event.connect(self._on_event)
        self._thumb_bridge = ThumbnailBridge(self)
        self._thumb_bridge.thumbnail.connect(self._on_thumbnail_ready)

        self._countdown_timer = QTimer(self)
        self._countdown_timer.setInterval(1000)
        self._countdown_timer.timeout.connect(self._on_countdown_tick)

        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(250)
        self._tick_timer.timeout.connect(self._on_tick)
        self._tick_timer.start()

        self.setWindowTitle("AI Game Player")
        self.resize(1280, 800)
        self._build_ui()
        self._load_config_into_widgets()
        self._connect_signals()
        self._init_profiles()
        self.refresh_windows()

        if not self._compact_mode:
            if not self._restore_geometry_b64(self.cfg.window_geometry):
                self.resize(1280, 800)
        self._apply_always_on_top()
        if self._compact_mode:
            self._set_compact(True)
        self._update_controls()
        self._caps_timer = QTimer(self)
        self._caps_timer.setSingleShot(True)
        self._caps_timer.setInterval(150)
        self._caps_timer.timeout.connect(self._update_model_caps)
        self._caps_timer.start()

    # ================================================================== UI build
    def _build_ui(self) -> None:
        root = QWidget(self)
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(10, 10, 10, 8)
        outer.setSpacing(8)

        outer.addWidget(self._build_top_bar())

        # ---- mid content: left tabs / center preview / right intents + log ----
        self.content_row = QWidget(root)
        content_layout = QHBoxLayout(self.content_row)
        content_layout.setContentsMargins(0, 0, 0, 0)
        content_layout.setSpacing(10)

        self.left_panel = self._build_left_panel()
        self.left_panel.setMinimumWidth(360)
        self.left_panel.setMaximumWidth(440)
        content_layout.addWidget(self.left_panel, 0)

        self.middle_panel = self._build_middle_panel()
        content_layout.addWidget(self.middle_panel, 1)

        self.right_panel = self._build_right_panel()
        self.intent_panel = self.right_panel
        self.right_panel.setMinimumWidth(280)
        self.right_panel.setMaximumWidth(380)
        content_layout.addWidget(self.right_panel, 0)

        outer.addWidget(self.content_row, 1)
        outer.addWidget(self._build_compact_bar())
        outer.addWidget(self._build_bottom_bar())

    # ================================================================== signals
    def _connect_signals(self) -> None:
        # ---- connect config widgets (after initial values are loaded) ----
        for w in (
            self.temperature_spin, self.num_ctx_spin, self.image_width_spin,
            self.jpeg_quality_spin, self.history_steps_spin, self.image_history_spin,
            self.preview_fps_spin, self.max_steps_spin, self.max_job_minutes_spin,
            self.intent_max_seconds_spin, self.look_max_ms_spin, self.wait_max_seconds_spin,
            self.cycle_min_delay_spin, self.max_actions_spin, self.runs_to_keep_spin,
            self.request_timeout_spin,
        ):
            w.valueChanged.connect(self._on_config_changed)
        for w in (
            self.think_check, self.grid_overlay_check, self.stop_hotkey_enabled_check,
            self.dry_run_check,
        ):
            w.toggled.connect(self._on_config_changed)
        for w in (self.ollama_url_edit, self.allowed_keys_edit):
            w.editingFinished.connect(self._on_config_changed)
        self.stop_hotkey_combo.currentTextChanged.connect(self._on_config_changed)

        self.pin_btn.toggled.connect(self._on_pin_toggled)
        self.always_on_top_check.toggled.connect(self._on_always_check_toggled)

        # ---- top bar ----
        self.profile_combo.currentIndexChanged.connect(self._on_profile_selected)
        self.window_combo.currentIndexChanged.connect(self._on_window_changed)
        self.window_gallery.window_selected.connect(self._on_gallery_window_selected)
        self.gallery_refresh_btn.clicked.connect(self.refresh_windows)
        self.model_combo.currentIndexChanged.connect(self._on_model_combo_changed)
        self.model_field.editingFinished.connect(self._on_model_field_finished)
        self.refresh_windows_btn.clicked.connect(self.refresh_windows)
        self.refresh_models_btn.clicked.connect(self._update_model_caps)
        self.compact_btn.clicked.connect(lambda: self._set_compact(True))
        self.compact_expand_btn.clicked.connect(lambda: self._set_compact(False))

        # ---- game tab (profile form) ----
        for w in (self.prof_name_edit, self.prof_title_edit):
            w.textChanged.connect(self._on_profile_form_changed)
        self.prof_process_combo.editTextChanged.connect(self._on_profile_form_changed)
        self.prof_process_refresh_btn.clicked.connect(self._refresh_process_choices)
        self.use_window_btn.clicked.connect(self._on_fill_process_from_window)
        for w in self.binding_edits.values():
            w.textChanged.connect(self._on_profile_form_changed)
        self.keyboard.key_clicked.connect(self._on_keyboard_key_clicked)
        self.binding_text_toggle.toggled.connect(self.binding_text_box.setVisible)
        self.export_profile_btn.clicked.connect(self._on_export_profile)
        self.import_profile_btn.clicked.connect(self._on_import_profile)
        for cb in self.pack_checks.values():
            cb.toggled.connect(self._on_profile_form_changed)
        self.cursor_combo.currentIndexChanged.connect(self._on_profile_form_changed)
        self.online_risk_check.toggled.connect(self._on_profile_form_changed)
        self.allow_raw_keys_check.toggled.connect(self._on_profile_form_changed)
        self.prompt_extra_edit.textChanged.connect(self._on_profile_form_changed)
        self.save_profile_btn.clicked.connect(self._on_save_profile_clicked)
        self.dup_profile_btn.clicked.connect(self._on_duplicate_profile)
        self.delete_profile_btn.clicked.connect(self._on_delete_profile)
        self.apply_json_btn.clicked.connect(self._on_apply_json)

        # ---- center controls ----
        self.goal_edit.textChanged.connect(self._update_controls)
        self.start_btn.clicked.connect(self._on_start)
        self.pause_btn.clicked.connect(self._on_pause_clicked)
        self.cancel_btn.clicked.connect(self._on_cancel_clicked)
        self.send_btn.clicked.connect(self._on_send_clicked)
        self.instr_edit.returnPressed.connect(self._on_send_clicked)
        self.compact_pause_btn.clicked.connect(self._on_pause_clicked)
        self.compact_cancel_btn.clicked.connect(self._on_cancel_clicked)

        # ---- step log / bottom ----
        self.step_log.entry_clicked.connect(self._on_step_entry_clicked)
        self.open_runs_btn.clicked.connect(self._on_open_runs)
        self.open_latest_btn.clicked.connect(self._on_open_latest_run)

    # ================================================================== config
    def _load_config_into_widgets(self) -> None:
        c = self.cfg
        self._loading_config = True
        try:
            self.ollama_url_edit.setText(c.ollama_url)
            self.think_check.setChecked(bool(c.think))
            self.temperature_spin.setValue(float(c.temperature))
            self.num_ctx_spin.setValue(int(c.num_ctx))
            self.image_width_spin.setValue(int(c.image_width))
            self.jpeg_quality_spin.setValue(int(c.jpeg_quality))
            self.grid_overlay_check.setChecked(bool(c.grid_overlay))
            self.history_steps_spin.setValue(int(c.history_steps))
            self.image_history_spin.setValue(int(c.image_history))
            self.preview_fps_spin.setValue(int(c.preview_fps))

            self.max_steps_spin.setValue(int(c.max_steps))
            self.max_job_minutes_spin.setValue(float(c.max_job_minutes))
            self.intent_max_seconds_spin.setValue(float(c.intent_max_seconds))
            self.look_max_ms_spin.setValue(int(c.look_max_ms))
            self.wait_max_seconds_spin.setValue(float(c.wait_max_seconds))
            self.cycle_min_delay_spin.setValue(int(c.cycle_min_delay_ms))
            self.max_actions_spin.setValue(int(c.max_actions_per_turn))
            self.allowed_keys_edit.setText(", ".join(str(k) for k in c.allowed_keys))
            if self.stop_hotkey_combo.findText(c.stop_hotkey) < 0:
                self.stop_hotkey_combo.addItem(c.stop_hotkey)
            self.stop_hotkey_combo.setCurrentText(c.stop_hotkey)
            self.stop_hotkey_enabled_check.setChecked(bool(c.stop_hotkey_enabled))
            self.dry_run_check.setChecked(bool(c.dry_run))
            self.always_on_top_check.setChecked(bool(c.always_on_top))
            self.pin_btn.setChecked(bool(c.always_on_top))
            self.runs_to_keep_spin.setValue(int(c.runs_to_keep))
            self.request_timeout_spin.setValue(float(c.request_timeout_s))

            self.model_combo.clear()
            self.model_combo.addItem(c.model, c.model)
            self.model_combo.setCurrentIndex(0)
            self.model_field.setText(c.model)
            self._model_name = c.model
            self._model_caps.setdefault(c.model, [])
            self.steps_label.setText(f"ก้าว 0/{int(c.max_steps)}")
        finally:
            self._loading_config = False


    def _apply_widgets_to_config(self) -> None:
        c = self.cfg
        url = self.ollama_url_edit.text().strip()
        c.ollama_url = url or "http://127.0.0.1:11434"
        c.model = self._model_name
        c.think = self.think_check.isChecked()
        c.temperature = float(self.temperature_spin.value())
        c.num_ctx = int(self.num_ctx_spin.value())
        c.image_width = int(self.image_width_spin.value())
        c.jpeg_quality = int(self.jpeg_quality_spin.value())
        c.grid_overlay = self.grid_overlay_check.isChecked()
        c.history_steps = int(self.history_steps_spin.value())
        c.image_history = int(self.image_history_spin.value())
        c.preview_fps = int(self.preview_fps_spin.value())
        c.max_steps = int(self.max_steps_spin.value())
        c.max_job_minutes = float(self.max_job_minutes_spin.value())
        c.intent_max_seconds = float(self.intent_max_seconds_spin.value())
        c.look_max_ms = int(self.look_max_ms_spin.value())
        c.wait_max_seconds = float(self.wait_max_seconds_spin.value())
        c.cycle_min_delay_ms = int(self.cycle_min_delay_spin.value())
        c.max_actions_per_turn = int(self.max_actions_spin.value())
        keys: list[str] = []
        for part in self.allowed_keys_edit.text().replace("\n", ",").split(","):
            key = part.strip().lower()
            if key and key not in keys:
                keys.append(key)
        c.allowed_keys = keys
        hotkey = self.stop_hotkey_combo.currentText().strip().lower()
        c.stop_hotkey = hotkey or "f9"
        c.stop_hotkey_enabled = self.stop_hotkey_enabled_check.isChecked()
        c.dry_run = self.dry_run_check.isChecked()
        c.always_on_top = self.pin_btn.isChecked()
        c.runs_to_keep = int(self.runs_to_keep_spin.value())
        c.request_timeout_s = float(self.request_timeout_spin.value())

    def _on_config_changed(self, *args: Any) -> None:
        if self._loading_config:
            return
        self._apply_widgets_to_config()
        save_config(self.config_path, self.cfg)
        if self._orch is None:
            self.steps_label.setText(f"ก้าว 0/{int(self.cfg.max_steps)}")

    def _on_pin_toggled(self, checked: bool) -> None:
        if self._loading_config:
            return
        self._loading_config = True
        try:
            self.always_on_top_check.setChecked(bool(checked))
        finally:
            self._loading_config = False
        self.cfg.always_on_top = bool(checked)
        self._apply_always_on_top()
        save_config(self.config_path, self.cfg)

    def _on_always_check_toggled(self, checked: bool) -> None:
        if self._loading_config:
            return
        self._loading_config = True
        try:
            self.pin_btn.setChecked(bool(checked))
        finally:
            self._loading_config = False
        self.cfg.always_on_top = bool(checked)
        self._apply_always_on_top()
        save_config(self.config_path, self.cfg)

    def _apply_always_on_top(self) -> None:
        # Keep the app visible above the game even while a job runs so the user
        # can see live status (TopmostClickGuard lowers it only for the instant
        # a mouse button is down, so the AI's clicks still reach the game).
        want = bool(self.cfg.always_on_top or self._compact_mode)
        has_flag = bool(self.windowFlags() & Qt.WindowType.WindowStaysOnTopHint)
        if has_flag == want:
            return
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, want)
        if was_visible:
            self.show()
