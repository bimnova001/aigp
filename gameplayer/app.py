"""Application entry point for the PySide6 GUI."""
from __future__ import annotations

import sys
from typing import Sequence


def main(argv: Sequence[str] | None = None) -> int:
    from PySide6.QtWidgets import QApplication

    from .gui.main_window import MainWindow
    from .gui.theme import STYLESHEET
    from .winapi import enable_dpi_awareness

    try:
        enable_dpi_awareness()
    except Exception:
        pass
    app = QApplication(list(argv) if argv is not None else sys.argv)
    app.setApplicationName("AI Game Player")
    app.setStyleSheet(STYLESHEET)
    window = MainWindow()
    window.show()
    return int(app.exec())
