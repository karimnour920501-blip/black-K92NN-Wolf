from contextlib import contextmanager
import hashlib
import hmac
import os
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

TOTAL_LESSONS = 20
LESSON_XP = 25
SESSION_TTL_HOURS = int(os.getenv("BW_SESSION_TTL_HOURS", "168"))  # 7 days default
ARCADE_GAMES: Dict[str, Tuple[int, str]] = {
    "wedding": (35, "حامي الشريحة 💍"),
    "sorting": (40, "مصنّف الوكلاء 🤖"),
    "cve": (60, "صائد CVE #3 🛡️"),
    "soc": (50, "قائد SOC السريع ⚡"),
    "mom": (30, "ناجي MOM_CLOUD ☕"),
}

DEFAULT_TRACKS = [
    ("ai_prompt_engineering", "الذكاء الاصطناعي وهندسة الأوامر", 20, "ACTIVE"),
    ("cybersecurity", "الأمن السيبراني وحوكمة الوكلاء", 0, "PLANNED"),
    ("software_engineering", "هندسة البرمجيات وتطوير الأنظمة", 0, "PLANNED"),
    ("wolf_nl", "هندسة اللغات والاختبارات (WOLF-NL)", 0, "PLANNED"),
    ("kids_tech", "رياض الأطفال والتعليم الأساسي التقني", 0, "PLANNED"),
]


def utc_now_dt() -> datetime:
    return datetime.now(timezone.utc)


def utc_now() -> str:
    return utc_now_dt().isoformat()


def hash_password(password: str, salt_hex: Optional[str] = None) -> Tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 120_000)
    return dk.hex(), salt.hex()


def verify_password(password: str, expected_hash: str, salt_hex: str) -> bool:
    computed, _ = hash_password(password, salt_hex)
    return hmac.compare_digest(computed, expected_hash)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


class SchoolDB:
    def __init__(self, db_path: str, cert_secret: Optional[str] = None):
        self.db_path = db_path
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        secret = cert_secret or os.getenv("BW_CERT_SECRET") or self._persistent_secret(db_path)
        self._cert_secret = secret.encode("utf-8")
        self._init_schema()

    @staticmethod
    def _persistent_secret(db_path: str) -> str:
        """Create the signing key once, next to the database, and reuse it."""
        key_path = Path(f"{db_path}.cert_key")
        try:
            fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "w") as f:
                f.write(secrets.token_hex(32))
        secret = key_path.read_text().strip()
        if len(secret) < 64:
            raise RuntimeError("CERT_KEY_FILE_INVALID")
        return secret

    def course_scores(self, user_id: int, track_id: str) -> Dict[Tuple[str, str], int]:
        """Best score per lesson revision, from limited assessment attempts only."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT lesson_id, revision, MAX(score) AS best FROM assessment_attempts "
                "WHERE user_id = ? AND track_id = ? AND submitted_at IS NOT NULL GROUP BY lesson_id, revision",
                (user_id, track_id),
            ).fetchall()
        return {(r["lesson_id"], r["revision"]): r["best"] for r in rows}

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        schema_file = Path(__file__).parent / "schema.sql"
        sql = schema_file.read_text(encoding="utf-8")
        with self._connect() as conn:
            conn.executescript(sql)
            conn.executemany(
                "INSERT OR IGNORE INTO tracks (track_id, title_ar, lessons_count, status) VALUES (?, ?, ?, ?)",
                DEFAULT_TRACKS,
            )

    def list_tracks(self) -> List[Dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT track_id, title_ar, lessons_count, status FROM tracks ORDER BY status, track_id").fetchall()
            return [dict(r) for r in rows]

    def insert_user(self, conn, username: str, password: str, display_name: str = "") -> Tuple[int, str, str]:
        uname = username.strip().lower()
        if len(uname) < 3 or len(uname) > 40 or not all(c.isalnum() or c in "._-" for c in uname):
            raise ValueError("INVALID_USERNAME")
        if len(password) < 8:
            raise ValueError("WEAK_PASSWORD")
        dname = (display_name or uname).strip()[:80]
        pw_hash, salt_hex = hash_password(password)
        now = utc_now()
        try:
            cur = conn.execute(
                "INSERT INTO users (username, display_name, password_hash, password_salt, created_at) VALUES (?, ?, ?, ?, ?)",
                (uname, dname, pw_hash, salt_hex, now),
            )
        except sqlite3.IntegrityError as exc:
            raise KeyError("USERNAME_EXISTS") from exc
        uid = cur.lastrowid
        conn.execute(
            "INSERT INTO user_prefs (user_id, student_name, dark_mode, updated_at) VALUES (?, ?, 0, ?)",
            (uid, dname, now),
        )
        conn.execute(
            "INSERT INTO audit_log (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
            (uid, "USER_REGISTERED", f"username={uname}", now),
        )
        return uid, uname, dname

    def register_user(self, username: str, password: str, display_name: str = "") -> Dict[str, Any]:
        """Open registration: only used when explicitly enabled."""
        with self._connect() as conn:
            uid, uname, dname = self.insert_user(conn, username, password, display_name)
        token = self.create_session(uid)
        return {"user_id": uid, "username": uname, "display_name": dname, "token": token}

    def authenticate(self, username: str, password: str) -> Optional[Dict[str, Any]]:
        uname = username.strip().lower()
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE username = ?", (uname,)).fetchone()
            if not row or not verify_password(password, row["password_hash"], row["password_salt"]):
                return None
            uid = row["id"]
            state = conn.execute("SELECT status FROM user_access WHERE user_id = ?", (uid,)).fetchone()
            if state and state["status"] != "active":
                raise PermissionError("ACCOUNT_" + state["status"].upper())
        token = self.create_session(uid)
        return {"user_id": uid, "username": row["username"], "display_name": row["display_name"], "token": token}

    def create_session(self, user_id: int, ttl_hours: Optional[int] = None) -> str:
        raw_token = secrets.token_urlsafe(32)
        thash = hash_token(raw_token)
        now_dt = utc_now_dt()
        ttl = SESSION_TTL_HOURS if ttl_hours is None else ttl_hours
        expires_at = (now_dt + timedelta(hours=ttl)).isoformat()
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO sessions (token_hash, user_id, created_at, expires_at, revoked_at) VALUES (?, ?, ?, ?, NULL)",
                (thash, user_id, now_dt.isoformat(), expires_at),
            )
        return raw_token

    def revoke_session(self, raw_token: str) -> bool:
        if not raw_token:
            return False
        thash = hash_token(raw_token)
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE sessions SET revoked_at = ? WHERE token_hash = ? AND revoked_at IS NULL",
                (utc_now(), thash),
            )
            return cur.rowcount == 1

    def resolve_token(self, raw_token: str) -> Optional[Dict[str, Any]]:
        if not raw_token:
            return None
        thash = hash_token(raw_token)
        now = utc_now_dt()
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT u.id, u.username, u.display_name, s.expires_at, s.revoked_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                LEFT JOIN user_access a ON a.user_id = u.id
                WHERE s.token_hash = ? AND COALESCE(a.status, 'active') = 'active'
                """,
                (thash,),
            ).fetchone()
            if not row or row["revoked_at"] is not None:
                return None
            try:
                exp = datetime.fromisoformat(row["expires_at"])
            except Exception:
                return None
            if exp <= now:
                return None
            return {"id": row["id"], "username": row["username"], "display_name": row["display_name"]}

    def health_check(self) -> Dict[str, Any]:
        with self._connect() as conn:
            conn.execute("SELECT 1").fetchone()
            journal = conn.execute("PRAGMA journal_mode").fetchone()[0]
        return {"ok": True, "engine": "sqlite", "journal_mode": str(journal).lower()}

    def change_password(self, user_id: int, password: str) -> None:
        if len(password) < 8:
            raise ValueError("WEAK_PASSWORD")
        password_hash, password_salt = hash_password(password)
        now = utc_now()
        with self._connect() as conn:
            conn.execute("UPDATE users SET password_hash = ?, password_salt = ? WHERE id = ?", (password_hash, password_salt, user_id))
            conn.execute("UPDATE sessions SET revoked_at = ? WHERE user_id = ? AND revoked_at IS NULL", (now, user_id))
            conn.execute("INSERT INTO audit_log (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)", (user_id, "PASSWORD_CHANGED", "all_sessions_revoked", now))

    def complete_lesson(self, user_id: int, lesson_id: int, score: Optional[int] = None) -> Dict[str, Any]:
        if not isinstance(lesson_id, int) or lesson_id < 1 or lesson_id > TOTAL_LESSONS:
            raise ValueError("INVALID_LESSON_ID")
        if score is not None and (not isinstance(score, int) or score < 0 or score > 100):
            raise ValueError("INVALID_SCORE")
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO lesson_completions (user_id, lesson_id, xp_awarded, score, completed_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, lesson_id, LESSON_XP, score, now),
            )
            newly_added = cur.rowcount == 1
            if newly_added:
                conn.execute(
                    "INSERT INTO audit_log (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
                    (user_id, "LESSON_COMPLETED", f"lesson_id={lesson_id},xp={LESSON_XP},score={score}", now),
                )
        st = self.get_user_state(user_id)
        st["newly_awarded"] = newly_added
        return st

    def complete_arcade(self, user_id: int, game_id: str) -> Dict[str, Any]:
        if game_id not in ARCADE_GAMES:
            raise ValueError("INVALID_GAME_ID")
        xp, badge = ARCADE_GAMES[game_id]
        now = utc_now()
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO arcade_completions (user_id, game_id, xp_awarded, badge_key, completed_at) VALUES (?, ?, ?, ?, ?)",
                (user_id, game_id, xp, badge, now),
            )
            newly_added = cur.rowcount == 1
            if newly_added:
                conn.execute(
                    "INSERT INTO audit_log (user_id, event_type, detail, created_at) VALUES (?, ?, ?, ?)",
                    (user_id, "ARCADE_COMPLETED", f"game_id={game_id},xp={xp}", now),
                )
        st = self.get_user_state(user_id)
        st["newly_awarded"] = newly_added
        return st

    def update_prefs(self, user_id: int, student_name: Optional[str] = None, dark_mode: Optional[bool] = None) -> Dict[str, Any]:
        with self._connect() as conn:
            row = conn.execute("SELECT student_name, dark_mode FROM user_prefs WHERE user_id = ?", (user_id,)).fetchone()
            cur_name = row["student_name"] if row else ""
            cur_dark = row["dark_mode"] if row else 0
            new_name = cur_name if student_name is None else student_name.strip()[:80]
            new_dark = cur_dark if dark_mode is None else (1 if dark_mode else 0)
            conn.execute(
                """
                INSERT INTO user_prefs (user_id, student_name, dark_mode, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(user_id) DO UPDATE SET
                    student_name = excluded.student_name,
                    dark_mode = excluded.dark_mode,
                    updated_at = excluded.updated_at
                """,
                (user_id, new_name, new_dark, utc_now()),
            )
        return self.get_user_state(user_id)

    def get_user_state(self, user_id: int) -> Dict[str, Any]:
        with self._connect() as conn:
            lessons = conn.execute(
                "SELECT lesson_id, xp_awarded, score FROM lesson_completions WHERE user_id = ? ORDER BY lesson_id",
                (user_id,),
            ).fetchall()
            arcade = conn.execute(
                "SELECT game_id, xp_awarded, badge_key FROM arcade_completions WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            prefs = conn.execute(
                "SELECT student_name, dark_mode FROM user_prefs WHERE user_id = ?",
                (user_id,),
            ).fetchone()
        completed_ids = [r["lesson_id"] for r in lessons]
        scores = {str(r["lesson_id"]): r["score"] for r in lessons if r["score"] is not None}
        lesson_xp = sum(r["xp_awarded"] for r in lessons)
        arcade_xp = sum(r["xp_awarded"] for r in arcade)
        badges = {r["game_id"]: r["badge_key"] for r in arcade}
        if len(badges) >= len(ARCADE_GAMES):
            badges["master"] = "بطل BLACKWOLF الكامل 🏆"
        return {
            "completed_lessons": completed_ids,
            "lesson_scores": scores,
            "lessons_completed_count": len(completed_ids),
            "lessons_total": TOTAL_LESSONS,
            "arcade_completed": [r["game_id"] for r in arcade],
            "badges": badges,
            "xp": lesson_xp + arcade_xp,
            "certificate_eligible": len(completed_ids) == TOTAL_LESSONS,
            "student_name": prefs["student_name"] if prefs else "",
            "dark_mode": bool(prefs["dark_mode"]) if prefs else False,
        }

    def _sign_certificate_payload(self, payload: str) -> str:
        return hmac.new(self._cert_secret, payload.encode("utf-8"), hashlib.sha256).hexdigest()

    def issue_certificate(self, user_id: int) -> Dict[str, Any]:
        st = self.get_user_state(user_id)
        if not st["certificate_eligible"]:
            raise PermissionError("CERTIFICATE_REQUIREMENTS_NOT_MET")
        issued_at = utc_now()
        payload = f"BW-SCHOOL-v3.2|{user_id}|{st['student_name']}|{st['lessons_completed_count']}/{TOTAL_LESSONS}|{st['xp']}|{issued_at}"
        sig = self._sign_certificate_payload(payload)
        return {
            "status": "VERIFIED_ISSUED",
            "user_id": user_id,
            "student_name": st["student_name"],
            "lessons": f"{st['lessons_completed_count']}/{TOTAL_LESSONS}",
            "xp": st["xp"],
            "issued_at": issued_at,
            "signature_alg": "HMAC-SHA256",
            "certificate_signature": sig,
        }

    def verify_certificate(self, user_id: int, student_name: str, lessons: str, xp: int, issued_at: str, signature: str) -> bool:
        payload = f"BW-SCHOOL-v3.2|{user_id}|{student_name}|{lessons}|{xp}|{issued_at}"
        expected = self._sign_certificate_payload(payload)
        return hmac.compare_digest(expected, signature)
