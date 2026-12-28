import os
import time
from pathlib import Path
from typing import List, Optional

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app import assessment, identity
from app.assessment import AttemptError
from app.curriculum import issue_certificate, lessons_of, load_curriculum, progress, public_view, verify_certificate as verify_track_certificate
from app.db import SchoolDB
from app.rate_limit import AuthRateLimiter, LOGIN_MAX_ATTEMPTS, LOGIN_WINDOW_SECONDS, REGISTER_MAX_ATTEMPTS, REGISTER_WINDOW_SECONDS, RateLimitExceeded

BASE_DIR = Path(__file__).resolve().parent.parent
PUBLIC_DIR = BASE_DIR / "public"
DEFAULT_DB = os.getenv("BW_DB_PATH", str(BASE_DIR / "data" / "blackwolf_school.db"))

class RegisterReq(BaseModel):
    username: str = Field(..., min_length=3, max_length=40)
    password: str = Field(..., min_length=8, max_length=128)
    display_name: str = Field("", max_length=80)
    invite_code: str = Field("", max_length=100)

class LoginReq(BaseModel):
    username: str = Field(..., min_length=1, max_length=40)
    password: str = Field(..., min_length=1, max_length=128)

class PasswordReq(BaseModel):
    password: str = Field(..., min_length=8, max_length=128)

class PrefsReq(BaseModel):
    student_name: Optional[str] = Field(None, max_length=80)
    dark_mode: Optional[bool] = None

class SubmitReq(BaseModel):
    answers: List[int] = Field(..., max_length=50)

class InviteReq(BaseModel):
    role: str = "student"
    max_uses: int = 1
    days: int = 7

class RevokeReq(BaseModel):
    code: str

class StatusReq(BaseModel):
    status: str


def create_app(db_path: Optional[str] = None, cert_secret: Optional[str] = None, open_registration: Optional[bool] = None) -> FastAPI:
    if open_registration is None:
        open_registration = os.getenv("BW_OPEN_REGISTRATION") == "1"
    app = FastAPI(title="BLACKWOLF AI School", version="3.8.3")
    db = SchoolDB(db_path or DEFAULT_DB, cert_secret=cert_secret)
    limiter = AuthRateLimiter(db)
    curriculum = load_curriculum()
    app.state.db = db
    app.state.curriculum = curriculum

    def client_ip(request: Request) -> str:
        return request.client.host if request.client and request.client.host else "unknown"

    def require_token_and_user(authorization: Optional[str] = Header(default=None)):
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(status_code=401, detail="UNAUTHORIZED")
        token = authorization.split(" ", 1)[1].strip()
        user = db.resolve_token(token)
        if not user:
            raise HTTPException(status_code=401, detail="UNAUTHORIZED")
        return token, user

    def require_user(ctx=Depends(require_token_and_user)):
        return ctx[1]

    def index_html() -> str:
        return (PUBLIC_DIR / "index.html").read_text(encoding="utf-8")

    @app.get("/", response_class=HTMLResponse)
    @app.get("/learn", response_class=HTMLResponse)
    @app.get("/health", response_class=HTMLResponse)
    def serve_index():
        return HTMLResponse(content=index_html())

    @app.get("/api/health")
    def health():
        try:
            database = db.health_check()
        except Exception:
            database = {"ok": False, "engine": "sqlite", "journal_mode": "unknown"}
        payload = {"status": "ok" if database["ok"] else "degraded", "version": "3.8.3", "database": database, "production_ready": False}
        return JSONResponse(payload, status_code=200 if database["ok"] else 503)

    @app.get("/api/courses")
    def list_courses():
        return {"courses": [{"track_id": t["track_id"], "title": t["title"], "modules": len(t["modules"]), "lessons": len(lessons_of(t)), "pass_percent": t["pass_percent"], "certificate": bool(t.get("certificate"))} for t in curriculum.values()]}

    @app.get("/api/courses/{track_id}")
    def get_course(track_id: str):
        track = curriculum.get(track_id)
        if not track:
            raise HTTPException(status_code=404, detail="TRACK_NOT_FOUND")
        return public_view(track)

    @app.post("/api/courses/{track_id}/lessons/{lesson_id}/attempts")
    def start_attempt(track_id: str, lesson_id: str, user=Depends(require_user)):
        track = curriculum.get(track_id)
        lesson = lessons_of(track).get(lesson_id) if track else None
        if not lesson:
            raise HTTPException(status_code=404, detail="LESSON_NOT_FOUND")
        try:
            return assessment.start(db, user["id"], track_id, lesson)
        except AttemptError as exc:
            code = {"ATTEMPT_LIMIT": 429, "COOLDOWN": 429}.get(str(exc), 409)
            headers = {"Retry-After": "900"} if code == 429 else None
            raise HTTPException(status_code=code, detail=str(exc), headers=headers)

    @app.post("/api/attempts/{attempt_id}/submit")
    def submit_attempt(attempt_id: str, req: SubmitReq, user=Depends(require_user)):
        try:
            return assessment.submit(db, user["id"], attempt_id, req.answers, curriculum)
        except AttemptError as exc:
            code = {"ATTEMPT_NOT_FOUND": 404, "INVALID_ANSWERS": 400, "ATTEMPT_EXPIRED": 409, "ALREADY_SUBMITTED": 409}.get(str(exc), 409)
            raise HTTPException(status_code=code, detail=str(exc))

    @app.get("/api/courses/{track_id}/progress")
    def course_progress(track_id: str, user=Depends(require_user)):
        track = curriculum.get(track_id)
        if not track:
            raise HTTPException(status_code=404, detail="TRACK_NOT_FOUND")
        return progress(db, user["id"], track)

    @app.get("/api/courses/{track_id}/certificate")
    def course_certificate(track_id: str, user=Depends(require_user)):
        track = curriculum.get(track_id)
        if not track:
            raise HTTPException(status_code=404, detail="TRACK_NOT_FOUND")
        try:
            return issue_certificate(db, user, track)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))

    @app.post("/api/course-certificates/verify")
    def course_certificate_verify(cert: dict):
        return {"valid": verify_track_certificate(db, cert)}

    @app.post("/api/auth/register")
    def register(req: RegisterReq, request: Request):
        try:
            limiter.reserve("register_ip", client_ip(request), REGISTER_MAX_ATTEMPTS, REGISTER_WINDOW_SECONDS)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail="RATE_LIMITED", headers={"Retry-After": str(exc.retry_after)})
        try:
            if req.invite_code:
                return identity.register_with_invite(db, req.invite_code, req.username, req.password, req.display_name)
            if not open_registration:
                raise HTTPException(status_code=403, detail="INVITE_REQUIRED")
            return db.register_user(req.username, req.password, req.display_name)
        except HTTPException:
            raise
        except identity.AdmissionError as exc:
            raise HTTPException(status_code=403, detail=str(exc))
        except KeyError:
            raise HTTPException(status_code=409, detail="USERNAME_ALREADY_EXISTS")
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post("/api/auth/login")
    def login(req: LoginReq, request: Request):
        ip = client_ip(request)
        uname = req.username.strip().lower()
        try:
            ip_reservation = limiter.reserve("login_ip", ip, LOGIN_MAX_ATTEMPTS, LOGIN_WINDOW_SECONDS)
        except RateLimitExceeded as exc:
            raise HTTPException(status_code=429, detail="RATE_LIMITED", headers={"Retry-After": str(exc.retry_after)})
        try:
            result = db.authenticate(req.username, req.password)
        except PermissionError:
            result = None
        if not result:
            delay = limiter.record_failure("login_user", uname, LOGIN_WINDOW_SECONDS)
            if delay:
                time.sleep(delay)
            raise HTTPException(status_code=401, detail="INVALID_CREDENTIALS")
        limiter.clear("login_ip", ip, expected=ip_reservation)
        limiter.clear("login_user", uname)
        return result

    @app.put("/api/auth/password")
    def change_password(req: PasswordReq, user=Depends(require_user)):
        try:
            db.change_password(user["id"], req.password)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
        return {"ok": True, "sessions_revoked": True}

    @app.post("/api/auth/logout")
    def logout(ctx=Depends(require_token_and_user)):
        return {"revoked": db.revoke_session(ctx[0])}

    def admin_call(fn, *args):
        try:
            return fn(*args)
        except identity.AdmissionError as exc:
            code = {"FORBIDDEN": 403, "USER_NOT_FOUND": 404}.get(str(exc), 400)
            raise HTTPException(status_code=code, detail=str(exc))

    @app.post("/api/admin/invites")
    def admin_invite(req: InviteReq, user=Depends(require_user)):
        return {"code": admin_call(identity.create_invite, db, user["id"], req.role, req.max_uses, req.days)}

    @app.post("/api/admin/invites/revoke")
    def admin_revoke(req: RevokeReq, user=Depends(require_user)):
        return {"revoked": admin_call(identity.revoke_invite, db, user["id"], req.code)}

    @app.get("/api/admin/users")
    def admin_users(status: Optional[str] = None, user=Depends(require_user)):
        return {"users": admin_call(identity.list_users, db, user["id"], status)}

    @app.post("/api/admin/users/{user_id}/status")
    def admin_status(user_id: int, req: StatusReq, user=Depends(require_user)):
        admin_call(identity.set_status, db, user["id"], user_id, req.status)
        return {"ok": True}

    @app.get("/api/state")
    def get_state(user=Depends(require_user)):
        return {"user": user, "state": db.get_user_state(user["id"])}

    @app.put("/api/prefs")
    def put_prefs(req: PrefsReq, user=Depends(require_user)):
        return {"state": db.update_prefs(user["id"], req.student_name, req.dark_mode)}

    app.mount("/", StaticFiles(directory=PUBLIC_DIR, html=True), name="frontend")
    return app

app = create_app()
