# История версий / Changelog

Формат: [Keep a Changelog](https://keepachangelog.com/ru/1.0.0/), версии по [SemVer](https://semver.org/lang/ru/). / Format: Keep a Changelog, versions follow SemVer.

## 1.1.0 — 2026-12-26

### Добавлено / Added

- Инструмент `check_invariants` (только чтение) — проверки книги перенесены из отдельного скрипта в сервер: сумма разнесения равна сумме проводки и разнесение есть, парность переводов (`connected_id` симметричен, счета разные, сумма одно-валютной пары = 0, итог по валюте = 0), FK, сироты `reg_cat`, знак разнесения по типу категории, нулевая сумма только у служебных типов (3, 5), даты не в будущем. Кросс-валютные пары — обмен, не нарушение. / `check_invariants` read-only tool with the ledger checks moved into the server; cross-currency transfer pairs are an exchange, not a violation.
- Изменяющие книгу инструменты возвращают `invariants_ok`, при нарушении — `invariants_problems`. Проверка идёт в том же соединении после коммита (~7 мс на 2 900 проводок) и ничего не откатывает. / Ledger-mutating tools return `invariants_ok` and, when false, `invariants_problems`; the check runs in the same connection after commit and never rolls back.
- `tests/test_invariants.py` — 12 тестов: чистая книга, каждый класс нарушений, ответ мутаций, кросс-валютная пара. / `tests/test_invariants.py` with 12 tests.

## 1.0.0 — 2026-12-26

Первый публичный релиз. / First public release.

### Добавлено / Added

- MCP-сервер `src/server.py` над SQLite-базой Sanuel Family (21 инструмент). / MCP server `src/server.py` over a Sanuel Family SQLite database (21 tools).
- Чтение: `list_accounts`, `list_categories`, `list_payees`, `get_account_balance`, `list_transactions`, `get_budget_info`, `get_transaction_comments`, `search_transaction_comments`, `find_duplicate_candidates`.
- Запись: `add_transaction`, `transfer_between_accounts`, `create_payee`, `create_category`, `update_transaction_date`, `edit_transaction`, `edit_transfer`, `delete_transaction`, `fix_account_balance`, `update_transaction_comment`, `update_category_comment`, `update_allocation_comment`.
- Проверка возможных дублей перед `add_transaction`: совпадение по счёту, дате и абсолютной сумме, уточнение по контрагенту или описанию; повтор блокируется до явного `allow_duplicate=true`. / Duplicate preflight before `add_transaction`: same account, date and absolute amount, narrowed by payee or description; a repeat is blocked until explicit `allow_duplicate=true`.
- Документация: единый двуязычный `README.md` (RU, затем EN), `USER_GUIDE.md`, `FUNCTIONS.md`, `skills/sanuel-budget-mcp/SKILL.md`, `CHANGELOG.md`, `LICENSE` (MIT).
- Тесты на изолированной временной SQLite-базе: `tests/test_operations.py`, `tests/test_efficiency.py` и запуск без pytest через `tests/run_tests.py`.

### Изменено / Changed

- Лишние поля (`null`, пустые строки, значения по умолчанию) вырезаны из ответов инструментов. / Noise fields (`null`, empty strings, defaults) dropped from tool responses.
- Вместо отдельных языковых файлов — один двуязычный README. / One bilingual README instead of parallel language files.

### Оптимизировано / Optimized

- Один SQLite-коннект на вызов, соединение всегда закрывается до возврата результата. / One SQLite connection per call, always closed before returning.
- Списки строятся за фиксированное число запросов вместо запроса на каждую строку. / Listings build in a fixed number of queries instead of one query per row.

### Безопасность / Safety

- Перед изменяющими вызовами — резервная копия базы и проверка на копии; переводы только между счетами с одинаковой валютой и точностью. / Back the database up and test on a copy before mutating calls; transfers only between accounts with matching currency and precision.
