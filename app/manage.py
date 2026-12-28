"""Run on the server: python -m app.manage <command>"""
import argparse
import getpass
import os
from pathlib import Path

from app import identity
from app.db import SchoolDB

DEFAULT_DB = os.getenv("BW_DB_PATH", str(Path(__file__).resolve().parent.parent / "blackwolf_school_v3.db"))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("command", choices=["create-admin", "invite", "pending", "approve", "suspend"])
    p.add_argument("target", nargs="?", help="new admin username, or user id")
    p.add_argument("--admin", help="your admin username")
    p.add_argument("--role", choices=list(identity.INVITE_ROLES), default="student")
    p.add_argument("--max-uses", type=int, default=1)
    p.add_argument("--days", type=int, default=7)
    a = p.parse_args()
    db = SchoolDB(DEFAULT_DB)
    if a.command == "create-admin":
        identity.bootstrap_admin(db, a.target or input("username: "), getpass.getpass("password: "))
        print("admin created")
        return
    who = db.authenticate(a.admin or input("admin username: "), getpass.getpass("password: "))
    if not who:
        raise SystemExit("INVALID_CREDENTIALS")
    actor = who["user_id"]
    try:
        if a.command == "invite":
            print(identity.create_invite(db, actor, role=a.role, max_uses=a.max_uses, days=a.days))
        elif a.command == "pending":
            for u in identity.list_users(db, actor, "pending"):
                print(u["id"], u["username"], u["role"])
        else:
            if not a.target or not a.target.isdigit():
                raise SystemExit("NUMERIC_USER_ID_REQUIRED")
            identity.set_status(db, actor, int(a.target), "active" if a.command == "approve" else "suspended")
            print("done")
    finally:
        db.revoke_session(who["token"])


if __name__ == "__main__":
    main()
