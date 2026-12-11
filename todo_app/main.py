import os
import sqlite3
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Iterator, List, Optional

from fastapi import Depends, FastAPI, HTTPException, Response, status
from pydantic import BaseModel, ConfigDict, Field

DB_PATH = os.environ.get("DB_PATH", "data/todo.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT    NOT NULL,
    description TEXT,
    completed   INTEGER NOT NULL DEFAULT 0,
    created_at  TEXT    NOT NULL,
    updated_at  TEXT    NOT NULL
);
"""


def connect() -> sqlite3.Connection:
    """Создаёт новое соединение с SQLite (файл БД создаётся при необходимости)."""
    directory = os.path.dirname(os.path.abspath(DB_PATH))
    os.makedirs(directory, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, check_same_thread=False)
    connection.row_factory = sqlite3.Row
    return connection


def init_db() -> None:
    """Создаёт таблицу items, если она ещё не существует."""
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


# --------------------------------------------------------------------------
#схемы
# --------------------------------------------------------------------------
class ItemCreate(BaseModel):
    """Данные для создания задачи."""

    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "title": "Купить хлеб",
                "description": "И молоко",
                "completed": False,
            }
        }
    )

    title: str = Field(..., min_length=1, max_length=200, description="Заголовок задачи")
    description: Optional[str] = Field(default=None, max_length=1000, description="Описание задачи")
    completed: bool = Field(default=False, description="Признак выполнения")


class ItemUpdate(BaseModel):
    """Данные для обновления задачи (все поля необязательные)."""

    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = Field(default=None, max_length=1000)
    completed: Optional[bool] = None


class Item(BaseModel):
    """Задача в том виде, в котором она хранится в БД."""

    id: int
    title: str
    description: Optional[str] = None
    completed: bool
    created_at: datetime
    updated_at: datetime


def row_to_item(row: sqlite3.Row) -> Item:
    return Item(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        completed=bool(row["completed"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def fetch_item(db: sqlite3.Connection, item_id: int) -> Item:
    row = db.execute("SELECT * FROM items WHERE id = ?", (item_id,)).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Задача с id={item_id} не найдена",
        )
    return row_to_item(row)


# ----------------------------------------------------------------------
# Приложение
# ----------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="ToDo Service",
    description="Микросервис для управления списком задач.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/", summary="Информация о сервисе", tags=["service"])
def root() -> dict:
    return {"service": "todo", "docs": "/docs", "items": "/items"}


@app.get("/health", summary="Проверка работоспособности", tags=["service"])
def health() -> dict:
    return {"status": "ok"}


@app.post(
    "/items",
    response_model=Item,
    status_code=status.HTTP_201_CREATED,
    summary="Создать задачу",
    tags=["items"],
)
def create_item(payload: ItemCreate, db: sqlite3.Connection = Depends(get_db)) -> Item:
    now = utcnow()
    with db:
        cursor = db.execute(
            "INSERT INTO items (title, description, completed, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?)",
            (payload.title, payload.description, int(payload.completed), now, now),
        )
        item_id = cursor.lastrowid
    return fetch_item(db, item_id)


@app.get(
    "/items",
    response_model=List[Item],
    summary="Получить список всех задач",
    tags=["items"],
)
def list_items(
    completed: Optional[bool] = None,
    db: sqlite3.Connection = Depends(get_db),
) -> List[Item]:
    query = "SELECT * FROM items"
    params: tuple = ()
    if completed is not None:
        query += " WHERE completed = ?"
        params = (int(completed),)
    query += " ORDER BY id"
    rows = db.execute(query, params).fetchall()
    return [row_to_item(row) for row in rows]


@app.get(
    "/items/{item_id}",
    response_model=Item,
    summary="Получить задачу по ID",
    tags=["items"],
)
def get_item(item_id: int, db: sqlite3.Connection = Depends(get_db)) -> Item:
    return fetch_item(db, item_id)


@app.put(
    "/items/{item_id}",
    response_model=Item,
    summary="Обновить задачу по ID",
    tags=["items"],
)
def update_item(
    item_id: int,
    payload: ItemUpdate,
    db: sqlite3.Connection = Depends(get_db),
) -> Item:
    current = fetch_item(db, item_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return current

    values = current.model_dump()
    values.update(changes)
    if values["title"] is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Поле title не может быть пустым",
        )

    with db:
        db.execute(
            "UPDATE items SET title = ?, description = ?, completed = ?, updated_at = ?"
            " WHERE id = ?",
            (
                values["title"],
                values["description"],
                int(bool(values["completed"])),
                utcnow(),
                item_id,
            ),
        )
    return fetch_item(db, item_id)


@app.delete(
    "/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Удалить задачу по ID",
    tags=["items"],
)
def delete_item(item_id: int, db: sqlite3.Connection = Depends(get_db)) -> Response:
    fetch_item(db, item_id)
    with db:
        db.execute("DELETE FROM items WHERE id = ?", (item_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)
