# PayFlow

Money tracking and cash-flow help for small businesses in Nigeria. Phone-first, works in a browser, works without a connection, and your books stay on your own computer or your own server.

The promise: tell it what happened in ten seconds, and it tells you who owes you, how long your cash lasts, and what to do today.

## Try it

| What | Command | Open |
|---|---|---|
| Practice business (made-up data, 5 logins) | `./start-demo.sh` or `start-demo.bat` | http://localhost:8001 |
| Your real business | `./start.sh` or `start.bat` | http://localhost:8000 |
| Hosted site for many businesses | `./start-hosted.sh` (needs `PAYFLOW_OPERATOR_PASSWORD` in `.env`) | http://localhost:8002 |

Practice logins: owner `owner` / `Pay-Flow-Boss-26`, manager `manager` / `Shelf-Stock-Mgr-26`, cashier `cashier` / `till2026`, accountant `accountant` / `Audit-Books-26`. `./start-demo.sh --fresh` rebuilds only the practice business. Follow [TESTING.md](TESTING.md) for a guided tour.

On the same Wi-Fi, open `http://<your computer's address>:8000` from a phone. Run the tests with `python -m pytest -q`.

## What it does

**Every day**
- **Add an entry** in seconds: sold, spent, sold on credit, bought on credit, customer paid, paid a supplier, moved money. Amount first, undo on every save. "Say it" and WhatsApp capture turn a sentence into an entry for you to confirm.
- **Home** leads with who is late, then cash today, how many weeks it lasts, and warnings. Simple mode keeps this short.
- **Chase payments:** ready-written WhatsApp reminders, payment links for invoices, and a statement of account for every customer.
- **Till:** cashiers sell and close the day (count the cash, see the difference). Stock is sold from the till, with barcode scanning.

**When you need it**
- People, ageing, credit limits, invoices, receipts and stock with reorder alerts.
- Bank statement import and reconciliation; optional live bank feed (Mono).
- Reports: profit and loss, trend, where money went, cash forecast, what-if scenarios, month-end pack for the accountant, VAT estimate.
- Branches, staff payroll and advances, receipt photo scan.
- An approval-first assistant: it finds late payers, unsorted entries and daily priorities and queues suggestions. Nothing runs until the owner approves, and every figure is computed in code, never by the AI.

**Running it**
- Roles: owner, manager, cashier (till only), accountant (view only). Hashed passwords, lockout, optional two-step sign-in, audit log.
- Daily backups, one-click download and restore, optional encrypted off-server copies.
- English plus translated screens, keyboard palette (Ctrl/Cmd + K), screen-reader and dark/light support.

## How the numbers work
- Money is whole kobo. Credit sales count as income on the sale day; the payment later is only cash movement. Supplier bills work the same way for costs.
- Payments clear the oldest bill first and cannot exceed what is owed.
- Owner withdrawals and top-ups are not costs or income. Transfers between accounts never change profit.

## Outside services (all off until you add keys)
Groq (assistant wording), Paystack (customer payment links and billing), WhatsApp Business, Mono (bank feed), email (SMTP), S3 (off-server backups). Nothing is sent without a key, and secrets never reach the browser. See [DEPLOY.md](DEPLOY.md) for hosting and [SECURITY.md](SECURITY.md) for how data is protected.

## Status
Built and tested by one person; not yet proven with real businesses. The Terms and Privacy pages are drafts that a Nigerian lawyer must review before you take real customers. Practice payment links never move real money. See [CHANGELOG.md](CHANGELOG.md) for history and [pilot/](pilot/) for the five-shop pilot plan.

If you are locked out as owner: `python -m app.cli reset-owner <username> <new password>`.
