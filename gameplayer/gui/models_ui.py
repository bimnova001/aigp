"""Ollama model discovery and selection handlers of the main window."""
from __future__ import annotations

from ..config import save_config
from ..ollama import OllamaClient


class ModelsMixin:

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
