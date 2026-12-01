"""取样封样。"""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from auth import current_user, require_roles
from db import audit, connect, immediate_transaction, row_to_dict, rows_to_list, record_change
from locks import record_contention, try_acquire
from policies import require_lot_open

router = APIRouter(prefix="/api/samples", tags=["samples"])


class SampleBody(BaseModel):
    code: str = Field(min_length=2, max_length=32)
    lot_id: int
    weight_kg: float
    bench_label: str = ""
    note: str = ""


@router.get("")
def list_samples(
    user=Depends(current_user),
    lot_id: int | None = Query(None),
    status: str | None = Query(None),
):
    with connect() as conn:
        q = (
            "SELECT s.*, l.code lot_code FROM sample_seals s "
            "JOIN ore_lots l ON l.id=s.lot_id WHERE 1=1"
        )
        args: list = []
        if lot_id:
            q += " AND s.lot_id=?"
            args.append(lot_id)
        if status:
            q += " AND s.status=?"
            args.append(status)
        q += " ORDER BY s.id DESC"
        return rows_to_list(conn.execute(q, args).fetchall())


@router.get("/{sample_id}")
def get_sample(sample_id: int, user=Depends(current_user)):
    with connect() as conn:
        row = conn.execute(
            "SELECT s.*, l.code lot_code FROM sample_seals s "
            "JOIN ore_lots l ON l.id=s.lot_id WHERE s.id=?",
            (sample_id,),
        ).fetchone()
        if not row:
            raise HTTPException(404, "矿样不存在")
        return row_to_dict(row)


@router.post("")
def register_sample(body: SampleBody, user=Depends(require_roles("assayer", "admin"))):
    with connect() as conn:
        require_lot_open(conn, body.lot_id)
        if conn.execute("SELECT id FROM sample_seals WHERE code=?", (body.code,)).fetchone():
            raise HTTPException(409, "样品号重复")
        cur = conn.execute(
            "INSERT INTO sample_seals(code,lot_id,status,weight_kg,taken_at,bench_label,note) "
            "VALUES(?,?,?,?,?,?,?)",
            (body.code, body.lot_id, "draft", body.weight_kg, time.time(), body.bench_label, body.note),
        )
        sid = cur.lastrowid
        audit(conn, user["username"], "sample.register", body.code, f"{body.weight_kg}kg")
        record_change(conn, "sample_seals", sid, "status", "", "draft", user["username"])
        conn.commit()
        return get_sample(sid, user)


@router.post("/{sample_id}/seal")
def seal_sample(sample_id: int, user=Depends(require_roles("assayer", "admin"))):
    """draft→sealed（甲路径修复 BUGFIX-01 封样封条漏时刻埋雷）。

    口径钉死：封条时刻修锁抢锁落败方只记 contend 争用事件、正式位零写；
    缺 sealed_at 整笔拒写并回滚，封样正式态禁止无戳落库；
    status 与 sealed_at 双写同窗，change_history/audit_logs 同窗口回灌。
    """
    lock_key = f"sample:{sample_id}-seal"
    # 封条时刻修锁：BEGIN IMMEDIATE 让对打双会话在事务门口串行，杜绝 check-then-act
    with immediate_transaction() as conn:
        try:
            # —— 争用段：封条时刻修锁（持锁判定与封样写在同一保留锁窗口）——
            if not try_acquire(conn, lock_key, user["username"], "封条时刻修锁"):
                # 落败方：争用事件独立落账，提交后再拒，正式成功位零写
                record_contention(conn, lock_key, user["username"], "封样抢锁落败")
                conn.commit()
                raise HTTPException(409, f"封条时刻修锁被占用：{lock_key}")

            # —— 取舍段：持锁后二次读样，防双会话对打 ——
            row = conn.execute(
                "SELECT * FROM sample_seals WHERE id=?", (sample_id,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "矿样不存在")
            if row["status"] != "draft":
                raise HTTPException(409, "仅草稿样可封样")
            require_lot_open(conn, row["lot_id"])

            now = time.time()
            # 甲路径：缺时刻整笔拒写，禁止无戳正式态
            if not now or now <= 0:
                raise HTTPException(500, "封条时刻缺失，整笔拒写封样")

            # 双写同窗：status 与 sealed_at 同一条 UPDATE、同一事务落库
            cur = conn.execute(
                "UPDATE sample_seals SET status='sealed', sealed_at=?, sealed_by=? WHERE id=?",
                (now, user["username"], sample_id),
            )
            if cur.rowcount != 1:
                raise HTTPException(500, "封样写入失败，整笔回滚")

            # 同窗口回灌：沿革两条字段变更 + 审计一条（光谱仪夜巡口径）
            record_change(
                conn, "sample_seals", sample_id, "status", "draft", "sealed", user["username"]
            )
            record_change(
                conn,
                "sample_seals",
                sample_id,
                "sealed_at",
                "",
                str(now),
                user["username"],
            )
            audit(conn, user["username"], "sample.seal", row["code"], f"封样冻结 sealed_at={now}")
        except HTTPException:
            # 业务拒绝：争用事件已自行提交的路径直接抛；其余拒绝随上下文回滚
            raise

    # 提交后对账联查：正式态与时刻必须同窗齐全，否则不自欺报绿
    with connect() as verify:
        check = verify.execute(
            "SELECT status, sealed_at FROM sample_seals WHERE id=?", (sample_id,)
        ).fetchone()
    if not check or check["status"] != "sealed" or check["sealed_at"] is None:
        raise HTTPException(500, "封样对账失败：正式态与封条时刻未同窗落库")
    return get_sample(sample_id, user)