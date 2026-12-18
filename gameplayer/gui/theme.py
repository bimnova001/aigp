"""Dark theme stylesheet for the PySide6 GUI."""
from __future__ import annotations

# Palette: background #1b1e24, cards #232833, text #e6e8ee,
# accent #4c9aff, danger #d9534f, success #3fb950, warn #d29922.
STYLESHEET = """
* {
    font-family: "Segoe UI", "Leelawadee UI", "Tahoma", sans-serif;
    font-size: 13px;
    color: #e6e8ee;
}
QMainWindow, QDialog, QWidget#root {
    background-color: #1b1e24;
}
QWidget {
    background-color: transparent;
}
QScrollArea, QScrollArea > QWidget > QWidget {
    background-color: #1b1e24;
    border: none;
}
QTabWidget::pane {
    background-color: #232833;
    border: 1px solid #2e3545;
    border-radius: 8px;
    top: -1px;
}
QTabBar::tab {
    background-color: #1b1e24;
    color: #9aa3b2;
    padding: 7px 12px;
    border: 1px solid #2e3545;
    border-bottom: none;
    border-top-left-radius: 6px;
    border-top-right-radius: 6px;
    margin-right: 2px;
}
QTabBar::tab:selected {
    background-color: #232833;
    color: #e6e8ee;
    border-color: #4c9aff;
}
QTabBar::tab:hover {
    color: #e6e8ee;
}
QLabel {
    background-color: transparent;
}
QLabel#sectionTitle {
    color: #9aa3b2;
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 0.5px;
}
QLabel#statusPill {
    background-color: #232833;
    border: 1px solid #2e3545;
    border-radius: 10px;
    padding: 3px 10px;
    font-weight: 600;
}
QLabel#metricPill {
    background-color: #232833;
    border: 1px solid #2e3545;
    border-radius: 10px;
    padding: 3px 10px;
    color: #c3c9d6;
}
QLabel#chip {
    background-color: #2a3142;
    border: 1px solid #3b465e;
    border-radius: 8px;
    padding: 5px 9px;
    color: #e6e8ee;
}
QLabel#placeholder {
    color: #7c8596;
    padding: 4px 2px;
}
QLabel#banner {
    border-radius: 8px;
    padding: 8px 12px;
    border: 1px solid #2e3545;
    background-color: #232833;
}
QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox, QDoubleSpinBox, QComboBox {
    background-color: #161a20;
    color: #e6e8ee;
    border: 1px solid #2e3545;
    border-radius: 6px;
    padding: 5px 7px;
    selection-background-color: #4c9aff;
    selection-color: #0d1117;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {
    border-color: #4c9aff;
}
QLineEdit:disabled, QLineEdit:read-only, QComboBox:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled {
    color: #8f98a8;
    background-color: #1d222b;
}
QComboBox::drop-down {
    border: none;
    width: 22px;
}
QComboBox QAbstractItemView {
    background-color: #232833;
    color: #e6e8ee;
    border: 1px solid #3b465e;
    selection-background-color: #2f4a73;
    outline: none;
}
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    background-color: #232833;
    border: 1px solid #2e3545;
    width: 16px;
}
QPushButton {
    background-color: #2a3142;
    color: #e6e8ee;
    border: 1px solid #3b465e;
    border-radius: 6px;
    padding: 6px 12px;
    font-weight: 500;
}
QPushButton:hover {
    background-color: #34405a;
    border-color: #4c9aff;
}
QPushButton:pressed {
    background-color: #232b3c;
}
QPushButton:disabled {
    color: #6b7383;
    background-color: #1f242e;
    border-color: #2a303d;
}
QPushButton:checked {
    background-color: #24406b;
    border-color: #4c9aff;
    color: #ffffff;
}
QPushButton#kbKey {
    padding: 0px 1px;
    font-size: 9px;
    font-weight: 600;
    border-radius: 5px;
    background-color: #2a3142;
    border: 1px solid #3b465e;
}
QPushButton#kbKey:hover {
    background-color: #34405a;
    border-color: #4c9aff;
}
QPushButton#kbKey[bound="true"] {
    background-color: #24406b;
    border-color: #4c9aff;
    color: #ffffff;
}
QPushButton#primaryButton {
    background-color: #2f6fd6;
    border-color: #4c9aff;
    color: #ffffff;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#primaryButton:hover {
    background-color: #4c9aff;
    color: #0d1117;
}
QPushButton#primaryButton:disabled {
    background-color: #1f2633;
    border-color: #2a303d;
    color: #6b7383;
}
QPushButton#dangerButton {
    background-color: #8f2f2c;
    border-color: #d9534f;
    color: #ffffff;
    font-weight: 600;
    padding: 7px 16px;
}
QPushButton#dangerButton:hover {
    background-color: #d9534f;
}
QPushButton#dangerButton:disabled {
    background-color: #1f2633;
    border-color: #2a303d;
    color: #6b7383;
}
QPushButton#pillButton {
    border-radius: 14px;
    padding: 5px 12px;
}
QCheckBox, QRadioButton {
    spacing: 7px;
    background-color: transparent;
}
QCheckBox::indicator {
    width: 15px;
    height: 15px;
    border: 1px solid #4a556b;
    border-radius: 3px;
    background-color: #161a20;
}
QCheckBox::indicator:checked {
    background-color: #4c9aff;
    border-color: #4c9aff;
}
QListWidget {
    background-color: #161a20;
    border: 1px solid #2e3545;
    border-radius: 8px;
    padding: 4px;
    outline: none;
}
QListWidget::item {
    padding: 5px 6px;
    border-radius: 4px;
}
QListWidget::item:selected {
    background-color: #2f4a73;
    color: #ffffff;
}
QListWidget::item:hover {
    background-color: #232b3c;
}
QScrollBar:vertical {
    background: #1b1e24;
    width: 10px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #394255;
    min-height: 24px;
    border-radius: 5px;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0;
}
QGroupBox {
    border: 1px solid #2e3545;
    border-radius: 8px;
    margin-top: 10px;
    padding-top: 10px;
    background-color: #232833;
}
QGroupBox::title {
    subcontrol-origin: margin;
    left: 10px;
    padding: 0 4px;
    color: #9aa3b2;
}
QToolTip {
    background-color: #232833;
    color: #e6e8ee;
    border: 1px solid #4c9aff;
    padding: 4px;
}
QMessageBox {
    background-color: #232833;
}
"""
