"""Data-driven curriculum: one JSON file per track, graded on the server."""
import hashlib
import hmac
import json
from datetime import datetime, timezone
from pathlib import Path

CONTENT_DIR = Path(__file__).resolve().parent.parent / "data"
PASS_PERCENT = 80
MIN_QUESTIONS = 5
MIN_CERTIFICATE_BANK = 15


def load_curriculum(content_dir: Path = CONTENT_DIR) -> dict:
    """Load and validate every track; any invalid file stops startup."""
    tracks = {}
    for path in sorted(content_dir.glob("*.json")):
        track = json.loads(path.read_text(encoding="utf-8"))
        percent = track.setdefault("pass_percent", PASS_PERCENT)
        if not isinstance(percent, int) or not 50 <= percent <= 100:
            raise ValueError(f"INVALID_PASS_PERCENT {path.name}")
        seen = set()
        for module in track["modules"]:
            for lesson in module["lessons"]:
                if lesson["id"] in seen or len(lesson["questions"]) < (MIN_CERTIFICATE_BANK if track.get("certificate") is True else MIN_QUESTIONS) or not lesson["body"].strip():
                    raise ValueError(f"INVALID_LESSON {path.name}:{lesson['id']}")
                seen.add(lesson["id"])
                for q in lesson["questions"]:
                    if not 0 <= q["answer"] < len(q["options"]):
                        raise ValueError(f"INVALID_ANSWER {path.name}:{lesson['id']}")
        if not seen or track["track_id"] in tracks:
            raise ValueError(f"INVALID_TRACK {path.name}")
        tracks[track["track_id"]] = track
    return tracks


def lessons_of(track: dict) -> dict:
    return {l["id"]: l for m in track["modules"] for l in m["lessons"]}


def public_view(track: dict) -> dict:
    """Copy of the track without the answer key."""
    out = json.loads(json.dumps(track))
    for lesson in lessons_of(out).values():
        del lesson["questions"]  # served only inside an attempt
    return out


def revision(lesson: dict) -> str:
    """Changes when the questions change, so old scores stop counting."""
    raw = json.dumps(lesson["questions"], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def progress(db, user_id: int, track: dict) -> dict:
    lessons = lessons_of(track)
    rows = db.course_scores(user_id, track["track_id"])
    scores = {i: rows[(i, revision(l))] for i, l in lessons.items() if (i, revision(l)) in rows}
    passed = sum(s >= track["pass_percent"] for s in scores.values())
    done = passed == len(lessons)
    return {"scores": scores, "passed": passed, "total": len(lessons), "completed": done,
            "pass_percent": track["pass_percent"], "certificate_available": done and track.get("certificate") is True}


def _payload(cert: dict) -> str:
    body = {k: v for k, v in cert.items() if k != "signature"}
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def issue_certificate(db, user: dict, track: dict) -> dict:
    if not progress(db, user["id"], track)["certificate_available"]:
        raise PermissionError("CERTIFICATE_REQUIREMENTS_NOT_MET")
    revisions = "".join(revision(l) for l in lessons_of(track).values())
    cert = {"type": "BW-TRACK-KNOWLEDGE", "track_id": track["track_id"], "title": track["title"],
            "user_id": user["id"], "name": user["display_name"], "lessons": len(lessons_of(track)),
            "pass_percent": track["pass_percent"],
            "content_revision": hashlib.sha256(revisions.encode()).hexdigest()[:16],
            "issued_at": datetime.now(timezone.utc).isoformat()}
    cert["signature"] = db._sign_certificate_payload(_payload(cert))
    return cert


def verify_certificate(db, cert: dict) -> bool:
    signature = str(cert.get("signature", ""))
    expected = db._sign_certificate_payload(_payload(cert))
    return hmac.compare_digest(expected.encode(), signature.encode())
