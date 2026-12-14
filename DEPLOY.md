# Putting PayFlow online

This sets up PayFlow so many businesses can each create their own private books at their own address
(`bakare-fresh.yourdomain.com`), with HTTPS and nightly backups. Plan for about an hour the first time.

**What was and was not tested before this guide was written:** the app, the many-businesses logic, the Postgres setup, backups
and the certificate check were all tested. The Docker image build and the real Let's Encrypt certificates could not be
tested where PayFlow was built, so do the "Check it works" step below and tell me if anything fails.

## What you need
- A **domain name** you control (for example `mypayflow.com`).
- A small **Linux server (VPS)**: Ubuntu 22.04 or newer, 2 GB memory, about 20 GB disk. Any provider is fine.
- About an hour, and a way to open a terminal on the server (SSH).

## 1. Point the domain at the server
In your domain's DNS settings add two records, both pointing to the server's IP address:

| Type | Name | Value |
|---|---|---|
| A | `@` | your server IP |
| A | `*` | your server IP |

The `*` record is what lets every business have its own address. Wait 5 to 30 minutes for it to spread.

## 2. Prepare the server
```bash
ssh root@YOUR_SERVER_IP
curl -fsSL https://get.docker.com | sh
ufw allow 22 && ufw allow 80 && ufw allow 443 && ufw --force enable   # only these ports open
```
Never open port 5432 (the database) to the internet. The setup here keeps it private.

## 3. Upload PayFlow
Copy the PayFlow folder to the server (for example `scp -r payflow root@YOUR_SERVER_IP:/srv/`), then:
```bash
cd /srv/payflow
cp .env.example .env
nano .env        # set DOMAIN, ACME_EMAIL and a long random POSTGRES_PASSWORD
```
Keep `.env` private. It must never go into git (the `.gitignore` already excludes it).

## 4. Start it
```bash
docker compose up -d --build
docker compose ps          # every service should say "running" or "healthy"
```

## 5. Check it works
1. Open `https://yourdomain.com`. You should see PayFlow's "Know where your money goes" page with a **Your web address** field.
2. Create a test business. You should land on `https://your-name.yourdomain.com` already signed in.
3. Open `https://yourdomain.com/_ask` in the browser. It must show "Not Found" (this proves the internal check is hidden).
4. Check backups appear: `ls backups` (a file named `payflow-all-...dump` appears within a minute of the first start).

If a certificate is slow the first time, wait a minute and refresh. `docker compose logs caddy` shows why.

## Charging for PayFlow (Paystack)
Every new business gets a free trial (14 days). After that it pays for a plan: 1 month, or 12 months for the price of 10.
If a business stops paying it gets 7 days' grace, then becomes **read-only**: it can still sign in, look at everything and
download a backup, but cannot record anything new until it pays. Nothing is ever deleted for non-payment.
Entries saved offline on a phone stay on the phone and upload once the business pays.

Try it in **test mode** first (no real money):
1. Make a Paystack account and open Settings > API Keys & Webhooks. Copy the **Test Secret Key** (starts `sk_test_`).
2. Put it in `.env` as `PAYSTACK_SECRET_KEY`. Set `PAYFLOW_PRICE_KOBO` if you want a different price (amount in kobo).
3. In the same Paystack page set the **Test Webhook URL** to `https://yourdomain.com/api/billing/webhook` (your main address, not a business address).
   If Paystack shows a webhook signing secret (starts `whsec_`), put it in `.env` as `PAYSTACK_WEBHOOK_SECRET`.
4. `docker compose up -d` again so the app picks up the new settings.
5. Create a test business, open **Billing and plan** (owner menu, or Ctrl/Cmd+K), pay with one of Paystack's test cards (listed in Paystack's documentation).
   You return to the business and the plan should show "Active".
6. Check what happened: `docker compose exec app python -m app.cli billing`.

Going live: complete Paystack's business verification, swap in the **Live Secret Key** (`sk_live_...`), set the **Live Webhook URL**, restart, and make one small real payment yourself.

How it protects you and your customers:
- The price is always decided by the server; the browser cannot change it.
- A payment is only believed after PayFlow asks Paystack about it again, and only if the status, currency and amount match a plan.
- A payment counts once, even if Paystack sends the message several times.
- If your Paystack key is not set, businesses simply cannot pay online; use `docker compose exec app python -m app.cli billing-grant <business-address> <days>` for bank transfers.

Not built yet: automatic renewal (each payment is one period, and the owner is reminded by a banner), your own receipts or tax invoices,
refunds, or different prices for different businesses. Check what you must charge and report for tax before you go live.

## Email (invoices and the weekly report card)
Set `PAYFLOW_SMTP_HOST`, `PAYFLOW_SMTP_PORT`, `PAYFLOW_SMTP_USER`, `PAYFLOW_SMTP_PASSWORD` and `PAYFLOW_SMTP_FROM` in `.env` (any SMTP service works), then `docker compose up -d`.
"Email" then appears on customer invoices and "Email it" on the weekly report card. Each business can send 30 emails a day.
Use a sender address your SMTP service has verified, or messages will be rejected or land in spam.

## Customers pay invoices online
Each business uses its **own** Paystack account (the money goes straight to them, not through you). In the app the owner opens Settings > Connections > "Customers pay online",
pastes their Paystack secret key (test key first), and sets Paystack's webhook to `https://<their-address>/api/pay/webhook`. On an invoice they tap "Payment link" and send it.
A payment is recorded only after PayFlow asks Paystack about it again, and it counts once.

## WhatsApp entry
1. In Meta for Developers create an app and add **WhatsApp**. Get a WhatsApp Business phone number (Meta's test number works for trying it).
2. Put `WHATSAPP_VERIFY_TOKEN` (any long random text), `WHATSAPP_APP_SECRET`, `WHATSAPP_TOKEN` (a permanent token) and `WHATSAPP_PHONE_ID` in `.env` and restart.
3. In Meta's WhatsApp > Configuration, set the callback URL to `https://yourdomain.com/api/whatsapp/webhook` (the **main** address) and the verify token to the same text. Subscribe to **messages**.
4. Each staff member opens Settings > Connections > WhatsApp entry and links their own number. Only linked numbers are answered.
Messages become drafts and are saved only when the sender replies YES. Replies use WhatsApp's 24-hour customer-service window, so they are free-form text; Meta may charge for some message types, check its current pricing.

## Live bank feed (Mono)
Each owner makes a Mono account and pastes **their** public and secret keys in Settings > Connections > Live bank feed, then taps "Connect a bank". "Pull latest" brings the last 30 days into the normal review screen.
Note: the Mono calls follow Mono's published v2 API but could not be tested against Mono's live servers when this was built, so test with Mono's test keys first.

## Operator console
Set `PAYFLOW_OPERATOR_PASSWORD` (12 or more characters) and open `https://yourdomain.com/operator`. It lists every business with plan status and last activity and lets you add days after a bank transfer.
It never shows anyone's sales, costs, customers or balances.

## Automatic renewal, receipts and tax invoices
Owners can tick "Renew automatically" when they pay. PayFlow then charges the saved card token the day before the plan ends (the `daily` service does this), tries once a day, and stops after 3 failures.
Turning it off forgets the card token. Each payment has a receipt (Billing and plan > Receipts). It is titled "Tax invoice" only if you set both `PAYFLOW_OPERATOR_TIN` and `PAYFLOW_VAT_PCT`.
These are your own documents, not government-certified e-invoices. Ask your accountant what you must issue and file.

## The daily assistant round
The `daily` service (already in `docker-compose.yml`) prepares each business's suggestions every day, so they are waiting when the owner opens the app.
It sends nothing to anyone. Check it with `docker compose logs daily` or run it by hand: `docker compose exec app python -m app.cli daily`.

## Backups (do not skip)
- Backups are saved nightly in `/srv/payflow/backups` and the newest 14 are kept.
- **A backup on the same server is not enough.** Copy that folder somewhere else every day or week
  (another server, a cloud drive with `rclone`, or download it to your computer).
- **Test a restore once** before you rely on it:
  ```bash
  docker compose exec -T db pg_restore --clean --if-exists --no-owner -U payflow -d payflow < backups/payflow-all-XXXX.dump
  ```
- Back up right before every update: `docker compose run --rm backup python -m app.cli backup-all /backups`

## Off-server, encrypted backups
A backup on the same server is lost if the server is lost, so PayFlow can also copy every business to any S3-compatible storage
(Backblaze B2, Cloudflare R2, Wasabi, AWS S3 and others). Set these in `.env`; leave `PAYFLOW_S3_BUCKET` empty to keep backups on the server only.
```
PAYFLOW_S3_BUCKET=my-payflow-backups
PAYFLOW_S3_ENDPOINT=https://s3.example.com      # empty for AWS itself
PAYFLOW_S3_REGION=auto
AWS_ACCESS_KEY_ID=...        # a key that can ONLY read and write that one bucket
AWS_SECRET_ACCESS_KEY=...
PAYFLOW_BACKUP_KEY=          # make one with: docker compose run --rm backup python -m app.cli backup-key
PAYFLOW_OFFSITE_KEEP=30      # newest copies kept per business
```
- With `PAYFLOW_BACKUP_KEY` set, each file is compressed and **encrypted before it leaves the server**, so the storage company cannot read it.
- **Keep that key in a password manager, not only on the server.** Without it an encrypted backup cannot be opened. PayFlow cannot recover it.
- Use a key that is allowed to touch only that bucket. If the server is ever broken into, that is all the attacker gets.
- List copies: `docker compose exec app python -m app.cli offsite-list`
- Restore one: `docker compose exec app python -m app.cli offsite-restore <name from the list> /tmp/restored.db`
- **Do a restore drill once** (restore into a scratch folder and open it) before you trust this.

## Monitoring and alerts
- `/healthz` answers 200 when the database is reachable and 503 when it is not. Point a free uptime checker (UptimeRobot, Better Stack) at `https://yourdomain.com/healthz`.
- `python -m app.cli healthcheck` checks the database and migrations, that the daily round and backups ran recently, off-server backups, and free disk space. It exits with 1 if something is critical.
- **Dead man's switch:** set `PAYFLOW_BACKUP_HEARTBEAT_URL` to a Healthchecks.io (or similar) ping address. The backup job pings it after each good run, so you are told when backups simply stop, even if the whole server is down.
- **Alerts to you:** set `PAYFLOW_ALERT_EMAIL` (needs the SMTP settings above) and/or `PAYFLOW_ALERT_WEBHOOK` (an https address, for example a Slack or Discord webhook). The same problem is alerted at most once every 12 hours.
- The operator console (`/operator`) shows the same checks under "System health".

## Terms and Privacy pages (draft, needs a lawyer)
PayFlow serves `/terms` and `/privacy`, and new businesses must tick that they accept them. **These are draft templates, not legal advice.**
Have a Nigerian lawyer review them (data protection under the NDPA 2023, your refund and liability terms, and your sub-processors).
Set who you are in `.env`: `PAYFLOW_LEGAL_NAME`, `PAYFLOW_LEGAL_EMAIL`, `PAYFLOW_LEGAL_ADDRESS`, optionally `PAYFLOW_PRODUCT_NAME`.
The pages show a "draft" banner until you set `PAYFLOW_LEGAL_REVIEWED=1`. Do that only after the review.

## Receipt photos
"Scan a receipt" sends the photo to Groq's vision model using the business's own Groq key, then shows a draft for the owner to check.
Nothing is saved until the owner taps Save, and the photo is never stored. It also uses part of the business's daily AI allowance.
The default model is `qwen/qwen3.8-27b`. Groq changes its model list, so if scanning starts to fail, check Groq's vision docs and set `PAYFLOW_VISION_MODEL` to a current model.

## Updating PayFlow
1. Run the backup command above.
2. Replace the PayFlow files with the new version (keep `.env` and `backups/`).
3. `docker compose up -d --build`. Every business's database is upgraded automatically when it starts.

## Running just one business instead
If this server is only for one business, remove `PAYFLOW_MULTI` and `PAYFLOW_BASE_DOMAIN` from the `app` service in
`docker-compose.yml` and set the Caddyfile to `yourdomain.com { reverse_proxy app:8000 }`.

## Safety checklist
- [ ] SSH uses a key, not just a password (and root login is off if you can manage it).
- [ ] Only ports 22, 80 and 443 are open.
- [ ] `POSTGRES_PASSWORD` is long and random, and `.env` is not shared.
- [ ] Backups are copied off the server (S3 settings above), the backup key is saved outside the server, and one restore was tested.
- [ ] An uptime checker watches `/healthz` and the heartbeat URL is set.
- [ ] A lawyer has reviewed the Terms and Privacy pages.
- [ ] You set `PAYFLOW_SECURE_COOKIES` (the compose file already does).

## Honest limits
- **One server is a single point of failure.** If it dies, PayFlow is offline until you restore from backup.
- **No email yet.** Forgotten passwords are reset by the business owner (Settings > Team); an owner who forgot theirs needs you to run, on the server:
  `docker compose exec app python -m app.cli reset-owner <username> <new password> <business-address>`
  (for example `... reset-owner kemi 'New-Strong-Pass-91' kemi-store`). Only do this after you are sure the person really owns that business.
- **Certificates:** each new business gets its own Let's Encrypt certificate on first visit. Let's Encrypt limits how many
  a domain can get per week, so a very fast launch (hundreds of new businesses in a week) needs a wildcard certificate instead.
- **Sign-up limits** are kept in memory: 5 new businesses per connection per hour, reset when the app restarts.
- **No payments or subscriptions** are built, so every business is free until you add billing.
