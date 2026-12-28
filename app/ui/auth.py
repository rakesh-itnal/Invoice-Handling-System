"""Sign-in for a web screen that is open to the internet.

Off by default: on a laptop the screen lets you pick any name and role. Set WEB_USERS and every
page needs a password, and the role comes from this list instead of from the browser:

    WEB_USERS=asha:her-password:ap_executive,ravi:his-password:finance_manager

A signed cookie remembers who signed in. It holds a name and an expiry time, never the role or
the password. SESSION_SECRET keeps sign-ins valid across restarts; without it a new one is made
at every start.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import html
import os
import re
import secrets
import time
from dataclasses import dataclass, field

from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response

COOKIE = "session"
NAME = re.compile(r"[A-Za-z0-9._-]{1,40}")
ROLES = {"ap_executive", "finance_manager"}
SESSION_SECONDS = 8 * 3600
MAX_FAILURES, FAILURE_WINDOW_SECONDS = 10, 300
MAX_FORM_BYTES = 4096


@dataclass(frozen=True)
class User:
    name: str
    password: str
    role: str


def parse_users(text: str) -> dict[str, User]:
    """A mistake stops the server: a typo must never leave the screen open."""
    users = {}
    for entry in filter(None, (part.strip() for part in text.split(","))):
        parts = entry.split(":")
        if len(parts) != 3 or not all(parts) or parts[2] not in ROLES or not NAME.fullmatch(parts[0]):
            raise ValueError("WEB_USERS must look like name:password:role, with role one of " + ", ".join(sorted(ROLES)))
        if parts[0] in users:
            raise ValueError(f"WEB_USERS names {parts[0]} twice")
        users[parts[0]] = User(*parts)
    if text.strip() and not users:
        raise ValueError("WEB_USERS is set but holds no users")
    return users


@dataclass
class Auth:
    users: dict[str, User]
    secret: bytes = field(default_factory=lambda: secrets.token_bytes(32))
    failures: dict[str, list[float]] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Auth:
        secret = os.environ.get("SESSION_SECRET", "").encode() or secrets.token_bytes(32)
        return cls(parse_users(os.environ.get("WEB_USERS", "")), secret)

    @property
    def enabled(self) -> bool:
        return bool(self.users)

    def _sign(self, payload: str) -> str:
        return hmac.new(self.secret, payload.encode(), hashlib.sha256).hexdigest()

    def token(self, user: User) -> str:
        payload = base64.urlsafe_b64encode(f"{user.name}|{int(time.time()) + SESSION_SECONDS}".encode()).decode()
        return f"{payload}.{self._sign(payload)}"

    def current(self, request: Request) -> User | None:
        payload, _, signature = request.cookies.get(COOKIE, "").partition(".")
        if not hmac.compare_digest(signature.encode(), self._sign(payload).encode()):
            return None
        try:
            name, expires = base64.urlsafe_b64decode(payload).decode().split("|")
        except (binascii.Error, ValueError):
            return None
        return self.users.get(name) if int(expires) > time.time() else None

    def check(self, name: str, password: str) -> User | None:
        """Compares even for an unknown name, so the reply time does not reveal which names exist."""
        user = self.users.get(name)
        same = hmac.compare_digest(password.encode(), (user.password if user else secrets.token_hex(16)).encode())
        return user if user and same else None

    def locked(self, name: str) -> bool:
        since = time.monotonic() - FAILURE_WINDOW_SECONDS
        recent = [t for t in self.failures.get(name, []) if t > since]
        if name in self.failures:
            self.failures[name] = recent
        return len(recent) >= MAX_FAILURES

    def failed(self, name: str) -> None:
        if name in self.users:  # only real names, so guesses cannot fill the memory
            self.failures.setdefault(name, []).append(time.monotonic())


def _is_https(request: Request) -> bool:
    return "https" in (request.url.scheme, request.headers.get("x-forwarded-proto", ""))


def login_page(message: str = "", status: int = 200) -> Response:
    note = f'<p role="alert">{html.escape(message)}</p>' if message else ""
    return HTMLResponse(PAGE.replace("{note}", note), status_code=status, headers={
        "Cache-Control": "no-store", "X-Frame-Options": "DENY",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self'; "
                                   "form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


async def login(request: Request, auth: Auth) -> Response:
    if not auth.enabled or auth.current(request):
        return RedirectResponse("/", status_code=303)
    if request.method != "POST":
        return login_page()
    if int(request.headers.get("content-length") or MAX_FORM_BYTES + 1) > MAX_FORM_BYTES:
        return login_page("That did not work. Try again.", 413)
    form = await request.form()
    name, password = str(form.get("name", "")).strip(), str(form.get("password", ""))
    if auth.locked(name):
        return login_page("Too many attempts. Wait five minutes and try again.", 429)
    user = auth.check(name, password)
    if user is None:
        auth.failed(name)
        return login_page("Wrong name or password.", 401)
    auth.failures.pop(name, None)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, auth.token(user), max_age=SESSION_SECONDS, httponly=True, samesite="strict",
                        secure=_is_https(request))
    return response


async def logout(_request: Request) -> Response:
    response = RedirectResponse("/login", status_code=303)
    response.delete_cookie(COOKIE)
    return response


PAGE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sign in</title><link rel="icon" href="/favicon.svg"><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#0f1b2d;
font:15px/1.5 system-ui,sans-serif;color:#0f1b2d}form{width:min(340px,92vw);background:#fff;border-radius:10px;padding:28px}
h1{margin:0 0 18px;font-size:21px}label{display:block;margin:12px 0 4px;font-size:13px;font-weight:600}
input{width:100%;padding:10px;border:1px solid #94a3b8;border-radius:6px;font:inherit}
button{width:100%;margin-top:20px;padding:11px;border:0;border-radius:6px;background:#1d4ed8;color:#fff;font:inherit;
font-weight:600;cursor:pointer}p{margin:0 0 6px;padding:8px 10px;border-radius:6px;background:#fee2e2;color:#991b1b;font-size:14px}
</style></head><body><form method="post" action="/login"><h1>Sign in</h1>{note}
<label for="name">Name</label><input id="name" name="name" autocomplete="username" required autofocus>
<label for="password">Password</label><input id="password" name="password" type="password" autocomplete="current-password" required>
<button>Sign in</button></form></body></html>"""
