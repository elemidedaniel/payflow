"""Privacy policy and terms of use, served at /privacy and /terms.

These are DRAFT TEMPLATES written in plain language. They are not legal advice. A Nigerian lawyer must review and adapt them
before you charge anyone. Set PAYFLOW_LEGAL_NAME, PAYFLOW_LEGAL_EMAIL and PAYFLOW_LEGAL_ADDRESS to fill in who you are, and set
PAYFLOW_LEGAL_REVIEWED=1 once a lawyer has signed them off (that removes the draft banner).
"""
from __future__ import annotations

import html
import os

VERSION = "2026-12-draft-1"


def _who() -> dict:
    g = os.getenv
    return {"name": g("PAYFLOW_LEGAL_NAME", "[Your company name]"), "email": g("PAYFLOW_LEGAL_EMAIL", "[your contact email]"),
            "address": g("PAYFLOW_LEGAL_ADDRESS", "[your registered address]"), "product": g("PAYFLOW_PRODUCT_NAME", "PayFlow")}


def reviewed() -> bool:
    return os.getenv("PAYFLOW_LEGAL_REVIEWED") == "1"


PRIVACY = [
    ("Who we are", "<p>{product} is run by <b>{name}</b> ({address}). You can reach us at <a href=\"mailto:{email}\">{email}</a> about anything on this page.</p>"
                   "<p>Two roles matter. For the books you keep in {product} (your sales, customers, suppliers, staff and so on), <b>you are in charge of that information</b> and we only store and process it for you. "
                   "For your account and billing details, <b>we are in charge</b>.</p>"),
    ("What we keep", "<ul><li><b>Your account:</b> your name, username, business name and a scrambled (hashed) password. We never see or store your password in readable form.</li>"
                     "<li><b>Your books:</b> the entries, invoices, customers, suppliers, products and staff you record, including names, phone numbers and amounts. This is yours.</li>"
                     "<li><b>Billing:</b> your plan, payment dates and the receipts we issue. Card details are handled by Paystack and are never stored by us. If you turn on automatic renewal, Paystack gives us a token for the card, not the card number.</li>"
                     "<li><b>Activity log:</b> who did what and when inside your business, so you can see changes.</li>"
                     "<li><b>Technical data:</b> your connection address and browser type, used to keep the service secure and to limit abuse.</li></ul>"),
    ("Why we use it", "<ul><li>To run {product} for you: show your books, work out reports, send the reminders and messages you approve.</li>"
                      "<li>To take payment for your plan and issue receipts.</li><li>To keep the service secure, fix faults and prevent misuse.</li>"
                      "<li>To meet legal duties, such as keeping tax-related billing records.</li></ul>"
                      "<p>We do not sell your data, and we do not use your books for advertising.</p>"),
    ("Who else handles it", "<p>We use other companies to provide parts of the service. They receive only what is needed, and only when the feature is switched on:</p>"
                            "<ul><li><b>Our hosting provider</b> stores the service and its backups.</li>"
                            "<li><b>Paystack</b> takes card payments for your plan, and for invoices if you turn on online payments.</li>"
                            "<li><b>Groq</b> (if you add a key): the assistant can send short text, such as a reminder to reword, with customer names replaced by codes. Receipt photos you choose to scan are sent for reading and are not kept by {product}.</li>"
                            "<li><b>Meta (WhatsApp)</b> (if you link WhatsApp): messages you send to your {product} number are processed to create draft entries.</li>"
                            "<li><b>Mono</b> (if you link a bank): bank transactions you choose to pull in.</li>"
                            "<li><b>An email provider</b> sends invoices and reports you ask us to email.</li></ul>"),
    ("Where it is kept and for how long", "<p>Your books stay while your account is open. Backups are kept for about 14 days and then replaced. If you ask us to close your business, we delete its books, and backups that contain it expire within the backup period. "
                                          "We keep billing records for as long as the law requires. Data may be stored on servers outside Nigeria; where that happens we rely on the safeguards the Nigeria Data Protection Act requires. <i>[Lawyer: confirm hosting location and transfer wording.]</i></p>"),
    ("Your rights", "<p>Under the Nigeria Data Protection Act 2023 you can ask to see the personal data we hold about you, to correct it, to have it deleted, to object to or restrict how it is used, and to receive a copy in a usable format. "
                    "You can download your books yourself at any time from Settings (Excel export and backup). To use any other right, email <a href=\"mailto:{email}\">{email}</a>. "
                    "You can also complain to the Nigeria Data Protection Commission.</p>"
                    "<p><b>If you record other people's details</b> (your customers' names and phone numbers), you are responsible for having a good reason to hold them and for using them fairly. "
                    "Please keep to what your business needs.</p>"),
    ("Security", "<p>Passwords are hashed. Sign-in is limited after repeated wrong attempts, and you can add two-step sign-in. Each business is separate from others. Connections are encrypted. Staff access is limited by role, and cashiers never see costs or profit. "
                 "No system is perfectly safe. If a breach affects your data in a way that puts you at risk, we will tell you and, where the law requires, the Commission, within the time the law sets (currently 72 hours for the Commission). <i>[Lawyer: confirm.]</i></p>"),
    ("Children", "<p>{product} is for businesses and is not meant for anyone under 18.</p>"),
    ("Changes", "<p>If we change this page in a way that matters, we will say so in the app or by email before it takes effect. Version: {version}.</p>"),
]

TERMS = [
    ("About these terms", "<p>These terms are an agreement between you and <b>{name}</b> ({address}) for using {product}. By creating an account you agree to them and to our <a href=\"/privacy\">Privacy Policy</a>. If you use {product} for a company, you confirm you may agree for it.</p>"),
    ("What {product} is", "<p>{product} helps small businesses record sales and costs, track who owes whom, manage stock and cash, and see reports. "
                          "<b>It is a record-keeping tool, not an accountant, auditor, tax adviser or lawyer.</b> Figures such as VAT, forecasts and \"can I afford this\" answers are estimates from what you entered. Check important numbers, and tax filings, with a qualified professional.</p>"),
    ("Your account", "<ul><li>Give true information and keep your sign-in secret. You are responsible for what happens under your account and for the people you add.</li>"
                     "<li>Tell us at once if you think someone else has got in.</li></ul>"),
    ("Your data", "<p>The books you keep are <b>yours</b>. You give us permission to store and process them to run the service. You can download them at any time. You must have the right to record the personal details of the people in your books, and you must use {product} lawfully.</p>"),
    ("Free trial, plans and payment", "<ul><li>New businesses get a free trial. After it, you need a paid plan to keep recording. Prices are shown in the app before you pay.</li>"
                                      "<li>If a plan ends there is a short grace period. After that your business becomes <b>read-only</b>: you can still sign in, look at everything and download your data, but cannot record new entries until you pay. We do not delete your books because a plan lapsed.</li>"
                                      "<li>If you turn on automatic renewal, we charge your saved card shortly before the plan ends and you can turn it off at any time under Billing.</li>"
                                      "<li>Payments are handled by Paystack. We issue a receipt for each payment. Refunds: <i>[Lawyer/you: state your refund policy.]</i></li></ul>"),
    ("What you must not do", "<ul><li>Use {product} for anything unlawful, or to record or hide money from crime.</li><li>Try to break into other businesses' data, overload the service, or reverse-engineer it.</li>"
                             "<li>Send messages through {product} that are abusive, misleading or unwanted.</li></ul>"),
    ("Messages, payments and other services", "<p>{product} can prepare messages (such as payment reminders) and links, and connect to WhatsApp, Paystack, banks and email. Nothing is sent to your customers unless you or someone you authorise approves it. "
                                               "Those services have their own terms and fees, and may be unavailable at times. We are not responsible for what they do.</p>"),
    ("The AI assistant", "<p>The assistant suggests actions and rewords messages. Every number it shows is calculated by {product}, and it never acts without approval. "
                         "It can still be wrong or unclear, so read suggestions before you approve them.</p>"),
    ("Availability and changes", "<p>We work to keep {product} running and backed up, but we cannot promise it will always be available or error-free. We may improve, change or remove features, and will give notice of changes that matter.</p>"),
    ("Limits on our responsibility", "<p>To the extent the law allows, we are not responsible for loss of profit, business or data that you could reasonably have avoided (for example by keeping your own backups), or for indirect loss. "
                                     "Our total responsibility to you for any claim is limited to what you paid us in the 12 months before it. Nothing here limits responsibility that cannot be limited by law. <i>[Lawyer: confirm.]</i></p>"),
    ("Ending", "<p>You can stop at any time and download your data first. We may suspend or end an account that breaks these terms or the law, and will tell you why where we can. When a business is closed, its books are deleted as described in the Privacy Policy.</p>"),
    ("Law and contact", "<p>These terms are governed by the laws of the Federal Republic of Nigeria. Questions: <a href=\"mailto:{email}\">{email}</a>. Version: {version}.</p>"),
]

_CSS = ("body{margin:0}.lg{max-width:720px;margin:0 auto;padding:max(24px,env(safe-area-inset-top)) 18px 56px;line-height:1.65}.lg h1{font-family:'Space Grotesk',Inter,sans-serif;font-size:28px;margin:12px 0 4px}"
        ".lg h2{font-size:18px;margin:28px 0 6px}.lg p,.lg li{font-size:15px}.lg ul{padding-left:20px}.lg .muted{opacity:.7}.lg a{color:inherit;text-decoration:underline;text-underline-offset:3px}"
        ".lg .draft{border:1px solid #B8431F;background:rgba(184,67,31,.08);padding:10px 14px;border-radius:12px;font-size:14px;margin:14px 0}.lg nav{display:flex;gap:14px;flex-wrap:wrap;font-size:14px}")


def page(kind: str) -> str:
    who = {**_who(), "version": VERSION}
    sections, title = (PRIVACY, "Privacy Policy") if kind == "privacy" else (TERMS, "Terms of Use")
    esc = {k: html.escape(v) for k, v in who.items()}
    body = "".join(f"<h2>{html.escape(h.format(**esc)) if '{' in h else html.escape(h)}</h2>{t.format(**esc)}" for h, t in sections)
    draft = "" if reviewed() else "<div class=\"draft\" role=\"note\"><b>Draft.</b> This is a template that has not yet been reviewed by a lawyer. Do not rely on it until it has been.</div>"
    return (f"<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width,initial-scale=1,viewport-fit=cover\">"
            f"<title>{title} · {esc['product']}</title><link rel=\"icon\" href=\"/icon.svg\" type=\"image/svg+xml\">"
            "<script>try{var t=localStorage.getItem('pf-theme')||'auto';if(t==='auto')t=matchMedia('(prefers-color-scheme: light)').matches?'light':'dark';document.documentElement.setAttribute('data-theme',t)}catch(e){}</script>"
            f"<link rel=\"stylesheet\" href=\"/styles.css\"><link rel=\"stylesheet\" href=\"/theme2.css\"><style>{_CSS}</style></head><body>"
            f"<main class=\"lg\"><nav><a href=\"/\">← {esc['product']}</a><a href=\"/privacy\">Privacy</a><a href=\"/terms\">Terms</a></nav>"
            f"<h1>{title}</h1><p class=\"muted\">Version {esc['version']}</p>{draft}{body}</main></body></html>")
