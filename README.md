# EPB AI Backend

FastAPI backend для текущего frontend `Кабинет Комитета` и будущих интеграций.

## Быстрый старт

```powershell
.\.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --reload
```

После запуска:

- API: `http://127.0.0.1:8000`
- Swagger/OpenAPI: `http://127.0.0.1:8000/docs`
- Health: `http://127.0.0.1:8000/health`

Локальный вход для frontend:

- email: `admin@company.kz`
- password: значение `EPB_SEED_ADMIN_PASSWORD` из `.env`

## Frontend

Для frontend достаточно:

```env
VITE_STATIC_DEMO_ENABLED=false
VITE_API_URL=http://127.0.0.1:8000
VITE_AUTH_USE_COOKIE_REFRESH=false
VITE_AUTHZ_ENFORCED=false
```

Тогда frontend сам построит:

- auth: `/api/v1/auth`
- supervisor: `/api/v1/supervisor`
- realtime: `/ws/supervisor/realtime`

## Проверка

```powershell
.\.venv\Scripts\python -m pytest -q
```

## Интеграции

Внешние системы могут использовать `X-API-Key` из `EPB_INTEGRATION_API_KEY`:

- `POST /api/v1/integrations/objects/import`
- `POST /api/v1/integrations/declarations/import`
- `POST /api/v1/integrations/equipment/import`
- `POST /api/v1/integrations/inspections/import`
- `POST /api/v1/integrations/prescriptions/import`
