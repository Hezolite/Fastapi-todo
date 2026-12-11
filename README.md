# FastAPI микросервисы: ToDo + Short URL

Два независимых микросервиса на **FastAPI** с хранением данных в **SQLite**,
упакованные в Docker-образы с именованными томами.

Данный репозиторий и мини-проект создан в рамках выполнения домашней работы в курсе Инженерия Машинного Обучения УрФУ, предмета "Разработка информационных систем".

| Сервис | Каталог | Порт (локально / в контейнере) | Документация |
|---|---|---|---|
| ToDo-сервис (CRUD задач) | `todo_app/` | 8000 / 80 | http://localhost:8000/docs |
| Сервис сокращения URL | `shorturl_app/` | 8001 / 80 | http://localhost:8001/docs |

## Структура репозитория

```
.
├── todo_app/
│   ├── main.py             # FastAPI-приложение ToDo
│   ├── requirements.txt    # зависимости
│   ├── Dockerfile          # образ сервиса (VOLUME /app/data, порт 80)
│   └── .dockerignore
├── shorturl_app/
│   ├── main.py             # FastAPI-приложение сокращения ссылок
│   ├── requirements.txt
│   ├── Dockerfile
│   └── .dockerignore
├── docker-compose.yml      # необязательно: запуск обоих сервисов одной командой
├── .gitignore
└── README.md
```

## Как хранятся данные

* ToDo: файл SQLite `/app/data/todo.db` в контейнере (локально — `todo_app/data/todo.db`).
* Short URL: файл SQLite `/app/data/shorturl.db` (локально — `shorturl_app/data/shorturl.db`).
* Путь настраивается переменной окружения `DB_PATH`; в Dockerfile задан `DB_PATH=/app/data/...`.
* Каталог `/app/data` объявлен как `VOLUME`, поэтому при запуске он монтируется
  как именованный том и данные сохраняются после перезапуска/пересоздания контейнера.
* Таблицы (`items`, `urls`) создаются автоматически при старте приложения
  (lifespan-хук -> `CREATE TABLE IF NOT EXISTS`).

## Запуск локально (без Docker)

Нужен Python 3.10+.

```bash
# ToDo-сервис
cd todo_app
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

```bash
# Сервис сокращения URL (второй терминал)
cd shorturl_app
python -m venv .venv
# Windows: .venv\Scripts\activate | Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
uvicorn main:app --reload --port 8001
```

Документация Swagger: http://localhost:8000/docs и http://localhost:8001/docs.

> **Важно:** `uvicorn main:app` нужно запускать **из каталога сервиса** (`todo_app` / `shorturl_app`),
> иначе приложение не найдётся (`Error loading ASGI app. Could not import module "main"`).
> Альтернатива — запуск из корня репозитория:
> `uvicorn main:app --app-dir todo_app --port 8000`.

## API

> **Windows PowerShell.** В `powershell.exe` (Windows PowerShell 5.1) `curl` — это алиас командлета
> `Invoke-WebRequest`, поэтому примеры с `-H` и `-d` падают с ошибкой
> `Не удается привязать параметр "Headers" ... System.String -> System.Collections.IDictionary` (по крайней мере так было у меня).
> Рабочие варианты: использовать `curl.exe` (настоящий curl) либо примеры из раздела
> [PowerShell (Windows)](#powershell-windows).

### ToDo-сервис (порт 8000)

| Метод | Путь | Описание |
|---|---|---|
| POST | `/items` | создать задачу (`title`, `description?`, `completed=false`) |
| GET | `/items` | список всех задач (фильтр `?completed=true/false`) |
| GET | `/items/{item_id}` | задача по ID |
| PUT | `/items/{item_id}` | обновление задачи (передаются только изменяемые поля) |
| DELETE | `/items/{item_id}` | удаление задачи (204) |
| GET | `/health` | проверка работоспособности |

```bash
curl -X POST http://localhost:8000/items \
  -H "Content-Type: application/json" \
  -d '{"title": "Купить хлеб", "description": "И молоко"}'

curl http://localhost:8000/items
curl http://localhost:8000/items/1
curl -X PUT http://localhost:8000/items/1 \
  -H "Content-Type: application/json" -d '{"completed": true}'
curl -X DELETE http://localhost:8000/items/1
```

### Сервис сокращения URL (порт 8001)

| Метод | Путь | Описание |
|---|---|---|
| POST | `/shorten` | тело `{"url": "https://..."}` → короткая ссылка |
| GET | `/{short_id}` | редирект (307) на полный URL, счётчик переходов +1 |
| GET | `/stats/{short_id}` | JSON с информацией о ссылке |
| GET | `/health` | проверка работоспособности |

```bash
curl -X POST http://localhost:8001/shorten \
  -H "Content-Type: application/json" \
  -d '{"url": "https://example.com/very/long/path?query=123"}'
# {"short_id":"aB3xY9","short_url":"http://localhost:8001/aB3xY9",
#  "full_url":"https://example.com/very/long/path?query=123",
#  "created_at":"2026-01-01T10:00:00+00:00",
#  "stats_url":"http://localhost:8001/stats/aB3xY9"}

curl -i http://localhost:8001/aB3xY9        # 307 -> Location: https://example.com/...
curl http://localhost:8001/stats/aB3xY9     # JSON со статистикой (в т.ч. clicks)
```

Переменные окружения сервиса: `DB_PATH`, `SHORT_ID_LENGTH` (по умолчанию 6),
`BASE_URL` (внешний адрес для сборки коротких ссылок; по умолчанию берётся из запроса).

### PowerShell (Windows)

Команды ниже проверены в Windows PowerShell 5.1. Хелпер `Invoke-Api` решает две проблемы PS 5.1:
тело запроса кодируется в UTF-8 (иначе кириллица сохраняется как `??????`) и ответ декодируется
из UTF-8 (иначе в консоли видно `ÐÑÐ¿Ð¸ÑÑ...`). Определите его один раз в текущей сессии:

```powershell
function Invoke-Api {
    param(
        [Parameter(Mandatory = $true)][string]$Method,
        [Parameter(Mandatory = $true)][string]$Uri,
        $Body
    )
    $params = @{ Method = $Method; Uri = $Uri; UseBasicParsing = $true }
    if ($null -ne $Body) {
        $json = if ($Body -is [string]) { $Body } else { $Body | ConvertTo-Json -Compress }
        $params.ContentType = 'application/json; charset=utf-8'
        $params.Body = [System.Text.Encoding]::UTF8.GetBytes($json)
    }
    $response = Invoke-WebRequest @params
    $raw = $response.RawContentStream.ToArray()
    if ($raw.Length -eq 0) { return $null }
    return [System.Text.Encoding]::UTF8.GetString($raw)
}
```

ToDo-сервис:

```powershell
# создать задачу
Invoke-Api -Method Post -Uri 'http://localhost:8000/items' -Body @{ title = 'Купить хлеб'; description = 'И молоко' }

# список задач и задача по id
Invoke-Api -Method Get -Uri 'http://localhost:8000/items'
Invoke-Api -Method Get -Uri 'http://localhost:8000/items/1'

# обновить (частично) и удалить
Invoke-Api -Method Put -Uri 'http://localhost:8000/items/1' -Body @{ completed = $true }
Invoke-Api -Method Delete -Uri 'http://localhost:8000/items/1'    # 204, тело пустое
```

Сервис сокращения URL:

```powershell
$link = Invoke-Api -Method Post -Uri 'http://localhost:8001/shorten' -Body @{ url = 'https://example.com/very/long/path?query=123' } | ConvertFrom-Json
$link.short_url
Invoke-Api -Method Get -Uri "http://localhost:8001/stats/$($link.short_id)"

# редирект: настоящий curl не идёт по 307 без -L
curl.exe -s -o NUL -w "http=%{http_code} location=%{redirect_url}`n" "http://localhost:8001/$($link.short_id)"
```

Если нужен именно `curl.exe` с JSON в командной строке, внутренние кавычки экранируются
обратным слэшем, а аргумент берётся в одинарные кавычки:

```powershell
curl.exe -X POST http://localhost:8000/items -H "Content-Type: application/json" -d '{ \"title\": \"Купить хлеб\", \"description\": \"И молоко\" }'
```

Если в выводе `curl.exe` вместо кириллицы видны «кракозябры» — выполните `chcp 65001`
(это влияет только на отображение; в БД данные записываются корректно).

`Invoke-RestMethod`/`Invoke-WebRequest` в PS 5.1 показывают кириллицу из ответа как `ÐÑÐ¿Ð¸ÑÑ...`
(данные при этом корректны) — поэтому в примерах выше ответ декодируется вручную.

## Docker

### 1. Сборка образов

Замените `<dockerhub-user>` на свой логин Docker Hub.

```bash
docker build -t <dockerhub-user>/fastapi-todo:1.0.0 ./todo_app
docker build -t <dockerhub-user>/fastapi-shorturl:1.0.0 ./shorturl_app
```

### 2. Создание именованных томов

```bash
docker volume create todo_data
docker volume create shorturl_data
```

### 3. Запуск контейнеров

```bash
docker run -d --name todo-service -p 8000:80 -v todo_data:/app/data <dockerhub-user>/fastapi-todo:1.0.0
docker run -d --name shorturl-service -p 8001:80 -v shorturl_data:/app/data -e BASE_URL=http://localhost:8001 <dockerhub-user>/fastapi-shorturl:1.0.0
```

### 4. Docker compose

```bash
docker compose up -d --build      # запуск
docker compose down               # остановка (тома сохраняются)
docker compose down -v            # остановка с удалением томов
```

### 5. Проверка персистентности

```bash
# ToDo: создать задачу, пересоздать контейнер, проверить, что задача на месте
curl -X POST http://localhost:8000/items -H "Content-Type: application/json" -d '{"title": "Задача из контейнера"}'
docker stop todo-service; docker rm todo-service
docker run -d --name todo-service -p 8000:80 -v todo_data:/app/data <dockerhub-user>/fastapi-todo:1.0.0
curl http://localhost:8000/items

# Short URL: создать ссылку, пересоздать контейнер, проверить /stats
curl -X POST http://localhost:8001/shorten -H "Content-Type: application/json" -d '{"url": "https://example.com"}'
docker stop shorturl-service; docker rm shorturl-service
docker run -d --name shorturl-service -p 8001:80 -v shorturl_data:/app/data -e BASE_URL=http://localhost:8001 <dockerhub-user>/fastapi-shorturl:1.0.0
curl http://localhost:8001/stats/<short_id>
```

В PowerShell те же команды работают, если заменить `curl` на `curl.exe` и `&&` на `;`
(см. раздел [PowerShell (Windows)](#powershell-windows)).

Запуск из Docker Hub:

```bash
docker run -d -p 8000:80 -v todo_data:/app/data <dockerhub-user>/fastapi-todo:latest
docker run -d -p 8001:80 -v shorturl_data:/app/data <dockerhub-user>/fastapi-shorturl:latest
```

## Примечания

* Неизвестные `item_id` / `short_id` возвращают `404`, некорректный URL в `/shorten` — `422`.
* `GET /{short_id}` возвращает `307 Temporary Redirect`, чтобы метод запроса
  сохранялся при перенаправлении.
