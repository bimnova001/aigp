"""RunStore / RunWriter tests: JSONL logs, frames, summary, pruning."""
from __future__ import annotations

import json
import time
from pathlib import Path

from gameplayer.store import RunStore, RunWriter


def test_start_run_creates_dir_jsonl_and_frame_and_summary(tmp_path: Path):
    store = RunStore(tmp_path / "runs", keep=5)
    w = store.start_run({"goal": "test goal", "profile": "generic", "model": "m"})
    assert isinstance(w, RunWriter)
    assert w.dir.parent == tmp_path / "runs"
    assert w.dir.name[:8].isdigit()
    w.log({"event": "tool", "name": "move"})
    w.log({"event": "finish", "t": 123.5})
    frame = w.save_frame(1, b"\xff\xd8abc")
    assert frame == w.dir / "frames" / "step_0001.jpg"
    assert frame.read_bytes() == b"\xff\xd8abc"
    w.write_summary({"status": "finished", "steps": 1})
    lines = (w.dir / "run.jsonl").read_text(encoding="utf-8").strip().splitlines()
    records = [json.loads(line) for line in lines]
    assert len(records) == 3
    assert records[0]["event"] == "start" and records[0]["goal"] == "test goal"
    assert all("t" in r for r in records)
    assert records[2]["t"] == 123.5
    summary = json.loads((w.dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["status"] == "finished" and summary["steps"] == 1
    w.close()


def test_prune_keeps_newest_n(tmp_path: Path):
    base = tmp_path / "runs"
    store = RunStore(base, keep=3)
    names = ["20200101-000001", "20200101-000002", "20200101-000003", "20200101-000004", "20200101-000005"]
    for name in names:
        d = base / name
        d.mkdir(parents=True)
        (d / "run.jsonl").write_text("{}\n", encoding="utf-8")
    # non-run directories and files are left alone
    (base / "notes").mkdir()
    (base / "random.txt").write_text("x", encoding="utf-8")
    store.prune()
    remaining = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name[0].isdigit())
    assert remaining == names[-3:]
    assert (base / "notes").exists() and (base / "random.txt").exists()
    # start_run prunes as well
    offline = RunStore(base, keep=3)
    w = offline.start_run({"goal": "g"})
    w.close()
    runs = sorted(p.name for p in base.iterdir() if p.is_dir() and p.name[0].isdigit())
    assert len(runs) == 3
    assert w.dir.name in runs
    assert runs == [names[-2], names[-1], w.dir.name]  # two oldest pruned


def test_same_second_collision_gets_suffix(tmp_path: Path, monkeypatch):
    import gameplayer.store as store_mod

    monkeypatch.setattr(store_mod.time, "strftime", lambda fmt, *a: "20261217-120000")
    store = RunStore(tmp_path / "runs", keep=10)
    w1 = store.start_run({"goal": "a"})
    w2 = store.start_run({"goal": "b"})
    w3 = store.start_run({"goal": "c"})
    assert w1.dir.name == "20261217-120000"
    assert w2.dir.name == "20261217-120000-2"
    assert w3.dir.name == "20261217-120000-3"
    assert w1.dir != w2.dir != w3.dir
    for w in (w1, w2, w3):
        w.close()
    assert len(store.list_runs()) == 3
    assert store.latest_dir() == w3.dir


def test_latest_dir_and_list_runs_order(tmp_path: Path):
    base = tmp_path / "runs"
    store = RunStore(base, keep=10)
    assert store.latest_dir() is None
    assert store.list_runs() == []
    for name in ["20260101-000001", "20260102-000001", "20260101-120000"]:
        (base / name).mkdir(parents=True)
    runs = store.list_runs()
    assert [p.name for p in runs] == ["20260102-000001", "20260101-120000", "20260101-000001"]
    assert store.latest_dir().name == "20260102-000001"
    # keep=0 prunes everything
    RunStore(base, keep=0).prune()
    assert store.list_runs() == []
