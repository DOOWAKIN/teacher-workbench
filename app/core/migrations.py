"""有序数据库迁移入口。新增表字段时，递增 SCHEMA_VERSION 并在 MIGRATIONS 添加函数，不修改已发布迁移。"""
from .db import SCHEMA_VERSION


def _noop(con):
    pass


def _migrate_1_to_2(con):
    columns = {row[1] for row in con.execute("PRAGMA table_info(rooms)")}
    if "podium_position" not in columns:
        con.execute("ALTER TABLE rooms ADD COLUMN podium_position TEXT NOT NULL DEFAULT 'top'")


# key 为目标版本号，例如 2: migrate_1_to_2
MIGRATIONS = {2: _migrate_1_to_2}


def apply_pending(con):
    current = con.execute("SELECT version FROM schema_meta LIMIT 1").fetchone()[0]
    for target in range(current + 1, SCHEMA_VERSION + 1):
        migration = MIGRATIONS.get(target, _noop)
        migration(con)
        con.execute("UPDATE schema_meta SET version=?", (target,))
