from datetime import datetime, timezone

from sqlalchemy.orm import Session

from app.models import (
    Equipment,
    Inspection,
    IntegrationClient,
    Organization,
    Prescription,
    SupervisorObject,
    User,
)
from app.region_reference import sync_region_reference
from app.security import hash_password, token_hash
from app.settings import get_settings


ALL_PERMISSIONS = [
    "profile:read",
    "organizations:read",
    "users:read",
    "objects:read",
    "objects:details:read",
    "map:read",
    "supervisor:read",
    "supervisor:dashboard:read",
    "supervisor:objects:read",
    "supervisor:objects:map:read",
    "supervisor:objects:details:read",
    "supervisor:risks:read",
    "supervisor:prescriptions:read",
    "supervisor:prescriptions:status:update",
    "supervisor:inspections:create",
    "supervisor:inspections:act:upload",
    "supervisor:analytics:read",
    "supervisor:export",
    "supervisor:users:manage",
]


def iso_datetime(value: str) -> datetime:
    normalized = value.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized).astimezone(timezone.utc)


def risk_level(value: int) -> str:
    if value <= 30:
        return "green"
    if value <= 70:
        return "yellow"
    return "red"


def risk_history(object_id: str, values: list[tuple[str, int, list[str] | None]]):
    return [
        {
            "id": f"{object_id}-risk-{index + 1}",
            "objectId": object_id,
            "value": value,
            "level": risk_level(value),
            "updatedAt": updated_at,
            "reasons": reasons or [],
        }
        for index, (updated_at, value, reasons) in enumerate(values)
    ]


def seed_database(db: Session) -> None:
    settings = get_settings()
    try:
        sync_region_reference(db)

        if not settings.seed_demo_data:
            db.commit()
            return

        if db.query(User).first():
            db.commit()
            return

        if not settings.seed_admin_password:
            raise RuntimeError(
                "EPB_SEED_ADMIN_PASSWORD is required for initial demo seeding"
            )

        committee_org = Organization(
            id="committee-industrial-safety",
            name="Комитет промышленной безопасности МЧС РК",
            type="government",
        )
        organizations = [
            committee_org,
            Organization(id="org-arselor", name='АО "Qarmet"', type="industrial"),
            Organization(
                id="org-tco", name='ТОО "Тенгизшевройл"', type="industrial"
            ),
            Organization(
                id="org-astana-energy",
                name='АО "Астана-Энергия"',
                type="industrial",
            ),
        ]
        db.add_all(organizations)

        users = [
            User(
                id="user-admin",
                email=settings.seed_admin_email.lower(),
                password_hash=hash_password(settings.seed_admin_password),
                first_name="Комитет",
                last_name="Admin",
                full_name="Комитет Admin",
                role="admin",
                role_display="Администратор",
                organization_id=committee_org.id,
                organization_name=committee_org.name,
                organization_type=committee_org.type,
                region_id=None,
                permissions=ALL_PERMISSIONS,
            ),
            User(
                id="inspector-002",
                email="a.nurmagambetov@cpb.gov.kz",
                password_hash=hash_password(settings.seed_admin_password),
                first_name="Айдос",
                last_name="Нурмагамбетов",
                full_name="Айдос Нурмагамбетов",
                role="regional_inspector",
                role_display="Региональный инспектор",
                organization_id=committee_org.id,
                organization_name=committee_org.name,
                organization_type=committee_org.type,
                region_id="09",
                permissions=[
                    "profile:read",
                    "objects:read",
                    "objects:details:read",
                    "map:read",
                    "supervisor:read",
                    "supervisor:dashboard:read",
                    "supervisor:objects:read",
                    "supervisor:objects:map:read",
                    "supervisor:objects:details:read",
                    "supervisor:risks:read",
                    "supervisor:prescriptions:read",
                    "supervisor:prescriptions:status:update",
                    "supervisor:inspections:create",
                    "supervisor:inspections:act:upload",
                ],
            ),
            User(
                id="inspector-003",
                email="g.seisenova@cpb.gov.kz",
                password_hash=hash_password(settings.seed_admin_password),
                first_name="Гульмира",
                last_name="Сейсенова",
                full_name="Гульмира Сейсенова",
                role="regional_inspector",
                role_display="Региональный инспектор",
                organization_id=committee_org.id,
                organization_name=committee_org.name,
                organization_type=committee_org.type,
                region_id="06",
                permissions=[
                    "profile:read",
                    "objects:read",
                    "objects:details:read",
                    "map:read",
                    "supervisor:read",
                    "supervisor:dashboard:read",
                    "supervisor:objects:read",
                    "supervisor:objects:map:read",
                    "supervisor:objects:details:read",
                    "supervisor:risks:read",
                    "supervisor:prescriptions:read",
                    "supervisor:prescriptions:status:update",
                    "supervisor:inspections:create",
                    "supervisor:inspections:act:upload",
                ],
            ),
        ]
        db.add_all(users)

        objects = [
            SupervisorObject(
                id="obj-kaz-001",
                type="factory",
                name="Караганда Металлургия - доменный цех",
                region_id="09",
                region_name="Карагандинская область",
                owner_id="org-arselor",
                owner_name='АО "Qarmet"',
                latitude=49.8047,
                longitude=73.1094,
                risk_index=84,
                status="red",
                created_at=iso_datetime("2026-04-08T09:30:00+05:00"),
                updated_at=iso_datetime("2026-04-08T09:30:00+05:00"),
                personnel_count=612,
                last_inspection_date="2026-03-18",
                is_new=True,
                is_acknowledged=False,
                hierarchy={
                    "companyId": "org-arselor",
                    "companyName": 'АО "Qarmet"',
                    "productionSiteId": "site-temirtau",
                    "productionSiteName": "Темиртауская производственная площадка",
                    "workshopId": "shop-blast-furnace",
                    "workshopName": "Доменный цех N2",
                    "equipmentId": "eq-valve-01",
                    "equipmentName": "Предохранительный клапан PSV-42",
                },
                declaration={
                    "id": "decl-kaz-001",
                    "status": "approved",
                    "submittedAt": "2026-02-12T10:15:00+05:00",
                    "approvedAt": "2026-02-20T16:40:00+05:00",
                    "sourceDocumentId": "doc-decl-kaz-001",
                },
                risk_history=risk_history(
                    "obj-kaz-001",
                    [
                        ("2026-02-01T09:00:00+05:00", 58, ["Плановое наблюдение"]),
                        ("2026-03-01T09:00:00+05:00", 72, ["Повторное замечание"]),
                        ("2026-04-01T09:00:00+05:00", 84, ["Просрочка предписания"]),
                    ],
                ),
            ),
            SupervisorObject(
                id="obj-aty-002",
                type="field",
                name="Тенгиз - резервуарный парк RVS-5000",
                region_id="06",
                region_name="Атырауская область",
                owner_id="org-tco",
                owner_name='ТОО "Тенгизшевройл"',
                latitude=46.1553,
                longitude=53.3829,
                risk_index=67,
                status="yellow",
                created_at=iso_datetime("2026-04-18T13:20:00+05:00"),
                updated_at=iso_datetime("2026-04-18T13:20:00+05:00"),
                personnel_count=245,
                last_inspection_date="2026-04-02",
                is_new=False,
                is_acknowledged=True,
                hierarchy={
                    "companyId": "org-tco",
                    "companyName": 'ТОО "Тенгизшевройл"',
                    "productionSiteId": "site-tengiz",
                    "productionSiteName": "Тенгизская площадка",
                    "workshopId": "shop-tank-farm",
                    "workshopName": "Резервуарный парк",
                    "equipmentId": "eq-rvs-17",
                    "equipmentName": "Резервуар RVS-5000 N17",
                },
                declaration={
                    "id": "decl-aty-002",
                    "status": "submitted",
                    "submittedAt": "2026-04-11T11:00:00+05:00",
                    "sourceDocumentId": "doc-decl-aty-002",
                },
                risk_history=risk_history(
                    "obj-aty-002",
                    [
                        ("2026-02-01T09:00:00+05:00", 41, None),
                        ("2026-03-01T09:00:00+05:00", 55, None),
                        ("2026-04-01T09:00:00+05:00", 67, None),
                    ],
                ),
            ),
            SupervisorObject(
                id="obj-ast-003",
                type="equipment",
                name="Астана ТЭЦ - паровой котел ПК-12",
                region_id="01",
                region_name="Астана",
                owner_id="org-astana-energy",
                owner_name='АО "Астана-Энергия"',
                latitude=51.1438,
                longitude=71.5079,
                risk_index=24,
                status="green",
                created_at=iso_datetime("2026-05-03T08:10:00+05:00"),
                updated_at=iso_datetime("2026-05-03T08:10:00+05:00"),
                personnel_count=138,
                last_inspection_date="2026-04-28",
                is_new=False,
                is_acknowledged=True,
                hierarchy={
                    "companyId": "org-astana-energy",
                    "companyName": 'АО "Астана-Энергия"',
                    "productionSiteId": "site-astana-tec",
                    "productionSiteName": "ТЭЦ-2",
                    "workshopId": "shop-boiler",
                    "workshopName": "Котельный цех",
                    "equipmentId": "eq-boiler-12",
                    "equipmentName": "Паровой котел ПК-12",
                },
                declaration={
                    "id": "decl-ast-003",
                    "status": "approved",
                    "submittedAt": "2026-03-04T09:15:00+05:00",
                    "approvedAt": "2026-03-12T17:10:00+05:00",
                    "sourceDocumentId": "doc-decl-ast-003",
                },
                risk_history=risk_history(
                    "obj-ast-003",
                    [
                        ("2026-02-01T09:00:00+05:00", 32, None),
                        ("2026-03-01T09:00:00+05:00", 29, None),
                        ("2026-04-01T09:00:00+05:00", 24, None),
                    ],
                ),
            ),
        ]
        db.add_all(objects)
        db.flush()

        db.add_all(
            [
                Equipment(
                    id="eq-valve-01",
                    object_id="obj-kaz-001",
                    name="Предохранительный клапан PSV-42",
                    type="Запорная арматура",
                    criticality="critical",
                    risk_index=91,
                    technical_state="Документы поверки просрочены, есть следы коррозии",
                ),
                Equipment(
                    id="eq-boiler-01",
                    object_id="obj-kaz-001",
                    name="Котел-утилизатор KU-7",
                    type="Котел",
                    criticality="high",
                    risk_index=78,
                    technical_state="Повышенная температура стенки",
                ),
                Equipment(
                    id="eq-rvs-17",
                    object_id="obj-aty-002",
                    name="Резервуар RVS-5000 N17",
                    type="Резервуар",
                    criticality="high",
                    risk_index=69,
                    technical_state="Требуется контроль толщины стенки",
                ),
                Equipment(
                    id="eq-pump-04",
                    object_id="obj-aty-002",
                    name="Насосная группа NG-04",
                    type="Насос",
                    criticality="medium",
                    risk_index=48,
                    technical_state="Работает в допустимых параметрах",
                ),
                Equipment(
                    id="eq-boiler-12",
                    object_id="obj-ast-003",
                    name="Паровой котел ПК-12",
                    type="Котел",
                    criticality="high",
                    risk_index=26,
                    technical_state="Состояние удовлетворительное",
                ),
            ]
        )

        prescriptions = [
            Prescription(
                id="presc-2026-0001",
                number="PRESC-2026-0001",
                title="Overdue inspection and wall thickness deviation",
                type="inspection_control",
                severity="critical",
                object_id="obj-kaz-001",
                object_name="Караганда Металлургия - доменный цех",
                organization_id="org-arselor",
                organization_name='АО "Qarmet"',
                region_id="09",
                region_name="Карагандинская область",
                description=(
                    "Устранить просрочку инспекционной проверки, подтвердить "
                    "толщинометрию и поверку PSV-42."
                ),
                deadline="2026-05-20",
                status="overdue",
                deadline_status="overdue",
                assigned_to_id="user-admin",
                assigned_to_name="Комитет Admin",
                reported_by_id="inspector-002",
                reported_by_name="Айдос Нурмагамбетов",
                escalated_to_central=True,
                escalated_at="2026-05-21T09:00:00+05:00",
                history=[
                    {
                        "id": "hist-presc-1",
                        "authorId": "inspector-002",
                        "authorName": "Айдос Нурмагамбетов",
                        "action": "created",
                        "comment": "Создано по результатам анализа RiskIndex > 70.",
                        "createdAt": "2026-05-05T10:00:00+05:00",
                        "nextStatus": "created",
                    },
                    {
                        "id": "hist-presc-2",
                        "authorId": "system",
                        "authorName": "ELMA SLA",
                        "action": "sla_overdue",
                        "comment": "Срок устранения нарушен, выполнена эскалация.",
                        "createdAt": "2026-05-21T09:00:00+05:00",
                        "previousStatus": "in_progress",
                        "nextStatus": "overdue",
                    },
                ],
                created_at=iso_datetime("2026-05-05T10:00:00+05:00"),
                updated_at=iso_datetime("2026-05-21T09:00:00+05:00"),
            ),
            Prescription(
                id="presc-2026-0002",
                number="PRESC-2026-0002",
                title="Safety valve documentation required",
                type="document_control",
                severity="high",
                object_id="obj-aty-002",
                object_name="Тенгиз - резервуарный парк RVS-5000",
                organization_id="org-tco",
                organization_name='ТОО "Тенгизшевройл"',
                region_id="06",
                region_name="Атырауская область",
                description=(
                    "Предоставить актуальные документы по диагностике резервуара "
                    "и насосной группы."
                ),
                deadline="2026-06-12",
                status="in_progress",
                deadline_status="due_soon",
                assigned_to_id="inspector-003",
                assigned_to_name="Гульмира Сейсенова",
                reported_by_id="user-admin",
                reported_by_name="Комитет Admin",
                escalated_to_central=False,
                history=[
                    {
                        "id": "hist-presc-3",
                        "authorId": "user-admin",
                        "authorName": "Комитет Admin",
                        "action": "created",
                        "comment": "Создано после проверки декларации.",
                        "createdAt": "2026-05-24T15:30:00+05:00",
                        "nextStatus": "created",
                    },
                    {
                        "id": "hist-presc-4",
                        "authorId": "inspector-003",
                        "authorName": "Гульмира Сейсенова",
                        "action": "status_changed",
                        "comment": "Владелец объекта готовит документы.",
                        "createdAt": "2026-05-27T11:10:00+05:00",
                        "previousStatus": "created",
                        "nextStatus": "in_progress",
                    },
                ],
                created_at=iso_datetime("2026-05-24T15:30:00+05:00"),
                updated_at=iso_datetime("2026-05-27T11:10:00+05:00"),
            ),
        ]
        db.add_all(prescriptions)

        db.add_all(
            [
                Inspection(
                    id="insp-2026-0001",
                    object_id="obj-kaz-001",
                    object_name="Караганда Металлургия - доменный цех",
                    region_id="09",
                    region_name="Карагандинская область",
                    object_owner_id="org-arselor",
                    object_owner_name='АО "Qarmet"',
                    risk_index=84,
                    priority="critical",
                    inspector_id="user-admin",
                    inspector_name="Комитет Admin",
                    planned_date="2026-06-04",
                    scheduled_end="2026-06-06",
                    status="planned",
                    trigger="risk_index",
                    localized_target={
                        "type": "equipment",
                        "id": "eq-valve-01",
                        "name": "Предохранительный клапан PSV-42",
                    },
                    prescription_id="presc-2026-0001",
                    prescription_title="Overdue inspection and wall thickness deviation",
                    prescription_status="overdue",
                    notification_status="sent",
                    created_at=iso_datetime("2026-05-26T12:00:00+05:00"),
                    updated_at=iso_datetime("2026-05-26T12:00:00+05:00"),
                ),
                Inspection(
                    id="insp-2026-0002",
                    object_id="obj-aty-002",
                    object_name="Тенгиз - резервуарный парк RVS-5000",
                    region_id="06",
                    region_name="Атырауская область",
                    object_owner_id="org-tco",
                    object_owner_name='ТОО "Тенгизшевройл"',
                    risk_index=67,
                    priority="high",
                    inspector_id="inspector-003",
                    inspector_name="Гульмира Сейсенова",
                    planned_date="2026-06-10",
                    scheduled_end="2026-06-11",
                    status="assigned",
                    trigger="overdue_prescription",
                    prescription_id="presc-2026-0002",
                    prescription_title="Safety valve documentation required",
                    prescription_status="in_progress",
                    notification_status="pending",
                    created_at=iso_datetime("2026-05-28T12:00:00+05:00"),
                    updated_at=iso_datetime("2026-05-28T12:00:00+05:00"),
                ),
            ]
        )

        if settings.integration_api_key:
            db.add(
                IntegrationClient(
                    id="integration-local",
                    name="Local integration client",
                    api_key_hash=token_hash(settings.integration_api_key),
                    scopes=["objects:import", "prescriptions:import", "inspections:import"],
                )
            )

        db.commit()
    finally:
        db.close()
