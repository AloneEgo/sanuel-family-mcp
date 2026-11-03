# Sanuel Budget MCP Server

**Документация:** [Русский](#русский) | [English](#english)

Локальный MCP-сервер для чтения и управления данными Sanuel Family / YaBudget в SQLite. / Local MCP server for reading and managing Sanuel Family / YaBudget data stored in SQLite.

> **Предупреждение / Warning:** сервер изменяет финансовые записи. Сначала сделайте резервную копию и проверьте запись на отдельной копии базы. / This server modifies financial records. Back up the database and test writes against a disposable copy first.

## Documentation / Документация

Это единый README репозитория: сначала раздел на русском, затем на английском. Подробные примеры и перечень инструментов находятся в [USER_GUIDE.md](USER_GUIDE.md) и [FUNCTIONS.md](FUNCTIONS.md). This is the repository's single README: Russian first, then English. See the focused [user guide](USER_GUIDE.md) and [tool reference](FUNCTIONS.md) for examples and complete tool descriptions.

---

# Русский

## Возможности

Сервер предоставляет инструменты MCP для чтения счетов, остатков, категорий, контрагентов и истории операций; добавления расходов и доходов; переводов между счетами; создания категорий и контрагентов по явному запросу; изменения дат, редактирования и удаления операций; фиксации остатка; чтения, поиска и изменения комментариев операций и строк распределения по категориям. Полный перечень и указание операций записи — в [FUNCTIONS.md](FUNCTIONS.md); примеры запросов — в [USER_GUIDE.md](USER_GUIDE.md).

### Защита от возможных дублей

Перед записью расхода или дохода `add_transaction` проверяет операции по тому же счёту, дате и абсолютной сумме. Совпадение может уточняться по существующему контрагенту или первому значимому слову описания. Если найдены возможные дубли, сервер не выполняет запись и возвращает ошибку. ИИ должен показать кандидатов и спросить, отменить ли добавление, изменить данные или намеренно записать повтор. `allow_duplicate=true` разрешено только после явного подтверждения пользователя.

## Требования и установка

- Python 3.10 или новее.
- MCP Python SDK v1 (`mcp>=1.9,<2`); SDK v2 несовместим с используемым импортом FastMCP.
- Совместимая база SQLite Sanuel Family / YaBudget. Схема проверялась на образцах YaBudget 13.6.7; другую версию проверьте на копии базы.

Создайте окружение и установите зависимости:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

В Unix используйте `.venv/bin/python`.

## Настройка Hermes

Укажите абсолютные пути к интерпретатору, скрипту и базе. `YABUDGET_DB` обязателен; путь к базе не зашит в исходный код.

```yaml
mcp_servers:
  sanuel-budget:
    command: "D:/path/to/repository/.venv/Scripts/python.exe"
    args: ["D:/path/to/repository/src/server.py"]
    env:
      YABUDGET_DB: "D:/path/to/YaBudget.db"
```

Убедитесь, что все пути существуют и доступны процессу Hermes. После изменения конфигурации перезапустите процесс Hermes, обслуживающий нужный канал, и проверьте обнаружение инструментов именно в этом канале. Успешный тест MCP из CLI не гарантирует их доступность в Telegram-сессии: проверьте также настройки инструментов Telegram и включение сервера для этой платформы.

## Безопасность и ограничения

- Тестируйте запись только на отдельной временной базе, никогда не на личном бюджете.
- Неизвестные контрагенты и категории не создаются автоматически.
- Переводы требуют совпадающих валюты и точности, существующих категорий перевода и создают связанные записи.
- Суммы распределения по категориям должны точно совпадать с суммой операции.
- Изменение или удаление стороны связанного перевода затрагивает обе записи.
- Фиксация остатка создаёт корректирующую запись; проверьте счёт и целевой остаток до выполнения.
- После записи перечитайте затронутые операции и баланс.
- Не добавляйте в Git базы, выгрузки, резервные копии, логи, секреты и локальные настройки; перед публикацией проверяйте diff и историю.

## Проверка

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

Тесты записи используют отдельную временную базу и изолированные фикстуры; личную базу для тестов не используйте.


```text
src/server.py                       MCP-сервер
tests/test_operations.py            тесты на изолированной SQLite-базе
skills/sanuel-budget-mcp/SKILL.md   рабочий процесс агента
FUNCTIONS.md                        справочник инструментов (RU/EN)
USER_GUIDE.md                       пользовательские примеры (RU/EN)
README.md                           единый README: русский, затем английский
requirements.txt                    зависимость MCP SDK
```

Тесты запускаются командами ниже. Репозиторий разработки — единственный источник истины; разворачивайте runtime-копию только из проверенного исходника. Перед публикацией проверьте тесты, diff, Git-индекс и историю. Не добавляйте базы, выгрузки, резервные копии, логи, секреты, локальные настройки и runtime-копии.

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

## Лицензия

MIT; см. [LICENSE](LICENSE).

---

# English

## Features

The server provides MCP tools to read accounts, balances, categories, payees, and transaction history; add expenses and income; transfer money between accounts; create categories and payees on explicit request; change dates, edit and delete transactions; reconcile balances; and read, search, and update transaction and category-allocation comments. See [FUNCTIONS.md](FUNCTIONS.md) for the full tool list and read/write classification, and [USER_GUIDE.md](USER_GUIDE.md) for example prompts.

### Possible-duplicate protection

Before inserting an expense or income, `add_transaction` checks for entries with the same account, date, and absolute amount. A supplied existing payee or the first meaningful description word may further narrow the candidates. If possible duplicates are found, the server does not write and returns an error. The AI should show the candidates and ask whether to cancel, correct the details, or intentionally record a repeat. Use `allow_duplicate=true` only after explicit user confirmation.

## Requirements and installation

- Python 3.10 or later.
- MCP Python SDK v1 (`mcp>=1.9,<2`); SDK v2 is incompatible with the server's FastMCP import.
- A compatible Sanuel Family / YaBudget SQLite database. The schema was checked against YaBudget 13.6.7 samples; validate other versions on a database copy.

Create a virtual environment and install dependencies:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
```

On Unix, use `.venv/bin/python`.

## Configure Hermes

Set absolute paths to the interpreter, server script, and database. `YABUDGET_DB` is required; no database path is hard-coded in the source.

```yaml
mcp_servers:
  sanuel-budget:
    command: "/absolute/path/to/repository/.venv/bin/python"
    args: ["/absolute/path/to/repository/src/server.py"]
    env:
      YABUDGET_DB: "/absolute/path/to/YaBudget.db"
```

Verify the paths exist and are accessible to Hermes. After changing configuration, restart the Hermes process serving the target channel and check tool discovery in that channel. A successful MCP CLI test alone does not guarantee availability in a Telegram session; also check Telegram's tool settings and ensure this MCP server is enabled for the platform.

## Safety and limitations

- Test writes only against a disposable database, never a personal budget.
- Unknown payees and categories are not created implicitly.
- Transfers require matching currency and precision, existing transfer categories, and create linked entries.
- Category allocations must add up exactly to the transaction total.
- Editing or deleting either side of a linked transfer affects both entries.
- Balance reconciliation creates an adjustment entry; verify the account and target balance first.
- Read back affected transactions and balances after writes.
- Do not commit databases, exports, backups, logs, secrets, or local settings. Review the diff and history before publishing.

## Tests

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -p "test*.py" -v
.venv\Scripts\python.exe -m py_compile src/server.py
```

All write tests must use isolated temporary databases, never a live budget.
