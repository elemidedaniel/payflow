# Security notes

PayFlow holds real business finances. These are the rules the code follows and the things you must do yourself.

## What the code does
- Passwords are hashed; sign-in cookies are HttpOnly and SameSite=Strict (and Secure when `PAYFLOW_SECURE_COOKIES=1`); every change needs the `X-Requested-With` header.
- Four roles (owner, manager, accountant, cashier). Payroll, staff, branches settings and billing are owner-only. A cashier never receives cost or profit figures from the server.
- A business whose subscription has lapsed can still look and download, but cannot record anything, including advances and payroll.
- In hosted mode each business has its own database (or Postgres schema), so one business cannot query another's books.
- Uploaded spreadsheets are size-limited, macro and legacy formats are refused, zip bombs are rejected, and every exported or imported cell that starts with `= + @ -` is neutralised so it cannot run as a spreadsheet formula.
- Imports and payroll runs are all-or-nothing, and the same payment or payroll month cannot be applied twice.
- The AI never produces a figure. Amounts come from code or from the user's own words, and wording that changes a name, amount or date is discarded.
- Backups can be encrypted before they leave the server. Keys, passwords and tokens are never written to logs or sent back to the browser.

## What you must do
- Keep `.env` and `PAYFLOW_BACKUP_KEY` out of git and keep a copy of the backup key somewhere other than the server.
- Use storage credentials that can only touch the backup bucket.
- Keep the server patched, use SSH keys, and open only ports 22, 80 and 443.
- Have a lawyer review the Terms and Privacy drafts before you charge anyone.
- Test a restore from an off-server backup.

## Not covered
- No independent penetration test has been done. The code was checked by its author and by automated tests, which is not the same thing. Get an outside review before you hold other people's money-related data at scale.
- The Docker image, HTTPS certificates, real S3 providers, real email, Groq vision, Paystack, WhatsApp and Mono have not been run against the real services by the author.

## Reporting a problem
Email the address you set in `PAYFLOW_LEGAL_EMAIL`. Do not post vulnerabilities publicly.
