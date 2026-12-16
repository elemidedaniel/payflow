# Five-shop pilot plan

**Goal:** learn which few features make a shop owner open PayFlow every day, and what stops them. Not to collect compliments.

## Who to pick (5 shops)
- One kind of business for all five if you can (for example provision shops, pharmacies or restaurants). You learn faster when they share the same problems.
- Owner is on the premises most days and keeps credit customers ("who owes me" is a real problem for them).
- Uses a smartphone and WhatsApp already.
- Mix: at least 2 with a cashier or helper, at least 2 that sell on credit every week.
- Not family. Friendly strangers tell you the truth less often than polite strangers, so choose people who will say "I did not use it".

## What they get and what you promise
- Free for the pilot (4 weeks). Their books stay on their own phone/computer or your hosted site; you can only see numbers if they let you.
- You will sit with them once (about an hour), message at day 3, 7, 14 and 28, and fix what blocks them within 48 hours.
- They can stop any time and take their data with them (Settings > Back up my data).
- Tell them plainly: PayFlow is new, they may find problems, and the problems are what you want to hear.

## Timeline per shop
| When | What |
|---|---|
| Day 0 | 1-hour session using `02-observation-sheet.md`. They set up and record real entries while you watch. |
| Day 3 | 5-minute WhatsApp check-in (`03-check-ins.md`). |
| Day 7 | Run `pilot-stats`. Check-in call. Fix the top issue. |
| Day 14 | Check-in. Ask what they would miss if it vanished. |
| Day 28 | Final call. Run `pilot-stats`. Ask the price question. |

## The three numbers (`python -m app.cli pilot-stats`)
1. **Got going:** 10+ entries in the first week.
2. **Still here at week 4:** entries in the last 7 days.
3. **Chased and paid:** reminders sent, and money received within 7 days of one.

Add to these two things only a conversation can tell you: what they used without being reminded, and what they would pay.

## How to decide after 4 weeks
- 3 or more of 5 got going and are still here: the product works for this group. Double down on this segment and on what they used.
- Many got going but dropped off: the habit is the problem. Look at where entry felt like work and cut that step.
- Few got going: setup or trust is the problem. Fix the first ten minutes before anything else.
- Nobody used reminders: your "who owes me" bet is wrong for them. Find out what they used instead.

## Rules for you
- Watch, do not rescue. When they hesitate, write it down before you help.
- Never use their real data in demos or screenshots without asking.
- One change per week at most, so you can tell what worked.
