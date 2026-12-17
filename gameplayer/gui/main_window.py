"""Main window of AI Game Player (PySide6, dark theme, Thai UI)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from PIL import Image
from PySide6.QtCore import QByteArray, Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..capture import CaptureError, make_capture
from ..config import AppConfig, data_dir as default_data_dir, load_config, save_config
from ..hotkey import GlobalHotkey, hotkey_vk
from ..input_backend import DryRunInputBackend, SendInputBackend
from ..models import ActiveIntentInfo, WindowInfo
from ..ollama import OllamaClient
from ..orchestrator import Orchestrator
from ..profiles import (
    BINDING_NAMES,
    BUILTIN_IDS,
    BUILTIN_PROFILES,
    Profile,
    ProfileStore,
)
from ..prompts import format_elapsed
from ..skills.packs import build_registry
from ..store import RunStore
from ..winapi import RealForeground, list_windows
from .widgets import (
    BannerLabel,
    EventBridge,
    IntentChips,
    PreviewLabel,
    StepDetailDialog,
    StepLogWidget,
    intents_to_text,
)

STATE_TEXT = {
    "idle": "● IDLE",
    "running": "● RUNNING",
    "paused": "● PAUSED",
    "waiting_user": "● WAITING_USER",
}
STATE_COLORS = {
    "idle": "#9aa3b2",
    "running": "#3fb950",
    "thinking": "#4c9aff",
    "paused": "#d29922",
    "waiting_user": "#c08cff",
}
REASON_TEXT = {
    "user": "ผู้ใช้พัก",
    "focus_lost": "เกมเสียโฟกัส",
    "capture_failed": "จับภาพไม่ได้",
    "model_error": "โมเดลผิดพลาด",
    "model_idle": "โมเดลไม่สั่งการ",
}
DONE_TEXT = {
    "finished": "เสร็จสิ้น",
    "cancelled": "ยกเลิกแล้ว",
    "limit_steps": "ครบจำนวนก้าวสูงสุด",
    "limit_time": "ครบเวลาที่ตั้งไว้",
    "window_closed": "หน้าต่างเกมถูกปิด",
    "shutdown": "ปิดโปรแกรม",
}
HOTKEY_CHOICES = ["f9", "f8", "f7", "f10", "f11", "f12"]
BINDING_LABELS = {
    "forward": "forward (เดินหน้า)",
    "back": "back (ถอยหลัง)",
    "left": "left (ซ้าย)",
    "right": "right (ขวา)",
    "jump": "jump (กระโดด)",
    "sprint": "sprint (วิ่งเร็ว)",
    "attack": "attack (โจมตี/ขุด)",
    "use": "use (ใช้/วาง)",
    "interact": "interact (โต้ตอบ)",
}
ONLINE_RISK_WARNING = (
    "โปรไฟล์นี้ใช้ปุ่มดิบ/อาจเป็นเกม online — แอปไม่หลบเลี่ยง anti-cheat "
    "และความเสี่ยงบัญชีเป็นของคุณเอง ดำเนินการต่อ?"
)


class MainWindow(QMainWindow):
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

        self._bridge = EventBridge(self)
        self._bridge.event.connect(self._on_event)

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

    # ------------------------------------------------------------------ top bar
    def _build_top_bar(self) -> QWidget:
        bar = QWidget(self)
        self.top_bar = bar
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(QLabel("Profile:"))
        self.profile_combo = QComboBox(bar)
        self.profile_combo.setMinimumWidth(150)
        self.profile_combo.setToolTip("เลือก profile ของเกม")
        layout.addWidget(self.profile_combo)

        layout.addWidget(QLabel("หน้าต่างเกม:"))
        self.window_combo = QComboBox(bar)
        self.window_combo.setMinimumWidth(240)
        self.window_combo.setToolTip("เลือกหน้าต่างเกมที่จะให้ AI เล่น")
        layout.addWidget(self.window_combo, 1)
        self.refresh_windows_btn = QPushButton("↻", bar)
        self.refresh_windows_btn.setToolTip("รีเฟรชรายการหน้าต่าง")
        self.refresh_windows_btn.setFixedWidth(32)
        layout.addWidget(self.refresh_windows_btn)

        layout.addWidget(QLabel("โมเดล:"))
        self.model_combo = QComboBox(bar)
        self.model_combo.setMinimumWidth(190)
        self.model_combo.setToolTip("โมเดล VLM จาก Ollama (ต้องมี vision + tools)")
        layout.addWidget(self.model_combo)
        self.refresh_models_btn = QPushButton("↻", bar)
        self.refresh_models_btn.setToolTip("ตรวจสอบ Ollama และรีเฟรชรายการโมเดล")
        self.refresh_models_btn.setFixedWidth(32)
        layout.addWidget(self.refresh_models_btn)
        self.model_field = QLineEdit(bar)
        self.model_field.setPlaceholderText("ชื่อโมเดล")
        self.model_field.setMaximumWidth(150)
        self.model_field.setToolTip("พิมพ์ชื่อโมเดลเองแล้วกดรีเฟรชเพื่อตรวจสอบ")
        layout.addWidget(self.model_field)

        self.ollama_label = QLabel("Ollama ?", bar)
        self.ollama_label.setToolTip("สถานะการเชื่อมต่อ Ollama")
        layout.addWidget(self.ollama_label)

        layout.addStretch(1)

        self.pin_btn = QPushButton("📌 อยู่บนสุด", bar)
        self.pin_btn.setObjectName("pillButton")
        self.pin_btn.setCheckable(True)
        self.pin_btn.setToolTip("ปักหมุดหน้าต่างแอปให้อยู่บนสุดเสมอ")
        layout.addWidget(self.pin_btn)

        self.compact_btn = QPushButton("โหมดย่อ", bar)
        self.compact_btn.setToolTip("ย่อหน้าต่างให้เล็กสำหรับดู AI เล่นบนจอเดียว")
        layout.addWidget(self.compact_btn)

        self.status_label = QLabel("● IDLE", bar)
        self.status_label.setObjectName("statusPill")
        layout.addWidget(self.status_label)

        self.time_label = QLabel("⏱ 00:00", bar)
        self.time_label.setObjectName("metricPill")
        layout.addWidget(self.time_label)

        self.steps_label = QLabel(f"ก้าว 0/{int(self.cfg.max_steps)}", bar)
        self.steps_label.setObjectName("metricPill")
        layout.addWidget(self.steps_label)

        return bar

    # ------------------------------------------------------------------ left tabs
    def _build_left_panel(self) -> QWidget:
        self.tabs = QTabWidget(self)
        self.tabs.setDocumentMode(True)
        self.tabs.addTab(self._wrap_scroll(self._build_game_tab()), "เกม & หน้าต่าง")
        self.tabs.addTab(self._wrap_scroll(self._build_model_tab()), "โมเดล")
        self.tabs.addTab(self._wrap_scroll(self._build_safety_tab()), "ความปลอดภัย")
        self.tabs.addTab(self._wrap_scroll(self._build_advanced_tab()), "ขั้นสูง")
        return self.tabs

    @staticmethod
    def _wrap_scroll(widget: QWidget) -> QScrollArea:
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        return scroll

    def _known_packs(self) -> list[str]:
        packs: set[str] = {"generic"}
        try:
            packs.update(self.registry.packs())
        except Exception:
            pass
        try:
            if self.packs_dir.is_dir():
                for path in self.packs_dir.glob("*.json"):
                    packs.add(path.stem)
        except Exception:
            pass
        packs.add("minecraft")
        return sorted(packs)

    def _build_game_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        form.setSpacing(6)
        self.prof_id_edit = QLineEdit(page)
        self.prof_id_edit.setReadOnly(True)
        self.prof_name_edit = QLineEdit(page)
        self.prof_process_edit = QLineEdit(page)
        self.prof_process_edit.setPlaceholderText("เช่น javaw.exe")
        self.prof_title_edit = QLineEdit(page)
        self.prof_title_edit.setPlaceholderText("เช่น Minecraft")
        form.addRow("ID", self.prof_id_edit)
        form.addRow("ชื่อ profile", self.prof_name_edit)
        form.addRow("process_match", self.prof_process_edit)
        form.addRow("title_contains", self.prof_title_edit)
        layout.addLayout(form)

        layout.addWidget(self._section_title("Packs (ชุด tool)"))
        packs_row = QGridLayout()
        packs_row.setSpacing(4)
        self.pack_checks: dict[str, QCheckBox] = {}
        for i, pack in enumerate(self._known_packs()):
            cb = QCheckBox(pack, page)
            self.pack_checks[pack] = cb
            packs_row.addWidget(cb, i // 3, i % 3)
        layout.addLayout(packs_row)

        layout.addWidget(self._section_title("ปุ่มควบคุม (bindings)"))
        bind_layout = QGridLayout()
        bind_layout.setSpacing(5)
        self.binding_edits: dict[str, QLineEdit] = {}
        for i, name in enumerate(BINDING_NAMES):
            lbl = QLabel(BINDING_LABELS.get(name, name), page)
            edit = QLineEdit(page)
            edit.setPlaceholderText("เช่น w, space, mouse_left")
            self.binding_edits[name] = edit
            col = (i % 2) * 2
            row = i // 2
            bind_layout.addWidget(lbl, row, col)
            bind_layout.addWidget(edit, row, col + 1)
        layout.addLayout(bind_layout)

        form2 = QFormLayout()
        form2.setSpacing(6)
        self.cursor_combo = QComboBox(page)
        self.cursor_combo.addItem("captured (จับเมาส์ในหน้าต่าง)", "captured")
        self.cursor_combo.addItem("free (ไม่จับเมาส์)", "free")
        form2.addRow("cursor_mode", self.cursor_combo)
        self.online_risk_check = QCheckBox("เกมออนไลน์ / เสี่ยง ban (ต้องยืนยันก่อนเริ่ม)", page)
        self.allow_raw_keys_check = QCheckBox("ใช้ปุ่มดิบ (raw keys)", page)
        form2.addRow("", self.online_risk_check)
        form2.addRow("", self.allow_raw_keys_check)
        layout.addLayout(form2)

        layout.addWidget(self._section_title("system_prompt_extra (คำแนะนำเฉพาะเกม)"))
        self.prompt_extra_edit = QPlainTextEdit(page)
        self.prompt_extra_edit.setPlaceholderText("ข้อความเสริมสำหรับโมเดล เช่น ปุ่มในเกมนี้ทำงานอย่างไร")
        self.prompt_extra_edit.setMaximumHeight(130)
        layout.addWidget(self.prompt_extra_edit)

        buttons = QHBoxLayout()
        self.save_profile_btn = QPushButton("บันทึกโปรไฟล์", page)
        self.dup_profile_btn = QPushButton("ทำสำเนา", page)
        self.delete_profile_btn = QPushButton("ลบ", page)
        self.delete_profile_btn.setObjectName("dangerButton")
        buttons.addWidget(self.save_profile_btn)
        buttons.addWidget(self.dup_profile_btn)
        buttons.addWidget(self.delete_profile_btn)
        buttons.addStretch(1)
        layout.addLayout(buttons)
        layout.addStretch(1)
        return page

    def _build_model_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(6)
        self.ollama_url_edit = QLineEdit(page)
        self.think_check = QCheckBox("เปิด thinking (ช้ากว่า แนะนำปิด)", page)
        self.temperature_spin = self._double_spin(page, 0.0, 2.0, float(self.cfg.temperature), 0.05, 2)
        self.num_ctx_spin = self._int_spin(page, 512, 262144, int(self.cfg.num_ctx), 512)
        self.image_width_spin = self._int_spin(page, 256, 2048, int(self.cfg.image_width), 32)
        self.jpeg_quality_spin = self._int_spin(page, 30, 95, int(self.cfg.jpeg_quality), 1)
        self.grid_overlay_check = QCheckBox("วาดตารางพิกัด 0–1000 บนภาพที่ส่งให้โมเดล", page)
        self.history_steps_spin = self._int_spin(page, 0, 60, int(self.cfg.history_steps), 1)
        self.image_history_spin = self._int_spin(page, 0, 8, int(self.cfg.image_history), 1)
        self.preview_fps_spin = self._int_spin(page, 1, 30, int(self.cfg.preview_fps), 1)

        form.addRow("Ollama URL", self.ollama_url_edit)
        form.addRow("โมเดล", self.model_field)
        form.addRow("", self.think_check)
        form.addRow("temperature", self.temperature_spin)
        form.addRow("num_ctx", self.num_ctx_spin)
        form.addRow("image_width (px)", self.image_width_spin)
        form.addRow("jpeg_quality", self.jpeg_quality_spin)
        form.addRow("", self.grid_overlay_check)
        form.addRow("history_steps", self.history_steps_spin)
        form.addRow("image_history", self.image_history_spin)
        form.addRow("preview_fps", self.preview_fps_spin)
        layout.addLayout(form)
        layout.addStretch(1)
        return page

    def _build_safety_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)

        form = QFormLayout()
        form.setSpacing(6)
        self.max_steps_spin = self._int_spin(page, 1, 100000, int(self.cfg.max_steps), 10)
        self.max_job_minutes_spin = self._double_spin(page, 0.1, 600.0, float(self.cfg.max_job_minutes), 1.0, 2)
        self.intent_max_seconds_spin = self._double_spin(page, 1.0, 300.0, float(self.cfg.intent_max_seconds), 1.0, 1)
        self.look_max_ms_spin = self._int_spin(page, 100, 60000, int(self.cfg.look_max_ms), 100)
        self.wait_max_seconds_spin = self._double_spin(page, 1.0, 600.0, float(self.cfg.wait_max_seconds), 1.0, 1)
        self.cycle_min_delay_spin = self._int_spin(page, 0, 10000, int(self.cfg.cycle_min_delay_ms), 50)
        self.max_actions_spin = self._int_spin(page, 1, 12, int(self.cfg.max_actions_per_turn), 1)
        self.allowed_keys_edit = QLineEdit(page)
        self.allowed_keys_edit.setPlaceholderText("a, b, c, ... (คั่นด้วย comma)")
        self.stop_hotkey_combo = QComboBox(page)
        self.stop_hotkey_combo.setEditable(True)
        self.stop_hotkey_combo.addItems(HOTKEY_CHOICES)
        self.stop_hotkey_enabled_check = QCheckBox("เปิดใช้ปุ่มหยุดฉุกเฉิน (global hotkey)", page)
        self.dry_run_check = QCheckBox("dry-run (ไม่ส่ง input จริง แค่บันทึก timeline)", page)
        self.always_on_top_check = QCheckBox("หน้าต่างแอปอยู่บนสุดเสมอ", page)
        self.runs_to_keep_spin = self._int_spin(page, 1, 500, int(self.cfg.runs_to_keep), 1)
        self.request_timeout_spin = self._double_spin(page, 5.0, 600.0, float(self.cfg.request_timeout_s), 5.0, 1)

        form.addRow("max_steps", self.max_steps_spin)
        form.addRow("max_job_minutes", self.max_job_minutes_spin)
        form.addRow("intent_max_seconds", self.intent_max_seconds_spin)
        form.addRow("look_max_ms", self.look_max_ms_spin)
        form.addRow("wait_max_seconds", self.wait_max_seconds_spin)
        form.addRow("cycle_min_delay_ms", self.cycle_min_delay_spin)
        form.addRow("max_actions_per_turn", self.max_actions_spin)
        form.addRow("allowed_keys", self.allowed_keys_edit)
        form.addRow("stop_hotkey", self.stop_hotkey_combo)
        form.addRow("", self.stop_hotkey_enabled_check)
        form.addRow("", self.dry_run_check)
        form.addRow("", self.always_on_top_check)
        form.addRow("runs_to_keep", self.runs_to_keep_spin)
        form.addRow("request_timeout_s", self.request_timeout_spin)
        layout.addLayout(form)
        layout.addStretch(1)
        return page

    def _build_advanced_tab(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(10, 10, 10, 10)
        layout.setSpacing(8)
        hint = QLabel("JSON ของ profile ปัจจุบัน — แก้แล้วกด 'ใช้ค่า JSON นี้' เพื่อบันทึก", page)
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.advanced_edit = QPlainTextEdit(page)
        self.advanced_edit.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.advanced_edit, 1)
        self.apply_json_btn = QPushButton("ใช้ค่า JSON นี้", page)
        layout.addWidget(self.apply_json_btn)
        return page

    @staticmethod
    def _section_title(text: str) -> QLabel:
        label = QLabel(text)
        label.setObjectName("sectionTitle")
        return label

    @staticmethod
    def _int_spin(parent: QWidget, lo: int, hi: int, value: int, step: int) -> QSpinBox:
        spin = QSpinBox(parent)
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setValue(max(lo, min(hi, int(value))))
        return spin

    @staticmethod
    def _double_spin(parent: QWidget, lo: float, hi: float, value: float, step: float, decimals: int) -> QDoubleSpinBox:
        spin = QDoubleSpinBox(parent)
        spin.setDecimals(decimals)
        spin.setRange(lo, hi)
        spin.setSingleStep(step)
        spin.setValue(max(lo, min(hi, float(value))))
        return spin

    # ------------------------------------------------------------------ middle
    def _build_middle_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self.preview = PreviewLabel(panel)
        layout.addWidget(self.preview, 1)

        self.latest_action_label = QLabel("ล่าสุด: —", panel)
        self.latest_action_label.setWordWrap(True)
        layout.addWidget(self.latest_action_label)

        self.goal_row = QWidget(panel)
        goal_layout = QHBoxLayout(self.goal_row)
        goal_layout.setContentsMargins(0, 0, 0, 0)
        goal_layout.setSpacing(6)
        self.goal_edit = QLineEdit(self.goal_row)
        self.goal_edit.setPlaceholderText("เป้าหมาย เช่น หาต้นไม้ 3 ต้นมาสร้างที่พัก")
        goal_layout.addWidget(self.goal_edit, 1)
        self.start_btn = QPushButton("เริ่ม", self.goal_row)
        self.start_btn.setObjectName("primaryButton")
        goal_layout.addWidget(self.start_btn)
        self.pause_btn = QPushButton("พัก", self.goal_row)
        goal_layout.addWidget(self.pause_btn)
        self.cancel_btn = QPushButton("ยกเลิก", self.goal_row)
        self.cancel_btn.setObjectName("dangerButton")
        goal_layout.addWidget(self.cancel_btn)
        layout.addWidget(self.goal_row)

        instr_row = QWidget(panel)
        instr_layout = QHBoxLayout(instr_row)
        instr_layout.setContentsMargins(0, 0, 0, 0)
        instr_layout.setSpacing(6)
        self.instr_edit = QLineEdit(instr_row)
        self.instr_edit.setPlaceholderText("คำสั่งเพิ่มให้โมเดล…")
        instr_layout.addWidget(self.instr_edit, 1)
        self.send_btn = QPushButton("ส่ง", instr_row)
        instr_layout.addWidget(self.send_btn)
        self.instr_row = instr_row
        layout.addWidget(instr_row)

        self.banner = BannerLabel(panel)
        layout.addWidget(self.banner)
        return panel

    # ------------------------------------------------------------------ right
    def _build_right_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(6)

        layout.addWidget(self._section_title("กำลังทำอยู่"))
        self.intent_chips = IntentChips(panel)
        layout.addWidget(self.intent_chips)

        layout.addWidget(self._section_title("ข้อความล่าสุดของโมเดล"))
        self.model_text_label = QLabel("(ยังไม่มี)", panel)
        self.model_text_label.setWordWrap(True)
        self.model_text_label.setMinimumHeight(36)
        layout.addWidget(self.model_text_label)

        layout.addWidget(self._section_title("บันทึกแต่ละก้าว (คลิกเพื่อดูรายละเอียด)"))
        self.step_log = StepLogWidget(panel)
        layout.addWidget(self.step_log, 1)
        return panel

    # ------------------------------------------------------------------ compact
    def _build_compact_bar(self) -> QWidget:
        bar = QWidget(self)
        self._compact_bar = bar
        bar.setVisible(False)
        layout = QVBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)

        top = QHBoxLayout()
        self.compact_status_label = QLabel("● IDLE", bar)
        self.compact_status_label.setObjectName("statusPill")
        top.addWidget(self.compact_status_label)
        self.compact_time_label = QLabel("⏱ 00:00", bar)
        self.compact_time_label.setObjectName("metricPill")
        top.addWidget(self.compact_time_label)
        top.addStretch(1)
        self.compact_expand_btn = QPushButton("ขยายกลับ", bar)
        top.addWidget(self.compact_expand_btn)
        layout.addLayout(top)

        self.compact_chips_label = QLabel("ไม่มี action ค้างอยู่", bar)
        self.compact_chips_label.setObjectName("placeholder")
        self.compact_chips_label.setWordWrap(True)
        layout.addWidget(self.compact_chips_label)

        self.compact_action_label = QLabel("ล่าสุด: —", bar)
        self.compact_action_label.setWordWrap(True)
        layout.addWidget(self.compact_action_label)

        self.compact_text_label = QLabel("", bar)
        self.compact_text_label.setWordWrap(True)
        self.compact_text_label.setMaximumHeight(44)
        layout.addWidget(self.compact_text_label)

        row = QHBoxLayout()
        self.compact_pause_btn = QPushButton("พัก", bar)
        self.compact_pause_btn.setObjectName("primaryButton")
        row.addWidget(self.compact_pause_btn, 1)
        self.compact_cancel_btn = QPushButton("ยกเลิก", bar)
        self.compact_cancel_btn.setObjectName("dangerButton")
        row.addWidget(self.compact_cancel_btn, 1)
        layout.addLayout(row)
        return bar

    # ------------------------------------------------------------------ bottom
    def _build_bottom_bar(self) -> QWidget:
        bar = QWidget(self)
        self.bottom_bar = bar
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        hint = QLabel(
            "F9 = หยุดฉุกเฉิน  |  คลิกที่แอประหว่างเล่น = เกมหยุดชั่วคราวอัตโนมัติ", bar
        )
        hint.setStyleSheet("color: #7c8596;")
        layout.addWidget(hint)
        layout.addStretch(1)
        self.open_latest_btn = QPushButton("เปิดโฟลเดอร์รันล่าสุด", bar)
        self.open_runs_btn = QPushButton("เปิดโฟลเดอร์ runs", bar)
        layout.addWidget(self.open_latest_btn)
        layout.addWidget(self.open_runs_btn)
        return bar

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
        self.model_combo.currentIndexChanged.connect(self._on_model_combo_changed)
        self.model_field.editingFinished.connect(self._on_model_field_finished)
        self.refresh_windows_btn.clicked.connect(self.refresh_windows)
        self.refresh_models_btn.clicked.connect(self._update_model_caps)
        self.compact_btn.clicked.connect(lambda: self._set_compact(True))
        self.compact_expand_btn.clicked.connect(lambda: self._set_compact(False))

        # ---- game tab (profile form) ----
        for w in (self.prof_name_edit, self.prof_process_edit, self.prof_title_edit):
            w.textChanged.connect(self._on_profile_form_changed)
        for w in self.binding_edits.values():
            w.textChanged.connect(self._on_profile_form_changed)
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
        want = bool(self.cfg.always_on_top or self._compact_mode)
        was_visible = self.isVisible()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, want)
        if was_visible:
            self.show()

    # ================================================================== profiles
    def _init_profiles(self) -> None:
        profiles = self.profile_store.load_all()
        self.profiles = profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.name, p.id)
        self.profile_combo.setCurrentIndex(0)
        self.profile_combo.blockSignals(False)
        if profiles:
            self._load_profile_into_form(profiles[0])

    def _current_profile(self) -> Profile | None:
        pid = self.profile_combo.currentData()
        if not pid:
            return None
        prof = self.profile_store.get(str(pid))
        if prof is None:
            for p in BUILTIN_PROFILES():
                if p.id == pid:
                    return p
        return prof

    def _on_profile_selected(self, index: int) -> None:
        if self._loading_profile or index < 0:
            return
        pid = self.profile_combo.itemData(index)
        if not pid:
            return
        prof = self.profile_store.get(str(pid))
        if prof is not None:
            self._load_profile_into_form(prof)

    def _load_profile_into_form(self, prof: Profile) -> None:
        self._loading_profile = True
        try:
            self.prof_id_edit.setText(prof.id)
            self.prof_name_edit.setText(prof.name)
            self.prof_process_edit.setText(prof.process_match)
            self.prof_title_edit.setText(prof.title_contains)
            for name, cb in self.pack_checks.items():
                cb.setChecked(name in (prof.packs or []))
            bindings = prof.effective_bindings()
            for name, edit in self.binding_edits.items():
                edit.setText(bindings.get(name, ""))
            idx = self.cursor_combo.findData(prof.cursor_mode)
            self.cursor_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.online_risk_check.setChecked(bool(prof.online_risk))
            self.allow_raw_keys_check.setChecked(bool(prof.allow_raw_keys))
            self.prompt_extra_edit.setPlainText(prof.system_prompt_extra or "")
            self.advanced_edit.setPlainText(json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))
        finally:
            self._loading_profile = False
        self.delete_profile_btn.setEnabled(prof.id not in BUILTIN_IDS)

    def _collect_profile_from_form(self) -> Profile:
        base = self._current_profile()
        pid = base.id if base is not None else "generic"
        bindings: dict[str, str] = {}
        for name, edit in self.binding_edits.items():
            value = edit.text().strip().lower()
            if value:
                bindings[name] = value
        packs = [name for name, cb in self.pack_checks.items() if cb.isChecked()]
        return Profile(
            id=pid,
            name=self.prof_name_edit.text().strip() or pid,
            process_match=self.prof_process_edit.text().strip(),
            title_contains=self.prof_title_edit.text().strip(),
            packs=packs,
            bindings=bindings,
            cursor_mode=str(self.cursor_combo.currentData() or "captured"),
            system_prompt_extra=self.prompt_extra_edit.toPlainText(),
            online_risk=self.online_risk_check.isChecked(),
            allow_raw_keys=self.allow_raw_keys_check.isChecked(),
            overrides=dict(base.overrides) if base is not None else {},
        )

    def _on_profile_form_changed(self, *args: Any) -> None:
        if self._loading_profile:
            return
        prof = self._collect_profile_from_form()
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(prof.id)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        if not self.advanced_edit.hasFocus():
            self._loading_profile = True
            try:
                self.advanced_edit.setPlainText(json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))
            finally:
                self._loading_profile = False

    def _on_save_profile_clicked(self) -> None:
        prof = self._collect_profile_from_form()
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(prof.id)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        self.banner.show_banner("success", f"บันทึกโปรไฟล์ '{prof.name}' แล้ว")

    def _reload_profiles(self, select_id: str | None = None) -> None:
        profiles = self.profile_store.load_all()
        self.profiles = profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.name, p.id)
        if select_id is None:
            select_id = "generic"
        idx = self.profile_combo.findData(select_id)
        if idx < 0 and profiles:
            idx = 0
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)
        if idx >= 0:
            prof = profiles[idx]
            self._load_profile_into_form(prof)

    def _on_duplicate_profile(self) -> None:
        base = self._collect_profile_from_form()
        existing = {p.id for p in self.profile_store.load_all()}
        new_id = f"{base.id}_copy"
        n = 2
        while new_id in existing:
            new_id = f"{base.id}_copy{n}"
            n += 1
        new_prof = Profile(
            id=new_id,
            name=f"{base.name} (สำเนา)",
            process_match=base.process_match,
            title_contains=base.title_contains,
            packs=list(base.packs),
            bindings=dict(base.bindings),
            cursor_mode=base.cursor_mode,
            system_prompt_extra=base.system_prompt_extra,
            online_risk=base.online_risk,
            allow_raw_keys=base.allow_raw_keys,
            overrides=dict(base.overrides),
        )
        self.profile_store.save(new_prof)
        self._reload_profiles(select_id=new_id)
        self.banner.show_banner("success", f"สร้างโปรไฟล์ '{new_prof.name}' แล้ว")

    def _on_delete_profile(self) -> None:
        cur = self._current_profile()
        if cur is None:
            return
        if cur.id in BUILTIN_IDS:
            self.banner.show_banner("warn", "ลบโปรไฟล์ในตัวไม่ได้")
            return
        resp = QMessageBox.question(
            self,
            "ลบโปรไฟล์",
            f"ต้องการลบโปรไฟล์ '{cur.name}' ใช่หรือไม่?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        self.profile_store.delete(cur.id)
        self._reload_profiles(select_id="generic")
        self.banner.show_banner("info", f"ลบโปรไฟล์ '{cur.name}' แล้ว")

    def _on_apply_json(self) -> None:
        cur = self._current_profile()
        pid = cur.id if cur is not None else "generic"
        try:
            data = json.loads(self.advanced_edit.toPlainText())
            if not isinstance(data, dict):
                raise ValueError("JSON ต้องเป็น object")
            data["id"] = pid
            prof = Profile.from_dict(data)
        except Exception as exc:
            self.banner.show_banner("error", f"JSON ไม่ถูกต้อง: {exc}")
            return
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(pid)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        self._load_profile_into_form(prof)
        self.banner.show_banner("success", "บันทึกโปรไฟล์จาก JSON แล้ว")

    # ================================================================== windows
    def refresh_windows(self) -> None:
        try:
            windows = list_windows(exclude_pid=os.getpid())
        except Exception:
            windows = []
        self._windows = list(windows)
        current = self._selected_hwnd()
        self.window_combo.blockSignals(True)
        self.window_combo.clear()
        select_idx = -1
        for i, info in enumerate(windows):
            self.window_combo.addItem(info.label(), int(info.hwnd))
            if current is not None and int(info.hwnd) == current:
                select_idx = i
        if windows:
            self.window_combo.setCurrentIndex(select_idx if select_idx >= 0 else 0)
        self.window_combo.blockSignals(False)
        if windows and select_idx < 0:
            self._on_window_changed(self.window_combo.currentIndex())
        self._update_controls()

    def refresh_windows_list(self) -> None:
        self.refresh_windows()

    def _selected_hwnd(self) -> int | None:
        data = self.window_combo.currentData()
        if data is None:
            return None
        try:
            return int(data)
        except (TypeError, ValueError):
            return None

    def _current_window_info(self) -> WindowInfo | None:
        hwnd = self._selected_hwnd()
        if hwnd is None:
            return None
        for info in self._windows:
            if int(info.hwnd) == hwnd:
                return info
        return None

    def _on_window_changed(self, index: int) -> None:
        info = self._current_window_info()
        if info is not None:
            try:
                suggestion = self.profile_store.suggest_for_process(info.process, info.title)
            except Exception:
                suggestion = None
            if suggestion is not None:
                idx = self.profile_combo.findData(suggestion.id)
                if idx >= 0 and idx != self.profile_combo.currentIndex():
                    self.profile_combo.setCurrentIndex(idx)
        self._update_controls()

    # ================================================================== models
    def _sync_model_field(self, name: str) -> None:
        self._loading_config = True
        try:
            self.model_field.setText(name)
        finally:
            self._loading_config = False

    def _on_model_combo_changed(self, index: int) -> None:
        if self._loading_config or index < 0:
            return
        name = self.model_combo.itemData(index)
        if not name:
            return
        name = str(name)
        self._model_name = name
        caps = self._model_caps.get(name)
        self._model_ok = bool(caps and "vision" in caps and "tools" in caps)
        self.cfg.model = name
        self._sync_model_field(name)
        save_config(self.config_path, self.cfg)
        self._update_controls()

    def _on_model_field_finished(self) -> None:
        if self._loading_config:
            return
        name = self.model_field.text().strip()
        if not name or name == self._model_name:
            return
        self._model_name = name
        self._model_ok = False
        self.cfg.model = name
        idx = self.model_combo.findData(name)
        self.model_combo.blockSignals(True)
        if idx < 0:
            self.model_combo.addItem(name, name)
            idx = self.model_combo.count() - 1
        self.model_combo.setCurrentIndex(idx)
        self.model_combo.blockSignals(False)
        save_config(self.config_path, self.cfg)
        self._update_controls()

    def _update_model_caps(self) -> None:
        self.refresh_models()

    def refresh_models(self) -> None:
        url = self.ollama_url_edit.text().strip() or self.cfg.ollama_url
        client = OllamaClient(url, timeout_s=1.5)
        try:
            try:
                models = client.list_models()
            except Exception as exc:
                self._ollama_ok = False
                self._model_ok = False
                self.ollama_label.setText("Ollama ✗")
                self.ollama_label.setStyleSheet("color: #d9534f; font-weight: 600;")
                self.ollama_label.setToolTip(f"เชื่อมต่อ Ollama ไม่ได้: {exc}")
                self._update_controls()
                return
            caps_by_name: dict[str, list[str]] = {}
            for m in models:
                try:
                    caps = client.capabilities(m.name)
                except Exception:
                    caps = list(m.capabilities or [])
                caps_by_name[m.name] = caps
        finally:
            client.close()

        self._ollama_ok = True
        self._model_caps.update(caps_by_name)
        current = self._model_name or self.cfg.model
        self._loading_config = True
        try:
            self.model_combo.clear()
            chosen = -1
            for m in models:
                caps = caps_by_name.get(m.name, [])
                ok = "vision" in caps and "tools" in caps
                label = m.name if ok else f"{m.name} (ไม่มี vision/tools)"
                self.model_combo.addItem(label, m.name)
                if m.name == current:
                    chosen = self.model_combo.count() - 1
            if chosen < 0:
                self.model_combo.addItem(f"{current} (ไม่มี vision/tools)", current)
                chosen = self.model_combo.count() - 1
            self.model_combo.setCurrentIndex(chosen)
            name = str(self.model_combo.itemData(chosen) or current)
        finally:
            self._loading_config = False

        self._model_name = name
        self.cfg.model = name
        save_config(self.config_path, self.cfg)
        caps = self._model_caps.get(name, [])
        self._model_ok = "vision" in caps and "tools" in caps
        self.ollama_label.setText("Ollama ✓")
        self.ollama_label.setStyleSheet("color: #3fb950; font-weight: 600;")
        if self._model_ok:
            self.ollama_label.setToolTip("Ollama พร้อมใช้งาน")
        else:
            missing = [c for c in ("vision", "tools") if c not in caps]
            tip = "โมเดลไม่รองรับ: " + ", ".join(missing) if missing else "ไม่พบข้อมูลความสามารถของโมเดล"
            self.ollama_label.setToolTip(tip)
        self._sync_model_field(name)
        self._update_controls()

    # ================================================================== controls
    def _has_job(self) -> bool:
        return self._orch is not None or self._countdown_left > 0

    def _update_controls(self) -> None:
        if self._loading_config:
            return
        state = self._current_state
        has_job = self._has_job()
        self.goal_edit.setReadOnly(has_job)
        awaiting = state == "waiting_user" and self._orch is not None
        self.instr_edit.setPlaceholderText("พิมพ์คำตอบให้โมเดล…" if awaiting else "คำสั่งเพิ่มให้โมเดล…")
        self.send_btn.setText("ตอบ" if awaiting else "ส่ง")
        self.send_btn.setEnabled(has_job and self._orch is not None)

        if state == "running":
            self.pause_btn.setText("พัก")
            pause_enabled = self._orch is not None
        elif state == "paused":
            self.pause_btn.setText("เล่นต่อ")
            pause_enabled = self._orch is not None
        elif state == "waiting_user":
            self.pause_btn.setText("ตอบ/เล่นต่อ" if self._answer_pending else "พัก")
            pause_enabled = self._orch is not None and self._answer_pending
        else:
            self.pause_btn.setText("พัก")
            pause_enabled = False
        self.pause_btn.setEnabled(pause_enabled)
        self.compact_pause_btn.setText(self.pause_btn.text())
        self.compact_pause_btn.setEnabled(pause_enabled)
        self.cancel_btn.setEnabled(has_job)
        self.compact_cancel_btn.setEnabled(has_job)

        goal_ok = bool(self.goal_edit.text().strip())
        hwnd_ok = self._selected_hwnd() is not None
        can_start = (not has_job) and goal_ok and hwnd_ok and bool(self._model_ok)
        self.start_btn.setEnabled(can_start)
        self.goal_edit.setEnabled(not self._countdown_active())
        self.start_btn.setToolTip("" if can_start else self._start_disabled_reason(goal_ok, hwnd_ok, has_job))

    def _countdown_active(self) -> bool:
        return self._countdown_left > 0

    def _start_disabled_reason(self, goal_ok: bool, hwnd_ok: bool, has_job: bool) -> str:
        if has_job:
            return "มีงานกำลังทำงานอยู่"
        if not goal_ok:
            return "พิมพ์เป้าหมายก่อนกดเริ่ม"
        if not hwnd_ok:
            return "เลือกหน้าต่างเกมก่อน"
        if not self._model_ok:
            return "โมเดลไม่พร้อม (ต้องเชื่อมต่อ Ollama และมี vision + tools)"
        return ""

    # ================================================================== start flow
    def _on_start(self) -> None:
        goal = self.goal_edit.text().strip()
        hwnd = self._selected_hwnd()
        prof = self._current_profile()
        if not goal:
            self.banner.show_banner("warn", "พิมพ์เป้าหมายก่อนกดเริ่ม")
            return
        if hwnd is None:
            self.banner.show_banner("warn", "เลือกหน้าต่างเกมก่อนกดเริ่ม")
            return
        if not self._model_ok:
            self.banner.show_banner("error", "โมเดลไม่พร้อม: ต้องเชื่อมต่อ Ollama ได้และมี vision + tools")
            return
        if prof is None:
            self.banner.show_banner("error", "ไม่พบ profile ที่เลือก")
            return
        if self._has_job() or self._pending_start is not None:
            return
        if (prof.online_risk or prof.allow_raw_keys) and prof.id not in self._confirmed_profiles:
            resp = QMessageBox.question(
                self,
                "ยืนยันความเสี่ยง",
                ONLINE_RISK_WARNING,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if resp != QMessageBox.StandardButton.Yes:
                return
            self._confirmed_profiles.add(prof.id)

        info = self._current_window_info()
        title = info.title if info is not None else (self.window_combo.currentText() or "")
        snapshot_cfg = AppConfig.from_dict(self.cfg.to_dict())
        snapshot_cfg.model = self._model_name
        # keep any unsaved form edits in the profile snapshot
        profile_copy = self._collect_profile_from_form()
        self._pending_start = {
            "goal": goal,
            "hwnd": int(hwnd),
            "title": title,
            "profile": profile_copy,
            "config": snapshot_cfg,
        }
        self._countdown_left = 3
        self.banner.show_banner(
            "info",
            f"เอามือออกจากเมาส์/คีย์บอร์ด — เริ่มใน {self._countdown_left} วินาที (กด ยกเลิก เพื่อหยุด)",
        )
        self._countdown_timer.start()
        self._update_controls()

    def _stop_countdown(self) -> None:
        self._countdown_timer.stop()
        self._countdown_left = 0
        self._pending_start = None

    def _on_countdown_tick(self) -> None:
        if self._countdown_left <= 0 or self._pending_start is None:
            self._stop_countdown()
            return
        self._countdown_left -= 1
        if self._countdown_left > 0:
            self.banner.show_banner(
                "info",
                f"เอามือออกจากเมาส์/คีย์บอร์ด — เริ่มใน {self._countdown_left} วินาที",
            )
            return
        self._countdown_timer.stop()
        pending = self._pending_start
        self._pending_start = None
        self._countdown_left = 0
        self._launch_job(pending)

    def _on_hotkey_pressed(self) -> None:
        orch = self._orch
        if orch is not None:
            try:
                orch.cancel()
            except Exception:
                pass

    def _launch_job(self, pending: dict[str, Any]) -> None:
        goal: str = pending["goal"]
        hwnd: int = pending["hwnd"]
        title: str = pending["title"]
        profile: Profile = pending["profile"]
        cfg: AppConfig = pending["config"]

        try:
            capture = make_capture(hwnd)
        except CaptureError as exc:
            self.banner.show_banner("error", f"จับภาพหน้าต่างเกมไม่ได้: {exc}")
            self._update_controls()
            return
        except Exception as exc:
            self.banner.show_banner("error", f"จับภาพหน้าต่างเกมไม่ได้: {exc}")
            self._update_controls()
            return

        input_backend = DryRunInputBackend() if cfg.dry_run else SendInputBackend()
        client = OllamaClient(cfg.ollama_url, float(cfg.request_timeout_s))
        foreground = RealForeground()

        hotkey: GlobalHotkey | None = None
        hotkey_warning = ""
        if cfg.stop_hotkey_enabled:
            vk = hotkey_vk(cfg.stop_hotkey)
            if vk:
                hotkey = GlobalHotkey(vk, self._on_hotkey_pressed)
            else:
                hotkey_warning = f"ไม่รู้จักปุ่ม hotkey '{cfg.stop_hotkey}' — ไม่ได้ติดตั้งปุ่มหยุดฉุกเฉิน"

        store = RunStore(self.runs_dir, keep=int(cfg.runs_to_keep))
        orch = Orchestrator(
            config=cfg,
            profile=profile,
            target_hwnd=hwnd,
            target_title=title,
            capture=capture,
            input_backend=input_backend,
            client=client,
            registry=self.registry,
            store=store,
            foreground=foreground,
            hotkey=hotkey,
            listener=self._bridge.event.emit,
        )

        self._orch = orch
        self._client = client
        self._capture = capture
        self._hotkey = hotkey
        self._answer_pending = False
        self._pending_question = None
        self._current_state = "idle"
        self.step_log.clear_log()
        self._step_frames.clear()
        self._model_texts.clear()
        self._latest_model_text = ""
        self._latest_action = "—"
        self.latest_action_label.setText("ล่าสุด: —")
        self.compact_action_label.setText("ล่าสุด: —")
        self.model_text_label.setText("(ยังไม่มี)")
        self.compact_text_label.setText("")
        self.intent_chips.set_intents([])
        self.compact_chips_label.setText("ไม่มี action ค้างอยู่")

        try:
            orch.start()
            if hotkey is not None:
                try:
                    hotkey.start()
                except OSError as exc:
                    hotkey_warning = f"ติดตั้งปุ่มหยุดฉุกเฉิน {cfg.stop_hotkey.upper()} ไม่สำเร็จ: {exc}"
            if not orch.start_job(goal):
                raise RuntimeError("start_job ถูกปฏิเสธ")
        except Exception as exc:
            self.banner.show_banner("error", f"เริ่มงานไม่สำเร็จ: {exc}")
            self._cleanup_job()
            return

        warnings: list[str] = []
        if hotkey_warning:
            warnings.append(hotkey_warning)
        if getattr(capture, "kind", "") == "mss" and (cfg.always_on_top or self._compact_mode):
            warnings.append(
                "ใช้ mss จับภาพ: หน้าต่างแอปที่อยู่บนสุดอาจติดไปในภาพที่ AI เห็น — ควรย่อหรือย้ายหน้าต่างแอปไปด้านข้าง"
            )
        if warnings:
            self.banner.show_banner("warn", " | ".join(warnings))
        else:
            self.banner.clear_banner()
        self._update_controls()

    def _cleanup_job(self) -> None:
        orch = self._orch
        self._orch = None
        if orch is not None:
            try:
                orch.shutdown()
            except Exception:
                pass
        hotkey = self._hotkey
        self._hotkey = None
        if hotkey is not None:
            try:
                hotkey.stop()
            except Exception:
                pass
        client = self._client
        self._client = None
        if client is not None:
            try:
                client.close()
            except Exception:
                pass
        capture = self._capture
        self._capture = None
        if capture is not None:
            try:
                capture.close()
            except Exception:
                pass
        self.intent_chips.set_intents([])
        self.compact_chips_label.setText("ไม่มี action ค้างอยู่")
        self._current_state = "idle"
        self._answer_pending = False
        self._update_controls()

    # ================================================================== buttons
    def _on_pause_clicked(self) -> None:
        orch = self._orch
        if orch is None:
            return
        try:
            snap = orch.snapshot()
        except Exception:
            return
        state = snap.get("state")
        if state == "running":
            orch.pause()
        elif state in ("paused", "waiting_user"):
            orch.resume()

    def _on_cancel_clicked(self) -> None:
        if self._countdown_left > 0 or self._pending_start is not None:
            self._stop_countdown()
            self.banner.show_banner("info", "ยกเลิกแล้ว")
            self._update_controls()
            return
        orch = self._orch
        if orch is not None:
            try:
                orch.cancel()
            except Exception:
                pass

    def _on_send_clicked(self) -> None:
        orch = self._orch
        if orch is None:
            return
        text = self.instr_edit.text().strip()
        if not text:
            return
        try:
            snap = orch.snapshot()
            state = snap.get("state")
        except Exception:
            return
        if state == "waiting_user":
            try:
                ok = orch.answer(text)
            except Exception:
                ok = False
            if ok:
                self._answer_pending = True
                self.instr_edit.clear()
            else:
                self.banner.show_banner("error", "ส่งคำตอบไม่สำเร็จ")
            self._update_controls()
        else:
            try:
                ok = orch.send_instruction(text)
            except Exception:
                ok = False
            if ok:
                self.instr_edit.clear()
            else:
                self.banner.show_banner("warn", "ส่งคำสั่งเพิ่มไม่ได้ (ยังไม่มีงานที่กำลังทำงาน)")

    def _on_open_runs(self) -> None:
        self._open_folder(self.runs_dir)

    def _on_open_latest_run(self) -> None:
        store = RunStore(self.runs_dir, keep=int(self.cfg.runs_to_keep))
        latest = store.latest_dir()
        if latest is None:
            self.banner.show_banner("info", "ยังไม่มีโฟลเดอร์รัน")
            return
        self._open_folder(latest)

    def _open_folder(self, path: Path) -> None:
        try:
            path.mkdir(parents=True, exist_ok=True)
            startfile = getattr(os, "startfile", None)
            if startfile is None:
                raise OSError("เปิดโฟลเดอร์ได้เฉพาะบน Windows")
            startfile(str(path))
        except Exception as exc:
            self.banner.show_banner("error", f"เปิดโฟลเดอร์ไม่สำเร็จ: {exc}")

    def _on_step_entry_clicked(self, entry: dict[str, Any]) -> None:
        step = entry.get("step")
        image = self._step_frames.get(int(step)) if isinstance(step, int) else None
        dialog = StepDetailDialog(entry, image, self)
        dialog.exec()

    # ================================================================== events
    def _set_status_pill(self, text: str, color: str) -> None:
        self.status_label.setText(text)
        self.status_label.setStyleSheet(f"color: {color};")
        self.compact_status_label.setText(text)
        self.compact_status_label.setStyleSheet(f"color: {color};")

    def _apply_snapshot(self, snap: dict[str, Any]) -> None:
        state = str(snap.get("state") or "idle")
        reason = snap.get("pause_reason")
        busy = bool(snap.get("model_busy"))
        elapsed = float(snap.get("active_elapsed") or 0.0)
        steps = int(snap.get("steps") or 0)
        max_steps = int(snap.get("max_steps") or self.cfg.max_steps)

        self._current_state = state
        self._pause_reason = reason if isinstance(reason, str) else None
        self._elapsed_now = elapsed

        if state == "running" and busy:
            text = "● RUNNING ⟳ กำลังคิด…"
            color = STATE_COLORS["thinking"]
        elif state == "paused":
            rtxt = REASON_TEXT.get(str(reason), str(reason or ""))
            text = STATE_TEXT["paused"] + (f" — {rtxt}" if rtxt else "")
            color = STATE_COLORS["paused"]
        elif state == "waiting_user":
            text = "● WAITING_USER — รอคำตอบ"
            color = STATE_COLORS["waiting_user"]
        else:
            text = STATE_TEXT.get(state, f"● {state.upper()}")
            color = STATE_COLORS.get(state, "#9aa3b2")
        self._set_status_pill(text, color)

        time_txt = f"⏱ {format_elapsed(elapsed)}"
        self.time_label.setText(time_txt)
        self.compact_time_label.setText(time_txt)
        self.steps_label.setText(f"ก้าว {steps}/{max_steps}")
        if state == "idle":
            self.intent_chips.set_intents([])
            self.compact_chips_label.setText("ไม่มี action ค้างอยู่")
        self._update_controls()

    def _on_event(self, name: str, payload: Any) -> None:
        payload = payload if isinstance(payload, dict) else {}
        if name == "state":
            prev = self._current_state
            state = str(payload.get("state") or "idle")
            if state == "running" and prev != "running":
                self._answer_pending = False
            if state == "waiting_user":
                q = payload.get("pending_question")
                if isinstance(q, str) and q:
                    self._pending_question = q
            if state == "idle":
                self._pending_question = None
            self._apply_snapshot(payload)
            return

        if name == "frame":
            image = payload.get("image")
            step = payload.get("step")
            if image is not None:
                self.preview.set_frame(image)
                if isinstance(step, int):
                    self._step_frames[step] = image
                    if len(self._step_frames) > 400:
                        oldest = min(self._step_frames)
                        self._step_frames.pop(oldest, None)
            return

        if name == "model_text":
            text = str(payload.get("text") or "").strip()
            step = payload.get("step")
            if text:
                self._latest_model_text = text
                self.model_text_label.setText(text)
                self.compact_text_label.setText(text)
                if isinstance(step, int):
                    self._model_texts[step] = text
                    self.step_log.set_model_text(step, text)
            return

        if name == "tool":
            step = int(payload.get("step") or 0)
            tool_name = str(payload.get("name") or "?")
            args = payload.get("args")
            result = payload.get("result")
            self.step_log.add_tool(step, tool_name, args, result, self._elapsed_now)
            ok = True
            if isinstance(result, dict):
                ok = bool(result.get("ok", True))
            mark = "✓" if ok else "✗"
            from .widgets import format_args

            args_txt = format_args(args)
            latest = f"ล่าสุด: {tool_name}({args_txt}) {mark}"
            self._latest_action = latest
            self.latest_action_label.setText(latest)
            self.compact_action_label.setText(latest)
            return

        if name == "question":
            text = str(payload.get("text") or "")
            self._pending_question = text
            self.banner.show_banner("info", f"คำถามจากโมเดล: {text}")
            return

        if name == "banner":
            kind = str(payload.get("kind") or "info")
            text = str(payload.get("text") or "")
            if text:
                self.banner.show_banner(kind, text)
            return

        if name == "instruction_queued":
            if self._current_state != "waiting_user":
                self.instr_edit.clear()
            return

        if name == "done":
            status = str(payload.get("status") or "finished")
            summary = str(payload.get("summary") or "")
            steps = int(payload.get("steps") or 0)
            elapsed = float(payload.get("elapsed") or 0.0)
            label = DONE_TEXT.get(status, status)
            if status == "cancelled":
                self.banner.show_banner("info", f"ยกเลิกแล้ว — {summary}" if summary else "ยกเลิกแล้ว")
            elif status == "finished":
                self.banner.show_banner(
                    "success",
                    f"เสร็จสิ้น: {summary} (ก้าว {steps} · {format_elapsed(elapsed)})",
                )
            else:
                self.banner.show_banner(
                    "warn",
                    f"จบงาน ({label}): {summary} (ก้าว {steps} · {format_elapsed(elapsed)})",
                )
            self.step_log.add_text_marker(steps, f"{label}: {summary}" if summary else label)
            self._accounting_done(payload)
            self._set_status_pill("● IDLE", STATE_COLORS["idle"])
            self._current_state = "idle"
            self._pause_reason = None
            self._answer_pending = False
            self._pending_question = None
            self._elapsed_now = elapsed
            self._update_controls()
            QTimer.singleShot(0, self._cleanup_job)
            return

    def _accounting_done(self, payload: dict[str, Any]) -> None:
        elapsed = float(payload.get("elapsed") or 0.0)
        steps = int(payload.get("steps") or 0)
        self._elapsed_now = elapsed
        t = f"⏱ {format_elapsed(elapsed)}"
        self.time_label.setText(t)
        self.compact_time_label.setText(t)
        self.steps_label.setText(f"ก้าว {steps}/{int(self.cfg.max_steps)}")
        self.intent_chips.set_intents([])
        self.compact_chips_label.setText("ไม่มี action ค้างอยู่")

    def _on_tick(self) -> None:
        orch = self._orch
        if orch is None:
            return
        try:
            snap = orch.snapshot()
        except Exception:
            return
        self._apply_snapshot(snap)
        try:
            intents = orch.active_intents()
        except Exception:
            intents = []
        if intents:
            self.intent_chips.set_intents(intents)
            self.compact_chips_label.setText(intents_to_text(intents))
        else:
            self.intent_chips.set_intents([])
            self.compact_chips_label.setText("ไม่มี action ค้างอยู่")

    # ================================================================== compact
    def _geometry_b64(self) -> str:
        try:
            return bytes(self.saveGeometry().toBase64()).decode("ascii")
        except Exception:
            return ""

    def _restore_geometry_b64(self, value: str) -> bool:
        if not value:
            return False
        try:
            return bool(self.restoreGeometry(QByteArray.fromBase64(value.encode("ascii"))))
        except Exception:
            return False

    def _set_compact(self, compact: bool) -> None:
        compact = bool(compact)
        if self._compact_applied and compact == self._compact_mode:
            return

        if compact:
            if self.isVisible():
                geom = self._geometry_b64()
                if geom:
                    self._normal_geometry_b64 = geom
                    self.cfg.window_geometry = geom
        elif self._compact_mode:
            geom = self._geometry_b64()
            if geom:
                self.cfg.compact_geometry = geom

        self._compact_mode = compact
        self._compact_applied = True

        for widget in (
            self.top_bar,
            self.left_panel,
            self.tabs,
            self.right_panel,
            self.intent_panel,
            self.step_log,
            self.goal_row,
            self.bottom_bar,
        ):
            widget.setVisible(not compact)
        self._compact_bar.setVisible(compact)

        self.cfg.compact_mode = compact
        if compact:
            if not self._restore_geometry_b64(self.cfg.compact_geometry):
                self.resize(420, 340)
        else:
            restore = self._normal_geometry_b64 or self.cfg.window_geometry
            if not self._restore_geometry_b64(restore):
                self.resize(1280, 800)
        self._apply_always_on_top()
        if self.isVisible():
            self.show()
        save_config(self.config_path, self.cfg)
        self._update_controls()

    # ================================================================== close
    def _save_geometry_state(self) -> None:
        geom = self._geometry_b64()
        if self._compact_mode:
            self.cfg.compact_mode = True
            if geom:
                self.cfg.compact_geometry = geom
        else:
            self.cfg.compact_mode = False
            if geom:
                self.cfg.window_geometry = geom

    def closeEvent(self, event) -> None:  # noqa: N802
        has_job = self._orch is not None or self._countdown_left > 0
        if has_job:
            resp = QMessageBox.question(
                self,
                "ยืนยันปิด",
                "มีงานกำลังทำงานอยู่ ต้องการยกเลิกและปิดแอปหรือไม่?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if resp != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        self._caps_timer.stop()
        self._tick_timer.stop()
        self._stop_countdown()
        orch = self._orch
        if orch is not None:
            try:
                orch.cancel()
            except Exception:
                pass
        self._cleanup_job()
        self._save_geometry_state()
        save_config(self.config_path, self.cfg)
        event.accept()
