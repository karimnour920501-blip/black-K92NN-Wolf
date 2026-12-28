"""Admission: invitations, approval, roles and account status."""
import secrets

from app.db import hash_token, utc_now, utc_now_dt
from datetime import timedelta

INVITE_ROLES = ("student", "teacher")  # admins are created only from the server CLI
STATUSES = ("active", "suspended")


class AdmissionError(Exception):
    pass


def _audit(conn, actor, event, detail):
    conn.execute("INSERT INTO audit_log (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
                 (actor, event, detail, utc_now()))


def access(conn, user_id):
    """Accounts that predate this table stay active students."""
    r = conn.execute("SELECT role, status FROM user_access WHERE user_id=?", (user_id,)).fetchone()
    return (r["role"], r["status"]) if r else ("student", "active")


def _set(conn, user_id, role, status):
    conn.execute("INSERT INTO user_access (user_id, role, status) VALUES (?, ?, ?) "
                 "ON CONFLICT(user_id) DO UPDATE SET role=excluded.role, status=excluded.status",
                 (user_id, role, status))


def require_admin(conn, actor_id):
    if access(conn, actor_id) != ("admin", "active"):
        raise AdmissionError("FORBIDDEN")


def create_invite(db, actor_id, role="student", max_uses=1, days=7):
    if role not in INVITE_ROLES or not 1 <= max_uses <= 100 or not 1 <= days <= 30:
        raise AdmissionError("INVALID_INVITE")
    code = secrets.token_urlsafe(24)
    with db._connect() as conn:
        require_admin(conn, actor_id)
        conn.execute("INSERT INTO invites (code_hash, role, uses_left, expires_at, created_by) VALUES (?, ?, ?, ?, ?)",
                     (hash_token(code), role, max_uses, (utc_now_dt() + timedelta(days=days)).isoformat(), actor_id))
        _audit(conn, actor_id, "INVITE_CREATED", f"role={role},uses={max_uses},days={days}")
    return code


def revoke_invite(db, actor_id, code):
    with db._connect() as conn:
        require_admin(conn, actor_id)
        done = conn.execute("UPDATE invites SET uses_left=0 WHERE code_hash=?", (hash_token(code),)).rowcount
        _audit(conn, actor_id, "INVITE_REVOKED", f"found={done}")
    return done == 1


def register_with_invite(db, code, username, password, display_name=""):
    with db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # one use of an invite creates at most one account
        inv = conn.execute("SELECT * FROM invites WHERE code_hash=?", (hash_token(code),)).fetchone()
        if not inv or inv["uses_left"] < 1 or inv["expires_at"] <= utc_now():
            raise AdmissionError("INVALID_INVITE")
        uid, uname, _ = db.insert_user(conn, username, password, display_name)
        _set(conn, uid, inv["role"], "pending")
        conn.execute("UPDATE invites SET uses_left=uses_left-1 WHERE code_hash=?", (inv["code_hash"],))
        _audit(conn, uid, "INVITE_REDEEMED", f"role={inv['role']}")
    return {"user_id": uid, "username": uname, "status": "pending"}


def list_users(db, actor_id, status=None):
    with db._connect() as conn:
        require_admin(conn, actor_id)
        rows = conn.execute(
            "SELECT u.id, u.username, u.display_name, COALESCE(a.role,'student') AS role, "
            "COALESCE(a.status,'active') AS status FROM users u LEFT JOIN user_access a ON a.user_id=u.id ORDER BY u.id"
        ).fetchall()
    return [dict(r) for r in rows if status in (None, r["status"])]


def set_status(db, actor_id, user_id, status):
    """'active' approves or restores; 'suspended' also ends every session."""
    if status not in STATUSES:
        raise AdmissionError("INVALID_STATUS")
    with db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        require_admin(conn, actor_id)
        if not conn.execute("SELECT 1 FROM users WHERE id=?", (user_id,)).fetchone():
            raise AdmissionError("USER_NOT_FOUND")
        if user_id == actor_id and status != "active":
            raise AdmissionError("CANNOT_SUSPEND_SELF")
        _set(conn, user_id, access(conn, user_id)[0], status)
        if status == "suspended":
            conn.execute("UPDATE sessions SET revoked_at=? WHERE user_id=? AND revoked_at IS NULL", (utc_now(), user_id))
        _audit(conn, actor_id, "STATUS_CHANGED", f"target={user_id},status={status}")


def bootstrap_admin(db, username, password):
    """Server-side only: create a new admin account. Never exposed over HTTP."""
    with db._connect() as conn:
        uid, _, _ = db.insert_user(conn, username, password, "")
        _set(conn, uid, "admin", "active")
        _audit(conn, uid, "ADMIN_BOOTSTRAPPED", "source=cli")
    return uid
