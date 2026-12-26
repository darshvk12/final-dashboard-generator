"""Accounts and sessions. The session is an HttpOnly cookie, so page scripts can't read it."""
from __future__ import annotations

import datetime as dt
import logging
import smtplib
import ssl
import threading
import time
from collections import defaultdict, deque
from email.message import EmailMessage
from email.utils import formataddr

import bcrypt
import jwt
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, Response
from pydantic import BaseModel, EmailStr, Field, field_validator
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import config, storage
from .db import Dataset, Usage, User, get_db, now

router = APIRouter(prefix="/api/auth")
log = logging.getLogger("dashgen")
COOKIE = "dashgen_session"
_DUMMY = bcrypt.hashpw(b"not a password", bcrypt.gensalt())


class RateLimit:
    """Per-process sliding window. Use a shared store such as Redis if you run several servers."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str, limit: int, seconds: int):
        t = time.monotonic()
        with self.lock:
            q = self.hits[key]
            while q and q[0] < t - seconds:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "Too many attempts. Wait a few minutes and try again.")
            q.append(t)
            if len(self.hits) > 50_000:
                self.hits = defaultdict(deque, {k: v for k, v in self.hits.items() if v and v[-1] > t - 3600})


limiter = RateLimit()


def client_ip(request: Request) -> str:
    if config.VERCEL:   # Vercel overwrites this header, so visitors can't forge it
        return request.headers.get("x-forwarded-for", "").split(",")[0].strip() or "unknown"
    return request.client.host if request.client else "unknown"


def _hash(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


def _token(purpose: str, user: User, life: dt.timedelta) -> str:
    return jwt.encode({"sub": user.id, "v": user.session_version, "p": purpose, "exp": dt.datetime.now(dt.timezone.utc) + life}, config.SECRET_KEY, "HS256")


def _user_from(token: str, purpose: str, db: Session) -> User | None:
    try:
        d = jwt.decode(token, config.SECRET_KEY, algorithms=["HS256"], options={"require": ["exp", "sub"]})
    except jwt.PyJWTError:
        return None
    u = db.get(User, d["sub"]) if d.get("p") == purpose else None
    return u if u and u.session_version == d.get("v") else None


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    u = _user_from(request.cookies.get(COOKIE, ""), "session", db)
    if not u:
        raise HTTPException(401, "Sign in to continue.")
    return u


def _sign_in(response: Response, user: User):
    life = dt.timedelta(days=config.SESSION_DAYS)
    response.set_cookie(COOKIE, _token("session", user, life), max_age=int(life.total_seconds()), httponly=True, samesite="lax",
                        secure=config.APP_URL.startswith("https://"), path="/")


def month() -> str:
    return now().strftime("%Y-%m")


def public(user: User, db: Session) -> dict:
    used = db.scalar(select(Usage.asks).where(Usage.user_id == user.id, Usage.month == month())) or 0
    count = len(db.scalars(select(Dataset.id).where(Dataset.user_id == user.id)).all())
    return {"id": user.id, "email": user.email, "name": user.name, "plan": user.plan, "limits": config.PLANS[user.plan],
            "usage": {"datasets": count, "asks": used}, "has_billing": bool(user.stripe_customer)}


def _check_password(v: str) -> str:
    if len(v) < 8:
        raise ValueError("Use at least 8 characters for the password.")
    if len(v.encode()) > 72:
        raise ValueError("Use a password of at most 72 characters.")
    return v


class SignUp(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    email: EmailStr
    password: str
    _p = field_validator("password")(_check_password)


class Login(BaseModel):
    email: EmailStr
    password: str = Field(max_length=200)


class Forgot(BaseModel):
    email: EmailStr


class Reset(BaseModel):
    token: str
    password: str
    _p = field_validator("password")(_check_password)


class Delete(BaseModel):
    password: str = Field(max_length=200)


@router.post("/signup")
def signup(body: SignUp, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check(f"signup:{client_ip(request)}", 10, 3600)
    u = User(email=body.email.lower(), name=body.name.strip() or "Friend", password_hash=_hash(body.password))
    db.add(u)
    try:
        db.commit()
    except IntegrityError:
        raise HTTPException(409, "An account with this email already exists. Sign in instead.") from None
    _sign_in(response, u)
    return public(u, db)


@router.post("/login")
def login(body: Login, request: Request, response: Response, db: Session = Depends(get_db)):
    limiter.check(f"login-ip:{client_ip(request)}", 30, 900)
    limiter.check(f"login:{body.email.lower()}", 8, 900)
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    # Always run bcrypt, so timing doesn't reveal which emails have accounts.
    ok = bcrypt.checkpw(body.password.encode()[:72], u.password_hash.encode() if u else _DUMMY)
    if not u or not ok:
        raise HTTPException(401, "Email or password is incorrect.")
    _sign_in(response, u)
    return public(u, db)


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return public(user, db)


def _send_reset(email: str, link: str):
    if not config.SMTP_HOST:
        if config.PRODUCTION:
            log.error("Password reset requested but SMTP_HOST is not set, so no email was sent.")
        else:
            log.warning("SMTP is not configured. Password reset link (development only): %s", link)
        return
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = "Reset your DashGen password", config.MAIL_FROM or formataddr(("DashGen AI", config.SMTP_USER)), email
    msg.set_content(f"Open this link within one hour to choose a new password:\n\n{link}\n\nIf you didn't ask for this, ignore this email.")
    try:
        safe = ssl.create_default_context()     # checks that it really is the mail server before sending the password
        with (smtplib.SMTP_SSL(config.SMTP_HOST, config.SMTP_PORT, timeout=20, context=safe) if config.SMTP_PORT == 465
              else smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20)) as s:
            if config.SMTP_PORT != 465:
                s.starttls(context=safe)
            if config.SMTP_USER:
                s.login(config.SMTP_USER, config.SMTP_PASSWORD)
            s.send_message(msg)
    except (OSError, ValueError, smtplib.SMTPException):
        log.exception("Password reset email failed")


def _may_mail(email: str) -> bool:
    """Three emails an hour to one address, so nobody can flood it. The page says the same either way."""
    try:
        limiter.check(f"forgot-mail:{email}", 3, 3600)
    except HTTPException:
        return False
    return True


@router.post("/forgot")
def forgot(body: Forgot, request: Request, tasks: BackgroundTasks, db: Session = Depends(get_db)):
    limiter.check(f"forgot:{client_ip(request)}", 5, 3600)
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    started = time.monotonic()
    if u and _may_mail(u.email):
        # In the fragment, so the token never reaches server logs or referrers.
        job = (_send_reset, u.email, f"{config.APP_URL}/reset#{_token('reset', u, dt.timedelta(hours=1))}")
        if config.VERCEL:   # work left for after the response may never run there
            job[0](*job[1:])
        else:
            tasks.add_task(*job)
    if config.VERCEL:   # the same wait either way, so timing doesn't reveal which emails have accounts
        time.sleep(max(0, 4 - (time.monotonic() - started)))
    return {"ok": True}


@router.post("/reset")
def reset(body: Reset, response: Response, db: Session = Depends(get_db)):
    u = _user_from(body.token, "reset", db)
    if not u:
        raise HTTPException(400, "This reset link has expired or was already used. Request a new one.")
    u.password_hash = _hash(body.password)
    u.session_version += 1
    db.commit()
    _sign_in(response, u)
    return public(u, db)


@router.post("/delete")
def delete_account(body: Delete, response: Response, user: User = Depends(current_user), db: Session = Depends(get_db)):
    limiter.check(f"delete:{user.id}", 5, 900)
    if not bcrypt.checkpw(body.password.encode()[:72], user.password_hash.encode()):
        raise HTTPException(403, "Password is incorrect.")
    if user.stripe_subscription:
        raise HTTPException(409, "Cancel your subscription under Manage billing first, then delete the account.")
    ids, user_id = db.scalars(select(Dataset.id).where(Dataset.user_id == user.id)).all(), user.id
    db.delete(user)
    db.commit()
    for i in ids:
        storage.delete(i)
    storage.forget_uploads(user_id)
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}
