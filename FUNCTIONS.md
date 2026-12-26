# Available MCP functions / Доступные функции MCP

This is an independent personal-use project for Sanuel Family, not affiliated with its developers. It is provided as-is without guarantees or support commitments. / Независимый проект для личного использования с Sanuel Family, не связанный с разработчиками приложения; предоставляется «как есть», без гарантий и обязательств по поддержке.

Tool registration depends on the server process configured in Hermes. This reference describes tools implemented in `src/server.py`; verify discovery after restarting Hermes.

| Tool | What it does | Writes data? |
|---|---|---:|
| `list_accounts` | Lists visible accounts and currency precision. / Список видимых счетов и точности валюты. | No |
| `list_categories` | Lists category hierarchy; filter by expense, income, transfer or service. / Категории и иерархия с фильтром по типу. | No |
| `list_payees` | Lists/searches counterparties. / Список и поиск контрагентов. | No |
| `get_account_balance` | Reads a ledger balance. / Читает остаток счёта. | No |
| `list_transactions` | Reads detailed transactions; supports account/date filters, split categories grouped. / История операций с фильтрами; разбитые операции сгруппированы. | No |
| `get_budget_info` | Compatibility listing of accounts and categories. / Совместимый список счетов и категорий. | No |
| `find_duplicate_candidates` | Read-only possible-duplicate lookup by account, date, amount and optional payee/description clue. / Поиск возможного дубля по счёту, дате, сумме и подсказке контрагента или описания (только чтение). | No |
| `check_invariants` | Read-only ledger integrity check: allocation sums, transfer pairing, references, sign consistency, zero sums, future dates. / Проверка целостности книги: суммы разнесения, парность переводов, ссылки, знаки, нулевые суммы, даты в будущем (только чтение). | No |

| `add_transaction` | Adds ordinary expense/income; refuses a likely duplicate unless explicitly confirmed. / Добавляет расход или доход; блокирует вероятный дубль до явного подтверждения. | Yes |
| `transfer_between_accounts` | Creates linked outgoing/incoming transfer entries; same currency and precision required. / Создаёт связанные исходящую и входящую записи; валюта и точность должны совпадать. | Yes |
| `create_payee` | Explicitly creates a counterparty; optional existing parent. / Создаёт контрагента по явному запросу; можно указать существующую родительскую группу. | Yes |
| `create_category` | Explicitly creates an expense/income/transfer/service category; transfers require direction. / Создаёт категорию по явному запросу; для перевода требуется направление. | Yes |
| `update_transaction_date` | Changes an entry date; updates both sides of linked transfer. / Меняет дату; у связанного перевода обновляет обе стороны. | Yes |
| `delete_transaction` | Deletes one entry; linked transfer pair deleted atomically. / Удаляет операцию; парный перевод удаляется целиком. | Yes |
| `edit_transaction` | Replaces ordinary expense/income details, including multi-category allocation. / Изменяет обычный расход/доход, включая распределение по нескольким категориям. | Yes |
| `edit_transfer` | Edits both sides of an existing linked transfer pair. / Изменяет обе стороны связанного перевода. | Yes |
| `fix_account_balance` | Records balance checkpoint and adjustment delta using YaBudget fix-balance fields. / Фиксирует остаток и корректировку штатными полями YaBudget. | Yes |
| `get_transaction_comments` | Reads transaction and category-line comments; returns both entries for linked transfers. / Читает комментарий операции и строк категорий; для связанного перевода возвращает обе записи. | No |
| `search_transaction_comments` | Searches transaction/category comments with optional account and date filters. / Ищет в комментариях операций и категорий с необязательными фильтрами по счёту и датам. | No |
| `update_transaction_comment` | Sets or clears the operation comment; updates both sides of linked transfers. / Задаёт или очищает комментарий операции; у связанного перевода меняет обе стороны. | Yes |
| `update_category_comment` | Sets/clears a comment for the uniquely matching category allocation on one transaction. / Задаёт/очищает комментарий строки указанной категории в операции. | Yes |
| `update_allocation_comment` | Sets/clears a comment using an allocation-line ID returned by comment reading. / Задаёт/очищает комментарий по ID строки распределения, полученному чтением комментариев. | Yes |

## Safety / Безопасность

- Mutating tools change the budget database. Back it up and validate first on a copy. / Изменяющие функции записывают данные в базу. Сделайте резервную копию и сначала проверяйте на копии.
- Do not call create/edit/delete/fix-balance tools unless the user clearly requested that write. / Не вызывайте изменяющие функции без явного запроса пользователя.
- Unknown entities should be discussed with the user: suggest suitable existing choices and offer creation as an explicit alternative. / Если сущность не найдена, предложите подходящие существующие варианты и создание как отдельный вариант; уточните выбор.
- Transfers only support matching currency/precision and existing transfer categories. / Переводы возможны только между совместимыми счетами и при наличии категорий перевода.
- Ledger-mutating tools return `invariants_ok`; when false they also return `invariants_problems` listing violations to report and fix. The check runs after commit and never rolls back. / Изменяющие книгу функции возвращают `invariants_ok`; при `false` рядом `invariants_problems` со списком нарушений. Проверка выполняется после коммита и ничего не откатывает.
- Verify each mutation by reading the affected transaction(s) and balance. / После изменения перечитайте операцию и баланс.
