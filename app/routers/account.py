"""Sign-in pages: register, log in, log out, and the account page."""

from typing import Annotated

from fastapi import APIRouter, Depends, Form, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from pydantic import ValidationError
from sqlalchemy.orm import Session

from app import crud
from app.auth import (
    CurrentUser,
    authenticate,
    check_csrf,
    create_token,
    find_user,
    login_limiter,
    session_user,
    sign_in,
    sign_out,
    verify_password,
)
from app.db import get_db
from app.models import TOKEN_NAME_MAX_LENGTH, User
from app.schemas import UserIn, error_messages
from app.templating import templates

router = APIRouter(include_in_schema=False, dependencies=[Depends(check_csrf)])

DbSession = Annotated[Session, Depends(get_db)]
UNPROCESSABLE = status.HTTP_422_UNPROCESSABLE_CONTENT


def _see_other(path: str) -> RedirectResponse:
    return RedirectResponse(path, status_code=status.HTTP_303_SEE_OTHER)


def _safe_next(target: str) -> str:
    """Only go on to a path of this site after signing in."""
    if target.startswith("/") and not target.startswith("//"):
        return target
    return "/"


# Log in


def _render_login(
    request: Request,
    values: dict,
    error: str = "",
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "login.html",
        {"values": values, "error": error},
        status_code=status_code,
    )


@router.get("/login", response_class=HTMLResponse, name="login")
def login_page(request: Request, db: DbSession, next: str = "/"):
    if session_user(request, db) is not None:
        return _see_other(_safe_next(next))
    return _render_login(request, {"username": "", "next": _safe_next(next)})


@router.post("/login", response_class=HTMLResponse, name="login_submit")
def login_submit(
    request: Request,
    db: DbSession,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    next: Annotated[str, Form()] = "/",
):
    values = {"username": username, "next": _safe_next(next)}
    if not username.strip() or not password:
        return _render_login(
            request,
            values,
            "Enter your name and password.",
            status_code=UNPROCESSABLE,
        )
    if login_limiter.blocked(username):
        return _render_login(
            request,
            values,
            "Too many wrong passwords. Wait a few minutes and try again.",
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        )
    user = authenticate(db, username, password)
    if user is None:
        login_limiter.failed(username)
        return _render_login(
            request,
            values,
            "Wrong name or password.",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    login_limiter.succeeded(username)
    sign_in(request, user)
    return _see_other(values["next"])


@router.post("/logout", name="logout")
def logout(request: Request):
    sign_out(request)
    return _see_other(request.app.url_path_for("login"))


# Register


def _render_register(
    request: Request,
    values: dict,
    errors: dict[str, str] | None = None,
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "register.html",
        {"values": values, "errors": errors or {}},
        status_code=status_code,
    )


@router.get("/register", response_class=HTMLResponse, name="register")
def register_page(request: Request, db: DbSession):
    if session_user(request, db) is not None:
        return _see_other("/")
    return _render_register(request, {"username": "", "demo": True})


@router.post("/register", response_class=HTMLResponse, name="register_submit")
def register_submit(
    request: Request,
    db: DbSession,
    username: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
    demo: Annotated[str, Form()] = "",
):
    values = {"username": username, "demo": demo == "on"}
    try:
        data = UserIn(username=username, password=password)
        errors = {}
    except ValidationError as error:
        data, errors = None, error_messages(error)
    if password and confirm != password:
        errors.setdefault("confirm", "The passwords do not match.")
    if data is not None and find_user(db, data.username) is not None:
        errors["username"] = "This name is taken. Choose another one."
    if errors:
        return _render_register(
            request, values, errors, status_code=UNPROCESSABLE
        )
    user = crud.create_user(
        db, data.username, data.password, with_demo=values["demo"]
    )
    sign_in(request, user)
    return _see_other("/")


# Account


def _render_account(
    request: Request,
    user: User,
    errors: dict[str, str] | None = None,
    notice: str = "",
    new_token: str = "",
    status_code: int = status.HTTP_200_OK,
) -> HTMLResponse:
    return templates.TemplateResponse(
        request,
        "account.html",
        {
            "user": user,
            "errors": errors or {},
            "notice": notice,
            "new_token": new_token,
            "board_count": len(user.boards),
            "token_name_max": TOKEN_NAME_MAX_LENGTH,
        },
        status_code=status_code,
    )


_FLASH_NOTICE = "flash_notice"
_FLASH_TOKEN = "flash_token"


def _back_to_account(request: Request, anchor: str = "") -> RedirectResponse:
    path = request.app.url_path_for("account")
    return _see_other(f"{path}#{anchor}" if anchor else path)


@router.get("/account", response_class=HTMLResponse, name="account")
def account(request: Request, user: CurrentUser):
    """Messages from the last form are kept in the session for one view."""
    return _render_account(
        request,
        user,
        notice=request.session.pop(_FLASH_NOTICE, ""),
        new_token=request.session.pop(_FLASH_TOKEN, ""),
    )


@router.post(
    "/account/password", response_class=HTMLResponse, name="change_password"
)
def change_password(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    current: Annotated[str, Form()] = "",
    password: Annotated[str, Form()] = "",
    confirm: Annotated[str, Form()] = "",
):
    errors: dict[str, str] = {}
    if not verify_password(current, user.password_hash):
        errors["current"] = "This is not your current password."
    try:
        UserIn(username=user.username, password=password)
    except ValidationError as error:
        errors["password"] = error_messages(error).get(
            "password", "Choose another password."
        )
    if confirm != password:
        errors.setdefault("confirm", "The passwords do not match.")
    if errors:
        return _render_account(
            request, user, errors=errors, status_code=UNPROCESSABLE
        )
    crud.change_password(db, user, password)
    # Other sessions end with the old password; this one goes on.
    sign_in(request, user)
    request.session[_FLASH_NOTICE] = "Your password is changed."
    return _back_to_account(request)


@router.post(
    "/account/tokens", response_class=HTMLResponse, name="create_token"
)
def new_token(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    name: Annotated[str, Form()] = "",
):
    name = name.strip()
    if not name or len(name) > TOKEN_NAME_MAX_LENGTH:
        return _render_account(
            request,
            user,
            errors={
                "token_name": "Give the token a name of up to 40 characters."
            },
            status_code=UNPROCESSABLE,
        )
    request.session[_FLASH_TOKEN] = create_token(db, user, name)
    return _back_to_account(request, "tokens")


@router.post("/account/tokens/{token_id}/delete", name="delete_token")
def revoke_token(
    request: Request, token_id: int, db: DbSession, user: CurrentUser
):
    crud.delete_token(db, user, token_id)
    return _back_to_account(request, "tokens")


@router.post(
    "/account/delete", response_class=HTMLResponse, name="delete_account"
)
def delete_account(
    request: Request,
    db: DbSession,
    user: CurrentUser,
    password: Annotated[str, Form()] = "",
):
    if not verify_password(password, user.password_hash):
        return _render_account(
            request,
            user,
            errors={"delete": "Wrong password: the account is kept."},
            status_code=UNPROCESSABLE,
        )
    crud.delete_user(db, user)
    sign_out(request)
    return _see_other(request.app.url_path_for("register"))
