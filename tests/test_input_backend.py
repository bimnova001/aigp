import sys

import pytest

from gameplayer.config import ALLOWED_KEYS_DEFAULT
from gameplayer.input_backend import (
    MOUSE_TOKENS,
    SCANCODES,
    DryRunInputBackend,
    SendInputBackend,
    is_mouse_token,
    normalize_token,
)


def test_press_release_idempotent():
    b = DryRunInputBackend()
    b.press("W")
    b.press("w")
    assert [k for _, k, _ in b.timeline] == ["press"]
    b.release("w")
    b.release("w")
    assert [k for _, k, _ in b.timeline] == ["press", "release"]
    # releasing something never pressed emits nothing
    b.release("space")
    assert len(b.timeline) == 2


def test_release_all_releases_everything():
    b = DryRunInputBackend()
    b.press("w")
    b.press("mouse_left")
    b.press("space")
    assert b.pressed() == {"w", "mouse_left", "space"}
    b.release_all()
    assert b.pressed() == set()
    kinds = [(k, v) for _, k, v in b.timeline if k == "release"]
    assert set(kinds) == {("release", "w"), ("release", "mouse_left"), ("release", "space")}


def test_move_rel_records_raw_values():
    b = DryRunInputBackend()
    b.move_rel(10.5, -3.25)
    b.move_rel(0.5, 3.25)
    rel = [(v) for _, k, v in b.timeline if k == "move_rel"]
    assert rel == [(10.5, -3.25), (0.5, 3.25)]


def test_scancode_table_complete():
    for key in ALLOWED_KEYS_DEFAULT:
        assert key in SCANCODES, key
    for forbidden in ("win", "alt", "printscreen"):
        assert forbidden not in SCANCODES
    assert SCANCODES["w"] == (0x11, False)
    assert SCANCODES["space"] == (0x39, False)
    assert SCANCODES["up"] == (0x48, True)
    assert SCANCODES["enter"] == (0x1C, False)
    assert SCANCODES["ctrl"] == (0x1D, False)


def test_normalize_and_mouse_tokens():
    assert normalize_token("  W ") == "w"
    assert normalize_token("Mouse_Left") == "mouse_left"
    assert is_mouse_token("mouse_right") is True
    assert is_mouse_token("w") is False
    assert set(MOUSE_TOKENS) == {"mouse_left", "mouse_right", "mouse_middle"}


@pytest.mark.skipif(sys.platform != "win32", reason="Windows only")
def test_sendinput_backend_constructs():
    b = SendInputBackend()
    assert b.pressed() == set()
    # no actual input is sent just by constructing or querying
