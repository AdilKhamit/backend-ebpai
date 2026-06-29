# Документация для второй платформы исполнителя ЭПБ

Документ описывает, как создать вторую платформу для исполнительных компаний так, чтобы она работала через общий backend `EPB AI Backend` и обменивалась данными с уже существующим frontend `Кабинет Комитета`.

## 1. Контекст проекта

### 1.1. Существующие части системы

Текущий frontend Комитета:

```text
C:\Users\Admin\Downloads\frontend-develop (1)\frontend-develop
```

Текущий backend:

```text
C:\Users\Admin\.vscode\backend epb
```

Локальные URL:

```text
Backend API:     http://127.0.0.1:8000
Backend Swagger: http://127.0.0.1:8000/docs
Комитет frontend: http://127.0.0.1:5173
```

Для frontend Комитета уже создан файл:

```text
C:\Users\Admin\Downloads\frontend-develop (1)\frontend-develop\.env.local
```

Минимальная настройка:

```env
VITE_STATIC_DEMO_ENABLED=false
VITE_API_URL=http://127.0.0.1:8000
VITE_AUTH_USE_COOKIE_REFRESH=false
VITE_AUTHZ_ENFORCED=false
VITE_APP_ENV=local
```

### 1.2. Назначение второй платформы

Вторая платформа предназначена для исполнительных компаний, которые:

- проводят испытания оборудования;
- проводят проверки промышленной безопасности;
- формируют отчеты;
- формируют экспертные заключения;
- загружают документы через личный кабинет исполнителя;
- передают структурированные результаты и документы в общий backend;
- инициируют обновление карты в Кабинете Комитета.

После передачи данных backend должен:

- сохранить объект, оборудование, проверку, отчет и экспертное заключение;
- прочитать или разобрать документ через модуль анализа документов;
- рассчитать или принять `RiskIndex`;
- определить цвет объекта на карте Комитета:
  - `green` - все в порядке;
  - `yellow` - требуется внимание;
  - `red` - есть опасность;
- отправить realtime-событие в Кабинет Комитета;
- сделать объект видимым в реестре, карточке и карте Комитета.

## 2. Общая архитектура обмена

```text
Платформа исполнителя
  |
  | REST API / HTTPS / JSON / multipart
  v
Общий EPB AI Backend
  |
  | REST API + SSE/WebSocket
  v
Кабинет Комитета
```

Общий backend является единственным источником данных для:

- Кабинета Комитета;
- платформы исполнителя;
- будущих платформ;
- интеграционных клиентов.

Вторая платформа не должна напрямую писать данные в frontend Комитета. Все изменения должны идти только через backend API.

## 3. Роли и типы доступа

### 3.1. Существующие роли backend/frontend

Текущий frontend Комитета понимает роли:

```ts
type UserRole =
  | "user"
  | "supervisor"
  | "admin"
  | "regional_inspector"
  | "central_office"
  | "state_inspector";
```

### 3.2. Рекомендуемые роли для второй платформы

Для полноценной платформы исполнителя нужно добавить роли:

```ts
type ExecutorRole =
  | "executor_admin"
  | "executor_engineer"
  | "executor_expert"
  | "executor_uploader";
```

Рекомендуемые permissions:

```text
executor:profile:read
executor:objects:read
executor:objects:submit
executor:equipment:submit
executor:inspections:read
executor:inspections:create
executor:reports:upload
executor:reports:submit
executor:conclusions:upload
executor:conclusions:submit
executor:documents:read
```

### 3.3. MVP-доступ через integration API key

Текущий backend уже поддерживает системный обмен через:

```http
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Для MVP второй платформы можно сделать так:

- пользователи исполнителя авторизуются во второй платформе локально;
- backend второй платформы отправляет данные в общий backend по `X-API-Key`;
- общий backend принимает импорт и обновляет данные для Кабинета Комитета.

Это проще для первого запуска, но для production лучше добавить полноценные executor-роли и audit trail по каждому пользователю.

## 4. Правила RiskIndex и цветов карты

Текущий frontend Комитета ожидает:

```ts
riskIndex: number
status: "green" | "yellow" | "red"
```

Правило:

```text
0-30   -> green
31-70  -> yellow
71-100 -> red
```

Смысл:

| Цвет | Значение | Что видит Комитет |
|---|---|---|
| `green` | Нарушений и опасных факторов нет | Объект в норме |
| `yellow` | Есть замечания, нужен контроль | Объект требует внимания |
| `red` | Есть опасность или критичные нарушения | Объект требует срочной реакции |

Вторая платформа может:

1. Передать готовый `riskIndex`.
2. Передать структурированные факторы риска, а backend рассчитает `riskIndex`.
3. Передать документ, который backend прочитает и на основе текста рассчитает риск.

Для текущего backend уже работает вариант 1: передача готового `riskIndex`.

## 5. Базовые URL и окружения

### 5.1. Local development

```env
EPB_BACKEND_URL=http://127.0.0.1:8000
EPB_INTEGRATION_API_KEY=local-dev-integration-key
```

### 5.2. Production

```env
EPB_BACKEND_URL=https://api.example.kz
EPB_INTEGRATION_API_KEY=<secret-api-key>
```

Требования production:

- только HTTPS;
- секреты не хранить в frontend;
- `X-API-Key` хранить только на server-side второй платформы;
- CORS разрешать только нужным frontend-доменам;
- файлы документов хранить во внешнем storage или защищенной media-зоне;
- все операции импорта писать в audit log.

## 6. Endpoints, которые уже есть в текущем backend

### 6.1. Auth API

```http
POST /api/v1/auth/login/json
POST /api/v1/auth/refresh
GET  /api/v1/auth/me
POST /api/v1/auth/logout
```

Используется Кабинетом Комитета. Для второй платформы можно использовать этот же Auth API после добавления executor-пользователей и executor-ролей.

### 6.2. Supervisor API для Кабинета Комитета

```http
GET   /api/v1/supervisor/dashboard
GET   /api/v1/supervisor/objects
GET   /api/v1/supervisor/objects/map
GET   /api/v1/supervisor/objects/{objectId}
PATCH /api/v1/supervisor/objects/{objectId}
POST  /api/v1/supervisor/objects/{objectId}/equipment
PATCH /api/v1/supervisor/objects/{objectId}/equipment/{equipmentId}
DELETE /api/v1/supervisor/objects/{objectId}/equipment/{equipmentId}
GET   /api/v1/supervisor/risks
GET   /api/v1/supervisor/prescriptions
GET   /api/v1/supervisor/prescriptions/{prescriptionId}
POST  /api/v1/supervisor/prescriptions/{prescriptionId}/status
POST  /api/v1/supervisor/inspections
GET   /api/v1/supervisor/inspections
GET   /api/v1/supervisor/inspections/{inspectionId}
GET   /api/v1/supervisor/inspectors
POST  /api/v1/supervisor/inspections/{inspectionId}/act
GET   /api/v1/supervisor/objects/{objectId}/ai-risk
POST  /api/v1/supervisor/objects/{objectId}/ai-risk/question
```

Эти endpoints нужны frontend Комитета. Вторая платформа должна использовать их только если у нее есть пользовательский Bearer token с нужными правами.

### 6.3. Profile Map API

```http
GET /api/v1/objects/map/
GET /api/v1/objects/risks-map/
GET /api/v1/objects/risks-by-region/
GET /api/v1/reference/regions/
GET /api/v1/reference/object-types/
```

Эти endpoints используются картой Комитета.

### 6.4. Realtime API

```http
GET /ws/supervisor/realtime?access_token=<access_token>
WS  /ws/supervisor/realtime?access_token=<access_token>
```

Поддерживаемые события:

```text
supervisor.snapshot
object.created
risk.updated
prescription.updated
prescription.sla_overdue
heartbeat
```

### 6.5. Integration API

Текущий backend уже поддерживает:

```http
POST /api/v1/integrations/objects/import
POST /api/v1/integrations/declarations/import
POST /api/v1/integrations/equipment/import
POST /api/v1/integrations/inspections/import
POST /api/v1/integrations/prescriptions/import
```

Авторизация:

```http
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

или privileged Bearer token:

```http
Authorization: Bearer <access_token>
```

## 7. Главный бизнес-сценарий второй платформы

### 7.1. Сценарий end-to-end

1. Исполнитель входит в личный кабинет исполнителя.
2. Исполнитель выбирает объект или создает новый объект.
3. Исполнитель добавляет оборудование.
4. Исполнитель создает проверку или испытание.
5. Исполнитель загружает отчет и экспертное заключение.
6. Вторая платформа отправляет в общий backend:
   - объект;
   - оборудование;
   - проверку;
   - документ;
   - заключение;
   - структурированные нарушения;
   - итоговый `riskIndex`.
7. Общий backend сохраняет данные.
8. Общий backend обновляет `status` объекта.
9. Общий backend отправляет realtime-событие.
10. Кабинет Комитета обновляет карту, реестр и карточку объекта.

### 7.2. Минимальный MVP-поток через текущий backend

```text
1. POST /api/v1/integrations/objects/import
2. POST /api/v1/integrations/equipment/import
3. POST /api/v1/integrations/inspections/import
4. POST /api/v1/integrations/declarations/import
5. POST /api/v1/integrations/prescriptions/import
```

После шага 1 Кабинет Комитета уже сможет увидеть объект на карте.

## 8. Контракт объекта

### 8.1. Импорт объекта

```http
POST /api/v1/integrations/objects/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "obj-executor-001",
  "type": "equipment",
  "name": "Котел паровой КП-120",
  "regionId": "7",
  "regionName": "Атырауская область",
  "ownerId": "org-owner-001",
  "ownerName": "ТОО \"ПромОбъект\"",
  "geo": {
    "latitude": 47.116,
    "longitude": 51.883
  },
  "riskIndex": 76,
  "personnelCount": 42,
  "lastInspectionDate": "2026-06-16",
  "hierarchy": {
    "companyId": "org-owner-001",
    "companyName": "ТОО \"ПромОбъект\"",
    "productionSiteId": "site-001",
    "productionSiteName": "Производственная площадка N1",
    "workshopId": "workshop-001",
    "workshopName": "Котельный цех",
    "equipmentId": "eq-kp-120",
    "equipmentName": "Котел паровой КП-120"
  },
  "riskReasons": [
    "Повышенное давление",
    "Истек срок поверки предохранительного клапана"
  ]
}
```

Response:

```json
{
  "items": [
    {
      "id": "obj-executor-001",
      "type": "equipment",
      "name": "Котел паровой КП-120",
      "regionId": 7,
      "regionName": "Атырауская область",
      "ownerId": "org-owner-001",
      "ownerName": "ТОО \"ПромОбъект\"",
      "geo": {
        "latitude": 47.116,
        "longitude": 51.883
      },
      "riskIndex": 76,
      "status": "red",
      "personnelCount": 42,
      "isNew": true,
      "isAcknowledged": false
    }
  ],
  "total": 1
}
```

Важно:

- `riskIndex` должен быть числом от `0` до `100`;
- `status` backend рассчитывает сам;
- `regionId` лучше передавать как строку или число, но стабильно;
- `geo.latitude` и `geo.longitude` обязательны для карты.

## 9. Контракт оборудования

```http
POST /api/v1/integrations/equipment/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "eq-kp-120",
  "objectId": "obj-executor-001",
  "name": "Котел паровой КП-120",
  "type": "Котел",
  "criticality": "critical",
  "riskIndex": 82,
  "technicalState": "Требуется внеочередная диагностика"
}
```

Допустимые `criticality`:

```text
low
medium
high
critical
```

## 10. Контракт проверки или испытания

```http
POST /api/v1/integrations/inspections/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "insp-executor-001",
  "objectId": "obj-executor-001",
  "inspectorId": "executor-engineer-001",
  "inspectorName": "Иван Петров",
  "plannedDate": "2026-06-16",
  "scheduledEnd": "2026-06-17",
  "status": "completed",
  "trigger": "scheduled",
  "priority": "critical",
  "localizedTarget": {
    "type": "equipment",
    "id": "eq-kp-120",
    "name": "Котел паровой КП-120"
  }
}
```

Допустимые `status`:

```text
draft
planned
assigned
in_progress
completed
cancelled
```

Допустимые `trigger`:

```text
risk_index
overdue_prescription
scheduled
localized_request
```

## 11. Контракт декларации

```http
POST /api/v1/integrations/declarations/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "objectId": "obj-executor-001",
  "id": "decl-executor-001",
  "status": "approved",
  "submittedAt": "2026-06-16T09:00:00Z",
  "approvedAt": "2026-06-16T12:00:00Z",
  "sourceDocumentId": "doc-expert-001"
}
```

## 12. Контракт предписания

Если отчет исполнителя выявил нарушения, вторая платформа может создать предписание.

```http
POST /api/v1/integrations/prescriptions/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "presc-executor-001",
  "number": "PRESC-EXEC-2026-001",
  "objectId": "obj-executor-001",
  "title": "Устранить замечания по предохранительному клапану",
  "type": "equipment_safety",
  "severity": "critical",
  "description": "По результатам испытаний выявлено превышение допустимых параметров.",
  "deadline": "2026-07-01",
  "status": "created",
  "deadlineStatus": "due_soon"
}
```

Допустимые `severity`:

```text
low
medium
high
critical
```

Допустимые `status`:

```text
created
in_progress
resolved
overdue
```

## 13. Документы, отчеты и экспертные заключения

### 13.1. Что есть сейчас

Текущий backend уже поддерживает загрузку акта проверки через Supervisor API:

```http
POST /api/v1/supervisor/inspections/{inspectionId}/act
Content-Type: multipart/form-data
Authorization: Bearer <access_token>
```

Этот endpoint удобен для Кабинета Комитета и инспекторов, но не идеален для внешней платформы исполнителя, потому что требует пользовательский Bearer token.

### 13.2. Что нужно добавить для production второй платформы

Перед production рекомендуется добавить отдельные integration endpoints:

```http
POST /api/v1/integrations/documents/upload
POST /api/v1/integrations/reports/import
POST /api/v1/integrations/expert-conclusions/import
GET  /api/v1/integrations/documents/{documentId}/status
```

Авторизация:

```http
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

### 13.3. Рекомендуемый upload документа

```http
POST /api/v1/integrations/documents/upload
Content-Type: multipart/form-data
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Form fields:

```text
file: <PDF/DOCX/XML>
objectId: obj-executor-001
inspectionId: insp-executor-001
documentType: expert_conclusion
documentNumber: EXP-2026-001
issuedAt: 2026-06-16
executorOrganizationId: executor-org-001
executorOrganizationName: ТОО "ЭкспертПромСервис"
```

Response:

```json
{
  "id": "doc-expert-001",
  "objectId": "obj-executor-001",
  "inspectionId": "insp-executor-001",
  "documentType": "expert_conclusion",
  "fileName": "expert-conclusion-001.pdf",
  "status": "uploaded",
  "parseStatus": "queued",
  "uploadedAt": "2026-06-16T10:30:00Z"
}
```

### 13.4. Рекомендуемый результат AI-разбора документа

После чтения документа backend должен сохранить:

```json
{
  "documentId": "doc-expert-001",
  "parseStatus": "completed",
  "objectId": "obj-executor-001",
  "riskIndex": 76,
  "riskLevel": "red",
  "summary": "Выявлены критичные замечания по предохранительному клапану.",
  "findings": [
    {
      "id": "finding-001",
      "severity": "critical",
      "title": "Превышение допустимого давления",
      "description": "Фактическое давление превышает допустимое значение.",
      "targetType": "equipment",
      "targetId": "eq-kp-120"
    }
  ],
  "recommendations": [
    {
      "id": "rec-001",
      "priority": "critical",
      "title": "Назначить внеплановую проверку",
      "action": "create_inspection"
    }
  ],
  "generatedAt": "2026-06-16T10:35:00Z"
}
```

После успешного разбора backend должен:

- обновить `SupervisorObject.riskIndex`;
- обновить `SupervisorObject.status`;
- создать запись в истории риска;
- при необходимости создать предписание;
- отправить realtime событие `risk.updated`;
- если объект новый, отправить `object.created`;
- если создано предписание, отправить `prescription.updated`.

## 14. Рекомендуемый объект `ExpertConclusion`

Для второй платформы рекомендуется использовать такую модель:

```ts
interface ExpertConclusion {
  id: string;
  objectId: string;
  inspectionId?: string;
  executorOrganizationId: string;
  executorOrganizationName: string;
  documentId: string;
  documentNumber: string;
  issuedAt: string;
  validUntil?: string;
  result: "safe" | "attention_required" | "danger";
  riskIndex: number;
  riskLevel: "green" | "yellow" | "red";
  summary: string;
  findings: ExpertFinding[];
  recommendations: ExpertRecommendation[];
  signedBy?: string;
  ecpSignature?: string;
  createdAt: string;
  updatedAt: string;
}

interface ExpertFinding {
  id: string;
  severity: "low" | "medium" | "high" | "critical";
  title: string;
  description: string;
  targetType: "object" | "workshop" | "equipment";
  targetId?: string;
}

interface ExpertRecommendation {
  id: string;
  priority: "normal" | "medium" | "high" | "critical";
  title: string;
  action:
    | "continue_monitoring"
    | "request_documents"
    | "create_prescription"
    | "create_inspection"
    | "stop_operation";
}
```

## 15. Как Кабинет Комитета увидит данные

Кабинет Комитета получает данные из этих endpoints:

```http
GET /api/v1/supervisor/dashboard
GET /api/v1/supervisor/objects
GET /api/v1/supervisor/objects/map
GET /api/v1/supervisor/objects/{objectId}
GET /api/v1/objects/map/
GET /api/v1/objects/risks-map/
```

Чтобы объект появился на карте, backend должен отдать:

```json
{
  "id": "obj-executor-001",
  "name": "Котел паровой КП-120",
  "regionId": 7,
  "regionName": "Атырауская область",
  "ownerName": "ТОО \"ПромОбъект\"",
  "geo": {
    "latitude": 47.116,
    "longitude": 51.883
  },
  "riskIndex": 76,
  "status": "red"
}
```

Для GeoJSON карты:

```json
{
  "type": "Feature",
  "id": "obj-executor-001",
  "geometry": {
    "type": "Point",
    "coordinates": [51.883, 47.116]
  },
  "properties": {
    "name": "Котел паровой КП-120",
    "owner_org_name": "ТОО \"ПромОбъект\"",
    "region_name": "Атырауская область",
    "object_type": "equipment",
    "risk_index": 76,
    "risk_level": "red",
    "next_inspection_date": "2026-06-16"
  }
}
```

## 16. Realtime-обновление карты Комитета

После импорта нового объекта backend должен отправить:

```json
{
  "type": "object.created",
  "serverTime": "2026-06-16T10:30:00Z",
  "object": {
    "id": "obj-executor-001",
    "name": "Котел паровой КП-120",
    "riskIndex": 76,
    "status": "red",
    "isNew": true,
    "isAcknowledged": false
  }
}
```

После изменения риска:

```json
{
  "type": "risk.updated",
  "serverTime": "2026-06-16T10:35:00Z",
  "objectId": "obj-executor-001",
  "riskIndex": 76,
  "status": "red"
}
```

## 17. Требования к frontend второй платформы

Вторая платформа должна иметь страницы:

1. Вход исполнителя.
2. Список объектов исполнителя.
3. Карточка объекта.
4. Список оборудования.
5. Создание проверки/испытания.
6. Загрузка отчета.
7. Загрузка экспертного заключения.
8. Статус обработки документа.
9. История отправок в Комитет.
10. Ошибки валидации и повторная отправка.

Рекомендуемая структура frontend:

```text
src/
  app/
  pages/
    login/
    objects/
    object-details/
    inspections/
    reports/
    conclusions/
  entities/
    executor/
    objects/
    reports/
  shared/
    api/
    auth/
    config/
```

## 18. Требования к backend второй платформы

Если у второй платформы будет свой backend, он должен:

- хранить пользователей исполнителя;
- хранить черновики отчетов;
- хранить локальные статусы загрузки;
- отправлять только финальные данные в общий EPB backend;
- не хранить `EPB_INTEGRATION_API_KEY` во frontend;
- вести журнал отправок;
- уметь повторять отправку при ошибке сети;
- сохранять внешний `objectId`, `inspectionId`, `documentId`;
- валидировать файлы до отправки.

## 19. Валидация перед отправкой

Перед отправкой в общий backend проверить:

- объект имеет `name`;
- объект имеет `regionId` и `regionName`;
- объект имеет координаты `latitude`, `longitude`;
- `riskIndex` находится в диапазоне `0-100`;
- `objectId` стабилен и не меняется между отправками;
- документ имеет допустимый формат;
- файл не пустой;
- отчет связан с объектом;
- заключение связано с объектом и/или проверкой;
- если есть критичные нарушения, `riskIndex >= 71`;
- если все безопасно, `riskIndex <= 30`.

## 20. Ошибки API

Стандартная ошибка:

```json
{
  "detail": "Object not found"
}
```

Валидационная ошибка:

```json
{
  "detail": [
    {
      "loc": ["body", "riskIndex"],
      "msg": "Input should be less than or equal to 100",
      "type": "less_than_equal"
    }
  ]
}
```

Ожидаемые HTTP-статусы:

| Статус | Значение |
|---|---|
| `200` | Успешно |
| `201` | Создано |
| `400` | Неверный запрос |
| `401` | Нет или неверный token/API key |
| `403` | Нет прав |
| `404` | Объект не найден |
| `422` | Ошибка валидации |
| `500` | Ошибка backend |

## 21. Smoke tests для второй платформы

### 21.1. Проверка backend

```powershell
Invoke-RestMethod -Method Get -Uri "http://127.0.0.1:8000/health"
```

Ожидается:

```json
{
  "status": "ok",
  "service": "EPB AI Backend"
}
```

### 21.2. Импорт объекта

```powershell
$headers = @{ "X-API-Key" = "local-dev-integration-key" }
$body = @{
  id = "obj-executor-smoke-001"
  type = "equipment"
  name = "Smoke Test Equipment"
  regionId = "7"
  regionName = "Атырауская область"
  ownerId = "org-smoke"
  ownerName = "Smoke Owner"
  geo = @{
    latitude = 47.116
    longitude = 51.883
  }
  riskIndex = 76
} | ConvertTo-Json -Depth 10

Invoke-RestMethod `
  -Method Post `
  -Uri "http://127.0.0.1:8000/api/v1/integrations/objects/import" `
  -Headers $headers `
  -ContentType "application/json" `
  -Body $body
```

Ожидается:

- `201 Created`;
- `items[0].riskIndex = 76`;
- `items[0].status = red`.

### 21.3. Проверка объекта в Кабинете Комитета

1. Открыть:

```text
http://127.0.0.1:5173
```

2. Войти:

```text
admin@company.kz
admin123
```

3. Открыть карту или реестр объектов.
4. Проверить, что новый объект отображается с красным статусом.

## 22. Минимальный порядок разработки второй платформы

### Этап 1. Каркас платформы исполнителя

Готово, если:

- есть login;
- есть роли исполнителя;
- есть список объектов;
- есть карточка объекта.

### Этап 2. Интеграция с общим backend

Готово, если:

- настроен `EPB_BACKEND_URL`;
- настроен server-side `EPB_INTEGRATION_API_KEY`;
- работает импорт объекта;
- объект появляется в Кабинете Комитета.

### Этап 3. Оборудование и проверки

Готово, если:

- исполнитель добавляет оборудование;
- исполнитель создает проверку;
- проверка уходит в общий backend;
- карточка объекта Комитета видит оборудование и проверку.

### Этап 4. Отчеты и заключения

Готово, если:

- исполнитель загружает отчет;
- исполнитель загружает экспертное заключение;
- backend сохраняет документ;
- backend возвращает статус обработки.

### Этап 5. AI-разбор и риск

Готово, если:

- backend читает документ;
- извлекает нарушения;
- рассчитывает `riskIndex`;
- меняет цвет карты;
- отправляет realtime-событие.

### Этап 6. Production hardening

Готово, если:

- HTTPS;
- secret rotation;
- audit log;
- retry queue;
- file antivirus scan;
- ограничение размера файлов;
- мониторинг ошибок;
- резервное копирование БД и файлов.

## 23. Что нужно доработать в общем backend перед production

Текущий backend уже достаточен для MVP обмена структурированными данными. Для полноценной второй платформы нужно добавить:

1. Таблицы:
   - `executor_organizations`;
   - `expert_conclusions`;
   - `documents`;
   - `document_parse_jobs`;
   - `document_findings`;
   - `report_submissions`.

2. Endpoints:
   - `POST /api/v1/integrations/documents/upload`;
   - `POST /api/v1/integrations/reports/import`;
   - `POST /api/v1/integrations/expert-conclusions/import`;
   - `GET /api/v1/integrations/documents/{documentId}/status`;
   - `GET /api/v1/executor/objects`;
   - `GET /api/v1/executor/submissions`;
   - `POST /api/v1/executor/reports`;

3. AI/document pipeline:
   - загрузка файла;
   - OCR, если PDF сканированный;
   - извлечение текста;
   - классификация нарушений;
   - расчет `RiskIndex`;
   - сохранение источников;
   - объяснение риска для Комитета.

4. Security:
   - отдельные executor-роли;
   - tenant isolation по исполнительной компании;
   - API key scopes;
   - rate limiting;
   - audit log.

## 24. Acceptance checklist

Вторая платформа считается совместимой, если:

- объект можно отправить через integration API;
- оборудование можно отправить через integration API;
- проверку можно отправить через integration API;
- экспертное заключение связано с объектом;
- `riskIndex` корректно превращается в `status`;
- объект появляется на карте Комитета;
- красный объект попадает в объекты, требующие внимания;
- карта Комитета обновляется без ручного изменения frontend-кода;
- при ошибке API пользователь исполнителя видит понятное сообщение;
- повторная отправка не создает дубли, если передан стабильный `id`;
- Swagger общего backend описывает все используемые endpoints.

## 25. Короткая памятка для разработчика второй платформы

Главное правило:

```text
Вторая платформа не интегрируется с frontend Комитета напрямую.
Она интегрируется только с общим EPB AI Backend.
```

Минимальный MVP:

```text
POST /api/v1/integrations/objects/import
POST /api/v1/integrations/equipment/import
POST /api/v1/integrations/inspections/import
```

Для полноценной загрузки отчетов и экспертных заключений нужно добавить document endpoints из раздела 13.

Критичные поля для карты Комитета:

```text
id
name
regionId
regionName
ownerId
ownerName
geo.latitude
geo.longitude
riskIndex
status
```

`status` не нужно передавать вручную, backend должен рассчитывать его из `riskIndex`.
