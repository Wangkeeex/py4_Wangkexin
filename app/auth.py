"""Passwords, sign-in, sessions, API tokens and form protection.

The site signs a user in with a session cookie. The API accepts the same
session, or a personal token sent as ``Authorization: Bearer <token>``.
"""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from datetime import UTC, date, datetime
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import OAuth2PasswordBearer
from pwdlib import PasswordHash
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import DEMO_OWNER_USERNAME, ApiToken, Board, Lane, Task, User

TOKEN_PREFIX = "kb_"
SESSION_USER = "user_id"
SESSION_STAMP = "stamp"
SESSION_CSRF = "csrf"

_password_hash = PasswordHash.recommended()


# Passwords


def hash_password(password: str) -> str:
    """Hash with Argon2; the hash includes a random salt."""
    return _password_hash.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    return _password_hash.verify(password, password_hash)


# A hash to compare against when the user does not exist, so a wrong
# name takes as long to answer as a wrong password.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def authenticate(db: Session, username: str, password: str) -> User | None:
    user = find_user(db, username)
    if user is None:
        verify_password(password, _DUMMY_HASH)
        return None
    return user if verify_password(password, user.password_hash) else None


def find_user(db: Session, username: str) -> User | None:
    """Usernames are unique without regard to letter case."""
    return db.scalar(
        select(User).where(
            func.lower(User.username) == username.strip().lower(),
            User.username != DEMO_OWNER_USERNAME,
        )
    )


# Sessions


def _session_stamp(user: User) -> str:
    """Ties a session to one account and its current password.

    The password hash has a random salt, so the stamp is different for a
    new account that gets the id of an old one, and after a password
    change.
    """
    return hashlib.sha256(user.password_hash.encode()).hexdigest()


def sign_in(request: Request, user: User) -> None:
    """Start a fresh session for the user."""
    request.session.clear()
    request.session[SESSION_USER] = user.id
    request.session[SESSION_STAMP] = _session_stamp(user)
    request.session[SESSION_CSRF] = secrets.token_urlsafe(32)


def sign_out(request: Request) -> None:
    request.session.clear()


def session_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get(SESSION_USER)
    user = db.get(User, user_id) if user_id is not None else None
    if user is None or user.username == DEMO_OWNER_USERNAME:
        return None
    if request.session.get(SESSION_STAMP) != _session_stamp(user):
        return None
    return user


# Form protection: every form sends back a token kept in the session, so
# another site cannot submit forms in the user's name.


def csrf_token(request: Request) -> str:
    token = request.session.get(SESSION_CSRF)
    if token is None:
        token = secrets.token_urlsafe(32)
        request.session[SESSION_CSRF] = token
    return token


async def check_csrf(request: Request) -> None:
    """Refuse a form sent without the token of this session."""
    if request.method != "POST":
        return
    form = await request.form()
    sent = str(form.get("csrf_token", ""))
    expected = request.session.get(SESSION_CSRF, "")
    if not expected or not secrets.compare_digest(sent, expected):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            "The form has expired. Open the page again and repeat.",
        )


# Pages


class LoginRequiredError(Exception):
    """Raised on a page that needs a signed-in user; leads to /login."""


def page_user(
    request: Request, db: Annotated[Session, Depends(get_db)]
) -> User:
    user = session_user(request, db)
    if user is None:
        raise LoginRequiredError
    request.state.user = user
    request.state.urgent = urgent_count(db, user)
    return user


def urgent_count(db: Session, user: User) -> int:
    """Open tasks of the user that are overdue or due today."""
    query = (
        select(func.count())
        .select_from(Task)
        .join(Lane)
        .join(Board)
        .where(
            Board.owner_id == user.id,
            Lane.is_done.is_(False),
            Task.due_date <= date.today(),
        )
    )
    return db.scalar(query) or 0


# API


_bearer = OAuth2PasswordBearer(
    tokenUrl="/api/token",
    auto_error=False,
    description="A personal token from the account page or /api/token.",
)


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def create_token(db: Session, user: User, name: str) -> str:
    """Make a new token; return it in clear text, once."""
    token = TOKEN_PREFIX + secrets.token_urlsafe(32)
    db.add(
        ApiToken(
            user=user,
            name=name,
            token_hash=_token_hash(token),
            hint=token[-4:],
        )
    )
    db.commit()
    return token


def token_user(db: Session, token: str) -> User | None:
    record = db.scalar(
        select(ApiToken).where(ApiToken.token_hash == _token_hash(token))
    )
    if record is None or record.user.username == DEMO_OWNER_USERNAME:
        return None
    record.last_used_at = datetime.now(UTC)
    db.commit()
    return record.user


def api_user(
    request: Request,
    db: Annotated[Session, Depends(get_db)],
    token: Annotated[str | None, Depends(_bearer)],
) -> User:
    """The user of an API request: a Bearer token or the site session."""
    user = token_user(db, token) if token else session_user(request, db)
    if user is None:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED,
            "Not signed in. Send a session cookie or a Bearer token.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


CurrentUser = Annotated[User, Depends(page_user)]
ApiUser = Annotated[User, Depends(api_user)]


# Too many wrong passwords in a row lock the name for a while.


class LoginLimiter:
    def __init__(self, attempts: int = 5, seconds: float = 300) -> None:
        self.attempts = attempts
        self.seconds = seconds
        self._failures: dict[str, deque[float]] = defaultdict(deque)

    @staticmethod
    def _key(username: str) -> str:
        """The same name however it is typed, as in find_user."""
        return username.strip().lower()

    def _recent(self, username: str) -> deque[float]:
        failures = self._failures[self._key(username)]
        while failures and failures[0] < time.monotonic() - self.seconds:
            failures.popleft()
        return failures

    def blocked(self, username: str) -> bool:
        return len(self._recent(username)) >= self.attempts

    def failed(self, username: str) -> None:
        self._recent(username).append(time.monotonic())

    def succeeded(self, username: str) -> None:
        self._failures.pop(self._key(username), None)

    def reset(self) -> None:
        self._failures.clear()


login_limiter = LoginLimiter()
