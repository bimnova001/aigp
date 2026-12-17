# AI Game Player — เอกสารออกแบบ

วันที่: 2026-12-17
สถานะ: รออนุมัติ (ปรับปรุงหลังการตรวจของผู้สร้างและคำตอบผู้ใช้รอบ 2)

## 1. ความตั้งใจ และ ทำไม

อยากได้แอปเดสก์ท็อปบน Windows ที่ "เล่นเกมแทน" ได้แบบสั่งครั้งเดียวเป็นเป้าหมาย
แล้วปล่อยให้มันเล่นจนสำเร็จ: แอปจับภาพหน้าต่างเกม ส่งภาพให้โมเดล vision ที่รันในเครื่อง
ผ่าน Ollama ให้ดูและตัดสินใจ แล้วเรียกใช้ tool เพื่อกดคีย์บอร์ด/ขยับเมาส์จริงบนเครื่อง

- ผู้ใช้: เจ้าของเครื่องนี้เอง ใช้คนเดียว บนเครื่องนี้ (โน้ตบุ๊ก จอเดียว)
- ใช้ทดสอบกับได้ทุกเกม เริ่มจาก Minecraft แล้วค่อยขยับไปเกมอื่น (รวมเกม online)
- ต้อง "เร็วพอ" และ **ทำต่อเนื่องจนกว่างานจะจบ**: ตัวละครต้องไม่ยืนเฉยรอโมเดลคิด
  action ที่สั่งไว้ต้องทำงานต่อเนื่องระหว่างที่โมเดลกำลังคิดรอบถัดไป
- ต้องมีปุ่ม Cancel / ปุ่มหยุดฉุกเฉินที่ตัดงานของโมเดลได้ทันทีเมื่อมันเริ่มเล่นผิด
- ผู้ใช้อยากดูมันเล่นสด ๆ บนจอเดียว → GUI ต้องปักหมุดอยู่บนสุดได้ (always on top)
  และมีโหมดย่อให้บังเกมน้อยที่สุด

Why: ต้องการทดลองว่า local model จะเล่นเกมได้ไกลแค่ไหนเมื่อรับรู้ผ่านภาพหน้าจอและสั่งการ
ด้วย input จริง และใช้งานได้จริงแบบนั่งดูอยู่ข้าง ๆ

## 2. เป้าหมาย / ไม่ใช่เป้าหมาย / anti-goals

### เป้าหมาย

1. พิมพ์เป้าหมายเป็นภาษาธรรมชาติ (ไทยหรืออังกฤษ) → กด Start → AI ดูจอ คิด สั่ง action
   วนไปเรื่อย ๆ จนเรียก `finish` หรือชนขีดจำกัดที่ตั้งไว้
2. **การทำงานต่อเนื่อง (continuous control)**: executor ถือ "intent" ที่คงอยู่ข้ามรอบ
   การคิดของโมเดลและทำงานทุก tick (~60 Hz) — เช่น สั่ง `move(forward)` แล้วตัวละคร
   เดินต่อเนื่องแม้โมเดลกำลังคิดรอบถัดไป (1–3 วิ) โมเดลเข้ามาดูภาพใหม่ ปรับ/ทับ/หยุด
   intent ได้ทุกเมื่อ และซ้อนหลาย intent พร้อมกันได้ (เดินหน้า + หันกล้อง + กดโจมตี)
3. ใช้ได้กับเกมใดก็ได้ผ่าน profile ต่อเกม: จับหน้าต่างเกม, mapping ปุ่ม, ชุด tool/skill,
   prompt เสริม — เกมที่ไม่มี pack เฉพาะยังใช้ generic tool ได้
4. หยุดได้ทันที: ปุ่ม Cancel ในแอป (ยกเลิกงานของโมเดล) + ปุ่มหยุดฉุกเฉินบนคีย์บอร์ด
   (ค่าเริ่มต้น F9) ที่ทำงานแม้เกมกำลัง focus อยู่ และปล่อยปุ่ม/เมาส์ที่ค้างอยู่ทั้งหมด
5. GUI เดสก์ท็อปสำหรับ: ตั้งค่า (หน้าต่างเกม, profile, โมเดล, ความปลอดภัย, ขีดจำกัด),
   เริ่ม/พัก/ยกเลิก, ดูภาพที่ AI เห็นสด ๆ, ดู intent ที่กำลังทำงานและบันทึกแต่ละก้าว,
   ส่งคำสั่งเพิ่มระหว่างเล่น, ตอบคำถามเมื่อโมเดลถาม
6. **ดูสดบนจอเดียว**: ตั้งค่า "อยู่บนสุดเสมอ (Always on top)" สำหรับหน้าต่างแอป
   (ค่าเริ่มต้นเปิด) + โหมดย่อ (Compact) ที่เหลือแค่ภาพ/สถานะ/intent/ปุ่มหยุด
   และการดูต้องไม่รบกวนการเล่น (การดูเฉย ๆ ไม่หยุดเกม; การคลิกที่แอประหว่างเล่น
   จะพักอัตโนมัติ)

### ไม่ใช่เป้าหมาย (v1)

- อ่าน/แก้หน่วยความจำเกม, inject เข้า process เกม, อ่าน log เกม
- OCR, object detector, โมเดล CV เฉพาะทาง
- เทรน/fine-tune โมเดล, ใช้โมเดลคลาวด์ (ใช้ Ollama ในเครื่องเท่านั้น)
- gamepad / virtual controller, เสียง, สั่งด้วยเสียง
- บันทึก/เล่นซ้ำมาโครแบบ script editor
- สถาปัตยกรรม planner หลายโมเดล (โมเดลเร็ว + โมเดลคิด)
- หน้าดูประวัติการเล่นย้อนหลังในแอป (v1 ดูจากไฟล์ใน `runs/` ผ่านปุ่มเปิดโฟลเดอร์)
- ตรวจจับการที่คนขยับเมาส์/คีย์บอร์ดจริงเพื่อพักอัตโนมัติ
- แผงลอย (overlay) แยกต่างหากแบบคลิกทะลุ — ใช้หน้าต่างหลักที่ปักหมุด + โหมดย่อแทน
- ดาวน์โหลดโมเดลให้อัตโนมัติ (แอปแค่เลือกจากที่มีใน Ollama)
- หลบเลี่ยงหรือซ่อนการกระทำจากระบบ anti-cheat (ดูข้อจำกัด)

### Anti-goals (ทำแล้วถือว่าล้มเหลว แม้จะทำงานได้)

- Cancel / F9 / พัก / หลุดโฟกัส แล้วยังมีปุ่มหรือปุ่มเมาส์ค้างกดอยู่ หรือ intent ยังทำงานต่อ
- แอปหลุด/แครชแล้วปุ่มค้างในเกม
- input ไปโดดไปยังหน้าต่างอื่นที่ไม่ใช่หน้าต่างเกมเป้าหมาย (เช่น alt-tab หลุด)
- intent บน channel เดียวกันถูกแทนที่แล้วปุ่มของตัวเก่ายังค้าง
- โมเดลตอบผิดรูปแบบแล้วแอปแครช แทนที่จะตอบ error กลับให้โมเดลแก้เอง
- ปุ่ม "เล่นต่อ" แล้วกลับไปเล่นทั้งที่หน้าต่างเกมยังไม่ได้โฟกัส

## 3. ข้อจำกัด (constraints)

- เครื่อง: Windows 11, Ryzen 5 240, RAM 15 GB, RTX 5050 Laptop GPU 8 GB VRAM, จอเดียว
- ติดตั้งไว้แล้ว: Python 3.11.9 + pip, Node 24, Ollama ที่ `http://127.0.0.1:11434`
  พร้อมโมเดล `qwen3.5:4b` (capabilities: vision, tools, thinking)
- โมเดล vision ขนาด 4B ใช้เวลาคิดประมาณ 1–3 วินาทีต่อรอบ → รอบการคิดช้ากว่าจังหวะเกม
  จึงต้องให้ intent ทำงานต่อเนื่องระหว่างโมเดลคิด และลด latency ด้วยการปิด thinking
  (ค่าเริ่มต้น) และย่อภาพก่อนส่ง
- เกมมีหลากหลายรูปแบบการรับ input: เกมที่ใช้ DirectInput/raw input (Minecraft Java)
  ต้องส่ง scancode ไม่ใช่ virtual key; เกม FPS ใช้เมาส์แบบ relative (ขยับแล้วหันกล้อง)
  ไม่ใช่ชี้ตำแหน่ง; เกมเมนูใช้เมาส์ absolute
- จอเดียว: หน้าต่างแอปที่ปักหมุดจะทับเกมบางส่วน — การจับภาพด้วย WGC (รายหน้าต่าง)
  ได้เฉพาะเนื้อหาเกม ไม่ติด GUI ที่ทับอยู่; ถ้าต้อง fallback ไป mss (จับบริเวณจอ)
  ภาพจะติด GUI ที่ทับอยู่ → ต้องย่อ/ย้าย GUI หรือปิด always-on-top ชั่วคราว (แจ้งเตือนใน GUI)
- หน้าต่างเกมอาจเป็น fullscreen แบบ exclusive (จับภาพ/โฟกัสยาก) — v1 รองรับหน้าต่าง/
  borderless เป็นหลัก, exclusive fullscreen เป็น known limitation
- **Anti-cheat**: เกม online หลายเกมมีระบบ anti-cheat (เช่น Vanguard, EAC, BattlEye,
  Ricochet, Hyperion) ที่ตรวจจับ/บล็อก synthetic input และอาจระงับหรือแบนบัญชีได้
  แอปนี้จะไม่พยายามหลบเลี่ยงหรือพราง input; ผู้ใช้รับความเสี่ยงบัญชีเอง
  เป้าทดสอบที่ปลอดภัยคือ single-player, private server, เกมออฟไลน์, อีมูเลเตอร์
- แอปนี้ไม่ทำงานถ้าเกมรันด้วยสิทธิ์ admin สูงกว่าแอป (Windows UIPI) — ต้องรันแอปเป็น
  admin เองถ้าจำเป็น (ไม่ทำให้อัตโนมัติ)
- โฟลเดอร์โปรเจกต์ `F:\Ai_automation_game` ว่างเปล่า เริ่มจากศูนย์ (ยังไม่ใช่ git repo)

## 4. แนวทางที่พิจารณา

| ทาง | แนวคิด | ข้อดี | ข้อเสีย |
|---|---|---|---|
| A | ลูปเดียว ดู→คิด→ทำ ทีละรอบ: 1 รอบ = 1 VLM call + action สั้น ๆ | ง่าย ไม่มีโค้ดเฉพาะเกม | รอบละ 1–3 วิ ช้าเกินสำหรับเกมเร็ว |
| B | แผนสั้นแล้วรัน: โมเดลวางแผน 3–5 จังหวะต่อรอบแล้วแอปรันต่อ | ไปได้ไกลกว่าต่อรอบ | พลาดจังหวะแรกแล้วพลาดตามทั้งชุด |
| **C** | **สองชั้น: Supervisor VLM ตัดสินใจทุกไม่กี่วิ + ชั้น Intent/Executor ที่รันต่อเนื่อง ~60 Hz และยกเลิกกลางคันได้** | เร็วพอสำหรับเกมจริง, ยังคง generic ผ่าน generic tools + raw action | มากกว่า 2 ทางแรก: ต้องออกแบบ intent registry, executor หลาย channel, profile bindings |

**เลือกทาง C ในรูปแบบ "ทำต่อเนื่องระหว่างคิด"** (ผู้ใช้เลือก): intent ที่สั่งไว้ทำงาน
ต่อเนื่องข้ามรอบการคิดของโมเดลจนกว่าจะถูกสั่งเปลี่ยน/หยุด/จบ/ชนเพดาน และโมเดลดูภาพใหม่
ปรับคำสั่งได้ทุกเมื่อ — ทาง A/B ถูกตัดออกเพราะจังหวะการกระทำผูกกับ latency ของ VLM ทั้งหมด

## 5. การออกแบบ

### 5.1 ชื่อและโครงสร้างโปรเจกต์

- ชื่อผลิตภัณฑ์: **AI Game Player** (GUI ภาษาไทย, ศัพท์เทคนิคเป็นอังกฤษ)
- Python package: `gameplayer` ใน `F:\Ai_automation_game\`
- รัน: `python -m gameplayer` (มี `run.bat` ช่วยสร้าง/เรียก venv)
- ข้อมูลผู้ใช้: `%LOCALAPPDATA%\AIGamePlayer\` (`config.json`, `profiles\*.json`,
  `packs\*.py`, `runs\<timestamp>\`)

### 5.2 ภาพการใช้งาน (user flow)

1. เปิดแอป → แถบบนเลือก profile (ตรวจจาก process ของหน้าต่างที่เลือกอัตโนมัติ:
   เจอ `javaw.exe`/`Minecraft` → แนะนำ profile `minecraft`) → เลือกหน้าต่างเกมจาก
   รายการหน้าต่างที่เปิดอยู่ → เลือกโมเดล (รายการจาก Ollama; โมเดลที่ไม่มี vision+tools
   ขึ้นเตือนและกด Start ไม่ได้) → ตั้งค่าอื่นตามต้องการ
   (ค่าเริ่มต้น: หน้าต่างแอปอยู่บนสุดเสมอ `always_on_top = true`)
2. พิมพ์เป้าหมาย เช่น "หาต้นไม้ 3 ต้นมาสร้างที่พัก" → กด **เริ่ม**
3. แอปนับถอยหลัง 3 วิ ("เอามือออกจากเมาส์/คีย์บอร์ด", ยกเลิกได้) → โฟกัสหน้าต่างเกม →
   เริ่มงาน: แสดงสถานะ RUNNING (มีป้าย "กำลังคิด…" ขณะรอโมเดล), เวลา, จำนวนก้าว,
   ภาพที่ AI เห็นสด ๆ, intent ที่กำลังทำงาน (chips), action ล่าสุด, ข้อความโมเดล,
   log แต่ละก้าว; ผู้ใช้ดูเฉย ๆ ได้แม้แอปทับเกมอยู่ (always on top) หรือกดโหมดย่อ
4. ระหว่างเล่นผู้ใช้ทำได้: **พัก/เล่นต่อ**, **ยกเลิก** (จบงานของโมเดล กลับ IDLE),
   พิมพ์ "ส่งคำสั่งเพิ่ม" (ส่งให้โมเดลในรอบถัดไป), กด F9 (หยุดฉุกเฉิน = ยกเลิก +
   ปล่อยปุ่ม) — การคลิกที่หน้าต่างแอประหว่างเล่น (นอกปุ่ม F9) จะทำให้เกมเสียโฟกัส
   → ระบบพักอัตโนมัติทันที (ดู §5.8)
5. จบงานเมื่อ: โมเดลเรียก `finish` (สำเร็จ/ล้มเหลวพร้อมสรุป) → แสดงสรุป; ชนขีดจำกัด
   (ก้าว/เวลา) → หยุดพร้อมบอกเหตุผล; ผู้ใช้กดยกเลิก; หน้าต่างเกมปิด; ข้อผิดพลาดร้ายแรง

### 5.3 สถาปัตยกรรม และ state machine

```
GUI (Qt main thread, always-on-top ได้ + โหมดย่อ)
   │  สั่งงาน: start / pause / resume / cancel / send_instruction / answer
   ▼
Orchestrator + Supervisor worker thread
   │  วนรอบ: จับภาพสด → สร้าง state (intent ที่ active + events + คำสั่งผู้ใช้)
   │          → เรียก Ollama → นำ tool calls ไปปรับชุด intent → เว้น cycle_min_delay → วนใหม่
   │  (ระหว่างที่ supervisor รอโมเดล executor ยังทำงานต่อ)
   ▼
Executor thread (~60 Hz tick loop)  ──▶  InputBackend (SendInput: scancode / relative mouse)
   ▲  ถือ intent ต่อ channel (move, look, attack, use) + คิว momentary action
   │
StopController (ปุ่ม Cancel/พักในแอป + global hotkey F9 + foreground guard)
```

**สถานะหลัก**: `IDLE`, `RUNNING`, `WAITING_USER`, `PAUSED`, `DONE` (แสดงสรุปแล้วกลับ IDLE)

- `RUNNING` = สองอย่างเกิดพร้อมกัน: supervisor กำลังคิด/เรียกโมเดล (ธง `model_busy`
  ให้ GUI โชว์ "กำลังคิด…") **และ** executor รัน intent ที่ active อยู่ทุก tick
  (ถ้าไม่มี intent ก็แค่ไม่ส่ง input) — ไม่มี state "ACTING" แยกต่างหาก
- `PAUSED` (มี `pause_reason`: `user` หรือ `focus_lost`): executor หยุดส่ง input และ
  `release_all()` แต่ **intent คงอยู่**; supervisor ไม่เริ่มรอบใหม่ (คำตอบที่ค้างอยู่ทิ้ง);
  เวลาไม่เดิน; Resume → ตรวจ/คืนโฟกัสเกม → tick กลับมาทำงานด้วย intent เดิมต่อ
- `WAITING_USER`: executor `stop_all()` + `release_all()`; supervisor หยุดรอ;
  เวลาไม่เดิน; ผู้ใช้ตอบ → ตรวจ/คืนโฟกัสเกม → `RUNNING` โดยแนบคำตอบเป็นผลของ `ask_user`
- `Cancel` / F9 (ได้ทุกสถานะที่มีงานอยู่) → `stop_all()` + `release_all()` + ยกเลิกคำขอ
  โมเดลที่ค้าง + ล้างคิวคำสั่งเพิ่ม → `IDLE`
- state เปลี่ยนผ่าน command queue เดียว thread-safe; GUI รับ event ผ่าน Qt signal
- เธรด: GUI thread, supervisor thread (จับภาพ, เรียกโมเดล, จัดการ control tools),
  executor thread (tick loop ถือ input state และ intent ทั้งหมด), hotkey thread
  (message loop ของ `WH_KEYBOARD_LL`), capture อาจมีเธรดของตัวเองถ้า backend เป็น
  callback (WGC)

### 5.4 ชั้น Executor, Intent และชุด tool (ชั้นเร็ว แบบต่อเนื่อง)

**หลักการ**: executor เป็นเจ้าของ "intent" ที่คงอยู่ข้ามรอบการคิดของโมเดล เมื่อโมเดลสั่ง
intent แล้ว executor ลงมือทุก tick (~60 Hz) ต่อเนื่อง แม้ supervisor กำลังรอคำตอบโมเดล
ถ้า intent ไม่ระบุเวลา มันจะทำจนกว่าโมเดลจะสั่งหยุด/สั่งใหม่ทับ, ชนเพดานเวลา
(`intent_max_seconds`), หรือผู้ใช้พัก/ยกเลิก

**Channel และการซ้อนทับ**

| channel | intent ที่ครอบครองได้ | ตัวอย่าง |
|---|---|---|
| `move` | กดปุ่มเคลื่อนที่ค้าง (forward / backward / left / right และ forward+sprint) | `move(forward)`, `move(forward, sprint=true, seconds=3)` |
| `look` | ขยับเมาส์ relative แบบกวาดในช่วงเวลาหนึ่ง | `look(dx=200, dy=0, duration_ms=200)` |
| `attack` | กดปุ่ม attack ค้าง | `attack()`, `attack(seconds=1.5)` |
| `use` | กดปุ่ม use ค้าง | `use()`, `use(seconds=0.5)` |

- แต่ละ channel มี intent ได้ครั้งละหนึ่งตัว; intent ใหม่บน channel เดิม = **แทนที่**
  ตัวเก่า: executor ปล่อยปุ่ม/ปุ่มเมาส์ของ intent เก่าก่อนใน tick เดียวกัน แล้วจึงเริ่ม
  ตัวใหม่ (ไม่มีปุ่มค้างจากตัวเก่า)
- ต่าง channel ทำงานพร้อมกันได้: `move(forward)` + `attack()` + `look(...)` พร้อมกัน
- **Momentary action** (จบในตัว ไม่ถือ channel): `jump()`, `interact()`,
  `select_slot(n)` (1–9), `press_key(key)`, `type_text(text)`, `scroll(amount)`,
  `click_at(x, y, button)` — ทำเป็นลำดับสั้น ๆ ใน tick loop (เช่น `jump` = กด space
  ~60 ms แล้วปล่อย) ซ้อนกับ channel ได้; ถ้าไปยุ่งกับปุ่มที่ channel ถืออยู่
  หรือ `click_at` ขณะมี `look` ทำงาน → ปฏิเสธพร้อม error กลับให้โมเดล
  (ไม่ทำให้ intent เดิมพัง)
- **การหยุด**: `stop(channel)` (executor tool) และ `stop_all()` (control tool) หยุด intent;
  `finish` / `ask_user` / พัก / ยกเลิก / F9 หยุดทั้งหมดโดยอัตโนมัติ (`stop_all` +
  `release_all`)

**ความหมายของเวลา**

- intent ที่ค้างได้ (`move`, `attack`, `use`) รับ `seconds` ได้ (ไม่ใส่ = ค้างจนกว่าจะสั่ง
  เปลี่ยน/หยุด); แบบระบุเวลาจบเองแล้วส่ง event `finished`; `move` รับ `0.05–10` วิ,
  `attack`/`use` รับ `0.05–10` วิ (ถ้ามากกว่าจะ clamp)
- intent ที่ค้างอยู่มีเพดาน `intent_max_seconds` (ค่าเริ่มต้น 15 วิ) → executor หยุดเองและ
  ส่ง event `expired` (กันปุ่มค้างถ้าโมเดลเงียบ/ค้าง)
- `look` ต้องมี `duration_ms` (1–`look_max_ms`, ค่าเริ่มต้น 5000): เมาส์ถูกแบ่งส่งเป็น
  ชุดย่อยต่อ tick ให้กล้องหันเนียน; จบเองแล้วส่ง event `finished`; อยากหันต่อเนื่องให้
  สั่ง `look` ใหม่ทับได้ทุกเมื่อ
- **events สะสมระหว่างรอบ**: `finished`, `expired`, `rejected` (momentary ล้มเหลว เช่น
  ปุ่มชนกัน/พิกัดใช้ไม่ได้), `focus_lost` — supervisor แนบให้โมเดลในรอบถัดไป

**สัญญาของ intent (สำหรับผู้สร้าง)**

- ฟังก์ชัน Python แบบ generator `(ctx) -> Iterator[float]` yield เวลาหน่วงต่อ tick;
  executor ตรวจ stop event / deadline / foreground ทุก tick และเรียก `release_all()`
  ของ intent นั้นใน `finally` เสมอ (จบ, ถูกแทนที่, หมดเวลา, ถูกยกเลิก, raise)
- ต่างจาก skill เดิมตรงที่ generator หลายตัวอยู่พร้อมกันได้ (คนละ channel) และมีอายุ
  ข้ามรอบโมเดล; intent ใหม่จาก supervisor เข้าคิว thread-safe และถูกนำไปใช้ที่ขอบ tick ถัดไป
- `SkillContext`: `.input` (InputBackend), `.params` (validate แล้ว), `.stop` (Event),
  `.deadline`, `.profile` (bindings), `.say(text)`, `.log(data)`; helper
  `ctx.hold(binding_or_key, seconds)` ที่กดค้างและปล่อยให้เอง
- ลงทะเบียนด้วย `@intent(name, channel, description, params_schema, max_seconds=...)`
  สำหรับ intent ที่ครอง channel และ `@action(name, description, params_schema)` สำหรับ
  momentary; JSON Schema อย่างง่าย (type, enum, min/max, default, required, description)
  + validator ของตัวเอง; ลงทะเบียนใน `SkillRegistry`
- **ชุดที่ให้มา v1**
  - Control tools (orchestrator จัดการเอง): `finish(summary)`, `ask_user(question)`,
    `stop_all()`, `wait(seconds)` (1–`wait_max_seconds`, ค่าเริ่มต้น 30: supervisor
    เว้นการเรียกโมเดลตามเวลา โดย intent เดิมยังทำงาน; ยกเลิกได้ทันที)
  - Executor tools: `stop(channel)`, intent 4 ตัว (`move`, `look`, `attack`, `use`),
    momentary 7 ตัว (`jump`, `interact`, `select_slot`, `press_key`, `type_text`,
    `scroll`, `click_at`) — รวม 16 tool ที่โมเดลเห็น
  - Generic ทั้งหมดใช้ `bindings` ของ profile: `forward/back/left/right/jump/sprint/
    attack/use/interact/inventory` → ชื่อปุ่ม หรือ `mouse_left`/`mouse_right`
  - `click_at(x, y, button="left")`: `x, y` เป็นพิกัด 0–1000 ของภาพที่โมเดลเห็น →
    แปลงเป็น client-area ของหน้าต่างเกม; ใช้ได้ในโหมดเมาส์อิสระ (เกมเมนู) และในโหมด
    `captured` เท่าที่ระบบปฏิบัติการอนุญาต (ส่ง absolute move + click)
  - `type_text(text)`: ส่งข้อความแบบ Unicode (สำหรับช่องแชต/ค้นหา) จำกัดความยาว 200 ตัวอักษร
  - `press_key(key)`: raw atomic เฉพาะปุ่มใน `allowed_keys` ของ profile, ไม่มี key combo
  - Minecraft pack (starter, เป็นตัวอย่างการเขียน pack ด้วย): `mc_sprint_forward(seconds?)`
    (= `move(forward, sprint=true)`), `mc_mine(seconds?)` (= `attack` ค้าง) — งานอื่นใช้
    generic tools ประกอบ (ไม่ทำ skill คราฟ/ต่อสู้เฉพาะเกมใน v1)
- **Pack ผู้ใช้**: ไฟล์ `.py` ใน `%LOCALAPPDATA%\AIGamePlayer\packs\` ถูกรันเป็นโค้ด
  ที่เชื่อถือได้ตอนเริ่มแอป (ระบุในเอกสารผู้ใช้); pack เกมในตัวอยู่ใน
  `gameplayer/skills/packs/`

**ลำดับการทำงานของ executor (tick ~16 ms)**

1. ถ้าสถานะไม่ใช่ `RUNNING` → ไม่ส่ง input (ตอนเข้า `PAUSED`/`WAITING_USER`/`IDLE`
   เรียก `release_all()` หนึ่งครั้ง)
2. ตรวจว่าหน้าต่างเกมเป็น foreground (`GetForegroundWindow`) — ถ้าไม่ใช่ →
   `release_all()`, หยุด tick, ส่ง event `focus_lost` → orchestrator เข้า `PAUSED`
   อัตโนมัติพร้อม `pause_reason="focus_lost"` (intent คงอยู่)
3. เดิน generator ของ intent ทุก channel ที่ active + คิว momentary action → รวมเป็น
   ชุด input events ของ tick → ส่งผ่าน InputBackend
4. ครบกำหนด/หยุด → ปิด generator (release ปุ่มของ intent นั้น) + ส่ง event; รับคำสั่ง
   intent ใหม่จากคิวที่ขอบ tick ถัดไป (ถ้าเป็น channel เดิม: ปิดตัวเก่าก่อนเริ่มตัวใหม่)

**ตัวอย่างที่ผู้ใช้จะเห็น** — เป้าหมาย "เดินไปข้างหน้าเรื่อย ๆ จนเจอต้นไม้ แล้วหยุดขุดมัน":
- รอบ 1 (t=0, ภาพยังไม่มีต้นไม้): โมเดลเรียก `move(forward)` → executor กด W ค้าง
  ตัวละครเดินต่อแม้โมเดลกำลังคิดรอบ 2
- รอบ 2 (t≈2 วิ, ภาพใหม่ยังไม่เห็นต้นไม้): โมเดลตอบข้อความ "ยังไม่เห็นต้นไม้ ขอเดินต่อ"
  โดยไม่เรียก tool → `move` ยังทำงานต่อ
- รอบ 3 (t≈4 วิ, เห็นต้นไม้แล้ว): โมเดลเรียก `stop(move)` + `look(dx=-180, dy=0, duration_ms=250)`
  → ตัวละครหยุดทันทีแล้วหันกล้อง; รอบ 4 เรียก `attack(seconds=3)` ...
- ถ้าระหว่างนั้นผู้ใช้คลิกที่แอป → เกมเสียโฟกัส → executor ปล่อย W ทันทีและเข้า `PAUSED`
  (intent `move` ยังอยู่ในรายการ) → กด "เล่นต่อ" → เกมได้โฟกัสคืน → W ถูกกดต่อ

### 5.5 ชั้น Supervisor (Ollama)

- **ไคลเอนต์**: HTTP ตรงไป `POST {ollama_url}/api/chat` (ไม่พึ่ง SDK) — ใช้
  `stream: true` เพื่อยกเลิกคำขอที่ค้างอยู่ได้ทันทีเมื่อ Cancel/พัก (ข้อกำหนด: การยกเลิก
  ต้องตัด execution ภายใน 1 tick + release_all ทันที และคำตอบโมเดลที่ค้างอยู่ต้องถูก
  ยกเลิกการเชื่อมต่อ/ทิ้งภายใน ~1 วินาที)
- **ออปชัน**: `think: false` (ค่าเริ่มต้น, เปิดได้), `options.temperature` (0.2),
  `options.num_ctx` (8192 — ตั้งเองไม่ให้ Ollama ตัด context)
- **ตรวจความสามารถโมเดล**: `POST /api/show` → ต้องมี `vision` และ `tools` ใน
  `capabilities`; ไม่มี → เตือนและกด Start ไม่ได้; ตรวจว่า Ollama ตอบที่ `ollama_url`
  ได้ก่อนเริ่ม
- **รอบการทำงาน (turn)**: จับภาพสด 1 ภาพ → ประกอบ state (เวลา active, ก้าวที่ n,
  intent ที่ active + อายุ/เวลาที่เหลือ, events สะสมตั้งแต่รอบก่อน, คำสั่งเพิ่มจากผู้ใช้)
  → เรียกโมเดล → ได้ข้อความ + tool calls → นำไปใช้ตามลำดับ (control tools จัดการที่
  orchestrator, ที่เหลือส่งเข้า executor) → รอ `cycle_min_delay_ms` (ค่าเริ่มต้น 300)
  → รอบถัดไป; ระหว่างที่รอ/กำลังเรียกโมเดล intent เดิมทำงานต่อเนื่อง
  (latency ของโมเดลเป็นตัวกำหนดจังหวะอยู่แล้ว; ค่า delay กันยิงรัวและให้ action ออกฤทธิ์ก่อนจับภาพ)
- **ผลของ tool call**: สำหรับ intent/action = ผลทันทีที่ executor รับคำสั่ง เช่น
  `{"ok":true,"tool":"move","channel":"move","state":"active","until":"stopped or 15.0s"}`,
  `{"ok":true,"tool":"attack","state":"active","until":"3.0s"}`, `{"ok":true,"tool":"jump"}`;
  **ไม่รอให้ action จบ** — ผลที่ตามมา (`finished`, `expired`, `rejected`) ไปอยู่ใน events
  ของรอบถัดไป; ถ้าคำสั่งถูกปฏิเสธทันที (args ผิด, ปุ่มชนกัน) ตอบ `{"ok":false,"error":...}`
- **control tools**: `finish(summary)` → executor `stop_all()` + release → `DONE` +
  แสดงสรุป; `ask_user(question)` → executor `stop_all()` + release → `WAITING_USER` →
  แสดงคำถาม (คำตอบผู้ใช้เป็นผลของ tool นี้ในรอบถัดไป หลังคืนโฟกัสเกม);
  `stop_all()` → หยุด intent ทั้งหมดแล้วตอบ `{"ok":true}`; `wait(seconds)` → supervisor
  เว้นการเรียกโมเดลตามเวลา (นาฬิกา active ยังเดิน, ยกเลิกได้ทันที; intent เดิมทำงานต่อ)
- **รูปแบบข้อความ (messages)**
  - `system`: บทบาท = ผู้ควบคุมเกมผ่าน intent ที่คงอยู่ อธิบายความหมาย: intent ที่ไม่ระบุ
    เวลาจะทำงานต่อเนื่องระหว่างที่คุณคิด ภาพใหม่จะมาถึงทุกครั้งที่คุณตอบ; ทุกครั้งให้
    ตัดสินใจจากภาพล่าสุด — ถ้า intent เดิมยังถูกต้อง **ไม่ต้องสั่งซ้ำ**; สั่งเปลี่ยน/ทับ/หยุด
    เมื่อสถานการณ์เปลี่ยน; `look` คือการขยับเมาส์ relative (ในเกมมุมมองบุคคลที่หนึ่ง =
    หันกล้อง), `dx>0` หันขวา, `dy>0` ก้มลง; `click_at` ใช้พิกัด 0–1000 ของภาพ;
    `seconds`/`duration_ms` = ระยะเวลาที่ทำ; กฎ: ทำทีละเป้าหมายย่อย, ใช้ intent ที่ค้าง
    ต่อเนื่องให้เป็น (เดิน/โจมตีค้าง) แล้วปล่อยให้มันทำงานระหว่างคุณคิด, ก้าวสั้น ๆ
    ไม่เกิน ~5 วิ ต่อการสั่งหนึ่งครั้ง (ยกเว้นเดินทางไกลที่ไม่มีอะไรเปลี่ยน), เรียก
    `stop_all`/เปลี่ยน intent เมื่อจะหยุดทำ, เรียก `finish` เมื่อเป้าหมายสำเร็จหรือ
    พิสูจน์แล้วว่าทำไม่ได้, เรียก `ask_user` เมื่อติดขัด/ไม่แน่ใจ, ถ้าไม่ต้องการเปลี่ยน
    อะไรให้ตอบข้อความสั้น ๆ พร้อมเหตุผล (ไม่ต้องเรียก tool), ห้ามออกนอกหน้าต่างเกม
    (ไม่กด Win/Alt), เขียนเหตุผลสั้น ๆ เป็นภาษาเดียวกับเป้าหมาย;
    `system_prompt_extra` จาก profile ต่อท้าย
  - `user` แรก: เป้าหมาย + ข้อมูล profile (ชื่อเกม, mapping ปุ่ม/ปุ่มเมาส์ที่ใช้ได้) + ภาพ
  - แต่ละรอบ: assistant (ข้อความ + tool calls) → tool results → `user`: ภาพใหม่ +
    ข้อความ state (`t=00:42 active=00:30 step=7`, `active intents: move(forward) [3.2s,
    cap 15s]`, `events: look finished`, คำสั่งเพิ่มจากผู้ใช้ถ้ามี)
  - **ประวัติ**: เก็บข้อความล้วนของ `history_steps` ก้าวล่าสุด (ค่าเริ่มต้น 8) + ภาพเฉพาะ
    ข้อความ user ล่าสุด (และก่อนหน้าได้ถึง `image_history` = 1) + เป้าหมายแรก; ตัดข้อความ
    เก่ากว่าออกไม่ให้ชน num_ctx; tool results เก่าถูกย่อเป็นข้อความสั้น
- **การจัดการคำตอบ**: parse `message.tool_calls`; ข้อความล้วนไม่มี tool call = "ไม่เปลี่ยน
  อะไร" (ยอมรับได้ ปกติ); ถ้าเกิดติดกัน 3 รอบ → พักงานพร้อมข้อความ "โมเดลไม่สั่งการต่อ";
  tool ที่ไม่รู้จัก/args ผิด schema → ตอบ `{"ok":false,"error":...}` กลับให้โมเดลแก้เอง;
  ผิดติดกัน 3 รอบ → พักงาน; tool calls เกิน `max_actions_per_turn` (4) → ตัดส่วนเกินและ
  ตอบ error กลับ
- **ภาพที่ส่ง**: จับภาพ client area ของหน้าต่างเกม → ย่อด้านยาวสุดเป็น `image_width`
  (ค่าเริ่มต้น 1024, ช่วง 512–1536) → JPEG q=80 → overlay เส้นตาราง 10×10 พร้อมป้ายพิกัด
  0–1000 ที่ขอบ (เปิด/ปิดได้, ค่าเริ่มต้นเปิด) → base64; เก็บภาพ processed ต่อก้าวลง
  `runs/<ts>/frames/step_XXXX.jpg`; ภาพ preview ใน GUI = ภาพ processed แบบเดียวกัน
- **การส่งคำสั่งเพิ่มจากผู้ใช้**: เข้าคิว; แนบเข้ากับข้อความ user ของรอบถัดไป (ระหว่าง
  `RUNNING` รอบถัดไปจะมาถึงเองภายในไม่กี่วิ; ระหว่าง `WAITING_USER` ถือเป็นคำตอบของ
  `ask_user` ทันที)
- **latency**: บันทึกเวลา capture / model (จาก response `total_duration` และเวลาจริง) /
  การรัน intent ต่อก้าว; แสดงใน log และสรุปตอนจบ

### 5.6 Capture

- เลือกหน้าต่างเกมจากรายการ top-level windows ที่มองเห็น (ชื่อเรื่อง + process name)
  profile ผูกด้วย process name/title pattern; หา HWND ใหม่ทุกครั้งที่เริ่มงาน
- Backend หลัก: Windows Graphics Capture (`windows-capture`) แบบจับรายหน้าต่าง —
  จับภาพ client area เฉพาะเนื้อหาหน้าต่างเกม ไม่ติดหน้าต่างแอปที่ปักหมุดทับอยู่
- Backend สำรอง/fallback: `mss` จับบริเวณ client rect ของหน้าต่าง (ใช้เมื่อ WGC ใช้
  ไม่ได้) — กรณีนี้ GUI ที่อยู่บนสุดจะติดเข้าไปในภาพ: แสดงคำเตือนและแนะนำให้ย่อ/ย้าย
  หน้าต่างแอปหรือปิด always-on-top; ถ้า client rect อยู่นอกจอ/หน้าต่างย่อ → error
- อินเทอร์เฟซ: ขอภาพล่าสุด (`grab() -> Frame(image, timestamp, client_rect)`) และ
  preview ใน GUI (ค่าเริ่มต้น 5 fps, ย่อขนาด); WGC ที่เป็น callback ต้องใช้ภาพล่าสุดจาก
  เธรดของมัน ไม่เรียกพร้อมกันหลายเธรด

### 5.7 Input backend

- `SendInput` ผ่าน ctypes: คีย์บอร์ดส่งแบบ **scancode** (`KEYEVENTF_SCANCODE`, ธง
  extended ตามปุ่ม) เพื่อให้เกมที่ใช้ DirectInput/raw input รับได้; เมาส์ relative
  (`MOUSEEVENTF_MOVE`), absolute (`MOUSEEVENTF_ABSOLUTE|MOUSEEVENTF_MOVE` mapped เป็น
  0–65535 ของ virtual screen), ปุ่มซ้าย/ขวา/กลาง down/up, wheel; `type_text` ใช้
  `KEYEVENTF_UNICODE`
- ติดตามชุดปุ่ม/ปุ่มเมาส์ที่กดค้าง (`pressed` set) — `release_all()` ปล่อยทุกอย่างที่ค้าง
  เรียกทุกครั้งที่เข้า `PAUSED`/`WAITING_USER`/`IDLE`, intent ถูกปิด/แทนที่, error,
  ตอนปิดแอป, และใน `atexit`
- **Foreground invariant**: executor ตรวจ `GetForegroundWindow()` ทุก tick ที่จะส่ง
  input; ถ้าไม่ใช่หน้าต่างเกม → ไม่ส่ง input ใด ๆ, `release_all()`, หยุด intent ที่ยัง
  active ไว้ (คงสถานะ) และแจ้ง orchestrator เข้า `PAUSED (focus_lost)` — ไม่ยิง input
  ไปหน้าต่างอื่นเด็ดขาด; ตอน Resume ผู้ใช้กดปุ่มในแอป → แอปเรียก `SetForegroundWindow`
  หน้าต่างเกม + รอจนยืนยันว่าโฟกัสอยู่ที่เกม (ลองซ้ำไม่เกิน ~1 วิ) → ไม่สำเร็จ → อยู่ใน
  `PAUSED` ต่อพร้อมข้อความ "คืนโฟกัสให้เกมไม่สำเร็จ"
- **ผลต่อผู้ใช้บนจอเดียว**: การดูเฉย ๆ ไม่กระทบเกม; การคลิกที่หน้าต่างแอประหว่าง
  `RUNNING` ทำให้โฟกัสย้ายจากเกม → เข้า `PAUSED (focus_lost)` อัตโนมัติทันทีพร้อม
  แบนเนอร์ "เกมหยุดชั่วคราวเพราะคุณสลับมาที่แอป — กด เล่นต่อ หรือ ยกเลิก"; ปุ่ม "เล่นต่อ"
  และ "ยกเลิก" ใช้ได้ในสถานะ `PAUSED`; F9 ใช้ได้ทุกเมื่อโดยไม่ต้องคลิกแอป
- `look(dx, dy, duration_ms)`: แบ่งระยะทางเป็นชุดย่อยต่อ tick (เช่น ~12 ก้าว) เพื่อให้
  กล้องหันเนียน; ค่า dx, dy เป็น pixel เมาส์ดิบของ Windows
- `DryRunInputBackend`: บันทึก action ลง timeline แทนการส่งจริง (ใช้ทดสอบและโหมด
  "ซ้อม" ใน GUI)

### 5.8 ความปลอดภัย, Cancel, Hotkey, ขีดจำกัด

- **Cancel** (ปุ่มใน GUI, และ F9): `stop_all()` → executor ปล่อยทุกปุ่มภายใน 1 tick →
  supervisor ยกเลิก HTTP ที่ค้าง/ทิ้งคำตอบ → กลับ `IDLE` พร้อมเหตุผล "ยกเลิกโดยผู้ใช้";
  ล้างคิวคำสั่งเพิ่ม; เก็บ run log ไว้ดูย้อนหลัง (Cancel ใช้ได้ทั้ง `RUNNING`, `PAUSED`,
  `WAITING_USER`)
- **F9 (ค่าเริ่มต้น, เปลี่ยนได้)**: global hotkey ผ่าน `WH_KEYBOARD_LL` hook ในเธรดตัวเอง;
  ทำงานเฉพาะตอนมีงาน (`RUNNING`/`PAUSED`/`WAITING_USER`); เมื่อทำงานจะกลืนปุ่มไม่ให้
  เกมได้รับ; เปลี่ยนปุ่ม/ปิดได้ในหน้า "ความปลอดภัย" (ถ้าปิด ต้องมีคำเตือนชัดเจน)
- **Pause/Resume**: พักที่ขอบ tick ถัดไป → release_all, intent คงอยู่, คำตอบโมเดลที่ค้าง
  ถูกทิ้ง (ไม่นับเป็นก้าว); Resume → ตรวจ/คืนโฟกัสเกม → tick กลับมาทำงานโดย intent เดิม
  ทำงานต่อจากสภาพเดิม (intent แบบมีเวลานับเวลาที่เหลือเฉพาะตอน active)
- **นาฬิกา**: เวลางาน (`max_job_minutes`) และนาฬิกาของ intent เดินเฉพาะตอน `RUNNING`
  เท่านั้น; ระหว่าง `PAUSED`/`WAITING_USER` หยุดนับ
- **ขีดจำกัด** (ค่าเริ่มต้น, แก้ได้): `max_steps` 300 (จำนวนรอบโมเดล),
  `max_job_minutes` 30 (เวลา active), `intent_max_seconds` 15 (เพดาน intent ที่ค้าง),
  `look_max_ms` 5000, `wait_max_seconds` 30, `cycle_min_delay_ms` 300,
  `max_actions_per_turn` 4, `allowed_keys` = ตัวอักษร a–z, 0–9, space, shift, ctrl,
  tab, enter, backspace, esc, ปุ่มลูกศร, ปุ่มตัวเลข; **ห้าม Win, Alt, PrintScreen, F9**
  และไม่รองรับ key combo หลายปุ่มพร้อมกันใน raw tool (กัน Alt+F4/Alt+Tab/Win+L)
- ปิดหน้าต่างแอประหว่างมีงาน → ยกเลิกงาน + release_all ก่อนปิดจริง
- ปุ่ม Start ต้องยืนยันเมื่อ profile เปิด raw tools หรือเป็นโปรไฟล์เกม online (ข้อความ
  เตือนเรื่อง anti-cheat สั้น ๆ ครั้งแรกต่อ profile)

### 5.9 Profiles & config

- `config.json` (global): `ollama_url`, `model`, `think`, `temperature`, `num_ctx`,
  `image_width`, `jpeg_quality`, `grid_overlay`, `history_steps`, `image_history`,
  `max_steps`, `max_job_minutes`, `intent_max_seconds`, `look_max_ms`,
  `wait_max_seconds`, `cycle_min_delay_ms`, `max_actions_per_turn`, `allowed_keys`,
  `stop_hotkey`, `stop_hotkey_enabled`, `preview_fps`, `dry_run`, `runs_to_keep` (20),
  `always_on_top` (true), `compact_mode` (false), `window_geometry`
- `profiles/<id>.json`: `id`, `name`, `window_match` (process name และ/หรือ title
  pattern), `packs` (รายชื่อ pack ที่เปิด: `generic` + pack เกม + user packs),
  `bindings`, `cursor_mode`, `system_prompt_extra`, `online_risk` (true → ต้องยืนยัน
  ก่อนเริ่ม), `overrides` ของ global config บางตัว
- มี profile ในตัว: `generic` (ค่าเริ่มต้น) และ `minecraft` (process `javaw.exe`,
  pack `minecraft`, bindings ปุ่มเริ่มต้นของเกม, prompt เสริมเรื่องการควบคุม)
- GUI สร้าง/ทำสำเนา/แก้/ลบ profile ได้ และบันทึกอัตโนมัติ; เลือก profile แนะนำจาก
  process ของหน้าต่างที่เลือก
- Run log: `runs/<timestamp>/run.jsonl` (event: start, turn, frame, model_text,
  tool_call, tool_result, intent_event, user_instruction, state_change, cancel,
  finish; พร้อมเวลา/ latency) + `frames/step_XXXX.jpg` + `summary.json`; เก็บ
  `runs_to_keep` ชุดล่าสุด ลบเก่าอัตโนมัติ; ในแอปมีปุ่ม "เปิดโฟลเดอร์รันล่าสุด" และ
  "เปิดโฟลเดอร์ runs"

### 5.10 GUI (PySide6, ธีมมืด, ภาษาไทย)

หน้าต่างหลัก ~1280×800 ปรับขนาดได้; ตั้ง `WindowStaysOnTopHint` ตาม `always_on_top`
(ค่าเริ่มต้นเปิด) — มีปุ่มปักหมุดบนแถบบน:

```
┌─────────────────────────────────────────────────────────────────────────────────────────┐
│ [Profile: minecraft ▾][หน้าต่างเกม: Minecraft 1.21 — javaw.exe ▾][โมเดล: qwen3.5:4b ▾] │
│ [📌 อยู่บนสุด] [โหมดย่อ]      สถานะ: ● RUNNING ⟳ กำลังคิด…  ⏱ 00:42  ก้าว 7/300  Ollama ✓ │
├───────────────────────────────┬─────────────────────────────────────┬───────────────────┤
│ ตั้งค่า (แท็บ)                 │ ภาพที่ AI เห็น (preview สด)          │ กำลังทำอยู่         │
│ [เกม & หน้าต่าง] [โมเดล]       │  ┌─────────────────────────────┐   │ ▶ move(forward)    │
│ [ความปลอดภัย] [ขั้นสูง]        │  │ ภาพเกม + ตารางพิกัด 0–1000   │   │   3.2 วิ / เพดาน 15 │
│                               │  └─────────────────────────────┘   │ ⚔ attack()  1.1 วิ  │
│  (ฟอร์มค่าตามแท็บ)             │  ล่าสุด: look(dx=-180, dy=0)        │ ─────────────────  │
│                               │  เป้าหมาย: [_______________________]│ บันทึกแต่ละก้าว    │
│                               │  [ เริ่ม ] [ พัก ] [ ยกเลิก ]        │ #7 00:42 look   ✓  │
│                               │  คำสั่งเพิ่ม: [____________] [ส่ง]  │ #6 00:39 move   ✓  │
│                               │                                     │ #5 ...             │
├───────────────────────────────┴─────────────────────────────────────┴───────────────────┤
│ F9 = หยุดฉุกเฉิน  |  คลิกที่แอประหว่างเล่น = เกมหยุดชั่วคราวอัตโนมัติ                     │
└─────────────────────────────────────────────────────────────────────────────────────────┘
```

- แถบบน: เลือก profile / หน้าต่างเกม (dropdown + ปุ่มรีเฟรช) / โมเดล; ปุ่ม 📌 อยู่บนสุด
  (toggle, บันทึกถาวร); ปุ่ม "โหมดย่อ"; ป้ายสถานะ (IDLE / RUNNING + "กำลังคิด…" เมื่อ
  `model_busy` / WAITING_USER / PAUSED + เหตุผล / DONE), เวลา active, จำนวนก้าว, สถานะ Ollama
- แท็บตั้งค่า: "เกม & หน้าต่าง" (profile, window match, packs, bindings, cursor mode,
  prompt เสริม), "โมเดล" (url, model, think, temperature, num_ctx, image width,
  quality, grid overlay, history), "ความปลอดภัย" (limits, hotkey, allowed keys, dry-run,
  always on top), "ขั้นสูง" (JSON ของ profile)
- กลาง: preview ภาพ processed; ปุ่ม เริ่ม (disabled ถ้าไม่มีเป้าหมาย/หน้าต่าง/โมเดลผ่าน),
  พัก/เล่นต่อ (ปุ่มเดียวสลับ), ยกเลิก (แดง, enabled ตอนมีงาน); ช่องเป้าหมาย (locked
  ระหว่างงาน); ช่อง "คำสั่งเพิ่ม" + ปุ่มส่ง (เป็น "ตอบ" เมื่อสถานะ WAITING_USER และ
  โชว์คำถามของโมเดลเด่น ๆ)
- ขวา: "กำลังทำอยู่" = chips ของ intent ที่ active ในแต่ละ channel พร้อมอายุและเพดาน
  (อัปเดตสด ๆ) + event ล่าสุด; ถัดมาเป็น step log เลื่อนดูได้ คลิกก้าวแล้วโชว์ภาพกับ
  ข้อความโมเดลของก้าวนั้น; ด้านบนสุดของคอลัมน์แสดงข้อความล่าสุดของโมเดล
- **โหมดย่อ (Compact)**: หน้าต่างเล็ก (~420×340, ปรับขนาดได้, อยู่บนสุดเสมอ): preview
  ขนาดย่อ, ป้ายสถานะ + เวลา, chips ของ intent, action ล่าสุด, ข้อความโมเดล 1–2 บรรทัด,
  ปุ่ม [พัก/เล่นต่อ] [ยกเลิก], ปุ่มขยายกลับ; สลับโหมดแล้วจำ geometry แยกกัน
- แบนเนอร์สถานะพิเศษ: นับถอยหลังก่อนเริ่ม, "เกมหยุดชั่วคราวเพราะคุณสลับมาที่แอป — กด
  เล่นต่อ หรือ ยกเลิก", "คืนโฟกัสให้เกมไม่สำเร็จ", "ยกเลิกแล้ว", สรุปตอนจบ, คำเตือนเมื่อ
  fallback เป็น mss ขณะ GUI อยู่บนสุด
- ปิดหน้าต่างตอนมีงาน → ถามยืนยัน

### 5.11 การจัดการข้อผิดพลาด

| เหตุการณ์ | การตอบสนอง |
|---|---|
| Ollama ต่อไม่ได้ / ไม่มีโมเดล | Start disabled + ข้อความ + ปุ่มลองใหม่ |
| โมเดลไม่มี vision/tools | เตือนถาวรข้างชื่อโมเดล, Start disabled |
| โมเดลตอบแต่ข้อความ ไม่มี tool call | ปกติ = ไม่เปลี่ยนอะไร, intent เดิมทำงานต่อ, วนรอบถัดไป; ติดกัน 3 รอบ → พักงานพร้อมข้อความ |
| tool ไม่รู้จัก / args ผิด schema / ปุ่มชนกัน | ตอบ `{"ok":false,"error"}` ให้โมเดล; ติดกัน 3 ครั้ง → พักงาน |
| intent generator raise exception | release ปุ่มของ intent นั้น, ส่ง event `rejected` ให้โมเดล; ติดกัน 3 ครั้ง → พักงาน |
| intent หมดเพดานเวลา | ปิด intent + event `expired` ในรอบถัดไป |
| หน้าต่างเกมถูกปิดระหว่างงาน | `stop_all` + ยกเลิกงาน + ข้อความชัดเจน |
| จับภาพไม่ได้ (ย่อ/บัง/Exclusive) | ลอง 3 ครั้งห่างกัน ~300 ms → `PAUSED` พร้อมบอกสาเหตุ |
| หลุดโฟกัสระหว่างเล่น (คลิกแอป/alt-tab) | `release_all` ทันที + `PAUSED (focus_lost)`, intent คงอยู่, แบนเนอร์ + ปุ่มเล่นต่อ |
| พักระหว่างรอคำตอบโมเดล | ทิ้งคำตอบที่ค้าง (abort stream), ไม่นับก้าว; Resume → จับภาพใหม่ + เรียกโมเดลใหม่ |
| HTTP timeout ต่อรอบโมเดล | timeout 60 วิ (ตั้งได้) → นับเป็น error 1 ครั้ง, ลองใหม่; ติดกัน 3 → พักงาน |
| แอปถูกปิด/แครช | ยกเลิกงานก่อนปิด + release_all ใน `atexit` และ `finally` ทุกชั้น |

### 5.12 การทดสอบ และ เกณฑ์ยอมรับ

- **Unit (ไม่ต้องมีเกม)**: intent/action ทุกตัวบน fake input backend (ตรวจ timeline
  ของ down/up/ระยะเวลา), intent ค้างทำงานต่อเนื่องขณะ supervisor ถูกบล็อก (จำลองโมเดล
  ช้า), การแทนที่ intent บน channel เดิมปล่อยปุ่มเก่าก่อนเริ่มตัวใหม่, การซ้อนหลาย
  channel พร้อมกัน (move+attack+look ใน timeline เดียว), `stop`/`stop_all`, การหมดเพดาน
  `intent_max_seconds` → event `expired`, `look` แบ่งก้าวต่อ tick, momentary ชนกับปุ่มที่
  channel ถือ → rejected, การ clamp ค่า, การยกเลิกกลาง intent ภายใน 1 tick,
  release_all invariant, แปลงพิกัด 0–1000 ↔ client rect, key binding mapping,
  allowed_keys, prompt/history builder (ตัดประวัติ, จำนวนภาพ, ใส่ active intents/events),
  parse คำตอบ Ollama (tool calls, args ผิด, ข้อความล้วน), profile/config load-save,
  schema validation, การลบ run เก่า
- **Integration (ไม่ต้องมีเกม/Ollama จริง)**: fake Ollama HTTP server (คืน tool_calls
  ตามสคริปต์ + หน่วงเวลาได้) + DryRunInputBackend + ภาพสังเคราะห์ → ทดสอบลำดับรอบแบบ
  ต่อเนื่อง (intent ทำงานระหว่างที่ server หน่วง), ยกเลิกระหว่างรอโมเดล (stream),
  ยกเลิกระหว่าง intent ทำงาน, `ask_user` ไป-กลับ (stop_all + เวลาหยุดเดิน),
  `finish` (stop_all + สรุป), `wait`, ชนขีดจำกัดก้าว/เวลา (ไม่นับเวลา PAUSED),
  คำสั่งเพิ่มระหว่างเล่น, พัก/เล่นต่อแล้ว intent ทำงานต่อ, จำลองโฟกัสหลุด → PAUSED
  (focus_lost) + ปล่อยปุ่ม + resume แล้วปุ่มกลับมากดต่อ (ผ่าน fake foreground checker)
- **Manual smoke บนเครื่องจริง**: (1) จับภาพหน้าต่าง benign (Notepad) + `type_text`
  ลงไปจริง (2) จับภาพหน้าต่าง Minecraft + dry-run (3) ตรวจว่า GUI แบบ always-on-top
  ไม่ติดในภาพที่จับด้วย WGC (4) รันจริงใน Minecraft ด้วยเป้าหมายสั้น ๆ เช่น
  "เดินหน้าไปเรื่อย ๆ จนครบ 3 วิ แล้วหยุด" และ "เดินหน้าแล้วกระโดดหนึ่งครั้ง"
- **เกณฑ์ยอมรับ v1**: ผู้ใช้เลือกหน้าต่าง Minecraft, พิมพ์เป้าหมาย, กดเริ่ม แล้วเห็น
  แอปเล่นจนเรียก `finish` หรือจนผู้ใช้พอใจ; ระหว่างที่โมเดลกำลังคิดอยู่ ตัวละครยัง
  ทำ intent ที่ค้างอยู่ต่อเนื่อง (เห็นได้จาก timeline/log); กด Cancel/F9 แล้วทุกปุ่มถูก
  ปล่อยภายในเวลาที่รับรู้ได้ว่าทันที และสถานะกลับ IDLE; คลิกที่แอประหว่างเล่นแล้วเกม
  หยุดชั่วคราว + ปล่อยปุ่ม + กดเล่นต่อแล้วทำงานต่อได้; GUI อยู่บนสุด فوقเกมได้และโหมดย่อ
  ใช้งานได้; ไม่มี input ไปหน้าต่างอื่น; รัน log และภาพย้อนหลังดูได้จากโฟลเดอร์ `runs/`

### 5.13 สิ่งที่ตัดสินใจไว้แล้ว (เป็น call ของผู้ออกแบบ ไม่ต้องถามซ้ำ)

- สแต็ก: Python 3.11 + PySide6 + `windows-capture` (หลัก) / `mss` (สำรอง) + Pillow +
  HTTP Client ตรง (`httpx` หรือเทียบเท่า) + pytest; แพ็กเกจเป็น PyInstaller ทีหลัง
  (ไม่ใช่ v1)
- GUI ภาษาไทย, prompt ระบบเป็นภาษาอังกฤษ, ธีมมืด
- แบบการทำงาน: **ต่อเนื่อง** — intent คงอยู่ข้ามรอบโมเดล, 4 channel (`move`, `look`,
  `attack`, `use`) + momentary 7 ตัว, control tools 4 ตัว (`finish`, `ask_user`,
  `stop_all`, `wait`) + executor tool `stop(channel)`
- intent ที่ค้างทุกรายการมีเพดาน `intent_max_seconds` 15 วิ; `look` เป็นการกวาดที่มีเวลา;
  ไม่มี `turn` แบบต่อเนื่องไม่จำกัด (สั่ง `look` ใหม่ทับได้)
- จอเดียว: always-on-top เป็นการตั้งค่าของหน้าต่างหลัก (ค่าเริ่มต้นเปิด) + โหมดย่อ;
  ไม่ทำ overlay แยก; การดูเฉย ๆ ไม่หยุดเกม; การคลิกที่แอประหว่างเล่น = `PAUSED
  (focus_lost)` อัตโนมัติ + ปล่อยปุ่มทันที + ปุ่ม "เล่นต่อ" เป็นตัวคืนโฟกัสเกม
- นาฬิกางาน/นาฬิกา intent เดินเฉพาะตอน `RUNNING`; `WAITING_USER` และ `PAUSED` ไม่นับ
- `ask_user` และ `finish` หยุด intent ทั้งหมดก่อน; การพักระหว่างรอโมเดลทิ้งคำตอบที่ค้าง
  และไม่นับก้าว
- v1 ไม่ตรวจจับการขยับเมาส์/คีย์บอร์ดจริงของผู้ใช้ (มีแค่คำเตือนในนับถอยหลัง)
- ประวัติการเล่นย้อนหลัง: ดูจากไฟล์ใน `runs/` ผ่านปุ่มเปิดโฟลเดอร์ในแอป (ไม่มีหน้าดู
  ประวัติในแอป)
- profile ในตัว: `generic`, `minecraft`; ไม่มี profile เกมอื่นใน v1 (ผู้ใช้สร้างเองได้)
- dry-run mode อยู่ใน GUI; `look` เป็น relative mouse pixels; `click_at` ใช้พิกัด
  0–1000 ของภาพที่ย่อแล้ว; ไม่ทำ skill คราฟ/ต่อสู้เฉพาะเกมใน v1

### 5.14 สิ่งที่เหลือให้ผู้สร้างตัดสิน

- โครงสร้างโมดูล/ชื่อไฟล์ภายใน package, ชนิด lock/queue ที่ใช้ประสานงานเธรด
  (supervisor ↔ executor ↔ GUI) และวิธีส่ง intent ใหม่เข้าที่ขอบ tick
- รายละเอียดวิธีใช้ WGC callback และการแชร์ภาพล่าสุดระหว่างเธรด
- การเลือกใช้ `httpx` หรือ `requests` และวิธี abort stream
- การออกแบบธีม/สไตล์ของ Qt, การจัด widget ในแต่ละแท็บ, ขนาดเริ่มต้นของโหมดย่อ
- วิธีเก็บ/คืน geometry ของหน้าต่างปกติกับโหมดย่อ
- ค่า default ยิบย่อยที่ไม่ได้ระบุ (เช่น ความยาวก้าวของ `look` ต่อ tick, ความถี่ในการ
  อัปเดต chips) ภายในช่วงที่สมเหตุสมผล

## 6. ความเสี่ยง และข้อจำกัดที่รู้ตัว

- **Anti-cheat/เกม online**: อาจถูกบล็อก input หรือถูกแบนบัญชี; แอปไม่หลบเลี่ยง
- **ความเร็ว**: VLM 4B ยังใช้เวลา 1–3 วิต่อรอบ — intent ที่ค้างอยู่ช่วยให้ตัวละครไม่หยุด
  นิ่งระหว่างโมเดลคิด แต่การ "เห็นแล้วตอบทันที" (เช่น หลบการโจมตีในเกมต่อสู้) ยังช้ากว่า
  คนอยู่ดี; เกมที่ต้องเล็งเป้าหมายที่ขยับเร็วอาจทำได้ไม่ดี
- **ความแม่นของพิกัด**: โมเดล 4B อาจกะตำแหน่งคลิกไม่แม่น → grid overlay ช่วยได้ระดับหนึ่ง
- **Exclusive fullscreen / หน้าต่างย่อ / เกมสิทธิ์ admin สูงกว่า**: จับภาพหรือส่ง input
  ไม่ได้ — แสดงข้อความบอกเหตุผล
- **หน้าต่างแอปทับเกมบางส่วนบนจอเดียว**: ถ้าใช้ WGC ไม่มีผลต่อภาพที่ AI เห็น; ถ้า fallback
  เป็น mss จะมีผล (แจ้งเตือน)
- **โมเดล vision+tools ในเครื่องอื่น**: แอปตรวจ capability และแจ้งเตือน ไม่รับประกัน
  ทุกโมเดลจะเรียก tool เก่งเท่ากัน
