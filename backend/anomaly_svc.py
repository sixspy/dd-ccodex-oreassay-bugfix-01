"""缺陷异常挂账服务（独立于台账写服务）。

BUGFIX-01「封样封条漏时刻埋雷」：专司账实漂移巡检与点名挂账，
不承担任何正式态写入；页面只读本服务结果，禁止页面自凑绿灯。
"""
from __future__ import annotations

from fastapi import APIRouter, Depends

from auth import current_user
from db import connect, rows_to_list

router = APIRouter(prefix="/api/anomalies", tags=["anomalies"])

DEFECT_TITLE = "封样封条漏时刻埋雷"


def seal_timestamp_drift(conn) -> list[dict]:
    """封条时刻漂移：status=sealed 正式态却缺 sealed_at 的账实不符行。"""
    rows = conn.execute(
        "SELECT s.id AS sample_id, s.code AS sample_code, s.lot_id, l.code AS lot_code, "
        "s.status, s.sealed_at, s.sealed_by, s.taken_at "
        "FROM sample_seals s JOIN ore_lots l ON l.id=s.lot_id "
        "WHERE s.status='sealed' AND s.sealed_at IS NULL ORDER BY s.id"
    ).fetchall()
    out = rows_to_list(rows)
    for item in out:
        item["defect"] = DEFECT_TITLE
        item["kind"] = "sealed_without_sealed_at"
    return out


def seal_timestamp_drift_count(conn) -> int:
    return conn.execute(
        "SELECT COUNT(*) c FROM sample_seals WHERE status='sealed' AND sealed_at IS NULL"
    ).fetchone()["c"]


@router.get("/seal-timestamp")
def list_seal_timestamp_drift(user=Depends(current_user)):
    with connect() as conn:
        return seal_timestamp_drift(conn)
