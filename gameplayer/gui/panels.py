"""Layout regions of the main window: top bar, preview column, intents/log, compact bar."""
from __future__ import annotations

from PySide6.QtWidgets import (
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from .widgets import BannerLabel, IntentChips, PreviewLabel, StepLogWidget, WindowGallery


class PanelsMixin:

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

    # ------------------------------------------------------------------ middle
    def _build_middle_panel(self) -> QWidget:
        panel = QWidget(self)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        # ---- open-window filmstrip with previews (pick the target in one click)
        self.window_gallery_box = QWidget(panel)
        gallery_layout = QVBoxLayout(self.window_gallery_box)
        gallery_layout.setContentsMargins(0, 0, 0, 0)
        gallery_layout.setSpacing(4)
        gallery_head = QHBoxLayout()
        gallery_head.setContentsMargins(0, 0, 0, 0)
        gallery_head.addWidget(self._section_title("หน้าต่างที่เปิดอยู่"))
        gallery_head.addStretch(1)
        self.gallery_refresh_btn = QPushButton("↻", self.window_gallery_box)
        self.gallery_refresh_btn.setToolTip("รีเฟรชรายการหน้าต่างและภาพตัวอย่าง")
        self.gallery_refresh_btn.setFixedWidth(32)
        gallery_head.addWidget(self.gallery_refresh_btn)
        gallery_layout.addLayout(gallery_head)

        self.window_gallery = WindowGallery(self.window_gallery_box)
        gallery_layout.addWidget(self.window_gallery)
        layout.addWidget(self.window_gallery_box)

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
