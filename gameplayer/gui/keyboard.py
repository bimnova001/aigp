"""On-screen keyboard for editing profile key bindings.

The user clicks a key (e.g. ``A``) on the visual keyboard; ``BindingDialog``
asks what that key should do for the AI (``forward``, ``jump``, ...). The
chosen action is written into the profile form's binding fields, which
auto-save the profile. ``KeyboardMapper`` renders which actions ride on each
key so the mapping is visible at a glance.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ..profiles import BINDING_NAMES
from .constants import BINDING_LABELS

UNBIND_LABEL = "ไม่ใช้งานปุ่มนี้ (ยกเลิกการผูก)"

# Rows of the on-screen keyboard. Every token exists in
# ``gameplayer.input_backend.SCANCODES`` (mouse_* are virtual tokens), so what
# the user can click is exactly what the executor can send.
KEY_ROWS: tuple[tuple[str, ...], ...] = (
    ("q", "w", "e", "r", "t", "y", "u", "i", "o", "p"),
    ("a", "s", "d", "f", "g", "h", "j", "k", "l"),
    ("z", "x", "c", "v", "b", "n", "m"),
    ("1", "2", "3", "4", "5", "6", "7", "8", "9", "0"),
    ("tab", "ctrl", "shift", "space", "enter", "backspace", "esc"),
    ("mouse_left", "mouse_right", "mouse_middle", "left", "up", "down", "right"),
)

# Pixel indent per row so the rows read like a real keyboard (values are
# multiples of the key pitch so the stagger stays aligned).
KEY_ROW_INDENT: tuple[int, ...] = (0, 15, 30, 0, 0, 0)

KEY_LABELS: dict[str, str] = {
    "tab": "Tab",
    "ctrl": "Ctrl",
    "shift": "Shift",
    "space": "Space",
    "enter": "Enter",
    "backspace": "Bksp",
    "esc": "Esc",
    "up": "↑",
    "down": "↓",
    "left": "←",
    "right": "→",
    "mouse_left": "ML",
    "mouse_right": "MR",
    "mouse_middle": "MM",
}

TOKEN_TOOLTIPS: dict[str, str] = {
    "mouse_left": "mouse_left (คลิกซ้าย)",
    "mouse_right": "mouse_right (คลิกขวา)",
    "mouse_middle": "mouse_middle (คลิกกลาง)",
}

# Short tags drawn under a key so several mappings stay readable in a small
# button; full names and Thai labels are in the tooltip / dialog.
ACTION_SHORT: dict[str, str] = {
    "forward": "fwd",
    "back": "back",
    "left": "left",
    "right": "right",
    "jump": "jump",
    "sprint": "sprint",
    "attack": "atk",
    "use": "use",
    "interact": "inter",
}


def key_label(token: str) -> str:
    token = str(token or "").strip().lower()
    return KEY_LABELS.get(token, token.upper() if len(token) == 1 else token)


def actions_by_key(bindings: dict[str, str]) -> dict[str, list[str]]:
    """Reverse an action→key mapping into key→[actions].

    Standard actions come first in BINDING_NAMES order, followed by any
    user-defined (custom) actions in their stored order.
    """
    ordered = [n for n in BINDING_NAMES if n in bindings]
    ordered.extend(n for n in bindings if n not in BINDING_NAMES)
    out: dict[str, list[str]] = {}
    for name in ordered:
        token = str(bindings.get(name) or "").strip().lower()
        if token:
            out.setdefault(token, []).append(name)
    return out


def normalize_action_name(action: str | None) -> str:
    """Trim a typed action name; known actions are lowercased to canonical names."""
    text = " ".join(str(action or "").split())
    if not text:
        return ""
    if text.lower() in BINDING_NAMES:
        return text.lower()
    return text


def action_short(name: str) -> str:
    """Short tag drawn on a key; full names are in the tooltip."""
    if name in ACTION_SHORT:
        return ACTION_SHORT[name]
    return name if len(name) <= 4 else name[:4] + "…"


CUSTOM_ACTION_MAX_LEN = 60


class BindingDialog(QDialog):
    """Ask which action a clicked key should perform (or unbind it)."""

    def __init__(self, token: str, actions: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._token = str(token).strip().lower()
        self._actions = [normalize_action_name(a) for a in (actions or [])]
        self._actions = [a for a in self._actions if a]
        self._chosen = ""
        self.setWindowTitle(f"ปุ่ม {key_label(self._token)} ใช้ทำอะไร?")
        self.resize(420, 500)

        layout = QVBoxLayout(self)
        layout.setSpacing(8)
        if self._actions:
            now = ", ".join(BINDING_LABELS.get(a, a) for a in self._actions)
            current_text = f"ตอนนี้: ปุ่ม {key_label(self._token)} → {now}"
        else:
            current_text = f"ตอนนี้: ปุ่ม {key_label(self._token)} ยังไม่ผูกกับ action ใด"
        info = QLabel(current_text)
        info.setWordWrap(True)
        layout.addWidget(info)

        self.action_list = QListWidget(self)
        for name in BINDING_NAMES:
            item = QListWidgetItem(f"{name} — {BINDING_LABELS.get(name, name)}")
            item.setData(Qt.ItemDataRole.UserRole, name)
            self.action_list.addItem(item)
        unbind = QListWidgetItem(UNBIND_LABEL)
        unbind.setData(Qt.ItemDataRole.UserRole, "")
        self.action_list.addItem(unbind)

        standard_actions = [a for a in self._actions if a in BINDING_NAMES]
        custom_actions = [a for a in self._actions if a not in BINDING_NAMES]
        if standard_actions:
            row = BINDING_NAMES.index(standard_actions[0])
        else:
            row = len(BINDING_NAMES)
        self.action_list.setCurrentRow(row)
        self.action_list.itemClicked.connect(lambda _item: self.custom_edit.clear())
        self.action_list.itemDoubleClicked.connect(self._accept_item)
        layout.addWidget(self.action_list, 1)

        custom_hint = QLabel(
            "หรือพิมพ์ชื่อ action เอง (ไม่บังคับ) เช่น ใช้ skill ๆลๆ — "
            "ถ้าพิมพ์ไว้จะใช้ข้อความนี้แทนรายการที่เลือก",
            self,
        )
        custom_hint.setWordWrap(True)
        custom_hint.setObjectName("placeholder")
        layout.addWidget(custom_hint)
        self.custom_edit = QLineEdit(self)
        self.custom_edit.setMaxLength(CUSTOM_ACTION_MAX_LEN)
        self.custom_edit.setPlaceholderText("พิมพ์ action อิสระ เช่น ใช้ skill ๆลๆ")
        self.custom_edit.setToolTip(
            "พิมพ์ชื่อ action ที่ต้องการได้เลยสำหรับเกมนี้ — เว้นว่างเพื่อใช้รายการที่เลือกด้านบน"
        )
        self.custom_edit.setClearButtonEnabled(True)
        if not standard_actions and custom_actions:
            self.custom_edit.setText(custom_actions[0])
        self.custom_edit.returnPressed.connect(self._accept_current)
        layout.addWidget(self.custom_edit)
        self.custom_edit.setFocus()

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel,
            parent=self,
        )
        ok_btn = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok_btn.setText("บันทึก")
        ok_btn.setObjectName("primaryButton")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("ยกเลิก")
        buttons.accepted.connect(self._accept_current)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _accept_item(self, item: QListWidgetItem | None) -> None:
        self._chosen = str(item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""
        self.accept()

    def _accept_current(self) -> None:
        typed = normalize_action_name(self.custom_edit.text())
        if typed:
            self._chosen = typed
        else:
            item = self.action_list.currentItem()
            self._chosen = str(item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""
        self.accept()

    def chosen(self) -> str:
        """The typed custom action, the selected action, or ``""`` to unbind."""
        return self._chosen


class KeyboardMapper(QWidget):
    """Clickable keyboard showing which action is bound to each key."""

    key_clicked = Signal(str)  # key token, e.g. "a", "space", "mouse_left"
    KEY_SIZE = (31, 38)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._buttons: dict[str, QPushButton] = {}
        self._bindings: dict[str, str] = {}
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(3)
        for row_index, row in enumerate(KEY_ROWS):
            row_layout = QHBoxLayout()
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(2)
            indent = KEY_ROW_INDENT[row_index] if row_index < len(KEY_ROW_INDENT) else 0
            if indent:
                row_layout.addSpacing(indent)
            for token in row:
                btn = QPushButton(key_label(token), self)
                btn.setObjectName("kbKey")
                btn.setFixedSize(*self.KEY_SIZE)
                btn.setFocusPolicy(Qt.FocusPolicy.NoFocus)
                btn.setProperty("bound", False)
                btn.clicked.connect(lambda checked=False, t=token: self.key_clicked.emit(t))
                row_layout.addWidget(btn)
                self._buttons[token] = btn
            row_layout.addStretch(1)
            layout.addLayout(row_layout)
        self.set_bindings({})

    def set_bindings(self, bindings: dict[str, str]) -> None:
        self._bindings = {str(k): str(v) for k, v in (bindings or {}).items()}
        by_key = actions_by_key(self._bindings)
        for token, btn in self._buttons.items():
            actions = by_key.get(token, [])
            label = key_label(token)
            token_desc = TOKEN_TOOLTIPS.get(token, label)
            if actions:
                short = "/".join(action_short(a) for a in actions)
                btn.setText(f"{label}\n{short}")
                btn.setToolTip(f"{token_desc} → " + ", ".join(BINDING_LABELS.get(a, a) for a in actions))
                bound = True
            else:
                btn.setText(f"{label}\n ")
                btn.setToolTip(f"{token_desc} — ยังไม่ผูก (คลิกเพื่อกำหนด action)")
                bound = False
            btn.setProperty("bound", bound)
            btn.style().unpolish(btn)
            btn.style().polish(btn)

    def bindings(self) -> dict[str, str]:
        return dict(self._bindings)

    def button(self, token: str) -> QPushButton | None:
        return self._buttons.get(str(token).strip().lower())

    def button_text(self, token: str) -> str:
        btn = self.button(token)
        return btn.text() if btn is not None else ""

    def click_key(self, token: str) -> bool:
        btn = self.button(token)
        if btn is None:
            return False
        btn.click()
        return True

    def key_tokens(self) -> list[str]:
        return list(self._buttons.keys())
