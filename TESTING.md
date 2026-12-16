# Trying out PayFlow with the practice business

Start it with `./start-demo.sh` and open http://localhost:8001. Use `./start-demo.sh --fresh` to wipe the practice data and rebuild it (this only touches `data/demo.db`, never your real books).
Everything is dated relative to today, so there are always late customers, bills due and a month of recent sales.

## Logins
| Who | Username | Password | What they can do |
|---|---|---|---|
| Owner | owner | Pay-Flow-Boss-26 | Everything, including payroll, branches and settings |
| Manager | manager | Shelf-Stock-Mgr-26 | Record and edit; no payroll, no staff or settings |
| Cashier (Main shop) | cashier | till2026 | The till only; never sees cost or profit |
| Cashier (Ikeja outlet) | cashier2 | till2026 | Same, and everything they record goes to the Ikeja branch |
| Accountant | accountant | Audit-Books-26 | Read-only; can open reports, statements and the month-end pack |

## Practice files (the `demo-files` folder)
`1-customers-to-import.csv`, `2-suppliers-to-import.csv`, `3-products-to-import.csv` (each contains a few deliberate mistakes), `4-bank-statement.csv` (the bank's view of the last 30 days, with differences to find), `5-receipt-sample.png`, `barcodes.txt`.

## Things to try (as the owner unless it says otherwise)
1. **Import lists** (Settings > Import). Pick Customers, choose file 1. Expect: 3 new, 1 skipped (Hotel Royale already exists), 2 problems (blank name, and a formula-trick name that is cleaned). Check that the opening balances appear as money owed, and that Reports income did not go up.
2. **Import products** with file 3: the duplicate-barcode row is flagged. Then open a product: the barcode is shown.
3. **Statement of account.** Open People > Aunty Nkechi Stores > "Statement of account". Expect debts in every age band (not yet due, 1-30, 31-60, 61-90, over 90 days late) and one part payment. Try 30 / 90 / 180 days, Print, and WhatsApp.
4. **Chase late payers.** Assistant (Settings or Ctrl/Cmd+K) shows suggestions. Approve one: WhatsApp opens with the message ready. Skip another.
5. **Bank check.** Money > import a bank statement (file 4) on the Bank account. Expect matches, "on the bank but not in your books" (SMS charge, a transfer from Mama Joy, an account fee), and "in your books but not on the bank".
6. **Barcode.** Cashier or owner: Sell from stock > Scan a barcode. In the box, type `6001234500011` (see `barcodes.txt`) and press Enter. The product opens ready to sell. A phone camera works too if your browser supports it.
7. **Payroll** (owner): Settings > Staff and payroll. Last month is already paid. Run this month: Tola has a 10,000 advance to deduct. Print a payslip. Undo a payment and run it again.
8. **Branches.** Settings > Branches: choose which branch you are recording for. Reports > By branch (or Ctrl/Cmd+K > Sales by branch) shows Main shop vs Ikeja. Sign in as `cashier2` and make a sale: it lands in Ikeja.
9. **Payment link.** Open a customer's invoice > Print / send > Payment link. In practice mode this works with a pretend payment page: open the link, enter any email, pay. The invoice is marked paid. No real money moves. (Real payments need your own Paystack key under Settings > Connections.)
10. **Receipt scan** needs a Groq key (Settings > Assistant). Use `5-receipt-sample.png`. It reads the receipt into a draft that you check and save.
11. **What if...** (Reports): make the biggest customer pay 3 weeks late and watch the cash chart.
12. **Offline.** In the browser dev tools set the network to Offline, record a sale, go back online and watch it upload once.
13. **Roles.** Sign in as the cashier: no cost, profit, payroll or settings. Sign in as the accountant: you can look and print but not record.

## What the practice business cannot test
Real Paystack, WhatsApp receiving, Mono bank feeds, email sending and AI wording need your own accounts and keys. Their screens appear, but nothing is sent. See DEPLOY.md.

## v21 additions
- **Simple mode:** the practice business shows everything. To see what a new shop owner sees, open the browser console and run `localStorage.setItem('pf-simple','1')`, then reload. Home leads with "Who is late" and Settings tucks the advanced tools behind "More tools".
- **Pilot numbers:** `python -m app.cli pilot-stats` prints the three pilot numbers for the current business.
