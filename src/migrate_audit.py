# -*- coding: utf-8 -*-
"""Add the audit_log schema to an existing SQLite database without rebuilding it.

Usage: python src/migrate_audit.py [--db path/to/database.sqlite]
The DB_PATH environment variable is used when --db is omitted.
"""

import argparse
import os
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent
SCHEMA = Path(__file__).with_name("schema.sql")
DEFAULT_DB = Path(os.environ.get("DB_PATH") or ROOT / "med_stat.sqlite")
AUDIT_OBJECTS = {"audit_log", "idx_audit_target", "idx_audit_recent"}


def audit_ddl() -> list[str]:
    schema = SCHEMA.read_text(encoding="utf-8")
    try:
        section = schema.split("-- audit_log: begin", 1)[1].split("-- audit_log: end", 1)[0]
    except IndexError as exc:
        raise RuntimeError("schema.sql 中未找到 audit_log DDL 标记") from exc
    return [statement.strip() for statement in section.split(";") if statement.strip()]


def audit_schema_ready(connection: sqlite3.Connection) -> bool:
    names = {row[0] for row in connection.execute(
        "SELECT name FROM sqlite_master WHERE name IN ('audit_log','idx_audit_target','idx_audit_recent')"
    )}
    return AUDIT_OBJECTS <= names


def migrate(db_path: Path) -> Path | None:
    db_path = db_path.resolve()
    if not db_path.is_file():
        raise FileNotFoundError(db_path)

    connection = sqlite3.connect(db_path)
    try:
        if audit_schema_ready(connection):
            return None

        backup = Path(tempfile.gettempdir()) / (
            f"medicine-statistic-before-audit-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite"
        )
        backup_connection = sqlite3.connect(backup)
        try:
            connection.backup(backup_connection)
        finally:
            backup_connection.close()

        try:
            connection.execute("BEGIN IMMEDIATE")
            for statement in audit_ddl():
                connection.execute(statement)
            if not audit_schema_ready(connection):
                raise RuntimeError("audit_log 表或索引创建不完整")
            connection.commit()
        except Exception:
            connection.rollback()
            raise
        return backup
    finally:
        connection.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    saved_backup = migrate(args.db)
    print(f"审计表迁移完成；原库备份：{saved_backup}" if saved_backup else "审计表与索引已存在，无需迁移")
