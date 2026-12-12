"""Owner tools for when the screen cannot help. Run on the computer where PayFlow is installed.

    python -m app.cli reset-owner <username> <new password> [business-address]   (address only on hosted sites)
    python -m app.cli backup [folder]        copy the books to a safe file (default ~/PayFlow-backups)
    python -m app.cli restore <backup file>  put a backup back (the current books are backed up first)
    python -m app.cli reset                  back up, then clear the books for a fresh start
    python -m app.cli billing                 hosted sites: every business with its plan status
    python -m app.cli billing-grant <business-address> <days>   add paid days by hand (for example after a bank transfer)
    python -m app.cli daily                  run each business's daily assistant check now (prepares suggestions only; sends nothing)
    python -m app.cli backup-all [folder]    hosted sites: save every business (keeps the newest 14 of each)
The practice business (data/demo.db) is never touched unless you started PayFlow in practice mode.
"""
import sys

from sqlalchemy import select

from . import security
from .db import SessionLocal
from .models import User


def _files(p):
    return [p, p.with_name(p.name + "-wal"), p.with_name(p.name + "-shm")]


def _clear(p):
    for f in _files(p):
        f.unlink(missing_ok=True)


def main(argv: list[str]) -> int:
    from pathlib import Path

    from . import backup
    if argv and argv[0] in ("billing", "billing-grant"):
        from . import billing, tenancy
        if not tenancy.multi():
            print("Billing is only used on hosted sites (PAYFLOW_MULTI=1).")
            return 1
        try:
            if argv[0] == "billing":
                for slug in tenancy.all_slugs():
                    with tenancy.session_factory(slug)() as tdb:
                        st = billing.state(tdb)
                        tdb.commit()
                    print(f"{slug:32} {st['status']:8} ends {st['ends']}  ({st['days_left']} days)")
                return 0
            if len(argv) != 3 or not argv[2].lstrip("-").isdigit():
                print("Use: python -m app.cli billing-grant <business-address> <days>")
                return 2
            with tenancy.session_factory(tenancy.check_slug(argv[1]))() as tdb:
                end = billing.grant_days(tdb, int(argv[2]))
                tdb.commit()
            print(f"Paid until {end}.")
            return 0
        except Exception as e:
            print(getattr(e, "message", str(e)))
            return 1
    if argv and argv[0] == "daily":
        from . import daily
        res = daily.run_all()
        for name, what in res.items():
            print(f"{name:32} {what}")
        return 1 if "failed" in res.values() else 0
    if argv and argv[0] == "backup-all":
        try:
            files = backup.backup_all(Path(argv[1]).expanduser() if len(argv) > 1 else backup.default_dir())
        except (RuntimeError, FileNotFoundError) as e:
            print(e)
            return 1
        print(f"Saved {len(files)} backup file(s).")
        return 0
    if argv and argv[0] in ("backup", "restore", "reset"):
        try:
            pg = backup.is_postgres()
            cur = None if pg else backup.db_path()
            where = "the Postgres database" if pg else str(cur)
            if argv[0] == "backup":
                folder = Path(argv[1]).expanduser() if len(argv) > 1 else backup.default_dir()
                print(f"Backed up to {backup.make(folder / backup.default_name())}")
                return 0
            if argv[0] == "reset":
                if cur and "demo" in cur.name:
                    print("This is the practice business. Refusing to reset it. Delete data/demo.db yourself if you really want to.")
                    return 1
                print(f"Safety copy saved to {backup.make(backup.default_dir() / backup.default_name())}")
                if input(f"This clears ALL books in {where}. Type CLEAR to continue: ").strip() != "CLEAR":
                    print("Cancelled. Nothing was changed.")
                    return 1
                if pg:
                    from sqlalchemy import text

                    from .db import Base, engine
                    Base.metadata.drop_all(engine)
                    with engine.begin() as c:
                        c.execute(text("drop table if exists alembic_version"))
                else:
                    _clear(cur)
                print("Cleared. Start PayFlow again to set up a fresh business.")
                return 0
            if len(argv) != 2 or not Path(argv[1]).expanduser().is_file():
                print("Give the path of a backup file: python -m app.cli restore ~/PayFlow-backups/payflow-....")
                return 2
            src = Path(argv[1]).expanduser()
            print(f"Current books saved first to {backup.make(backup.default_dir() / backup.default_name())}") if (pg or cur.exists()) else None
            if pg:
                backup.restore_postgres(src)
            else:
                _clear(cur)
                import shutil
                shutil.copy2(src, cur)
            print("Restored. Start PayFlow again.")
            return 0
        except (RuntimeError, FileNotFoundError) as e:
            print(e)
            return 1
    if len(argv) not in (3, 4) or argv[0] != "reset-owner":
        print(__doc__)
        return 2
    username, password = argv[1], argv[2]
    factory = SessionLocal
    if len(argv) == 4:
        from . import tenancy
        try:
            factory = tenancy.session_factory(tenancy.check_slug(argv[3]))
        except Exception as e:
            print(getattr(e, "message", str(e)))
            return 1
    with factory() as db:
        u = db.scalar(select(User).where(User.username == username.lower(), User.role == "owner"))
        if not u:
            print("No owner with that username.")
            return 1
        security.check_password(password, "owner", u.username)
        u.pw_hash = security.hash_pw(password)
        u.active = True
        security.audit(db, u.id, "password.cli_reset")
        db.commit()
    print("Done. The owner can sign in with the new password.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
