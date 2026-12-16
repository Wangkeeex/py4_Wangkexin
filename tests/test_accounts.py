"""Registration, logging in and out, sessions and account settings."""

from fastapi.testclient import TestClient
from sqlalchemy import delete, func, select

from app.db import SessionLocal
from app.main import app
from app.models import DEMO_OWNER_USERNAME, Board, Lane, Task, User
from tests.conftest import PASSWORD, csrf, login, post_form, register


def test_register_signs_in_and_adds_demo_boards(client):
    response = register(client, "alice")
    assert response.status_code == 303
    assert response.headers["location"] == "/"
    page = client.get("/")
    assert page.status_code == 200
    assert "Lab 4 · Kanban board" in page.text
    assert "alice" in page.text


def test_register_without_demo_boards_starts_empty(client):
    register(client, "bob", demo=False)
    assert client.get("/api/boards").json() == []


def test_password_is_stored_only_as_a_hash(alice):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "alice"))
    assert PASSWORD not in user.password_hash
    assert user.password_hash.startswith("$argon2")


def test_taken_name_is_refused_on_the_page(client):
    register(client, "alice")
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    response = register(client, "ALICE")
    assert response.status_code == 422
    assert "This name is taken" in response.text
    with SessionLocal() as db:
        assert set(db.scalars(select(User.username))) == {
            DEMO_OWNER_USERNAME,
            "alice",
        }


def test_register_shows_field_errors(client):
    response = client.post(
        "/register",
        data={
            "csrf_token": csrf(client, "/register"),
            "username": "a b",
            "password": "short",
            "confirm": "other",
        },
    )
    assert response.status_code == 422
    assert "Use only letters, digits" in response.text
    assert "Use at least 8 characters." in response.text
    assert "The passwords do not match." in response.text


def test_pages_need_login(client):
    response = client.get("/")
    assert response.status_code == 303
    assert response.headers["location"] == "/login?next=%2F"
    assert client.get("/boards/1").headers["location"].startswith("/login")
    assert client.get("/account").status_code == 303


def test_wrong_password_and_unknown_name_show_the_same_error(client):
    register(client, "alice")
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    wrong = login(client, "alice", "not the password")
    unknown = login(client, "nobody", PASSWORD)
    for response in (wrong, unknown):
        assert response.status_code == 401
        assert "Wrong name or password." in response.text


def test_login_goes_on_to_the_requested_page(client):
    register(client, "alice")
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    response = client.post(
        "/login",
        data={
            "csrf_token": csrf(client),
            "username": "Alice",
            "password": PASSWORD,
            "next": "/account",
        },
    )
    assert response.headers["location"] == "/account"


def test_login_never_redirects_to_another_site(client):
    register(client, "alice")
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    response = client.post(
        "/login",
        data={
            "csrf_token": csrf(client),
            "username": "alice",
            "password": PASSWORD,
            "next": "//evil.example/",
        },
    )
    assert response.headers["location"] == "/"


def test_logout_ends_the_session(alice):
    response = alice.post("/logout", data={"csrf_token": csrf(alice, "/")})
    assert response.headers["location"] == "/login"
    assert alice.get("/").status_code == 303
    assert alice.get("/api/boards").status_code == 401


def test_many_wrong_passwords_lock_the_name(client):
    register(client, "alice")
    client.post("/logout", data={"csrf_token": csrf(client, "/")})
    for _ in range(5):
        assert login(client, "alice", "wrong").status_code == 401
    locked = login(client, "alice", PASSWORD)
    assert locked.status_code == 429
    assert "Too many wrong passwords" in locked.text


def test_forms_without_the_csrf_token_are_refused(alice):
    response = alice.post("/boards", data={"name": "No token"})
    assert response.status_code == 403
    assert "The form has expired" in response.text
    forged = alice.post(
        "/boards", data={"name": "Forged", "csrf_token": "guess"}
    )
    assert forged.status_code == 403


def test_change_password(alice):
    response = post_form(
        alice,
        "/account/password",
        {
            "current": PASSWORD,
            "password": "a new password",
            "confirm": "a new password",
        },
    )
    assert response.headers["location"] == "/account"
    assert "Your password is changed." in alice.get("/account").text
    alice.post("/logout", data={"csrf_token": csrf(alice, "/")})
    assert login(alice, "alice", PASSWORD).status_code == 401
    assert login(alice, "alice", "a new password").status_code == 303


def test_change_password_needs_the_current_one(alice):
    response = post_form(
        alice,
        "/account/password",
        {
            "current": "wrong",
            "password": "a new password",
            "confirm": "a new password",
        },
    )
    assert response.status_code == 422
    assert "This is not your current password." in response.text


def test_delete_account_removes_everything(alice):
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.username == "alice"))
        boards = user.boards
        lanes = [lane for board in boards for lane in board.lanes]
        tasks = [task for lane in lanes for task in lane.tasks]
        account_records = {
            User: [user.id],
            Board: [board.id for board in boards],
            Lane: [lane.id for lane in lanes],
            Task: [task.id for task in tasks],
        }
        assert tasks
    refused = post_form(alice, "/account/delete", {"password": "wrong"})
    assert refused.status_code == 422
    response = post_form(alice, "/account/delete", {"password": PASSWORD})
    assert response.headers["location"] == "/register"
    with SessionLocal() as db:
        for model, ids in account_records.items():
            remaining = select(func.count()).where(model.id.in_(ids))
            assert db.scalar(remaining) == 0
    assert alice.get("/").status_code == 303


def test_old_session_does_not_open_a_new_account_with_the_same_id(client):
    """Ids start again after the free hosting resets the database."""
    register(client, "alice")
    old_id = client.get("/api/me").json()["id"]
    with SessionLocal() as db:
        db.execute(delete(User).where(User.username == "alice"))
        db.commit()
    newcomer = TestClient(app, follow_redirects=False)
    register(newcomer, "bob")
    assert newcomer.get("/api/me").json()["id"] == old_id
    assert client.get("/api/me").status_code == 401
    assert client.get("/").headers["location"].startswith("/login")


def test_changing_the_password_ends_other_sessions(alice):
    other = TestClient(app, follow_redirects=False)
    login(other, "alice")
    assert other.get("/").status_code == 200
    data = {
        "current": PASSWORD,
        "password": "another horse",
        "confirm": "another horse",
    }
    assert post_form(alice, "/account/password", data).status_code == 303
    assert alice.get("/").status_code == 200
    assert other.get("/").status_code == 303


def test_underscore_in_a_name_is_not_a_wildcard(client):
    register(client, "abcd")
    post_form(client, "/logout")
    assert register(client, "a_cd").status_code == 303


def test_login_needs_the_exact_name(client):
    register(client, "abcd")
    post_form(client, "/logout")
    for name in ("abc%", "abc_", "%"):
        assert login(client, name).status_code == 401
    assert login(client, " ABCD ").status_code == 303


def test_spaces_and_case_do_not_avoid_the_lock(client):
    register(client, "alice")
    post_form(client, "/logout")
    for _ in range(5):
        login(client, "alice", "wrong password")
    for name in ("alice ", " Alice"):
        assert login(client, name).status_code == 429
