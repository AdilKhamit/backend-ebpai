# Документация для платформы заказчиков ОПО

Документ описывает, как создать отдельную платформу для заказчиков/владельцев опасных производственных объектов, чтобы она работала через общий `EPB AI Backend` и взаимодействовала с Кабинетом Комитета ЭПБ.

## 1. Контекст

Существующий backend:

```text
C:\Users\Admin\.vscode\backend epb
```

Существующий frontend Кабинета Комитета:

```text
C:\Users\Admin\Downloads\frontend-develop (1)\frontend-develop
```

Локальные URL:

```text
Backend API:       http://127.0.0.1:8000
Backend Swagger:   http://127.0.0.1:8000/docs
Кабинет Комитета:  http://127.0.0.1:5173
```

Платформа заказчика должна работать не напрямую с frontend Комитета, а только через общий backend.

```text
Платформа заказчика
  |
  | REST API / JSON / multipart / SSE
  v
EPB AI Backend
  |
  | REST API / SSE / WebSocket
  v
Кабинет Комитета ЭПБ
```

## 2. Назначение платформы заказчика

Платформа заказчика нужна компаниям-владельцам ОПО, чтобы они могли:

- зарегистрировать свою организацию;
- указать БИН;
- заполнить юридический и фактический адрес;
- добавить опасные производственные объекты;
- добавить оборудование на объекте;
- загрузить заявки по конкретному объекту;
- загрузить экспертные заключения и документы;
- получать уведомления Комитета о проверках;
- видеть статус проверки, предписаний и заключений;
- отвечать на уведомления Комитета и подтверждать получение.

После добавления объекта заказчиком backend должен сделать объект доступным для Кабинета Комитета:

- в реестре объектов;
- на карте;
- в карточке объекта;
- в dashboard Комитета;
- в realtime-уведомлениях, если объект новый или риск изменился.

## 3. Главный принцип интеграции

Платформа заказчика не должна хранить отдельную копию данных Комитета как главный источник. Главный источник данных - общий backend.

Правильно:

```text
Заказчик добавляет объект -> Backend сохраняет -> Комитет видит объект на карте
```

Неправильно:

```text
Заказчик добавляет объект -> frontend Комитета получает данные напрямую от платформы заказчика
```

## 4. Что уже есть в текущем backend

Текущий backend уже поддерживает MVP-обмен структурированными данными через Integration API:

```http
POST /api/v1/integrations/objects/import
POST /api/v1/integrations/declarations/import
POST /api/v1/integrations/equipment/import
POST /api/v1/integrations/inspections/import
POST /api/v1/integrations/prescriptions/import
```

Авторизация MVP:

```http
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Текущий backend также поддерживает API Комитета:

```http
GET /api/v1/supervisor/dashboard
GET /api/v1/supervisor/objects
GET /api/v1/supervisor/objects/map
GET /api/v1/supervisor/objects/{objectId}
GET /api/v1/objects/map/
GET /api/v1/objects/risks-map/
```

Эти endpoints уже используются Кабинетом Комитета.

## 5. Что нужно добавить для полноценной платформы заказчика

Для production рекомендуется добавить отдельный Customer API:

```http
POST /api/v1/customer/auth/register
POST /api/v1/customer/auth/login
GET  /api/v1/customer/me
GET  /api/v1/customer/organization
PATCH /api/v1/customer/organization
GET  /api/v1/customer/organizations/search
GET  /api/v1/customer/organizations/by-bin/{bin}
GET  /api/v1/customer/objects
POST /api/v1/customer/objects
GET  /api/v1/customer/objects/{objectId}
PATCH /api/v1/customer/objects/{objectId}
POST /api/v1/customer/objects/{objectId}/equipment
GET  /api/v1/customer/objects/{objectId}/applications
POST /api/v1/customer/objects/{objectId}/applications
GET  /api/v1/customer/objects/{objectId}/conclusions
POST /api/v1/customer/objects/{objectId}/conclusions
GET  /api/v1/customer/notifications
GET  /api/v1/customer/notifications/stream
POST /api/v1/customer/notifications/{notificationId}/ack
```

Этот API должен быть поверх тех же таблиц/сущностей, которые видит Комитет.

## 6. Роли платформы заказчика

Рекомендуемые роли:

```ts
type CustomerRole =
  | "customer_admin"
  | "customer_manager"
  | "customer_engineer"
  | "customer_viewer";
```

Рекомендуемые permissions:

```text
customer:profile:read
customer:organization:read
customer:organization:update
customer:objects:read
customer:objects:create
customer:objects:update
customer:equipment:create
customer:applications:read
customer:applications:create
customer:conclusions:read
customer:conclusions:upload
customer:notifications:read
customer:notifications:ack
```

Ограничение доступа:

- заказчик видит только свою организацию;
- заказчик видит только свои объекты;
- заказчик не может менять `riskIndex` напрямую после принятия объекта Комитетом;
- заказчик не может видеть объекты других организаций;
- Комитет видит все объекты по своим правам и geo-fencing.

## 7. Организация заказчика

### 7.1. Модель организации

```ts
interface CustomerOrganization {
  id: string;
  bin: string;
  name: string;
  legalAddress: Address;
  actualAddress?: Address;
  contactPerson: string;
  contactPhone: string;
  contactEmail: string;
  status: "draft" | "pending_verification" | "verified" | "rejected";
  createdAt: string;
  updatedAt: string;
}

interface Address {
  country: string;
  regionId: string;
  regionName: string;
  city?: string;
  district?: string;
  street?: string;
  building?: string;
  postalCode?: string;
  fullAddress: string;
  latitude?: number;
  longitude?: number;
}
```

### 7.2. Требования к БИН

БИН должен быть строкой из 12 цифр:

```text
123456789012
```

Backend должен:

- проверять длину БИН;
- не позволять создавать две активные организации с одним БИН;
- хранить БИН как строку, не как число;
- использовать БИН как стабильный внешний идентификатор организации.

Рекомендуемый `ownerId` для текущего backend:

```text
bin-123456789012
```

## 8. Интеграция с платформой исполнителя через БИН

Платформа исполнителя находится в папке:

```text
C:\Users\Admin\.vscode\inspection_epb
```

После того как заказчик заполнил данные своей компании, БИН, адреса, контакты и ОПО, эти данные должны сохраняться в общей базе `EPB AI Backend`. Платформа исполнителя не должна вручную дублировать карточку компании заказчика. При создании проверки, испытания, отчета или экспертного заключения исполнитель должен искать заказчика через общий backend.

Правильный поток:

```text
1. Заказчик заполняет профиль компании и БИН в платформе заказчика.
2. EPB AI Backend сохраняет компанию в customer_organizations / organizations.
3. Исполнитель открывает платформу C:\Users\Admin\.vscode\inspection_epb.
4. Исполнитель вводит БИН или название заказчика в поиске.
5. Платформа исполнителя вызывает общий backend.
6. Backend возвращает данные компании, адреса и список ОПО заказчика.
7. Исполнитель выбирает нужный ОПО и создает проверку/заключение.
8. Результат проверки уходит обратно в общий backend.
9. Кабинет Комитета видит обновленный объект, риск и документы.
```

Неправильно:

```text
Исполнитель вручную создает компанию заказчика в своей платформе,
если эта компания уже была заполнена заказчиком в общей базе.
```

### 8.1. Поиск компании заказчика по БИН

Production endpoint:

```http
GET /api/v1/customer/organizations/by-bin/{bin}
Authorization: Bearer <executor_or_customer_access_token>
```

или для server-to-server интеграции:

```http
GET /api/v1/customer/organizations/by-bin/{bin}
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Example:

```http
GET /api/v1/customer/organizations/by-bin/123456789012
```

Response:

```json
{
  "id": "org-customer-001",
  "bin": "123456789012",
  "name": "ТОО \"Заказчик Пром\"",
  "status": "verified",
  "legalAddress": {
    "country": "Казахстан",
    "regionId": "7",
    "regionName": "Атырауская область",
    "city": "Атырау",
    "street": "Промышленная",
    "building": "10",
    "fullAddress": "РК, Атырауская область, г. Атырау, ул. Промышленная 10"
  },
  "actualAddress": {
    "country": "Казахстан",
    "regionId": "7",
    "regionName": "Атырауская область",
    "city": "Атырау",
    "fullAddress": "РК, Атырауская область, г. Атырау, промзона N1",
    "latitude": 47.116,
    "longitude": 51.883
  },
  "contactPerson": "Иван Иванов",
  "contactPhone": "+7 700 000 00 00",
  "contactEmail": "info@customer.kz",
  "objects": [
    {
      "id": "obj-customer-001",
      "name": "Котельная N1",
      "type": "factory",
      "registrationNumber": "OPO-2026-001",
      "regionId": "7",
      "regionName": "Атырауская область",
      "riskIndex": 56,
      "riskLevel": "yellow",
      "geo": {
        "latitude": 47.116,
        "longitude": 51.883
      }
    }
  ]
}
```

### 8.2. Поиск компании по названию или части БИН

Production endpoint:

```http
GET /api/v1/customer/organizations/search?query=<bin_or_name>
Authorization: Bearer <executor_access_token>
```

Example:

```http
GET /api/v1/customer/organizations/search?query=Заказчик
```

Response:

```json
{
  "items": [
    {
      "id": "org-customer-001",
      "bin": "123456789012",
      "name": "ТОО \"Заказчик Пром\"",
      "regionName": "Атырауская область",
      "status": "verified",
      "objectCount": 3
    }
  ],
  "total": 1
}
```

### 8.3. Получить ОПО выбранной компании для платформы исполнителя

Production endpoint:

```http
GET /api/v1/customer/organizations/{organizationId}/objects
Authorization: Bearer <executor_access_token>
```

Response:

```json
{
  "items": [
    {
      "id": "obj-customer-001",
      "name": "Котельная N1",
      "type": "factory",
      "registrationNumber": "OPO-2026-001",
      "hazardClass": "II",
      "regionName": "Атырауская область",
      "address": "РК, Атырауская область, г. Атырау, ул. Промышленная 10",
      "riskIndex": 56,
      "riskLevel": "yellow"
    }
  ],
  "total": 1
}
```

### 8.4. Как это использует платформа исполнителя

В платформе исполнителя `C:\Users\Admin\.vscode\inspection_epb` при создании отчета или экспертного заключения должен быть workflow:

```text
1. Поле поиска: БИН или название заказчика.
2. Запрос к /api/v1/customer/organizations/search.
3. Пользователь выбирает компанию.
4. Запрос к /api/v1/customer/organizations/{organizationId}/objects.
5. Пользователь выбирает ОПО.
6. Платформа исполнителя создает проверку/отчет по выбранному objectId.
7. Платформа отправляет результат через:
   POST /api/v1/integrations/inspections/import
   POST /api/v1/integrations/documents/upload
   POST /api/v1/integrations/expert-conclusions/import
```

Ключевые поля, которые исполнитель должен использовать из общей базы:

```text
organization.id
organization.bin
organization.name
organization.legalAddress
organization.actualAddress
object.id
object.name
object.registrationNumber
object.regionId
object.regionName
object.geo
```

### 8.5. Защита данных при поиске

Исполнитель не должен получать все данные всех заказчиков без ограничений. Рекомендуемые правила:

- поиск доступен только авторизованному исполнителю;
- поиск по пустому `query` запрещен;
- минимальная длина `query`: 3 символа;
- точный поиск по БИН возвращает одну компанию;
- частичный поиск возвращает ограниченный список, например до 20 результатов;
- персональные контакты можно показывать только после выбора компании и объекта;
- все поисковые запросы пишутся в audit log;
- backend должен проверять scopes исполнителя:
  - `executor:customers:search`;
  - `executor:customer_objects:read`.

### 8.6. MVP через текущий backend

Текущий backend пока не имеет endpoint `customer/organizations/search`. До его добавления платформа исполнителя может временно искать компанию через объекты:

```http
GET /api/v1/supervisor/objects?search=123456789012
Authorization: Bearer <access_token>
```

или через имя:

```http
GET /api/v1/supervisor/objects?search=Заказчик
Authorization: Bearer <access_token>
```

Но это только временный вариант. Для нормальной интеграции нужна отдельная таблица `customer_organizations` и отдельные endpoints поиска по БИН.

## 9. Опасный производственный объект

### 9.1. Модель ОПО

```ts
interface CustomerHazardousObject {
  id: string;
  ownerId: string;
  ownerBin: string;
  ownerName: string;
  name: string;
  type:
    | "factory"
    | "field"
    | "workshop"
    | "organization_ao"
    | "organization_too"
    | "equipment";
  registrationNumber?: string;
  hazardClass?: "I" | "II" | "III" | "IV";
  activityType?: string;
  regionId: string;
  regionName: string;
  address: Address;
  geo: {
    latitude: number;
    longitude: number;
  };
  personnelCount?: number;
  status: "draft" | "submitted" | "accepted" | "needs_revision" | "archived";
  riskIndex: number;
  riskLevel: "green" | "yellow" | "red";
  isNew: boolean;
  isAcknowledged: boolean;
  createdAt: string;
  updatedAt: string;
}
```

### 9.2. Правила риска для карты Комитета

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

| Цвет | Значение |
|---|---|
| `green` | объект в норме |
| `yellow` | нужно обратить внимание |
| `red` | есть опасность или критичные замечания |

При первичной регистрации заказчиком объект можно отправлять с `riskIndex: 0` или предварительным значением. После загрузки заключений backend должен пересчитать риск.

## 10. MVP: добавление объекта через текущий backend

Текущий backend уже умеет принимать объект через:

```http
POST /api/v1/integrations/objects/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "obj-customer-001",
  "type": "factory",
  "name": "Котельная N1",
  "regionId": "7",
  "regionName": "Атырауская область",
  "ownerId": "bin-123456789012",
  "ownerName": "ТОО \"Заказчик Пром\"",
  "organizationId": "bin-123456789012",
  "organizationName": "ТОО \"Заказчик Пром\"",
  "geo": {
    "latitude": 47.116,
    "longitude": 51.883
  },
  "riskIndex": 0,
  "personnelCount": 35,
  "hierarchy": {
    "companyId": "bin-123456789012",
    "companyName": "ТОО \"Заказчик Пром\"",
    "productionSiteId": "site-customer-001",
    "productionSiteName": "Промышленная площадка N1",
    "workshopId": "workshop-boiler",
    "workshopName": "Котельный цех"
  },
  "declaration": {
    "id": "decl-customer-001",
    "status": "submitted",
    "submittedAt": "2026-06-18T09:00:00Z",
    "sourceDocumentId": "doc-customer-001"
  },
  "customerMeta": {
    "bin": "123456789012",
    "legalAddress": "РК, Атырауская область, г. Атырау, ул. Промышленная 10",
    "actualAddress": "РК, Атырауская область, г. Атырау, промзона N1",
    "registrationNumber": "OPO-2026-001",
    "hazardClass": "II"
  }
}
```

Response:

```json
{
  "items": [
    {
      "id": "obj-customer-001",
      "type": "factory",
      "name": "Котельная N1",
      "regionId": 7,
      "regionName": "Атырауская область",
      "ownerId": "bin-123456789012",
      "ownerName": "ТОО \"Заказчик Пром\"",
      "geo": {
        "latitude": 47.116,
        "longitude": 51.883
      },
      "riskIndex": 0,
      "status": "green",
      "personnelCount": 35,
      "isNew": true,
      "isAcknowledged": false
    }
  ],
  "total": 1
}
```

Важно: текущий backend пока не хранит отдельное поле `customerMeta`. Для MVP критичные данные надо передавать в уже существующие поля `ownerId`, `ownerName`, `hierarchy`, `declaration`. Для production нужно добавить отдельные таблицы customer-организаций и заявок.

## 11. Production API для объектов заказчика

### 11.1. Создать объект

```http
POST /api/v1/customer/objects
Content-Type: application/json
Authorization: Bearer <customer_access_token>
```

Request:

```json
{
  "name": "Котельная N1",
  "type": "factory",
  "registrationNumber": "OPO-2026-001",
  "hazardClass": "II",
  "activityType": "Эксплуатация котельного оборудования",
  "regionId": "7",
  "regionName": "Атырауская область",
  "address": {
    "country": "Казахстан",
    "regionId": "7",
    "regionName": "Атырауская область",
    "city": "Атырау",
    "street": "Промышленная",
    "building": "10",
    "fullAddress": "РК, Атырауская область, г. Атырау, ул. Промышленная 10",
    "latitude": 47.116,
    "longitude": 51.883
  },
  "personnelCount": 35
}
```

Response:

```json
{
  "id": "obj-customer-001",
  "ownerBin": "123456789012",
  "ownerName": "ТОО \"Заказчик Пром\"",
  "name": "Котельная N1",
  "status": "submitted",
  "riskIndex": 0,
  "riskLevel": "green",
  "createdAt": "2026-06-18T09:00:00Z"
}
```

Backend должен после создания:

- создать или обновить запись в `objects`;
- поставить `isNew: true`;
- поставить `isAcknowledged: false`;
- отправить realtime `object.created` для Комитета;
- сделать объект доступным в `/api/v1/supervisor/objects/map`.

### 11.2. Получить объекты своей организации

```http
GET /api/v1/customer/objects
Authorization: Bearer <customer_access_token>
```

Response:

```json
{
  "items": [
    {
      "id": "obj-customer-001",
      "name": "Котельная N1",
      "registrationNumber": "OPO-2026-001",
      "regionName": "Атырауская область",
      "riskIndex": 0,
      "riskLevel": "green",
      "status": "submitted",
      "isNew": true,
      "createdAt": "2026-06-18T09:00:00Z"
    }
  ],
  "total": 1
}
```

### 11.3. Карточка объекта заказчика

```http
GET /api/v1/customer/objects/{objectId}
Authorization: Bearer <customer_access_token>
```

Response должен включать:

- данные объекта;
- оборудование;
- заявки;
- заключения;
- уведомления Комитета;
- предписания по объекту;
- историю проверок.

## 12. Оборудование объекта

### 12.1. MVP через текущий backend

```http
POST /api/v1/integrations/equipment/import
Content-Type: application/json
X-API-Key: <EPB_INTEGRATION_API_KEY>
```

Request:

```json
{
  "id": "eq-customer-001",
  "objectId": "obj-customer-001",
  "name": "Котел паровой КП-120",
  "type": "Котел",
  "criticality": "high",
  "riskIndex": 25,
  "technicalState": "Документы загружены, состояние удовлетворительное"
}
```

### 12.2. Production endpoint

```http
POST /api/v1/customer/objects/{objectId}/equipment
Content-Type: application/json
Authorization: Bearer <customer_access_token>
```

Request:

```json
{
  "name": "Котел паровой КП-120",
  "type": "Котел",
  "serialNumber": "KP120-2026-001",
  "manufacturer": "Завод котельного оборудования",
  "commissionedAt": "2022-04-15",
  "criticality": "high",
  "technicalState": "normal"
}
```

## 13. Заявки заказчика

Заказчик должен уметь загружать заявки по конкретному ОПО. Заявка может быть на:

- регистрацию ОПО;
- проведение экспертизы;
- проведение проверки;
- прикрепление экспертного заключения;
- изменение данных объекта;
- снятие объекта с учета;
- ответ на уведомление Комитета.

### 13.1. Модель заявки

```ts
interface CustomerApplication {
  id: string;
  objectId: string;
  organizationId: string;
  organizationBin: string;
  type:
    | "object_registration"
    | "expertise_request"
    | "inspection_request"
    | "object_update"
    | "committee_notice_response"
    | "archive_request";
  number: string;
  title: string;
  description?: string;
  status:
    | "draft"
    | "submitted"
    | "accepted"
    | "in_review"
    | "needs_revision"
    | "approved"
    | "rejected"
    | "cancelled";
  documents: CustomerDocument[];
  submittedAt?: string;
  createdAt: string;
  updatedAt: string;
}
```

### 13.2. Production endpoint создания заявки

```http
POST /api/v1/customer/objects/{objectId}/applications
Content-Type: multipart/form-data
Authorization: Bearer <customer_access_token>
```

Form fields:

```text
type: object_registration
title: Заявка на регистрацию ОПО
description: Просим зарегистрировать котельную N1 как ОПО
file: application.pdf
file: supporting-document.pdf
```

Response:

```json
{
  "id": "app-customer-001",
  "objectId": "obj-customer-001",
  "number": "APP-2026-0001",
  "type": "object_registration",
  "title": "Заявка на регистрацию ОПО",
  "status": "submitted",
  "documents": [
    {
      "id": "doc-app-001",
      "fileName": "application.pdf",
      "documentType": "application",
      "uploadedAt": "2026-06-18T09:20:00Z"
    }
  ],
  "submittedAt": "2026-06-18T09:20:00Z"
}
```

### 13.3. Что должен сделать backend после заявки

Backend должен:

- сохранить заявку;
- сохранить документы;
- связать заявку с объектом и организацией;
- отправить событие в Кабинет Комитета;
- показать заявку в карточке объекта Комитета;
- если заявка меняет риск, обновить `riskIndex`;
- создать audit log.

Рекомендуемое realtime-событие:

```json
{
  "type": "customer.application.submitted",
  "serverTime": "2026-06-18T09:20:00Z",
  "application": {
    "id": "app-customer-001",
    "objectId": "obj-customer-001",
    "organizationBin": "123456789012",
    "type": "object_registration",
    "status": "submitted"
  }
}
```

## 14. Заключения заказчика

Заказчик должен уметь загрузить заключение по конкретному ОПО. Заключение может быть:

- экспертное заключение по промышленной безопасности;
- отчет испытаний;
- протокол диагностики;
- акт технического обследования;
- документ от исполнительной компании.

### 14.1. Модель заключения

```ts
interface CustomerConclusion {
  id: string;
  objectId: string;
  organizationId: string;
  organizationBin: string;
  documentId: string;
  conclusionNumber: string;
  conclusionType:
    | "industrial_safety_expertise"
    | "test_report"
    | "diagnostic_protocol"
    | "technical_survey";
  issuedBy?: string;
  issuedAt: string;
  validUntil?: string;
  result: "safe" | "attention_required" | "danger";
  riskIndex?: number;
  riskLevel?: "green" | "yellow" | "red";
  summary?: string;
  status:
    | "uploaded"
    | "parsing"
    | "parsed"
    | "accepted"
    | "needs_revision"
    | "rejected";
  createdAt: string;
  updatedAt: string;
}
```

### 14.2. Production endpoint загрузки заключения

```http
POST /api/v1/customer/objects/{objectId}/conclusions
Content-Type: multipart/form-data
Authorization: Bearer <customer_access_token>
```

Form fields:

```text
conclusionType: industrial_safety_expertise
conclusionNumber: EXP-2026-0001
issuedBy: ТОО "ЭкспертПромСервис"
issuedAt: 2026-06-18
validUntil: 2027-06-18
result: attention_required
file: expert-conclusion.pdf
```

Response:

```json
{
  "id": "conclusion-customer-001",
  "objectId": "obj-customer-001",
  "documentId": "doc-conclusion-001",
  "conclusionNumber": "EXP-2026-0001",
  "conclusionType": "industrial_safety_expertise",
  "result": "attention_required",
  "status": "uploaded",
  "parseStatus": "queued",
  "uploadedAt": "2026-06-18T10:00:00Z"
}
```

### 14.3. AI-разбор заключения

После загрузки заключения backend должен:

1. Сохранить файл.
2. Запустить очередь обработки.
3. Извлечь текст из PDF/DOCX/XML.
4. Найти нарушения и замечания.
5. Определить уровень риска.
6. Обновить объект.
7. Отправить событие Комитету.
8. Обновить статус заключения для заказчика.

Результат разбора:

```json
{
  "documentId": "doc-conclusion-001",
  "objectId": "obj-customer-001",
  "parseStatus": "completed",
  "riskIndex": 56,
  "riskLevel": "yellow",
  "summary": "Выявлены замечания, требующие контроля, но критичных угроз нет.",
  "findings": [
    {
      "id": "finding-001",
      "severity": "medium",
      "title": "Необходима актуализация паспорта оборудования",
      "description": "В заключении указан устаревший паспорт котла.",
      "targetType": "equipment",
      "targetId": "eq-customer-001"
    }
  ],
  "recommendations": [
    {
      "id": "rec-001",
      "priority": "medium",
      "title": "Запросить обновленные документы",
      "action": "request_documents"
    }
  ],
  "generatedAt": "2026-06-18T10:05:00Z"
}
```

После разбора backend должен отдать Комитету объект с:

```json
{
  "riskIndex": 56,
  "status": "yellow"
}
```

## 15. Уведомления от Комитета заказчику

Ключевое требование: когда Комитет отправляет уведомление о проведении проверки, оно должно прийти в платформу заказчика.

### 15.1. Типы уведомлений

```ts
type CustomerNotificationType =
  | "inspection.notice"
  | "inspection.scheduled"
  | "inspection.rescheduled"
  | "inspection.cancelled"
  | "prescription.created"
  | "prescription.updated"
  | "document.revision_requested"
  | "object.status_changed";
```

### 15.2. Модель уведомления

```ts
interface CustomerNotification {
  id: string;
  type: CustomerNotificationType;
  objectId: string;
  organizationId: string;
  organizationBin: string;
  title: string;
  message: string;
  priority: "normal" | "medium" | "high" | "critical";
  status: "new" | "delivered" | "read" | "acknowledged";
  inspectionId?: string;
  prescriptionId?: string;
  actionRequired: boolean;
  dueDate?: string;
  createdAt: string;
  deliveredAt?: string;
  readAt?: string;
  acknowledgedAt?: string;
}
```

### 15.3. Production endpoint списка уведомлений

```http
GET /api/v1/customer/notifications
Authorization: Bearer <customer_access_token>
```

Response:

```json
{
  "items": [
    {
      "id": "notif-001",
      "type": "inspection.notice",
      "objectId": "obj-customer-001",
      "organizationBin": "123456789012",
      "title": "Уведомление о проведении проверки",
      "message": "Комитет назначил проверку объекта Котельная N1 на 2026-06-25.",
      "priority": "high",
      "status": "new",
      "inspectionId": "insp-2026-001",
      "actionRequired": true,
      "dueDate": "2026-06-25",
      "createdAt": "2026-06-18T11:00:00Z"
    }
  ],
  "total": 1
}
```

### 15.4. Realtime stream для платформы заказчика

```http
GET /api/v1/customer/notifications/stream?access_token=<customer_access_token>
Accept: text/event-stream
```

SSE event:

```text
event: inspection.notice
data: {"type":"inspection.notice","notificationId":"notif-001","objectId":"obj-customer-001","title":"Уведомление о проведении проверки"}
```

JSON payload:

```json
{
  "type": "inspection.notice",
  "serverTime": "2026-06-18T11:00:00Z",
  "notification": {
    "id": "notif-001",
    "objectId": "obj-customer-001",
    "organizationBin": "123456789012",
    "title": "Уведомление о проведении проверки",
    "message": "Комитет назначил проверку объекта Котельная N1 на 2026-06-25.",
    "inspectionId": "insp-2026-001",
    "priority": "high",
    "actionRequired": true
  }
}
```

### 15.5. Подтверждение уведомления

```http
POST /api/v1/customer/notifications/{notificationId}/ack
Content-Type: application/json
Authorization: Bearer <customer_access_token>
```

Request:

```json
{
  "comment": "Уведомление получено, ответственное лицо назначено.",
  "contactPerson": "Иван Иванов",
  "contactPhone": "+7 700 000 00 00"
}
```

Response:

```json
{
  "id": "notif-001",
  "status": "acknowledged",
  "acknowledgedAt": "2026-06-18T11:10:00Z"
}
```

После подтверждения Кабинет Комитета должен видеть, что заказчик получил уведомление.

## 16. Как Комитет создает уведомление о проверке

В текущем backend Комитет уже может создать инспекцию:

```http
POST /api/v1/supervisor/inspections
Authorization: Bearer <committee_access_token>
```

Request:

```json
{
  "objectId": "obj-customer-001",
  "inspectorId": "inspector-002",
  "plannedDate": "2026-06-25",
  "trigger": "scheduled",
  "localizedTarget": {
    "type": "object",
    "id": "obj-customer-001",
    "name": "Котельная N1"
  }
}
```

Текущий backend создает inspection и отправляет событие:

```json
{
  "type": "inspection.created",
  "inspection": {
    "id": "insp-...",
    "objectId": "obj-customer-001",
    "plannedDate": "2026-06-25",
    "status": "planned"
  }
}
```

Для production нужно дополнить backend логикой:

```text
inspection.created -> создать CustomerNotification -> доставить заказчику
```

То есть при создании проверки backend должен:

1. Найти объект.
2. Найти владельца объекта по `ownerId`.
3. Найти пользователей заказчика.
4. Создать уведомление `inspection.notice`.
5. Отправить SSE/WebSocket событие в платформу заказчика.
6. Показать статус доставки Комитету.

## 17. Варианты доставки уведомлений

### 17.1. Если платформа заказчика - frontend к общему backend

Использовать:

```http
GET /api/v1/customer/notifications
GET /api/v1/customer/notifications/stream
POST /api/v1/customer/notifications/{notificationId}/ack
```

### 17.2. Если у платформы заказчика есть свой backend

Общий backend может отправлять webhook:

```http
POST https://customer-platform.example.kz/api/epb/webhooks
Content-Type: application/json
X-EPB-Signature: <hmac-signature>
```

Payload:

```json
{
  "event": "inspection.notice",
  "eventId": "evt-001",
  "createdAt": "2026-06-18T11:00:00Z",
  "data": {
    "notificationId": "notif-001",
    "objectId": "obj-customer-001",
    "organizationBin": "123456789012",
    "inspectionId": "insp-2026-001",
    "plannedDate": "2026-06-25",
    "message": "Комитет назначил проверку объекта Котельная N1."
  }
}
```

Webhook receiver должен:

- проверить подпись;
- сохранить событие;
- вернуть `200 OK`;
- не создавать дубли при повторной доставке `eventId`;
- показать уведомление пользователям заказчика.

## 18. Как данные заказчика появляются в Кабинете Комитета

Кабинет Комитета уже читает данные из:

```http
GET /api/v1/supervisor/objects
GET /api/v1/supervisor/objects/map
GET /api/v1/supervisor/objects/{objectId}
GET /api/v1/objects/map/
```

Чтобы объект заказчика отображался, backend должен отдавать минимум:

```json
{
  "id": "obj-customer-001",
  "type": "factory",
  "name": "Котельная N1",
  "regionId": 7,
  "regionName": "Атырауская область",
  "ownerId": "bin-123456789012",
  "ownerName": "ТОО \"Заказчик Пром\"",
  "geo": {
    "latitude": 47.116,
    "longitude": 51.883
  },
  "riskIndex": 56,
  "status": "yellow",
  "personnelCount": 35,
  "isNew": true,
  "isAcknowledged": false
}
```

Для GeoJSON карты:

```json
{
  "type": "Feature",
  "id": "obj-customer-001",
  "geometry": {
    "type": "Point",
    "coordinates": [51.883, 47.116]
  },
  "properties": {
    "name": "Котельная N1",
    "owner_org_name": "ТОО \"Заказчик Пром\"",
    "region_name": "Атырауская область",
    "object_type": "factory",
    "risk_index": 56,
    "risk_level": "yellow",
    "next_inspection_date": "2026-06-25"
  }
}
```

## 19. Frontend платформы заказчика

### 19.1. Рекомендуемые страницы

Платформа заказчика должна иметь:

1. Login/Register.
2. Профиль организации.
3. Мои ОПО.
4. Создание ОПО.
5. Карточка ОПО.
6. Оборудование объекта.
7. Заявки объекта.
8. Загрузка заявки.
9. Заключения объекта.
10. Загрузка заключения.
11. Уведомления Комитета.
12. Карточка уведомления.
13. Подтверждение уведомления.
14. История действий.

### 19.2. Рекомендуемая структура frontend

```text
src/
  app/
    router/
    store/
  pages/
    login/
    organization-profile/
    objects/
    object-create/
    object-details/
    applications/
    conclusions/
    notifications/
  entities/
    customer/
    hazardous-object/
    application/
    conclusion/
    notification/
  shared/
    api/
    auth/
    config/
    ui/
```

### 19.3. Environment для frontend заказчика

```env
VITE_API_URL=http://127.0.0.1:8000
VITE_CUSTOMER_API_URL=http://127.0.0.1:8000/api/v1/customer
VITE_CUSTOMER_REALTIME_URL=http://127.0.0.1:8000/api/v1/customer/notifications/stream
VITE_APP_ENV=local
```

Если использовать только `VITE_API_URL`, frontend сам может строить:

```text
customer api: /api/v1/customer
notifications stream: /api/v1/customer/notifications/stream
```

## 20. Backend платформы заказчика

Если у платформы заказчика будет свой backend, он должен:

- хранить пользователей заказчика;
- хранить черновики ОПО;
- хранить черновики заявок;
- хранить файлы до отправки в общий backend;
- отправлять финальные данные в общий backend;
- принимать webhooks от общего backend;
- не хранить `EPB_INTEGRATION_API_KEY` во frontend;
- иметь retry queue для повторной отправки;
- логировать все отправки;
- хранить связь внутренних id с id общего backend.

Рекомендуемая таблица связей:

```text
local_object_id
epb_object_id
organization_bin
last_sync_status
last_sync_error
last_synced_at
```

## 21. Документы и файлы

### 21.1. Типы документов

```text
application
expert_conclusion
test_report
diagnostic_protocol
technical_passport
equipment_certificate
inspection_notice_response
other
```

### 21.2. Требования к файлам

Рекомендуемые ограничения:

- форматы: PDF, DOCX, XML, JPG, PNG;
- максимальный размер одного файла: 50 MB;
- максимальное количество файлов в одной заявке: 20;
- обязательная антивирусная проверка;
- хранение оригинала;
- хранение hash файла;
- поддержка электронной подписи, если требуется.

### 21.3. Модель документа

```ts
interface CustomerDocument {
  id: string;
  objectId: string;
  applicationId?: string;
  conclusionId?: string;
  documentType: string;
  fileName: string;
  mimeType: string;
  size: number;
  url?: string;
  hash?: string;
  parseStatus?: "not_required" | "queued" | "processing" | "completed" | "failed";
  uploadedAt: string;
}
```

## 22. Статусы жизненного цикла ОПО

```text
draft             - заказчик заполняет объект
submitted         - объект отправлен в backend
accepted          - объект принят и виден Комитету
needs_revision    - Комитет запросил уточнения
archived          - объект снят с учета или архивирован
```

Комитет должен видеть объект уже после `submitted`, но с пометкой `isNew: true`, пока он не обработан.

## 23. Статусы уведомления

```text
new           - уведомление создано
delivered     - доставлено в платформу заказчика
read          - пользователь открыл уведомление
acknowledged  - заказчик подтвердил получение
```

Комитету полезно видеть:

- доставлено или нет;
- прочитано или нет;
- подтверждено или нет;
- комментарий заказчика;
- контактное лицо заказчика.

## 24. Ошибки API

Стандартный формат:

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
      "loc": ["body", "bin"],
      "msg": "BIN must contain 12 digits",
      "type": "value_error"
    }
  ]
}
```

Коды:

| Код | Значение |
|---|---|
| `200` | успешно |
| `201` | создано |
| `400` | неверный запрос |
| `401` | нет авторизации |
| `403` | нет прав |
| `404` | объект не найден |
| `409` | конфликт, например БИН уже зарегистрирован |
| `422` | ошибка валидации |
| `500` | ошибка backend |

## 25. Security

Обязательные требования:

- HTTPS в production;
- JWT access/refresh tokens для пользователей;
- `EPB_INTEGRATION_API_KEY` только на server-side;
- API key scopes;
- tenant isolation по `organizationId`/`bin`;
- audit log для всех действий;
- ограничение загрузки файлов;
- антивирусная проверка;
- rate limiting на login и upload;
- подпись webhooks через HMAC;
- запрет доступа заказчика к чужим объектам.

## 26. Audit log

Нужно логировать:

- регистрацию организации;
- изменение БИН и адреса;
- создание ОПО;
- изменение ОПО;
- загрузку заявки;
- загрузку заключения;
- получение уведомления;
- прочтение уведомления;
- подтверждение уведомления;
- отправку данных в Комитет;
- ошибки отправки.

Пример:

```json
{
  "id": "audit-001",
  "actorId": "customer-user-001",
  "actorRole": "customer_admin",
  "organizationBin": "123456789012",
  "action": "customer.object.created",
  "objectId": "obj-customer-001",
  "createdAt": "2026-06-18T09:00:00Z"
}
```

## 27. Smoke tests

### 27.1. Проверить backend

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

### 27.2. Создать объект заказчика через текущий Integration API

```powershell
$headers = @{ "X-API-Key" = "local-dev-integration-key" }
$body = @{
  id = "obj-customer-smoke-001"
  type = "factory"
  name = "Smoke Customer OPO"
  regionId = "7"
  regionName = "Атырауская область"
  ownerId = "bin-123456789012"
  ownerName = "ТОО Smoke Customer"
  geo = @{
    latitude = 47.116
    longitude = 51.883
  }
  riskIndex = 56
  personnelCount = 15
  hierarchy = @{
    companyId = "bin-123456789012"
    companyName = "ТОО Smoke Customer"
    productionSiteId = "site-smoke-001"
    productionSiteName = "Smoke Site"
  }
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
- `items[0].riskIndex = 56`;
- `items[0].status = yellow`.

### 27.3. Проверить объект на стороне Комитета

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
4. Убедиться, что объект заказчика виден с желтым статусом.

## 28. Минимальный план разработки платформы заказчиков

### Этап 1. Каркас

Готово, если:

- есть login/register;
- есть профиль организации;
- можно указать БИН;
- можно указать адрес и контакты.

### Этап 2. ОПО

Готово, если:

- можно создать ОПО;
- можно указать адрес и координаты;
- объект отправляется в backend;
- объект появляется в Кабинете Комитета.

### Этап 3. Оборудование

Готово, если:

- можно добавить оборудование;
- оборудование связано с ОПО;
- Комитет видит оборудование в карточке объекта.

### Этап 4. Заявки

Готово, если:

- можно создать заявку по объекту;
- можно загрузить документы;
- заявка видна заказчику;
- заявка видна Комитету.

### Этап 5. Заключения

Готово, если:

- можно загрузить заключение;
- backend запускает обработку;
- после обработки обновляется риск;
- объект меняет цвет на карте Комитета.

### Этап 6. Уведомления

Готово, если:

- Комитет создает проверку;
- backend создает уведомление заказчику;
- заказчик получает realtime-уведомление;
- заказчик подтверждает получение;
- Комитет видит подтверждение.

## 29. Что нужно доработать в общем backend

Текущий backend достаточен для MVP регистрации объекта через Integration API. Для полноценной платформы заказчиков нужно добавить:

### 29.1. Таблицы

```text
customer_organizations
customer_users
customer_objects
customer_object_addresses
customer_organization_search_index
customer_applications
customer_application_documents
customer_conclusions
customer_documents
customer_notifications
customer_notification_delivery
customer_audit_log
webhook_subscriptions
webhook_delivery_attempts
```

### 29.2. Customer API

```http
POST /api/v1/customer/auth/register
POST /api/v1/customer/auth/login
GET  /api/v1/customer/me
GET  /api/v1/customer/organization
PATCH /api/v1/customer/organization
GET  /api/v1/customer/organizations/search
GET  /api/v1/customer/organizations/by-bin/{bin}
GET  /api/v1/customer/organizations/{organizationId}/objects
GET  /api/v1/customer/objects
POST /api/v1/customer/objects
GET  /api/v1/customer/objects/{objectId}
PATCH /api/v1/customer/objects/{objectId}
POST /api/v1/customer/objects/{objectId}/equipment
GET  /api/v1/customer/objects/{objectId}/applications
POST /api/v1/customer/objects/{objectId}/applications
GET  /api/v1/customer/objects/{objectId}/conclusions
POST /api/v1/customer/objects/{objectId}/conclusions
GET  /api/v1/customer/notifications
GET  /api/v1/customer/notifications/stream
POST /api/v1/customer/notifications/{notificationId}/ack
```

### 29.3. Executor API additions

Для платформы исполнителя `C:\Users\Admin\.vscode\inspection_epb` рекомендуется добавить или разрешить следующие endpoints:

```http
GET /api/v1/executor/customers/search?query=<bin_or_name>
GET /api/v1/executor/customers/by-bin/{bin}
GET /api/v1/executor/customers/{organizationId}/objects
GET /api/v1/executor/objects/{objectId}/context
```

Эти endpoints могут быть тонкой оберткой над `customer/organizations/*`, но с executor-specific permissions и audit log.

### 29.4. Committee API additions

Комитету нужно видеть заявки и подтверждения уведомлений:

```http
GET /api/v1/supervisor/objects/{objectId}/customer-applications
GET /api/v1/supervisor/objects/{objectId}/customer-conclusions
GET /api/v1/supervisor/notifications/delivery-status
POST /api/v1/supervisor/notifications/{notificationId}/send
```

### 29.5. Realtime additions

Для заказчика:

```text
customer.notification.created
customer.notification.updated
customer.application.status_changed
customer.conclusion.parsed
customer.object.status_changed
```

Для Комитета:

```text
customer.object.submitted
customer.application.submitted
customer.conclusion.uploaded
customer.notification.acknowledged
```

## 30. Acceptance checklist

Платформа заказчиков считается совместимой, если:

- заказчик может зарегистрировать организацию с БИН;
- исполнитель может найти эту организацию по БИН через общий backend;
- исполнитель может подтянуть ОПО заказчика из общей базы;
- заказчик может добавить ОПО;
- ОПО появляется в backend;
- ОПО появляется на карте Комитета;
- заказчик может загрузить заявку по объекту;
- заказчик может загрузить заключение по объекту;
- backend может обновить `riskIndex` после заключения;
- цвет карты Комитета меняется по `riskIndex`;
- Комитет может создать уведомление о проверке;
- заказчик получает уведомление;
- заказчик подтверждает уведомление;
- Комитет видит подтверждение;
- заказчик не видит чужие объекты;
- `X-API-Key` не попадает во frontend;
- все действия пишутся в audit log.

## 31. Короткая памятка разработчику

Минимум для MVP:

```http
POST /api/v1/integrations/objects/import
POST /api/v1/integrations/equipment/import
```

Минимум для production:

```http
POST /api/v1/customer/objects
GET  /api/v1/customer/organizations/by-bin/{bin}
GET  /api/v1/customer/organizations/{organizationId}/objects
POST /api/v1/customer/objects/{objectId}/applications
POST /api/v1/customer/objects/{objectId}/conclusions
GET  /api/v1/customer/notifications/stream
POST /api/v1/customer/notifications/{notificationId}/ack
```

Критичные поля объекта для Комитета:

```text
id
name
type
regionId
regionName
ownerId
ownerName
geo.latitude
geo.longitude
riskIndex
status
isNew
isAcknowledged
```

Самое важное правило:

```text
Платформа заказчика работает с Кабинетом Комитета только через общий EPB AI Backend.
```
