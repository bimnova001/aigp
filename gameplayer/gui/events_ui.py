"""Orchestrator event rendering, tick refresh, compact mode and window close."""
from __future__ import annotations

from typing import Any

from PySide6.QtCore import QByteArray, QTimer

from ..config import save_config
from ..prompts import format_elapsed
from .constants import DONE_TEXT, MAX_CACHED_STEP_FRAMES, REASON_TEXT, STATE_COLORS, STATE_TEXT
from .widgets import format_args, intents_to_text


class EventsMixin:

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
                    if len(self._step_frames) > MAX_CACHED_STEP_FRAMES:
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
            self.window_gallery_box,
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
