# AI Game Player — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (native, current session) or superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** แอปเดสก์ท็อป Windows ที่จับภาพหน้าต่างเกม ส่งให้ VLM ผ่าน Ollama ตัดสินใจ แล้วสั่ง intent ที่ทำงานต่อเนื่อง (~60 Hz) ผ่าน SendInput จนงานสำเร็จ พร้อม GUI ไทย always-on-top + โหมดย่อ และ Cancel/F9 ที่ตัดได้ทันที

**Architecture:** สองชั้นบนคนละเธรด — Orchestrator/Supervisor วนรอบ "จับภาพ → เรียก Ollama → ปรับชุด intent" ส่วน Executor ถือ intent ต่อ channel (`move`, `look`, `attack`, `use`) + คิว momentary action แล้วรันทุก tick (~16 ms) ต่อเนื่องระหว่างที่โมเดลคิด; GUI (PySide6) เรียก Orchestrator ผ่านเมธอด thread-safe และรับ event ผ่าน Qt signal

**Tech Stack:** Python 3.11.9 (venv `.venv\`), PySide6 6.12, httpx 0.29, Pillow 13, mss 10, windows-capture 2.0.1, ctypes (SendInput / foreground / low-level keyboard hook), pytest 9

**Spec:** `docs/superpowers/specs/2026-12-17-ai-game-player-design.md` (อ่านคู่กับแผนนี้เสมอ)

## Global Constraints

- รันเทสต์ด้วย `.\.venv\Scripts\python.exe -m pytest -q` จาก `F:\Ai_automation_game`
- GUI ภาษาไทย (ศัพท์เทคนิคอังกฤษ), prompt ระบบภาษาอังกฤษ, ธีมมืด
- ค่าเริ่มต้นจากสเปก (ห้ามเปลี่ยน): `ollama_url="http://127.0.0.1:11434"`, `model="qwen3.5:4b"`, `think=False`, `temperature=0.2`, `num_ctx=8192`, `image_width=1024`, `jpeg_quality=80`, `grid_overlay=True`, `history_steps=8`, `image_history=1`, `max_steps=300`, `max_job_minutes=30`, `intent_max_seconds=15.0`, `look_max_ms=5000`, `wait_max_seconds=30.0`, `cycle_min_delay_ms=300`, `max_actions_per_turn=4`, `stop_hotkey="f9"`, `preview_fps=5`, `runs_to_keep=20`, `always_on_top=True`, `compact_mode=False`, `request_timeout_s=60.0`
- `allowed_keys` ค่าเริ่มต้น: `a`–`z`, `0`–`9`, `space`, `shift`, `ctrl`, `tab`, `enter`, `backspace`, `esc`, `up`, `down`, `left`, `right` (ห้าม `win`, `alt`, `printscreen`, ปุ่ม hotkey)
- `DEFAULT_BINDINGS`: `forward=w, back=s, left=a, right=d, jump=space, sprint=ctrl, attack=mouse_left, use=mouse_right, interact=e`
- Tool ที่โมเดลเห็น v1: control `finish(summary)`, `ask_user(question)`, `stop_all()`, `wait(seconds)`; executor `stop(channel)`; intents `move(direction, sprint?, seconds?)`, `look(dx, dy, duration_ms=200)`, `attack(seconds?)`, `use(seconds?)`; momentary `jump()`, `interact()`, `select_slot(n)`, `press_key(key)`, `type_text(text)`, `scroll(amount)`, `click_at(x, y, button="left")`; minecraft pack `mc_sprint_forward(seconds?)`, `mc_mine(seconds?)`
- channel คงที่: `move`, `look`, `attack`, `use`; event ของ executor: `finished`, `expired`, `rejected`, `focus_lost`
- สถานะหลัก: `idle`, `running`, `paused`, `waiting_user`; `done` เป็น event ไม่ใช่สถานะค้าง
- ข้อมูลผู้ใช้: `%LOCALAPPDATA%\AIGamePlayer\` (`config.json`, `profiles\*.json`, `packs\*.py`, `runs\<timestamp>\`); เขียนไฟล์แบบ atomic (เขียน temp แล้ว replace)
- ทุก commit ต้องมี test ใหม่ผ่านก่อน; commit message ภาษาอังกฤษสั้น ๆ

## Review Focus

1. **พัก/ยกเลิกระหว่างที่ HTTP stream ยังไม่จบ** — ต้องทิ้งคำตอบที่ค้าง ไม่นับก้าว ไม่ทิ้ง intent ที่ค้าง และกลับมาเล่นต่อได้ (Task 10)
2. **แทนที่/หยุด intent ระหว่างที่ generator ถือปุ่มค้าง** — ปุ่มของ intent เก่าต้องถูกปล่อยก่อนเริ่มตัวใหม่เสมอ ไม่มีปุ่มค้าง (Task 4)
3. **โฟกัสเปลี่ยนระหว่างที่ intent ถือปุ่มค้าง** — ปล่อยทุกปุ่มทันที, ส่ง event `focus_lost` ครั้งเดียว, ไม่ส่ง input จนกว่าจะสั่ง RUNNING อีกครั้ง (Task 4, Task 10)
4. **ภาพหน้าจอaspect ต่างๆ / เล็กกว่า `image_width`** — ไม่ upscale, คงสัดส่วน, พิกัด 0–1000 ยัง map กับ client rect ได้ (Task 5, Task 4)
5. **คำตอบโมเดลผิดรูป** — tool_calls ที่ `arguments` เป็น JSON เสีย/ไม่ใช่ dict, tool_calls เกิน 4, หรือ Ollama ล่ม/timeout ติดกัน 3 ครั้ง → ตอบ error กลับให้โมเดลหรือพักงาน ไม่แครช (Task 7, Task 10)

## File Structure

```
.gitignore, requirements.txt, pyproject.toml, run.bat, README.md
gameplayer/
  __init__.py, __main__.py, app.py        # entry point
  config.py        # AppConfig + defaults + load/save
  profiles.py      # Profile, ProfileStore, BUILTIN_PROFILES
  models.py        # Rect, Frame, WindowInfo, RunState, ActiveIntentInfo
  input_backend.py # token/scancode, BaseInputBackend, DryRunInputBackend, SendInputBackend
  winapi.py        # ctypes Win32: list_windows, client rect, foreground get/set, process name
  skills/registry.py  # Param, validate_params, SkillRegistry, SkillContext, TICK
  skills/builtin.py   # generic intents/actions + register_builtin
  skills/packs/__init__.py, minecraft.py
  executor.py      # Executor (tick loop, channels, intents, momentary, events)
  imaging.py       # process_frame (resize, grid overlay, JPEG)
  capture.py       # CaptureBackend, MssCapture, WGCCapture, make_capture
  ollama.py        # OllamaClient, ChatResult, ModelInfo, OllamaError
  prompts.py       # tool schemas, system prompt, state text, Conversation
  store.py         # RunStore, RunWriter
  hotkey.py        # GlobalHotkey (WH_KEYBOARD_LL)
  orchestrator.py  # Orchestrator (state machine, turn loop, control tools, ForegroundController)
  gui/theme.py, gui/widgets.py, gui/main_window.py
tests/
  fakes.py         # FakeOllamaServer, FakeCapture, FakeForeground, make_frame_image
  test_config_profiles.py, test_registry.py, test_input_backend.py, test_executor.py,
  test_imaging.py, test_ollama.py, test_prompts.py, test_store.py, test_orchestrator.py,
  test_winapi.py, test_gui_smoke.py
```

---

### Task 1: Scaffold, config, profiles

**Files:**
- Create: `.gitignore`, `requirements.txt`, `pyproject.toml`, `gameplayer/__init__.py`, `gameplayer/config.py`, `gameplayer/profiles.py`, `tests/test_config_profiles.py`
- Commit: design doc + plan + scaffold

**Interfaces (Produces):**
- `config.py`: `ALLOWED_KEYS_DEFAULT: list[str]`, `@dataclass AppConfig` (ฟิลด์ตาม Global Constraints + `window_geometry: str = ""`, `compact_geometry: str = ""`), `AppConfig.to_dict() -> dict`, `AppConfig.from_dict(d) -> AppConfig` (ไม่รู้จัก key → ข้าม; ฟิลด์ขาด → default), `load_config(path: Path) -> AppConfig` (ไม่มีไฟล์/ไฟล์เสีย → default), `save_config(path: Path, cfg) -> None`, `data_dir() -> Path` (`%LOCALAPPDATA%\AIGamePlayer`)
- `profiles.py`: `DEFAULT_BINDINGS: dict[str,str]`, `CHANNELS = ("move","look","attack","use")`, `@dataclass Profile` (`id, name, process_match="", title_contains="", packs=["generic"], bindings=default copy, cursor_mode="captured", system_prompt_extra="", online_risk=False, allow_raw_keys=True, overrides={}`), `Profile.effective_bindings() -> dict`, `to_dict/from_dict`, `BUILTIN_PROFILES() -> list[Profile]` (`generic` process_match="" packs=["generic"]; `minecraft` process_match="javaw.exe" title_contains="Minecraft" packs=["generic","minecraft"] extra prompt สั้น ๆ เรื่องปุ่ม), `ProfileStore(dir: Path)`: `load_all() -> list[Profile]` (seed builtin ลงดิสก์ครั้งแรก), `save(profile)`, `delete(pid) -> bool` (builtin ลบไม่ได้), `get(pid)`, `suggest_for_process(process: str, title: str) -> Profile | None` (case-insensitive: process ตรงก่อน แล้ว title_contains)

**Steps:**
- [ ] เขียน `tests/test_config_profiles.py`: `test_defaults_pinned` (ตรวจค่าเริ่มต้นทุกตัวตาม Global Constraints), `test_roundtrip_and_unknown_keys`, `test_corrupt_config_falls_back_to_defaults`, `test_profile_roundtrip_and_effective_bindings` (bindings ขาดบางปุ่ม → เติม default), `test_store_seeds_builtins_and_persists_edits`, `test_delete_builtin_refused_user_allowed`, `test_suggest_by_process_and_title` (`javaw.exe` + "Minecraft 1.21" → `minecraft`; `notepad.exe` → None หรือ generic)
- [ ] รัน test → FAIL (module not found) → implement `config.py`, `profiles.py` → PASS
- [ ] สร้าง `.gitignore` (`.venv/`, `__pycache__/`, `.pytest_cache/`, `*.pyc`), `requirements.txt` (PySide6, httpx, Pillow, mss, windows-capture, pytest), `pyproject.toml` (`[tool.pytest.ini_options] testpaths=["tests"]`), commit

---

### Task 2: Input backend

**Files:**
- Create: `gameplayer/input_backend.py`, `tests/test_input_backend.py`
- Modify: `tests/fakes.py` (สร้างใน task นี้)

**Interfaces (Produces):**
- `SCANCODES: dict[str, tuple[int, bool]]` — token → (scan code set 1, extended flag): a–z/0–9/space/shift/ctrl/tab/enter/backspace/esc/up/down/left/right ตามผัง scancode มาตรฐาน (เช่น `w=(0x11,False)`, `ctrl=(0x1D,False)`, `space=(0x39,False)`, `up=(0x48,True)`, `enter=(0x1C,False)`)
- `MOUSE_TOKENS = ("mouse_left","mouse_right","mouse_middle")`
- `normalize_token(token: str) -> str` (strip/lower), `is_mouse_token(token) -> bool`
- `class BaseInputBackend`: `press(token)`, `release(token)` (idempotent — กดซ้ำ/ปล่อยซ้ำไม่ส่งซ้ำ), `release_all()`, `pressed() -> set[str]`, `move_rel(dx: float, dy: float)`, `move_abs(x: int, y: int)` (พิกเซลจอจริง), `wheel(amount: int)`, `type_text(text: str)`; ทุก method กันด้วย `threading.RLock` ภายใน; abstract hooks: `_send_press(token)`, `_send_release(token)`, `_send_move_rel(dx,dy)`, `_send_move_abs(x,y)`, `_send_wheel(amount)`, `_send_text(text)`
- `class DryRunInputBackend(BaseInputBackend)`: `timeline: list[tuple[float, str, object]]` kind ∈ `"press","release","move_rel","move_abs","wheel","type"` (ฝากเศษ dx/dy เป็น float เต็ม), `threading.Lock` ป้องกัน timeline, helper `snapshot_timeline() -> list`
- `class SendInputBackend(BaseInputBackend)`: ctypes `SendInput` — คีย์บอร์ด scancode (`KEYEVENTF_SCANCODE` + `KEYEVENTF_EXTENDEDKEY` ถ้า extended, up = `KEYEVENTF_KEYUP`), เมาส์ relative (`MOUSEEVENTF_MOVE`), absolute (`MOUSEEVENTF_ABSOLUTE|MOUSEEVENTF_MOVE` normalize 0–65535 ด้วย virtual screen metrics `SM_XVIRTUALSCREEN/SM_CXVIRTUALSCREEN`), ปุ่ม down/up, wheel (`MOUSEEVENTF_WHEEL`, amount × 120), `type_text` (`KEYEVENTF_UNICODE` ทีละตัวอักษร), ฝากเศษ dx/dy (float → สะสมแล้วส่งเป็น int), `move_rel` ส่งทีละ event

**Steps:**
- [ ] เขียน `tests/test_input_backend.py`: `test_press_release_idempotent` (press ซ้ำ → timeline press ครั้งเดียว; release ที่ไม่เคยกด → ไม่มี event), `test_release_all_releases_everything`, `test_move_rel_accumulates_fraction` (dry-run เก็บค่าดิบ), `test_scancode_table_complete` (ทุก key ใน `ALLOWED_KEYS_DEFAULT` มีใน SCANCODES; ไม่มี `win`/`alt`/`printscreen`), `test_sendinput_backend_constructs` (สร้างได้บน Windows โดยไม่ส่ง event จริง — ไม่เรียก method ที่ยิง input)
- [ ] FAIL → implement → PASS → commit

---

### Task 3: Skill registry, builtin tools, minecraft pack

**Files:**
- Create: `gameplayer/skills/__init__.py`, `gameplayer/skills/registry.py`, `gameplayer/skills/builtin.py`, `gameplayer/skills/packs/__init__.py`, `gameplayer/skills/packs/minecraft.py`, `gameplayer/models.py` (Rect), `tests/test_registry.py`

**Interfaces (Produces):**
- `models.py`: `@dataclass(frozen=True) class Rect: x:int; y:int; width:int; height:int`; `Frame(image, timestamp, client_rect: Rect, source: str)`; `WindowInfo(hwnd:int, title:str, process:str)`; `class RunState(str, Enum): IDLE="idle"; RUNNING="running"; PAUSED="paused"; WAITING_USER="waiting_user"`; `@dataclass(frozen=True) class ActiveIntentInfo: channel:str; tool:str; args:dict; age_s:float; cap_remaining_s:float|None`
- `registry.py`:
  - `TICK = 1/60`
  - `@dataclass(frozen=True) Param(type="number", description="", default=None, minimum=None, maximum=None, enum=None, required=False)` (`type` ∈ `"number","integer","string","boolean"`)
  - `class ParamError(ValueError)`
  - `validate_params(params: dict[str, Param], args: dict) -> dict` — unknown key → `ParamError("unknown parameter 'x'")`; ขาด required → error; optional ที่ไม่มี default (`None`) → ไม่ใส่ในผลลัพธ์; coerce ตามชนิด (number→float, ปฏิเสธ bool/nan/inf; integer→int, รับ float ที่เป็นจำนวนเต็ม; string→str; boolean→รับ bool เท่านั้น); number/integer ที่มี minimum/maximum → **clamp**; enum นอกช่วง → error
  - `@dataclass ToolSpec: name, kind ("intent"|"action"), channel: str|None, description, params: dict[str,Param], handler: Callable, packs: tuple[str,...]`
  - `class SkillRegistry`: `register_intent(name, channel, description, handler, params=None, packs=("generic",))`, `register_action(name, description, handler, params=None, packs=("generic",))`, `get(name) -> ToolSpec|None`, `tools_for_packs(packs: Iterable[str]) -> list[ToolSpec]` (เรียงตามลำดับลงทะเบียน, เฉพาะที่ packs ตัดกัน), `names() -> list[str]`
  - `class SkillContext`: `__init__(*, input, params, profile, clock: Callable[[], float], stop: threading.Event|None=None, rect_provider: Callable[[], Rect|None]|None=None)`; `.held: set[str]`; `now() -> float`; `binding(name) -> str` (จาก `profile.effective_bindings()`; ไม่มี → `KeyError`); `press(token)`/`release(token)` (อัปเดต `.held`); `@contextmanager holding(*tokens)` (กดทุกตัว แล้วปล่อยใน `finally` เฉพาะที่ context นี้กด); `release_held()`; `rect() -> Rect|None`; `say(text)`/`log(data)` เป็น no-op hook (เก็บ `notes: list`)
- `builtin.py`: `register_builtin(reg)` ลงทะเบียน tool ทั้งหมดตาม Global Constraints (packs `("generic",)`): algorithm ของ `look`: ส่ง `move_rel` เป็นเศษต่อ tick ตามเวลา (`target = total * t / duration`), รวมแล้วได้ `round(dx), round(dy)` พอดี, duration_ms=0 → ส่งครั้งเดียว; `jump/interact/select_slot/press_key` = กดค้าง ~60 ms (`yield 0.06`) แล้วปล่อย; `type_text` จำกัด 1–200 ตัวอักษร; `scroll` integer −10..10; `click_at`: แปลง `x,y` (0–1000) → `rect.x + x/1000*rect.width`, `rect.y + y/1000*rect.height` → `move_abs(int(px), int(py))`, `yield 0.03`, กดปุ่ม `mouse_{button}` ค้าง 0.05; `move(direction enum forward/backward/left/right, sprint bool=False, seconds number|None min 0.05 max 10)`; `attack/use(seconds number|None min 0.05 max 10)`; `look(dx, dy number required min −8000 max 8000, duration_ms integer=200 min 0 max 5000)`; `type_text(text string required)`
- `packs/minecraft.py`: `register_minecraft(reg)` — `mc_sprint_forward(seconds?)` (channel `move`), `mc_mine(seconds?)` (channel `attack`), packs `("minecraft",)`; `packs/__init__.py`: `build_registry(extra_pack_modules=()) -> SkillRegistry` (builtin + minecraft + โหลดไฟล์ `.py` จาก `packs_dir` ถ้าส่งมา: exec module แล้วเรียก `register(registry)`)

**Tests (`tests/test_registry.py`):**
- [ ] `test_validate_params_clamps_and_coerces`, `test_validate_params_rejects_unknown_missing_enum_badtype`, `test_tools_for_packs_filters`, `test_move_holds_binding_and_releases_after_seconds` (fake clock + DryRunInputBackend: press w → ผ่าน 0.3 วิ → release w), `test_move_open_ended_runs_until_closed` (gen.close() → release w), `test_look_sweep_sums_to_dx_and_has_multiple_steps`, `test_jump_taps_for_about_60ms`, `test_click_at_maps_normalized_coords_to_screen_px` (rect 100,50,800,600; x=500,y=500 → move_abs(500,350)), `test_all_expected_tools_registered` (16 generic + stop ไม่อยู่ใน registry + minecraft 2 ตัว)
- [ ] FAIL → implement → PASS → commit

### Task 4: Executor (intent ต่อเนื่อง, channel, momentary, events)

**Files:**
- Create: `gameplayer/executor.py`, `tests/test_executor.py`
- Modify: `tests/fakes.py` (helper `wait_until(pred, timeout=2.0)`)

**Interfaces (Produces):**
- `class ExecutorMode(str, Enum): IDLE="idle"; RUNNING="running"; PAUSED="paused"`
- `@dataclass ExecutorLimits: intent_max_seconds: float = 15.0; look_max_ms: int = 5000; tick_hz: float = 60.0`
- `class Executor`:
  - `__init__(self, registry: SkillRegistry, input_backend: BaseInputBackend, profile: Profile, *, limits: ExecutorLimits = ExecutorLimits(), allowed_keys: Iterable[str] = ALLOWED_KEYS_DEFAULT, reserved_keys: Iterable[str] = (), foreground_check: Callable[[], bool] | None = None, on_event: Callable[[dict], None] | None = None, clock: Callable[[], float] = time.monotonic, tick_hz: float = 60.0)` (ไม่เริ่มเธรดใน `__init__`)
  - `start() -> None` (เริ่มเธรด daemon), `shutdown(timeout: float = 1.0) -> None` (หยุดเธรด + `release_all` + ปิด generator ทั้งหมด)
  - `set_mode(mode: ExecutorMode) -> None` (under lock ทันที; ออกจาก RUNNING → `release_all` ครั้งเดียว; เข้า RUNNING → ตั้ง `_needs_repress=True`)
  - `set_client_rect(rect: Rect) -> None`
  - `active_time() -> float` (วินาทีสะสมที่อยู่ใน RUNNING และโฟกัสผ่าน; ใช้เป็นนาฬิกา active ของทุก intent — หยุดเดินตอน PAUSED/IDLE/หลุดโฟกัส)
  - `status() -> list[ActiveIntentInfo]` (เรียงตามลำดับ `CHANNELS`; `age_s`/`cap_remaining_s` คิดจาก active time)
  - `apply(tool: str, args: dict) -> dict` — under lock: หา `ToolSpec` ใน registry (ไม่พบ → `{"ok": False, "error": "unknown tool 'x'"}`); `validate_params` (ParamError → `{"ok": False, "error": ...}`); ตรวจเพิ่ม: `press_key` → key ต้องอยู่ใน `allowed_keys` และไม่อยู่ใน `reserved_keys` (error "key 'x' is not allowed"); `move`/`attack`/`use`/`mc_*` ที่ต้องใช้ binding → binding ต้องไม่ว่าง; `look`: clamp `duration_ms` ≤ `limits.look_max_ms`; intent: `cap_seconds = limits.intent_max_seconds`; สร้าง `ActiveIntent`, ถ้า channel มีตัวเก่าอยู่ → `gen.close()` + `ctx.release_held()` ก่อน แล้วใส่ตัวใหม่, ผลลัพธ์ `{"ok": True, "tool": name, "channel": ch, "state": "active", "replaced": bool, "until": "stopped" | f"{seconds:.1f}s" | None, "cap_seconds": cap, "duration_ms": ...}` (มี `duration_ms` เมื่อเป็น look); action → ตรวจ claims: เซต token ที่ action จะแตะ (jump→{binding jump}, interact→{binding interact}, select_slot→{str(n)}, press_key→{key}, click_at→{f"mouse_{button}"}, อื่น ๆ ∅) ถ้าชนกับ token ที่ intent ถืออยู่ (`ctx.held` รวมทุก intent), `claims` ของ momentary ตัวปัจจุบัน, หรือ claims ของตัวที่รอคิว → `{"ok": False, "error": "key 'w' is busy ..."}`; `click_at` ขณะมี intent `look` → error "a look is in progress"; ผ่าน → ต่อคิว momentary, ผลลัพธ์ `{"ok": True, "tool": name, "state": "queued"}`
  - `stop_intent(channel: str) -> dict` (`{"ok": True, "stopped": channel}` หรือ `{"ok": True, "stopped": None}`; channel ไม่รู้จัก → error)
  - `stop_all() -> dict` (ปิด intent ทุก channel + เคลียร์ momentary + `release_all`; `{"ok": True, "stopped": [channels]}`; ไม่ปล่อย event `finished`/`rejected`)
  - `abort_all_now() -> None` (เหมือน `stop_all` แต่ไม่คืนค่า; เรียกจากเธรดอื่นได้ทันที — ปล่อยปุ่มทันทีไม่รอ tick)
  - event ที่ส่งผ่าน `on_event` (เรียกนอก lock): `{"type": "finished", "channel", "tool", "args", "elapsed_s"}` (generator จบเอง), `{"type": "expired", "channel", "tool", "args", "elapsed_s"}` (ชน cap), `{"type": "rejected", "channel"|None, "tool", "error"}` (generator raise — รวม momentary), `{"type": "focus_lost"}` (ครั้งเดียวต่อการหลุดหนึ่งครั้ง)
  - **กติกา tick**: ทุก tick ภายใต้ `self._lock` (RLock): ถ้า mode==RUNNING → ตรวจ `foreground_check()` (None = ผ่าน); ถ้าไม่ผ่าน → `release_all`, `_fg_lost=True`, ส่ง event `focus_lost` ครั้งแรก, ไม่เดินนาฬิกา/ไม่ step; ถ้าผ่าน → `_fg_lost=False`, `_active_time += dt`, ถ้า `_needs_repress` → กด token ใน `ctx.held` ของทุก intent + momentary ปัจจุบัน แล้วเคลียร์ flag; step generator ของแต่ละ intent เมื่อ `now_active >= next_tick_at` (จำกัดสูงสุด 4 ครั้ง/intent/tick; delay ที่ yield ≤ 0 → ใช้ `1e-3`), ตรวจ `cap_deadline` ก่อน step (ชน → `gen.close()`, `release_held`, event `expired`), `StopIteration` → `release_held`, event `finished`; momentary: current generator ตัวเดียวต่อ tick ในลูปเดียวกับ intent, จบแล้ว `pop` ตัวถัดไป; generator ทุกตัวถูกสร้างด้วย `SkillContext(input=..., params=..., profile=..., clock=self.active_time, rect_provider=self._get_rect)`; generator ตัวแรกถูก `next()` ทันทีตอน `apply` (inside lock) เพื่อให้การกดปุ่มเริ่ม occur ทันทีไม่ต้องรอ tick ถัดไป — **ไม่ใช่**: ให้ tick แรกหลัง apply เป็นตัวเริ่ม (via `next_tick_at = active_time` ตอนใส่) เพื่อให้ทุกอย่างเกิดในเธรดเดียว; `apply` ต้องไม่เรียก `next()` เอง
- หมายเหตุ: وقتی mode != RUNNING และเคย RUNNING มาก่อน → เรียก `input.release_all()` ครั้งเดียว (track `_was_active`)

**Tests (`tests/test_executor.py`, ใช้ `DryRunInputBackend` + `build_registry()` + `Profile(id="t")` + `FakeClock` หรือเวลาจริงช่วงสั้น 0.1–0.4 วิ):**
- [ ] `test_move_continues_while_caller_does_nothing` — `apply("move", {"direction":"forward"})` → press w; รอ 0.25 วิ → ยังไม่ release; `stop_intent("move")` → release w ทันที (±1 tick), event ไม่มี `finished`
- [ ] `test_finite_move_releases_after_seconds_and_emits_finished` — `move(forward, seconds=0.15)` → มี press w → release w ภายใน 0.4 วิ + event `finished`
- [ ] `test_replacing_move_releases_old_key_before_new_press` — `move(forward)` → `move(backward)`; timeline ต้องมี `release w` ก่อน `press s`; ผลลัพธ์ `replaced=True`
- [ ] `test_layers_combine_move_attack_look` — `move(forward)` + `attack()` + `look(dx=120, dy=0, duration_ms=120)` พร้อมกัน: timeline มี press w, press mouse_left, move_rel รวม 120 และ event `finished` ของ look; intent move/attack ยังอยู่
- [ ] `test_open_ended_intent_expires_at_cap` — limits `intent_max_seconds=0.2`: `attack()` → ภายใน 0.6 วิ มี event `expired` + release mouse_left + status ว่าง
- [ ] `test_momentary_conflict_rejected_and_no_leftover_keys` — `move(forward)` แล้ว `press_key("w")` → `ok=False`, error มีคำว่า busy; `jump()` ขณะ move → `ok=True` และ timeline มี press space + release space
- [ ] `test_click_at_rejected_while_look_active_and_after_look_ok` — หลัง look จบ ~0.3 วิ → `click_at` ok (rect ตั้งด้วย `set_client_rect(Rect(100,50,800,600))`, x=500 y=500 → move_abs(500, 350))
- [ ] `test_pause_releases_keys_keeps_intents_and_resume_represses` — `move(forward, seconds=0.3)`; รอ 0.1 → `set_mode(PAUSED)` → release w, status ยังมี move; รอ 0.35 (เกินเวลาเดิมถ้านาฬิกาไม่หยุด) → ยังไม่ finished; `set_mode(RUNNING)` → press w อีกครั้ง → หลังจากนั้น ~0.2 วิ → release + `finished` (พิสูจน์ว่าเวลาที่พักไม่นับ)
- [ ] `test_focus_lost_releases_all_emits_once_and_blocks_input_until_running_again` — foreground_check จาก flag; ระหว่าง `move(forward)` + `attack()` ตั้ง flag False → release w + mouse_left, event `focus_lost` ครั้งเดียว (รออีก 0.15 วิ ไม่มีเพิ่ม), active_time หยุดเดิน; ตั้ง flag True + `set_mode(RUNNING)` → repress w + mouse_left, ไม่มี press อื่นแปลกปลอม
- [ ] `test_stop_all_and_abort_all_now_release_everything_within_one_tick` — `move` + `attack` + `jump` → `abort_all_now()` → ภายใน 50 ms ทุก token ถูกปล่อย, status ว่าง, ไม่มี event `finished`
- [ ] `test_generator_exception_becomes_rejected_event_and_releases` — ลงทะเบียน intent ทดสอบที่ raise หลัง press → event `rejected`, ไม่มีปุ่มค้าง
- [ ] `test_press_key_not_allowed_rejected` (`"win"`, `"alt"`, hotkey ที่อยู่ใน reserved_keys)
- [ ] FAIL → implement → PASS → commit

---

### Task 5: Imaging (resize, grid, JPEG)

**Files:**
- Create: `gameplayer/imaging.py`, `tests/test_imaging.py`

**Interfaces (Produces):**
- `@dataclass ProcessedFrame: image: PIL.Image.Image; jpeg: bytes` (`image.mode == "RGB"`)
- `process_frame(image: PIL.Image.Image, *, width: int = 1024, quality: int = 80, grid: bool = True) -> ProcessedFrame`
  - scale = `min(1.0, width / max(w, h))` (ไม่ upscale); resize ด้วย `Image.LANCZOS`; แปลงเป็น RGB (ทิ้ง alpha บนพื้นดำ)
  - grid: เส้นตาราง 10×10 ช่อง (11 เส้นแต่ละแกน) สีขาวอมเทาโปร่งแสง + ป้ายตัวเลข `0,100,...,1000` ตามขอบบน (แกน x) และขอบซ้าย (แกน y) ตัวอักษรอ่านง่ายบนพื้นทั้งสว่างและมืด; ค่า 0–1000 คือสเกลพิกัดเดียวกับ `click_at`
  - JPEG encode `quality=quality`

**Tests (`tests/test_imaging.py`):**
- [ ] `test_scales_longest_side_down_to_width_preserving_aspect` (1600×900 → 1024×576; 900×1600 → 576×1024)
- [ ] `test_does_not_upscale_small_images_and_non_16_9` (640×480 width=1024 → 640×480; 500×500 → 500×500)
- [ ] `test_rgba_converted_to_rgb_jpeg_decodable` (`Image.open(BytesIO(jpeg))` size ตรง, mode RGB)
- [ ] `test_grid_overlay_changes_pixels_but_keeps_dimensions_and_zero_size_ok`
- [ ] FAIL → implement → PASS → commit

---

### Task 6: WinAPI + Capture (WGC หลัก, mss สำรอง)

**Files:**
- Create: `gameplayer/winapi.py`, `gameplayer/capture.py`, `tests/test_winapi.py`, `tests/test_capture.py`
- ตรวจ API ของ `windows_capture` 2.0.1 ที่ติดตั้งจริงก่อนเขียน (`.\.venv\Scripts\python.exe -c "import windows_capture, inspect; print(dir(windows_capture))"`)

**Interfaces (Produces):**
- `winapi.py` (ctypes, ทำงานบน Windows):
  - `get_foreground_hwnd() -> int`, `is_window(hwnd: int) -> bool`, `set_foreground_hwnd(hwnd: int, timeout_s: float = 1.0) -> bool` (ถ้าย่ออยู่ `ShowWindow(SW_RESTORE)`; ลอง `SetForegroundWindow` ซ้ำจน `GetForegroundWindow()==hwnd` หรือหมดเวลา)
  - `client_rect_on_screen(hwnd: int) -> Rect | None` (`GetClientRect` + `ClientToScreen`; rect ว่าง/ย่อ → None), `window_title(hwnd) -> str`, `process_name_for_hwnd(hwnd) -> str` (OpenProcess + QueryFullProcessImageNameW → basename; fail → "")
  - `list_windows(exclude_pid: int | None = None) -> list[WindowInfo]` (EnumWindows: visible, มี title ไม่ว่าง, ไม่ใช่ tool window/cloaked, ข้าม process ตัวเอง)
  - `class RealForeground`: `check(hwnd) -> bool` (`get_foreground_hwnd()==hwnd`), `restore(hwnd) -> bool` (`set_foreground_hwnd`), `exists(hwnd) -> bool` (`is_window`)
  - `hotkey_name_to_vk(name: str) -> int | None` (f1–f12, esc, pause, scroll_lock, insert, delete, home, end, page_up, page_down)
- `capture.py`:
  - `class CaptureError(RuntimeError)`
  - `class CaptureBackend(ABC): kind: str; grab() -> Frame; close() -> None`
  - `class MssCapture(CaptureBackend)`: `__init__(hwnd: int, rect_provider=client_rect_on_screen)`; `grab()`: ขอ rect ปัจจุบัน → `mss` จับ bbox → `PIL.Image.frombytes("RGB", size, raw.rgb)` (คืน `Frame(image, time.time(), rect, "mss")`; rect None/จับไม่ได้ → `CaptureError`); สร้าง `mss.mss()` ข้างใน `grab()` หรือเก็บต่อ instance/เธรด
  - `class WGCCapture(CaptureBackend)`: จับรายหน้าต่างด้วย HWND ผ่าน `windows_capture` (เก็บภาพล่าสุดในตัวแปรภายใต้ lock + `threading.Event`; `grab()` รอภาพใหม่สุดไม่เกิน ~1.0 วิ, ถ้าได้ภาพเดิมซ้ำ/หมดเวลา → `CaptureError`; frame ดิบเป็น BGRA → PIL RGB); `start()` ภายใน `__init__`; `close()` หยุด session
  - `make_capture(hwnd: int, prefer_wgc: bool = True) -> CaptureBackend`: ถ้า prefer_wgc → ลอง `WGCCapture(hwnd)` (ล้มเหลว → ปิดแล้ว fallback); จากนั้น `MssCapture(hwnd)`; ถ้าใช้ไม่ได้ทั้งคู่ → `CaptureError`

**Tests:**
- [ ] `tests/test_winapi.py`: `test_list_windows_returns_current_python_console_or_some_window` (ถ้าเครื่องมีหน้าต่าง visible อย่างน้อย 1 → list ไม่มี error และทุกตัวมี hwnd>0, title ไม่ว่าง — skip ถ้าไม่มี); `test_client_rect_and_foreground_smoke` (ใช้ hwnd ของหน้าต่างแรก: `client_rect_on_screen` คืน Rect ที่ width/height ≥ 0 หรือ None โดยไม่ raise; `is_window(0)` False); `test_hotkey_names_map`; `test_real_foreground_fake_hwnd_restore_false`
- [ ] `tests/test_capture.py`: `test_mss_grab_returns_client_frame` (สร้างหน้าต่าง test จริงด้วย `tkinter` หรือ Qt ขนาด 320×240 พื้นสีเข้ม → `MssCapture(hwnd).grab()` → image size ตรง client area ±2px, source=="mss"; ปิดหน้าต่างใน teardown); `test_mss_grab_minimized_or_bad_hwnd_raises_capture_error`; `test_make_capture_falls_back_to_mss_for_bad_hwnd_or_returns_error` (hwnd=0 → `CaptureError`); `test_wgc_grab_live_smoke` (หน้าต่าง test เดียวกัน: ถ้า `WGCCapture` สร้างได้ → grab ได้ภาพขนาดตรง; ถ้า environment ไม่รองรับ → pytest.skip)
- [ ] FAIL → implement → PASS → commit (ระบุใน commit ว่า WGC live smoke ผ่าน/ถูก skip เพราะอะไร)

### Task 7: Ollama client + fake server

**Files:**
- Create: `gameplayer/ollama.py`, `tests/fake_ollama.py` (หรือ `tests/fakes.py`), `tests/test_ollama.py`

**Interfaces (Produces):**
- `class OllamaError(RuntimeError)`
- `@dataclass ModelInfo: name: str; capabilities: list[str]`
- `@dataclass ChatResult: content: str; thinking: str; tool_calls: list[dict]; aborted: bool = False; total_duration_ms: float | None = None; eval_count: int | None = None` — `tool_calls` normalize เป็น `[{"id": "call_0", "name": str, "arguments": Any}]` (arguments: ถ้าเป็น dict ใช้เลย, ถ้าเป็น str → `json.loads`; ถ้า parse ไม่ได้ → `{"__parse_error__": raw_str}`; ถ้าเป็นค่าอื่น → `{"__parse_error__": repr}`)
- `class OllamaClient`:
  - `__init__(self, base_url: str, timeout_s: float = 60.0)` (httpx.Client; `trust_env=False` กัน proxy env แทรก)
  - `list_models() -> list[ModelInfo]` — GET `/api/tags`; ขาด capabilities → `[]`
  - `show_model(model: str) -> list[str]` — POST `/api/show` `{"model": model}` → `capabilities` (ไม่มี key → `[]`); 404/error → `OllamaError`
  - `capabilities(model) -> list[str]` — `show_model` ก่อน; ถ้าว่างค่อยหาจาก `list_models`
  - `chat(model, messages, *, tools=None, think=False, temperature=0.2, num_ctx=8192, cancel: threading.Event | None = None) -> ChatResult`
    - POST `/api/chat` `{"model", "messages", "tools"(ถ้ามี), "stream": True, "think": think, "options": {"temperature": temperature, "num_ctx": num_ctx}}`
    - อ่านทีละบรรทัด NDJSON: สะสม `message.content`, `message.thinking`; `message.tool_calls` (chunk ที่มี) → เก็บไว้ (ถ้าหลาย chunk ให้ต่อท้าย); บรรทัด `done: true` → `total_duration` (ns → ms), `eval_count`
    - ระหว่างอ่าน: ถ้า `cancel.is_set()` → ปิด response แล้วคืน `ChatResult(..., aborted=True)` ทันที (ต้องคืนภายใน ~0.3 วิ หลัง set)
    - HTTP error / connect error / timeout → `OllamaError(f"...")` (timeout ใช้ `timeout_s` เป็น read timeout)
  - `close() -> None`; รองรับ context manager
- `tests/fake_ollama.py`: `class FakeOllamaServer` — `ThreadingHTTPServer` บน `127.0.0.1:0` เธรด daemon; `base_url`; `requests: list[dict]` (body ของ /api/chat แต่ละครั้ง); `script: list[dict]` คิวคำตอบ /api/chat: `{"content": str="", "thinking": str="", "tool_calls": [{"name","arguments"}] (จะห่อเป็นรูปแบบ Ollama), "chunk_delay_s": float=0.0, "total_ms": float=100, "eval_count": int=10, "options_extra": optional}`; `models: list[dict]` สำหรับ /api/tags (ค่าเริ่มต้นมี qwen3.5:4b ที่มี capabilities vision/tools/thinking); `show_caps: dict[str, list[str]]`; `on_chat` hook (callable(req)->None) สำหรับ signal ว่าเริ่มรับ request แล้ว; วิธีสตรีม: แบ่ง content เป็นชิ้นละ ~1 ตัวอักษร? ใช้ 4 chunk พอ (มี `chunk_delay_s` คั่นแต่ละ chunk รวม chunk สุดท้าย done) → เทสต์ cancel ได้; `close()`

**Tests (`tests/test_ollama.py`):**
- [ ] `test_list_models_parses_capabilities` (qwen3.5:4b → vision, tools, thinking)
- [ ] `test_show_model_caps_and_error_on_unknown` (404 → OllamaError)
- [ ] `test_chat_accumulates_streamed_content_and_metrics` (content "hello world" หลาย chunk → "hello world", total_duration_ms≈100, eval_count 10)
- [ ] `test_chat_parses_tool_calls_with_variants` (arguments เป็น dict; เป็น JSON string → dict; เป็น string เสีย → `{"__parse_error__": ...}`)
- [ ] `test_chat_sends_tools_think_and_options` (ตรวจ body ที่เซิร์ฟเวอร์ได้รับ: tools, think False, options.temperature 0.2, num_ctx 8192, stream True)
- [ ] `test_chat_cancel_mid_stream_returns_aborted_quickly` (chunk_delay 0.15 วิ × 6; ตั้ง cancel หลัง request เริ่ม 0.1 วิ → คืน `aborted=True` ภายใน 0.5 วิ)
- [ ] `test_chat_connection_refused_raises_ollama_error`
- [ ] FAIL → implement → PASS → commit

---

### Task 8: Prompts, tool schemas, state text, Conversation

**Files:**
- Create: `gameplayer/prompts.py`, `tests/test_prompts.py`

**Interfaces (Produces):**
- `tool_schema_for(spec: ToolSpec) -> dict` — `{"type":"function","function":{"name","description","parameters":{"type":"object","properties":{...},"required":[...]}}}` (Param type → JSON schema; `enum` → `"enum"`; `minimum/maximum` → `"minimum"/"maximum"`; default ใส่ `"default"` เมื่อไม่ใช่ None; `required` → ใส่ชื่อใน `required`)
- `control_tool_schemas() -> list[dict]` — `finish(summary string required)`, `ask_user(question string required)`, `stop_all()`, `wait(seconds number required, min 1, max = wait_max)` (wait_max ส่งเป็นพารามิเตอร์)
- `build_tool_schemas(registry, packs, *, wait_max_seconds: float = 30.0) -> list[dict]` — `stop(channel enum move/look/attack/use, required)` + `registry.tools_for_packs(packs)` + control tools (เรียง: control, stop, intents/actions)
- `build_system_prompt(profile: Profile, config: AppConfig) -> str` (อังกฤษ; ครอบคลุมทุกข้อจากสเปก §5.5: บทบาท controller ของ intent คงอยู่, ความหมายของ look dx/dy, click_at 0–1000, intent ไม่ระบุเวลาทำต่อระหว่างคิด/ไม่ต้องสั่งซ้ำ, ก้าวสั้น ≤ ~5 วิ, stop_all/เปลี่ยน intent เมื่อหยุด, finish/ask_user, ตอบข้อความเปล่าเมื่อไม่เปลี่ยนอะไร, ห้ามออกนอกหน้าต่างเกม, ภาษาเดียวกับเป้าหมาย, intents ค้างมีเพดาน `intent_max_seconds` วิ + ต่อท้าย `profile.system_prompt_extra`)
- `profile_prompt_info(profile: Profile, registry: SkillRegistry) -> str` — ชื่อ profile/เกม, รายการ binding ที่ใช้ได้ (เช่น `forward=w ... attack=mouse_left`), cursor mode, packs/tools เพิ่มเติมที่มี
- `format_elapsed(seconds: float) -> str` → `"mm:ss"`
- `format_state_text(*, step: int, active_elapsed: float, goal: str, intents: list[ActiveIntentInfo], events: list[dict], instructions: list[str]) -> str` — มีบรรทัด `t=mm:ss | step N | goal: ...`; `Active intents:` ระบุ `channel: tool(args) — running X.Xs (auto-stop in Y.Ys)` หรือ `(none)`; `Events since your last turn:` แต่ละ event สรุปสั้น ๆ (`look finished after 0.2s`, `attack expired after 15.0s`, `jump rejected: ...`); `User instructions:` ถ้ามี
- `class Conversation`:
  - `__init__(self, system_prompt: str, goal: str, goal_info: str)`
  - `add_user(state_text: str, jpeg: bytes) -> None` (base64 ใน `"images"`)
  - `add_assistant(content: str, tool_calls: list[dict]) -> None` (`tool_calls` → `[{"function": {"name": tc["name"], "arguments": tc["arguments"]}}]`, ละถ้าว่าง)
  - `add_tool_result(name: str, result: dict) -> None` (`{"role":"tool","tool_name":name,"content": json.dumps(result, ensure_ascii=False)}`)
  - `rollback_last_user() -> bool` (ถ้ารอบท้ายมีแค่ user ที่ยังไม่มี assistant/tool → pop แล้วคืน True)
  - `build(*, history_steps: int, image_history: int) -> list[dict]` — `[system, goal_user] + รอบท้ายสุดจำนวน `history_steps` รอบ`; รอบ = `[user, assistant, tool...]`; แนบ `images` เฉพาะ user ของ `image_history` รอบท้ายสุด (รอบอื่นตัด `images` ออก); ข้อความ goal_user ไม่มีรูป
  - `turn_count` property
- `conversation_from_history` ไม่ต้องมี (GUI เก็บ log เอง)

**Tests (`tests/test_prompts.py`):**
- [ ] `test_tool_schemas_cover_all_16_tools_and_shapes` (ชื่อครบ, stop enum, finish/ask_user/stop_all/wait, move enum direction, look required dx/dy, minecraft tools เมื่อ packs มี minecraft)
- [ ] `test_validate_roundtrip_each_schema_is_valid_json_schema_shape` (properties/required ตรงกับ Param)
- [ ] `test_system_prompt_mentions_continuation_rules_and_extra` (มีคำสำคัญ: "continue", "until you replace or stop", "do not repeat", "0-1000", "finish", "ask_user", "Win", "Alt"; และต่อท้าย system_prompt_extra ของ profile)
- [ ] `test_format_state_text_lists_intents_events_instructions` (มี "auto-stop in", "finished after", "User instructions: …")
- [ ] `test_conversation_build_trims_history_and_strips_old_images` (สร้าง 12 รอบ → build(history_steps=8, image_history=1): จำนวน assistant = 8, มี `images` แค่ user ตัวสุดท้าย 1 ข้อความ + goal_user ไม่มี images; รอบล่าสุดถ้ามี assistant+tools ก็คงอยู่)
- [ ] `test_conversation_rollback_last_user_only_when_unanswered` (เพิ่ม user → rollback True; เพิ่ม assistant → rollback False/ไม่ลบ assistant)
- [ ] `test_assistant_tool_calls_shape_and_tool_result_json`
- [ ] FAIL → implement → PASS → commit

---

### Task 9: RunStore

**Files:**
- Create: `gameplayer/store.py`, `tests/test_store.py`

**Interfaces (Produces):**
- `class RunWriter`: `dir: Path`; `log(event: dict) -> None` (เติม `"t": time.time()` ถ้าไม่มี, append JSON line UTF-8 + flush; thread-safe ด้วย lock), `save_frame(step: int, jpeg: bytes) -> Path` (`frames/step_{step:04d}.jpg`), `write_summary(summary: dict) -> None` (`summary.json`)
- `class RunStore`: `__init__(self, base_dir: Path, keep: int = 20)`; `start_run(meta: dict) -> RunWriter` (สร้าง `base_dir/YYYYMMDD-HHMMSS` ถ้าซ้ำเพิ่ม `-2`, `-3`; เขียน event `{"event":"start", **meta}`; เรียก `prune()` ก่อนสร้าง); `prune() -> None` (เก็บ dir ที่ชื่อขึ้นต้นด้วยตัวเลขไว้ใหม่สุด `keep` ชุด เรียงตามชื่อ; ลบที่เกินด้วย shutil.rmtree); `latest_dir() -> Path | None`; `list_runs() -> list[Path]` (ใหม่ → เก่า)

**Tests (`tests/test_store.py`):**
- [ ] `test_start_run_creates_dir_jsonl_and_frame_and_summary` (อ่าน jsonl กลับได้ทุกบรรทัด, t มีค่า)
- [ ] `test_prune_keeps_newest_n` (สร้าง 5 run keep=3 → เหลือ 3 ชุดใหม่สุด)
- [ ] `test_same_second_collision_gets_suffix` (mock เวลา/ชื่อซ้ำ → dir ไม่ทับกัน)
- [ ] `test_latest_dir_and_list_runs_order`
- [ ] FAIL → implement → PASS → commit

### Task 10: Orchestrator (state machine, turn loop, control tools)

**Files:**
- Create: `gameplayer/orchestrator.py`, `tests/test_orchestrator.py`
- Modify: `tests/fakes.py` (เพิ่ม `FakeCapture`, `FakeForeground`, `make_frame_image`, `wait_until`), `tests/fake_ollama.py` (รองรับ `"status": 500` ต่อ script entry → ตอบ HTTP error)

**Interfaces (Consumes):** Task 2–9 ทั้งหมด. **Interfaces (Produces):**
- `class ForegroundController(Protocol): check(hwnd) -> bool; restore(hwnd) -> bool; exists(hwnd) -> bool` (ของจริง = `winapi.RealForeground`)
- `class Orchestrator`:
  - `__init__(self, *, config: AppConfig, profile: Profile, target_hwnd: int, target_title: str, capture: CaptureBackend, input_backend: BaseInputBackend, client: OllamaClient, registry: SkillRegistry, store: RunStore, foreground: ForegroundController, hotkey=None, listener: Callable[[str, dict], None] | None = None, limits: ExecutorLimits | None = None, image_processor=process_frame)` — สร้าง `Executor` ภายใน (on_event = `self._on_executor_event`, allowed_keys = `config.allowed_keys`, reserved = `{config.stop_hotkey}` ถ้าเปิด hotkey) แต่ยังไม่ start; `self._state = RunState.IDLE`
  - `start() -> None` (เริ่ม executor + worker thread), `shutdown() -> None` (ยกเลิกถ้ามีงาน + หยุด worker + `executor.shutdown()` + client ไม่ปิด)
  - `start_job(goal: str) -> bool` (เฉพาะ state IDLE และ goal ไม่ว่าง → ตั้งคำขอ, คืน True), `pause() -> None`, `resume() -> None`, `cancel() -> None` (ตั้งธง + `_active_cancel.set()` + `executor.abort_all_now()` ทันที), `send_instruction(text: str) -> bool` (state RUNNING/PAUSED → เข้าคิว, คืน True), `answer(text: str) -> bool` (state WAITING_USER → เก็บคำตอบ + ขอ resume)
  - `snapshot() -> dict` คีย์: `state` (str), `pause_reason` (`"user"|"focus_lost"|"capture_failed"|"model_error"|"model_idle"|None`), `pause_message` (str), `steps`, `max_steps`, `active_elapsed` (วินาที; = `executor.active_time() - base` เฉพาะตอนมีงาน), `model_busy` (bool), `goal`, `pending_question` (str|None), `last_message` (str)
  - `active_intents() -> list[ActiveIntentInfo]` (เรียก `executor.status()`), `wait_for(pred: Callable[[], bool], timeout: float = 3.0) -> bool` (poll 10 ms — ใช้ในเทสต์/สคริปต์)
  - listener events: `("state", snapshot)`, `("frame", {"image": PIL.Image, "step": int})`, `("model_text", {"step", "text", "duration_ms"})`, `("tool", {"step", "name", "args", "result"})`, `("question", {"text"})`, `("banner", {"kind", "text"})`, `("instruction_queued", {"text"})`, `("done", {"status", "summary", "steps", "elapsed"})` — เรียกจากเธรดของ orchestrator เสมอ
- **Worker loop (เธรดเดียว, ใช้ `self._cv = threading.Condition()`):** ลำดับความสำคัญต่อ iteration:
  1. `_shutdown` → ออก
  2. `_cancel_requested`: `executor.abort_all_now()`; `executor.set_mode(IDLE)`; ล้างธง/คิว/intents; ถ้าเคยมีงาน → store `{"event":"finish","status":"cancelled"}`, emit `done(status="cancelled", summary="ยกเลิกโดยผู้ใช้", ...)`; state = IDLE; hotkey.set_active(False); emit state
  3. `_start_requested` และ state == IDLE → `_begin_job(goal)`: reset counters/conversation/store writer (`store.start_run({"goal","profile": profile.id,"model": config.model,"hwnd": target_hwnd})`), `_active_base = executor.active_time()`, `executor.set_mode(RUNNING)`, hotkey.set_active(True), state = RUNNING, emit state
  4. `_resume_requested` และ (state == PAUSED หรือ (state == WAITING_USER และ `_answer is not None`)) → `_resume_requested=False`; ถ้า `not foreground.exists(hwnd)` → `_finish_job("window_closed", ...)`; ถ้า `not foreground.restore(hwnd)` → emit `banner({"kind":"error","text":"คืนโฟกัสให้เกมไม่สำเร็จ — กดเล่นต่ออีกครั้ง"})`, คงสถานะเดิม; สำเร็จ: ถ้า state == WAITING_USER → เพิ่ม tool result ของ ask_user (`{"ok": True, "answer": ans}`) + log/emit `tool`, ล้าง `_pending_question`; state = RUNNING; `executor.set_mode(RUNNING)`; `_next_turn_at = 0`; emit state
  5. `_pause_requested` และ state == RUNNING → ถ้า `not foreground.exists(hwnd)` → `_finish_job("window_closed", ...)`; ไม่งั้น state = PAUSED, `pause_reason = reason`, `executor.set_mode(PAUSED)`, emit state + banner (focus_lost → "เกมหยุดชั่วคราวเพราะคุณสลับมาที่แอป — กด เล่นต่อ หรือ ยกเลิก")
  6. state == WAITING_USER → `cv.wait(0.05)` (ไม่มี turn)
  7. state == PAUSED → `cv.wait(0.05)`
  8. state == RUNNING: ถ้า `active_elapsed >= max_job_minutes*60` → `_finish_job("limit_time", ...)`; ถ้า `steps >= max_steps` → `_finish_job("limit_steps", ...)`; ถ้า `_wait_until_active is not None` และ `executor.active_time() < _wait_until_active` → `cv.wait(0.02)`; ถ้า `time.monotonic() < _next_turn_at` → `cv.wait(0.01)`; ไม่งั้น `_do_turn()`; จบแล้ว `_next_turn_at = time.monotonic() + cycle_min_delay_ms/1000`
- **`_do_turn()`** (ไม่ถือ `_cv` ระหว่างเรียกโมเดล):
  1. ตั้ง `_model_busy=True`; สร้าง `cancel_evt` เก็บเป็น `_active_cancel`
  2. ถ้า `not foreground.exists(hwnd)` → `_finish_job("window_closed", ...)`; return
  3. จับภาพ: ลอง 3 ครั้ง ห่าง 0.3 วิ (นอนแบบตรวจ cancel/pause/shutdown ทุก 20 ms) — ล้มเหลว → ตั้ง `_pause_requested="capture_failed"`, `_pause_message="จับภาพหน้าต่างเกมไม่ได้: …"`; return
  4. `processed = image_processor(frame.image, width=cfg.image_width, quality=cfg.jpeg_quality, grid=cfg.grid_overlay)`; `executor.set_client_rect(frame.client_rect)`
  5. ภายใต้ `_cv`: snapshot `events`, `instructions` (ยังไม่ลบ), `intents = executor.status()`, สร้าง `state_text = format_state_text(...)`, `conv.add_user(state_text, processed.jpeg)`, `messages = conv.build(history_steps=cfg.history_steps, image_history=cfg.image_history)`; emit `frame`
  6. `res = client.chat(model, messages, tools=self._tool_schemas, think=cfg.think, temperature=cfg.temperature, num_ctx=cfg.num_ctx, cancel=cancel_evt)`; จับ `OllamaError`: rollback user, `_consecutive_errors += 1`; emit banner/log; ถ้าครบ 3 → `_pause_requested="model_error"`; else `_next_turn_at = now + 1.0`; return
  7. ถ้า `res.aborted` หรือ cancel/pause/shutdown ถูกตั้งระหว่างนั้น → `conv.rollback_last_user()`; return (ไม่นับก้าว, ไม่ลบ events/instructions)
  8. commit: `_steps += 1`; `_consecutive_errors=0`; ลบ events/instructions ตาม snapshot ออกจาก deque; `conv.add_assistant(res.content, res.tool_calls)`; writer.save_frame(_steps, jpeg) + log events; emit `model_text`; `_last_message = res.content or _last_message`; ถ้าไม่มี tool_calls → `_consecutive_text_only += 1` (ครบ 3 → `_pause_requested="model_idle"`), return; ไม่งั้น reset
  9. ประมวลผล tool calls ตามลำดับ (เกิน `max_actions_per_turn` → ตัด + เพิ่มผล `{"ok": False, "error": "too many tool calls in one turn (max N); ignored"}`):
     - `_execute_tool_call(name, args) -> tuple[dict | None, tuple[str, str] | None]`:
       - `finish`: `({"ok": True}, ("finish", summary))`
       - `ask_user`: `(None, ("ask", question))` (question ว่าง → error result)
       - `stop_all`: `(executor.stop_all(), None)`
       - `wait`: clamp 1..`wait_max_seconds`; `_wait_until_active = executor.active_time() + seconds`; `({"ok": True, "wait_seconds": s, "note": "active intents keep running during the wait"}, None)`
       - `stop`: `(executor.stop_intent(args.get("channel")), None)`
       - อื่น ๆ: `spec = registry.get(name)`; ต้องอยู่ใน `self._enabled_tools`; ไม่ใช่ → `({"ok": False, "error": f"unknown tool '{name}'"}, None)`; `args` ไม่ใช่ dict (หรือมี `__parse_error__`) → error result; ไม่งั้น `executor.apply(name, args)`
     - tool call ที่ arguments มี `__parse_error__` → `{"ok": False, "error": "invalid arguments JSON"}` (ไม่ส่งเข้า executor)
     - ถ้าได้ `("ask", q)`: อย่าเพิ่งเพิ่ม tool result — เก็บ `_pending_ask_tool = name`, ข้าม call ที่เหลือ; ถ้า `("finish", s)` → emit tool event (result `{"ok": True}`), เพิ่ม tool result, แล้ว `_finish_job("finished", s)` ทันที; tool result อื่นเพิ่มเข้า conv + emit `tool` + log
  10. ถ้า ask: state = WAITING_USER, `_pending_question = q`, `_answer=None`, `_resume_requested=False`, `executor.stop_all()`, `executor.set_mode(IDLE)`, hotkey.set_active(False→คงไว้? ให้ F9 ยังยกเลิกได้: hotkey เปิดตลอดงาน), emit `question`, emit state; return
  11. สุดท้าย `_model_busy=False`
- **`_finish_job(status, summary)`**: under cv: เก็บ steps/elapsed; `executor.stop_all()`; `executor.set_mode(IDLE)`; state = IDLE; ล้าง pause/answer/instructions/`_pending_question`/`_wait_until_active=None`; `_model_busy=False`; writer log `{"event":"finish","status","summary","steps","elapsed"}` + `write_summary`; hotkey.set_active(False); emit `done`, emit state
- **`_on_executor_event(ev)`** (เธรด executor): under cv: `_events.append(ev)`; writer.log `{"event":"intent_event", **ev}`; ถ้า `ev["type"]=="focus_lost"` และ state == RUNNING และไม่ cancel → `_pause_requested = _pause_requested or "focus_lost"`; `_active_cancel.set()`; notify_all
- UX ของ answer/resume รวมกัน: `answer()` ใน WAITING_USER ตั้ง `_resume_requested=True`; ถ้า `foreground.restore` ล้มเหลว → คง state WAITING_USER และ `_answer` ยังอยู่ → GUI แสดง banner error และปุ่ม "ตอบ/เล่นต่อ" เรียก `resume()` ซ้ำ; `resume()` ใน WAITING_USER ทำงานเมื่อ `_answer is not None`

**Tests (`tests/test_orchestrator.py` — ใช้ `FakeOllamaServer` + `DryRunInputBackend` + `FakeCapture` + `FakeForeground` + `RunStore(tmp_path)`; config ปรับ `cycle_min_delay_ms=50`, `max_steps` ตามเทสต์; helper `make_orch(...)` + `wait_for`):**
- [ ] `test_continuous_intent_keeps_running_while_model_is_slow` — turn1 `move(forward)`; turn2 content-only "still walking" (`chunk_delay_s=0.1`, content ยาวพอให้ ≥3 chunks); turn3 `finish("done")`: ขณะ request ที่ 2 เข้ามาแล้วรอ 0.1 วิ → `"w" in backend.pressed()` และยังไม่มี `release w`; หลัง done → `w` ถูกปล่อย, state idle, steps 3
- [ ] `test_turn_messages_contain_tool_results_state_text_and_image` — turn1 `look(dx=100, dy=0, duration_ms=60)`; turn2 `finish("ok")`: `server.requests[1]["messages"]`: มี tool message ที่มี `"ok": true`, user message ล่าสุดมี `"images"` 1 รูป และข้อความ state มี `"Active intents"` / `"Events since your last turn"`; `finish("ok")` → done summary "ok"
- [ ] `test_pause_mid_stream_discards_turn_and_resume_replays_fresh` — turn1 content-only ช้า (`chunk_delay_s=0.1`, ยาว ≥4 chunks), turn2 `finish("ok")`: เริ่มงาน → `wait_for(lambda: len(server.requests) >= 2)`? (turn1 = goal turn) — pause ขณะ request แรกเข้ามา → ภายใน 0.4 วิ state == "paused", steps == 0; รอ 0.4 วิ → `len(server.requests)` ยังเป็น 1; `resume()` → waiting จนถึง done: status "finished", steps == 1 (เทิร์นที่ถูกพักไม่นับ), `foreground.restore_calls` มี `target_hwnd`
- [ ] `test_cancel_mid_stream_releases_keys_immediately` — turn1 `move(forward)`; turn2 content-only ช้า: หลัง request ที่ 2 เข้ามา → `cancel()` → ภายใน 0.3 วิ: `snapshot()["state"] == "idle"`, timeline มี `release w`, done event `status == "cancelled"`; รอ 0.5 วิ → ไม่มี request ใหม่
- [ ] `test_finish_stops_all_intents_and_emits_done_summary` — turn1: `move(forward)` + `attack()`; turn2: `finish("built shelter")` → หลัง done: state idle, `backend.pressed()` ว่าง, done summary "built shelter", steps 2, มีไฟล์ `runs/<ts>/summary.json` + `frames/step_0001.jpg`, `step_0002.jpg`
- [ ] `test_ask_user_stops_intents_freezes_clock_then_continues_with_answer` — turn1: `move(forward)` + `ask_user("which way?")` → state "waiting_user", `w` ถูกปล่อย, event `question` text "which way?"; จำ `active_elapsed` → นอน 0.35 วิ → เท่าเดิม; `answer("left")` → waiting done: `server.requests[1]["messages"]` มี tool result ของ ask_user ที่มี `"answer": "left"`; turn2 `finish("went left")` → status finished
- [ ] `test_focus_loss_pauses_keeps_intents_and_resume_represses` — turn1 `move(forward)`; รอ press w → ตั้ง `foreground.focused = False` → waiting state "paused", pause_reason "focus_lost", `w` ถูกปล่อย, ไม่มี request เพิ่ม (นับ request ค้างไว้), `active_intents()` ยังมี move; `resume()` → state "running" และ `w` ถูกกดอีกครั้ง; turn2 `finish("ok")` → done
- [ ] `test_restore_failure_stays_paused_with_banner` — หลัง focus_lost: `foreground.restore_ok = False` → `resume()` → รอ 0.3 วิ → state ยัง "paused", event `banner` kind "error"; ตั้ง `restore_ok = True` → `resume()` → "running"
- [ ] `test_window_closed_finishes_job_cleanly` — turn1 `move(forward)`; ตั้ง `foreground.exists_ = False; foreground.focused = False` → wait done: status "window_closed", state idle, `w` ถูกปล่อย
- [ ] `test_three_text_only_turns_pause_with_model_idle` — script content-only ×3 → state "paused", pause_reason "model_idle"
- [ ] `test_three_model_errors_pause_with_model_error` — script `[status 500, status 500, status 500]` → paused reason "model_error"; ไม่มี exception หลุด thread
- [ ] `test_bad_tool_calls_and_overflow_return_errors_not_crash` — `max_actions_per_turn=4`: turn1 tool_calls 5 ตัว: `unknown_tool()`, `press_key("win")`, `jump()`, `jump()`, `finish("x")` → ตัวที่ 5 ถูกตัด (ไม่มี done), tool events: unknown → ok False, win → ok False, jump queued ×2 (ตัวที่สองไม่ชน claims เพราะ claims ของตัวแรกอยู่ในคิว → ต้อง reject! ปรับกติกา: claims ของ momentary ที่รอคิว "ไม่" นับว่าชน กันเองได้—ให้ jump ซ้อนได้; **ตัดสินใจ**: claims ตรวจกับ held tokens ของ intent + claims ของ momentary ตัวปัจจุบันเท่านั้น (ไม่รวมคิว)); turn2 `finish("ok")` → done; ตรวจ `server.requests[1]` มี tool result ที่ error ครบ; เพิ่มเคส args `{"__parse_error__": "{"}` → result error "invalid arguments JSON"
- [ ] `test_limits_max_steps_and_max_time` — (a) `max_steps=2`, turn1/2 `move(forward, seconds=0.05)`, turn3 `finish` → done status "limit_steps" ก่อนถึง turn3, steps 2, ปุ่มถูกปล่อย (b) แยก orchestrator: `max_job_minutes=0.01` (0.6 วิ), turn1 `move(forward)` + `wait(30)` → ภายใน ~1.2 วิ done status "limit_time"
- [ ] `test_capture_failure_retries_then_pauses` — `capture.always_fail = True` → รอ state "paused", pause_reason "capture_failed", `capture.grab_calls == 3`
- [ ] `test_instruction_queued_delivered_next_turn` — turn1 `move(forward)`; `send_instruction("go left")`; turn2 `finish("ok")` → `server.requests[1]` ข้อความ user ล่าสุดมี `"User instructions:"` และ `"go left"`
- [ ] `test_wait_tool_holds_off_next_turn_while_intent_keeps_running` — turn1: `move(forward)` + `wait(0.3)` (ช่อง seconds ของ control tool รับ 0.3 ในการทดสอบ—คล็อกต์ clamp ขั้นต่ำ 0.05 ใน implement? ใช้ 0.3 ปกติ); บันทึกเวลา request ที่ 1; รอจนมี request ที่ 2 → ห่าง ≥ 0.25 วิ และระหว่างนั้น `"w" in backend.pressed()`; turn2 `finish("ok")`
- [ ] FAIL → implement → PASS → commit

---

### Task 11: Global hotkey (F9)

**Files:**
- Create: `gameplayer/hotkey.py`, `tests/test_hotkey.py`

**Interfaces (Produces):**
- `hotkey_vk(name: str) -> int | None` (ใช้ `winapi.hotkey_name_to_vk`)
- `class GlobalHotkey`: `__init__(self, vk: int, callback: Callable[[], None])`; `set_active(active: bool)`; `is_active() -> bool`; `start() -> None` (เธรด daemon ติดตั้ง `SetWindowsHookExW(WH_KEYBOARD_LL, ...)` + `GetMessageW` loop; เก็บ hook handle; ล้มเหลว → raise `OSError`); `stop() -> None` (PostThreadMessage WM_QUIT + `UnhookWindowsHookEx` + join); `hook_proc(nCode, wParam, lParam)` เป็น `@staticmethod` ที่เรียก `CallNextHookEx` เสมอเมื่อไม่ใช่คีย์เป้าหมาย: คืน 1 (กลืนปุ่ม) เฉพาะ `wParam in (WM_KEYDOWN, WM_SYSKEYDOWN)` และ vk ใน lParam == vk เป้าหมาย และ `active`
- pure helper `def is_trigger_event(vk: int, expected_vk: int, msg: int, active: bool) -> bool` (ทดสอบได้ ไม่ต้องมี hook จริง)
- **Tests (`tests/test_hotkey.py`)**: `test_is_trigger_event_matrix` (keydown ปกติ→True, keyup→False, ปุ่มอื่น→False, inactive→False); `test_global_hotkey_start_stop_does_not_crash` (start → is_alive → stop ภายใน 1 วิ; skip ถ้า SetWindowsHookEx ล้มเหลวใน environment)
- [ ] FAIL → implement → PASS → commit

---

### Task 12: GUI (PySide6, ไทย, always-on-top + โหมดย่อ) + entry point

**Files:**
- Create: `gameplayer/gui/__init__.py`, `gameplayer/gui/theme.py`, `gameplayer/gui/widgets.py`, `gameplayer/gui/main_window.py`, `gameplayer/app.py`, `gameplayer/__main__.py`, `run.bat`, `tests/test_gui_smoke.py`

**Interfaces (Produces):**
- `theme.py`: `STYLESHEET: str` (ธีมมืด: พื้น #1b1e24, การ์ด #232833, ตัวอักษร #e6e8ee, accent ฟ้า #4c9aff, ปุ่มอันตรายแดง #d9534f, สถานะ pills)
- `widgets.py`:
  - `class EventBridge(QObject): event = Signal(str, object)`
  - `class PreviewLabel(QLabel)`: `set_frame(pil_image)` เก็บ pixmap ต้นฉบับ, `resizeEvent` → scale KeepAspectRatio + SmoothTransformation; พื้นดำ; ข้อความ "ยังไม่มีภาพ" เมื่อว่าง
  - `class IntentChips(QWidget)`: `set_intents(list[ActiveIntentInfo])` แสดง chip ต่อ intent: `▶ move(forward) 3.2 วิ / เพดาน 15` (สัญลักษณ์ตาม channel: move ▶, look 👁, attack ⚔, use ✋); ว่าง → "ไม่มี action ค้างอยู่"
  - `class StepLogWidget(QListWidget)`: `add_tool(step, name, args, result, elapsed_s)` เพิ่มรายการ `#7 00:42 look(dx=-180) ✓` / `✗`; `add_text_marker(step, text)`; เก็บ entry dict (step, name, args, result, model_text) ; signal `entry_clicked = Signal(object)` → เปิด `StepDetailDialog` (รูป processed ของ step นั้น + ข้อความโมเดล + args/result JSON) — MainWindow เก็บ `self._step_frames: dict[int, PIL.Image]`; `clear_log()`
  - `class BannerLabel(QLabel)`: `show_banner(kind, text)` (kind ∈ info/warn/error/success → สีต่างกัน), `clear_banner()`
- `main_window.py`: `class MainWindow(QMainWindow)`:
  - `__init__(self, data_dir: Path | None = None)` — paths: `config.json`, `profiles/`, `packs/`, `runs/` ใต้ `data_dir` (default `data_dir()`); โหลด config + profiles + registry (`build_registry(packs_dir)`); สร้าง UI; `_apply_always_on_top()` (`setWindowFlag(Qt.WindowStaysOnTopHint, cfg.always_on_top)` + `show()` ใหม่); ตั้งชื่อ "AI Game Player"
  - แถบบน: `QComboBox` profile / หน้าต่างเกม (+ปุ่มรีเฟรช; item data = hwnd, แสดง "title — process") / โมเดล (+ปุ่มรีเฟรช; จาก `/api/tags` + แสดง "(ไม่มี vision/tools)" และเก็บ `_model_ok`), ปุ่ม `📌 อยู่บนสุด` (checkable, ผูกกับ `always_on_top`), ปุ่ม `โหมดย่อ`, ป้ายสถานะ (`● RUNNING ⟳ กำลังคิด…` ฯลฯ), เวลา `⏱ mm:ss`, `ก้าว n/300`, สถานะ Ollama
  - แท็บซ้าย (`QTabWidget` ใน `QScrollArea`): "เกม & หน้าต่าง" (ชื่อ profile, process_match, title_contains, packs เป็น checkbox จาก registry/pack ที่พบ, bindings 9 ช่อง, cursor_mode combo, online_risk, system_prompt_extra, ปุ่ม "บันทึกโปรไฟล์" "ทำสำเนา" "ลบ"); "โมเดล" (ollama_url, model, think, temperature, num_ctx, image_width, jpeg_quality, grid_overlay, history_steps, image_history, preview_fps); "ความปลอดภัย" (max_steps, max_job_minutes, intent_max_seconds, look_max_ms, wait_max_seconds, cycle_min_delay_ms, max_actions_per_turn, allowed_keys (comma), stop_hotkey combo, stop_hotkey_enabled, dry_run, always_on_top); "ขั้นสูง" (`QPlainTextEdit` JSON ของ profile ปัจจุบัน + ปุ่ม "ใช้ค่า JSON นี้") — ทุกการแก้ไข → อัปเดต dataclass + `save_config`/`store.save` ทันที (ตอนเลือก profile ใหม่โหลดค่าเข้าฟอร์มโดยไม่ทริกเกอร์ save)
  - กลาง: `PreviewLabel`, ป้าย "ล่าสุด: …", `QLineEdit` เป้าหมาย (ล็อกตอนมีงาน), ปุ่ม `เริ่ม` / `พัก` (สลับข้อความเป็น "เล่นต่อ" ตอน paused, "ตอบ/เล่นต่อ" ตอน waiting_user ที่มีคำตอบค้าง), `ยกเลิก` (แดง), ช่อง `คำสั่งเพิ่ม` + `ส่ง` (ตอน waiting_user → placeholder "พิมพ์คำตอบให้โมเดล…"), `BannerLabel`
  - ขวา: `IntentChips` + หัวข้อ "ข้อความล่าสุดของโมเดล" (`QLabel` wordwrap) + `StepLogWidget`
  - แถบล่าง: "F9 = หยุดฉุกเฉิน | คลิกที่แอประหว่างเล่น = เกมหยุดชั่วคราวอัตโนมัติ | [เปิดโฟลเดอร์ runs]"
  - โหมดย่อ (`_set_compact(True)`): ซ่อน top bar selectors, tabs, step log, intent panel, goal row; แสดง `_compact_bar` (สถานะ + เวลา + chips แบบข้อความ + ข้อความโมเดล 1 บรรทัด + ปุ่ม พัก/เล่นต่อ + ยกเลิก + ขยายกลับ); resize เป็น geometry ที่จำไว้ (`compact_geometry`); กลับโหมดปกติคืน geometry; บันทึก `compact_mode` + geometry (base64 ของ `saveGeometry()`) ลง config; ในโหมดย่อ always-on-top บังคับเปิด
  - เริ่มงาน (`_on_start`): ตรวจ goal ไม่ว่าง, เลือกหน้าต่างแล้ว, `_model_ok`; ถ้า profile.online_risk หรือ allow_raw_keys → `QMessageBox.question` เตือน anti-cheat/raw keys (ข้อความไทย: "โปรไฟล์นี้ใช้ปุ่มดิบ/อาจเป็นเกม online — แอปไม่หลบเลี่ยง anti-cheat และความเสี่ยงบัญชีเป็นของคุณเอง ดำเนินการต่อ?") → นับถอยหลัง 3-2-1 ใน banner (QTimer 1 วิ; ปุ่มยกเลิกระหว่างนับได้ → ยกเลิก) → สร้าง `Orchestrator` (capture = `make_capture(hwnd)`; ถ้า `CaptureError` → dialog error; input = `SendInputBackend()` หรือ `DryRunInputBackend()` ตาม `dry_run`; `RealForeground()`; `client = OllamaClient(cfg.ollama_url, cfg.request_timeout_s)`; `hotkey = GlobalHotkey(vk, orch.cancel)` ถ้าเปิด; `store = RunStore(data_dir/"runs", cfg.runs_to_keep)`; `registry`; `listener = bridge.event.emit`) → `orch.start()` → `orch.start_job(goal)`; เก็บ `self._orch`; ปิด hotkey เดิมถ้ามี; เปลี่ยนสถานะปุ่มเป็นกำลังเล่น (ปุ่มเริ่ม disabled, พัก/ยกเลิก enabled); ถ้า capture.kind == "mss" และ always_on_top → banner เตือนว่า GUI อาจติดในภาพที่ AI เห็น
  - `_on_event(name, payload)` (slot ของ bridge, รันบน GUI thread): `state` → อัปเดตป้าย/ปุ่ม/แบนเนอร์/ล็อกช่อง; `frame` → `PreviewLabel.set_frame` + เก็บ `_step_frames[step]`; `model_text` → อัปเดตข้อความล่าสุด; `tool` → `StepLogWidget.add_tool`; `question` → แสดงใน banner + ตั้งโหมดตอบ; `banner` → `BannerLabel.show_banner`; `done` → กล่องสรุป (`QMessageBox.information` หรือ banner + log) + รีเซ็ตปุ่มเป็น idle + ปิด orchestrator (`shutdown` ในเธรดแยกหรือเรียกตรง? เรียก `shutdown()` ใน QTimer.singleShot(0) — worker join เร็ว) ; `instruction_queued` → clear ช่องคำสั่งเพิ่ม
  - QTimer 250 ms: ถ้ามี `_orch` → `snap = orch.snapshot()`; อัปเดตเวลา/ก้าว/สถานะ "กำลังคิด…"/`IntentChips.set_intents(orch.active_intents())` (ข้ามถ้า state idle)
  - ปุ่ม: `พัก` → `pause()` (running) / `resume()` (paused หรือ waiting_user ที่มีคำตอบ) ; `ยกเลิก` → `orch.cancel()` ; `ส่ง` → ถ้า state waiting_user → `orch.answer(text)` (ล้างช่อง; ถ้า `resume` ล้มเหลว banner error จะโชว์ ให้ผู้ใช้กดปุ่มซ้ำ) ไม่งั้น `orch.send_instruction(text)` (ล้างช่อง)
  - `closeEvent`: ถ้ามีงาน → `QMessageBox.question` ยืนยัน → `orch.cancel()` + `orch.shutdown()`; บันทึก config (geometry, compact, always_on_top)
  - การตรวจ capability ของโมเดล: `MainWindow._update_model_caps()` เรียก `OllamaClient` แบบ timeout 1.5 วิ ในปุ่มรีเฟรช/ตอนเปิด (ครอบ try/except)
- `app.py`: `main(argv=None) -> int` — `QApplication`; `app.setStyleSheet(STYLESHEET)`; สร้าง `MainWindow`; `show()`; `exec()`; `__main__.py` เรียก `main()`
- `run.bat`:
  ```bat
  @echo off
  cd /d "%~dp0"
  if not exist ".venv\Scripts\python.exe" (python -m venv .venv && ".venv\Scripts\python.exe" -m pip install -r requirements.txt)
  ".venv\Scripts\python.exe" -m gameplayer %*
  ```

**Tests (`tests/test_gui_smoke.py` — ตั้ง `os.environ["QT_QPA_PLATFORM"]="offscreen"` ก่อน import Qt; fixture `qapp`):**
- [ ] `test_window_constructs_offline_with_builtin_profiles` — `MainWindow(data_dir=tmp_path)`; profile combo มี generic + minecraft; ปุ่มเริ่ม disabled เมื่อเป้าหมายว่าง; ปิดหน้าต่างได้
- [ ] `test_always_on_top_flag_follows_config` — config default True → `window.windowFlags() & Qt.WindowStaysOnTopHint`; toggle ปุ่ม → false + config ถูกบันทึกเป็น false (`load_config`)
- [ ] `test_compact_mode_hides_panels_and_restores` — `_set_compact(True)` → tabs/step log/ intent panel `isVisible()` False (หรือ `isHidden()`), compact bar visible; กลับ → คืนค่า; `compact_mode` ถูกบันทึก
- [ ] `test_step_log_and_intent_chips_update_from_events` — เรียก `_on_event("tool", …)` / `_on_event("frame", …)` / chips ด้วย `ActiveIntentInfo` → widget มีรายการตามจำนวน ไม่ raise
- [ ] `test_local_url_lists_windows_smoke` — `refresh_windows()` ไม่ raise และ combo มีอย่างน้อย 0 รายการ
- [ ] FAIL → implement → PASS → commit

---

### Task 13: README + live verification (capture/input จริง + Ollama จริงแบบ dry-run)

**Files:**
- Create: `README.md` (ไทย), `scripts/smoke_live.py` (สคริปต์ manual smoke: เปิดหน้าต่าง Tk สีพื้น + กล่องข้อความ, จับภาพด้วย WGC และ mss, บันทึก `smoke_out/wgc.jpg`, `smoke_out/mss.jpg`, พิมพ์ข้อความด้วย `SendInputBackend` ลงกล่องแล้วอ่านค่ากลับมาตรวจ, รายงานผลเป็น PASS/FAIL)

**Steps:**
- [ ] `tests/test_live_smoke.py` (skip ถ้าไม่มีจอจริง/ไม่ใช่ interactive desktop): `test_real_type_text_reaches_focused_tk_entry` — สคริปต์ในตัว: Tk window (Entry + StringVar) ในเธรด, focus, `SendInputBackend.type_text("hi")` → ค่าใน StringVar เป็น "hi" ภายใน 2 วิ; `test_wgc_and_mss_capture_real_window` — จับหน้าต่าง Tk ขนาด 320×240 ด้วย `WGCCapture` และ `MssCapture` → ขนาดภาพใกล้เคียง client area และ `process_frame` ทำงานได้
- [ ] รัน `scripts/smoke_live.py` → บันทึกผล PASS/FAIL ต่อหัวข้อ (WGC/mss/SendInput) และเปิดดูภาพ `smoke_out/*.jpg` ว่าภาพตรงหน้าต่าง (ถ้า WGC ใช้ไม่ได้ใน environment นี้ → บันทึกเหตุผลและยืนยันว่า fallback mss ทำงาน)
- [ ] Dry-run กับ Ollama จริง: สคริปต์ `scripts/smoke_dryrun.py` — เปิดหน้าต่าง Tk (ข้อความ "Minecraft-like test window"), ใช้ `DryRunInputBackend`, `max_steps=2`, `qwen3.5:4b`, เป้าหมาย "ทดสอบ: เดินหน้า 1 วินาที" → รอจน state กลับ idle หรือ timeout 90 วิ; รายงาน steps, tool ที่โมเดลเรียก, latency ต่อเทิร์น, สถานะจบ; ตรวจว่า `runs/<ts>/run.jsonl` + frames ถูกเขียน (อาจได้ผลแค่ "โมเดลเรียก move(forward)" หรือ pause ด้วย limit/model_idle — ถือว่าผ่านถ้าไม่มี crash และมี log)
- [ ] เขียน `README.md`: ภาพรวม, วิธีติดตั้ง/รัน (`run.bat` หรือ `python -m gameplayer`), ต้องมี Ollama รันอยู่ + โมเดล vision+tools, ขั้นตอนใช้งาน, profile/pack, ความปลอดภัย (F9, anti-cheat, โฟกัส/คลิกแอป, always-on-top + โหมดย่อ), ขีดจำกัด, การแก้ปัญหา (exclusive fullscreen, หน้าต่าง admin, mss overlay), โฟลเดอร์ข้อมูล, การรันเทสต์
- [ ] รัน `.\.venv\Scripts\python.exe -m pytest -q` ทั้งหมด → PASS; commit

---

## Self-review notes (ผู้เขียนแผน)

- Spec coverage: §5.1→Task 12; §5.2→Task 10/12; §5.3→Task 4/10; §5.4→Task 3/4; §5.5→Task 7/8/10; §5.6→Task 5/6; §5.7→Task 2/6/4; §5.8→Task 4/10/11; §5.9→Task 1/9; §5.10→Task 12; §5.11→Task 4/10 (ตาราง error ครบทุกแถว); §5.12→Tasks 2–12; §5.13→Global Constraints; §5.14→ปล่อยให้ผู้สร้างตัดสินตามที่ระบุ
- ทุก type/ชื่อเมธอดใน task หลัง ๆ ตรงกับ Interfaces ของ task ก่อนหน้า (`Executor.apply/stop_intent/stop_all/abort_all_now/set_mode/status/active_time`, `Conversation.*`, `format_state_text`, `FakeOllamaServer.script/requests/close`)
- `jump` สองครั้งในเทิร์นเดียว: claims ตรวจกับ held tokens ของ intent + claims ของ momentary ตัวปัจจุบันเท่านั้น (ไม่รวมคิว) → ผ่านทั้งคู่



