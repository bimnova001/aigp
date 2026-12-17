# AI Game Player

แอปเดสก์ท็อป Windows ที่ให้ **VLM ในเครื่องผ่าน Ollama** ดูภาพหน้าต่างเกม → สั่ง tool → แอปส่งคีย์บอร์ด/เมาส์จริงให้เกมเล่นตามเป้าหมายอย่างต่อเนื่อง จนกว่าโมเดลจะเรียก `finish` หรือผู้ใช้หยุด

- ทำงานกับ **local model ผ่าน Ollama เท่านั้น** (ไม่ส่งภาพออกอินเทอร์เน็ต)
- แบบ **ต่อเนื่อง**: intent ที่ค้างอยู่ (เช่น เดินหน้า / มอง / โจมตี) ทำงานต่อไประหว่างที่โมเดลกำลังคิด (1–3 วินาที) ไม่ต้องยืนรอ
- GUI ภาษาไทย ธีมมืด, always-on-top, มี **โหมดย่อ** สำหรับจอเดียว
- **ปุ่มยกเลิกในแอป + ปุ่มหยุดฉุกเฉิน F9** (global hotkey) ตัดงานทันทีและปล่อยปุ่มทั้งหมด

> ⚠️ **คำเตือน**: แอปนี้ไม่หลบเลี่ยง anti-cheat ใด ๆ การใช้ในเกม online เสี่ยงถูกบล็อก input หรือถูกแบนบัญชี — เป็นความเสี่ยงของผู้ใช้เอง ก่อนเริ่มกับ profile ที่ตั้ง `online_risk` หรือ `allow_raw_keys` แอปจะถามยืนยันและนับถอยหลัง 3 วินาที

---

## สารบัญ

1. [ความต้องการของระบบ](#ความต้องการของระบบ)
2. [การติดตั้งและรัน](#การติดตั้งและรัน)
3. [เตรียม Ollama และโมเดล](#เตรียม-ollama-และโมเดล)
4. [ขั้นตอนการใช้งาน](#ขั้นตอนการใช้งาน)
5. [แท็บตั้งค่าใน GUI](#แท็บตั้งค่าใน-gui)
6. [โหมดย่อและ always-on-top (จอเดียว)](#โหมดย่อและ-always-on-top-จอเดียว)
7. [Tool ที่โมเดลเห็น](#tool-ที่โมเดลเห็น)
8. [Profile และ Pack](#profile-และ-pack)
9. [ความปลอดภัยและขีดจำกัด](#ความปลอดภัยและขีดจำกัด)
10. [การแก้ปัญหา](#การแก้ปัญหา)
11. [โฟลเดอร์ข้อมูลและไฟล์ log](#โฟลเดอร์ข้อมูลและไฟล์-log)
12. [การรันเทสต์และ smoke script](#การรันเทสต์และ-smoke-script)
13. [โครงสร้างโปรเจกต์](#โครงสร้างโปรเจกต์)

---

## ความต้องการของระบบ

- Windows 10/11 (64-bit) แบบ desktop session ปกติ (ไม่ใช่ RDP/headless ที่ไม่มี interactive desktop)
- Python 3.11 (สร้าง venv อัตโนมัติโดย `run.bat` ถ้ายังไม่มี `.venv`)
- Ollama รันอยู่ที่เครื่อง (`http://127.0.0.1:11434` โดยค่าเริ่มต้น)
- โมเดล VLM ที่รองรับ **vision + tools** เช่น `qwen3.5:4b` (ค่าเริ่มต้น), `qwen35-worker:latest`

Dependencies (ดู `requirements.txt`): `PySide6`, `httpx`, `Pillow`, `mss`, `windows-capture`, `pytest`

## การติดตั้งและรัน

### วิธีที่ง่ายที่สุด

ดับเบิลคลิก `run.bat` หรือรันจาก command line:

```bat
run.bat
```

`run.bat` จะสร้าง `.venv` และ `pip install -r requirements.txt` ให้อัตโนมัติถ้ายังไม่มี แล้วเปิดแอป

### วิธีทำเอง (manual)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m gameplayer
```

> ต้องรันจากโฟลเดอร์รากของโปรเจกต์ (ที่มี `gameplayer/`)
> ถ้าเกมรันด้วยสิทธิ์ Administrator ให้รันแอปนี้เป็น Administrator ด้วย ไม่อย่างนั้น SendInput จะถูก Windows บล็อกไม่ให้ส่ง input เข้าเกม

## เตรียม Ollama และโมเดล

```powershell
# ติดตั้ง/เปิด Ollama แล้วดึงโมเดล (ตัวอย่าง)
ollama pull qwen3.5:4b
# ตรวจว่ามีโมเดลอะไรบ้าง
ollama list
```

- ในแอป กดปุ่ม ↻ ข้างช่อง "โมเดล" เพื่อตรวจ `GET /api/tags` และ `POST /api/show` (capabilities)
- โมเดลที่ขาด `vision` หรือ `tools` จะขึ้น suffix `(ไม่มี vision/tools)` และ **ปุ่มเริ่มจะถูกปิด**
- ปุ่ม `Ollama ✓` (เขียว) = เชื่อมต่อได้; `Ollama ✗` (แดง) = ต่อไม่ได้ (hover ดูสาเหตุ)
- โมเดลที่ใช้ต้องมี context เพียงพอ — ค่าเริ่มต้น `num_ctx=8192`, `image_width=1024`, `jpeg_quality=80`, `grid_overlay=true` (วาดตารางพิกัด 0–1000 บนภาพให้โมเดลอ้างอิง)

## ขั้นตอนการใช้งาน

1. **เปิดเกม** ให้เป็นโหมด **Windowed** หรือ **Borderless** (ห้าม Exclusive Fullscreen — จับภาพไม่ได้) แล้วสลับหน้าต่างเกมให้เห็นบนจอ
2. เปิดแอป AI Game Player
3. แถวบนสุด:
   - **Profile**: เลือก `Minecraft` (ถ้าเล่น Minecraft) หรือ `ทั่วไป (Generic)` — ระบบจะ suggest profile ตาม process/title ของหน้าต่างที่เลือก
   - **หน้าต่างเกม**: เลือกหน้าต่างเป้าหมาย (กด ↻ เพื่อรีเฟรช) — ถ้าไม่เลือก ปุ่มเริ่มจะถูกปิด
   - **โมเดล**: เลือกโมเดลที่รองรับ vision+tools (กด ↻ รีเฟรช; พิมพ์ชื่อเองในช่องเล็กแล้วกด ↻ ก็ได้)
   - **📌 อยู่บนสุด**: toggle always-on-top (ค่าเริ่มต้นเปิด)
   - **โหมดย่อ**: ย่อหน้าต่างเป็นแถบเล็กสำหรับจอเดียว
4. พิมพ์ **เป้าหมาย** ในช่องกลาง เช่น `หาต้นไม้ 3 ต้นมาสร้างที่พัก` หรือ `เดินหน้าไปเรื่อย ๆ จนครบ 3 วิ แล้วหยุด`
5. กด **เริ่ม** → มีแบนเนอร์นับถอยหลัง **3-2-1** ("เอามือออกจากเมาส์/คีย์บอร์ด") — กด **ยกเลิก** ระหว่างนับเพื่อหยุดได้
   - ถ้า profile ตั้ง `online_risk` หรือ `allow_raw_keys` จะมีการถามยืนยันความเสี่ยงก่อน
6. ระหว่างเล่นดูได้จาก:
   - **พรีวิวภาพ** ที่ AI เห็น (ภาพ processed + ตารางพิกัด)
   - **แถบสถานะ**: `● RUNNING ⟳ กำลังคิด…` / `● PAUSED — เหตุผล` / `● WAITING_USER` / `● IDLE`, เวลางาน (นาฬิกาเดินเฉพาะตอน RUNNING), จำนวนก้าว `ก้าว n/max`
   - **กำลังทำอยู่ (chips)**: intent ที่ค้างในแต่ละ channel เช่น `▶ move(forward) 3.2 วิ / เพดาน 15` + อายุ + เพดานที่เหลือ
   - **บันทึกแต่ละก้าว**: `#3 00:42 look(dx=-180) ✓` — **คลิกที่แถว** เพื่อเปิด dialog ดูภาพ/ข้อความโมเดล/args/result ของก้าวนั้น
   - **ข้อความล่าสุดของโมเดล**
7. การสั่งการระหว่างเล่น:
   - **ช่องคำสั่งเพิ่ม** + ปุ่ม **ส่ง**: พิมพ์คำสั่งเสริมให้โมเดลก่อนรอบถัดไป
   - เมื่อสถานะ `WAITING_USER` (โมเดลเรียก `ask_user`): ช่องจะเปลี่ยน placeholder เป็น "พิมพ์คำตอบให้โมเดล…" และปุ่มเป็น **ตอบ** — พิมพ์คำตอบแล้วกดส่ง เกมจะเล่นต่อ
   - **พัก / เล่นต่อ** (ปุ่มเดียวสลับ): พักที่ขอบ tick ถัดไป → ปล่อยปุ่มทั้งหมด, intent คงอยู่แต่เวลาหยุดเดิน; **เล่นต่อ** จะคืนโฟกัสให้เกมและเล่นต่อจาก intent เดิม
   - **ยกเลิก** (ปุ่มแดง) หรือ **F9**: ตัดงานทันที ปล่อยปุ่มทั้งหมด กลับ `IDLE` (log ยังเก็บไว้)
   - **คลิกที่แอประหว่างเล่น** → เกมเสียโฟกัส → เกมหยุดชั่วคราวอัตโนมัติ (`PAUSED — เกมเสียโฟกัส`) + ปล่อยปุ่มทันที → กด **เล่นต่อ** เพื่อคืนโฟกัสเกม
8. ปุ่มด้านล่าง: **เปิดโฟลเดอร์ runs** / **เปิดโฟลเดอร์รันล่าสุด** สำหรับดู log และภาพย้อนหลัง
9. ปิดหน้าต่างตอนมีงานอยู่ → จะถามยืนยันก่อนยกเลิกและปิด

## แท็บตั้งค่าใน GUI

ทุกการแก้ไขถูกบันทึกลง `config.json` / `profiles/<id>.json` **ทันที** (ไม่ต้องกด Save ยกเว้นแท็บขั้นสูง)

| แท็บ | เนื้อหา |
|---|---|
| **เกม & หน้าต่าง** | ชื่อ profile, `process_match`, `title_contains`, packs (checkbox), bindings 9 ปุ่ม (`forward`, `back`, `left`, `right`, `jump`, `sprint`, `attack`, `use`, `interact`), `cursor_mode` (`captured`/`free`), `online_risk`, `allow_raw_keys`, `system_prompt_extra`, ปุ่ม บันทึกโปรไฟล์ / ทำสำเนา / ลบ |
| **โมเดล** | `ollama_url`, โมเดล, `think` (แนะนำปิด), `temperature`, `num_ctx`, `image_width`, `jpeg_quality`, `grid_overlay`, `history_steps`, `image_history`, `preview_fps` |
| **ความปลอดภัย** | `max_steps`, `max_job_minutes`, `intent_max_seconds`, `look_max_ms`, `wait_max_seconds`, `cycle_min_delay_ms`, `max_actions_per_turn`, `allowed_keys` (คั่นด้วย comma), `stop_hotkey` (f9/f8/f7/f10–f12), `stop_hotkey_enabled`, `dry_run`, `always_on_top`, `runs_to_keep`, `request_timeout_s` |
| **ขั้นสูง** | JSON ของ profile ปัจจุบัน — แก้แล้วกด **ใช้ค่า JSON นี้** เพื่อบันทึก (ตรวจ JSON ผิดจะขึ้นแบนเนอร์ error) |

**Bindings**: ค่าคือชื่อปุ่ม เช่น `w`, `space`, `shift`, `mouse_left`, `mouse_right` ฯลฯ — ตัวค้ำค่าเริ่มต้นอยู่ใน `profiles.py` (`DEFAULT_BINDINGS`)

**allowed_keys**: ปุ่มที่ `press_key` / `type_text` อนุญาต (ค่าเริ่มต้น a–z, 0–9, space, shift, ctrl, tab, enter, backspace, esc, up/down/left/right) — **ห้ามใส่ปุ่มอันตราย** เช่น `win`, `alt`, `printscreen`, `hotkey` ไม่มีในรายการ

## โหมดย่อและ always-on-top (จอเดียว)

- **โหมดย่อ** (ปุ่ม "โหมดย่อ" หรือเปิดจาก `compact_mode` ใน config): ซ่อนแท็บตั้งค่า/คอลัมน์บันทึกแต่ละก้าว/ช่องเป้าหมาย เหลือ พรีวิวเล็ก + ป้ายสถานะ + เวลา + chips ของ intent + action ล่าสุด + ข้อความโมเดล 1–2 บรรทัด + ปุ่ม [พัก/เล่นต่อ] [ยกเลิก] [ขยายกลับ] ขนาดเริ่มต้น ~420×340
- โหมดย่อ **บังคับ always-on-top** เสมอ และจำ geometry แยกจากโหมดปกติ (`window_geometry` / `compact_geometry` เป็น base64 ของ `saveGeometry()`)
- **การดูเฉย ๆ ไม่ทำให้เกมหยุด** — เกมหยุดเมื่อแอปได้โฟกัส (คลิกที่แอป) เท่านั้น
- ถ้าใช้ capture แบบ **WGC** (ค่าเริ่มต้น) หน้าต่างแอปที่ปักหมุดทับเกมจะ **ไม่ติดไปในภาพที่ AI เห็น**; ถ้า fallback เป็น **mss** (คัดลอกหน้าจอตามพิกัด) หน้าต่างแอปจะติดไปในภาพ — แอปจะขึ้นแบนเนอร์เตือนตอนเริ่ม

## Tool ที่โมเดลเห็น

ทุก tool เป็น generic ใช้ได้ทุกเกมผ่าน bindings ของ profile:

- **Intent ต่อเนื่อง 4 channel** (มีอายุ + เพดาน `intent_max_seconds` = 15 วิ, สั่งใหม่ทับของเดิมได้):
  - `move` (ทิศทาง forward/back/left/right + ระยะเวลา)
  - `look` (กวาดกล้อง relative mouse pixels + ระยะเวลา ≤ `look_max_ms`)
  - `attack` (hold ปุ่มโจมตี/ขุด)
  - `use` (hold ปุ่มใช้/วาง)
- **Momentary 7 ตัว**: `jump`, `interact`, `select_slot`, `press_key`, `type_text`, `scroll`, `click_at` (พิกัด 0–1000 ของภาพที่ย่อแล้ว)
- **Control 4 ตัว**: `finish` (หยุด intent ทั้งหมด + สรุป), `ask_user` (หยุด intent + ถามผู้ใช้), `stop_all`, `wait` (≤ `wait_max_seconds`; intent เดิมทำงานต่อระหว่างรอ)
- **Executor 1 ตัว**: `stop` (หยุด intent ตาม channel)

รวม **16 tools** สำหรับ generic; profile `minecraft` เพิ่ม `mc_sprint_forward`, `mc_mine` → **18 tools**

## Profile และ Pack

- **Profile ในตัว 2 ตัว**: `generic` (ทั่วไป) และ `minecraft` (process `javaw.exe`, title มี `Minecraft`, packs `generic` + `minecraft`, แนบ prompt เสริมเรื่องปุ่มมาตรฐาน Minecraft)
- สร้าง/แก้ profile เองได้ในแท็บ "เกม & หน้าต่าง" (บันทึกอัตโนมัติ), ทำสำเนา, ลบ (ลบ profile ในตัวไม่ได้), หรือแก้ JSON ในแท็บ "ขั้นสูง"
- `process_match` / `title_contains` ใช้เลือก profile อัตโนมัติเมื่อเลือกหน้าต่าง (`ProfileStore.suggest_for_process`)
- `system_prompt_extra`: คำแนะนำเฉพาะเกม (ภาษาอังกฤษ) ต่อท้าย system prompt
- **Pack ของผู้ใช้**: วางไฟล์ `.py` ใน `<data_dir>/packs/` ที่มีฟังก์ชัน `register(registry)` (ไฟล์ที่ขึ้นต้นด้วย `_` จะถูกข้าม; pack ที่ error จะ print คำเตือนแต่ไม่ทำให้แอปพัง) — โหลดตอนเปิดแอป (`build_registry(packs_dir)`)

## ความปลอดภัยและขีดจำกัด

### Cancel / หยุดฉุกเฉิน
- **ปุ่มยกเลิก** ในแอป และ **F9** (global hotkey ผ่าน `WH_KEYBOARD_LL` hook ในเธรดของตัวเอง ทำงานเฉพาะตอนมีงาน `RUNNING`/`PAUSED`/`WAITING_USER`; เมื่อทำงานจะ **กลืนปุ่ม** ไม่ให้เกมได้รับ)
- เปลี่ยนปุ่มได้ในแท็บ "ความปลอดภัย" (`f8`, `f7`, `f10`, `f11`, `f12` หรือพิมพ์ชื่อปุ่มเอง) หรือปิดได้ (`stop_hotkey_enabled` — ควรทราบว่าถ้าปิดจะไม่มีปุ่มหยุดฉุกเฉินนอกแอป)
- ถ้าติดตั้ง hotkey ไม่สำเร็จ (เช่น ปุ่มไม่รู้จัก/ถูกใช้อยู่) จะมีแบนเนอร์เตือนและเล่นต่อโดยไม่มี hotkey
- Cancel: `stop_all()` → executor ปล่อยทุกปุ่มภายใน 1 tick → supervisor ยกเลิก HTTP stream ที่ค้าง/ทิ้งคำตอบ → กลับ `IDLE`; คิวคำสั่งเพิ่มถูกล้าง; run log ยังเก็บไว้
- ระหว่าง tick ของ executor (~60 Hz) มี `release_all` ในเส้นทาง exit/atexit และ `finally` ทุกชั้น

### ค่าเริ่มต้นที่สำคัญ (Global Constraints)

| ค่า | ค่าเริ่มต้น | ความหมาย |
|---|---|---|
| `ollama_url` | `http://127.0.0.1:11434` | ที่อยู่ Ollama (ต้องเป็น local) |
| `model` | `qwen3.5:4b` | โมเดล VLM (vision+tools) |
| `think` | `False` | ปิด thinking ให้เร็วขึ้น |
| `temperature` | `0.2` | ความนิ่งของคำตอบ |
| `num_ctx` | `8192` | context ของโมเดล |
| `image_width` | `1024` | ความกว้างภาพที่ส่ง (ย่อขนาดเท่านั้น ไม่ขยายภาพเล็ก) |
| `jpeg_quality` | `80` | คุณภาพ JPEG |
| `grid_overlay` | `True` | ตารางพิกัด 0–1000 บนภาพ |
| `history_steps` / `image_history` | `8` / `1` | จำนวนประวัติข้อความ / จำนวนภาพย้อนหลัง |
| `max_steps` | `300` | จำนวนรอบโมเดลสูงสุด |
| `max_job_minutes` | `30.0` | เวลางานสูงสุด (นาฬิกาเดินเฉพาะ RUNNING) |
| `intent_max_seconds` | `15.0` | เพดานอายุ intent ต่อรายการ |
| `look_max_ms` | `5000` | ระยะเวลากวาดกล้องสูงสุด |
| `wait_max_seconds` | `30.0` | เวลารอสูงสุดของ tool `wait` |
| `cycle_min_delay_ms` | `300` | ดีเลย์ขั้นต่ำระหว่างรอบโมเดล |
| `max_actions_per_turn` | `4` | จำนวน action สูงสุดต่อรอบ |
| `request_timeout_s` | `60.0` | timeout ต่อรอบ HTTP ของโมเดล |
| `stop_hotkey` / `stop_hotkey_enabled` | `f9` / `True` | ปุ่มหยุดฉุกเฉิน |
| `preview_fps` | `5` | ความถี่อัปเดตพรีวิว |
| `dry_run` | `False` | ถ้าเปิด จะใช้ `DryRunInputBackend` (ไม่ส่ง input จริง แค่บันทึก timeline) |
| `runs_to_keep` | `20` | จำนวนโฟลเดอร์ run ที่เก็บไว้ (run เก่าถูกลบ) |
| `always_on_top` / `compact_mode` | `True` / `False` | อยู่บนสุด / เริ่มในโหมดย่อ |

### พฤติกรรมเมื่อผิดพลาด
- **Ollama ต่อไม่ได้ / ไม่มีโมเดล / ไม่มี vision+tools** → ปุ่มเริ่มถูกปิด + ป้าย Ollama บอกสถานะ
- **โมเดลตอบแต่ข้อความไม่มี tool call** หรือ **tool ผิด/args ผิด/ปุ่มชนกัน** ติดกัน 3 ครั้ง → พักงาน (`PAUSED — โมเดลไม่สั่งการ` / `โมเดลผิดพลาด`) + แบนเนอร์บอกเหตุผล
- **จับภาพไม่ได้** (ย่อ/ถูกบัง/Exclusive Fullscreen) ลอง 3 ครั้ง ~300 ms → `PAUSED — จับภาพไม่ได้`
- **หน้าต่างเกมถูกปิดระหว่างงาน** → `stop_all` + ยกเลิกงาน + แบนเนอร์
- **หลุดโฟกัส** → `release_all` ทันที + `PAUSED — เกมเสียโฟกัส`
- **HTTP timeout** → นับเป็น error, ลองใหม่; ติดกัน 3 ครั้ง → พักงาน
- **intent หมดเพดาน** → ปิด intent + แจ้ง `expired` ให้โมเดลในรอบถัดไป

### ข้อจำกัดที่รู้ตัว
- **Anti-cheat / เกม online**: อาจถูกบล็อก input หรือถูกแบนบัญชี; แอปไม่หลบเลี่ยง
- **ความเร็ว**: VLM 4B ใช้เวลา ~1–3 วิต่อรอบ (ครั้งแรกอาจนานกว่ารถโหลดโมเดล) — intent ที่ค้างช่วยไม่ให้ตัวละครหยุดนิ่ง แต่เกมที่ต้องหลบ/เล็งและตอบสนองเร็วจะช้ากว่าคน
- **พิกัด**: โมเดล 4B อาจกะตำแหน่งคลิกไม่แม่น → ใช้ `grid_overlay` ช่วย
- **v1 ไม่ตรวจจับการขยับเมาส์/คีย์บอร์ดของผู้ใช้** — ระหว่างนับถอยหลัง/เล่น เอามือออกจากอุปกรณ์ (มีแค่คำเตือน)
- **ไม่มี overlay แยก** — ใช้ always-on-top + โหมดย่อของหน้าต่างหลักแทน
- **ไม่มีหน้าดูประวัติในแอป** — ดูจากโฟลเดอร์ `runs/` ผ่านปุ่มเปิดโฟลเดอร์

## การแก้ปัญหา

| อาการ | สาเหตุ/วิธีแก้ |
|---|---|
| `Ollama ✗` หรือปุ่มเริ่มถูกปิดเพราะโมเดล | ตรวจว่า `ollama serve`/แอป Ollama รันอยู่ เปิด `http://127.0.0.1:11434/api/tags` ได้ และชื่อโมเดลตรง; กด ↻ รีเฟรช |
| ขึ้น `(ไม่มี vision/tools)` | โมเดลไม่รองรับภาพหรือ tool calling — ใช้โมเดลเช่น `qwen3.5:4b` |
| `จับภาพหน้าต่างเกมไม่ได้` | เกมเป็น **Exclusive Fullscreen** → เปลี่ยนเป็น Windowed/Borderless; หน้าต่างถูกย่อ (minimized) → คืนขนาด; เกมสิทธิ์ admin สูงกว่าแอป → รันแอปเป็น admin; ถ้า WGC ใช้ไม่ได้ แอปจะ fallback เป็น mss (ต้องไม่ถูกบัง) |
| ภาพที่ AI เห็นมีหน้าต่างแอปบังอยู่ | กำลังใช้ mss fallback — ย้าย/ย่อหน้าต่างแอป หรือเปิด WGC (Windows 10 2004+/11) |
| ส่งคีย์/เมาส์เข้เกมไม่ได้ | รันแอปเป็น Administrator (เกม admin ระดับสูงกว่า); ตรวจว่าเกมอยู่ในโฟกัส; อย่า Exclusive Fullscreen |
| F9 ไม่ทำงาน / ไม่มีปุ่มหยุดฉุกเฉิน | มีแบนเนอร์เตือนตอนเริ่ม (ปุ่มไม่รู้จัก/ติดตั้ง hook ไม่ได้) — ใช้ปุ่ม **ยกเลิก** ในแอป หรือเปลี่ยนปุ่มในแท็บ "ความปลอดภัย" |
| เกมหยุดชั่วคราวเองเมื่อคลิกดูสถานะ | เป็นการออกแบบ: การคลิกที่แอประหว่างเล่น = `PAUSED — เกมเสียโฟกัส` + ปล่อยปุ่ม → กด **เล่นต่อ** เพื่อคืนโฟกัสเกม |
| ข้อความไทยใน console/ไฟล์ log กลายเป็น `?` | เป็นการแสดงผลของ console codepage — ไฟล์ `run.jsonl`/`summary.json` เป็น UTF-8 ถูกต้อง เปิดด้วย editor/เบราว์เซอร์หรือ `Get-Content -Encoding utf8` |
| เกมช้า/โมเดลตอบช้า | ปิด `think`; ลด `image_width`/`num_ctx`; ใช้ `history_steps` น้อยลง; ครั้งแรกช้าจากการโหลดโมเดล |
| อยากลองโดยไม่ให้แอปกดปุ่มจริง | เปิด `dry_run` ในแท็บ "ความปลอดภัย" — ใช้ `DryRunInputBackend` บันทึก timeline แทน SendInput |

## โฟลเดอร์ข้อมูลและไฟล์ log

ข้อมูลผู้ใช้อยู่ที่ `%LOCALAPPDATA%\AIGamePlayer\` (เปลี่ยนรากได้ผ่าน `LOCALAPPDATA`; ในเทสต์ใช้ `tmp_path`)

```
%LOCALAPPDATA%\AIGamePlayer\
├── config.json              # ค่า AppConfig ทั้งหมด (บันทึกอัตโนมัติ)
├── profiles\
│   ├── generic.json
│   ├── minecraft.json
│   └── <custom>.json
├── packs\                   # user packs (.py ที่มี register(registry)) — สร้างเองถ้าต้องการ
└── runs\
    └── YYYYMMDD-HHMMSS\     # หนึ่งโฟลเดอร์ต่องาน (ชนชื่อเติม -2, -3)
        ├── run.jsonl        # log event ทุกอย่าง (start, frame, model, tool, state, ...)
        ├── frames\
        │   └── step_0001.jpg  # ภาพที่ส่งให้โมเดลในแต่ละก้าว
        └── summary.json     # สถานะจบ, สรุป, จำนวนก้าว, เวลา, goal, profile, model
```

- เก็บ run ล่าสุด `runs_to_keep` (ค่าเริ่มต้น 20) — run เก่าจะถูกลบตอนเริ่ม run ใหม่ (เฉพาะโฟลเดอร์ที่ชื่อขึ้นต้นด้วยตัวเลข)
- ในแอปมีปุ่ม **เปิดโฟลเดอร์ runs** และ **เปิดโฟลเดอร์รันล่าสุด**

## การรันเทสต์และ smoke script

### Unit / Integration tests (ไม่ต้องมีเกมหรือ Ollama จริง — ใช้ fake server/backend)

```powershell
.\.venv\Scripts\python.exe -m pytest -q
```

- GUI tests ใช้ `QT_QPA_PLATFORM=offscreen` (ตั้งในไฟล์ `tests/test_gui_smoke.py` ก่อน import PySide6)
- `tests/test_live_smoke.py` ทดสอบบนเดสก์ท็อปจริง: `SendInputBackend.type_text("hi")` ลง Tk Entry + จับภาพหน้าต่าง Tk 320×240 ด้วย WGC และ mss (skip อัตโนมัติถ้าไม่ใช่ Windows/ไม่มี interactive desktop)
- `tests/test_hotkey.py` ทดสอบ start/stop hook จริงบนเครื่อง

### Manual live smoke (เดสก์ท็อปจริง)

```powershell
# เปิดหน้าต่าง Tk ธรรมดา, จับภาพด้วย mss + WGC (บันทึก smoke_out/mss.jpg, smoke_out/wgc.jpg),
# ทดสอบ make_capture และ SendInput.type_text ลง Entry → รายงาน PASS/FAIL
.\.venv\Scripts\python.exe scripts\smoke_live.py
```

### Dry-run กับ Ollama จริง

```powershell
# เปิดหน้าต่าง Tk "Minecraft-like test window", DryRunInputBackend, max_steps=2,
# โมเดล qwen3.5:4b, เป้าหมาย "ทดสอบ: เดินหน้า 1 วินาที", timeout 90 วิ
.\.venv\Scripts\python.exe scripts\smoke_dryrun.py qwen3.5:4b
```

รายงานผล: steps, tool ที่โมเดลเรียก, latency ต่อเทิร์น, สถานะจบ, จำนวน dry-run timeline event และตรวจว่า `runs/<ts>/run.jsonl` + `frames/` ถูกเขียน

## โครงสร้างโปรเจกต์

```
gameplayer/
  app.py               # entry point QApplication + MainWindow
  __main__.py          # python -m gameplayer
  config.py            # AppConfig, load/save, data_dir
  profiles.py          # Profile, ProfileStore, BUILTIN_PROFILES, DEFAULT_BINDINGS
  winapi.py            # Win32 ctypes: list_windows, foreground, SendInput helpers, hotkey vk
  input_backend.py     # SendInputBackend, DryRunInputBackend
  capture.py           # WGCCapture, MssCapture, make_capture
  imaging.py           # process_frame (resize + grid overlay + JPEG)
  ollama.py            # OllamaClient (stream /api/chat, /api/tags, /api/show, ยกเลิก stream ได้)
  prompts.py           # system prompt, tool schemas, state text, Conversation
  executor.py          # tick ~60Hz, intent ต่อ channel, momentary actions, release_all
  orchestrator.py      # worker thread: state machine, turn loop, control tools, limits, events
  hotkey.py            # GlobalHotkey (WH_KEYBOARD_LL)
  store.py             # RunStore / RunWriter (runs/<ts>/run.jsonl, frames, summary.json)
  models.py            # WindowInfo, ActiveIntentInfo, RunState, ...
  skills/
    registry.py        # SkillRegistry, ToolSpec, validation, schema generation
    builtin.py         # 11 generic tools
    packs/
      __init__.py      # build_registry(packs_dir)
      minecraft.py     # mc_sprint_forward, mc_mine
  gui/
    theme.py           # dark stylesheet
    widgets.py         # EventBridge, PreviewLabel, IntentChips, StepLogWidget, StepDetailDialog, BannerLabel
    main_window.py     # MainWindow (แท็บตั้งค่า, พรีวิว, ปุ่มควบคุม, โหมดย่อ, start flow, events)
tests/                 # pytest (unit + integration + gui smoke + live smoke)
scripts/
  smoke_live.py        # manual live smoke (capture + SendInput)
  smoke_dryrun.py      # dry-run กับ Ollama จริง
run.bat                # สร้าง venv ถ้าจำเป็นแล้วรันแอป
docs/superpowers/      # design spec + implementation plan
```
