"""The daily round: each business's assistant does its daily check without anyone opening the app.

It only PREPARES suggestions (late payers to chase, entries to sort, a morning note). Nothing is sent to anyone;
a person still approves everything. Safe to run as often as you like: a business is only checked once a day,
and a business whose plan has lapsed is skipped.
"""
import logging

from . import assistant, billing, tenancy
from .db import SessionLocal

log = logging.getLogger("payflow.daily")


def _one(factory, slug: str = "") -> str:
    with factory() as db:
        if slug:
            try:  # charge a saved card first if the owner chose automatic renewal
                billing.renew_due(db, slug)
                db.commit()
            except Exception:
                db.rollback()
                log.exception("renewal failed for %s", slug)
        if billing.is_locked(db):
            return "skipped"
        before = assistant._get(db, "assistant.last_run")
        assistant.run_if_due(db)
        db.commit()
        return "ran" if assistant._get(db, "assistant.last_run") != before else "already done"


def run_all() -> dict:
    """Returns {business: 'ran' | 'already done' | 'skipped' | 'failed'}. One business failing never stops the others."""
    if not tenancy.multi():
        from . import migrate
        migrate.upgrade()  # a cron job may run right after an update, before the app has started and upgraded the books
    targets = [(s, tenancy.session_factory(s)) for s in tenancy.all_slugs()] if tenancy.multi() else [("this business", SessionLocal)]
    out = {}
    for name, factory in targets:
        try:
            out[name] = _one(factory, name if tenancy.multi() else "")
        except Exception:  # keep going; log without any customer data
            log.exception("daily round failed for %s", name)
            out[name] = "failed"
    from . import ops
    if "failed" in out.values():
        ops.mark("daily_fail", ", ".join(k for k, v in out.items() if v == "failed")[:150])
        ops.heartbeat(False)
    else:
        ops.mark("daily", f"{len(out)} business(es)")
        ops.heartbeat(True)
    return out
