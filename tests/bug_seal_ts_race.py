"""失败测丙（争用红）：两路抢「封条时刻修锁」—— 争用落败方只记争用事件。

并发位：封条时刻修锁（sample:{id}-seal）。
钉死口径：争用段与取舍段分栏；落败方只落 lock_events.action='contend' 争用事件，
正式成功位（sample_seals / change_history / audit_logs）禁写。
对打双会话挂点名：duel_bug_seal_ts。
缺陷：封样封条漏时刻埋雷（oreassay-bugfix-01）。
"""
from __future__ import annotations

import os
import threading
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB_FILE = ROOT / "data" / "test_seal_ts_race.db"
if DB_FILE.exists():
    DB_FILE.unlink()

from app import app  # noqa: E402


@pytest.fixture(scope="module")
def client():
    # 每篇红测独占库：只切本库、不做全局还原，避免覆盖其它模块导入期路径。
    dbmod.DB_PATH = DB_FILE
    if DB_FILE.exists():
        DB_FILE.unlink()
    dbmod.init_db()
    with TestClient(app) as c:
        yield c


def _h(client, user, password):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _new_draft_sample(client, h):
    lot = client.post(
        "/api/lots",
        headers=h,
        json={
            "code": f"LOT-RACE-{int(time.time() * 1000) % 10_000_000}-{os.urandom(1).hex()}",
            "mine_id": 1,
            "ore_kind": "铜矿",
            "gross_tonnes": 300,
        },
    ).json()
    return client.post(
        "/api/samples",
        headers=h,
        json={
            "code": f"SMP-RACE-{int(time.time() * 1000) % 10_000_000}-{os.urandom(2).hex()}",
            "lot_id": lot["id"],
            "weight_kg": 2.0,
        },
    ).json()


def test_seal_lock_loser_only_records_contention(client):
    """持锁方封样成功；落败方 409 且只记 contend 争用事件，正式位零写。"""
    h_assayer = _h(client, "assayer", "assay123")
    h_admin = _h(client, "admin", "admin123")
    sample = _new_draft_sample(client, h_assayer)
    key = f"sample:{sample['id']}-seal"

    ok = client.post(
        "/api/locks/acquire",
        headers=h_assayer,
        json={"resource_key": key, "reason": "封条时刻修锁预占"},
    )
    assert ok.status_code == 200, ok.text

    # 落败方：admin 抢同一把封条时刻修锁
    r_loser = client.post(f"/api/samples/{sample['id']}/seal", headers=h_admin)
    assert r_loser.status_code == 409, r_loser.text

    with dbmod.connect() as conn:
        row = conn.execute(
            "SELECT status, sealed_at, sealed_by FROM sample_seals WHERE id=?",
            (sample["id"],),
        ).fetchone()
        assert row["status"] == "draft", "落败方不得改正式态"
        assert row["sealed_at"] is None and row["sealed_by"] is None

        contend = conn.execute(
            "SELECT * FROM lock_events WHERE resource_key=? AND action='contend' ORDER BY id DESC",
            (key,),
        ).fetchall()
        assert contend, "落败方须只记争用事件"
        assert contend[0]["holder"] == "admin"

        sealed_changes = conn.execute(
            "SELECT COUNT(*) c FROM change_history WHERE entity_type='sample_seals' "
            "AND entity_id=? AND new_value='sealed'",
            (sample["id"],),
        ).fetchone()["c"]
        assert sealed_changes == 0, "落败方禁写沿革正式位"
        seal_audits = conn.execute(
            "SELECT COUNT(*) c FROM audit_logs WHERE action='sample.seal' AND target=?",
            (sample["code"],),
        ).fetchone()["c"]
        assert seal_audits == 0, "落败方禁写正式审计"

    # 持锁方正式封样成功且带时刻
    r_win = client.post(f"/api/samples/{sample['id']}/seal", headers=h_assayer)
    assert r_win.status_code == 200, r_win.text
    assert r_win.json()["status"] == "sealed" and r_win.json()["sealed_at"] is not None


def test_duel_bug_seal_ts_dual_session_parallel(client):
    """duel_bug_seal_ts：双会话对打同一样品，恰一胜一负，正式态唯一且带戳。"""
    h_assayer = _h(client, "assayer", "assay123")
    h_admin = _h(client, "admin", "admin123")
    sample = _new_draft_sample(client, h_assayer)
    key = f"sample:{sample['id']}-seal"
    barrier = threading.Barrier(2)
    results: list[dict] = []
    lock = threading.Lock()

    def _seal(headers: dict, actor: str):
        barrier.wait()
        r = client.post(f"/api/samples/{sample['id']}/seal", headers=headers)
        with lock:
            results.append({"actor": actor, "status": r.status_code, "body": r.json()})

    t1 = threading.Thread(target=_seal, args=(h_assayer, "assayer"))
    t2 = threading.Thread(target=_seal, args=(h_admin, "admin"))
    t1.start()
    t2.start()
    t1.join()
    t2.join()

    # 双线程完成顺序不保证，按无序口径断言恰一胜一负
    statuses = sorted(r["status"] for r in results)
    assert statuses == [200, 409], f"对打须恰一胜一负: {results}"
    loser = next(r for r in results if r["status"] == 409)
    assert "封条时刻修锁" in loser["body"]["detail"]
    winner = next(r for r in results if r["status"] == 200)
    assert winner["body"]["status"] == "sealed" and winner["body"]["sealed_at"] is not None

    with dbmod.connect() as conn:
        row = conn.execute(
            "SELECT status, sealed_at, sealed_by FROM sample_seals WHERE id=?",
            (sample["id"],),
        ).fetchone()
        assert row["status"] == "sealed" and row["sealed_at"] is not None
        assert row["sealed_by"] == winner["actor"]

        contend = conn.execute(
            "SELECT COUNT(*) c FROM lock_events WHERE resource_key=? AND action='contend'",
            (key,),
        ).fetchone()["c"]
        assert contend == 1, "恰一条争用事件"
        seal_audits = conn.execute(
            "SELECT COUNT(*) c FROM audit_logs WHERE action='sample.seal' AND target=?",
            (sample["code"],),
        ).fetchone()["c"]
        assert seal_audits == 1, "仅胜方一条正式审计"
        sealed_changes = conn.execute(
            "SELECT COUNT(*) c FROM change_history WHERE entity_type='sample_seals' "
            "AND entity_id=? AND field_name='status' AND new_value='sealed'",
            (sample["id"],),
        ).fetchone()["c"]
        assert sealed_changes == 1, "正式成功位唯一"


def test_contention_segment_separate_from_award_segment(client):
    """争用段（contend 事件）与取舍段（acquire 持锁）分栏，禁止混句。"""
    h_assayer = _h(client, "assayer", "assay123")
    h_admin = _h(client, "admin", "admin123")
    sample = _new_draft_sample(client, h_assayer)
    key = f"sample:{sample['id']}-seal"

    client.post(
        "/api/locks/acquire",
        headers=h_assayer,
        json={"resource_key": key, "reason": "争用段分栏验证"},
    )
    client.post(f"/api/samples/{sample['id']}/seal", headers=h_admin)

    with dbmod.connect() as conn:
        actions = {
            r["action"]: r["holder"]
            for r in conn.execute(
                "SELECT action, holder FROM lock_events WHERE resource_key=?", (key,)
            ).fetchall()
        }
        assert "acquire" in actions and actions["acquire"] == "assayer", "取舍段记持锁方"
        assert "contend" in actions and actions["contend"] == "admin", "争用段记落败方"
