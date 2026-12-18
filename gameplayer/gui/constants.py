"""Shared GUI constants: state labels, colours and Thai UI strings."""
from __future__ import annotations

STATE_TEXT = {
    "idle": "● IDLE",
    "running": "● RUNNING",
    "paused": "● PAUSED",
    "waiting_user": "● WAITING_USER",
}
STATE_COLORS = {
    "idle": "#9aa3b2",
    "running": "#3fb950",
    "thinking": "#4c9aff",
    "paused": "#d29922",
    "waiting_user": "#c08cff",
}
REASON_TEXT = {
    "user": "ผู้ใช้พัก",
    "focus_lost": "เกมเสียโฟกัส",
    "capture_failed": "จับภาพไม่ได้",
    "model_error": "โมเดลผิดพลาด",
    "model_idle": "โมเดลไม่สั่งการ",
    "model_loop": "โมเดลสั่งซ้ำโดยภาพไม่เปลี่ยน",
}
DONE_TEXT = {
    "finished": "เสร็จสิ้น",
    "cancelled": "ยกเลิกแล้ว",
    "limit_steps": "ครบจำนวนก้าวสูงสุด",
    "limit_time": "ครบเวลาที่ตั้งไว้",
    "window_closed": "หน้าต่างเกมถูกปิด",
    "shutdown": "ปิดโปรแกรม",
}
HOTKEY_CHOICES = ["f9", "f8", "f7", "f10", "f11", "f12"]
BINDING_LABELS = {
    "forward": "forward (เดินหน้า)",
    "back": "back (ถอยหลัง)",
    "left": "left (ซ้าย)",
    "right": "right (ขวา)",
    "jump": "jump (กระโดด)",
    "sprint": "sprint (วิ่งเร็ว)",
    "attack": "attack (โจมตี/ขุด)",
    "use": "use (ใช้/วาง)",
    "interact": "interact (โต้ตอบ)",
}
ONLINE_RISK_WARNING = (
    "โปรไฟล์นี้ใช้ปุ่มดิบ/อาจเป็นเกม online — แอปไม่หลบเลี่ยง anti-cheat "
    "และความเสี่ยงบัญชีเป็นของคุณเอง ดำเนินการต่อ?"
)
# In-memory screenshots for the step-detail dialog, newest steps kept. Each
# processed frame is ~1-2 MB, so an unbounded cache would grow without limit
# during a long run; older steps still have their text, args and result.
MAX_CACHED_STEP_FRAMES = 60
# Thumbnails are captured on a background thread so slow/hung target windows
# (PrintWindow/WGC can take up to a second each) never freeze the UI thread.
# Cap the number of windows so a machine with 100+ windows stays snappy.
MAX_WINDOW_THUMBNAILS = 16
WINDOW_THUMB_MAX = (288, 162)
