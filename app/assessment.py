"""Assessment attempts: random draw, shuffled options, limits and single submission."""
import json
import secrets
import time

from app.curriculum import revision

DRAW = 5
MAX_ATTEMPTS = 3
WINDOW = 24 * 3600
COOLDOWN = 15 * 60
TTL = 20 * 60
_rng = secrets.SystemRandom()


class AttemptError(Exception):
    pass


def _view(attempt_id, lesson, layout, expires_at):
    questions = [{"q": lesson["questions"][i]["q"],
                  "options": [lesson["questions"][i]["options"][j] for j in order]}
                 for i, order in layout]
    return {"attempt_id": attempt_id, "expires_at": expires_at, "questions": questions}


def start(db, user_id, track_id, lesson, now=None):
    now = time.time() if now is None else now
    rev = revision(lesson)
    with db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")  # limit check and insert are one step
        rows = conn.execute(
            "SELECT * FROM assessment_attempts WHERE user_id=? AND track_id=? AND lesson_id=? ORDER BY started_at DESC",
            (user_id, track_id, lesson["id"])).fetchall()
        for r in rows:  # an open attempt is returned again, never re-drawn
            if r["submitted_at"] is None and r["expires_at"] > now and r["revision"] == rev:
                return _view(r["attempt_id"], lesson, json.loads(r["layout"]), r["expires_at"])
        if sum(r["started_at"] > now - WINDOW for r in rows) >= MAX_ATTEMPTS:
            raise AttemptError("ATTEMPT_LIMIT")
        if any(r["passed"] == 0 and r["submitted_at"] > now - COOLDOWN for r in rows):
            raise AttemptError("COOLDOWN")
        layout = []
        for i in _rng.sample(range(len(lesson["questions"])), DRAW):
            order = list(range(len(lesson["questions"][i]["options"])))
            _rng.shuffle(order)
            layout.append([i, order])
        attempt_id = secrets.token_urlsafe(16)
        conn.execute(
            "INSERT INTO assessment_attempts (attempt_id,user_id,track_id,lesson_id,revision,layout,started_at,expires_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (attempt_id, user_id, track_id, lesson["id"], rev, json.dumps(layout), now, now + TTL))
    return _view(attempt_id, lesson, layout, now + TTL)


def submit(db, user_id, attempt_id, answers, curriculum, now=None):
    now = time.time() if now is None else now
    with db._connect() as conn:
        conn.execute("BEGIN IMMEDIATE")
        r = conn.execute("SELECT * FROM assessment_attempts WHERE attempt_id=? AND user_id=?",
                         (attempt_id, user_id)).fetchone()
        if not r:
            raise AttemptError("ATTEMPT_NOT_FOUND")
        if r["submitted_at"] is not None:
            raise AttemptError("ALREADY_SUBMITTED")
        if now > r["expires_at"]:
            raise AttemptError("ATTEMPT_EXPIRED")
        track = curriculum.get(r["track_id"])
        lesson = next((l for m in track["modules"] for l in m["lessons"] if l["id"] == r["lesson_id"]), None) if track else None
        if not lesson or revision(lesson) != r["revision"]:
            raise AttemptError("ATTEMPT_OUTDATED")
        layout = json.loads(r["layout"])
        if len(answers) != len(layout) or any(not 0 <= a < len(o) for a, (_, o) in zip(answers, layout)):
            raise AttemptError("INVALID_ANSWERS")
        right = sum(order[a] == lesson["questions"][i]["answer"] for a, (i, order) in zip(answers, layout))
        score = right * 100 // len(layout)
        passed = score >= track["pass_percent"]
        conn.execute("UPDATE assessment_attempts SET submitted_at=?, score=?, passed=? WHERE attempt_id=?",
                     (now, score, int(passed), attempt_id))
    return {"score": score, "passed": passed}
