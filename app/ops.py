"""Keeping an eye on the site: health checks, a heartbeat for an outside watcher, and alerts to you.

Nothing here touches anyone's books. State lives in a small file next to the data (ops-state.json).
  python -m app.cli healthcheck [--alert]   checks everything and (with --alert) tells you if something is wrong
Settings (all optional):
  PAYFLOW_HEARTBEAT_URL   a ping address from a service such as healthchecks.io or Better Stack. Pinged after each good daily round,
                          so you are told if PayFlow stops running at all (a silent server cannot alert you itself).
  PAYFLOW_ALERT_EMAIL     where to email problems (needs the SMTP settings)
  PAYFLOW_ALERT_WEBHOOK   a Slack, Discord or similar webhook address
"""
from __future__ import annotations

import json
import logging
import os
import shutil
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import text

from . import clock, offsite
from .db import DATA_DIR

log = logging.getLogger("payflow.ops")
STATE = Path(os.getenv("PAYFLOW_OPS_STATE", DATA_DIR / "ops-state.json"))
LEVELS = {"ok": 0, "warn": 1, "crit": 2}


# ---------- state ----------
def read() -> dict:
    try:
        return json.loads(STATE.read_text())
    except Exception:
        return {}


def mark(key: str, detail: str = "") -> None:
    st = read()
    st[key] = {"at": clock.utcnow().isoformat(timespec="seconds"), "detail": detail[:200]}
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_name(STATE.name + f".{os.getpid()}.tmp")   # write then rename, so a reader never sees half a file and any container can replace it
        tmp.write_text(json.dumps(st))
        tmp.chmod(0o644)
        os.replace(tmp, STATE)
    except OSError:
        log.warning("could not write ops state")


def _age(key: str) -> timedelta | None:
    v = read().get(key)
    if not v:
        return None
    try:
        return clock.utcnow() - datetime.fromisoformat(v["at"])
    except Exception:
        return None


def _hours(td: timedelta) -> str:
    h = td.total_seconds() / 3600
    return f"{h:.0f} hours ago" if h < 48 else f"{h / 24:.0f} days ago"


# ---------- the checks ----------
def _check_db() -> dict:
    from .db import engine
    try:
        with engine.connect() as c:
            c.execute(text("select 1"))
            try:
                cur = c.execute(text("select version_num from alembic_version")).scalar()
            except Exception:
                cur = None
    except Exception:
        return {"name": "Database", "level": "crit", "detail": "The database cannot be reached."}
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from .migrate import ROOT
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.set_main_option("script_location", str(ROOT / "migrations"))
    head = ScriptDirectory.from_config(cfg).get_current_head()
    if cur != head:
        return {"name": "Database", "level": "warn", "detail": f"Reachable, but not on the newest layout ({cur or 'unknown'} → {head}). Restart PayFlow to upgrade."}
    return {"name": "Database", "level": "ok", "detail": "Reachable and up to date."}


def _fresh(name: str, key: str, what: str, warn_h: int = 36, crit_h: int = 72, never: str = "warn") -> dict:
    a = _age(key)
    if a is None:
        return {"name": name, "level": never, "detail": f"{what} has not run yet."}
    lvl = "ok" if a < timedelta(hours=warn_h) else "warn" if a < timedelta(hours=crit_h) else "crit"
    return {"name": name, "level": lvl, "detail": f"{what} last ran {_hours(a)}." + (f" ({read()[key]['detail']})" if read()[key].get("detail") and lvl != "ok" else "")}


def _check_disk() -> dict:
    d = DATA_DIR if Path(DATA_DIR).exists() else Path(".")
    u = shutil.disk_usage(d)
    free = u.free * 100 / u.total
    lvl = "ok" if free >= 20 else "warn" if free >= 10 else "crit"
    return {"name": "Disk space", "level": lvl, "detail": f"{free:.0f}% free ({u.free // 2**30} GB)."}


def check() -> list[dict]:
    rows = [_check_db(), _fresh("Daily round", "daily", "The daily round"), _fresh("Backups", "backup", "A backup")]
    if offsite.enabled():
        off = _fresh("Off-server backups", "offsite", "An upload")
        if not offsite.encrypting():
            off["detail"] += " Not encrypted: set PAYFLOW_BACKUP_KEY."
            if off["level"] == "ok":
                off["level"] = "warn"
        rows.append(off)
    else:
        rows.append({"name": "Off-server backups", "level": "warn", "detail": "Not set up. If this server is lost, the books are lost with it."})
    rows.append(_check_disk())
    return rows


def worst(rows: list[dict]) -> str:
    return max((r["level"] for r in rows), key=lambda x: LEVELS[x], default="ok")


# ---------- reaching you (tests replace these two) ----------
def _ping(url: str) -> None:
    import httpx
    httpx.get(url, timeout=10, follow_redirects=False)


def _post(url: str, payload: dict) -> None:
    import httpx
    httpx.post(url, json=payload, timeout=10, follow_redirects=False)


def heartbeat(ok: bool = True) -> bool:
    url = os.getenv("PAYFLOW_HEARTBEAT_URL", "").strip()
    if not url.startswith(("https://", "http://")):
        return False
    try:
        _ping(url if ok else url.rstrip("/") + "/fail")
        return True
    except Exception:
        log.warning("heartbeat ping failed")
        return False


def alert(subject: str, body: str, *, force: bool = False) -> list[str]:
    """Tell the person running PayFlow. The same problem is only sent again after 12 hours. Returns the ways it was sent."""
    st = read()
    fp = subject
    last = st.get("alert", {})
    if not force and last.get("detail") == fp and last.get("at") and clock.utcnow() - datetime.fromisoformat(last["at"]) < timedelta(hours=12):
        return []
    sent = []
    hook = os.getenv("PAYFLOW_ALERT_WEBHOOK", "").strip()
    if hook.startswith("https://"):
        try:
            _post(hook, {"text": f"{subject}\n{body}", "content": f"{subject}\n{body}"})
            sent.append("webhook")
        except Exception:
            log.warning("alert webhook failed")
    to = os.getenv("PAYFLOW_ALERT_EMAIL", "").strip()
    if to:
        try:
            from . import mailer
            mailer.send_system(to, subject, body)
            sent.append("email")
        except Exception:
            log.warning("alert email failed")
    if sent:
        mark("alert", fp)
    return sent


def report(rows: list[dict]) -> str:
    icon = {"ok": "OK  ", "warn": "WARN", "crit": "FAIL"}
    return "\n".join(f"[{icon[r['level']]}] {r['name']}: {r['detail']}" for r in rows)


def run_check(send_alert: bool = False) -> tuple[int, str]:
    rows = check()
    lvl = worst(rows)
    text_ = report(rows)
    if send_alert and lvl == "crit":
        bad = [r for r in rows if r["level"] == "crit"]
        alert("PayFlow needs attention: " + ", ".join(r["name"] for r in bad), text_)
    return (1 if lvl == "crit" else 0), text_
