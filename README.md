# Course "Python in Industrial Environment"
## Lab #4

**Author:** Wang Kexin
**Instructor:** Kiryl Atrokhau
**Topic:** Kanban board
**Level:** excellent

**Application:** https://py4-wang.onrender.com
**Repository:** https://github.com/Wangkeeex/py4_wang

## What is implemented

Satisfactory level:

- The project is split into modules: `main.py` (application), `config.py` (settings), `db.py` (SQLite connection), `models.py` (tables), `auth.py` (passwords and sign-in), `crud.py` (queries), `schemas.py` (validation), `seed.py` (demo boards), `templating.py` (Jinja2 setup), `routers/` (pages, account pages, JSON API, API docs), `errors.py` (error responses)
- Add, edit and delete a task; deleting asks for confirmation
- Move a task by dragging its note to another lane, with the arrow buttons on the note (keyboard and phones), or to any lane from its page
- A page for each task with all its fields
- Search by text in titles and descriptions, filter by priority
- Form validation: errors are shown next to the fields, the response status is 422
- Pages are built from Jinja2 templates; styles and scripts are in `app/static`; light and dark theme; works on phones
- Data is stored in SQLite (`kanban.db`) and is kept after a restart
- Startup creates the SQLite tables and seeds two demo boards with ten tasks. Restarting with the same database reuses those records.

Good level:

- Three related tables, each "one to many": a **board** has lanes, a **lane** has tasks
- Deleting a board deletes its lanes and their tasks; deleting a lane deletes its tasks. SQLite foreign keys are switched on (`PRAGMA foreign_keys = ON`) and declared with `ON DELETE CASCADE`, so no orphaned rows are left
- Pages for boards: list of all boards, create, rename, delete
- Pages for lanes: add a lane, rename it, mark it as a "done" lane, move it left or right, delete it
- New accounts can get private copies of "Lab 4 · Kanban board" and "Exam session", including their lanes and tasks.
- JSON API under `/api` with GET, POST, PUT, PATCH and DELETE, status codes 200, 201, 204, 404 and 422 (see the table below)
- PUT replaces a whole record, PATCH changes only the fields sent; a task can only be moved to a lane of its own board (otherwise 422)
- Boards and lanes in the API carry task counts (`task_count`, `done_count`)
- Interactive API documentation at `/docs`, where every request can be tried with ready example data; a bar at the top leads back to the boards
- Errors under `/api` are answered in JSON; errors on pages show an HTML page
- Git history with meaningful commits; `.gitignore` keeps out `.venv`, `.env` and `*.db`
- Deployed on Render (free plan), with a health check at `/api/health`, see "Deployment"
- Code style is checked with ruff (PEP 8, lines up to 79 characters)

Excellent level:

- Register, log in and log out. Errors are shown on the page: the name is taken, wrong name or password, passwords do not match, too short
- Passwords are stored only as Argon2 hashes (`pwdlib`), each with its own salt; a wrong name and a wrong password give the same message and take the same time
- Every page needs a signed-in user; without one the login page opens and, after logging in, the requested page follows
- A **user** owns boards (one to many, `ON DELETE CASCADE`). Each user sees and changes only their own boards, lanes and tasks: another user's record answers 404 on the pages and in the API, and a task cannot be put into another user's lane (422)
- The API answers 401 without a signed-in user (see "Authentication" below); `/api/health`, `/api/users` and `/api/token` are open
- Account page: change the password, make and revoke API tokens, delete the account with all its data
- `pytest` runs 69 tests on a temporary database (the working `kanban.db` is never opened). They cover CRUD, 404 and 422, unauthenticated access, user isolation, duplicate usernames, startup seeding and independent demo copies.

Beyond the level:

- Personal API tokens: made on the account page or at `/api/token`, shown once, stored only as SHA-256 hashes, can be revoked; `/docs` signs in through its **Authorize** button
- Every site form carries a CSRF token from the session, so another site cannot send forms in the user's name; the session cookie is `HttpOnly`, `SameSite=Lax`, and `Secure` on Render
- Five wrong passwords in a row lock the name for five minutes (429)
- Registration through the API (`POST /api/users`, 409 if the name is taken)
- GitHub Actions run ruff and the tests on every push (`.github/workflows/ci.yml`)
- Task history: every task keeps a timeline of what happened to it (added, moved, finished, reopened, edited with the changed fields, due date moved), shown on the task page and at `/api/tasks/{id}/history`. It is a fifth table, `task_events`, one to many from tasks, deleted with its task
- "Needs attention" on the boards page: open tasks of all your boards in three groups, overdue, due today and coming up (today and tomorrow, or the next 7 days), each saying how late it is. One click marks a task done or moves its due date to tomorrow or next week. A red badge in the top bar of every page counts the tasks that are overdue or due today. The same list is in the API at `/api/tasks/due`, with the board, the lane and `days_left` of each task

## Authentication

- **Site:** a signed session cookie (`kanban_session`, Starlette `SessionMiddleware`, signed with `SECRET_KEY`). It holds the user id, a stamp made from the password hash and the CSRF token, and lasts 14 days. Logging out clears it. The stamp ties the session to one account and its password: changing the password ends the sessions on other devices, and an old cookie cannot open a new account after the database is reset.
- **API, way 1:** the same session. When you are logged in on the site, `/api/...` and the **Execute** buttons in `/docs` work at once.
- **API, way 2:** a personal token in the header `Authorization: Bearer <token>`. Get one on the account page, or from the API:

```bash
curl -X POST https://py4-wang.onrender.com/api/token -d "username=student&password=your-password"
# {"access_token": "kb_...", "token_type": "bearer"}
curl https://py4-wang.onrender.com/api/boards -H "Authorization: Bearer kb_..."
```

Without a session or a valid token every other `/api` request answers `401` with `WWW-Authenticate: Bearer`.

## Running on your computer

Python 3.13 is required.

Windows (PowerShell):

```powershell
git clone https://github.com/Wangkeeex/py4_wang.git
cd py4_wang
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app.main:app --reload
```

macOS / Linux:

```bash
git clone https://github.com/Wangkeeex/py4_wang.git
cd py4_wang
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Then open http://127.0.0.1:8000 for the site and http://127.0.0.1:8000/docs for the API.

Open the site and press **Create account**. Keep **Start with two example boards** checked to get your own editable copies, with task deadlines relative to the day you register. Clear the checkbox to start with an empty boards list.

The first start creates `kanban.db` in the project folder by default. Startup stores the demo boards under a system account that cannot sign in. The app seeds them once per database, even if no one has registered yet. Each registration copies the stored examples only when the option is selected.

An existing database from the account-based version gets the system demo boards on the next start. For a database from before accounts were added, back up the old file and start with a fresh database. This project does not use schema migrations.

Environment variables (all optional on your computer):

| Variable | What it does | Default |
|---|---|---|
| `SECRET_KEY` | Signs the session cookie. Set any long random text to stay logged in across restarts | a new random key at every start |
| `DATABASE_URL` | SQLite database to use | `sqlite:///kanban.db` in the project folder |
| `SECURE_COOKIES` | `1` sends the session cookie over HTTPS only | `1` on Render, otherwise off |

For example, in PowerShell: `$env:SECRET_KEY = "some-long-random-text"` before starting uvicorn.

Tests and style check:

```bash
pip install -r requirements-dev.txt
pytest
ruff check .
ruff format --check .
```

`pytest` runs from the project root on its own temporary database; it does not open `kanban.db`. Run `pytest tests/test_seed.py` to check empty-database startup, repeat startup, and registration from the stored templates.

## Switching appearances

Choose **Appearance** in the top bar. On narrower screens, the button is labeled **Style**. Pick **Sticky Notes** (the default), **Ledger**, **Metro**, **Night Grid**, or **Soft Studio**.

The style changes immediately, and the browser remembers your choice when you refresh or return to the site. Choose **Sticky Notes** at any time to switch back to the default.

## Project structure

```
py4_wang/
├── app/
│   ├── main.py            application, sessions, startup: tables and demo data
│   ├── config.py          settings from environment variables
│   ├── db.py              connection to SQLite, foreign keys on
│   ├── models.py          User, ApiToken, Board, Lane, Task, TaskEvent
│   ├── auth.py            passwords, sessions, tokens, CSRF, login limit
│   ├── schemas.py         validation of form and API data
│   ├── crud.py            database queries, always for one user
│   ├── seed.py            startup demo data and private registration copies
│   ├── templating.py      Jinja2 setup and template helpers
│   ├── errors.py          JSON errors for /api, pages and login redirect
│   ├── routers/pages.py   board, lane and task pages
│   ├── routers/account.py register, log in, log out, account page
│   ├── routers/api.py     JSON API
│   ├── routers/docs.py    /docs page with a way back to the site
│   ├── templates/         Jinja2 templates
│   └── static/            CSS, JavaScript, icon, fonts (see fonts/README.md)
├── tests/                 pytest tests on a temporary database
├── .github/workflows/     ruff and pytest on every push
├── render.yaml            Render service settings
├── requirements.txt
├── requirements-dev.txt   ruff, pytest and httpx2 for checks and tests
├── pytest.ini
├── ruff.toml
├── PRODUCT.md             who the app is for and what it must do
├── DESIGN.md              visual design system ("Sticky-note wall")
└── README.md
```

## JSON API

| Method | Address | What it does | Codes |
|---|---|---|---|
| POST | `/api/users` | Create an account | 201, 409, 422 |
| POST | `/api/token` | Log in with name and password (form fields), get a token | 200, 401, 429 |
| GET | `/api/me` | The signed-in user | 200, 401 |
| GET | `/api/boards` | Your boards | 200 |
| POST | `/api/boards` | Create a board (with To do, In progress, Done lanes unless `?with_lanes=false`) | 201, 422 |
| GET | `/api/boards/{id}` | A board with its lanes | 200, 404 |
| PATCH | `/api/boards/{id}` | Change name or description | 200, 404, 422 |
| PUT | `/api/boards/{id}` | Replace name and description | 200, 404, 422 |
| DELETE | `/api/boards/{id}` | Delete a board with its lanes and tasks | 204, 404 |
| GET | `/api/boards/{id}/lanes` | Lanes of a board, in order | 200, 404 |
| POST | `/api/boards/{id}/lanes` | Add a lane at the end | 201, 404, 422 |
| GET | `/api/lanes/{id}` | A lane | 200, 404 |
| PATCH | `/api/lanes/{id}` | Rename, mark as done, or move (`position`) | 200, 404, 422 |
| DELETE | `/api/lanes/{id}` | Delete a lane with its tasks | 204, 404 |
| GET | `/api/boards/{id}/tasks` | Tasks of a board; `?q=` searches, `?priority=` filters | 200, 404, 422 |
| POST | `/api/tasks` | Create a task in a lane (`lane_id` in the body) | 201, 422 |
| GET | `/api/tasks/due` | Open tasks of all your boards that are overdue or due within `?within_days=` days (default 1) | 200, 422 |
| GET | `/api/tasks/{id}` | A task | 200, 404 |
| GET | `/api/tasks/{id}/history` | What happened to a task, oldest first | 200, 404 |
| PATCH | `/api/tasks/{id}` | Change a task; `lane_id` moves it to another lane of the same board | 200, 404, 422 |
| PUT | `/api/tasks/{id}` | Replace every field of a task | 200, 404, 422 |
| DELETE | `/api/tasks/{id}` | Delete a task | 204, 404 |
| GET | `/api/health` | The service and its database answer | 200 |

Every request except `/api/health`, `/api/users` and `/api/token` answers `401` without a session or token. Another user's board, lane or task answers `404`.

Example:

```bash
curl -X POST https://py4-wang.onrender.com/api/tasks \
  -H "Authorization: Bearer kb_..." \
  -H "Content-Type: application/json" \
  -d '{"lane_id": 1, "title": "Try the API", "priority": "high"}'
```

## Pages

| Method | Address | What it does |
|---|---|---|
| GET, POST | `/register` | Create an account |
| GET, POST | `/login` | Log in; `?next=` is the page to open afterwards |
| POST | `/logout` | Log out |
| GET | `/account` | Account: password, API tokens, delete the account |
| POST | `/account/password`, `/account/tokens`, `/account/tokens/{id}/delete`, `/account/delete` | Account forms |
| GET | `/` | Your boards and the tasks that need attention; `?within=7` looks a week ahead |
| GET, POST | `/boards/new`, `/boards` | New board form, create it |
| GET | `/boards/{id}` | The board; `?q=` searches, `?priority=` filters |
| GET, POST | `/boards/{id}/edit` | Edit a board |
| POST | `/boards/{id}/delete` | Delete a board with its lanes and tasks |
| POST | `/boards/{id}/lanes` | Add a lane |
| GET, POST | `/lanes/{id}/edit` | Edit a lane |
| POST | `/lanes/{id}/move`, `/lanes/{id}/delete` | Move a lane left or right, delete it |
| GET | `/boards/{id}/tasks/new` | New task form; `?lane=` picks the lane |
| POST | `/boards/{id}/tasks` | Create a task |
| GET | `/tasks/{id}` | Task page |
| GET, POST | `/tasks/{id}/edit` | Edit a task |
| POST | `/tasks/{id}/move`, `/tasks/{id}/delete` | Move a task to another lane, delete it |
| POST | `/tasks/{id}/complete`, `/tasks/{id}/postpone` | From the reminders: mark a task done, or set its due date `days` days from today |

## Deployment

- **Hosting:** Render (render.com), free plan, web service connected to this GitHub repository. The settings are in `render.yaml`.
- **Address:** https://py4-wang.onrender.com (API documentation: https://py4-wang.onrender.com/docs)
- **Build command:** `pip install -r requirements.txt`
- **Start command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
- **Settings:** `PYTHON_VERSION=3.13.1` and `SECRET_KEY` (a long random value: `render.yaml` asks Render to generate it, and it can be replaced in the Render dashboard under Environment; it is never stored in the repository). `SECURE_COOKIES` is on by itself on Render.
- **Health check:** `/api/health` answers `{"status": "ok", ...}` when the service and its database work. The board count includes user-owned boards only.
- **Deploys:** every push to `main` deploys again automatically.

Known limitations of the free plan:

- The service sleeps after 15 minutes without requests; the first request after that takes about a minute.
- Render's free service can reset the SQLite file on restart or redeploy. When that happens, startup recreates the tables and the system demo boards. Register again to get a new account and optional private copies.
- Do not use a real password on the published service.
