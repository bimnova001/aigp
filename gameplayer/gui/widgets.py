"""Reusable Qt widgets for the main window."""
from __future__ import annotations

import json
from typing import Any

from PIL import Image
from PySide6.QtCore import QObject, QSize, Qt, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPixmap
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QListView,
    QPlainTextEdit,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from ..models import ActiveIntentInfo, WindowInfo
from ..prompts import format_elapsed

CHANNEL_SYMBOLS = {"move": "▶", "look": "👁", "attack": "⚔", "use": "✋"}

BANNER_COLORS = {
    "info": ("#1b2f4d", "#4c9aff", "#dbeafe"),
    "warn": ("#3d3112", "#d29922", "#f8e6b0"),
    "error": ("#4a1e1e", "#d9534f", "#ffd9d6"),
    "success": ("#163a26", "#3fb950", "#ccf5d8"),
}


def format_args(args: Any) -> str:
    if not isinstance(args, dict):
        return ""
    parts: list[str] = []
    for key, value in args.items():
        if isinstance(value, str):
            parts.append(f"{key}={value}" if key not in ("direction",) else str(value))
        elif isinstance(value, bool):
            parts.append(f"{key}={'true' if value else 'false'}")
        elif isinstance(value, float) and value.is_integer():
            parts.append(f"{key}={int(value)}")
        else:
            parts.append(f"{key}={value}")
    return ", ".join(parts)


def format_intent_chip(intent: ActiveIntentInfo) -> str:
    symbol = CHANNEL_SYMBOLS.get(intent.channel, "●")
    args_txt = format_args(intent.args)
    base = f"{symbol} {intent.tool}({args_txt}) {intent.age_s:.1f} วิ"
    if intent.cap_remaining_s is not None:
        base += f" / เพดาน {intent.cap_remaining_s:.0f}"
    return base


def intents_to_text(intents: list[ActiveIntentInfo]) -> str:
    if not intents:
        return "ไม่มี action ค้างอยู่"
    return "  |  ".join(format_intent_chip(it) for it in intents)


def pil_to_pixmap(image: Image.Image) -> QPixmap:
    rgb = image.convert("RGB")
    data = rgb.tobytes("raw", "RGB")
    qimg = QImage(data, rgb.width, rgb.height, rgb.width * 3, QImage.Format.Format_RGB888).copy()
    return QPixmap.fromImage(qimg)


def _short(text: str, limit: int) -> str:
    text = " ".join(str(text or "").split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


class WindowGallery(QListWidget):
    """Horizontal filmstrip of open windows, each with a thumbnail preview."""

    window_selected = Signal(object)  # WindowInfo
    THUMB_SIZE = QSize(288, 162)
    GRID_SIZE = QSize(316, 216)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setViewMode(QListView.ViewMode.IconMode)
        self.setFlow(QListView.Flow.LeftToRight)
        self.setWrapping(False)
        self.setResizeMode(QListView.ResizeMode.Adjust)
        self.setMovement(QListView.Movement.Static)
        self.setIconSize(self.THUMB_SIZE)
        self.setGridSize(self.GRID_SIZE)
        self.setSpacing(4)
        self.setUniformItemSizes(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setFixedHeight(240)
        self.itemClicked.connect(self._on_item_clicked)
        self._windows: list[WindowInfo] = []
        self._thumbs: dict[int, QPixmap] = {}
        self._placeholder_icon = self._make_placeholder_icon()

    def _make_placeholder_icon(self) -> QIcon:
        pix = QPixmap(self.THUMB_SIZE)
        pix.fill(QColor("#0b0d11"))
        painter = QPainter(pix)
        try:
            painter.setPen(QColor("#3a4354"))
            painter.drawRect(0, 0, pix.width() - 1, pix.height() - 1)
            painter.setPen(QColor("#7c8596"))
            painter.drawText(
                pix.rect(),
                int(Qt.AlignmentFlag.AlignCenter),
                "ไม่มีภาพตัวอย่าง",
            )
        finally:
            painter.end()
        return QIcon(pix)

    def set_windows(self, windows: list[WindowInfo], thumbs: dict[int, QPixmap] | None = None) -> None:
        self._windows = list(windows)
        thumbs = thumbs or {}
        self._thumbs = {
            int(hwnd): pix for hwnd, pix in thumbs.items() if pix is not None
        }
        self.blockSignals(True)
        try:
            self.clear()
            for info in self._windows:
                hwnd = int(info.hwnd)
                pix = self._thumbs.get(hwnd)
                item = QListWidgetItem(
                    QIcon(pix) if pix is not None else self._placeholder_icon,
                    f"{_short(info.title, 36)}\n{info.process or '?'}",
                )
                item.setData(Qt.ItemDataRole.UserRole, info)
                item.setToolTip(f"{info.title}\n{info.process} (hwnd {info.hwnd})")
                self.addItem(item)
            if not self._windows:
                placeholder = QListWidgetItem("ไม่พบหน้าต่างที่เปิดอยู่")
                placeholder.setFlags(Qt.ItemFlag.NoItemFlags)
                self.addItem(placeholder)
        finally:
            self.blockSignals(False)

    def set_thumbnail(self, hwnd: int, pix: QPixmap) -> bool:
        """Replace one card's placeholder with its freshly captured thumbnail."""
        hwnd = int(hwnd)
        self._thumbs[hwnd] = pix
        for i in range(self.count()):
            item = self.item(i)
            info = item.data(Qt.ItemDataRole.UserRole)
            if isinstance(info, WindowInfo) and int(info.hwnd) == hwnd:
                item.setIcon(QIcon(pix))
                return True
        return False

    def thumbnail(self, hwnd: int) -> QPixmap | None:
        return self._thumbs.get(int(hwnd))

    def windows(self) -> list[WindowInfo]:
        return list(self._windows)

    def select_hwnd(self, hwnd: int | None) -> bool:
        if hwnd is None:
            return False
        for i in range(self.count()):
            info = self.item(i).data(Qt.ItemDataRole.UserRole)
            if isinstance(info, WindowInfo) and int(info.hwnd) == int(hwnd):
                self.setCurrentRow(i)
                return True
        return False

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        info = item.data(Qt.ItemDataRole.UserRole)
        if isinstance(info, WindowInfo):
            self.window_selected.emit(info)


class EventBridge(QObject):
    """Turns orchestrator listener callbacks (any thread) into queued Qt signals."""

    event = Signal(str, object)

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)


class ThumbnailBridge(QObject):
    """Carries background thumbnail results (PIL images) back to the GUI thread."""

    thumbnail = Signal(int, int, object)  # generation, hwnd, PIL image or None

    def __init__(self, parent: Any = None) -> None:
        super().__init__(parent)


class PreviewLabel(QLabel):
    """Live preview of the processed frame (keeps aspect ratio on resize)."""

    PLACEHOLDER = "ยังไม่มีภาพ"

    def __init__(self, parent: QWidget | None = None, min_size: tuple[int, int] = (320, 180)) -> None:
        super().__init__(parent)
        self._original: QPixmap | None = None
        self.setMinimumSize(min_size[0], min_size[1])
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setStyleSheet(
            "background-color: #0b0d11; border: 1px solid #2e3545; border-radius: 8px; color: #7c8596;"
        )
        self.setText(self.PLACEHOLDER)

    def set_frame(self, pil_image: Image.Image) -> None:
        self._original = pil_to_pixmap(pil_image)
        self._rescale()

    def has_frame(self) -> bool:
        return self._original is not None

    def _rescale(self) -> None:
        if self._original is None:
            self.setText(self.PLACEHOLDER)
            return
        target = self.size()
        if target.width() < 8 or target.height() < 8:
            target = QSize(max(320, self._original.width()), max(180, self._original.height()))
        scaled = self._original.scaled(
            target,
            Qt.AspectRatioMode.KeepAspectRatio,
            Qt.TransformationMode.SmoothTransformation,
        )
        self.setPixmap(scaled)

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._rescale()


class IntentChips(QWidget):
    """Vertical stack of chips, one per active intent."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(6)
        self._labels: list[QLabel] = []
        self._intents: list[ActiveIntentInfo] = []
        self.set_intents([])

    def clear(self) -> None:
        while self._layout.count():
            item = self._layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()
        self._labels = []

    def set_intents(self, intents: list[ActiveIntentInfo]) -> None:
        self._intents = list(intents)
        self.clear()
        if not intents:
            placeholder = QLabel("ไม่มี action ค้างอยู่")
            placeholder.setObjectName("placeholder")
            placeholder.setWordWrap(True)
            self._labels.append(placeholder)
            self._layout.addWidget(placeholder)
            return
        for intent in intents:
            chip = QLabel(format_intent_chip(intent))
            chip.setObjectName("chip")
            chip.setWordWrap(True)
            self._labels.append(chip)
            self._layout.addWidget(chip)

    def texts(self) -> list[str]:
        return [label.text() for label in self._labels]

    def chip_count(self) -> int:
        return len(self._intents)

    def intents(self) -> list[ActiveIntentInfo]:
        return list(self._intents)


class StepDetailDialog(QDialog):
    """Shows one step: the frame the model saw, its text, args and result."""

    def __init__(self, entry: dict[str, Any], image: Image.Image | None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        step = entry.get("step", "?")
        self.setWindowTitle(f"รายละเอียดก้าว #{step}")
        self.resize(720, 620)
        layout = QVBoxLayout(self)

        preview = PreviewLabel(self, min_size=(320, 180))
        if image is not None:
            preview.set_frame(image)
        layout.addWidget(preview, 1)

        name = entry.get("name")
        title = QLabel(f"ก้าว #{step}" + (f" — {name}" if name else ""))
        title.setStyleSheet("font-weight: 600;")
        layout.addWidget(title)

        model_text = str(entry.get("model_text") or "").strip()
        text_label = QLabel("ข้อความโมเดล: " + (model_text if model_text else "(ไม่มี)"))
        text_label.setWordWrap(True)
        layout.addWidget(text_label)

        details = {
            "args": entry.get("args"),
            "result": entry.get("result"),
        }
        detail_edit = QPlainTextEdit()
        detail_edit.setReadOnly(True)
        detail_edit.setPlainText(json.dumps(details, ensure_ascii=False, indent=2, default=str))
        detail_edit.setMaximumHeight(160)
        layout.addWidget(detail_edit)


class StepLogWidget(QListWidget):
    """Scrollable step log; clicking a row emits its entry dict."""

    entry_clicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._entries: list[dict[str, Any]] = []
        self._model_texts: dict[int, str] = {}
        self.itemClicked.connect(self._on_item_clicked)

    def clear_log(self) -> None:
        self.clear()
        self._entries = []
        self._model_texts = {}

    def set_model_text(self, step: int, text: str) -> None:
        if text:
            self._model_texts[int(step)] = str(text)

    def add_tool(self, step: int, name: str, args: Any, result: Any, elapsed_s: float = 0.0) -> dict[str, Any]:
        ok = True
        error = ""
        if isinstance(result, dict):
            ok = bool(result.get("ok", True))
            error = str(result.get("error") or "")
        args_txt = format_args(args)
        mark = "✓" if ok else "✗"
        line = f"#{step} {format_elapsed(elapsed_s)} {name}({args_txt}) {mark}"
        entry = {
            "kind": "tool",
            "step": int(step),
            "name": name,
            "args": args if isinstance(args, dict) else {},
            "result": result if isinstance(result, dict) else {"ok": ok, "error": error},
            "elapsed_s": float(elapsed_s),
            "model_text": self._model_texts.get(int(step), ""),
        }
        self._append_entry(entry, line)
        return entry

    def add_text_marker(self, step: int, text: str) -> dict[str, Any]:
        snippet = str(text).replace("\n", " ").strip()
        if len(snippet) > 80:
            snippet = snippet[:77] + "…"
        line = f"#{step} 💬 {snippet}"
        entry = {
            "kind": "text",
            "step": int(step),
            "name": None,
            "args": {},
            "result": None,
            "elapsed_s": 0.0,
            "model_text": str(text),
        }
        self._append_entry(entry, line)
        return entry

    def _append_entry(self, entry: dict[str, Any], text: str) -> None:
        self._entries.append(entry)
        item = QListWidgetItem(text)
        item.setData(Qt.ItemDataRole.UserRole, len(self._entries) - 1)
        self.addItem(item)
        self.scrollToBottom()

    def entries(self) -> list[dict[str, Any]]:
        return list(self._entries)

    def _on_item_clicked(self, item: QListWidgetItem) -> None:
        try:
            index = int(item.data(Qt.ItemDataRole.UserRole))
        except (TypeError, ValueError):
            return
        if 0 <= index < len(self._entries):
            self.entry_clicked.emit(dict(self._entries[index]))


class BannerLabel(QLabel):
    """Coloured status banner (hidden until something is shown)."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("banner")
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._kind: str | None = None
        self._text = ""
        self.setVisible(False)

    def show_banner(self, kind: str, text: str) -> None:
        if kind not in BANNER_COLORS:
            kind = "info"
        bg, border, fg = BANNER_COLORS[kind]
        self._kind = kind
        self._text = str(text)
        self.setStyleSheet(
            f"QLabel#banner {{ background-color: {bg}; border: 1px solid {border}; "
            f"border-radius: 8px; padding: 8px 12px; color: {fg}; }}"
        )
        self.setText(self._text)
        self.setVisible(True)

    def clear_banner(self) -> None:
        self._kind = None
        self._text = ""
        self.setText("")
        self.setVisible(False)

    def kind(self) -> str | None:
        return self._kind
