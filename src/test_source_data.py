# -*- coding: utf-8 -*-
"""Checks for the standalone, source-located ninth-batch detail import."""

import csv
from decimal import Decimal
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from import_source_data import EXPECTED_ROWS, SOURCES, import_source_data


ROOT = Path(__file__).resolve().parents[1]


class SourceDataImportTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root = Path(self.folder.name)
        (self.root / "data" / "processed").mkdir(parents=True)
        self.rows = {
            "national_price": {
                "group_no": "1", "product_name": "甲药", "form": "片剂",
                "specification_or_pack": "1mg*10片/盒", "unit": "盒",
                "enterprise": "甲厂", "price": "6.20", "provinces": "北京,天津",
                "source": "https://example.org/national.pdf", "locator": "p1/行2",
            },
            "regional_price": {
                "region": "青海", "product_name": "甲药", "form": "片剂",
                "specification_or_pack": "1mg*10片/盒", "pack_qty": "", "unit": "盒",
                "manufacturer": "甲厂", "applicant": "", "price": "7.00", "role": "第二备供",
                "source": "https://example.org/regional.xlsx", "locator": "Sheet1!2",
                "price_basis": "企业申报价", "packaging_description": "", "medical_code": "", "note": "",
            },
            "province_award": {
                "province": "北京", "role": "备供", "local_seq": "1",
                "product_name": "甲药", "dosage_form": "片剂",
                "specification_or_pack": "1mg*10片/盒", "unit": "盒",
                "enterprise": "甲厂", "price": "6.20",
                "source": "https://example.org/award.pdf", "locator": "p2/行1",
                "check_status": "分省表原文，未与总表逐字段吻合",
            },
            "national_supply_pack": {
                "group_no": "1", "product_name": "甲药", "dosage_form": "片剂",
                "specification_or_pack": "1mg*10片/盒", "packaging_description": "铝塑包装",
                "unit": "盒", "enterprise": "甲厂", "price": "6.20",
                "source": "https://example.org/pack.pdf", "locator": "p1/行2",
            },
        }
        self.write_fixtures()

    def write_fixtures(self):
        for table, (filename, columns, _, _) in SOURCES.items():
            with (self.root / "data" / "processed" / filename).open(
                "w", encoding="utf-8-sig", newline=""
            ) as handle:
                writer = csv.DictWriter(handle, fieldnames=columns)
                writer.writeheader()
                writer.writerow(self.rows[table])

    def import_one_each(self, connection):
        with patch.dict(EXPECTED_ROWS, {table: 1 for table in SOURCES}):
            return import_source_data(connection, self.root)

    def test_preserves_prices_provenance_and_distinct_roles(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        self.assertEqual(self.import_one_each(connection), {table: 1 for table in SOURCES})
        self.assertEqual(
            connection.execute("SELECT price, price_cents, provinces, data_kind FROM national_price").fetchone(),
            ("6.20", 620, "北京,天津", "真实"),
        )
        self.assertEqual(
            connection.execute("SELECT role, price_basis, price_cents FROM regional_price").fetchone(),
            ("第二备供", "企业申报价", 700),
        )
        self.assertEqual(
            connection.execute("SELECT check_status FROM province_award").fetchone()[0],
            "分省表原文，未与总表逐字段吻合",
        )
        self.assertIsNone(connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='selected_item'"
        ).fetchone())
        self.import_one_each(connection)
        for table in SOURCES:
            self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1)

    def test_bad_price_aborts_before_creating_tables(self):
        self.rows["regional_price"]["price"] = "0"
        self.write_fixtures()
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        with self.assertRaisesRegex(ValueError, "price must be positive"):
            self.import_one_each(connection)
        self.assertIsNone(connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='national_price'"
        ).fetchone())

    def test_database_failure_restores_previous_source_rows(self):
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        self.import_one_each(connection)
        connection.execute("""
            CREATE TRIGGER reject_regional BEFORE INSERT ON regional_price
            BEGIN SELECT RAISE(ABORT, 'test failure'); END
        """)
        with self.assertRaises(sqlite3.IntegrityError):
            self.import_one_each(connection)
        for table in SOURCES:
            self.assertEqual(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 1)

    def test_repository_csvs_have_expected_counts_and_exact_prices(self):
        paths = [ROOT / "data" / "processed" / spec[0] for spec in SOURCES.values()]
        if not all(path.exists() for path in paths):
            self.skipTest("source CSVs have not yet been merged into this checkout")
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        self.assertEqual(import_source_data(connection, ROOT), EXPECTED_ROWS)
        for table, count in EXPECTED_ROWS.items():
            values = connection.execute(
                f"SELECT price, price_cents, source, locator FROM {table}"
            ).fetchall()
            self.assertEqual(len(values), count)
            for price, cents, source, locator in values:
                self.assertEqual(Decimal(price) * 100, cents)
                self.assertTrue(source and locator)
        self.assertEqual(connection.execute(
            "SELECT COUNT(*) FROM province_award WHERE check_status <> '分省表与总表相符'"
        ).fetchone()[0], 62)


if __name__ == "__main__":
    unittest.main()
