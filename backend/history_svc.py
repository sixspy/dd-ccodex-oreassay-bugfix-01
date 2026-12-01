"""变更时间线。"""
from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from anomaly_svc import seal_timestamp_drift
from auth import current_user
from db import connect, rows_to_list

router = APIRouter(prefix="/api/history", tags=["history"])


@router.get("/timeline")
def timeline(user=Depends(current_user), limit: int = Query(100, le=500)):
    with connect() as conn:
        changes = rows_to_list(
            conn.execute(
                "SELECT * FROM change_history ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        )
        audits = rows_to_list(
            conn.execute("SELECT * FROM audit_logs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        )
        # BUGFIX-01：漂移挂账段独立分栏，沿革不得把无时刻封样当已封齐套
        return {"changes": changes, "audits": audits, "seal_drift": seal_timestamp_drift(conn)}


@router.get("/entity/{entity_type}/{entity_id}")
def entity_history(entity_type: str, entity_id: int, user=Depends(current_user)):
    with connect() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM change_history WHERE entity_type=? AND entity_id=? ORDER BY id",
                (entity_type, entity_id),
            ).fetchall()
        )