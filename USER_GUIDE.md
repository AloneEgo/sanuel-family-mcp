# Работа с бюджетом через ИИ / Using the budget MCP with AI

**Примечание / Note:** This is an independent personal-use project for Sanuel Family, not affiliated with its developers. It is provided as-is without guarantees or support commitments. / Независимый проект для личного использования с Sanuel Family; не связан с разработчиками приложения и предоставляется «как есть», без гарантий и обязательств по поддержке.

## Русский

Пишите ИИ обычным языком. Например:

- **Посмотреть данные:** «Сколько на счёте Сбер Олег?», «Покажи последние 10 операций по счёту Кошелёк Олег», «Найди контрагента Пятерочка», «Покажи категории расходов».
- **Добавить операцию:** «Добавь сегодня расход 450 ₽ со счёта Сбер Олег, категория Продукты, Пятерочка»; доход задайте соответствующей категорией дохода. Перед записью сервер ищет совпадения по тому же счёту, дате и сумме, уточняя поиск по указанному существующему контрагенту или первому значимому слову описания. При вероятном совпадении запись блокируется и возвращаются кандидаты. ИИ должен показать их и спросить: отменить, изменить дату/сумму/контрагента/категорию или добавить повтор. Флаг `allow_duplicate=true` разрешён только после явного подтверждения пользователя.
- **Перевести деньги:** «Переведи 2 000 ₽ со счёта Сбер Олег на Кошелёк Олег».
- **Создать справочник:** «Создай контрагента Новый магазин» или «Создай категорию Кофейни как расход» — ИИ должен сначала запросить явное подтверждение.
- **Исправить запись:** укажите ID операции или достаточно точные признаки (счёт, дата, сумма, контрагент); затем попросите поменять дату, детали/сумму и распределение по категориям либо удалить её.
- **Обновить остаток:** «Зафиксируй фактический остаток 12 345,67 ₽ на счёте Сбер Олег».
- **Прочитать/найти комментарий:** «Покажи комментарий операции 1234», «Найди операции с комментарием “деловой обед”».
- **Добавить/изменить/очистить комментарий:** «Установи комментарий операции 1234: “возмещение клиента”», «Очисти комментарий операции 1234». Для покупки с разбивкой по категориям ИИ может изменить комментарий конкретной строки распределения; комментарий связанного перевода применяется к обеим сторонам.

### Что умеет сервер

Сервер предоставляет чтение счетов, остатков, истории, категорий и контрагентов; добавление расходов/доходов; парные переводы; создание категорий и контрагентов; смену даты; редактирование и удаление операций; фиксацию остатка. Отдельно можно проверить целостность книги (`check_invariants`, только чтение); ответ любой записи в книгу содержит `invariants_ok`, а при нарушении — `invariants_problems`.

### Важно

- Операции добавления, редактирования и удаления меняют финансовую базу. Просите ИИ выполнить их явно; после записи попросите проверить результат.
- Если категория или контрагент не найдены, ИИ должен показать подходящие существующие варианты и предложить создание нового, затем дождаться вашего выбора.
- Переводы поддерживаются только между счетами с одинаковыми валютой и точностью, если в базе есть соответствующие категории перевода.
- При редактировании покупки с несколькими категориями суммы распределения должны в точности складываться в сумму операции.
- Фиксация остатка создаёт корректирующую запись. Сверяйте предложенный счёт и сумму до подтверждения.
- Делайте резервную копию базы и сначала проверяйте MCP на копии.

## English

Talk to the AI in ordinary language. For example:

- **Read data:** “What is the balance of Sber Oleg?”, “Show the latest 10 transactions for Wallet Oleg”, “Find the payee Pyaterochka”, “List expense categories.”
- **Add an entry:** “Add today’s 450 RUB expense from Sber Oleg, category Groceries, payee Pyaterochka.” Use an income category for income. Before inserting, the server checks the same account, date and absolute amount, narrowing by supplied existing payee or the first meaningful description word. If candidates are found, the AI must show them and ask: cancel, correct transaction details, or record an intentional repeat. Pass `allow_duplicate=true` only after explicit user confirmation.
- **Transfer money:** “Transfer 2,000 RUB from Sber Oleg to Wallet Oleg.”
- **Create a reference item:** “Create a payee New Shop” or “Create Coffee Shops as an expense category.” The AI should ask for explicit confirmation first.
- **Correct an entry:** Provide its ID or precise identifying details (account, date, amount, payee), then ask to change the date, details/amount/category allocations, or delete it.
- **Reconcile a balance:** “Record the actual balance of 12,345.67 RUB for Sber Oleg.”
- **Read/search comments:** “Show the comment on transaction 1234”, “Find transactions with comment ‘business lunch’”.
- **Add/edit/clear a comment:** “Set comment on transaction 1234 to ‘client reimbursement’”, “Clear the comment on transaction 1234”. For split purchases, a comment can be set on a particular category allocation; linked-transfer transaction comments update both sides.

### What the server can do

The server provides account/balance/history/category/payee reads, expense/income creation, paired transfers, reference-data creation, date/edit/delete operations, balance reconciliation, and comment read/search/update/clear. Expense/income creation has a duplicate preflight and blocks likely repeats unless the user explicitly confirms `allow_duplicate=true`. Integrity can be checked separately (`check_invariants`, read-only); every ledger write reports `invariants_ok` and, when false, `invariants_problems`.

### Important

- Add/edit/delete operations change financial data. Ask the AI explicitly and verify the result after each write.
- If a category or payee is missing, the AI should suggest suitable existing options and offer creating a new one, then wait for your choice.
- Transfers require matching currency/precision and corresponding transfer categories in the database.
- For split-category edits, allocations must sum exactly to the transaction total.
- Balance reconciliation writes an adjustment entry. Verify the account and target amount before confirming.
- Back up the database and test against a copy first.
