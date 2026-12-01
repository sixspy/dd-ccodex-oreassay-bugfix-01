"""pytest 全局夹具：隔离 db.DB_PATH 这一进程级全局状态。

各测试模块（含 bug_seal_ts_* 红测）会在夹具内改写 dbmod.DB_PATH 指向独占库。
本会话级夹具在整场测试前后各快照/还原一次，杜绝某模块 teardown 把全局路径
改回只读生产库 app.db 后，覆盖其它模块导入期已设定的测试库路径。
"""
from __future__ import annotations

from pathlib import Path

import db as dbmod

_DEFAULT_DB_PATH = dbmod.DB_PATH


def pytest_configure(config):
    # 会话起点：钉回生产默认路径，作为各模块独占库切换的基准。
    dbmod.DB_PATH = _DEFAULT_DB_PATH


def pytest_sessionfinish(session, exitstatus):
    # 会话终点：还原全局，避免污染同进程内后续动作。
    dbmod.DB_PATH = _DEFAULT_DB_PATH
