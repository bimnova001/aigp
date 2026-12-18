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
    """Reverse an action→key mapping into key→[actions] (in BINDING_NAMES order)."""
    out: dict[str, list[str]] = {}
    for name in BINDING_NAMES:
        token = str(bindings.get(name) or "").strip().lower()
        if token:
            out.setdefault(token, []).append(name)
    return out


class BindingDialog(QDialog):
    """Ask which action a clicked key should perform (or unbind it)."""

    def __init__(self, token: str, actions: list[str] | None = None, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._token = str(token).strip().lower()
        self._actions = [a for a in (actions or []) if a in BINDING_NAMES]
        self._chosen = ""
        self.setWindowTitle(f"ปุ่ม {key_label(self._token)} ใช้ทำอะไร?")
        self.resize(380, 440)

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

        if self._actions:
            row = BINDING_NAMES.index(self._actions[0]) if self._actions[0] in BINDING_NAMES else 0
        else:
            row = len(BINDING_NAMES)
        self.action_list.setCurrentRow(row)
        self.action_list.itemDoubleClicked.connect(lambda _item: self._accept_current())
        layout.addWidget(self.action_list, 1)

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

    def _accept_current(self) -> None:
        item = self.action_list.currentItem()
        self._chosen = str(item.data(Qt.ItemDataRole.UserRole) or "") if item is not None else ""
        self.accept()

    def chosen(self) -> str:
        """The selected action name, or ``""`` for "do not use this key"."""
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
                short = "/".join(ACTION_SHORT.get(a, a) for a in actions)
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
