# EPB AI Backend Development Phases

Источник контракта: `backend-api-requirements-for-frontend.md` из frontend-проекта.
Фактические поля сверены с TypeScript API-клиентами frontend.

## Фаза 1. Контракт и архитектура

Готово:

- сверены `Auth API`, `Supervisor API`, `Profile Map API`, `Realtime API`;
- учтено расхождение документа и frontend-типа: `SupervisorObject.riskIndex` отдается числом, `status` отдается как `green | yellow | red`;
- выбран FastAPI + SQLite + JWT + OpenAPI.

## Фаза 2. Основа backend

Готово:

- настройки через `.env`;
- SQLite-модели основных таблиц;
- seed-данные для входа и работы интерфейса;
- JWT access/refresh token flow;
- CORS под Vite, LAN и Netlify.

## Фаза 3. Supervisor API

Готово:

- `/api/v1/supervisor/dashboard`;
- `/api/v1/supervisor/objects`;
- `/api/v1/supervisor/objects/map`;
- `/api/v1/supervisor/objects/{objectId}`;
- `/api/v1/supervisor/risks`;
- geo-fencing для `regional_inspector`.

## Фаза 4. Операционные процессы

Готово:

- редактирование объекта;
- добавление, изменение и удаление оборудования;
- список/карточка/смена статуса предписаний;
- создание и список инспекций;
- загрузка акта проверки;
- AI-risk explanation/question endpoints.

## Фаза 5. Realtime, карта и интеграции

Готово:

- SSE и WebSocket `/ws/supervisor/realtime`;
- Profile Map API `/api/v1/objects/*`;
- справочники `/api/v1/reference/*`;
- API-key/Bearer integration import endpoints.

## Фаза 6. Проверка

Готово:

- pytest smoke tests;
- локальная frontend env-связка через `VITE_API_URL=http://127.0.0.1:8000`;
- Swagger доступен на `/docs`.
