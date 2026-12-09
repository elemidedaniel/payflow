"""Owner tools for when the screen cannot help. Run on the computer where PayFlow is installed.

    python -m app.cli reset-owner <username> <new password>
"""
import sys

from sqlalchemy import select

from . import security
from .db import SessionLocal
from .models import User


def main(argv: list[str]) -> int:
    if len(argv) != 3 or argv[0] != "reset-owner":
        print(__doc__)
        return 2
    _, username, password = argv
    with SessionLocal() as db:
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
