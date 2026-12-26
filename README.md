# Sanuel Budget MCP

**MCP-сервер, через который ИИ-агент ведёт ваш бюджет в Sanuel Family: читает счета, остатки и историю операций, добавляет расходы, доходы и переводы, правит и сверяет записи — и проверяет целостность книги после каждой записи.** / **An MCP server that lets an AI agent run your Sanuel Family budget: read accounts, balances and transactions; add expenses, income and transfers; edit and reconcile entries — with a ledger invariant check after every write.**

![Sanuel Budget MCP — real tool calls on a demo database](docs/screenshot.png)

*Реальные ответы `src/server.py` на демо-базе со схемой из тестового fixture. / Real responses of `src/server.py` on a demo database built from the test fixture schema.*

Personal-use project for Sanuel Family; independent and not affiliated with its developers. Provided as-is without warranties, promises, or support obligations. / Проект для личного использования с Sanuel Family; независимый и не связанный с разработчиками приложения. Предоставляется «как есть», без гарантий, обещаний и обязательств по поддержке.

**Документация:** [Русский](#русский) | [English](#english)

## Documentation / Документация

Единый README: сначала русский раздел, затем английский. Подробности — в [USER_GUIDE.md](USER_GUIDE.md) и [FUNCTIONS.md](FUNCTIONS.md), история версий — в [CHANGELOG.md](CHANGELOG.md). / This single README presents Russian first, then English. See [USER_GUIDE.md](USER_GUIDE.md), [FUNCTIONS.md](FUNCTIONS.md) and [CHANGELOG.md](CHANGELOG.md) for details.

---

# Русский

## Возможности

Сервер предоставляет инструменты MCP для чтения счетов, остатков, категорий, контрагентов и истории; добавления расходов и доходов; переводов; создания категорий и контрагентов по явному запросу; изменения, удаления и фиксации операций; чтения и изменения комментариев. Полный список — в [FUNCTIONS.md](FUNCTIONS.md); примеры — в [USER_GUIDE.md](USER_GUIDE.md).

### Пример

Спросите агента: «Покажи счета и остаток Main Card». Агент вызывает инструменты и получает:

```text
list_accounts() ->
{"accounts": [{"id": 2, "name": "Cash", "currency_code": "RUB", "digits": 100},
              {"id": 1, "name": "Main Card", "currency_code": "RUB", "digits": 100}]}

get_account_balance("Main Card") ->
{"account": "Main Card", "currency": "RUB", "balance": 4169.5,
 "balance_minor": 416950, "digits": 100, "transaction_count": 4}
```

Дальше — обычными словами: «Добавь сегодня расход 450 ₽ со счёта Main Card, категория Coffee», «Переведи 2 000 ₽ с Main Card на Cash». Остальные запросы — в [USER_GUIDE.md](USER_GUIDE.md).

### Проверка возможных дублей

Перед добавлением расхода или дохода сервер проверяет совпадения по счёту, дате и абсолютной сумме, при наличии уточняя по контрагенту/описанию. При совпадении запись не выполняется. ИИ должен показать найденные записи и спросить: отменить, изменить данные или намеренно добавить повтор. `allow_duplicate=true` допустимо только после явного подтверждения пользователя.

## Установка

- Python 3.10+ и MCP Python SDK v1 (`mcp>=1.9,<2`).
- Совместимая SQLite-база Sanuel Family; проверяйте совместимость схемы на копии.

```powershell
git clone https://github.com/AloneEgo/sanuel-family-mcp.git
cd sanuel-family-mcp
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

На Windows подойдёт `python` или `py -3`; в Unix — `python3 -m venv .venv` и `.venv/bin/python`.

## Настройка Hermes

`YABUDGET_DB` — имя переменной окружения, а не имя базы или требование к названию файла. Укажите в значении переменной фактический путь к SQLite-файлу; имя файла может быть любым.

```yaml
mcp_servers:
  sanuel-budget:
    command: "D:/path/to/repository/.venv/Scripts/python.exe"
    args: ["D:/path/to/repository/src/server.py"]
    env:
      YABUDGET_DB: "D:/path/to/your-budget-file.db"
```

В Unix используйте абсолютные пути вашей системы. Если переменная не задана или путь неверен, сервер не сможет открыть базу. После изменения конфигурации перезапустите Hermes и проверьте инструменты в целевом канале; успешный CLI-тест не гарантирует доступность в Telegram.

## Другие MCP-клиенты

Сервер — обычный stdio MCP-сервер (FastMCP): подходит любой клиент, который умеет запускать команду и передавать ей переменные окружения. Имена ключей различаются, но смысл один: `command` — Python из `.venv`, `args` — путь к `src/server.py`, `env` — `YABUDGET_DB`.

Пример для Claude Desktop (`claude_desktop_config.json`, раздел `mcpServers`):

```json
{
  "mcpServers": {
    "sanuel-budget": {
      "command": "D:/path/to/repository/.venv/Scripts/python.exe",
      "args": ["D:/path/to/repository/src/server.py"],
      "env": {
        "YABUDGET_DB": "D:/path/to/your-budget-file.db"
      }
    }
  }
}
```

В Unix — `/absolute/path/to/repository/.venv/bin/python`; в Cursor и других клиентах действует тот же конфиг (файл и место зависят от клиента). На Windows пути к базе с пробелами и не-ASCII в JSON лучше брать через прямые слэши. Нужен обычный SQLite-файл: зашифрованную базу (в описании программы упомянуто шифрование AES-256) обычный SQLite-драйвер не откроет, поэтому совместимость проверяйте на копии своей базы.

## Безопасность

- Сделайте резервную копию; тестируйте запись только на отдельной копии базы.
- Неизвестные контрагенты и категории не создаются автоматически.
- Переводы требуют совпадающих валюты и точности, а также существующих категорий; создаётся связанная пара записей.
- Суммы распределения должны точно совпадать с суммой операции.
- Изменение или удаление одной стороны перевода затрагивает обе записи.
- Фиксация остатка создаёт корректирующую запись; проверьте счёт и сумму.
- После записи перечитайте операцию и баланс.
- Не добавляйте в Git базы, выгрузки, резервные копии, логи, секреты или личные настройки.

## Проверка и структура

```text
src/server.py                       реализация сервера
tests/test_operations.py            тесты на временной SQLite-базе
tests/test_efficiency.py            тесты числа запросов и компактности ответов
tests/test_invariants.py            тесты проверки целостности книги
tests/run_tests.py                  запуск тестов без pytest
skills/sanuel-budget-mcp/SKILL.md   рабочий процесс агента
FUNCTIONS.md                        справочник инструментов (RU/EN)
USER_GUIDE.md                       примеры запросов (RU/EN)
README.md                           единый двуязычный README
CHANGELOG.md                        история версий (RU/EN)
LICENSE                             MIT
requirements.txt                    зависимость MCP SDK
```

```powershell
# без pytest (в runtime-окружении его может не быть)
.venv\Scripts\python.exe tests/run_tests.py
# либо через unittest
.venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

Тесты записи должны использовать изолированную временную базу. Репозиторий — источник истины; runtime-копии разворачивайте только из проверенного исходника.

## Формат ответов и производительность

- Ответы не содержат «шумовых» полей: `null`, пустые строки и значения по умолчанию опускаются. Отсутствие `payee`/`comment` означает, что они пустые; отсутствие `path` — категория корневая; отсутствие `hidden` — категория видима; `hide=0` у контрагента не выводится. `type_code` в списке категорий опускается, так как полностью определяется полем `kind`.
- Каждый вызов открывает одно соединение SQLite и гарантированно закрывает его; списки строятся за фиксированное число запросов (без запроса на каждую категорию или строку).
- После записи в книгу инструмент возвращает `invariants_ok`; при `false` рядом `invariants_problems` — нарушения (сумма разнесения не равна сумме проводки, битые ссылки и парность переводов, сироты `reg_cat`, знак разнесения не по типу категории, нулевая сумма вне служебных типов, даты в будущем). Полная проверка без записи — `check_invariants`; кросс-валютные пары переводов считаются обменом и ошибкой не являются. Проверка занимает ~7 мс на книге в 2 900 проводок, выполняется после коммита и ничего не откатывает.
- Соединение с базой всегда закрывается до возврата результата.

## Лицензия

MIT; см. [LICENSE](LICENSE). Лицензия не означает поддержку, гарантию или обязательство сопровождать проект.

---

# English

## Features

This independent personal-use MCP server for Sanuel Family reads accounts, balances, categories, payees, and transaction history; adds expenses and income; transfers funds; creates categories and payees on explicit request; edits and deletes entries; reconciles balances; and reads or updates comments. See [FUNCTIONS.md](FUNCTIONS.md) for tools and [USER_GUIDE.md](USER_GUIDE.md) for examples.

### Example

Ask the agent: "Show accounts and the Main Card balance." The agent calls the tools and gets:

```text
list_accounts() ->
{"accounts": [{"id": 2, "name": "Cash", "currency_code": "RUB", "digits": 100},
              {"id": 1, "name": "Main Card", "currency_code": "RUB", "digits": 100}]}

get_account_balance("Main Card") ->
{"account": "Main Card", "currency": "RUB", "balance": 4169.5,
 "balance_minor": 416950, "digits": 100, "transaction_count": 4}
```

Everything else is plain language too: "Add today's 450 RUB expense from Main Card, category Coffee", "Transfer 2,000 RUB from Main Card to Cash". More requests in [USER_GUIDE.md](USER_GUIDE.md).

### Possible duplicate check

Before adding an expense or income, the server checks for matches by account, date, and absolute amount, optionally narrowing by payee/description. A match blocks the write. The AI should show candidates and ask whether to cancel, change details, or intentionally add a repeat. Use `allow_duplicate=true` only after explicit user confirmation.

## Installation

- Python 3.10+ and MCP Python SDK v1 (`mcp>=1.9,<2`).
- A compatible Sanuel Family SQLite database; validate schema compatibility against a copy.

```powershell
git clone https://github.com/AloneEgo/sanuel-family-mcp.git
cd sanuel-family-mcp
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Windows use `python` or `py -3`; on Unix use `python3 -m venv .venv` and `.venv/bin/python`.

## Configure Hermes

`YABUDGET_DB` is an environment-variable name, not the database name or a required filename. Set its value to the actual SQLite path; the file may have any name.

```yaml
mcp_servers:
  sanuel-budget:
    command: "/absolute/path/to/repository/.venv/bin/python"
    args: ["/absolute/path/to/repository/src/server.py"]
    env:
      YABUDGET_DB: "/absolute/path/to/your-database-file.db"
```

Use absolute paths for your platform. If the variable is unset or the path is invalid, the server cannot open the database. Restart Hermes after configuration changes and verify tool discovery in the target channel; CLI success alone does not prove Telegram availability.

## Other MCP clients

The server is a plain stdio MCP server (FastMCP): any client that can launch a command with environment variables works. Key names vary, but the meaning is the same: `command` is the `.venv` Python, `args` is the path to `src/server.py`, `env` carries `YABUDGET_DB`.

Example for Claude Desktop (`claude_desktop_config.json`, the `mcpServers` block):

```json
{
  "mcpServers": {
    "sanuel-budget": {
      "command": "D:/path/to/repository/.venv/Scripts/python.exe",
      "args": ["D:/path/to/repository/src/server.py"],
      "env": {
        "YABUDGET_DB": "D:/path/to/your-budget-file.db"
      }
    }
  }
}
```

On Unix use `/absolute/path/to/repository/.venv/bin/python`; Cursor and other clients use the same block (file and location depend on the client). On Windows prefer forward slashes in JSON paths to the database. A plain SQLite file is required: an encrypted database (the product page mentions AES-256 encryption) will not open with the standard SQLite driver, so verify compatibility against a copy of your database.

## Safety

- Back up the database and test writes only against a separate copy.
- Unknown payees/categories are not created implicitly.
- Transfers need matching currency/precision and existing transfer categories; each creates linked entries.
- Allocation amounts must equal the transaction total.
- Editing/deleting either side of a transfer affects both entries.
- Balance reconciliation creates an adjustment; verify account and amount first.
- Read back changed transactions and balances.
- Do not commit databases, exports, backups, logs, secrets, or personal settings.

## Validation and repository layout

```text
src/server.py                       MCP server implementation
tests/test_operations.py            isolated SQLite tests
tests/test_efficiency.py            query-count and payload-compactness tests
tests/test_invariants.py            ledger invariant check tests
tests/run_tests.py                  test runner that needs no pytest
skills/sanuel-budget-mcp/SKILL.md   agent workflow
FUNCTIONS.md                        tool reference (RU/EN)
USER_GUIDE.md                       usage examples (RU/EN)
README.md                           single bilingual README
CHANGELOG.md                        version history (RU/EN)
LICENSE                             MIT
requirements.txt                    MCP SDK dependency
```

```powershell
# no pytest required (it may be absent from a runtime venv)
.venv/Scripts/python.exe tests/run_tests.py
# or via unittest
.venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

Write tests must use isolated temporary databases. The development repository is the source of truth; deploy runtime copies only from tested source.

## Response shape and performance

- Responses omit noise fields: `null`, empty strings, and defaults are dropped. A missing `payee`/`comment` means empty; a missing `path` means the category is a root; a missing `hidden` means visible; `hide=0` on a payee is not emitted. `type_code` is omitted from category listings because `kind` fully determines it.
- Every call opens one SQLite connection and always closes it; listings cost a fixed number of queries (no query per category or per row), so a wider date range or a larger limit does not multiply round trips.
- Every ledger write returns `invariants_ok`; when false it also returns `invariants_problems` (allocation sum mismatch, broken or unpaired transfers, orphan `reg_cat` rows, allocation sign differs from category type, zero amount outside service types, future dates). The full read-only check is `check_invariants`; cross-currency transfer pairs are an exchange, not a violation. The check costs ~7 ms on a 2,900-entry book, runs after commit, and never rolls back.

## Disclaimer

This independent personal-use project is not affiliated with or endorsed by Sanuel Family developers. It is provided “as is,” without warranties or guarantees. No promises or obligations are made regarding support, updates, or maintenance. Use it at your own risk and keep backups.

## License

MIT; see [LICENSE](LICENSE). The license does not imply endorsement, support, or a warranty.
