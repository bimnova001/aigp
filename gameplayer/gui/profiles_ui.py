"""Profile form and target-window handlers of the main window."""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QFileDialog, QMessageBox

from ..capture import grab_window_thumbnail
from ..models import WindowInfo
from ..profiles import (
    BINDING_NAMES,
    BUILTIN_IDS,
    BUILTIN_PROFILES,
    Profile,
    export_profile_to_file,
    load_profile_from_file,
)
from ..winapi import list_process_names, list_windows
from .constants import MAX_WINDOW_THUMBNAILS, WINDOW_THUMB_MAX
from .keyboard import BindingDialog, key_label, normalize_action_name
from .widgets import pil_to_pixmap


class ProfilesMixin:

    # ================================================================== profiles
    def _init_profiles(self) -> None:
        self._custom_bindings: dict[str, str] = {}
        profiles = self.profile_store.load_all()
        self.profiles = profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.name, p.id)
        self.profile_combo.setCurrentIndex(0)
        self.profile_combo.blockSignals(False)
        if profiles:
            self._load_profile_into_form(profiles[0])
        self._refresh_process_choices()

    def _refresh_process_choices(self) -> None:
        """Repopulate the searchable process picker, keeping the typed value."""
        current = self.prof_process_combo.currentText().strip()
        try:
            names = list_process_names()
        except Exception:
            names = []
        self.prof_process_combo.blockSignals(True)
        try:
            self.prof_process_combo.clear()
            self.prof_process_combo.addItems(names)
            self.prof_process_combo.setCurrentText(current)
        finally:
            self.prof_process_combo.blockSignals(False)

    def _on_fill_process_from_window(self) -> None:
        info = self._current_window_info()
        if info is None:
            self.banner.show_banner("warn", "เลือกหน้าต่างเกมด้านบนก่อน")
            return
        if not info.process:
            self.banner.show_banner("warn", "อ่านชื่อ process ของหน้าต่างนี้ไม่ได้")
            return
        self.prof_process_combo.setCurrentText(info.process)
        self.banner.show_banner("success", f"ใส่ process_match = {info.process} แล้ว")

    def _current_profile(self) -> Profile | None:
        pid = self.profile_combo.currentData()
        if not pid:
            return None
        prof = self.profile_store.get(str(pid))
        if prof is None:
            for p in BUILTIN_PROFILES():
                if p.id == pid:
                    return p
        return prof

    def _on_profile_selected(self, index: int) -> None:
        if self._loading_profile or index < 0:
            return
        pid = self.profile_combo.itemData(index)
        if not pid:
            return
        prof = self.profile_store.get(str(pid))
        if prof is not None:
            self._load_profile_into_form(prof)

    def _load_profile_into_form(self, prof: Profile) -> None:
        self._loading_profile = True
        try:
            self.prof_id_edit.setText(prof.id)
            self.prof_name_edit.setText(prof.name)
            self.prof_process_combo.setCurrentText(prof.process_match)
            self.prof_title_edit.setText(prof.title_contains)
            for name, cb in self.pack_checks.items():
                cb.setChecked(name in (prof.packs or []))
            bindings = prof.effective_bindings()
            for name, edit in self.binding_edits.items():
                edit.setText(bindings.get(name, ""))
            self._custom_bindings = {
                name: key for name, key in bindings.items() if name not in BINDING_NAMES
            }
            idx = self.cursor_combo.findData(prof.cursor_mode)
            self.cursor_combo.setCurrentIndex(idx if idx >= 0 else 0)
            self.online_risk_check.setChecked(bool(prof.online_risk))
            self.allow_raw_keys_check.setChecked(bool(prof.allow_raw_keys))
            self.prompt_extra_edit.setPlainText(prof.system_prompt_extra or "")
            self.advanced_edit.setPlainText(json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))
        finally:
            self._loading_profile = False
        self._refresh_keyboard_from_form()
        self.delete_profile_btn.setEnabled(prof.id not in BUILTIN_IDS)

    def _collect_profile_from_form(self) -> Profile:
        base = self._current_profile()
        pid = base.id if base is not None else "generic"
        # Every action is stored explicitly; an empty string means "unbound"
        # (so clearing a default binding, e.g. left=a, survives a save).
        bindings: dict[str, str] = {}
        for name, edit in self.binding_edits.items():
            bindings[name] = edit.text().strip().lower()
        for name, key in getattr(self, "_custom_bindings", {}).items():
            if name not in BINDING_NAMES and key:
                bindings[name] = key
        packs = [name for name, cb in self.pack_checks.items() if cb.isChecked()]
        return Profile(
            id=pid,
            name=self.prof_name_edit.text().strip() or pid,
            process_match=self.prof_process_combo.currentText().strip(),
            title_contains=self.prof_title_edit.text().strip(),
            packs=packs,
            bindings=bindings,
            cursor_mode=str(self.cursor_combo.currentData() or "captured"),
            system_prompt_extra=self.prompt_extra_edit.toPlainText(),
            online_risk=self.online_risk_check.isChecked(),
            allow_raw_keys=self.allow_raw_keys_check.isChecked(),
            overrides=dict(base.overrides) if base is not None else {},
        )

    def _on_profile_form_changed(self, *args: Any) -> None:
        if self._loading_profile:
            return
        prof = self._collect_profile_from_form()
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(prof.id)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        if not self.advanced_edit.hasFocus():
            self._loading_profile = True
            try:
                self.advanced_edit.setPlainText(json.dumps(prof.to_dict(), ensure_ascii=False, indent=2))
            finally:
                self._loading_profile = False
        self._refresh_keyboard_from_form()

    # ================================================================== keyboard mapping
    def _effective_bindings_from_form(self) -> dict[str, str]:
        """action → key tokens currently in the form, including custom actions."""
        out: dict[str, str] = {}
        for name, edit in self.binding_edits.items():
            value = edit.text().strip().lower()
            if value:
                out[name] = value
        for name, key in getattr(self, "_custom_bindings", {}).items():
            if name not in BINDING_NAMES and key:
                out[name] = key
        return out

    def _refresh_keyboard_from_form(self) -> None:
        self.keyboard.set_bindings(self._effective_bindings_from_form())

    def _on_keyboard_key_clicked(self, token: str) -> None:
        eff = self._effective_bindings_from_form()
        actions = [name for name, key in eff.items() if key == token]
        dlg = BindingDialog(token, actions, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.apply_key_binding(token, dlg.chosen())

    def apply_key_binding(self, token: str, action: str | None) -> None:
        """Bind ``token`` to ``action`` (or unbind it when action is empty).

        ``action`` may be one of the standard names or any custom label the
        user typed (e.g. "ใช้ skill ๆลๆ"). A key drives only one action and an
        action holds only one key, so both the key's and the action's previous
        mappings are cleared first; the profile is saved immediately.
        """
        token = str(token or "").strip().lower()
        if not token:
            return
        eff = self._effective_bindings_from_form()
        keep = {name: key for name, key in eff.items() if key != token}
        chosen = normalize_action_name(action)
        if chosen:
            chosen_low = chosen.lower()
            keep = {name: key for name, key in keep.items() if name.lower() != chosen_low}
            keep[chosen] = token
        new_std = {name: "" for name in BINDING_NAMES}
        customs: dict[str, str] = {}
        for name, key in keep.items():
            if name in BINDING_NAMES:
                new_std[name] = key
            else:
                customs[name] = key
        self._custom_bindings = customs
        self._loading_profile = True
        try:
            for name, edit in self.binding_edits.items():
                edit.setText(new_std.get(name, ""))
        finally:
            self._loading_profile = False
        self._on_profile_form_changed()
        if chosen:
            self.banner.show_banner(
                "success",
                f"ปุ่ม {key_label(token)} → {chosen} — บันทึกโปรไฟล์แล้ว",
            )
        else:
            self.banner.show_banner("info", f"ยกเลิกการผูกปุ่ม {key_label(token)} แล้ว")

    # ================================================================== export / import
    def _on_export_profile(self) -> None:
        prof = self._collect_profile_from_form()
        default_path = str(self.data_dir / f"{prof.id}.aigp-profile.json")
        path, _selected = QFileDialog.getSaveFileName(
            self,
            "ส่งออกโปรไฟล์",
            default_path,
            "Profile JSON (*.json);;All files (*)",
        )
        if not path:
            return
        try:
            export_profile_to_file(prof, Path(path))
        except Exception as exc:
            self.banner.show_banner("error", f"ส่งออกโปรไฟล์ไม่สำเร็จ: {exc}")
            return
        self.banner.show_banner("success", f"ส่งออกโปรไฟล์ '{prof.name}' ไปที่ {path} แล้ว")

    def _on_import_profile(self) -> None:
        path, _selected = QFileDialog.getOpenFileName(
            self,
            "นำเข้าโปรไฟล์",
            str(self.data_dir),
            "Profile JSON (*.json);;All files (*)",
        )
        if not path:
            return
        try:
            profile = load_profile_from_file(Path(path))
            imported = self.profile_store.import_profile(profile)
        except Exception as exc:
            self.banner.show_banner("error", f"นำเข้าโปรไฟล์ไม่สำเร็จ: {exc}")
            return
        self._reload_profiles(select_id=imported.id)
        self.banner.show_banner(
            "success",
            f"นำเข้าโปรไฟล์ '{imported.name}' (id: {imported.id}) แล้ว",
        )

    def _on_save_profile_clicked(self) -> None:
        prof = self._collect_profile_from_form()
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(prof.id)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        self.banner.show_banner("success", f"บันทึกโปรไฟล์ '{prof.name}' แล้ว")

    def _reload_profiles(self, select_id: str | None = None) -> None:
        profiles = self.profile_store.load_all()
        self.profiles = profiles
        self.profile_combo.blockSignals(True)
        self.profile_combo.clear()
        for p in profiles:
            self.profile_combo.addItem(p.name, p.id)
        if select_id is None:
            select_id = "generic"
        idx = self.profile_combo.findData(select_id)
        if idx < 0 and profiles:
            idx = 0
        if idx >= 0:
            self.profile_combo.setCurrentIndex(idx)
        self.profile_combo.blockSignals(False)
        if idx >= 0:
            prof = profiles[idx]
            self._load_profile_into_form(prof)

    def _on_duplicate_profile(self) -> None:
        base = self._collect_profile_from_form()
        existing = {p.id for p in self.profile_store.load_all()}
        new_id = f"{base.id}_copy"
        n = 2
        while new_id in existing:
            new_id = f"{base.id}_copy{n}"
            n += 1
        new_prof = Profile(
            id=new_id,
            name=f"{base.name} (สำเนา)",
            process_match=base.process_match,
            title_contains=base.title_contains,
            packs=list(base.packs),
            bindings=dict(base.bindings),
            cursor_mode=base.cursor_mode,
            system_prompt_extra=base.system_prompt_extra,
            online_risk=base.online_risk,
            allow_raw_keys=base.allow_raw_keys,
            overrides=dict(base.overrides),
        )
        self.profile_store.save(new_prof)
        self._reload_profiles(select_id=new_id)
        self.banner.show_banner("success", f"สร้างโปรไฟล์ '{new_prof.name}' แล้ว")

    def _on_delete_profile(self) -> None:
        cur = self._current_profile()
        if cur is None:
            return
        if cur.id in BUILTIN_IDS:
            self.banner.show_banner("warn", "ลบโปรไฟล์ในตัวไม่ได้")
            return
        resp = QMessageBox.question(
            self,
            "ลบโปรไฟล์",
            f"ต้องการลบโปรไฟล์ '{cur.name}' ใช่หรือไม่?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if resp != QMessageBox.StandardButton.Yes:
            return
        self.profile_store.delete(cur.id)
        self._reload_profiles(select_id="generic")
        self.banner.show_banner("info", f"ลบโปรไฟล์ '{cur.name}' แล้ว")

    def _on_apply_json(self) -> None:
        cur = self._current_profile()
        pid = cur.id if cur is not None else "generic"
        try:
            data = json.loads(self.advanced_edit.toPlainText())
            if not isinstance(data, dict):
                raise ValueError("JSON ต้องเป็น object")
            data["id"] = pid
            prof = Profile.from_dict(data)
        except Exception as exc:
            self.banner.show_banner("error", f"JSON ไม่ถูกต้อง: {exc}")
            return
        self.profile_store.save(prof)
        idx = self.profile_combo.findData(pid)
        if idx >= 0:
            self.profile_combo.blockSignals(True)
            self.profile_combo.setItemText(idx, prof.name)
            self.profile_combo.blockSignals(False)
        self._load_profile_into_form(prof)
        self.banner.show_banner("success", "บันทึกโปรไฟล์จาก JSON แล้ว")

    # ================================================================== windows
    def refresh_windows(self) -> None:
        try:
            windows = list_windows(exclude_pid=os.getpid())
        except Exception:
            windows = []
        self._windows = list(windows)
        self._gallery_gen = int(getattr(self, "_gallery_gen", 0)) + 1
        gen = self._gallery_gen
        valid = {int(info.hwnd) for info in self._windows}
        cached: dict[int, QPixmap] = getattr(self, "_gallery_thumbs", {})
        self._gallery_thumbs = {h: p for h, p in cached.items() if h in valid}
        thumbs: dict[int, QPixmap] = {
            h: self._gallery_thumbs[h] for h in valid if h in self._gallery_thumbs
        }
        self.window_gallery.set_windows(self._windows, thumbs)
        current = self._selected_hwnd()
        self.window_combo.blockSignals(True)
        self.window_combo.clear()
        select_idx = -1
        for i, info in enumerate(windows):
            self.window_combo.addItem(info.label(), int(info.hwnd))
            if current is not None and int(info.hwnd) == current:
                select_idx = i
        if windows:
            self.window_combo.setCurrentIndex(select_idx if select_idx >= 0 else 0)
        self.window_combo.blockSignals(False)
        if windows and select_idx < 0:
            self._on_window_changed(self.window_combo.currentIndex())
        self.window_gallery.select_hwnd(self._selected_hwnd())
        self._start_thumbnail_load(gen, self._windows[:MAX_WINDOW_THUMBNAILS])
        self._update_controls()

    def _start_thumbnail_load(self, gen: int, targets: list[WindowInfo]) -> None:
        """Fetch thumbnails off the GUI thread; results arrive via ThumbnailBridge."""
        if not targets:
            return
        bridge = getattr(self, "_thumb_bridge", None)
        if bridge is None:
            return

        def work() -> None:
            for info in targets:
                hwnd = int(info.hwnd)
                try:
                    image = grab_window_thumbnail(hwnd, max_size=WINDOW_THUMB_MAX)
                except Exception:
                    image = None
                try:
                    bridge.thumbnail.emit(gen, hwnd, image)
                except RuntimeError:
                    return

        threading.Thread(
            target=work,
            name="gameplayer-thumbnails",
            daemon=True,
        ).start()

    def _on_thumbnail_ready(self, gen: int, hwnd: int, image: Any) -> None:
        if gen != getattr(self, "_gallery_gen", 0):
            return
        if image is None:
            return
        try:
            pix = pil_to_pixmap(image)
        except Exception:
            return
        try:
            hwnd = int(hwnd)
        except (TypeError, ValueError):
            return
        thumbs = getattr(self, "_gallery_thumbs", None)
        if thumbs is None:
            thumbs = {}
            self._gallery_thumbs = thumbs
        thumbs[hwnd] = pix
        self.window_gallery.set_thumbnail(hwnd, pix)

    def _on_gallery_window_selected(self, info: WindowInfo) -> None:
        hwnd = int(info.hwnd)
        idx = self.window_combo.findData(hwnd)
        if idx < 0:
            self.refresh_windows()
            idx = self.window_combo.findData(hwnd)
        if idx < 0:
            return
        if idx == self.window_combo.currentIndex():
            self._on_window_changed(idx)
        else:
            self.window_combo.setCurrentIndex(idx)

    def refresh_windows_list(self) -> None:
        self.refresh_windows()

    def _selected_hwnd(self) -> int | None:
        data = self.window_combo.currentData()
        if data is None:
            return None
        try:
            return int(data)
        except (TypeError, ValueError):
            return None

    def _current_window_info(self) -> WindowInfo | None:
        hwnd = self._selected_hwnd()
        if hwnd is None:
            return None
        for info in self._windows:
            if int(info.hwnd) == hwnd:
                return info
        return None

    def _on_window_changed(self, index: int) -> None:
        info = self._current_window_info()
        if info is not None:
            try:
                suggestion = self.profile_store.suggest_for_process(info.process, info.title)
            except Exception:
                suggestion = None
            if suggestion is not None:
                idx = self.profile_combo.findData(suggestion.id)
                if idx >= 0 and idx != self.profile_combo.currentIndex():
                    self.profile_combo.setCurrentIndex(idx)
        self._update_controls()
