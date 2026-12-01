"""失败测甲（修链甲红）：封样正式态无 sealed_at 仍落库 —— 埋雷复现。

消缺夹具：「sealed 无 sealed_at」。
钉死口径（甲路径）：缺时刻则整笔拒写并回滚，封样正式态禁止无戳落库；
修完须 status 与 sealed_at 双写同窗，audit/沿革同事务回灌。
缺陷：封样封条漏时刻埋雷（oreassay-bugfix-01）。
"""
from __future__ import annotations

import os
import sqlite3
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB_FILE = ROOT / "data" / "test_seal_ts_red.db"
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


def _h(client, user="assayer", password="assay123"):
    r = client.post("/api/auth/login", json={"username": user, "password": password})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def _new_draft_sample(client, h):
    lot = client.post(
        "/api/lots",
        headers=h,
        json={
            "code": f"LOT-RED-{int(time.time() * 1000) % 10_000_000}-{os.urandom(1).hex()}",
            "mine_id": 1,
            "ore_kind": "铜精矿",
            "gross_tonnes": 500,
        },
    ).json()
    return client.post(
        "/api/samples",
        headers=h,
        json={
            "code": f"SMP-RED-{int(time.time() * 1000) % 10_000_000}-{os.urandom(2).hex()}",
            "lot_id": lot["id"],
            "weight_kg": 2.3,
        },
    ).json()


def test_seal_formal_state_must_carry_timestamp(client):
    """封样接口落库的 sealed 正式态必须带 sealed_at，否则账实漂移。"""
    h = _h(client)
    sample = _new_draft_sample(client, h)
    r = client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["status"] == "sealed"
    # 埋雷点：当前实现 sealed_at 为 None
    assert body["sealed_at"] is not None, "封样正式态缺 sealed_at 时刻戳"
    assert isinstance(body["sealed_at"], (int, float)) and body["sealed_at"] > 0

    with dbmod.connect() as conn:
        row = conn.execute(
            "SELECT status, sealed_at, sealed_by FROM sample_seals WHERE id=?",
            (sample["id"],),
        ).fetchone()
        assert row["status"] == "sealed"
        assert row["sealed_at"] is not None, "库内 sealed 行禁止无戳落库"
        assert row["sealed_by"] == "assayer"


def test_db_check_constraint_rejects_sealed_without_timestamp(client):
    """库级约束：消缺夹具「sealed 无 sealed_at」必须被整笔拒写。"""
    with dbmod.connect() as conn:
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO sample_seals(code,lot_id,status,weight_kg,taken_at,sealed_at) "
                "VALUES(?,?,?,?,?,?)",
                (f"SMP-BAD-{os.urandom(3).hex()}", 1, "sealed", 1.0, time.time(), None),
            )
        conn.rollback()


def test_seal_double_writes_status_and_timestamp_in_same_window(client):
    """双写同窗：status 与 sealed_at 须同一事务，沿革同窗口留两条字段变更。"""
    h = _h(client)
    sample = _new_draft_sample(client, h)
    t0 = time.time()
    r = client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    assert r.status_code == 200, r.text
    t1 = time.time()

    with dbmod.connect() as conn:
        row = conn.execute(
            "SELECT status, sealed_at FROM sample_seals WHERE id=?", (sample["id"],)
        ).fetchone()
        assert row["status"] == "sealed" and row["sealed_at"] is not None
        assert t0 <= row["sealed_at"] <= t1
        fields = {
            r["field_name"]: r
            for r in conn.execute(
                "SELECT * FROM change_history WHERE entity_type='sample_seals' AND entity_id=?",
                (sample["id"],),
            ).fetchall()
        }
        assert "status" in fields and fields["status"]["new_value"] == "sealed"
        assert "sealed_at" in fields, "沿革须同窗口回灌 sealed_at 字段变更"
        audits = conn.execute(
            "SELECT COUNT(*) c FROM audit_logs WHERE action='sample.seal' AND target=?",
            (sample["code"],),
        ).fetchone()["c"]
        assert audits == 1


def test_seal_rolls_back_when_timestamp_write_fails(client, monkeypatch):
    """缺时刻须可回滚：写入环节异常时整笔不留 sealed 残态，禁止只删一行救绿。"""
    h = _h(client)
    sample = _new_draft_sample(client, h)

    import samples_svc

    def _boom(*_a, **_kw):
        raise RuntimeError("模拟封条时刻写入失败")

    monkeypatch.setattr(samples_svc.time, "time", _boom)
    with pytest.raises(RuntimeError):
        client.post(f"/api/samples/{sample['id']}/seal", headers=h)
    monkeypatch.undo()

    with dbmod.connect() as conn:
        row = conn.execute(
            "SELECT status, sealed_at FROM sample_seals WHERE id=?", (sample["id"],)
        ).fetchone()
        assert row["status"] == "draft", "失败后须回滚为草稿态"
        assert row["sealed_at"] is None
        leaked = conn.execute(
            "SELECT COUNT(*) c FROM change_history WHERE entity_type='sample_seals' AND entity_id=? "
            "AND field_name='status' AND new_value='sealed'",
            (sample["id"],),
        ).fetchone()["c"]
        assert leaked == 0, "回滚不得残留 sealed 沿革"
