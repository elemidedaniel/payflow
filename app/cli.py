"""Owner tools for when the screen cannot help. Run on the computer where PayFlow is installed.

    python -m app.cli reset-owner <username> <new password> [business-address]   (address only on hosted sites)
    python -m app.cli backup [folder]        copy the books to a safe file (default ~/PayFlow-backups)
    python -m app.cli restore <backup file>  put a backup back (the current books are backed up first)
    python -m app.cli reset                  back up, then clear the books for a fresh start
    python -m app.cli billing                 hosted sites: every business with its plan status
    python -m app.cli billing-grant <business-address> <days>   add paid days by hand (for example after a bank transfer)
    python -m app.cli daily                  run each business's daily assistant check now (prepares suggestions only; sends nothing)
    python -m app.cli backup-all [folder]    save every business (keeps the newest 14 of each); also uploads off-server if PAYFLOW_S3_BUCKET is set
    python -m app.cli backup-key             make a new key for encrypting off-server backups (keep it somewhere safe and separate)
    python -m app.cli offsite-list           list the backups stored off the server
    python -m app.cli offsite-restore <key> <file>   download (and decrypt) one off-server backup to a file
    python -m app.cli pilot-stats            the three pilot numbers for every business (read-only)
    python -m app.cli healthcheck [--alert]  check database, daily round, backups and disk; --alert tells you if something is wrong
    python -m app.cli delete-business <business-address>   hosted: permanently delete one business (saves a last copy first)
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
        from . import offsite, ops
        try:
            files = backup.backup_all(Path(argv[1]).expanduser() if len(argv) > 1 else backup.default_dir())
        except (RuntimeError, FileNotFoundError) as e:
            print(e)
            ops.mark("backup_fail", str(e)[:100])
            ops.heartbeat(False)
            return 1
        ops.mark("backup", f"{len(files)} file(s)")
        print(f"Saved {len(files)} backup file(s).")
        if offsite.enabled():
            r = offsite.upload_all(files)
            print(f"Uploaded {r['uploaded']} file(s) off the server" + ("" if offsite.encrypting() else " (NOT encrypted: set PAYFLOW_BACKUP_KEY)") + ".")
            if r["failed"]:
                print("Upload failed for: " + "; ".join(r["failed"]))
                ops.alert("PayFlow off-server backup failed", "; ".join(r["failed"]))
                return 1
            ops.mark("offsite", f"{r['uploaded']} file(s)")
        ops.heartbeat(True)
        return 0
    if argv and argv[0] == "backup-key":
        from . import offsite
        print(offsite.generate_key())
        print("Put this in .env as PAYFLOW_BACKUP_KEY and ALSO store a copy somewhere separate (a password manager). Without it the backups cannot be opened.", file=sys.stderr)
        return 0
    if argv and argv[0] in ("offsite-list", "offsite-restore"):
        from . import offsite
        if not offsite.enabled():
            print("Off-server backups are not set up (PAYFLOW_S3_BUCKET).")
            return 1
        try:
            if argv[0] == "offsite-list":
                for r in offsite.latest()[:40]:
                    print(f"{r['modified']:%Y-%m-%d %H:%M}  {r['size'] // 1024:>8} KB  {r['key']}")
                return 0
            if len(argv) < 3:
                print("Usage: offsite-restore <key> <file>")
                return 1
            print(f"Saved to {offsite.download(argv[1], Path(argv[2]).expanduser())}")
            return 0
        except Exception as e:
            print(f"Failed: {e}")
            return 1
    if argv and argv[0] == "pilot-stats":
        from . import pilot, tenancy
        if tenancy.multi():
            for slug in tenancy.all_slugs():
                with tenancy.session_factory(slug)() as tdb:
                    print(pilot.report(slug, pilot.stats(tdb)) + "\n")
        else:
            with SessionLocal() as tdb:
                print(pilot.report("this business", pilot.stats(tdb)))
        return 0
    if argv and argv[0] == "healthcheck":
        from . import ops
        code, out = ops.run_check("--alert" in argv)
        print(out)
        return code
    if argv and argv[0] == "delete-business":
        from . import tenancy
        if not tenancy.multi() or len(argv) < 2:
            print("Usage (hosted sites only): delete-business <business-address>")
            return 1
        slug = argv[1].strip().lower()
        if slug not in tenancy.all_slugs():
            print("There is no business with that address.")
            return 1
        try:
            keep = backup.default_dir() / f"deleted-{slug}-{backup.default_name().split('-', 1)[1]}"
            keep = backup.make(keep, tenancy._url(slug)[0]) if not backup.is_postgres() else backup.make(keep.with_suffix(".dump"))
            print(f"A last copy was saved to {keep}")
        except Exception as e:
            print(f"Could not save a last copy ({e}). Nothing was deleted.")
            return 1
        if input(f"This permanently deletes {slug} and all its books. Type the address again to confirm: ").strip().lower() != slug:
            print("Cancelled. Nothing was deleted.")
            return 1
        tenancy.destroy(slug)
        tenancy._engines.pop(slug, None)
        print(f"{slug} was deleted. Old backups that contain it expire on their normal schedule.")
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
