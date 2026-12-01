"""失败测乙（修链乙红）：沿革/总览把无时刻封样当成已封齐套 —— 假绿复现。

消缺夹具：「sealed 无 sealed_at」（模拟历史遗留账实漂移行）。
钉死口径：夜巡光谱仪回灌 audit 边须同窗；无时刻封样不得计入已封齐套，
须由独立缺陷挂账服务点名，禁止单点补丁救齐三红。
缺陷：封样封条漏时刻埋雷（oreassay-bugfix-01）。
"""
from __future__ import annotations

import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault("PYTHONPATH", str(ROOT / "backend"))

import db as dbmod  # noqa: E402

DB_FILE = ROOT / "data" / "test_seal_ts_fake.db"
if DB_FILE.exists():
    DB_FILE.unlink()

from app import app  # noqa: E402

# 与 db.py 建表脚本同名同体的封条时刻守卫触发器（测试重建用）。
GUARD_TRIGGERS = """
CREATE TRIGGER IF NOT EXISTS trg_sample_seal_ts_insert
BEFORE INSERT ON sample_seals
WHEN NEW.status='sealed' AND NEW.sealed_at IS NULL
BEGIN
  SELECT RAISE(ABORT, '封样正式态禁止无戳落库: sealed_at 缺失');
END;
CREATE TRIGGER IF NOT EXISTS trg_sample_seal_ts_update
BEFORE UPDATE ON sample_seals
WHEN NEW.status='sealed' AND NEW.sealed_at IS NULL
BEGIN
  SELECT RAISE(ABORT, '封样正式态禁止无戳落库: sealed_at 缺失');
END;
"""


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


def _seed_legacy_drift(lot_id: int = 1) -> int:
    """落一笔守卫上线前的遗留漂移行：status=sealed 但 sealed_at 为空。

    测试库内临时摘除守卫触发器模拟旧账，落账后立刻重建；生产默认守卫常开。
    """
    with dbmod.connect() as conn:
        conn.execute("DROP TRIGGER IF EXISTS trg_sample_seal_ts_insert")
        conn.execute("DROP TRIGGER IF EXISTS trg_sample_seal_ts_update")
        cur = conn.execute(
            "INSERT INTO sample_seals(code,lot_id,status,weight_kg,taken_at,sealed_at,sealed_by,bench_label,note) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (
                f"SMP-DRIFT-{int(time.time() * 1000) % 10_000_000}-{os.urandom(2).hex()}",
                lot_id,
                "sealed",
                1.9,
                time.time(),
                None,
                "assayer",
                "夜巡台",
                "遗留无戳封样",
            ),
        )
        sid = cur.lastrowid
        conn.executescript(GUARD_TRIGGERS)
        conn.commit()
        return sid


def test_dashboard_excludes_drift_from_sealed_and_flags_it(client):
    """总览：无时刻封样不得计入已封齐套，须另列漂移挂账。"""
    drift_id = _seed_legacy_drift()
    r = client.get("/api/dashboard", headers=_h(client))
    assert r.status_code == 200, r.text
    body = r.json()
    with dbmod.connect() as conn:
        true_sealed = conn.execute(
            "SELECT COUNT(*) c FROM sample_seals WHERE status='sealed' AND sealed_at IS NOT NULL"
        ).fetchone()["c"]
    assert body["samples_sealed"] == true_sealed, "无时刻封样被当成已封齐套假绿"
    assert body.get("sealed_drift", 0) >= 1, "总览须挂出封条时刻漂移数"
    drift_ids = [d["sample_id"] for d in body.get("seal_drift_rows", [])]
    assert drift_id in drift_ids


def test_health_reports_seal_drift(client):
    """健康检查同口径：封样数只认带戳正式态，漂移单独披露。"""
    r = client.get("/api/health")
    assert r.status_code == 200
    body = r.json()
    with dbmod.connect() as conn:
        true_sealed = conn.execute(
            "SELECT COUNT(*) c FROM sample_seals WHERE status='sealed' AND sealed_at IS NOT NULL"
        ).fetchone()["c"]
        drift = conn.execute(
            "SELECT COUNT(*) c FROM sample_seals WHERE status='sealed' AND sealed_at IS NULL"
        ).fetchone()["c"]
    assert body["sealed_samples"] == true_sealed
    assert body.get("sealed_drift") == drift and drift >= 1


def test_independent_anomaly_service_lists_drift(client):
    """缺陷假灯须另挂服务：独立异常挂账服务点名漂移样，不靠页面凑绿。"""
    drift_id = _seed_legacy_drift()
    r = client.get("/api/anomalies/seal-timestamp", headers=_h(client))
    assert r.status_code == 200, r.text
    rows = r.json()
    hit = [x for x in rows if x["sample_id"] == drift_id]
    assert hit, "异常挂账服务须点名无时刻封样"
    assert hit[0]["defect"] == "封样封条漏时刻埋雷"
    assert hit[0]["status"] == "sealed" and hit[0]["sealed_at"] is None


def test_history_timeline_does_not_treat_drift_as_complete(client):
    """沿革：漂移封样须进 seal_drift 挂账段，不得混进已封齐套。"""
    drift_id = _seed_legacy_drift()
    r = client.get("/api/history/timeline", headers=_h(client))
    assert r.status_code == 200, r.text
    body = r.json()
    drift_ids = [x["sample_id"] for x in body.get("seal_drift", [])]
    assert drift_id in drift_ids, "沿革把无时刻封样当成已封齐套假绿"


def test_official_grade_rejects_drifted_seal(client):
    """账实漂移封样不得出具正式品位证（跨文件对账：封样→品位证）。"""
    h = _h(client)
    drift_id = _seed_legacy_drift()
    assay = client.post(
        "/api/assays",
        headers=h,
        json={
            "code": f"ASY-FAKE-{int(time.time() * 1000) % 10_000_000}-{os.urandom(2).hex()}",
            "sample_id": drift_id,
            "bench_id": 1,
        },
    ).json()
    client.post(
        f"/api/assays/{assay['id']}/complete",
        headers=h,
        json={"cu_pct": 21.5, "fe_pct": 15.2},
    )
    before = client.get("/api/grades", headers=h).json()
    official_before = sum(
        1 for g in before if g["cert_kind"] == "official" and g["status"] == "active"
    )
    r = client.post(
        "/api/grades/official",
        headers=h,
        json={
            "code": f"GC-FAKE-{int(time.time() * 1000) % 10_000_000}-{os.urandom(2).hex()}",
            "sample_id": drift_id,
            "assay_run_id": assay["id"],
        },
    )
    assert r.status_code == 409, f"漂移封样不得出正式证: {r.text}"
    after = client.get("/api/grades", headers=h).json()
    official_after = sum(
        1 for g in after if g["cert_kind"] == "official" and g["status"] == "active"
    )
    assert official_after == official_before, "拒写后正式证零增"
