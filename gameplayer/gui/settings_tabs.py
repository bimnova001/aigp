"""Settings tabs of the main window (game/profile, model, safety, advanced)."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QCompleter,
    QDoubleSpinBox,
    QFormLayout,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSpinBox,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from ..profiles import BINDING_NAMES
from .constants import BINDING_LABELS, HOTKEY_CHOICES
from .keyboard import KeyboardMapper


class SettingsTabsMixin:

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
        # Searchable process picker: an editable combo whose completer matches
        # anywhere in the name, so typing "java" finds javaw.exe.
        self.prof_process_combo = QComboBox(page)
        self.prof_process_combo.setEditable(True)
        self.prof_process_combo.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.prof_process_combo.setMaxVisibleItems(20)
        self.prof_process_combo.lineEdit().setPlaceholderText("ค้นหา process เช่น javaw.exe")
        self.prof_process_combo.setToolTip(
            "พิมพ์เพื่อค้นหา process ที่กำลังรันอยู่ หรือเลือกจากรายการ (เว้นว่าง = ใช้กับทุกเกม)"
        )
        completer = QCompleter(self.prof_process_combo.model(), self.prof_process_combo)
        completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        completer.setFilterMode(Qt.MatchFlag.MatchContains)
        completer.setCompletionMode(QCompleter.CompletionMode.PopupCompletion)
        self.prof_process_combo.setCompleter(completer)
        self.prof_process_refresh_btn = QPushButton("↻", page)
        self.prof_process_refresh_btn.setToolTip("รีเฟรชรายการ process ที่กำลังรัน")
        self.prof_process_refresh_btn.setFixedWidth(32)
        proc_row = QWidget(page)
        proc_layout = QHBoxLayout(proc_row)
        proc_layout.setContentsMargins(0, 0, 0, 0)
        proc_layout.setSpacing(4)
        proc_layout.addWidget(self.prof_process_combo, 1)
        proc_layout.addWidget(self.prof_process_refresh_btn)
        self.prof_title_edit = QLineEdit(page)
        self.prof_title_edit.setPlaceholderText("เช่น Minecraft (optional)")
        self.prof_title_edit.setToolTip("ตัวกรองเพิ่มเติม: ต้องเป็นส่วนหนึ่งของชื่อหน้าต่าง (ไม่สนตัวพิมพ์เล็ก/ใหญ่)")
        self.use_window_btn = QPushButton("ใช้ process จากหน้าต่างที่เลือก", page)
        self.use_window_btn.setToolTip("เติม process_match ให้ตรงกับหน้าต่างเกมที่เลือกแถวบนสุด")
        form.addRow("ID", self.prof_id_edit)
        form.addRow("ชื่อ profile", self.prof_name_edit)
        form.addRow("process_match", proc_row)
        form.addRow("title_contains", self.prof_title_edit)
        form.addRow("", self.use_window_btn)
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
        kb_hint = QLabel(
            "คลิกปุ่มบนคีย์บอร์ดด้านล่าง แล้วเลือก action หรือพิมพ์ชื่อ action เองก็ได้ "
            "(เช่น ใช้ skill ๆลๆ) — เลือกเสร็จบันทึกโปรไฟล์อัตโนมัติ",
            page,
        )
        kb_hint.setObjectName("placeholder")
        kb_hint.setWordWrap(True)
        layout.addWidget(kb_hint)
        self.keyboard = KeyboardMapper(page)
        layout.addWidget(self.keyboard)

        self.binding_text_toggle = QPushButton("แก้ไขด้วยข้อความ ▾", page)
        self.binding_text_toggle.setCheckable(True)
        self.binding_text_toggle.setToolTip("แสดง/ซ่อนช่องพิมพ์ชื่อปุ่มของแต่ละ action")
        layout.addWidget(self.binding_text_toggle)

        self.binding_text_box = QWidget(page)
        bind_layout = QGridLayout(self.binding_text_box)
        bind_layout.setContentsMargins(0, 0, 0, 0)
        bind_layout.setSpacing(5)
        self.binding_edits: dict[str, QLineEdit] = {}
        for i, name in enumerate(BINDING_NAMES):
            lbl = QLabel(BINDING_LABELS.get(name, name), self.binding_text_box)
            edit = QLineEdit(self.binding_text_box)
            edit.setPlaceholderText("เช่น w, space, mouse_left (เว้นว่าง = ไม่ใช้ปุ่ม)")
            self.binding_edits[name] = edit
            col = (i % 2) * 2
            row = i // 2
            bind_layout.addWidget(lbl, row, col)
            bind_layout.addWidget(edit, row, col + 1)
        self.binding_text_box.setVisible(False)
        layout.addWidget(self.binding_text_box)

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

        io_buttons = QHBoxLayout()
        self.export_profile_btn = QPushButton("ส่งออก (Export)", page)
        self.export_profile_btn.setToolTip("บันทึกโปรไฟล์ปัจจุบันเป็นไฟล์ JSON เพื่อสำรองหรือส่งต่อ")
        self.import_profile_btn = QPushButton("นำเข้า (Import)", page)
        self.import_profile_btn.setToolTip("โหลดโปรไฟล์จากไฟล์ JSON — จะได้ id ใหม่และไม่ทับโปรไฟล์เดิม")
        io_buttons.addWidget(self.export_profile_btn)
        io_buttons.addWidget(self.import_profile_btn)
        io_buttons.addStretch(1)
        layout.addLayout(io_buttons)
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
