# PayFlow

Money tracking and cash-flow advice for a small business. Phone-first, works in a browser, your books stay on your own computer.

## Run it
- Real business: `start.bat` (Windows) or `./start.sh`, then open http://localhost:8000 and follow the two-minute setup.
- Practice business with four months of made-up data: `start-demo.bat` or `./start-demo.sh`, then open http://localhost:8001 and tap a role. It now has 5 logins, 12 products with barcodes, 2 branches, staff and payroll, an overdue-customer ladder, and sample files in `demo-files/`. Follow `TESTING.md`. `./start-demo.sh --fresh` rebuilds only the demo (never your real books). In the demo, **Payment link** works in practice mode, so no Paystack key is needed and no real money moves.
  - owner / Pay-Flow-Boss-26, manager / Shelf-Stock-Mgr-26, cashier / till2026, accountant / Audit-Books-26
- To use it from a phone on the same Wi-Fi, open `http://<computer's address>:8000`.
- Tests: `python -m pytest -q tests`

## What it does (Phase 1)
- **+ button:** Sold, Spent, Sold on credit, Bought on credit, Customer paid, I paid a supplier, Move money. Amount first, everything else filled in. Undo on every save.
- **Home:** cash today, how many weeks it lasts, warnings, who owes you, who you owe, last 30 days profit.
- **People:** customers and suppliers, credit limits, ageing, how fast each pays, WhatsApp reminder text.
- **Money:** every entry by month, search, filters, sort uncategorised entries.
- **Reports:** profit and loss by month, where the money went, 6-month trend, owner's own money kept apart, CSV for the accountant, a shareable month card with no names on it.
- **Insights:** rule-based findings (late customers, overdue bills, thin cash, cost jumps, owner taking more than profit, till differences, duplicates). Each says exactly why it appeared.
- **Till close:** count the cash, see the difference.
- **Roles:** owner, manager, cashier (sales only), accountant (view only). Passwords hashed, lockout after 5 wrong tries.
- **Backups:** a copy of the books each day in `data/backups` (last 14 kept).

## How the numbers work
- Money is whole kobo. Credit sales count as income on the day of the sale; the payment later is only cash movement. Supplier bills work the same way for costs.
- Payments go to the oldest bill first and cannot be more than what is owed.
- Owner withdrawals and top-ups are not costs or income.
- Transfers between accounts never change profit.

## Not built yet (next phases)
Bank statement import and auto-categorising, reconciliation, repeating costs, the 13-week cash forecast and health score, the Ask chat advisor, WhatsApp sending, offline entry that syncs later, tax tracking, month-end PDF, database migrations (the schema is created at first start; migrations arrive before the schema changes).

## What's new in this version
- **44 business types** in 8 groups (searchable dropdown at sign-up). Each type gets its own starter income and expense categories. You can add your own anytime (Settings > Categories).
- **New sign-up wizard**: 3 steps, live password-strength meter, username suggested for you.
- **New sign-in screen**: remembers your username, shows/hides password, forgot-password help.
- **Change password** (Settings), **owner can reset staff passwords** (Settings > Team).
- **Locked out owner?** `python -m app.cli reset-owner <username> <new password>`
- Quick-action buttons on Home.
- **New look**: dark glass theme with neon accents (Settings > Look switches Auto / Light / Dark) and a multi-column dashboard on desktop.
- **Neo-Futurist redesign** (Obsidian and Electric Lime): flat layered surfaces, mono figures, an editorial home with a cash timeline you can hover, and a command palette. Press **Ctrl/Cmd + K** (or `/`) anywhere to search people, jump to a page or record something.
- **Financial command centre**: balance history with D/W/M/Y periods and hover details, financial health score (with its formula shown), sales/costs/credit modules that open the underlying entries, expandable insights, and a Reports > Analytics tab (cash in vs out, 8-week projection once there are 8 weeks of records, money flow, category comparisons, ageing, accounts, activity heatmap).
- If the screen looks old after an update, hold Shift and reload once. Updated versions now tell the browser not to reuse old files.
- **Bank statement import** (Money > Import statement, or Settings, or Ctrl/Cmd+K): add a CSV from your bank, check each line, and import. Categories are suggested from what you have already filed, lines already in your books are unticked, and nothing is saved until you confirm.
- **Repeating costs** (Settings, or Home > Coming up): rent, salaries and subscriptions. PayFlow reminds you, warns when upcoming costs could outrun your cash, and records the cost only when you tap Paid.

## v6: Chase payments and month-end pack
- **Chase late payments** (People > Customers, or Ctrl/Cmd+K): late customers ranked by amount and age, with a polite/firm/final WhatsApp message each. Nothing is sent automatically; reminders are logged so you see who was already nudged.
- **Month-end pack** (Reports > Report, or Ctrl/Cmd+K): printable profit and loss, cash balances, debt ageing for an accountant. Use "Print or save as PDF".

## v7: Bank check (reconciliation)
Money > Bank check (or Ctrl/Cmd+K): add a bank statement CSV and see what matches, what is on the bank but missing from your books (one tap to add), and what is in your books but not on the bank. Read-only until you choose to import. Also adds a `.gitignore` so `data/` (your real books) never reaches GitHub.

## v8: Ask PayFlow + sign in / create account links
- **Ask PayFlow** (Reports > Ask, `#/ask`, or Ctrl/Cmd+K): plain questions such as "Who owes me the most?", "Can I afford a ₦300,000 stock order?", "Why was this month weaker than last month?", "What was my profit last month?". Answers are rule-based, worked out in code from your entries, with the figures and links to what they used. No AI service is needed and nothing is guessed. Suggested questions adapt to your books (late customers, bills due, repeating costs).
- Sign in page has **Create an account**, and the setup page has **Sign in**.

## v9: Back up, restore, reset
- Settings > **Back up my data** (owner only) downloads a consistent copy of your books.
- `python -m app.cli backup [folder]`, `python -m app.cli restore <file>`, `python -m app.cli reset` (always takes a safety copy first, asks you to type CLEAR, and refuses to touch the practice business).
- PayFlow also keeps a daily copy of the last 14 days in `data/backups/` on its own.

## v10: offline, scenarios, watch-dog, scores, invoices, VAT, activity log
- **Offline entry + install**: sales and costs typed with no network are kept on the phone and uploaded once you are back online (each carries a key, so nothing is recorded twice). A small pill shows when you are offline or uploading. PayFlow can be installed to the home screen (PWA, icons and shortcuts included).
- **What if…?** (Reports > What if, or Ctrl/Cmd+K): customers pay late, a big purchase, a new monthly cost, or your own weekly sales estimate, shown week by week for 12 weeks. Built only from money already owed, bills and repeating costs, and labelled as the cautious view.
- **Watch-dog**: probable duplicate entries and unusually large costs appear in Insights.
- **Reliability tags** on People (A to D from how often they paid on time).
- **Printable invoices**: on a customer's open invoice, Print / send gives a clean invoice to save as PDF or send on WhatsApp.
- **VAT estimate** (Settings) and **Activity log** (Settings, owner only).

Not built yet (need outside accounts or servers): hosted multi-business, live bank feeds, online payments (Paystack/Flutterwave), two-step sign-in, translations.

## v11: hardening and everyday tools
- **Security**: role matrix tests for every role, bad-input and injection tests, security headers (no framing, no sniffing), same-time login for unknown users, `PAYFLOW_SECURE_COOKIES=1` for HTTPS, notes length-capped. **Two-step sign-in** (authenticator app, Settings > Two-step sign-in) for any account. **Integrity check** runs inside Insights and at `/api/integrity` (owner): balances recomputed in plain SQL, transfers, overpaid invoices.
- **Migrations (Alembic)**: `migrations/` with numbered steps; PayFlow upgrades the database on start and takes a daily backup first. Existing v1–v10 databases upgrade in place. New: speed indexes.
- **Speed**: home 1.3s to 0.3s and cash flow 1.2s to 0.1s with 50,000 entries.
- **Edit an entry** (tap an entry > Edit; old values are logged), **receipts** for cash sales (print or share), **Morning brief** and **Who sold what** (per person, with cash counted at close), **Get set up** checklist on Home (owner).
- **Stock** (Home > Stock): products with cost and price, sell and restock, count/adjust, low-stock warnings, profit per item. Undoing a sale puts the stock back. The till never sees costs or profit.

## v12: Your assistant
- **Your assistant** (Home > 🤖 Assistant, or Ctrl/Cmd+K): agents look at your books and put suggestions in an inbox. Nothing is sent or changed until you approve it.
- **Collections agent**: late customers (not reminded in the last 3 days) get a ready message in the right tone. Approve opens WhatsApp and logs the reminder; Skip drops it. Suggestions expire after 7 days.
- **Morning brief agent**: one short note per day from your own numbers.
- **Optional free AI wording (Groq)**: owner pastes a key in Your assistant > Settings. The AI may only reword; if its text drops or changes the name, amount or days, it is discarded and the standard wording is used. A daily cap (120 calls) protects the free allowance, and any Groq error falls back silently.
- Runs when someone opens the assistant each day, or on "Check now". No background scheduler is needed yet.
- The Groq key is stored in the settings table, so treat database backups as secret.
- Groundwork for multi-business hosting (tenancy, Postgres) is included but off by default. Docker/HTTPS guide and signup screens are not finished yet.

## v13: Bookkeeper agent and "Say it"
- **Bookkeeper agent**: finds entries with no category, matches them from your past habits and keyword rules, and uses AI (if a Groq key is set) only for the rest. One suggestion lists every entry with its proposed category; untick any you disagree with, then apply. AI answers are checked: unknown ids, or an income category on money out, are discarded. Entries changed since the suggestion are left alone.
- **Say it** (Home, Assistant, or Ctrl/Cmd+K): type "Sold 3 bags of rice to Ade, 150k". PayFlow reads amount, in/out, customer, day (today or "yesterday"), and category, shows a draft, and saves only when you tap Save. Amounts come only from your own words ("3 bags" is not money; "150k", "N45,000", "₦1.5m" are). If two amounts appear it asks which. AI, if available, may only decide in-or-out. Sales on credit are pointed to "On credit".

## v14: Hosting many businesses
- **Many businesses on one site** (off by default): each business gets its own address (`name.yourdomain.com`) and its own private database (a Postgres schema, or a SQLite file). One business can never see another's books; sessions, passwords and login lockouts are per business.
- **Sign-up on the main address**: "Create your business" with a web address check, then the owner is signed in once automatically. "Find my business" takes a returning owner to their address.
- **Updates are safe**: on start, every business is upgraded to the newest layout (SQLite files get a safety copy first).
- **Backups**: `python -m app.cli backup-all [folder]` saves everything (one dump on Postgres, one file per business on SQLite) and keeps the newest 14. `reset-owner <username> <password> <business-address>` works for hosted owners.
- **Deploy**: `Dockerfile`, `docker-compose.yml` (Postgres + app + automatic HTTPS + nightly backups) and `Caddyfile`. Certificates are only issued for the main address and businesses that exist. Follow `DEPLOY.md`.
- The Docker image build and real certificates were not run where this was built; everything else (including the Postgres schema setup) was tested.

## v15: Desktop, keyboard and screen-reader pass
- **Wide screens**: Money, People and Reports get a "Right now" side panel (cash, owed to you, you owe, and what needs you today) from 1180px wide. Phones are unchanged.
- **Keyboard and screen readers**: a "Skip to content" link; each page sets its tab title and moves focus to the page; pop-up sheets take focus, keep Tab inside, close with Esc and give focus back to the button you used; messages are announced.
- **Contrast**: the light theme's orange, amber and blue text now meet WCAG AA. An automated check (axe-core, WCAG A and AA) runs clean on Home, Money, People, Till, Reports, Ask, Assistant, Stock and What-if, in light and dark, on phone and desktop.
- **Fix**: the morning brief now lists what needs attention (it always said "Nothing needs you today" before).
Automated checks do not catch everything; try the app with a screen reader and keyboard only before claiming full accessibility.

### v15 fix: Your assistant screen
- Rebuilt the layout (cards, message box, approve/skip buttons, settings). The old version reused a list-row style by mistake, so buttons were squeezed and text overlapped.
- One "Sort entries" suggestion at a time: a newer list replaces an older one, so the same entry is never shown twice. An unread morning brief refreshes with the latest facts. "1 day late" is now singular.

## v16: Billing (hosted sites)
- Free trial (14 days), then pay through Paystack (test mode first). Plans: 1 month, or 12 months for 10. If unpaid: 7 days' grace, then **read-only** (view and download only). Nothing is deleted.
- Safe by design: the server sets the price; a payment is only applied after asking Paystack again (status, currency, amount); the same payment never counts twice; webhooks must carry a valid Paystack signature.
- Owner screen "Billing and plan", a banner when the plan needs attention, and `python -m app.cli billing` / `billing-grant <address> <days>` for support.
- Offline entries saved on a phone are kept (not discarded) while a business is paused.
- Not tested against Paystack's live servers (they cannot be reached from where this was built): Paystack's answers are faked in the tests. Do the test-mode walk-through in DEPLOY.md before charging anyone.

## v17: The daily round (assistant works without being opened)
- `python -m app.cli daily` runs every business's daily assistant check: it prepares the morning note, late-payer reminders and entries to sort. It **only prepares**: nothing is sent, and a person still approves everything.
- On the hosted setup a new `daily` service in `docker-compose.yml` does this automatically (it looks every 3 hours; each business is processed once per day, and businesses whose plan has lapsed are skipped). One business failing never stops the others.
- On a single-business install, run it from cron if you like (for example `0 6 * * * cd ~/Documents/ai/payflow && .venv/bin/python -m app.cli daily`), or just open the assistant: it still checks on first open each day.

## v18: Everything on the wish list
- **Sell from stock on the till**: cashiers tap "Sell from stock", search, tap a product, record the sale. They never see cost or profit.
- **Weekly report card**: Reports > Weekly report. Money in/out, profit vs last week, cash, who owes you, what needs you. Print/PDF, WhatsApp or email.
- **Email**: invoices and the report card (needs the SMTP settings; 30 a day per business).
- **Customers pay online**: "Payment link" on an invoice; the customer pays on Paystack with the business's own key; PayFlow records it once.
- **WhatsApp entry**: message "Sold 3 bags of rice to Ade, 150k", reply YES to save. Linked numbers only.
- **Live bank feed (Mono)**: connect a bank, pull the latest, review like an uploaded statement.
- **Automatic renewal + receipts / tax invoices** for subscriptions.
- **Operator console** at /operator.
- **Languages**: Pidgin, Yorùbá, Hausa and Igbo for the main screens. First drafts: please have a native speaker check them.
- Nothing from outside (Paystack, WhatsApp, Mono, email) could be reached while building this, so those parts are tested with simulated replies. See DEPLOY.md for the test-first steps.

### Trying the operator console on your computer
The operator console only exists on the hosted (multi-business) site, so it will say "not turned on" on `./start.sh` or `./start-demo.sh`.
Put `PAYFLOW_OPERATOR_PASSWORD=<12+ characters>` in `.env`, run `./start-hosted.sh`, and open http://localhost:8002/operator.


## v19: import, statements, receipts, branches, payroll, backups
- **Import** (Settings > Import, or Ctrl/Cmd+K): customers, suppliers and products from Excel (.xlsx), CSV or a pasted table. You check a preview first, and amounts owed become opening balances that are never counted as income.
- **Statements:** open a customer or supplier, tap "Statement of account". Print or save as PDF, send on WhatsApp, or email it.
- **Barcodes:** add a barcode to a product, then scan it from "Sell from stock" (camera where the phone supports it, otherwise type it or use a USB scanner).
- **Scan a receipt:** photo to a draft cost that you check and save.
- **Branches:** tag entries to a shop or site, tie a person to one branch, and compare branches in Reports.
- **Staff and payroll (owner only):** salaries, advances, a monthly payroll run and printable payslips.
- **Hosted sites:** off-server encrypted backups, health checks and alerts, and draft Terms and Privacy pages. See DEPLOY.md.
