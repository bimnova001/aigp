"""Job lifecycle handlers of the main window: start flow, run controls, cleanup."""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from PySide6.QtWidgets import QMessageBox

from ..capture import CaptureError, make_capture
from ..config import AppConfig
from ..hotkey import GlobalHotkey, hotkey_vk
from ..input_backend import DryRunInputBackend, SendInputBackend
from ..input_guard import GuardedCapture, GuardedInputBackend, TopmostClickGuard
from ..ollama import OllamaClient
from ..orchestrator import Orchestrator
from ..profiles import Profile
from ..store import RunStore
from ..winapi import RealForeground
from .constants import ONLINE_RISK_WARNING
from .widgets import StepDetailDialog


class JobMixin:

    # ================================================================== controls
    def _has_job(self) -> bool:
        return self._orch is not None or self._countdown_left > 0

    def _update_controls(self) -> None:
        if self._loading_config:
            return
        state = self._current_state
        has_job = self._has_job()
        self.goal_edit.setReadOnly(has_job)
        # The target window and profile are fixed for the lifetime of a job.
        self.window_combo.setEnabled(not has_job)
        self.profile_combo.setEnabled(not has_job)
        self.window_gallery.setEnabled(not has_job)
        self.gallery_refresh_btn.setEnabled(not has_job)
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
        info = self._current_window_info()
        if info is not None and prof.process_match.strip():
            wanted = prof.process_match.strip().lower()
            actual = (info.process or "").strip().lower()
            if actual and wanted != actual:
                resp = QMessageBox.question(
                    self,
                    "ตรวจสอบหน้าต่างเป้าหมาย",
                    f"Profile '{prof.name}' ตั้ง process_match = {prof.process_match}\n"
                    f"แต่หน้าต่างที่เลือกคือ {info.process} ({info.title})\n\n"
                    "จะเริ่มงานกับหน้าต่างนี้หรือไม่?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if resp != QMessageBox.StandardButton.Yes:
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

        input_backend: Any = DryRunInputBackend() if cfg.dry_run else SendInputBackend()
        guard: TopmostClickGuard | None = None
        if cfg.always_on_top or self._compact_mode:
            try:
                app_hwnd = int(self.winId())
                if app_hwnd:
                    guard = TopmostClickGuard(app_hwnd)
                    if not cfg.dry_run:
                        input_backend = GuardedInputBackend(input_backend, guard)
                    if getattr(capture, "kind", "") == "mss":
                        capture = GuardedCapture(capture, guard)
            except Exception:
                guard = None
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
        self._topmost_guard = guard
        self._client = client
        self._capture = capture
        self._hotkey = hotkey
        self._answer_pending = False
        self._pending_question = None
        self._current_state = "idle"
        # The app stays visible on top while the job runs; TopmostClickGuard
        # briefly lowers it only while the executor holds a mouse button so the
        # click reaches the game underneath instead of being swallowed by us.
        self._apply_always_on_top()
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
            # The user just clicked Start, so the app owns the foreground: hand
            # it back to the game before the executor starts, otherwise the job
            # would pause instantly with focus_lost.
            try:
                foreground.restore(hwnd)
            except Exception:
                pass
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
                "ใช้ mss จับภาพหน้าจอ (WGC ไม่พร้อม): ภาพอาจมีหน้าต่างอื่นที่บังเกมอยู่ — ควรย้ายหน้าต่างอื่นออกจากเกม"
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
        guard = getattr(self, "_topmost_guard", None)
        self._topmost_guard = None
        if guard is not None:
            try:
                guard.force_restore()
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
        self._apply_always_on_top()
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
