# Sanuel Budget MCP Server

**Docs:** [English](README.md) | [Русский](README.ru.md)

Local MCP server for Sanuel Family / YaBudget SQLite databases.

> **Warning:** This server mutates financial records. Make a backup and test writes against a disposable database copy before connecting your live budget.

## Requirements

- Python 3.10+
- MCP Python SDK v1 (`mcp<2`; server imports `mcp.server.fastmcp`)
- Compatible YaBudget SQLite database

## Install

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Configure Hermes

Set `YABUDGET_DB` in the process environment or the MCP server `env` configuration. There is no hard-coded database default.

```yaml
mcp_servers:
  sanuel-budget:
    command: "D:/path/to/repo/.venv/Scripts/python.exe"
    args: ["D:/path/to/repo/src/server.py"]
    env:
      YABUDGET_DB: "D:/path/to/YaBudget.db"
```

Restart Hermes, then confirm tool discovery. See [`USER_GUIDE.md`](USER_GUIDE.md) for user prompts and safety notes, and [`FUNCTIONS.md`](FUNCTIONS.md) for the complete tool guide and read/write classification.

## Functions

Read-only: `list_accounts`, `list_categories`, `list_payees`, `get_account_balance`, `list_transactions`, `get_budget_info`.

`find_duplicate_candidates` is a separate read-only preflight tool that returns possible matches for an account/date/amount and optional payee or description clue. `add_transaction` runs this check internally and refuses a likely duplicate unless the caller explicitly supplies `allow_duplicate=true` after the user confirms.

Read comment data: `get_transaction_comments`, `search_transaction_comments`. Comment writes: `update_transaction_comment`, `update_category_comment`, `update_allocation_comment`. Other mutating tools: `add_transaction`, `transfer_between_accounts`, `create_payee`, `create_category`, `update_transaction_date`, `delete_transaction`, `edit_transaction`, `edit_transfer`, `fix_account_balance`.

For `add_transaction`, duplicate detection probes same account/date/absolute amount and narrows by supplied existing payee or first meaningful description word. A candidate returns an error and no write. Show candidate details; ask the user whether to cancel, correct date/amount/payee/category, or intentionally repeat. Only after explicit user confirmation call with `allow_duplicate=true`.

Transaction comments can be read, searched, set/replaced, and cleared. Category-allocation comments can be updated by transaction+category or by allocation ID. A linked transfer comment update changes both ledger rows.

## Write safety / limitations

- Unknown payees/categories are not silently created by transaction entry. Use explicit entity-creation tools only after user confirmation.
- Transfers require matching currency precision and existing transfer categories.
- Multi-category edit allocation must sum exactly to the transaction amount.
- The database field mapping was inferred from YaBudget 13.6.7 samples; validate against copies before using other app versions.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p 'test*.py' -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

Tests must use disposable fixtures; never run mutations against a personal database.

## Agent skill

`skills/sanuel-budget-mcp/SKILL.md` contains safe agent workflows. `FUNCTIONS.md` is the user-facing function reference.

## Security

Do not commit databases, exports, backups, credentials, local environment files, or logs. Review staged changes and repository history before publishing. See `.gitignore`.

## License

MIT; see `LICENSE`.
