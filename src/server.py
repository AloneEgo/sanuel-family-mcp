"""Independent personal-use MCP server for Sanuel Family SQLite data.

Not affiliated with or endorsed by Sanuel Family developers. Provided as-is,
without warranties or guarantees. Set YABUDGET_DB to the actual database path;
the database filename itself can be anything.

Payload policy: responses omit null/empty/default fields (absent `payee` or
`comment` means empty, absent `path` means a root category, absent `hidden`
means visible). This keeps tool results small without losing information.
"""
from __future__ import annotations
import os, sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from typing import Any
from mcp.server.fastmcp import FastMCP
DB_PATH = os.environ.get("YABUDGET_DB", "").strip()
if not DB_PATH:
    raise RuntimeError("Set YABUDGET_DB to your YaBudget SQLite database path")
MAX_LIMIT = 200
_KINDS = {"expense": 1, "income": 2, "transfer": 3, "service": 4}
_LABELS = {v: k for k, v in _KINDS.items()}
mcp = FastMCP("sanuel-budget")

@contextmanager
def get_db():
    """One connection per tool call, always closed (Windows file-handle hygiene)."""
    if not os.path.isfile(DB_PATH):
        raise FileNotFoundError(f"Budget database not found: {DB_PATH}")
    db = sqlite3.connect(DB_PATH, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    try:
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()

def _limit(n):
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_LIMIT:
        raise ValueError(f"limit must be 1..{MAX_LIMIT}")
    return n

def account(db, name):
    r = db.execute("SELECT id,name,currency_code,digits FROM accounts WHERE name=? COLLATE NOCASE", (name.strip(),)).fetchone()
    if r is None:
        raise ValueError(f"Account not found: {name}")
    return r

def _paths(db):
    """Category id -> full 'Parent: Child' path from one query; cycle-safe."""
    rows = db.execute("SELECT id,name,parent_id FROM categories").fetchall()
    names = {r["id"]: r["name"] for r in rows}
    parents = {r["id"]: r["parent_id"] for r in rows}
    paths = {}
    for cid in names:
        chain = []; seen = set(); cur = cid
        while cur in names and cur not in seen:
            seen.add(cur)
            if cur in paths:
                chain.append(paths[cur]); break
            chain.append(names[cur]); cur = parents[cur]
        paths[cid] = ": ".join(reversed(chain))
    return paths

def category_path(db, cid, paths=None):
    return (paths if paths is not None else _paths(db)).get(cid, "")

def validate_date(v, label):
    if v:
        try:
            date.fromisoformat(v)
        except ValueError as e:
            raise ValueError(f"{label} must be YYYY-MM-DD") from e

def _drop_noise(d):
    """Omit null/empty values and a false `hide` flag so the model sees no dead weight."""
    return {k: v for k, v in d.items() if v is not None and v != "" and not (k == "hide" and not v)}

def _category_item(r, paths):
    p = paths.get(r["id"], "")
    item = {"id": r["id"], "name": r["name"]}
    if p and p != r["name"]:
        item["path"] = p
    item["kind"] = _LABELS.get(r["type"], f"unknown:{r['type']}")
    if r["trans_type"] is not None:
        item["trans_type"] = r["trans_type"]
    if r["parent_id"] is not None:
        item["parent_id"] = r["parent_id"]
    if r["hide"]:
        item["hidden"] = True
    return item

def _allocation(r, digits, paths):
    item = {"id": r["category_id"], "name": r["category"]}
    p = paths.get(r["category_id"], "")
    if p and p != r["category"]:
        item["path"] = p
    item["type_code"] = r["category_type"]
    if r["trans_type"] is not None:
        item["trans_type"] = r["trans_type"]
    item["amount_minor"] = r["money"]
    item["amount"] = float(Decimal(r["money"] or 0) / Decimal(digits))
    return item

def _accounts(db):
    return [dict(r) for r in db.execute("SELECT id,name,currency_code,digits FROM accounts WHERE visible=1 ORDER BY name COLLATE NOCASE").fetchall()]

def _categories(db, category_type="all", include_hidden=False):
    k = category_type.strip().lower()
    if k != "all" and k not in _KINDS:
        raise ValueError("category_type must be all, expense, income, transfer or service")
    where = []; args = []
    if k != "all":
        where.append("type=?"); args.append(_KINDS[k])
    if not include_hidden:
        where.append("hide=0")
    sql = "SELECT id,name,type,trans_type,parent_id,hide FROM categories" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY name COLLATE NOCASE"
    paths = _paths(db)
    return [_category_item(r, paths) for r in db.execute(sql, args).fetchall()]

def _duplicates(db, account_name, transaction_date, amount, description="", payee_name="", exclude_transaction_id=0, limit=10):
    """Duplicate preflight: two queries total (transactions + their allocations), no per-row fan-out."""
    a = account(db, account_name); digits = a["digits"] or 100
    try:
        value = Decimal(str(amount))
    except InvalidOperation as e:
        raise ValueError("amount must be numeric") from e
    if not value.is_finite():
        raise ValueError("amount must be finite")
    amount_minor = abs(int((abs(value) * Decimal(digits)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)))
    where = ["r.account_id=?", "r.date=?", "ABS(r.sum)=?"]; args = [a["id"], transaction_date, amount_minor]
    if exclude_transaction_id:
        where.append("r.id<>?"); args.append(exclude_transaction_id)
    if payee_name.strip():
        where.append("(p.name=? COLLATE NOCASE OR EXISTS (SELECT 1 FROM payees p2 WHERE p2.id=p.parent_id AND p2.name=? COLLATE NOCASE))")
        args.extend([payee_name.strip(), payee_name.strip()])
    elif description.strip():
        words = [w.casefold() for w in description.split() if len(w) > 2]
        if words:
            where.append("(lower(r.comment) LIKE ? OR lower(COALESCE(p.name,'')) LIKE ?)")
            args.extend([f"%{words[0]}%", f"%{words[0]}%"])
    sql = ("WITH selected AS (SELECT r.id,r.date,r.time,r.sum,r.type,r.comment,a.name account,p.name payee"
           " FROM register r JOIN accounts a ON a.id=r.account_id LEFT JOIN payees p ON p.id=r.payee_id"
           " WHERE " + " AND ".join(where) + " AND r.flag=0 ORDER BY r.time DESC,r.id DESC LIMIT ?)"
           " SELECT s.*,rc.id allocation_id,c.name category,rc.money FROM selected s"
           " LEFT JOIN reg_cat rc ON rc.register_id=s.id LEFT JOIN categories c ON c.id=rc.category_id"
           " ORDER BY s.time DESC,s.id DESC,rc.id")
    grouped = {}
    for r in db.execute(sql, (*args, limit)).fetchall():
        x = grouped.get(r["id"])
        if x is None:
            x = grouped[r["id"]] = {"transaction_id": r["id"], "date": r["date"], "time": r["time"],
                                    "account": r["account"],
                                    "amount": float(Decimal(r["sum"] or 0) / Decimal(digits)),
                                    "payee": r["payee"], "comment": r["comment"] or "", "categories": []}
        if r["allocation_id"] is not None:
            x["categories"].append({"name": r["category"], "amount": float(Decimal(r["money"] or 0) / Decimal(digits))})
    candidates = list(grouped.values())
    for c in candidates:
        for k in ("payee", "comment"):
            if not c[k]:
                del c[k]
    return bool(candidates), candidates

_SERVICE_TYPES=(3,5)
_TEMPLATE_TYPE=-1

def _invariants(db):
    """Read-only ledger invariant check (mirrors yabudget-invariants.py).

    Returns compact problem dicts; an empty list means the book is consistent.
    Cross-currency transfer pairs are an exchange, not a problem, and are
    excluded from the per-currency net check.
    """
    problems=[]
    def add(check,**fields): problems.append({"check":check,**{k:v for k,v in fields.items() if v is not None}})
    for r in db.execute("""SELECT r.id,r.date,r.sum,COALESCE(SUM(rc.money),0) allocated FROM register r
        LEFT JOIN reg_cat rc ON rc.register_id=r.id WHERE r.type NOT IN (?) GROUP BY r.id
        HAVING r.sum IS NULL OR r.sum<>COALESCE(SUM(rc.money),0) ORDER BY r.id""",(_TEMPLATE_TYPE,)).fetchall():
        add("allocation_sum",id=r["id"],date=r["date"],sum_minor=r["sum"],allocated_minor=r["allocated"])
    for r in db.execute("""SELECT r.id,r.date,r.sum FROM register r WHERE r.type NOT IN (?)
        AND NOT EXISTS(SELECT 1 FROM reg_cat rc WHERE rc.register_id=r.id) ORDER BY r.id""",(_TEMPLATE_TYPE,)).fetchall():
        add("missing_allocation",id=r["id"],date=r["date"],sum_minor=r["sum"])
    tr=db.execute("""SELECT r.id,r.sum,r.connected_id,r.account_id,a.currency_code FROM register r
        JOIN accounts a ON a.id=r.account_id WHERE r.type=2""").fetchall()
    by_id={x["id"]:x for x in tr}; cross=set()
    for x in tr:
        partner=by_id.get(x["connected_id"])
        if partner is None: add("transfer_link",id=x["id"],connected_id=x["connected_id"]); continue
        if partner["connected_id"]!=x["id"]: add("transfer_asymmetric",id=x["id"],connected_id=x["connected_id"])
        if partner["account_id"]==x["account_id"]: add("transfer_same_account",id=x["id"])
        if x["id"]<partner["id"]:
            if x["currency_code"]!=partner["currency_code"]: cross.update((x["id"],partner["id"]))
            elif (x["sum"] or 0)+(partner["sum"] or 0)!=0:
                add("transfer_pair_sum",id=x["id"],partner_id=partner["id"],sum_minor=x["sum"],partner_sum_minor=partner["sum"])
    net={}
    for x in tr:
        if x["id"] not in cross: net[x["currency_code"]]=net.get(x["currency_code"],0)+(x["sum"] or 0)
    for cur,v in sorted(net.items()):
        if v: add("transfer_net",currency=cur,net_minor=v)
    for r in db.execute("PRAGMA foreign_key_check").fetchall():
        add("foreign_key",table=r[0],rowid=r[1],parent=r[2])
    for r in db.execute("""SELECT rc.id,rc.register_id,rc.category_id FROM reg_cat rc
        WHERE NOT EXISTS(SELECT 1 FROM register r WHERE r.id=rc.register_id)
           OR NOT EXISTS(SELECT 1 FROM categories c WHERE c.id=rc.category_id) ORDER BY rc.id""").fetchall():
        add("orphan_allocation",id=r["id"],register_id=r["register_id"],category_id=r["category_id"])
    for r in db.execute("""SELECT r.id,r.date,rc.money,c.name,c.type kind FROM register r
        JOIN reg_cat rc ON rc.register_id=r.id JOIN categories c ON c.id=rc.category_id
        WHERE r.type NOT IN (?) AND ((c.type=1 AND rc.money>0) OR (c.type=2 AND rc.money<0))
        ORDER BY r.id""",(_TEMPLATE_TYPE,)).fetchall():
        add("allocation_sign",id=r["id"],date=r["date"],allocation_minor=r["money"],category=r["name"],category_type=r["kind"])
    for r in db.execute("SELECT id,date,sum FROM register WHERE type NOT IN (?,3,5) AND sum=0 ORDER BY id",(_TEMPLATE_TYPE,)).fetchall():
        add("zero_amount",id=r["id"],date=r["date"])
    today=date.today().isoformat()
    for r in db.execute("SELECT id,date FROM register WHERE type NOT IN (?) AND date>? ORDER BY id",(_TEMPLATE_TYPE,today)).fetchall():
        add("future_date",id=r["id"],date=r["date"])
    return problems

def _ledger_result(db,payload):
    """Attach the post-write invariant verdict; data is already committed, so this reports, never rolls back."""
    problems=_invariants(db)
    payload["invariants_ok"]=not problems
    if problems: payload["invariants_problems"]=problems
    return payload

@mcp.tool()
def check_invariants()->dict[str,Any]:
    """Read-only ledger invariant check: allocation sums, transfer pairing, references, signs, zero sums, future dates. {"ok": true} or {"ok": false, "problems": [...]}."""
    with get_db() as db:
        problems=_invariants(db)
        return {"ok":True} if not problems else {"ok":False,"problems":problems}

@mcp.tool()
def list_accounts()->dict[str,Any]:
    """List visible accounts and currency precision."""
    with get_db() as db: return {"accounts":_accounts(db)}

@mcp.tool()
def list_categories(category_type:str="all",include_hidden:bool=False)->dict[str,Any]:
    """List category hierarchy: all, expense, income, transfer, service. Absent path = root category."""
    with get_db() as db: return {"categories":_categories(db,category_type,include_hidden)}

@mcp.tool()
def list_payees(search:str="",limit:int=50,include_hidden:bool=False)->dict[str,Any]:
    """List counterparties, optionally filtered by substring. Unset contact fields are omitted."""
    limit=_limit(limit); where=[]; args=[]
    if search.strip():
        term=search.strip().replace("\\","\\\\").replace("%","\\%").replace("_","\\_"); where.append("name LIKE ? ESCAPE '\\'"); args.append("%"+term+"%")
    if not include_hidden: where.append("hide=0")
    sql="SELECT id,name,parent_id,phone,url,email,comment,hide FROM payees"+(" WHERE "+" AND ".join(where) if where else "")+" ORDER BY name COLLATE NOCASE LIMIT ?"
    with get_db() as db: return {"payees":[_drop_noise(dict(r)) for r in db.execute(sql,(*args,limit)).fetchall()]}

@mcp.tool()
def get_account_balance(account_name:str)->dict[str,Any]:
    """Read ledger balance as signed register sum, confirmed against app screenshot."""
    with get_db() as db:
        a=account(db,account_name); digits=a["digits"] or 100
        r=db.execute("SELECT COALESCE(SUM(sum),0) minor,COUNT(*) n FROM register WHERE account_id=? AND flag=0",(a["id"],)).fetchone()
        return {"account":a["name"],"currency":a["currency_code"],"balance":float(Decimal(r["minor"])/Decimal(digits)),"balance_minor":r["minor"],"digits":digits,"transaction_count":r["n"]}

@mcp.tool()
def list_transactions(account_name:str="",date_from:str="",date_to:str="",limit:int=20)->dict[str,Any]:
    """List detailed operations, grouping split categories. Dates YYYY-MM-DD. Empty comment/payee keys are omitted."""
    limit=_limit(limit); validate_date(date_from,"date_from"); validate_date(date_to,"date_to")
    where=["r.flag=0"]; args=[]
    if account_name.strip(): where.append("a.name=? COLLATE NOCASE"); args.append(account_name.strip())
    if date_from: where.append("r.date>=?"); args.append(date_from)
    if date_to: where.append("r.date<=?"); args.append(date_to)
    sql="WITH selected AS (SELECT r.* FROM register r JOIN accounts a ON a.id=r.account_id WHERE "+" AND ".join(where)+" ORDER BY r.date DESC,r.time DESC,r.id DESC LIMIT ?) SELECT r.id,r.date,r.time,r.sum,r.type,r.comment,a.name account,a.currency_code,a.digits,p.name payee,rc.category_id,rc.money,c.name category,c.type category_type,c.trans_type FROM selected r JOIN accounts a ON a.id=r.account_id LEFT JOIN payees p ON p.id=r.payee_id LEFT JOIN reg_cat rc ON rc.register_id=r.id LEFT JOIN categories c ON c.id=rc.category_id ORDER BY r.date DESC,r.time DESC,r.id DESC"
    with get_db() as db:
        rows=db.execute(sql,(*args,limit)).fetchall(); paths=_paths(db); grouped={}
        for r in rows:
            x=grouped.get(r["id"])
            if x is None:
                x=grouped[r["id"]]={"id":r["id"],"date":r["date"],"time":r["time"],"amount_minor":r["sum"],"amount":float(Decimal(r["sum"] or 0)/Decimal(r["digits"] or 100)),"register_type":r["type"],"comment":r["comment"] or "","account":r["account"],"currency":r["currency_code"],"payee":r["payee"],"categories":[]}
                if not x["comment"]: del x["comment"]
                if x["payee"] is None: del x["payee"]
            if r["category_id"] is not None: x["categories"].append(_allocation(r,r["digits"] or 100,paths))
        tx=list(grouped.values())[:limit]; return {"transactions":tx,"count":len(tx),"limit":limit}

@mcp.tool()
def transfer_between_accounts(source_account:str,destination_account:str,amount:float,comment:str="",transaction_date:str="")->dict[str,Any]:
    """Create a balanced, linked transfer pair. Amount must be positive; accounts must share currency and precision."""
    try: value=Decimal(str(amount))
    except InvalidOperation as e: raise ValueError("amount must be numeric") from e
    if not value.is_finite() or value<=0: raise ValueError("amount must be positive")
    validate_date(transaction_date,"transaction_date"); transaction_date=transaction_date or date.today().isoformat()
    with get_db() as db:
        src=account(db,source_account); dst=account(db,destination_account)
        if src["id"]==dst["id"]: raise ValueError("source and destination accounts must differ")
        if src["currency_code"]!=dst["currency_code"] or (src["digits"] or 100)!=(dst["digits"] or 100): raise ValueError("Transfers between different currencies/precisions are not supported")
        digits=src["digits"] or 100; minor=int((value*Decimal(digits)).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
        if minor<=0: raise ValueError("amount rounds to zero")
        cats=db.execute("SELECT id,name,trans_type FROM categories WHERE type=3 AND hide=0").fetchall()
        src_cat=next((c for c in cats if c["trans_type"]==1 and dst["name"].casefold() in c["name"].casefold()),None)
        dst_cat=next((c for c in cats if c["trans_type"]==2 and src["name"].casefold() in c["name"].casefold()),None)
        if not src_cat or not dst_cat: raise ValueError("Matching existing transfer categories for both accounts are required; none were created")
        db.execute("BEGIN IMMEDIATE")
        try:
            stamp=datetime.now().strftime("%H:%M:%S")
            cur=db.execute("INSERT INTO register(date,time,sum,account_id,comment,connected_id,rate,type,flag) VALUES(?,?,?,?,?,?,?,?,0)",(transaction_date,stamp,-minor,src["id"],comment.strip(),None,digits*100,2)); out_id=cur.lastrowid
            cur=db.execute("INSERT INTO register(date,time,sum,account_id,comment,connected_id,rate,type,flag) VALUES(?,?,?,?,?,?,?,?,0)",(transaction_date,stamp,minor,dst["id"],comment.strip(),out_id,digits*100,2)); in_id=cur.lastrowid
            db.execute("UPDATE register SET connected_id=? WHERE id=?",(in_id,out_id))
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(out_id,src_cat["id"],-minor,minor))
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(in_id,dst_cat["id"],minor,minor))
            db.commit()
        except Exception: db.rollback(); raise
        return _ledger_result(db,{"success":True,"source_transaction_id":out_id,"destination_transaction_id":in_id,"amount":float(value),"currency":src["currency_code"],"source":src["name"],"destination":dst["name"],"date":transaction_date,"linked":True})

@mcp.tool()
def create_payee(name:str,parent_name:str="")->dict[str,Any]:
    """Create a counterparty only when explicitly requested/confirmed; optional existing parent."""
    name=name.strip()
    if not name: raise ValueError("payee name is required")
    with get_db() as db:
        if db.execute("SELECT 1 FROM payees WHERE name=? COLLATE NOCASE",(name,)).fetchone(): raise ValueError(f"Payee already exists: {name}")
        parent_id=None
        if parent_name.strip():
            row=db.execute("SELECT id FROM payees WHERE name=? COLLATE NOCASE AND hide=0",(parent_name.strip(),)).fetchone()
            if row is None: raise ValueError(f"Existing parent payee not found: {parent_name}")
            parent_id=row["id"]
        uname=name.upper()
        level=1 if parent_id is not None else 0
        cur=db.execute("INSERT INTO payees(name,uname,parent_id,level,hide) VALUES(?,?,?,?,0)",(name,uname,parent_id,level))
        return {"success":True,"id":cur.lastrowid,"name":name,"parent_id":parent_id}

@mcp.tool()
def create_category(name:str,category_type:str,parent_name:str="",trans_type:int|None=None)->dict[str,Any]:
    """Create a category only after explicit confirmation. Type must be expense/income/transfer/service."""
    name=name.strip(); kind=category_type.strip().lower()
    if not name: raise ValueError("category name is required")
    if kind not in _KINDS: raise ValueError("category_type must be expense, income, transfer, or service")
    dbtype=_KINDS[kind]
    if dbtype==3 and trans_type not in (1,2): raise ValueError("transfer category requires trans_type 1 (outgoing) or 2 (incoming)")
    if dbtype!=3 and trans_type is not None: raise ValueError("trans_type is only supported for transfer categories")
    with get_db() as db:
        if db.execute("SELECT 1 FROM categories WHERE name=? COLLATE NOCASE",(name,)).fetchone(): raise ValueError(f"Category already exists: {name}")
        parent_id=None; level=0
        if parent_name.strip():
            parent=db.execute("SELECT id,level,type FROM categories WHERE name=? COLLATE NOCASE AND hide=0",(parent_name.strip(),)).fetchone()
            if parent is None: raise ValueError(f"Existing parent category not found: {parent_name}")
            if parent["type"]!=dbtype: raise ValueError("Parent and child category types must match")
            parent_id=parent["id"];level=(parent["level"] or 0)+1
        cur=db.execute("INSERT INTO categories(name,uname,parent_id,level,type,trans_type,hide) VALUES(?,?,?,?,?,?,0)",(name,name.upper(),parent_id,level,dbtype,trans_type))
        return {"success":True,"id":cur.lastrowid,"name":name,"kind":kind,"type_code":dbtype,"trans_type":trans_type,"parent_id":parent_id}

@mcp.tool()
def update_transaction_date(transaction_id:int,transaction_date:str)->dict[str,Any]:
    """Change the date for a transaction; for a linked transfer, update both ledger rows."""
    validate_date(transaction_date,"transaction_date")
    with get_db() as db:
        row=db.execute("SELECT id,connected_id,type FROM register WHERE id=?",(transaction_id,)).fetchone()
        if row is None: raise ValueError(f"Transaction not found: {transaction_id}")
        ids=[transaction_id]
        if row["type"]==2 and row["connected_id"] is not None: ids.append(row["connected_id"])
        db.execute("BEGIN IMMEDIATE")
        try:
            marks=','.join('?' for _ in ids);db.execute(f"UPDATE register SET date=? WHERE id IN ({marks})",(transaction_date,*ids));db.commit()
        except Exception: db.rollback();raise
        return _ledger_result(db,{"success":True,"transaction_ids":ids,"date":transaction_date})

@mcp.tool()
def delete_transaction(transaction_id:int)->dict[str,Any]:
    """Delete one transaction; linked transfer pair is deleted atomically."""
    with get_db() as db:
        row=db.execute("SELECT id,connected_id,type FROM register WHERE id=?",(transaction_id,)).fetchone()
        if row is None: raise ValueError(f"Transaction not found: {transaction_id}")
        ids=[transaction_id]
        if row["type"]==2 and row["connected_id"] is not None: ids.append(row["connected_id"])
        db.execute("BEGIN IMMEDIATE")
        try:
            marks=','.join('?' for _ in ids);db.execute(f"DELETE FROM register WHERE id IN ({marks})",ids);db.commit()
        except Exception: db.rollback();raise
        return _ledger_result(db,{"success":True,"deleted_ids":ids})

@mcp.tool()
def edit_transaction(transaction_id:int,account_name:str,amount:float,category_allocations:list[dict[str,Any]],payee_name:str="",comment:str="",transaction_date:str="")->dict[str,Any]:
    """Replace a regular expense/income, including multi-category allocation. Refuses transfers and balance fixes."""
    try: value=Decimal(str(amount))
    except InvalidOperation as e: raise ValueError("amount must be numeric") from e
    if not value.is_finite() or value<=0: raise ValueError("amount must be positive")
    if not category_allocations: raise ValueError("at least one category allocation is required")
    validate_date(transaction_date,"transaction_date")
    with get_db() as db:
        old=db.execute("SELECT id,type,account_id,fixbalance FROM register WHERE id=?",(transaction_id,)).fetchone()
        if old is None: raise ValueError(f"Transaction not found: {transaction_id}")
        if old["type"]==2 or old["fixbalance"] is not None: raise ValueError("Transfer/fixbalance records require their dedicated edit operation")
        a=account(db,account_name); digits=a["digits"] or 100
        minor=int((value*Decimal(digits)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        if minor<=0: raise ValueError("amount rounds to zero")
        cats=[]; total=0; expense_kind=None
        for item in category_allocations:
            n=str(item.get('category_name','')).strip()
            try: alloc=Decimal(str(item.get('amount')))
            except (InvalidOperation,TypeError) as e: raise ValueError("each category allocation needs numeric amount") from e
            if not alloc.is_finite() or alloc<=0: raise ValueError("category allocation amounts must be positive")
            cent=int((alloc*Decimal(digits)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
            rows=db.execute("SELECT id,name,type FROM categories WHERE name=? COLLATE NOCASE AND hide=0",(n,)).fetchall()
            if len(rows)!=1 or rows[0]["type"] not in (1,2): raise ValueError(f"Existing unambiguous expense/income category required: {n}")
            if expense_kind is None: expense_kind=rows[0]["type"]
            if rows[0]["type"]!=expense_kind: raise ValueError("All allocations must be same type (all expense or all income)")
            cats.append((rows[0],cent));total+=cent
        if total!=minor: raise ValueError(f"Category allocations sum to {total} minor units; transaction amount is {minor}")
        payee_id=None
        if payee_name.strip():
            p=db.execute("SELECT id FROM payees WHERE name=? COLLATE NOCASE AND hide=0",(payee_name.strip(),)).fetchone()
            if p is None: raise ValueError(f"Existing payee not found: {payee_name}; no payee was created")
            payee_id=p['id']
        sign=-1 if expense_kind==1 else 1; signed=sign*minor; d=transaction_date or date.today().isoformat()
        db.execute("BEGIN IMMEDIATE")
        try:
            previous=db.execute("SELECT category_id,comment FROM reg_cat WHERE register_id=?",(transaction_id,)).fetchall()
            notes={}
            for row in previous:
                if row['comment']:
                    cid=row['category_id']
                    if cid in notes: raise ValueError("Cannot safely preserve multiple comments for the same category; edit comments first")
                    notes[cid]=row['comment']
            for cid in notes:
                if sum(1 for cat,part in cats if cat['id']==cid)!=1 or sum(1 for row in previous if row['category_id']==cid)!=1:
                    raise ValueError("Cannot safely preserve allocation comment for a removed or ambiguous category; edit comments first")
            db.execute("UPDATE register SET date=?,sum=?,account_id=?,payee_id=?,comment=?,rate=?,type=1 WHERE id=?",(d,signed,a['id'],payee_id,comment.strip(),digits*100,transaction_id))
            db.execute("DELETE FROM reg_cat WHERE register_id=?",(transaction_id,))
            db.executemany("INSERT INTO reg_cat(register_id,category_id,money,price,comment) VALUES(?,?,?,?,?)",[(transaction_id,cat['id'],sign*part,part,notes.get(cat['id'])) for cat,part in cats])
            db.commit()
        except Exception:db.rollback();raise
        return _ledger_result(db,{"success":True,"id":transaction_id,"account":a['name'],"amount":float(value),"kind":"expense" if expense_kind==1 else "income","categories":[{"name":cat['name'],"amount":float(Decimal(part)/Decimal(digits))} for cat,part in cats],"payee":payee_name or None,"date":d})

@mcp.tool()
def edit_transfer(transaction_id:int,source_account:str,destination_account:str,amount:float,comment:str="",transaction_date:str="")->dict[str,Any]:
    """Edit both sides of an existing linked transfer pair atomically."""
    try:value=Decimal(str(amount))
    except InvalidOperation as e:raise ValueError("amount must be numeric") from e
    if not value.is_finite() or value<=0:raise ValueError("amount must be positive")
    validate_date(transaction_date,"transaction_date");d=transaction_date or date.today().isoformat()
    with get_db() as db:
        row=db.execute("SELECT id,connected_id,type FROM register WHERE id=?",(transaction_id,)).fetchone()
        if row is None or row['type']!=2 or row['connected_id'] is None:raise ValueError("A linked transfer row is required")
        partner=db.execute("SELECT id,type,connected_id FROM register WHERE id=?",(row['connected_id'],)).fetchone()
        if partner is None or partner['type']!=2 or partner['connected_id']!=transaction_id:raise ValueError("Transfer pair link is inconsistent; no changes made")
        src=account(db,source_account);dst=account(db,destination_account)
        if src['id']==dst['id']:raise ValueError("Accounts must differ")
        if src['currency_code']!=dst['currency_code'] or (src['digits'] or 100)!=(dst['digits'] or 100):raise ValueError("Currency/precision conversion not supported")
        digs=src['digits'] or 100;minor=int((value*Decimal(digs)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        cats=db.execute("SELECT id,name,trans_type FROM categories WHERE type=3 AND hide=0").fetchall()
        outcat=next((c for c in cats if c['trans_type']==1 and dst['name'].casefold() in c['name'].casefold()),None)
        incat=next((c for c in cats if c['trans_type']==2 and src['name'].casefold() in c['name'].casefold()),None)
        if not outcat or not incat:raise ValueError("Matching existing transfer categories are required")
        # the row already sitting on the source account stays the outgoing side
        details=db.execute("SELECT id,account_id FROM register WHERE id IN (?,?) ORDER BY id",(transaction_id,partner['id'])).fetchall()
        out_row=next((x for x in details if x['account_id']==src['id']),details[0]); in_row=next((x for x in details if x['id']!=out_row['id']),details[1])
        db.execute("BEGIN IMMEDIATE")
        try:
            stamp=datetime.now().strftime('%H:%M:%S')
            db.execute("UPDATE register SET date=?,time=?,sum=?,account_id=?,comment=?,type=2,rate=?,fixbalance=NULL,connected_id=? WHERE id=?",(d,stamp,-minor,src['id'],comment.strip(),digs*100,in_row['id'],out_row['id']))
            db.execute("UPDATE register SET date=?,time=?,sum=?,account_id=?,comment=?,type=2,rate=?,fixbalance=NULL,connected_id=? WHERE id=?",(d,stamp,minor,dst['id'],comment.strip(),digs*100,out_row['id'],in_row['id']))
            db.execute("DELETE FROM reg_cat WHERE register_id IN (?,?)",(out_row['id'],in_row['id']))
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(out_row['id'],outcat['id'],-minor,minor))
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(in_row['id'],incat['id'],minor,minor));db.commit()
        except Exception:db.rollback();raise
        return _ledger_result(db,{"success":True,"source_transaction_id":out_row['id'],"destination_transaction_id":in_row['id'],"source":src['name'],"destination":dst['name'],"amount":float(value),"date":d})

@mcp.tool()
def fix_account_balance(account_name:str,target_balance:float,transaction_date:str="",comment:str="")->dict[str,Any]:
    """Record an account balance checkpoint using YaBudget type=5 and fixbalance; creates only the adjustment delta."""
    try:target=Decimal(str(target_balance))
    except InvalidOperation as e:raise ValueError("target_balance must be numeric") from e
    if not target.is_finite():raise ValueError("target_balance must be finite")
    validate_date(transaction_date,"transaction_date");d=transaction_date or date.today().isoformat()
    with get_db() as db:
        a=account(db,account_name);digits=a['digits'] or 100;target_minor=int((target*Decimal(digits)).quantize(Decimal('1'),rounding=ROUND_HALF_UP))
        current=db.execute("SELECT COALESCE(SUM(sum),0) FROM register WHERE account_id=? AND flag=0",(a['id'],)).fetchone()[0]
        delta=target_minor-current
        cat=db.execute("SELECT id FROM categories WHERE name=? AND type=4 AND hide=0",('Фиксация остатка',)).fetchone()
        if cat is None:raise ValueError("Existing service category 'Фиксация остатка' not found")
        db.execute("BEGIN IMMEDIATE")
        try:
            cur=db.execute("INSERT INTO register(date,time,sum,account_id,comment,rate,type,fixbalance,flag) VALUES(?,?,?,?,?,?,5,?,0)",(d,datetime.now().strftime("%H:%M:%S"),delta,a['id'],comment.strip(),digits*100,target_minor));txid=cur.lastrowid
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(txid,cat['id'],delta,abs(delta)));db.commit()
        except Exception:db.rollback();raise
        return _ledger_result(db,{"success":True,"transaction_id":txid,"account":a['name'],"previous_balance":float(Decimal(current)/Decimal(digits)),"balance":float(Decimal(target_minor)/Decimal(digits)),"adjustment":float(Decimal(delta)/Decimal(digits)),"date":d})

@mcp.tool()
def get_transaction_comments(transaction_id:int)->dict[str,Any]:
    """Read transaction-level comment and any category-allocation comments. For linked transfers, returns comments for both entries."""
    with get_db() as db:
        row=db.execute("SELECT id,connected_id,type,comment FROM register WHERE id=?",(transaction_id,)).fetchone()
        if row is None: raise ValueError(f"Transaction not found: {transaction_id}")
        ids=[transaction_id]
        if row["type"]==2 and row["connected_id"] is not None:
            pair=db.execute("SELECT id,connected_id,type,comment FROM register WHERE id=?",(row["connected_id"],)).fetchone()
            if pair is None or pair["type"]!=2 or pair["connected_id"]!=transaction_id:
                raise ValueError("Transfer link is inconsistent; comments not returned")
            ids.append(pair["id"])
        marks=','.join('?' for _ in ids)
        comments={r["id"]:(r["comment"] or "") for r in db.execute(f"SELECT id,comment FROM register WHERE id IN ({marks})",ids).fetchall()}
        allocs={}
        for a in db.execute(f"SELECT rc.register_id,rc.id,rc.comment,c.name category FROM reg_cat rc LEFT JOIN categories c ON c.id=rc.category_id WHERE rc.register_id IN ({marks}) ORDER BY rc.id",ids).fetchall():
            allocs.setdefault(a["register_id"],[]).append({"allocation_id":a["id"],"category":a["category"],"comment":a["comment"] or ""})
        return {"comments":[{"transaction_id":tid,"comment":comments[tid],"category_comments":allocs.get(tid,[])} for tid in ids]}

@mcp.tool()
def search_transaction_comments(query:str,account_name:str="",date_from:str="",date_to:str="",limit:int=50)->dict[str,Any]:
    """Search transaction and category-allocation comments; literal substring match, escaped SQL wildcards."""
    term=query.strip()
    if not term: raise ValueError("query must not be empty")
    limit=_limit(limit); validate_date(date_from,"date_from"); validate_date(date_to,"date_to")
    escaped=term.replace("!","!!").replace("%","!%").replace("_","!_"); pattern=f"%{escaped}%"
    clauses=["r.flag=0","(r.comment LIKE ? ESCAPE '!' OR EXISTS (SELECT 1 FROM reg_cat rx WHERE rx.register_id=r.id AND rx.comment LIKE ? ESCAPE '!'))"]
    args=[pattern,pattern]
    if account_name.strip(): clauses.append("a.name=? COLLATE NOCASE");args.append(account_name.strip())
    if date_from: clauses.append("r.date>=?");args.append(date_from)
    if date_to: clauses.append("r.date<=?");args.append(date_to)
    sql=("WITH selected AS (SELECT r.id,r.date,r.time,r.sum,r.type,r.comment,a.name account,p.name payee,a.currency_code,a.digits"
         " FROM register r JOIN accounts a ON a.id=r.account_id LEFT JOIN payees p ON p.id=r.payee_id WHERE "+" AND ".join(clauses)
         +" ORDER BY r.date DESC,r.time DESC,r.id DESC LIMIT ?)"
         " SELECT s.*,rc.id allocation_id,c.name category,rc.comment acomment FROM selected s"
         " LEFT JOIN reg_cat rc ON rc.register_id=s.id AND rc.comment LIKE ? ESCAPE '!'"
         " LEFT JOIN categories c ON c.id=rc.category_id ORDER BY s.date DESC,s.time DESC,s.id DESC,rc.id")
    with get_db() as db:
        grouped={}
        for r in db.execute(sql,(*args,limit,pattern)).fetchall():
            x=grouped.get(r["id"])
            if x is None:
                x=grouped[r["id"]]={"transaction_id":r["id"],"date":r["date"],"time":r["time"],"account":r["account"],"amount":float(Decimal(r["sum"] or 0)/Decimal(r["digits"] or 100)),"currency":r["currency_code"],"register_type":r["type"],"payee":r["payee"],"comment":r["comment"] or "","matched_category_comments":[]}
                if x["payee"] is None: del x["payee"]
                if not x["comment"]: del x["comment"]
            if r["allocation_id"] is not None:
                x["matched_category_comments"].append({"allocation_id":r["allocation_id"],"category":r["category"],"comment":r["acomment"] or ""})
        out=list(grouped.values()); return {"query":term,"transactions":out,"count":len(out),"limit":limit}

@mcp.tool()
def update_transaction_comment(transaction_id:int,comment:str)->dict[str,Any]:
    """Set or replace a transaction-level comment; linked transfer pair is updated atomically."""
    with get_db() as db:
        row=db.execute("SELECT id,connected_id,type FROM register WHERE id=?",(transaction_id,)).fetchone()
        if row is None: raise ValueError(f"Transaction not found: {transaction_id}")
        ids=[transaction_id]
        if row["type"]==2 and row["connected_id"] is not None:
            pair=db.execute("SELECT id,connected_id,type FROM register WHERE id=?",(row["connected_id"],)).fetchone()
            if pair is None or pair["type"]!=2 or pair["connected_id"]!=transaction_id: raise ValueError("Transfer link is inconsistent; no changes made")
            ids.append(pair["id"])
        db.execute("BEGIN IMMEDIATE")
        try:
            marks=','.join('?' for _ in ids);db.execute(f"UPDATE register SET comment=? WHERE id IN ({marks})",(comment.strip(),*ids));db.commit()
        except Exception: db.rollback();raise
        return {"success":True,"transaction_ids":ids,"comment":comment.strip()}

@mcp.tool()
def update_category_comment(transaction_id:int,category_name:str,comment:str)->dict[str,Any]:
    """Set/replace a comment on an allocation line in reg_cat; category must uniquely match this transaction."""
    with get_db() as db:
        rows=db.execute("SELECT rc.id,c.name FROM reg_cat rc JOIN categories c ON c.id=rc.category_id WHERE rc.register_id=? AND c.name=? COLLATE NOCASE",(transaction_id,category_name.strip())).fetchall()
        if not rows: raise ValueError("No matching category allocation on this transaction")
        if len(rows)>1: raise ValueError("Multiple matching allocations; use update_allocation_comment with allocation_id")
        db.execute("UPDATE reg_cat SET comment=? WHERE id=?",(comment.strip(),rows[0]["id"]))
        return {"success":True,"transaction_id":transaction_id,"allocation_id":rows[0]["id"],"category":rows[0]["name"],"comment":comment.strip()}

@mcp.tool()
def update_allocation_comment(allocation_id:int,comment:str)->dict[str,Any]:
    """Set/replace comment on a specific reg_cat allocation line."""
    with get_db() as db:
        cur=db.execute("UPDATE reg_cat SET comment=? WHERE id=?",(comment.strip(),allocation_id))
        if cur.rowcount==0: raise ValueError(f"Category allocation not found: {allocation_id}")
        row=db.execute("SELECT register_id FROM reg_cat WHERE id=?",(allocation_id,)).fetchone()
        return {"success":True,"transaction_id":row["register_id"],"allocation_id":allocation_id,"comment":comment.strip()}

@mcp.tool()
def get_budget_info()->dict[str,Any]:
    """Compatibility listing of accounts and categories."""
    with get_db() as db: return {"accounts":_accounts(db),"categories":_categories(db)}

@mcp.tool()
def find_duplicate_candidates(account_name:str,transaction_date:str,amount:float,description:str="",payee_name:str="",exclude_transaction_id:int=0,limit:int=10)->dict[str,Any]:
    """Find possible same-account/date/amount/description transactions; read-only preflight before adding."""
    validate_date(transaction_date,"transaction_date")
    if not transaction_date: raise ValueError("transaction_date is required for duplicate check")
    limit=_limit(limit)
    with get_db() as db:
        found,candidates=_duplicates(db,account_name,transaction_date,amount,description,payee_name,exclude_transaction_id,limit)
        return {"possible_duplicates":found,"candidates":candidates,"count":len(candidates)}

@mcp.tool()
def add_transaction(account_name:str,category_name:str,amount:float,comment:str="",transaction_date:str="",payee_name:str="",allow_duplicate:bool=False)->dict[str,Any]:
    """Add ordinary expense/income; detects likely same-account/date/amount/payee/comment duplicates. Review candidates and explicitly set allow_duplicate=true only when the repeat is intentional."""
    try: value=Decimal(str(amount))
    except InvalidOperation as e: raise ValueError("amount must be numeric") from e
    if not value.is_finite() or value<=0: raise ValueError("amount must be positive")
    validate_date(transaction_date,"transaction_date"); transaction_date=transaction_date or date.today().isoformat()
    with get_db() as db:
        if not allow_duplicate:
            found,_=_duplicates(db,account_name,transaction_date,float(value),comment,payee_name,limit=10)
            if found:
                raise ValueError("Possible duplicate transaction(s) found; review candidates and ask the user whether to cancel, correct the date/amount/payee/category, or explicitly confirm with allow_duplicate=true. No transaction was added.")
        a=account(db,account_name); cats=db.execute("SELECT id,name,type FROM categories WHERE name=? COLLATE NOCASE AND hide=0",(category_name.strip(),)).fetchall()
        if not cats: raise ValueError(f"Visible category not found: {category_name}; no category was created")
        if len(cats)!=1: raise ValueError(f"Ambiguous category name: {category_name}; specify an unambiguous existing category")
        cat=cats[0]
        if cat["type"] not in (1,2): raise ValueError("Only expense/income categories supported; transfers need paired-transfer tool")
        digits=a["digits"] or 100; minor=int((value*Decimal(digits)).quantize(Decimal("1"),rounding=ROUND_HALF_UP))
        if minor<=0: raise ValueError("amount rounds to zero")
        signed=-minor if cat["type"]==1 else minor; payee_id=None
        if payee_name.strip():
            p=db.execute("SELECT id FROM payees WHERE name=? COLLATE NOCASE AND hide=0",(payee_name.strip(),)).fetchone()
            if not p: raise ValueError(f"Existing payee not found: {payee_name}; no payee was created. Choose an existing payee or confirm adding one separately.")
            payee_id=p["id"]
        db.execute("BEGIN IMMEDIATE")
        try:
            cur=db.execute("INSERT INTO register(date,time,sum,account_id,payee_id,comment,rate,type,flag) VALUES(?,?,?,?,?,?,?,0,0)",(transaction_date,datetime.now().strftime("%H:%M:%S"),signed,a["id"],payee_id,comment.strip(),digits*100)); txid=cur.lastrowid
            db.execute("INSERT INTO reg_cat(register_id,category_id,money,price) VALUES(?,?,?,?)",(txid,cat["id"],signed,minor)); db.commit()
        except Exception: db.rollback(); raise
        return _ledger_result(db,{"success":True,"id":txid,"kind":"expense" if cat["type"]==1 else "income","amount":float(value),"currency":a["currency_code"],"account":a["name"],"category":cat["name"],"payee":payee_name.strip() or None,"date":transaction_date})

if __name__=="__main__": mcp.run()
