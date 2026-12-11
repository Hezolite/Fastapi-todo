import os
import secrets
import sqlite3
import string
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Iterator

from fastapi import Depends, FastAPI, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field, HttpUrl

DB_PATH = os.environ.get("DB_PATH", "data/shorturl.db")
SHORT_ID_LENGTH = int(os.environ.get("SHORT_ID_LENGTH", "6"))
BASE_URL = os.environ.get("BASE_URL", "").rstrip("/")

ALPHABET = string.ascii_letters + string.digits
MAX_ID_ATTEMPTS = 10

SCHEMA = """
CREATE TABLE IF NOT EXISTS urls (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    short_id   TEXT    NOT NULL UNIQUE,
    full_url   TEXT    NOT NULL,
    created_at TEXT    NOT NULL,
    clicks     INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_urls_short_id ON urls (short_id);
"""


def connect() -> sqlite3.Connection:
    """Создаёт новое соединение с SQLite."""
    directory = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(directory, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    """cоздаёт таблицу urls, если она ещё не существует."""
    connection = connect()
    try:
        with connection:
            connection.executescript(SCHEMA)
    finally:
        connection.close()


def get_db() -> Iterator[sqlite3.Connection]:
    """FastAPI-зависимость: соединение с БД на время одного запроса."""
    connection = connect()
    try:
        yield connection
    finally:
        connection.close()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def generate_short_id(db: sqlite3.Connection) -> str:
    """Генерирует уникальный короткий идентификатор из букв и цифр."""
    for _ in range(MAX_ID_ATTEMPTS):
        candidate = "".join(secrets.choice(ALPHABET) for _ in range(SHORT_ID_LENGTH))
        exists = db.execute(
            "SELECT 1 FROM urls WHERE short_id = ?", (candidate,)
        ).fetchone()
        if exists is None:
            return candidate
    raise HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="Не удалось сгенерировать уникальный короткий идентификатор",
    )


def get_base_url(request: Request) -> str:
    """Возвращает базовый адрес сервиса для сборки коротких ссылок."""
    if BASE_URL:
        return BASE_URL
    return str(request.base_url).rstrip("/")


def fetch_url_row(db: sqlite3.Connection, short_id: str) -> sqlite3.Row:
    row = db.execute("SELECT * FROM urls WHERE short_id = ?", (short_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Короткая ссылка '{short_id}' не найдена",
        )
    return row


# --------------------------------------------------------------------------
# Схемы 
# -------------------------------------------------------------------------=
class ShortenRequest(BaseModel):
    """Запрос на сокращение ссылки."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {"url": "https://example.com/very/long/path?query=123"}
        }
    )

    url: HttpUrl = Field(..., description="Полный URL, который нужно сократить")


class ShortenResponse(BaseModel):
    """Результат сокращения ссылки."""

    short_id: str
    short_url: str
    full_url: str
    created_at: datetime
    stats_url: str


class LinkInfo(BaseModel):
    """Информация о сокращённой ссылке."""

    short_id: str
    short_url: str
    full_url: str
    created_at: datetime
    clicks: int


# --------------------------------------------------------------------------
# Приложение
# --------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="Short URL Service",
    description=(
        "Микросервис сокращения ссылок: создание коротких ссылок, "
        "редирект по короткому идентификатору и статистика."
    ),
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/", summary="Информация о сервисе", tags=["service"])
def root() -> dict:
    return {"service": "shorturl", "docs": "/docs", "shorten": "/shorten"}


@app.get("/health", summary="Проверка работоспособности", tags=["service"])
def health() -> dict:
    return {"status": "ok"}


@app.post(
    "/shorten",
    response_model=ShortenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Сократить ссылку",
    tags=["links"],
)

def shorten(
    payload: ShortenRequest,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
) -> ShortenResponse:
    full_url = str(payload.url)
    base_url = get_base_url(request)
    short_id = generate_short_id(db)
    now = utcnow()

    with db:
        db.execute(
            "INSERT INTO urls (short_id, full_url, created_at, clicks) VALUES (?, ?, ?, 0)",
            (short_id, full_url, now),
        )

    return ShortenResponse(
        short_id=short_id,
        short_url=f"{base_url}/{short_id}",
        full_url=full_url,
        created_at=now,
        stats_url=f"{base_url}/stats/{short_id}",
    )


@app.get(
    "/stats/{short_id}",
    response_model=LinkInfo,
    summary="Информация о короткой ссылке",
    tags=["links"],
)
def stats(
    short_id: str,
    request: Request,
    db: sqlite3.Connection = Depends(get_db),
) -> LinkInfo:
    row = fetch_url_row(db, short_id)
    base_url = get_base_url(request)
    return LinkInfo(
        short_id=row["short_id"],
        short_url=f"{base_url}/{row['short_id']}",
        full_url=row["full_url"],
        created_at=row["created_at"],
        clicks=row["clicks"],
    )


@app.get(
    "/{short_id}",
    summary = "Редирект по короткой ссылке",
    tags=["links"],
    responses={
        307: {"description": "Перенаправление на полный URL"},
        404: {"description": "Короткая ссылка не найдена"},
    },
)
def redirect_to_full_url(
    short_id: str,
    db: sqlite3.Connection = Depends(get_db),
) -> RedirectResponse:
    row = fetch_url_row(db, short_id)
    with db:
        db.execute("UPDATE urls SET clicks = clicks + 1 WHERE short_id = ?", (short_id,))
    return RedirectResponse(
        url=row["full_url"], status_code=status.HTTP_307_TEMPORARY_REDIRECT
    )
