"""Ledger invariant checks inside the server.

Covers the read-only `check_invariants` tool and the `invariants_ok` /
`invariants_problems` fields returned by ledger-mutating tools.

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
    db_path = Path(tempfile.gettempdir()) / f"budget_inv_{uuid.uuid4().hex}.db"
    c = sqlite3.connect(db_path)
    c.executescript('''
    CREATE TABLE accounts(id INTEGER PRIMARY KEY,name TEXT,digits INTEGER,currency_code TEXT,visible INTEGER);
    CREATE TABLE categories(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,uname TEXT,parent_id INTEGER,level INTEGER,type INTEGER,trans_type INTEGER,hide INTEGER DEFAULT 0,comment TEXT);
    CREATE TABLE payees(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,uname TEXT,parent_id INTEGER,level INTEGER,phone TEXT,url TEXT,email TEXT,comment TEXT,hide INTEGER DEFAULT 0);
    CREATE TABLE register(id INTEGER PRIMARY KEY AUTOINCREMENT,date DATE,time TEXT,sum INTEGER,account_id INTEGER REFERENCES accounts(id) ON DELETE CASCADE,payee_id INTEGER REFERENCES payees(id) ON DELETE SET NULL,comment TEXT,connected_id INTEGER,rate INTEGER,type INTEGER,fixbalance INTEGER,flag INTEGER DEFAULT 0);
    CREATE TABLE reg_cat(id INTEGER PRIMARY KEY AUTOINCREMENT,register_id INTEGER REFERENCES register(id) ON DELETE CASCADE,category_id INTEGER REFERENCES categories(id) ON DELETE CASCADE,money INTEGER,price INTEGER,comment TEXT);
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
    spec = importlib.util.spec_from_file_location(f"budget_inv_{uuid.uuid4().hex}", SERVER)
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.DB_PATH = str(db_path)
    return m, db_path


class TestInvariants(unittest.TestCase):
    def setUp(self):
        self.m, self.p = fixture()
        self.addCleanup(self._cleanup)

    def _cleanup(self):
        try:
            self.p.unlink()
        except PermissionError:
            pass

    def _checks(self):
        result = self.m.check_invariants()
        return result, {x["check"] for x in result.get("problems", [])}

    def test_clean_fixture_is_ok(self):
        result, checks = self._checks()
        self.assertEqual(result, {"ok": True})
        self.assertEqual(checks, set())

    def test_ledger_mutation_reports_invariants_ok(self):
        created = self.m.add_transaction("Test Source", "Lunch", 10, "coffee", "2026-11-02", "Test Merchant")
        self.assertTrue(created["invariants_ok"])
        self.assertNotIn("invariants_problems", created)

    def test_entity_creation_does_not_run_ledger_check(self):
        self.assertNotIn("invariants_ok", self.m.create_payee("New Cafe"))

    def test_detects_allocation_sum_mismatch_and_flags_the_next_write(self):
        with sqlite3.connect(self.p) as c:
            c.execute("update reg_cat set money=-900 where register_id=1")
        result, checks = self._checks()
        self.assertFalse(result["ok"])
        self.assertIn("allocation_sum", checks)
        self.assertEqual(result["problems"][0]["id"], 1)
        created = self.m.add_transaction("Test Source", "Lunch", 10, "coffee", "2026-11-02", "Test Merchant")
        self.assertFalse(created["invariants_ok"])
        self.assertIn("allocation_sum", {x["check"] for x in created["invariants_problems"]})

    def test_detects_missing_allocation(self):
        with sqlite3.connect(self.p) as c:
            c.execute("delete from reg_cat where register_id=1")
        _, checks = self._checks()
        self.assertIn("missing_allocation", checks)

    def test_detects_zero_amount_and_bad_sign(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into register(id,date,time,sum,account_id,type,flag) values(2,'2026-11-02','10:00:00',0,1,0,0)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(2,1,0,0)")
            c.execute("update reg_cat set money=1000 where register_id=1")
            c.execute("update register set sum=1000 where id=1")
        _, checks = self._checks()
        self.assertIn("zero_amount", checks)
        self.assertIn("allocation_sign", checks)

    def test_detects_future_date(self):
        with sqlite3.connect(self.p) as c:
            c.execute("update register set date='2099-01-01' where id=1")
        _, checks = self._checks()
        self.assertIn("future_date", checks)

    def test_detects_orphan_allocation(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(999,1,-100,100)")
        _, checks = self._checks()
        self.assertIn("orphan_allocation", checks)

    def test_detects_transfer_link_problems(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(10,'2026-11-02','10:00:00',-500,1,11,10000,2,0)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(11,'2026-11-02','10:00:00',700,2,10,10000,2,0)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(10,4,-500,500)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(11,5,700,700)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(12,'2026-11-02','10:00:00',-300,1,13,10000,2,0)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(13,'2026-11-02','10:00:00',300,1,12,10000,2,0)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(12,4,-300,300)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(13,5,300,300)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(14,'2026-11-02','10:00:00',-400,1,999,10000,2,0)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(14,4,-400,400)")
        _, checks = self._checks()
        self.assertIn("transfer_pair_sum", checks)
        self.assertIn("transfer_same_account", checks)
        self.assertIn("transfer_link", checks)

    def test_cross_currency_transfer_pair_is_not_a_problem(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into accounts values(3,'USD Wallet',100,'USD',1)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(20,'2026-11-02','10:00:00',-2000,1,21,1000000,2,0)")
            c.execute("insert into register(id,date,time,sum,account_id,connected_id,rate,type,flag) values(21,'2026-11-02','10:00:00',2061,3,20,1000000,2,1)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(20,4,-2000,2000)")
            c.execute("insert into reg_cat(register_id,category_id,money,price) values(21,5,2061,2061)")
        result, checks = self._checks()
        self.assertTrue(result["ok"], result)

    def test_transfer_tool_reports_invariants_ok(self):
        created = self.m.transfer_between_accounts("Test Source", "Test Destination", 5, "transfer", "2026-11-02")
        self.assertTrue(created["invariants_ok"])
        self.assertEqual(self.m.check_invariants(), {"ok": True})

    def test_delete_and_edit_report_invariants_ok(self):
        self.assertTrue(self.m.edit_transaction(1, "Test Source", 20,
                        [{"category_name": "Lunch", "amount": 7.5},
                         {"category_name": "Groceries", "amount": 12.5}],
                        "Test Merchant", "updated", "2026-11-03")["invariants_ok"])
        self.assertTrue(self.m.delete_transaction(1)["invariants_ok"])
        self.assertEqual(self.m.check_invariants(), {"ok": True})


if __name__ == "__main__":
    unittest.main()
