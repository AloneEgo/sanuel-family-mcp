"""Efficiency / hygiene tests for the sanuel-budget server.

Guards against regressions in:
- query count (no N+1 fan-out per row),
- deterministic connection closing (Windows file-handle hygiene),
- compact JSON payloads (no null/false/default noise).

Run: python tests/run_tests.py
"""
import importlib.util
import os
import sqlite3
import sys
import tempfile
import unittest
import uuid
from pathlib import Path

SERVER = Path(__file__).parents[1] / "src" / "server.py"
sys.path.insert(0, str(SERVER.parent))


def fixture():
    db_path = Path(tempfile.gettempdir()) / f"budget_eff_{uuid.uuid4().hex}.db"
    c = sqlite3.connect(db_path)
    c.executescript('''
    CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,digits INTEGER,currency_code TEXT,visible INTEGER);
    CREATE TABLE categories(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,uname TEXT,parent_id INTEGER,level INTEGER,type INTEGER,trans_type INTEGER,hide INTEGER DEFAULT 0,comment TEXT);
    CREATE TABLE payees(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,uname TEXT,parent_id INTEGER,level INTEGER,phone TEXT,url TEXT,email TEXT,comment TEXT,hide INTEGER DEFAULT 0);
    CREATE TABLE register(id INTEGER PRIMARY KEY AUTOINCREMENT,date DATE,time TEXT,sum INTEGER,account_id INTEGER,payee_id INTEGER,comment TEXT,connected_id INTEGER,rate INTEGER,type INTEGER,fixbalance INTEGER,flag INTEGER DEFAULT 0);
    CREATE TABLE reg_cat(id INTEGER PRIMARY KEY AUTOINCREMENT,register_id INTEGER,category_id INTEGER,money INTEGER,price INTEGER,comment TEXT);
    INSERT INTO accounts VALUES(1,'Test Source',100,'RUB',1),(2,'Test Destination',100,'RUB',1);
    INSERT INTO categories(id,name,uname,parent_id,level,type,trans_type,hide) VALUES
      (1,'Lunch','LUNCH',NULL,0,1,NULL,0),(2,'Groceries','GROCERIES',NULL,0,1,NULL,0),
      (3,'Salary','SALARY',NULL,0,2,NULL,0),(4,'На счет «Test Destination»','',NULL,0,3,1,0),
      (5,'Со счета «Test Source»','',NULL,0,3,2,0),(6,'Фиксация остатка','',NULL,0,4,0,0);
    INSERT INTO payees(name,uname,hide) VALUES('Test Merchant','TEST MERCHANT',0);
    INSERT INTO register(date,time,sum,account_id,payee_id,comment,rate,type,flag) VALUES('2026-11-01','10:00:00',-1000,1,1,'fixture',10000,0,0);
    INSERT INTO reg_cat(register_id,category_id,money,price,comment) VALUES(1,1,-1000,1000,'initial item');
    ''')
    c.commit(); c.close()
    os.environ["YABUDGET_DB"] = str(db_path)
    assert "YaBudget.db" not in str(db_path.resolve())
    spec = importlib.util.spec_from_file_location(f"budget_eff_{uuid.uuid4().hex}", SERVER)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.DB_PATH = str(db_path)
    return m, db_path


def _counting(fn):
    """Run fn() and return (result, queries, connections opened)."""
    real = sqlite3.connect
    opened, count = [], {"n": 0}

    class Counting(sqlite3.Connection):
        def execute(self, *a, **k):
            count["n"] += 1
            return super().execute(*a, **k)

        def executemany(self, *a, **k):
            count["n"] += 1
            return super().executemany(*a, **k)

    def fake(*a, **k):
        k.setdefault("factory", Counting)
        con = real(*a, **k); opened.append(con); return con

    sqlite3.connect = fake
    try:
        result = fn()
    finally:
        sqlite3.connect = real
    return result, count["n"], opened


def _assert_closed(opened):
    for con in opened:
        with unittest.TestCase().assertRaises(sqlite3.ProgrammingError):
            con.execute("SELECT 1")


def _seed_many(p, transactions=40, cats_per_tx=1, extra_cats=60):
    with sqlite3.connect(p) as c:
        c.executemany(
            "insert into categories(name,uname,parent_id,level,type,trans_type,hide) values(?,?,?,?,1,NULL,0)",
            [(f"Child {i}", f"CHILD{i}", 2, 1) for i in range(extra_cats)])
        for i in range(transactions):
            cur = c.execute("insert into register(date,time,sum,account_id,payee_id,comment,rate,type,flag)"
                            " values('2026-11-10','12:00:00',?,1,1,?,10000,0,0)", (-1000, f"tx {i}"))
            txid = cur.lastrowid
            for k in range(cats_per_tx):
                c.execute("insert into reg_cat(register_id,category_id,money,price) values(?,?,?,?)",
                          (txid, 1 + (k % 6), -1000, 1000))


class TestQueryCount(unittest.TestCase):
    def setUp(self):
        self.m, self.p = fixture()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        try:
            self.p.unlink()
        except PermissionError:
            pass

    def test_list_categories_query_count_is_constant(self):
        _seed_many(self.p, transactions=0, extra_cats=80)
        result, q, opened = _counting(lambda: self.m.list_categories())
        self.assertGreaterEqual(len(result["categories"]), 80)
        self.assertLessEqual(q, 4, f"list_categories used {q} queries for 86 categories (N+1)")
        _assert_closed(opened)

    def test_list_transactions_query_count_is_constant(self):
        _seed_many(self.p, transactions=40, cats_per_tx=3)
        result, q, opened = _counting(lambda: self.m.list_transactions(limit=40))
        self.assertEqual(result["count"], 40)
        self.assertGreaterEqual(len(result["transactions"][0]["categories"]), 3)
        self.assertLessEqual(q, 4, f"list_transactions used {q} queries for 40x3 rows (N+1)")
        _assert_closed(opened)

    def test_search_comments_query_count_is_constant(self):
        _seed_many(self.p, transactions=15)
        result, q, opened = _counting(lambda: self.m.search_transaction_comments("tx"))
        self.assertEqual(result["count"], 15)
        self.assertLessEqual(q, 3, f"search_transaction_comments used {q} queries for 15 hits")
        _assert_closed(opened)

    def test_duplicate_probe_query_count_is_constant(self):
        _seed_many(self.p, transactions=10)
        result, q, opened = _counting(
            lambda: self.m.find_duplicate_candidates("Test Source", "2026-11-10", 10.0, "tx"))
        self.assertEqual(len(result["candidates"]), 10)
        self.assertLessEqual(q, 3, f"find_duplicate_candidates used {q} queries for 10 candidates")
        _assert_closed(opened)

    def test_get_budget_info_uses_single_connection(self):
        result, q, opened = _counting(lambda: self.m.get_budget_info())
        self.assertTrue(result["accounts"] and result["categories"])
        self.assertLessEqual(len(opened), 1, "get_budget_info opened multiple connections")
        self.assertLessEqual(q, 5, f"get_budget_info used {q} queries")
        _assert_closed(opened)


class TestPayloadCompactness(unittest.TestCase):
    def setUp(self):
        self.m, self.p = fixture()
        with sqlite3.connect(self.p) as c:
            c.execute("insert into categories(name,uname,parent_id,level,type,trans_type,hide)"
                      " values('Child','CHILD',2,1,1,NULL,0)")
            c.execute("insert into payees(name,uname,hide,phone) values('Rich','RICH',0,'+100')")
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        try:
            self.p.unlink()
        except PermissionError:
            pass

    def test_categories_omit_default_fields(self):
        cats = {c["name"]: c for c in self.m.list_categories()["categories"]}
        self.assertNotIn("hidden", cats["Lunch"], "hidden=false should be omitted")
        self.assertNotIn("trans_type", cats["Lunch"], "trans_type null should be omitted")
        self.assertNotIn("parent_id", cats["Lunch"], "parent_id null should be omitted")
        self.assertEqual(cats["Child"]["path"], "Groceries: Child")

    def test_payees_omit_empty_fields(self):
        payees = {p["name"]: p for p in self.m.list_payees()["payees"]}
        self.assertEqual(set(payees["Test Merchant"]), {"id", "name"})
        self.assertEqual(payees["Rich"]["phone"], "+100")

    def test_category_cycle_does_not_hang(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into categories(id,name,uname,parent_id,level,type,hide)"
                      " values(70,'A','A',71,1,1,0),(71,'B','B',70,1,1,0)")
        cats = {c["id"]: c for c in self.m.list_categories()["categories"]}
        self.assertIn(70, cats)
        self.assertLess(len(cats[70].get("path", "")), 200)


if __name__ == "__main__":
    unittest.main()
