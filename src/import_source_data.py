# -*- coding: utf-8 -*-
"""Import four independent, source-located ninth-batch announcement datasets.

These rows are historical announcement evidence. They are deliberately not joined
to the Tianjin ``selected_item`` records or interpreted as current deliveries.
"""

from __future__ import annotations

import csv
from decimal import Decimal, InvalidOperation
from pathlib import Path
import re
import sqlite3


BATCH_NO = "第九批"
EXPECTED_ROWS = {
    "national_price": 270,
    "regional_price": 1099,
    "province_award": 2542,
    "national_supply_pack": 367,
}

# The column lists are the CSV contract. Keep the values as published, including
# blank optional fields and the original presentation of each price.
SOURCES = {
    "national_price": (
        "national_prices.csv",
        ("group_no", "product_name", "form", "specification_or_pack", "unit",
         "enterprise", "price", "provinces", "source", "locator"),
        ("group_no", "product_name", "form", "specification_or_pack", "unit",
         "enterprise", "provinces", "source", "locator"),
        ("group_no",),
    ),
    "regional_price": (
        "regional_prices.csv",
        ("region", "product_name", "form", "specification_or_pack", "pack_qty",
         "unit", "manufacturer", "applicant", "price", "role", "source", "locator",
         "price_basis", "packaging_description", "medical_code", "note"),
        ("region", "product_name", "form", "specification_or_pack", "manufacturer",
         "role", "source", "locator", "price_basis"),
        (),
    ),
    "province_award": (
        "province_awards.csv",
        ("province", "role", "local_seq", "product_name", "dosage_form",
         "specification_or_pack", "unit", "enterprise", "price", "source",
         "locator", "check_status"),
        ("province", "role", "local_seq", "product_name", "dosage_form",
         "specification_or_pack", "unit", "enterprise", "source", "locator",
         "check_status"),
        ("local_seq",),
    ),
    "national_supply_pack": (
        "national_supply_pack.csv",
        ("group_no", "product_name", "dosage_form", "specification_or_pack",
         "packaging_description", "unit", "enterprise", "price", "source", "locator"),
        ("group_no", "product_name", "dosage_form", "specification_or_pack",
         "packaging_description", "unit", "enterprise", "source", "locator"),
        ("group_no",),
    ),
}

_PRICE_PATTERN = re.compile(r"\d+(?:\.\d{1,2})?\Z")


def _price_cents(raw: str, label: str) -> int:
    if not _PRICE_PATTERN.fullmatch(raw):
        raise ValueError(f"{label}: invalid price {raw!r}")
    try:
        amount = Decimal(raw)
    except InvalidOperation as exc:
        raise ValueError(f"{label}: invalid price {raw!r}") from exc
    if not amount.is_finite() or amount <= 0:
        raise ValueError(f"{label}: price must be positive")
    return int(amount * 100)


def _read_source(root: Path, table: str) -> list[dict[str, str | int]]:
    filename, columns, required, integer_columns = SOURCES[table]
    path = root / "data" / "processed" / filename
    records: list[dict[str, str | int]] = []
    seen: set[tuple[str, str]] = set()

    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames != list(columns):
            raise ValueError(f"{path}: unexpected CSV columns {reader.fieldnames!r}")
        for index, row in enumerate(reader, start=2):
            label = f"{path}:{index}"
            if None in row or any(row[column] is None for column in columns):
                raise ValueError(f"{label}: CSV field count differs from header")
            for column in required:
                if not row[column].strip():
                    raise ValueError(f"{label}: {column} is blank")
            key = (row["source"], row["locator"])
            if key in seen:
                raise ValueError(f"{label}: duplicate source and locator {key!r}")
            seen.add(key)

            record: dict[str, str | int] = dict(row)
            for column in integer_columns:
                raw = row[column]
                if not raw.isdecimal() or int(raw) <= 0:
                    raise ValueError(f"{label}: {column} must be a positive integer")
                record[column] = int(raw)
            record["price_cents"] = _price_cents(row["price"], label)
            records.append(record)

    expected = EXPECTED_ROWS[table]
    if len(records) != expected:
        raise ValueError(f"{path}: expected {expected} rows, found {len(records)}")
    return records


def _apply_schema(connection: sqlite3.Connection) -> None:
    # sqlite3.executescript() implicitly commits a caller's pending transaction.
    # Execute the complete DDL statements individually to preserve that boundary.
    schema = Path(__file__).with_name("source_data.sql").read_text(encoding="utf-8")
    statement = ""
    for line in schema.splitlines(keepends=True):
        statement += line
        if sqlite3.complete_statement(statement):
            connection.execute(statement)
            statement = ""
    if statement.strip():
        raise ValueError("source_data.sql ends with an incomplete statement")


def import_source_data(connection: sqlite3.Connection, project_root: str | Path) -> dict[str, int]:
    """Replace this batch's four source datasets in an existing SQLite connection.

    All CSVs are checked before writing. Import uses a savepoint so a failure
    restores the previous source rows and respects the caller's transaction.
    The caller decides when to commit the connection.
    """
    root = Path(project_root)
    datasets = {table: _read_source(root, table) for table in SOURCES}

    connection.execute("SAVEPOINT import_source_data")
    try:
        _apply_schema(connection)
        for table, (_, columns, _, _) in SOURCES.items():
            connection.execute(f"DELETE FROM {table} WHERE batch_no = ?", (BATCH_NO,))
            insert_columns = ("batch_no", *columns, "price_cents")
            placeholders = ",".join("?" for _ in insert_columns)
            statement = f"INSERT INTO {table} ({','.join(insert_columns)}) VALUES ({placeholders})"
            connection.executemany(
                statement,
                ((BATCH_NO, *(row[column] for column in columns), row["price_cents"])
                 for row in datasets[table]),
            )
            stored = connection.execute(
                f"SELECT COUNT(*) FROM {table} WHERE batch_no = ?", (BATCH_NO,)
            ).fetchone()[0]
            if stored != len(datasets[table]):
                raise ValueError(f"{table}: inserted {stored} of {len(datasets[table])} rows")
        connection.execute("RELEASE SAVEPOINT import_source_data")
    except Exception:
        connection.execute("ROLLBACK TO SAVEPOINT import_source_data")
        connection.execute("RELEASE SAVEPOINT import_source_data")
        raise

    return {table: len(rows) for table, rows in datasets.items()}
