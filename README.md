<img src="docs/assets/logo.svg" width="96" height="96" alt="AI Game Player logo">

# AI Game Player

A Windows desktop app that lets a **local vision-language model (VLM) via Ollama** watch a game window, call tools, and drive real keyboard/mouse input until it reaches a goal.

- Runs with **local models through Ollama only** — screenshots never leave the machine.
- **Continuous by design**: active intents (move / look / attack / use) keep running while the model is thinking (1–3 s), so the character never stands idle waiting for the next decision.
- Thai dark-theme GUI with an always-on-top option and a **compact mode** for single-monitor setups.
- **Cancel button in the app and an F9 emergency-stop hotkey** (global) that aborts the job immediately and releases every held key.

> ⚠️ **Warning**: this app does not evade anti-cheat in any way. Using it in online games risks blocked input or an account ban — that risk is yours. Before starting with a profile that has `online_risk` or `allow_raw_keys` set, the app asks for confirmation and counts down 3 seconds.
>
> The UI is in Thai; this README is in English.

---

## Contents

1. [Requirements](#requirements)
2. [Install and run](#install-and-run)
3. [Ollama and model setup](#ollama-and-model-setup)
4. [Quick start](#quick-start)
5. [GUI settings tabs](#gui-settings-tabs)
6. [Compact mode and always-on-top](#compact-mode-and-always-on-top)
7. [Tools exposed to the model](#tools-exposed-to-the-model)
8. [Profiles and skill packs](#profiles-and-skill-packs)
9. [Safety and limits](#safety-and-limits)
10. [Troubleshooting](#troubleshooting)
11. [Data folder and logs](#data-folder-and-logs)
12. [Tests and smoke scripts](#tests-and-smoke-scripts)
13. [Project structure](#project-structure)

---

## Requirements

- Windows 10/11 (64-bit), in a normal interactive desktop session (not RDP/headless without a desktop)
- Python 3.11 (`run.bat` creates the venv automatically if `.venv` is missing)
- Ollama running locally (`http://127.0.0.1:11434` by default)
- A VLM that supports **vision + tools**, e.g. `qwen3.5:4b` (default) or `qwen35-worker:latest`

Dependencies (`requirements.txt`): `PySide6`, `httpx`, `Pillow`, `mss`, `windows-capture`, `pytest`.

## Install and run

### Easiest

Double-click `run.bat`, or from a terminal:

```bat
run.bat
```

`run.bat` creates `.venv` and runs `pip install -r requirements.txt` if needed, then launches the app.

### Manual

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m gameplayer
```

Optional: install the package to get the `aigp` command:

```powershell
.\.venv\Scripts\python.exe -m pip install -e .
aigp
```

> Run from the project root (the folder containing `gameplayer/`).
> If the game runs as Administrator, run this app as Administrator too, otherwise Windows blocks `SendInput` from reaching the game.

## Ollama and model setup

```powershell
# with Ollama installed and running
ollama pull qwen3.5:4b
ollama list
```

- In the app, press the ↻ button next to the model field to query `GET /api/tags` and `POST /api/show` (capabilities).
- Models missing `vision` or `tools` get a `(no vision/tools)` suffix and **the Start button stays disabled**.
- `Ollama ✓` (green) means reachable; `Ollama ✗` (red) means it is not — hover for the reason.
- The model needs enough context: defaults are `num_ctx=8192`, `image_width=1024`, `jpeg_quality=80`, `grid_overlay=true` (draws a 0–1000 coordinate grid on the screenshot so the model can reason about positions).

## Quick start

1. **Open the game** in **Windowed** or **Borderless** mode (exclusive fullscreen cannot be captured) and leave it visible.
2. Launch AI Game Player.
3. In the top bar:
   - **Profile**: pick `Minecraft` or `Generic` (the app suggests a profile from the selected window's process/title).
   - **Game window**: pick the target window from the dropdown (↻ refreshes) **or click its preview card in the open-window filmstrip above the preview**. Start is disabled until one is selected.
   - **Model**: pick a model with vision + tools (↻ refreshes; you can also type a name and press ↻).
   - **📌 Always on top**: toggle pinning (on by default). The app stays pinned during a job; its click guard lowers it only for the instant of each injected mouse event so clicks still land on the game.
   - **Compact mode**: shrink the window for single-monitor play.
4. Type a **goal** in the middle field, e.g. `Find 3 trees and build a shelter` or `Walk forward for 3 seconds, then stop`.
5. Press **Start** → a 3-2-1 countdown banner appears ("hands off the mouse/keyboard"); press **Cancel** during the countdown to abort.
   - Profiles with `online_risk` or `allow_raw_keys` show a risk confirmation first.
6. While it plays, watch:
   - **Preview**: exactly what the model sees (processed frame + coordinate grid).
   - **Status pill**: `● RUNNING ⟳ thinking…`, `● PAUSED — reason`, `● WAITING_USER`, `● IDLE`, plus the job clock (advances only while RUNNING) and `step n/max`.
   - **Active intents (chips)**: what is held on each channel, with age and remaining safety cap.
   - **Step log**: `#3 00:42 look(dx=-180) ✓` — **click a row** to open a dialog with that step's frame, model text, args and result.
   - **Latest model text**.
7. Control while playing:
   - **Extra instruction** field + **Send**: queues an instruction for the next turn.
   - On `WAITING_USER` (model called `ask_user`) the field becomes "type your answer…" and the button becomes **Answer**.
   - **Pause / Resume** (one toggle): pause at the next tick, releasing all keys while intents stay alive and the clock freezes; resume refocuses the game and continues.
   - **Cancel** (red) or **F9**: aborts immediately, releases all keys, returns to `IDLE` (the run log is kept).
   - **Clicking the app while playing** takes focus from the game → auto-pause (`PAUSED — focus lost`) and all keys are released; press **Resume** to give focus back.
8. Bottom buttons open the `runs` folder or the latest run.
9. Closing the window during a job asks for confirmation before cancelling and exiting.

## GUI settings tabs

Every edit is saved immediately to `config.json` / `profiles/<id>.json` (no Save button, except the Advanced tab).

| Tab | Contents |
|---|---|
| **Game & window** | Profile name, `process_match` (**searchable picker of running processes** + ↻ refresh + "use process from selected window"), `title_contains`, packs (checkboxes), bindings as an **on-screen clickable keyboard** with 9 standard actions plus free-typed custom actions (and a collapsible text-edit fallback), `cursor_mode` (`captured`/`free`), `online_risk`, `allow_raw_keys`, `system_prompt_extra`, Save / Duplicate / Delete, **Export / Import** |
| **Model** | `ollama_url`, model, `think` (off recommended), `temperature`, `num_ctx`, `image_width`, `jpeg_quality`, `grid_overlay`, `history_steps`, `image_history`, `preview_fps` |
| **Safety** | `max_steps`, `max_job_minutes`, `intent_max_seconds`, `look_max_ms`, `wait_max_seconds`, `cycle_min_delay_ms`, `max_actions_per_turn`, `allowed_keys` (comma separated), `stop_hotkey` (f9/f8/f7/f10–f12), `stop_hotkey_enabled`, `dry_run`, `always_on_top`, `runs_to_keep`, `request_timeout_s` |
| **Advanced** | JSON of the current profile — edit it and press **Apply JSON** to save (invalid JSON shows an error banner) |

**Bindings (GUI keyboard)**: the "ปุ่มควบคุม (bindings)" section draws a clickable keyboard (`a`, `space`, `mouse_left`, arrows, ...) with the bound action shown on each key. Click a key (e.g. **A**) → a dialog asks what that key should do. Pick a standard action (`forward`, `back`, `left`, `right`, `jump`, `sprint`, `attack`, `use`, `interact`, or **unbind**) **or type any custom action name** (for example `ใช้ skill ๆลๆ` for a game whose keys do something game-specific) → press **บันทึก**. When custom text is typed it overrides the list; clicking a list item clears the typed text. A key drives one action and an action holds one key, so the key's and the action's previous mappings are cleared automatically, and the profile is saved immediately. Choosing "unbind" (or clearing a text field) stores an explicit empty string, which means the action has no key (it does not fall back to the default). Custom action names are kept in the profile's `bindings` (action → key) and shown to the model as **Custom actions**: the model can trigger a custom action bound to a keyboard key with `press_key(key=...)` (the key must still be allowed in `allowed_keys`); mouse buttons are triggered via `click_at`. Key names are those in `profiles.py` (`DEFAULT_BINDINGS`, `input_backend.SCANCODES`); the text-edit fallback is behind "แก้ไขด้วยข้อความ".

**allowed_keys**: keys that `press_key` / `type_text` may use (default a–z, 0–9, space, shift, ctrl, tab, enter, backspace, esc, up/down/left/right). Never add dangerous keys such as `win`, `alt` or `printscreen`.

## Compact mode and always-on-top

- **Compact mode** (button or `compact_mode` in config) hides the settings tabs, step log and goal row, leaving a small preview + status + time + intent chips + latest action + 1–2 lines of model text + [Pause/Resume] [Cancel] [Expand]. Default size is about 420×340.
- Compact mode **forces always-on-top** and remembers a separate geometry (`window_geometry` / `compact_geometry`, base64 of `saveGeometry()`).
- **The app stays always-on-top while a job runs**, so you can watch the live status on top of the game. To keep the pinned window from covering the game or swallowing the AI's mouse clicks, a **click guard** briefly lowers the app to the bottom of the z-order only for the instant a mouse button down/up, wheel or scroll is injected (using `SetWindowPos` without activation, so the game keeps focus), then immediately restores it to the topmost band. The z-order requests use `SWP_ASYNCWINDOWPOS`, and the GUI tick reads executor state without taking the executor lock, so the worker thread can never deadlock the Qt event loop (the "Not Responding" freeze). Between clicks the app is visible above the game; the game pauses only when you actually click the app yourself (`focus_lost`). Job cleanup force-restores topmost.
- **Just watching does not stop the game** - the game pauses only when the app actually takes focus (you click it).
- With **WGC** capture (the default), the pinned app window is **not** included in what the model sees. If capture falls back to **mss** (a copy of the visible desktop), the app is briefly lowered around each grab so the app window does not leak into the screenshot either; other windows covering the game still can, and the app warns you at start.
- **Window gallery thumbnails** (the large filmstrip cards above the preview) are captured from the target window itself - `PrintWindow` first, then a brief WGC session, mss only as a last resort - so an always-on-top app window never shows up in them. Capture runs on a background thread (cards appear immediately with a placeholder and fill in as previews arrive), so minimised or protected windows that cannot render a preview never freeze the UI.

## Tools exposed to the model

All tools are generic and work with any game through profile bindings:

- **4 continuous intent channels** (each has an age and a safety cap of `intent_max_seconds` = 15 s; a new call replaces the old intent):
  - `move` (forward/back/left/right + optional sprint/seconds)
  - `look` (relative mouse camera sweep + duration ≤ `look_max_ms`)
  - `attack` (hold attack/mine button)
  - `use` (hold use/place button)
- **7 momentary actions**: `jump`, `interact`, `select_slot`, `press_key`, `type_text`, `scroll`, `click_at` (0–1000 coordinates of the processed image)
- **4 control tools**: `finish` (stop all intents + summary), `ask_user` (stop intents + ask the human), `stop_all`, `wait` (≤ `wait_max_seconds`; existing intents keep running while waiting)
- **1 executor tool**: `stop` (stop the intent on one channel)

That is **16 tools** for generic profiles; the `minecraft` profile adds `mc_sprint_forward` and `mc_mine` → **18 tools**.

## Profiles and skill packs

- **Two built-in profiles**: `generic` and `minecraft` (process `javaw.exe`, title contains `Minecraft`, packs `generic` + `minecraft`, plus a system-prompt note about default Minecraft controls).
- Create/edit profiles in the "Game & window" tab (auto-saved), duplicate them, delete them (built-ins cannot be deleted), or edit the JSON in the "Advanced" tab.
- **Export / Import**: **ส่งออก (Export)** writes the current profile to a JSON file `{format: "aigp-profile", version: 1, profile: {...}}`. **นำเข้า (Import)** reads that format (or a bare profile JSON object) and always saves it under a fresh safe id (`my-game`, `my-game-2`, ...) — it never overwrites an existing profile or a built-in. Imports are validated and sanitized, so a crafted `id` cannot escape the profiles folder. Profile ids are restricted to `[A-Za-z0-9][A-Za-z0-9_-]*`.
- `process_match` / `title_contains` are used to auto-select a profile when you pick a window (`ProfileStore.suggest_for_process`). The process field is a **searchable list of running processes** (type any part of the name; a ↻ button refreshes it; "use process from selected window" fills it in one click).
- `system_prompt_extra`: per-game guidance (English) appended to the system prompt.
- **User packs**: drop a `.py` file into `<data_dir>/packs/` that defines `register(registry)` (files starting with `_` are skipped; a broken pack prints a warning and does not crash the app). Packs are loaded at startup via `build_registry(packs_dir)`.

## Safety and limits

### Cancel / emergency stop
- **Cancel button** in the app, and **F9** (a global hotkey implemented with a `WH_KEYBOARD_LL` hook on its own thread; active only while a job is RUNNING/PAUSED/WAITING_USER; while active it **swallows** the key so the game does not receive it too).
- Change the key in the "Safety" tab (`f8`, `f7`, `f10`, `f11`, `f12` or type another name) or disable it (`stop_hotkey_enabled` — note there is then no emergency stop outside the app).
- If the hotkey cannot be installed (unknown key/already in use), a warning banner appears and play continues without it.
- Cancel: `stop_all()` → the executor releases every key within one tick → the supervisor aborts the in-flight HTTP stream, discards the answer and returns to `IDLE`; queued instructions are cleared; the run log is kept.
- Exit paths (`finally` in every layer, `release_all` in the executor) guarantee keys are not left held.

### Key defaults

| Setting | Default | Meaning |
|---|---|---|
| `ollama_url` | `http://127.0.0.1:11434` | Ollama address (local) |
| `model` | `qwen3.5:4b` | VLM (vision + tools) |
| `think` | `False` | Disable thinking for speed |
| `temperature` | `0.2` | Answer stability |
| `num_ctx` | `8192` | Model context |
| `image_width` | `1024` | Sent image width (downscale only, never upscale) |
| `jpeg_quality` | `80` | JPEG quality |
| `grid_overlay` | `True` | 0–1000 coordinate grid on the image |
| `history_steps` / `image_history` | `8` / `1` | Past turns of text / images kept |
| `max_steps` | `300` | Maximum model turns |
| `max_job_minutes` | `30.0` | Maximum job time (clock runs only while RUNNING) |
| `intent_max_seconds` | `15.0` | Safety cap per intent |
| `look_max_ms` | `5000` | Maximum camera sweep duration |
| `wait_max_seconds` | `30.0` | Maximum `wait` duration |
| `cycle_min_delay_ms` | `300` | Minimum delay between model turns |
| `max_actions_per_turn` | `4` | Maximum tool calls per turn |
| `request_timeout_s` | `60.0` | Per-turn HTTP timeout |
| `stop_hotkey` / `stop_hotkey_enabled` | `f9` / `True` | Emergency stop |
| `preview_fps` | `5` | Preview refresh rate |
| `dry_run` | `False` | Use `DryRunInputBackend` (record the timeline, send nothing) |
| `runs_to_keep` | `20` | Run folders kept (older ones are pruned) |
| `always_on_top` / `compact_mode` | `True` / `False` | Pin window / start compact |

### Loop guard and repeated actions
- The orchestrator fingerprints each action (`tool + normalized args`) and each screenshot (a tolerant 16x16 grayscale signature).
- If the screenshot has **not changed**, the same identical action is allowed **twice in a row**; from the **third** consecutive attempt it is **not executed**: the tool returns `ok: false` with `error: "duplicate_action: ..."` (plus `repeat_count` and `screenshot_unchanged_steps`) so the model can try different coordinates or another tool.
- After **5 consecutive identical repeats** while the frame stays unchanged, the job auto-pauses with reason `model_loop` (`PAUSED — model loop`) and a warning banner; press **Resume** to clear the streak and continue, or **Cancel**.
- Once the screenshot has been unchanged for 2 or more steps, the state text sent to the model includes a `WARNING` that its recent actions had no visible effect. Changing the action/args or any real change in the frame resets the streak. `wait`, `finish`, `ask_user`, `stop`, `stop_all` are never treated as repeats.

### Failure behavior
- **Ollama unreachable / no model / no vision+tools** → Start is disabled and the Ollama label explains why.
- **3 consecutive text-only turns or tool errors** → pause (`PAUSED — model idle` / `model error`) with an explanatory banner.
- **Capture fails** (minimized, occluded, exclusive fullscreen): 3 attempts over ~300 ms → `PAUSED — capture failed`.
- **Game window closed mid-job** → `stop_all` + job cancelled + banner.
- **Focus lost** → immediate `release_all` + `PAUSED — focus lost`.
- **HTTP timeout** → counted as an error and retried; 3 in a row pauses the job.
- **Intent hits its cap** → intent closed and an `expired` event is shown to the model next turn.
- **Model loops on one action with an unchanged screenshot** → rejected with `duplicate_action` feedback, then `PAUSED — model loop` (see Loop guard above).

### Known limitations
- **Anti-cheat / online games**: input may be blocked or the account banned; the app does not evade anything.
- **Speed**: a 4B VLM takes ~1–3 s per turn (longer when the model first loads); continuous intents keep the character moving, but reaction-heavy games are slower than a human.
- **Coordinates**: a 4B model may misjudge click positions → keep `grid_overlay` on.
- **v1 does not detect human mouse/keyboard activity** during the countdown/play — keep your hands off the devices (there is only a warning).
- **No separate overlay** — compact mode + always-on-top replaces it.
- **No in-app history browser** — use the "open runs folder" buttons.

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Ollama ✗` or Start disabled because of the model | Check that Ollama is running and `http://127.0.0.1:11434/api/tags` responds; verify the model name; press ↻ |
| `(no vision/tools)` suffix | The model lacks image or tool-calling support — use e.g. `qwen3.5:4b` |
| `Cannot capture the game window` | Exclusive fullscreen → use Windowed/Borderless; minimized → restore; game runs elevated → run the app as Administrator; if WGC is unavailable the app falls back to mss (window must be visible) |
| The model's view contains the app window | With WGC this does not happen. On the mss fallback the app is lowered around each grab, so the app itself is excluded too; other windows on top of the game can still appear - move them away or use WGC (Windows 10 2004+/11) |
| Keys/mouse do not reach the game | Run as Administrator (the game is more privileged); make sure the game has focus; avoid exclusive fullscreen; if an always-on-top app overlaps the game its click guard lowers it for each click - keep the game window visible around it |
| Model keeps sending the same click, then pauses with `model loop` | The loop guard rejected identical repeats while the screenshot did not change; press Resume (the streak resets) after moving the game state, or refine the goal / add an instruction; turning `grid_overlay` on helps the model pick different coordinates |
| F9 does nothing | A warning banner at start means the hook could not be installed or the key is unknown — use the in-app Cancel or pick another key |
| The game pauses when you click the app | By design: focus loss = auto-pause + key release; press Resume |
| Thai text shows as `?` in the console | Console codepage only — `run.jsonl` / `summary.json` are valid UTF-8 (open with an editor or `Get-Content -Encoding utf8`) |
| Slow model / slow game | Turn off `think`; lower `image_width`/`num_ctx`; reduce `history_steps`; the first turn is slow while the model loads |
| Want to try without real input | Enable `dry_run` in the Safety tab — `DryRunInputBackend` records a timeline instead of calling `SendInput` |

## Data folder and logs

User data lives in `%LOCALAPPDATA%\AIGamePlayer\` (the root can be changed with `LOCALAPPDATA`; tests use `tmp_path`).

```
%LOCALAPPDATA%\AIGamePlayer\
├── config.json              # the whole AppConfig (auto-saved)
├── profiles\
│   ├── generic.json
│   ├── minecraft.json
│   └── <custom>.json
├── packs\                   # user packs (.py with register(registry))
└── runs\
    └── YYYYMMDD-HHMMSS\      # one folder per job (collisions get -2, -3)
        ├── run.jsonl        # every event (start, frame, model, tool, state, ...)
        ├── frames\
        │   └── step_0001.jpg  # the image sent to the model at each step
        └── summary.json     # final status, summary, steps, elapsed, goal, profile, model
```

- The newest `runs_to_keep` runs (default 20) are kept; older ones are pruned when a new run starts (only folders whose names start with a digit).
- The app has **Open runs folder** and **Open latest run** buttons.

## Tests and smoke scripts

### Unit / integration tests (no game or real Ollama needed — fake server/backend)

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

- GUI tests use `QT_QPA_PLATFORM=offscreen` (set in `tests/test_gui_smoke.py` before importing PySide6).
- `tests/test_live_smoke.py` runs on a real desktop: `SendInputBackend.type_text("hi")` into a Tk entry, and Tk-window capture with WGC and mss (auto-skipped when there is no interactive desktop).
- `tests/test_hotkey.py` starts/stops a real keyboard hook on this machine.

### Manual live smoke (real desktop)

```powershell
# opens a plain Tk window, captures it with mss + WGC (saves smoke_out/mss.jpg, smoke_out/wgc.jpg),
# tests make_capture and SendInput.type_text into an Entry -> prints PASS/FAIL
.\.venv\Scripts\python.exe scripts\smoke_live.py
```

### Dry run against real Ollama

```powershell
# Tk "Minecraft-like test window", DryRunInputBackend, max_steps=2, model qwen3.5:4b
.\.venv\Scripts\python.exe scripts\smoke_dryrun.py qwen3.5:4b
```

It reports steps, the tools the model called, per-turn latency, final status, the dry-run timeline size, and verifies that `runs/<ts>/run.jsonl` + `frames/` were written.

## Project structure

```
gameplayer/
  app.py               # QApplication + MainWindow entry point
  __main__.py          # python -m gameplayer
  config.py            # AppConfig, load/save, data_dir
  profiles.py          # Profile, ProfileStore (import/export), BUILTIN_PROFILES, DEFAULT_BINDINGS
  winapi.py            # Win32 ctypes: windows, processes, foreground, DPI, hotkey VK
  input_backend.py     # SendInputBackend, DryRunInputBackend
  input_guard.py       # TopmostClickGuard, GuardedInputBackend, GuardedCapture
  capture.py           # WGCCapture, MssCapture, make_capture, grab_window_thumbnail (PrintWindow -> WGC -> mss)
  imaging.py           # process_frame (resize + grid overlay + JPEG)
  ollama.py            # OllamaClient (streamed /api/chat, /api/tags, /api/show, cancel)
  prompts.py           # system prompt, tool schemas, state text, Conversation
  executor.py          # ~60 Hz tick, per-channel intents, momentary actions, release_all
  orchestrator.py      # worker thread: state machine, turn loop, control tools, limits, events
  hotkey.py            # GlobalHotkey (WH_KEYBOARD_LL)
  store.py             # RunStore / RunWriter (runs/<ts>/run.jsonl, frames, summary.json)
  models.py            # WindowInfo, ActiveIntentInfo, RunState, Frame, Rect
  skills/
    registry.py        # SkillRegistry, ToolSpec, validation, schema generation
    builtin.py         # 11 generic tools
    packs/
      __init__.py      # build_registry(packs_dir)
      minecraft.py     # mc_sprint_forward, mc_mine
  gui/
    theme.py           # dark stylesheet
    constants.py       # UI labels, colours and Thai strings
    widgets.py         # EventBridge, ThumbnailBridge, PreviewLabel, WindowGallery, IntentChips, StepLogWidget, StepDetailDialog, BannerLabel
    panels.py          # top bar, preview column, intents/log, compact bar, bottom bar
    settings_tabs.py   # the four configuration tabs
    keyboard.py        # clickable on-screen keyboard + binding dialog
    profiles_ui.py     # profile form, target-window selection, process picker, export/import
    models_ui.py       # Ollama model discovery/selection
    job_ui.py          # start flow, run controls, cleanup
    events_ui.py       # orchestrator events, tick refresh, compact mode, close
    main_window.py     # MainWindow: construction, signal wiring, config sync
tests/                 # pytest (unit + integration + GUI smoke + live smoke)
scripts/
  smoke_live.py        # manual live smoke (capture + SendInput)
  smoke_dryrun.py      # dry run against real Ollama
docs/
  assets/logo.svg      # project logo
  superpowers/         # design spec + implementation plan
run.bat                # create the venv if needed, then launch the app
pyproject.toml         # package metadata, dependencies, aigp entry point, pytest config
requirements.txt       # pinned direct dependencies
```
