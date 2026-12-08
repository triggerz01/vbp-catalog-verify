# -*- coding: utf-8 -*-
"""Safely update an existing sample database without rebuilding or losing local edits."""
import argparse
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "med_stat.sqlite"
SCHEMA = ROOT / "src" / "schema.sql"


def migrate(db_path: Path) -> Path:
    db_path = db_path.resolve()
    if not db_path.is_file():
        raise FileNotFoundError(db_path)
    backup = Path(tempfile.gettempdir()) / (
        f"medicine-statistic-before-evidence-{datetime.now():%Y%m%d-%H%M%S-%f}.sqlite"
    )
    source = sqlite3.connect(db_path)
    copy = sqlite3.connect(backup)
    try:
        source.backup(copy)
    finally:
        copy.close()

    view_sql = SCHEMA.read_text(encoding="utf-8").split(
        "CREATE VIEW v_catalog_approval_status AS", 1
    )[1]
    statements = ["CREATE VIEW v_catalog_approval_status AS" + view_sql.split(";", 1)[0]]
    statements.extend(part.strip() for part in view_sql.split(";", 1)[1].split(";") if part.strip())
    try:
        source.execute("BEGIN IMMEDIATE")
        source.execute("DROP VIEW IF EXISTS v_catalog_no_approval")
        source.execute("DROP VIEW IF EXISTS v_catalog_approval_status")
        for statement in statements:
            source.execute(statement)
        # ANN-001 等是旧版导入器生成的本库编号，不是公告原文的官方文号。
        source.execute("UPDATE announcement SET notice_no=NULL WHERE announcement_id BETWEEN 1 AND 5 "
                       "AND notice_no='ANN-' || printf('%03d',announcement_id)")
        source.execute("UPDATE violation SET notice_no=NULL WHERE violation_id IN (1,2) "
                       "AND notice_no='ANN-' || printf('%03d',source_announcement_id)")
        source.commit()
    except Exception:
        source.rollback()
        raise
    finally:
        source.close()
    return backup


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=DEFAULT_DB)
    args = parser.parse_args()
    print(f"迁移完成；原库备份：{migrate(args.db)}")
