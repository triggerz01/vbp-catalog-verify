# -*- coding: utf-8 -*-
"""AI SQL sandbox tests. Run with: python -m unittest src/test_ai_security.py"""
import sqlite3
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import llm


class SafeQueryTests(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        self.conn.executescript("""
            CREATE TABLE manufacturer(manufacturer_id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE user_account(user_id INTEGER PRIMARY KEY, username TEXT);
            CREATE TABLE secret(secret TEXT);
            CREATE VIEW v_selected_full AS SELECT * FROM manufacturer;
            CREATE VIEW v_violation_conflict AS SELECT * FROM manufacturer;
            CREATE VIEW v_catalog_approval_status AS SELECT * FROM manufacturer;
            CREATE VIEW v_catalog_no_approval AS SELECT * FROM manufacturer;
            INSERT INTO user_account VALUES(1, 'admin');
            INSERT INTO secret VALUES('hidden');
        """)
        self.conn.executemany(
            "INSERT INTO manufacturer VALUES(?, ?)",
            ((i, f"m{i}") for i in range(1, 501)),
        )
        self.conn.commit()

    def tearDown(self):
        self.conn.close()

    def run_sql(self, sql, role=None, **limits):
        return llm.execute_safe_query(self.conn, sql, role, **limits)

    def test_public_cannot_read_authenticated_views_or_system_tables(self):
        for name in (*sorted(llm.VERIFY_VIEWS), "user_account",
                     "sqlite_master", "sqlite_schema", "sqlite_temp_master"):
            for reference in (name, f'"{name}"'):
                with self.subTest(name=reference):
                    sql = f"SELECT * FROM {reference}"
                    ok, _ = llm.validate_sql(sql, None)
                    self.assertFalse(ok)
                    with self.assertRaises(llm.UnsafeQueryError):
                        self.run_sql(sql)
        for role in (None, "public", "unknown"):
            with self.subTest(role=role):
                with self.assertRaises(llm.UnsafeQueryError):
                    self.run_sql("SELECT * FROM v_catalog_approval_status", role)

    def test_authenticated_role_can_read_approved_views(self):
        for name in llm.VERIFY_VIEWS:
            with self.subTest(name=name):
                rows, columns, _, truncated = self.run_sql(
                    f"SELECT manufacturer_id FROM {name} ORDER BY manufacturer_id",
                    "researcher",
                )
                self.assertEqual(len(rows), 200)
                self.assertEqual(columns, ["manufacturer_id"])
                self.assertTrue(truncated)
        with self.assertRaises(llm.UnsafeQueryError):
            self.run_sql("SELECT * FROM user_account", "admin")

    def test_cte_and_string_literals_are_not_misclassified(self):
        sql = ("WITH recent AS (SELECT manufacturer_id AS id FROM manufacturer) "
               "SELECT id FROM recent ORDER BY id")
        rows, columns, _, truncated = self.run_sql(sql)
        self.assertEqual(len(rows), 200)
        self.assertEqual((rows[0][0], rows[-1][0]), (1, 200))
        self.assertEqual(columns, ["id"])
        self.assertTrue(truncated)

        sql = ("SELECT 'DROP TABLE user_account; -- LIMIT -1' AS literal, "
               "REPLACE(name, 'm', 'n') FROM manufacturer")
        rows, _, _, truncated = self.run_sql(sql)
        self.assertEqual(len(rows), 200)
        self.assertTrue(truncated)
        self.assertEqual(rows[0], ("DROP TABLE user_account; -- LIMIT -1", "n1"))

    def test_comments_strings_and_negative_limit_cannot_bypass_cap(self):
        statements = (
            "SELECT manufacturer_id FROM manufacturer -- LIMIT 1",
            "SELECT manufacturer_id FROM manufacturer /* LIMIT 1 */",
            "SELECT 'LIMIT 1' AS label FROM manufacturer",
            "SELECT manufacturer_id FROM manufacturer LIMIT -1",
            "SELECT manufacturer_id FROM manufacturer LIMIT 5000",
        )
        for sql in statements:
            with self.subTest(sql=sql):
                rows, _, executed, truncated = self.run_sql(sql)
                self.assertEqual(len(rows), 200)
                self.assertIn("LIMIT 201", executed)
                self.assertTrue(truncated)
        rows, _, _, truncated = self.run_sql("SELECT manufacturer_id FROM manufacturer LIMIT 1")
        self.assertEqual(len(rows), 1)
        self.assertFalse(truncated)
        rows, _, _, truncated = self.run_sql(
            "SELECT manufacturer_id FROM manufacturer", max_rows=17)
        self.assertEqual(len(rows), 17)
        self.assertTrue(truncated)

    def test_writes_and_multiple_statements_are_rejected(self):
        statements = (
            "WITH q AS (SELECT 1) DELETE FROM manufacturer",
            "WITH q AS (SELECT 1) UPDATE manufacturer SET name='x'",
            "SELECT * FROM manufacturer; DROP TABLE manufacturer",
            "SELECT * FROM manufacturer UNION ALL SELECT * FROM user_account",
            "SELECT * FROM pragma_table_info('user_account')",
        )
        for sql in statements:
            with self.subTest(sql=sql):
                with self.assertRaises(llm.UnsafeQueryError):
                    self.run_sql(sql)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM manufacturer").fetchone()[0], 500)

    def test_authorizer_blocks_unknown_tables_and_functions(self):
        # These pass the lightweight lexical check, then SQLite's actual access
        # decisions reject them during compilation.
        for sql in ("SELECT * FROM secret", "SELECT load_extension('x')"):
            with self.subTest(sql=sql):
                self.assertTrue(llm.validate_sql(sql, None)[0])
                with self.assertRaises(llm.UnsafeQueryError):
                    self.run_sql(sql)

        # A previously compiled statement must not bypass the authorizer.
        cached = llm._capped_sql("SELECT * FROM secret", 201)
        self.assertEqual(self.conn.execute(cached).fetchone()[0], "hidden")
        with self.assertRaises(llm.UnsafeQueryError):
            self.run_sql("SELECT * FROM secret")

        # An allowed view name does not authorize a forbidden base table.
        self.conn.execute("DROP VIEW v_catalog_approval_status")
        self.conn.execute(
            "CREATE VIEW v_catalog_approval_status AS SELECT * FROM user_account")
        with self.assertRaises(llm.UnsafeQueryError):
            self.run_sql("SELECT * FROM v_catalog_approval_status", "researcher")

    def test_builtin_collation_allowed_custom_collation_denied(self):
        rows, _, _, truncated = self.run_sql(
            "SELECT name FROM manufacturer ORDER BY name COLLATE NOCASE")
        self.assertEqual(len(rows), 200)
        self.assertTrue(truncated)
        with self.assertRaises(llm.UnsafeQueryError):
            self.run_sql("SELECT name FROM manufacturer ORDER BY name COLLATE custom")

    def test_execution_budget_and_connection_state_restoration(self):
        sql = ("WITH RECURSIVE n(x) AS "
               "(SELECT 1 UNION ALL SELECT x+1 FROM n WHERE x < 100000000) "
               "SELECT COUNT(*) FROM n")
        with self.assertRaises(llm.QueryLimitError):
            self.run_sql(sql, max_vm_steps=5000)
        with self.assertRaises(llm.QueryLimitError):
            self.run_sql(sql, max_vm_steps=5_000_000, timeout_seconds=1e-9)
        self.assertEqual(self.conn.execute("PRAGMA query_only").fetchone()[0], 0)
        self.conn.execute("INSERT INTO manufacturer VALUES(501, 'm501')")
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM manufacturer").fetchone()[0], 501)


if __name__ == "__main__":
    unittest.main()
