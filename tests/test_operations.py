import importlib.util
import sqlite3
import os
import unittest
import sys
import tempfile
import uuid
from pathlib import Path

SERVER = Path(__file__).parents[1] / "src" / "server.py"
sys.path.insert(0, str(SERVER.parent))

def fixture():
    db_path = Path(tempfile.gettempdir()) / f"budget_ops_{uuid.uuid4().hex}.db"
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
    spec=importlib.util.spec_from_file_location(f"budget_{uuid.uuid4().hex}",SERVER)
    m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m); m.DB_PATH=str(db_path)
    return m, db_path

def test_entity_creation_and_duplicate_guard():
    m,p=fixture()
    x=m.create_payee('New Cafe'); y=m.create_category('Dining','expense')
    c=sqlite3.connect(p)
    assert c.execute('select name from payees where id=?',(x['id'],)).fetchone()[0]=='New Cafe'
    assert c.execute('select type from categories where id=?',(y['id'],)).fetchone()[0]==1
    c.close()

def test_edit_date_and_delete():
    m,p=fixture(); assert m.update_transaction_date(1,'2026-11-02')['date']=='2026-11-02'
    assert m.delete_transaction(1)['deleted_ids']==[1]
    c=sqlite3.connect(p); assert c.execute('select count(*) from register').fetchone()[0]==0;c.close()

def test_edit_split_expense():
    m,p=fixture(); r=m.edit_transaction(1,'Test Source',20,[{'category_name':'Lunch','amount':7.5},{'category_name':'Groceries','amount':12.5}],'Test Merchant','updated','2026-11-03')
    c=sqlite3.connect(p); row=c.execute('select date,sum,type,comment from register where id=1').fetchone(); alloc=c.execute('select category_id,money from reg_cat where register_id=1 order by category_id').fetchall()
    assert row==('2026-11-03',-2000,1,'updated'),row; assert alloc==[(1,-750),(2,-1250)],alloc;c.close()

def test_linked_transfer_edit():
    m,p=fixture(); r=m.transfer_between_accounts('Test Source','Test Destination',5,'initial','2026-11-01')
    m.edit_transfer(r['source_transaction_id'],'Test Source','Test Destination',8,'changed','2026-11-03')
    c=sqlite3.connect(p); rows=c.execute('select id,date,sum,connected_id from register where id in (?,?) order by id',(r['source_transaction_id'],r['destination_transaction_id'])).fetchall()
    assert len(rows)==2 and rows[0][1:3]==('2026-11-03',-800) and rows[1][1:3]==('2026-11-03',800)
    assert rows[0][3]==rows[1][0] and rows[1][3]==rows[0][0];c.close()

def test_fix_balance_checkpoint():
    m,p=fixture(); r=m.fix_account_balance('Test Source',25,'2026-11-04')
    c=sqlite3.connect(p); checkpoint=c.execute('select sum,fixbalance,type from register where id=?',(r['transaction_id'],)).fetchone(); total=c.execute('select sum(sum) from register where account_id=1').fetchone()[0]
    assert checkpoint==(3500,2500,5),checkpoint; assert total==2500,total;c.close()


class TestBudgetOperations(unittest.TestCase):
    def setUp(self):
        self.m, self.p = fixture()

    def tearDown(self):
        try: self.p.unlink()
        except PermissionError: pass

    def test_list_transactions_preserves_all_split_allocations_at_limit(self):
        with sqlite3.connect(self.p) as c:
            c.executemany('insert into reg_cat(register_id,category_id,money,price) values(1,1,-1,1)', [() for _ in range(15)])
        result = self.m.list_transactions(account_name='Test Source', limit=1)
        self.assertEqual(result['count'], 1)
        self.assertEqual(len(result['transactions'][0]['categories']), 16)

    def test_list_transactions_limit_counts_transactions_not_allocations(self):
        with sqlite3.connect(self.p) as c:
            c.execute("insert into register(id,date,time,sum,account_id,flag) values(2,'2026-11-02','10:00:00',-500,1,0)")
            c.executemany('insert into reg_cat(register_id,category_id,money,price) values(2,1,-1,1)', [() for _ in range(25)])
        result = self.m.list_transactions(account_name='Test Source', date_from='2026-11-01', date_to='2026-11-02', limit=2)
        self.assertEqual([r['id'] for r in result['transactions']], [2, 1])
        self.assertEqual([len(r['categories']) for r in result['transactions']], [25, 1])

    def test_entity_creation(self):
        x=self.m.create_payee('New Cafe'); y=self.m.create_category('Dining','expense')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute("select name from payees where id=?", (x["id"],)).fetchone()[0], "New Cafe")
            self.assertEqual(c.execute("select type from categories where id=?", (y["id"],)).fetchone()[0], 1)

    def test_duplicate_candidate_probe_does_not_write(self):
        result = self.m.find_duplicate_candidates("Test Source", "2026-11-01", -10.00, "fixture")
        self.assertTrue(result["candidates"])
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute("select count(*) from register").fetchone()[0], 1)

    def test_duplicate_guard_cancel_and_confirm_override(self):
        duplicate = self.m.find_duplicate_candidates("Test Source", "2026-11-01", 10, "fixture")
        self.assertEqual(len(duplicate["candidates"]), 1)
        with self.assertRaisesRegex(ValueError, "[Pp]ossible duplicate"):
            self.m.add_transaction("Test Source", "Lunch", 10, "fixture", "2026-11-01", "Test Merchant")
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute("select count(*) from register").fetchone()[0], 1)
        created = self.m.add_transaction("Test Source", "Lunch", 10, "fixture", "2026-11-01", "Test Merchant", allow_duplicate=True)
        self.assertTrue(created["success"])
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute("select count(*) from register").fetchone()[0], 2)

    def test_date_and_delete(self):
        self.assertEqual(self.m.update_transaction_date(1,'2026-11-02')['date'],'2026-11-02')
        self.assertEqual(self.m.delete_transaction(1)['deleted_ids'],[1])
        with sqlite3.connect(self.p) as c: self.assertEqual(c.execute('select count(*) from register').fetchone()[0],0)

    def test_split_expense_edit(self):
        self.m.edit_transaction(1,'Test Source',20,[{'category_name':'Lunch','amount':7.5},{'category_name':'Groceries','amount':12.5}],'Test Merchant','updated','2026-11-03')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute('select date,sum,type,comment from register where id=1').fetchone(),('2026-11-03',-2000,1,'updated'))
            self.assertEqual(c.execute('select category_id,money from reg_cat where register_id=1 order by category_id').fetchall(),[(1,-750),(2,-1250)])

    def test_edit_preserves_transaction_time(self):
        self.m.edit_transaction(1, 'Test Source', 10, [{'category_name':'Lunch','amount':10}], 'Test Merchant', 'fixture', '2026-11-01')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute('select time from register where id=1').fetchone()[0], '10:00:00')

    def test_edit_preserves_comment_for_retained_allocation(self):
        self.m.edit_transaction(1, 'Test Source', 20, [{'category_name':'Lunch','amount':10},{'category_name':'Groceries','amount':10}], 'Test Merchant', 'fixture', '2026-11-01')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute('select comment from reg_cat where register_id=1 and category_id=1').fetchone()[0], 'initial item')

    def test_edit_rejects_removal_of_commented_allocation_atomically(self):
        with self.assertRaisesRegex(ValueError, 'Cannot safely preserve'):
            self.m.edit_transaction(1, 'Test Source', 10, [{'category_name':'Groceries','amount':10}], 'Test Merchant', 'changed', '2026-11-02')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute('select date,time,sum,comment from register where id=1').fetchone(), ('2026-11-01','10:00:00',-1000,'fixture'))
            self.assertEqual(c.execute('select category_id,comment from reg_cat where register_id=1').fetchall(), [(1,'initial item')])

    def test_transfer_edit(self):
        t=self.m.transfer_between_accounts('Test Source','Test Destination',5,'initial','2026-11-01')
        self.m.edit_transfer(t['source_transaction_id'],'Test Source','Test Destination',8,'changed','2026-11-03')
        with sqlite3.connect(self.p) as c: rows=c.execute('select id,date,sum,connected_id from register where id in (?,?) order by id',(t['source_transaction_id'],t['destination_transaction_id'])).fetchall()
        self.assertEqual((rows[0][1],rows[0][2]),('2026-11-03',-800)); self.assertEqual((rows[1][1],rows[1][2]),('2026-11-03',800))
        self.assertEqual(rows[0][3],rows[1][0]);self.assertEqual(rows[1][3],rows[0][0])

    def test_balance_checkpoint(self):
        r=self.m.fix_account_balance('Test Source',25,'2026-11-04')
        with sqlite3.connect(self.p) as c:
            self.assertEqual(c.execute('select sum,fixbalance,type from register where id=?',(r['transaction_id'],)).fetchone(),(3500,2500,5))
            self.assertEqual(c.execute('select sum(sum) from register where account_id=1').fetchone()[0],2500)

    def test_read_search_and_update_transaction_comment(self):
        self.assertEqual(self.m.get_transaction_comments(1)['comments'][0]['category_comments'][0]['comment'],'initial item')
        found=self.m.search_transaction_comments('initial item',account_name='Test Source')
        self.assertEqual(found['count'],1)
        self.m.update_transaction_comment(1,'taxi receipt')
        self.assertEqual(self.m.get_transaction_comments(1)['comments'][0]['comment'],'taxi receipt')
        self.m.update_transaction_comment(1,'')
        self.assertEqual(self.m.get_transaction_comments(1)['comments'][0]['comment'],'')

    def test_edit_and_clear_category_line_comment(self):
        result=self.m.update_category_comment(1,'Lunch','business meal')
        self.assertEqual(result['comment'],'business meal')
        self.assertEqual(self.m.get_transaction_comments(1)['comments'][0]['category_comments'][0]['comment'],'business meal')
        self.m.update_allocation_comment(result['allocation_id'],'')
        self.assertEqual(self.m.get_transaction_comments(1)['comments'][0]['category_comments'][0]['comment'],'')

    def test_linked_transfer_comment_updates_both(self):
        t=self.m.transfer_between_accounts('Test Source','Test Destination',5,'opening','2026-11-01')
        result=self.m.update_transaction_comment(t['source_transaction_id'],'rent transfer')
        self.assertEqual(len(result['transaction_ids']),2)
        comments=self.m.get_transaction_comments(t['destination_transaction_id'])['comments']
        self.assertTrue(all(row['comment']=='rent transfer' for row in comments))

if __name__ == "__main__":
    unittest.main()

if __name__ == "__main__":
    unittest.main()
