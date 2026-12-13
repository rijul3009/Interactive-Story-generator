"""
StoryGen AI — Local Web Server, Authentication & Interactive Story API

Zero-dependency Python 3 server providing:
- Static file serving for index.html, login.html, signup.html, app.html, css/, js/, assets/
- SQLite persistence (data/storygen.db): users, sessions, stories, chapters, story_state
- scrypt password hashing with per-user random salt & constant-time verification
- HttpOnly session cookies backed by hashed session tokens in SQLite
- Real backend AI integration (Gemini / OpenAI) via ai_engine.py

Run:
  python server.py
"""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
from contextlib import closing
from datetime import datetime, timedelta, timezone
from http import cookies
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import ai_engine

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
DB_PATH = DATA_DIR / "storygen.db"
SESSION_COOKIE_NAME = "storygen_session"
SESSION_TTL_DAYS = 7

EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
NAME_REGEX = re.compile(r"^[A-Za-z][A-Za-z\s'\-]{0,49}$")

ALLOWED_GENRES = {
    "Pirate Adventure",
    "Horror",
    "Fantasy",
    "Mystery",
    "Detective",
    "Science Fiction",
    "Romance",
    "Survival",
    "Action & Adventure",
    "Thriller",
}
ALLOWED_LENGTHS = {"Short", "Medium", "Long"}
ALLOWED_DIFFICULTIES = {"Easy", "Normal", "Challenging"}
ALLOWED_TONES = {"Dark", "Funny", "Suspenseful", "Emotional", "Mysterious", "Epic"}
ALLOWED_CHOICES_COUNTS = {2, 3, 4}

# Scrypt parameters (strong memory-hard password hashing)
SCRYPT_N = 2**14
SCRYPT_R = 8
SCRYPT_P = 1
SCRYPT_DKLEN = 64

BLOCKED_STATIC_PATHS = {
    "/server.py",
    "/ai_engine.py",
    "/.gitignore",
    "/.env",
    "/.env.example",
}


def get_db() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    """Initialize SQLite database and all tables if they do not exist."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with closing(get_db()) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                first_name TEXT NOT NULL,
                middle_name TEXT NOT NULL DEFAULT '',
                last_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                password_salt TEXT NOT NULL,
                created_at TEXT NOT NULL
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS sessions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                token_hash TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS stories (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                title TEXT NOT NULL,
                genre TEXT NOT NULL,
                difficulty TEXT NOT NULL DEFAULT 'Normal',
                tone TEXT NOT NULL,
                length TEXT NOT NULL,
                character_name TEXT NOT NULL,
                choices_count INTEGER NOT NULL DEFAULT 3,
                status TEXT NOT NULL DEFAULT 'in_progress',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS chapters (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                story_id INTEGER NOT NULL,
                chapter_number INTEGER NOT NULL,
                chapter_title TEXT NOT NULL,
                content TEXT NOT NULL,
                selected_choice TEXT,
                available_choices_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL,
                UNIQUE (story_id, chapter_number),
                FOREIGN KEY (story_id) REFERENCES stories (id) ON DELETE CASCADE
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS story_state (
                story_id INTEGER PRIMARY KEY,
                current_chapter INTEGER NOT NULL DEFAULT 1,
                story_context TEXT NOT NULL DEFAULT '',
                progress_percent INTEGER NOT NULL DEFAULT 0,
                ending_type TEXT,
                is_completed INTEGER NOT NULL DEFAULT 0,
                updated_at TEXT NOT NULL,
                FOREIGN KEY (story_id) REFERENCES stories (id) ON DELETE CASCADE
            )
            """
        )
        conn.commit()


def hash_password(password: str, salt_bytes: bytes | None = None) -> tuple[str, str]:
    if salt_bytes is None:
        salt_bytes = secrets.token_bytes(16)
    derived = hashlib.scrypt(
        password.encode("utf-8"),
        salt=salt_bytes,
        n=SCRYPT_N,
        r=SCRYPT_R,
        p=SCRYPT_P,
        dklen=SCRYPT_DKLEN,
    )
    return derived.hex(), salt_bytes.hex()


def verify_password(password: str, stored_hash_hex: str, stored_salt_hex: str) -> bool:
    salt_bytes = bytes.fromhex(stored_salt_hex)
    candidate_hash_hex, _ = hash_password(password, salt_bytes)
    return hmac.compare_digest(candidate_hash_hex, stored_hash_hex)


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def validate_password_strength(password: str) -> str | None:
    if not password:
        return "Password is required."
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must be 128 characters or fewer."
    if not re.search(r"[A-Za-z]", password):
        return "Password must include at least one letter."
    if not re.search(r"\d", password):
        return "Password must include at least one number."
    return None


def validate_registration(payload: dict[str, Any]) -> tuple[dict[str, str], dict[str, str]]:
    errors: dict[str, str] = {}
    first_name = str(payload.get("firstName", "")).strip()
    middle_name = str(payload.get("middleName", "")).strip()
    last_name = str(payload.get("lastName", "")).strip()
    email = str(payload.get("email", "")).strip().lower()
    password = str(payload.get("password", ""))

    if not first_name:
        errors["firstName"] = "First name is required."
    elif not NAME_REGEX.match(first_name):
        errors["firstName"] = "Please enter a valid first name."

    if middle_name and not NAME_REGEX.match(middle_name):
        errors["middleName"] = "Please enter a valid middle name."

    if not last_name:
        errors["lastName"] = "Last name is required."
    elif not NAME_REGEX.match(last_name):
        errors["lastName"] = "Please enter a valid last name."

    if not email:
        errors["email"] = "Email address is required."
    elif len(email) > 254 or not EMAIL_REGEX.match(email):
        errors["email"] = "Please enter a valid email address."

    pw_err = validate_password_strength(password)
    if pw_err:
        errors["password"] = pw_err

    cleaned = {
        "first_name": first_name,
        "middle_name": middle_name,
        "last_name": last_name,
        "email": email,
        "password": password,
    }
    return cleaned, errors


def public_user_dict(row: sqlite3.Row) -> dict[str, Any]:
    full_name_parts = [row["first_name"], row["middle_name"], row["last_name"]]
    full_name = " ".join(part for part in full_name_parts if part)
    return {
        "id": row["id"],
        "firstName": row["first_name"],
        "middleName": row["middle_name"],
        "lastName": row["last_name"],
        "fullName": full_name,
        "email": row["email"],
        "createdAt": row["created_at"],
    }


def serialize_chapter(row: sqlite3.Row) -> dict[str, Any]:
    try:
        choices = json.loads(row["available_choices_json"] or "[]")
    except json.JSONDecodeError:
        choices = []
    return {
        "id": row["id"],
        "storyId": row["story_id"],
        "chapterNumber": row["chapter_number"],
        "chapterTitle": row["chapter_title"],
        "content": row["content"],
        "selectedChoice": row["selected_choice"],
        "choices": choices,
        "createdAt": row["created_at"],
    }


def serialize_story_detail(conn: sqlite3.Connection, story_row: sqlite3.Row) -> dict[str, Any]:
    state_row = conn.execute(
        "SELECT * FROM story_state WHERE story_id = ?",
        (story_row["id"],),
    ).fetchone()
    chapter_rows = conn.execute(
        "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
        (story_row["id"],),
    ).fetchall()

    return {
        "id": story_row["id"],
        "title": story_row["title"],
        "genre": story_row["genre"],
        "difficulty": story_row["difficulty"],
        "tone": story_row["tone"],
        "length": story_row["length"],
        "characterName": story_row["character_name"],
        "choicesCount": story_row["choices_count"],
        "status": story_row["status"],
        "createdAt": story_row["created_at"],
        "updatedAt": story_row["updated_at"],
        "state": {
            "currentChapter": state_row["current_chapter"] if state_row else len(chapter_rows),
            "progressPercent": state_row["progress_percent"] if state_row else 0,
            "endingType": state_row["ending_type"] if state_row else None,
            "isCompleted": bool(state_row["is_completed"]) if state_row else False,
            "storyContext": state_row["story_context"] if state_row else "",
        },
        "chapters": [serialize_chapter(r) for r in chapter_rows],
    }


class StoryGenHandler(SimpleHTTPRequestHandler):
    """Serves static frontend files, authentication API, and interactive story API."""

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, directory=str(BASE_DIR), **kwargs)

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        super().end_headers()

    def _send_json(
        self,
        status: int,
        data: dict[str, Any],
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        if extra_headers:
            for key, value in extra_headers:
                self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self) -> dict[str, Any] | None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            return None
        if length < 0 or length > 128 * 1024:
            return None
        raw = self.rfile.read(length)
        if not raw:
            return {}
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            return None
        return parsed if isinstance(parsed, dict) else None

    def _get_session_token(self) -> str | None:
        raw_cookie = self.headers.get("Cookie")
        if not raw_cookie:
            return None
        # Parse manually so unrelated cookies with non-RFC characters on localhost/127.0.0.1
        # never break SimpleCookie.load() and drop our session token.
        prefix = f"{SESSION_COOKIE_NAME}="
        for part in raw_cookie.split(";"):
            item = part.strip()
            if item.startswith(prefix):
                value = item[len(prefix):].strip().strip('"')
                return value or None
        return None

    def _build_session_cookie(self, token: str, clear: bool = False) -> str:
        if clear:
            return (
                f"{SESSION_COOKIE_NAME}=; HttpOnly; SameSite=Lax; Path=/; "
                "Max-Age=0; Expires=Thu, 01 Jan 1970 00:00:00 GMT"
            )
        max_age = SESSION_TTL_DAYS * 24 * 60 * 60
        expires = (datetime.now(timezone.utc) + timedelta(days=SESSION_TTL_DAYS)).strftime(
            "%a, %d %b %Y %H:%M:%S GMT"
        )
        return (
            f"{SESSION_COOKIE_NAME}={token}; HttpOnly; SameSite=Lax; Path=/; "
            f"Max-Age={max_age}; Expires={expires}"
        )

    def _get_authenticated_user(self) -> sqlite3.Row | None:
        token = self._get_session_token()
        if not token:
            return None
        token_digest = hash_token(token)
        current = now_iso()
        with closing(get_db()) as conn:
            return conn.execute(
                """
                SELECT u.id, u.first_name, u.middle_name, u.last_name, u.email, u.created_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ? AND s.expires_at > ?
                """,
                (token_digest, current),
            ).fetchone()

    def _require_user(self) -> sqlite3.Row | None:
        user = self._get_authenticated_user()
        if not user:
            self._send_json(401, {"error": "Please log in to continue."})
            return None
        return user

    def _get_owned_story(self, conn: sqlite3.Connection, story_id: int, user_id: int) -> sqlite3.Row | None:
        return conn.execute(
            "SELECT * FROM stories WHERE id = ? AND user_id = ?",
            (story_id, user_id),
        ).fetchone()

    # ---------- HTTP Method Dispatchers ----------

    def do_GET(self) -> None:
        path = urlparse(self.path).path

        if path.startswith("/data/") or path in BLOCKED_STATIC_PATHS:
            self._send_json(403, {"error": "Access denied."})
            return

        if path == "/api/me":
            user = self._get_authenticated_user()
            if not user:
                self._send_json(401, {"authenticated": False, "user": None})
                return
            self._send_json(200, {"authenticated": True, "user": public_user_dict(user)})
            return

        if path == "/api/ai/status":
            self._send_json(200, ai_engine.get_ai_status())
            return

        if path == "/api/stories":
            user = self._require_user()
            if not user:
                return
            self._handle_list_stories(user)
            return

        story_match = re.fullmatch(r"/api/stories/(\d+)", path)
        if story_match:
            user = self._require_user()
            if not user:
                return
            self._handle_get_story(user, int(story_match.group(1)))
            return

        chapters_match = re.fullmatch(r"/api/stories/(\d+)/chapters", path)
        if chapters_match:
            user = self._require_user()
            if not user:
                return
            self._handle_get_chapters(user, int(chapters_match.group(1)))
            return

        # Redirect legacy .html bookmarks cleanly to single-URL SPA routes
        legacy_redirects = {
            "/index.html": "/",
            "/login.html": "/login",
            "/signup.html": "/signup",
            "/app.html": "/app",
        }
        if path in legacy_redirects:
            self.send_response(302)
            self.send_header("Location", legacy_redirects[path])
            self.end_headers()
            return

        # Serve the single-page application entry point for internal frontend routes
        spa_routes = {"/", "/login", "/signup", "/app"}
        if path in spa_routes:
            self.path = "/index.html"
            super().do_GET()
            return

        # Serve static files (css, js, assets) if they exist on disk
        file_candidate = (BASE_DIR / path.lstrip("/")).resolve()
        if str(file_candidate).startswith(str(BASE_DIR)) and file_candidate.is_file():
            super().do_GET()
            return

        # Fallback to SPA index.html for extension-less unknown frontend routes (no 404 on refresh)
        if not path.startswith("/api/") and "." not in Path(path).name:
            self.path = "/index.html"
            super().do_GET()
            return

        super().do_GET()

    def do_POST(self) -> None:
        path = urlparse(self.path).path

        if path == "/api/register":
            self._handle_register()
            return
        if path == "/api/login":
            self._handle_login()
            return
        if path == "/api/logout":
            self._handle_logout()
            return

        if path == "/api/ai/configure":
            user = self._require_user()
            if not user:
                return
            self._handle_configure_ai()
            return

        if path == "/api/ai/suggest-title":
            user = self._require_user()
            if not user:
                return
            self._handle_suggest_title()
            return

        if path == "/api/stories":
            user = self._require_user()
            if not user:
                return
            self._handle_create_story(user)
            return

        action_match = re.fullmatch(r"/api/stories/(\d+)/(choose|end|restart|save)", path)
        if action_match:
            user = self._require_user()
            if not user:
                return
            story_id = int(action_match.group(1))
            action = action_match.group(2)
            if action == "choose":
                self._handle_choose(user, story_id)
            elif action == "end":
                self._handle_end_story(user, story_id)
            elif action == "restart":
                self._handle_restart_story(user, story_id)
            elif action == "save":
                self._handle_save_story(user, story_id)
            return

        self._send_json(404, {"error": "Endpoint not found."})

    def do_DELETE(self) -> None:
        path = urlparse(self.path).path
        story_match = re.fullmatch(r"/api/stories/(\d+)", path)
        if story_match:
            user = self._require_user()
            if not user:
                return
            self._handle_delete_story(user, int(story_match.group(1)))
            return
        self._send_json(404, {"error": "Endpoint not found."})

    # ---------- Auth Handlers ----------

    def _handle_register(self) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        cleaned, field_errors = validate_registration(payload)
        if field_errors:
            self._send_json(
                400,
                {
                    "error": "Please review the highlighted fields and try again.",
                    "fieldErrors": field_errors,
                },
            )
            return

        password_hash, password_salt = hash_password(cleaned["password"])
        created_at = now_iso()

        try:
            with closing(get_db()) as conn:
                conn.execute(
                    """
                    INSERT INTO users (first_name, middle_name, last_name, email, password_hash, password_salt, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        cleaned["first_name"],
                        cleaned["middle_name"],
                        cleaned["last_name"],
                        cleaned["email"],
                        password_hash,
                        password_salt,
                        created_at,
                    ),
                )
                conn.commit()
        except sqlite3.IntegrityError:
            self._send_json(
                409,
                {
                    "error": "An account with this email already exists. Please log in.",
                    "fieldErrors": {"email": "This email is already registered."},
                },
            )
            return

        self._send_json(
            201,
            {
                "message": "Account created successfully! Please log in.",
                "email": cleaned["email"],
            },
        )

    def _handle_login(self) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        email = str(payload.get("email", "")).strip().lower()
        password = str(payload.get("password", ""))
        field_errors: dict[str, str] = {}

        if not email:
            field_errors["email"] = "Email address is required."
        elif not EMAIL_REGEX.match(email):
            field_errors["email"] = "Please enter a valid email address."
        if not password:
            field_errors["password"] = "Password is required."

        if field_errors:
            self._send_json(
                400,
                {
                    "error": "Please enter your email address and password.",
                    "fieldErrors": field_errors,
                },
            )
            return

        with closing(get_db()) as conn:
            user = conn.execute(
                """
                SELECT id, first_name, middle_name, last_name, email, password_hash, password_salt, created_at
                FROM users
                WHERE email = ?
                """,
                (email,),
            ).fetchone()

            if not user or not verify_password(password, user["password_hash"], user["password_salt"]):
                self._send_json(
                    401,
                    {"error": "Invalid email or password. Please check your credentials and try again."},
                )
                return

            raw_token = secrets.token_urlsafe(32)
            token_digest = hash_token(raw_token)
            now = datetime.now(timezone.utc)
            expires = now + timedelta(days=SESSION_TTL_DAYS)

            conn.execute("DELETE FROM sessions WHERE expires_at <= ?", (now.isoformat(),))
            conn.execute(
                """
                INSERT INTO sessions (user_id, token_hash, created_at, expires_at)
                VALUES (?, ?, ?, ?)
                """,
                (user["id"], token_digest, now.isoformat(), expires.isoformat()),
            )
            conn.commit()

        self._send_json(
            200,
            {
                "message": f"Welcome back, {user['first_name']}! You have logged in successfully.",
                "user": public_user_dict(user),
            },
            extra_headers=[("Set-Cookie", self._build_session_cookie(raw_token))],
        )

    def _handle_logout(self) -> None:
        token = self._get_session_token()
        if token:
            with closing(get_db()) as conn:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (hash_token(token),))
                conn.commit()

        self._send_json(
            200,
            {"message": "You have been logged out."},
            extra_headers=[("Set-Cookie", self._build_session_cookie("", clear=True))],
        )

    # ---------- AI & Story Handlers ----------

    def _handle_configure_ai(self) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        provider = str(payload.get("provider", "gemini")).strip()
        api_key = str(payload.get("apiKey", "")).strip()
        model = str(payload.get("model", "")).strip()

        try:
            status = ai_engine.save_ai_config(provider, api_key, model)
        except ai_engine.AIError as exc:
            self._send_json(exc.status, {"error": exc.message})
            return

        self._send_json(200, {"message": "AI provider connected and ready!", "status": status})

    def _handle_get_chapters(self, user: sqlite3.Row, story_id: int) -> None:
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return
            rows = conn.execute(
                "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
                (story_id,),
            ).fetchall()
        self._send_json(200, {"chapters": [serialize_chapter(r) for r in rows]})

    def _handle_suggest_title(self) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        genre = str(payload.get("genre", "Fantasy")).strip()
        tone = str(payload.get("tone", "Mysterious")).strip()
        character_name = str(payload.get("characterName", "")).strip()

        if genre not in ALLOWED_GENRES:
            self._send_json(400, {"error": "Please select a valid genre."})
            return
        if tone not in ALLOWED_TONES:
            tone = "Mysterious"

        try:
            title = ai_engine.suggest_story_title(genre, tone, character_name)
        except ai_engine.AIError as exc:
            self._send_json(exc.status, {"error": exc.message})
            return

        self._send_json(200, {"title": title})

    def _handle_list_stories(self, user: sqlite3.Row) -> None:
        with closing(get_db()) as conn:
            rows = conn.execute(
                """
                SELECT
                    s.*,
                    COALESCE(st.current_chapter, 0) AS last_chapter,
                    COALESCE(st.progress_percent, 0) AS progress_percent,
                    st.ending_type AS ending_type
                FROM stories s
                LEFT JOIN story_state st ON st.story_id = s.id
                WHERE s.user_id = ?
                ORDER BY s.updated_at DESC
                """,
                (user["id"],),
            ).fetchall()

        stories = [
            {
                "id": r["id"],
                "title": r["title"],
                "genre": r["genre"],
                "difficulty": r["difficulty"],
                "tone": r["tone"],
                "length": r["length"],
                "characterName": r["character_name"],
                "choicesCount": r["choices_count"],
                "status": r["status"],
                "lastChapter": r["last_chapter"],
                "progressPercent": r["progress_percent"],
                "endingType": r["ending_type"],
                "createdAt": r["created_at"],
                "updatedAt": r["updated_at"],
            }
            for r in rows
        ]
        self._send_json(200, {"stories": stories})

    def _handle_get_story(self, user: sqlite3.Row, story_id: int) -> None:
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return
            self._send_json(200, {"story": serialize_story_detail(conn, story_row)})

    def _handle_create_story(self, user: sqlite3.Row) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        title = str(payload.get("title", "")).strip()
        genre = str(payload.get("genre", "")).strip()
        length = str(payload.get("length", "Medium")).strip()
        difficulty = str(payload.get("difficulty", "Normal")).strip()
        tone = str(payload.get("tone", "Mysterious")).strip()
        character_name = str(payload.get("characterName", "")).strip()
        try:
            choices_count = int(payload.get("choicesCount", 3))
        except (TypeError, ValueError):
            choices_count = 3

        errors: dict[str, str] = {}
        if genre not in ALLOWED_GENRES:
            errors["genre"] = "Please select one of the available genres."
        if not title:
            errors["title"] = "Please enter a story title or ask AI to suggest one."
        elif len(title) > 100:
            errors["title"] = "Story title must be 100 characters or fewer."
        if not character_name:
            errors["characterName"] = "Please enter your character's name."
        elif len(character_name) > 50:
            errors["characterName"] = "Character name must be 50 characters or fewer."
        if length not in ALLOWED_LENGTHS:
            errors["length"] = "Please choose Short, Medium, or Long."
        if difficulty not in ALLOWED_DIFFICULTIES:
            errors["difficulty"] = "Please choose Easy, Normal, or Challenging."
        if tone not in ALLOWED_TONES:
            errors["tone"] = "Please select a valid story tone."
        if choices_count not in ALLOWED_CHOICES_COUNTS:
            errors["choicesCount"] = "Please choose 2, 3, or 4 choices."

        if errors:
            self._send_json(
                400,
                {"error": "Please review your story settings.", "fieldErrors": errors},
            )
            return

        story_spec = {
            "title": title,
            "genre": genre,
            "length": length,
            "difficulty": difficulty,
            "tone": tone,
            "character_name": character_name,
            "choices_count": choices_count,
        }

        try:
            chapter_data = ai_engine.generate_opening_chapter(story_spec)
        except ai_engine.AIError as exc:
            self._send_json(exc.status, {"error": exc.message})
            return

        ts = now_iso()
        with closing(get_db()) as conn:
            cursor = conn.execute(
                """
                INSERT INTO stories (user_id, title, genre, difficulty, tone, length, character_name, choices_count, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user["id"],
                    title,
                    genre,
                    difficulty,
                    tone,
                    length,
                    character_name,
                    choices_count,
                    "completed" if chapter_data["isCompleted"] else "in_progress",
                    ts,
                    ts,
                ),
            )
            story_id = cursor.lastrowid
            conn.execute(
                """
                INSERT INTO chapters (story_id, chapter_number, chapter_title, content, selected_choice, available_choices_json, created_at)
                VALUES (?, 1, ?, ?, NULL, ?, ?)
                """,
                (
                    story_id,
                    chapter_data["chapterTitle"],
                    chapter_data["content"],
                    json.dumps(chapter_data["choices"]),
                    ts,
                ),
            )
            conn.execute(
                """
                INSERT INTO story_state (story_id, current_chapter, story_context, progress_percent, ending_type, is_completed, updated_at)
                VALUES (?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    story_id,
                    chapter_data["storyContext"],
                    chapter_data["progressPercent"],
                    chapter_data["endingType"],
                    1 if chapter_data["isCompleted"] else 0,
                    ts,
                ),
            )
            conn.commit()
            story_row = self._get_owned_story(conn, story_id, user["id"])
            detail = serialize_story_detail(conn, story_row)

        self._send_json(201, {"story": detail})

    def _handle_choose(self, user: sqlite3.Row, story_id: int) -> None:
        payload = self._read_json()
        if payload is None:
            self._send_json(400, {"error": "Invalid JSON request body."})
            return

        choice_id = str(payload.get("choiceId", "")).strip().upper()
        if not choice_id:
            self._send_json(400, {"error": "Please select one of the choices."})
            return

        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return

            state_row = conn.execute(
                "SELECT * FROM story_state WHERE story_id = ?",
                (story_id,),
            ).fetchone()
            if state_row and state_row["is_completed"]:
                self._send_json(400, {"error": "This story has already reached its ending."})
                return

            chapters_rows = conn.execute(
                "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
                (story_id,),
            ).fetchall()
            if not chapters_rows:
                self._send_json(400, {"error": "Story has no opening chapter."})
                return

            last_ch = chapters_rows[-1]
            try:
                available_choices = json.loads(last_ch["available_choices_json"] or "[]")
            except json.JSONDecodeError:
                available_choices = []

            chosen_obj = next(
                (c for c in available_choices if str(c.get("id", "")).upper() == choice_id),
                None,
            )
            if not chosen_obj:
                self._send_json(400, {"error": "Selected choice is not valid for this chapter."})
                return

            selected_label = f"Option {chosen_obj['id']}: {chosen_obj['label']}"
            story_dict = dict(story_row)
            history_dicts = [dict(r) for r in chapters_rows]
            history_dicts[-1]["selected_choice"] = selected_label
            next_num = last_ch["chapter_number"] + 1
            story_context = state_row["story_context"] if state_row else ""

        try:
            next_chapter = ai_engine.generate_next_chapter(
                story_dict,
                history_dicts,
                story_context,
                selected_label,
                next_num,
            )
        except ai_engine.AIError as exc:
            self._send_json(exc.status, {"error": exc.message})
            return

        ts = now_iso()
        with closing(get_db()) as conn:
            conn.execute(
                "UPDATE chapters SET selected_choice = ? WHERE id = ?",
                (selected_label, last_ch["id"]),
            )
            conn.execute(
                """
                INSERT INTO chapters (story_id, chapter_number, chapter_title, content, selected_choice, available_choices_json, created_at)
                VALUES (?, ?, ?, ?, NULL, ?, ?)
                """,
                (
                    story_id,
                    next_num,
                    next_chapter["chapterTitle"],
                    next_chapter["content"],
                    json.dumps(next_chapter["choices"]),
                    ts,
                ),
            )
            new_status = "completed" if next_chapter["isCompleted"] else "in_progress"
            conn.execute(
                "UPDATE stories SET status = ?, updated_at = ? WHERE id = ?",
                (new_status, ts, story_id),
            )
            conn.execute(
                """
                UPDATE story_state
                SET current_chapter = ?, story_context = ?, progress_percent = ?, ending_type = ?, is_completed = ?, updated_at = ?
                WHERE story_id = ?
                """,
                (
                    next_num,
                    next_chapter["storyContext"] or story_context,
                    next_chapter["progressPercent"],
                    next_chapter["endingType"],
                    1 if next_chapter["isCompleted"] else 0,
                    ts,
                    story_id,
                ),
            )
            conn.commit()
            story_row = self._get_owned_story(conn, story_id, user["id"])
            detail = serialize_story_detail(conn, story_row)

        self._send_json(200, {"story": detail})

    def _handle_end_story(self, user: sqlite3.Row, story_id: int) -> None:
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return

            state_row = conn.execute(
                "SELECT * FROM story_state WHERE story_id = ?",
                (story_id,),
            ).fetchone()
            if state_row and state_row["is_completed"]:
                self._send_json(200, {"story": serialize_story_detail(conn, story_row)})
                return

            chapters_rows = conn.execute(
                "SELECT * FROM chapters WHERE story_id = ? ORDER BY chapter_number ASC",
                (story_id,),
            ).fetchall()
            story_dict = dict(story_row)
            history_dicts = [dict(r) for r in chapters_rows]
            ending_num = (chapters_rows[-1]["chapter_number"] + 1) if chapters_rows else 1
            story_context = state_row["story_context"] if state_row else ""

        try:
            ending = ai_engine.generate_ending_chapter(
                story_dict,
                history_dicts,
                story_context,
                ending_num,
            )
        except ai_engine.AIError as exc:
            self._send_json(exc.status, {"error": exc.message})
            return

        ts = now_iso()
        with closing(get_db()) as conn:
            if chapters_rows:
                conn.execute(
                    "UPDATE chapters SET selected_choice = COALESCE(selected_choice, 'Ended the adventure') WHERE id = ?",
                    (chapters_rows[-1]["id"],),
                )
            conn.execute(
                """
                INSERT INTO chapters (story_id, chapter_number, chapter_title, content, selected_choice, available_choices_json, created_at)
                VALUES (?, ?, ?, ?, NULL, '[]', ?)
                """,
                (
                    story_id,
                    ending_num,
                    ending["chapterTitle"],
                    ending["content"],
                    ts,
                ),
            )
            conn.execute(
                "UPDATE stories SET status = 'completed', updated_at = ? WHERE id = ?",
                (ts, story_id),
            )
            conn.execute(
                """
                UPDATE story_state
                SET current_chapter = ?, story_context = ?, progress_percent = 100, ending_type = ?, is_completed = 1, updated_at = ?
                WHERE story_id = ?
                """,
                (
                    ending_num,
                    ending["storyContext"] or story_context,
                    ending["endingType"],
                    ts,
                    story_id,
                ),
            )
            conn.commit()
            story_row = self._get_owned_story(conn, story_id, user["id"])
            detail = serialize_story_detail(conn, story_row)

        self._send_json(200, {"story": detail})

    def _handle_restart_story(self, user: sqlite3.Row, story_id: int) -> None:
        ts = now_iso()
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return

            conn.execute("DELETE FROM chapters WHERE story_id = ? AND chapter_number > 1", (story_id,))
            conn.execute("UPDATE chapters SET selected_choice = NULL WHERE story_id = ? AND chapter_number = 1", (story_id,))
            conn.execute("UPDATE stories SET status = 'in_progress', updated_at = ? WHERE id = ?", (ts, story_id))
            conn.execute(
                """
                UPDATE story_state
                SET current_chapter = 1, progress_percent = 15, ending_type = NULL, is_completed = 0, updated_at = ?
                WHERE story_id = ?
                """,
                (ts, story_id),
            )
            conn.commit()
            story_row = self._get_owned_story(conn, story_id, user["id"])
            detail = serialize_story_detail(conn, story_row)

        self._send_json(200, {"story": detail, "message": "Story restarted from Chapter 01."})

    def _handle_save_story(self, user: sqlite3.Row, story_id: int) -> None:
        ts = now_iso()
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return
            conn.execute("UPDATE stories SET updated_at = ? WHERE id = ?", (ts, story_id))
            conn.commit()
        self._send_json(200, {"message": "Story progress saved.", "savedAt": ts})

    def _handle_delete_story(self, user: sqlite3.Row, story_id: int) -> None:
        with closing(get_db()) as conn:
            story_row = self._get_owned_story(conn, story_id, user["id"])
            if not story_row:
                self._send_json(404, {"error": "Story not found."})
                return
            conn.execute("DELETE FROM stories WHERE id = ? AND user_id = ?", (story_id, user["id"]))
            conn.commit()
        self._send_json(200, {"message": "Story deleted."})


def run() -> None:
    init_db()
    ai_status = ai_engine.get_ai_status()
    host = os.environ.get("HOST", "127.0.0.1")
    port = int(os.environ.get("PORT", "4173"))
    mimetypes.add_type("application/javascript", ".js")
    mimetypes.add_type("text/css", ".css")
    server = ThreadingHTTPServer((host, port), StoryGenHandler)
    print(f"StoryGen AI server running at http://{host}:{port}")
    if ai_status["configured"]:
        print(f"AI engine configured: {ai_status['provider']} ({ai_status['model']})")
    else:
        print("AI engine notice: set GEMINI_API_KEY or OPENAI_API_KEY to enable live story generation.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...")
    finally:
        server.server_close()


if __name__ == "__main__":
    run()
