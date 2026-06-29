import shutil
from datetime import timedelta
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import ensure_region_access, get_current_user
from app.models import (
    Act,
    CustomerDocument,
    CustomerNotification,
    CustomerOrganization,
    Equipment,
    Inspection,
    Organization,
    Prescription,
    SupervisorObject,
    User,
)
from app.realtime import broker
from app.security import create_object_id, utcnow
from app.serializers import (
    isoformat,
    now_iso,
    risk_level,
    serialize_act,
    serialize_equipment,
    serialize_inspection,
    serialize_inspector,
    serialize_object,
    serialize_prescription,
    serialize_risk,
)
from app.settings import get_settings


router = APIRouter(prefix="/supervisor", tags=["Supervisor"])


HAZARD_INDUSTRY_LABELS = {
    "mining_geology": "Горная и геологоразведочная работа",
    "oil_gas": "Нефтяная и газовая отрасль",
    "chemical": "Химическая отрасль",
    "metallurgy": "Металлургическая отрасль",
    "explosive": "Взрывные работы и другие опасные производственные процессы",
}

HAZARD_INDUSTRY_SECTORS = {
    "mining_geology": "mining",
    "oil_gas": "oilGas",
    "chemical": "chemical",
    "metallurgy": "metallurgy",
    "explosive": "explosive",
}

CUSTOMER_STATUS_TO_SUPERVISOR_STATUS = {
    "verified": "normal",
    "filled": "attention",
    "pending_verification": "attention",
    "draft": "attention",
    "rejected": "critical",
}


class GeoPointPayload(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class UpdateObjectPayload(BaseModel):
    name: str | None = None
    type: str | None = None
    regionId: str | int | None = None
    ownerId: str | None = None
    status: str | None = None
    riskIndex: int | None = Field(default=None, ge=0, le=100)
    personnelCount: int | None = Field(default=None, ge=0)
    lastInspectionDate: str | None = None
    geo: GeoPointPayload | None = None
    declaration: dict[str, Any] | None = None
    hierarchy: dict[str, Any] | None = None
    equipment: list[dict[str, Any]] | None = None
    riskHistory: list[dict[str, Any]] | None = None
    riskReasons: list[str] | None = None
    isAcknowledged: bool | None = None


class CreateOrganizationNotificationPayload(BaseModel):
    type: str = "document_request"
    title: str = Field(min_length=3)
    text: str = Field(min_length=3)
    dueDate: str | None = None
    priority: str = "normal"
    objectId: str | None = None
    equipmentId: str | None = None
    requiredDocumentType: str | None = None


def customer_notification_payload(item: CustomerNotification) -> dict[str, Any]:
    return {
        "id": item.id,
        "organizationId": item.organization_id,
        "objectId": item.object_id,
        "equipmentId": item.equipment_id,
        "number": item.number,
        "sender": item.sender,
        "type": item.type,
        "title": item.title,
        "text": item.text,
        "dueDate": item.due_date,
        "priority": item.priority,
        "status": item.status,
        "assignedToId": item.assigned_to_id,
        "assignedToName": item.assigned_to_name,
        "attachments": item.attachments or [],
        "response": item.response,
        "history": item.history or [],
        "createdAt": isoformat(item.created_at),
        "updatedAt": isoformat(item.updated_at),
        "acknowledgedAt": item.acknowledged_at,
    }


def customer_document_payload(db: Session, item: CustomerDocument) -> dict[str, Any]:
    customer_org = db.get(CustomerOrganization, item.organization_id)
    obj = db.get(SupervisorObject, item.object_id) if item.object_id else None
    file_name = readable_file_name(item.file_name)
    return {
        "id": item.id,
        "organizationId": item.organization_id,
        "organizationName": customer_org.name if customer_org else item.organization_id,
        "organizationBin": customer_org.bin if customer_org else None,
        "objectId": item.object_id,
        "objectName": obj.name if obj else None,
        "regionId": obj.region_id if obj else None,
        "regionName": obj.region_name if obj else None,
        "equipmentId": item.equipment_id,
        "applicationId": item.application_id,
        "documentType": item.document_type,
        "fileName": file_name,
        "mimeType": item.mime_type,
        "size": item.size,
        "url": inline_document_url(item.url, file_name),
        "hash": item.hash,
        "status": item.status,
        "parseStatus": item.parse_status,
        "uploadedById": item.uploaded_by_id,
        "uploadedByName": item.uploaded_by_name,
        "comments": item.comments or [],
        "versions": item.versions or [],
        "uploadedAt": isoformat(item.uploaded_at),
    }


def readable_file_name(value: str) -> str:
    for encoding in ("latin1", "cp1251"):
        try:
            decoded = value.encode(encoding).decode("utf-8")
        except (UnicodeEncodeError, UnicodeDecodeError):
            continue
        if decoded and decoded != value and "�" not in decoded:
            return decoded
    return value


def inline_document_url(url: str, file_name: str) -> str:
    if not url:
        return url
    parsed = urlsplit(url)
    if "/uploads/" not in parsed.path or Path(parsed.path).suffix:
        return url
    separator = "" if url.endswith("/") else "/"
    return f"{url}{separator}{quote(file_name)}"


def customer_document_is_visible(db: Session, user: User, item: CustomerDocument) -> bool:
    if user.role in {"admin", "central_office", "supervisor"}:
        return True

    if item.object_id:
        obj = db.get(SupervisorObject, item.object_id)
        if obj and user.region_id:
            return str(obj.region_id) == str(user.region_id)

    customer_org = db.get(CustomerOrganization, item.organization_id)
    return bool(customer_org and customer_organization_is_visible(user, customer_org))


class EquipmentPayload(BaseModel):
    id: str | None = None
    name: str
    type: str | None = None
    criticality: str | None = None
    riskIndex: int | None = Field(default=None, ge=0, le=100)
    technicalState: str | None = None


class UpdatePrescriptionStatusPayload(BaseModel):
    status: str
    comment: str | None = None


class LocalizedTargetPayload(BaseModel):
    type: str
    id: str
    name: str


class CreateInspectionPayload(BaseModel):
    objectId: str
    inspectorId: str | None = None
    plannedDate: str
    trigger: str
    prescriptionId: str | None = None
    localizedTarget: LocalizedTargetPayload | None = None


class AiQuestionPayload(BaseModel):
    question: str


def scoped_objects_query(user: User) -> Select[tuple[SupervisorObject]]:
    query = select(SupervisorObject)
    if user.role == "regional_inspector" and user.region_id:
        query = query.where(SupervisorObject.region_id == str(user.region_id))
    elif user.role == "state_inspector" and user.region_id:
        query = query.where(SupervisorObject.region_id == str(user.region_id))
    return query


def scoped_prescriptions_query(user: User) -> Select[tuple[Prescription]]:
    query = select(Prescription)
    if user.role == "regional_inspector" and user.region_id:
        query = query.where(Prescription.region_id == str(user.region_id))
    elif user.role == "state_inspector" and user.region_id:
        query = query.where(Prescription.region_id == str(user.region_id))
    return query


def scoped_inspections_query(user: User) -> Select[tuple[Inspection]]:
    query = select(Inspection)
    if user.role == "regional_inspector" and user.region_id:
        query = query.where(Inspection.region_id == str(user.region_id))
    elif user.role == "state_inspector":
        query = query.where(Inspection.inspector_id == user.id)
    return query


def apply_object_filters(
    query: Select[tuple[SupervisorObject]],
    region_id: str | int | None,
    owner_id: str | None,
    object_type: str | None,
    risk_level_filter: str | None,
    search: str | None,
) -> Select[tuple[SupervisorObject]]:
    if region_id is not None:
        query = query.where(SupervisorObject.region_id == str(region_id))
    if owner_id:
        query = query.where(SupervisorObject.owner_id == owner_id)
    if object_type:
        query = query.where(SupervisorObject.type == object_type)
    if risk_level_filter:
        query = query.where(SupervisorObject.status == risk_level_filter)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            or_(
                SupervisorObject.name.ilike(like),
                SupervisorObject.owner_name.ilike(like),
                SupervisorObject.region_name.ilike(like),
            )
        )
    return query


def apply_prescription_filters(
    query: Select[tuple[Prescription]],
    region_id: str | int | None,
    organization_id: str | None,
    object_id: str | None,
    prescription_status: str | None,
    deadline_status: str | None,
    search: str | None,
) -> Select[tuple[Prescription]]:
    if region_id is not None:
        query = query.where(Prescription.region_id == str(region_id))
    if organization_id:
        query = query.where(Prescription.organization_id == organization_id)
    if object_id:
        query = query.where(Prescription.object_id == object_id)
    if prescription_status:
        query = query.where(Prescription.status == prescription_status)
    if deadline_status:
        query = query.where(Prescription.deadline_status == deadline_status)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            or_(
                Prescription.number.ilike(like),
                Prescription.title.ilike(like),
                Prescription.organization_name.ilike(like),
                Prescription.object_name.ilike(like),
            )
        )
    return query


def apply_inspection_filters(
    query: Select[tuple[Inspection]],
    region_id: str | int | None,
    object_id: str | None,
    prescription_id: str | None,
    trigger: str | None,
    inspection_status: str | None,
    date_from: str | None,
    date_to: str | None,
    search: str | None,
) -> Select[tuple[Inspection]]:
    if region_id is not None:
        query = query.where(Inspection.region_id == str(region_id))
    if object_id:
        query = query.where(Inspection.object_id == object_id)
    if prescription_id:
        query = query.where(Inspection.prescription_id == prescription_id)
    if trigger:
        query = query.where(Inspection.trigger == trigger)
    if inspection_status:
        query = query.where(Inspection.status == inspection_status)
    if date_from:
        query = query.where(Inspection.planned_date >= date_from)
    if date_to:
        query = query.where(Inspection.planned_date <= date_to)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            or_(
                Inspection.object_name.ilike(like),
                Inspection.object_owner_name.ilike(like),
                Inspection.inspector_name.ilike(like),
            )
        )
    return query


def get_object_or_404(db: Session, user: User, object_id: str) -> SupervisorObject:
    obj = db.get(SupervisorObject, object_id)
    if not obj:
        raise HTTPException(status_code=404, detail="Object not found")
    ensure_region_access(user, obj.region_id)
    return obj


def object_with_relations(db: Session, obj: SupervisorObject) -> dict[str, Any]:
    equipment = db.scalars(select(Equipment).where(Equipment.object_id == obj.id)).all()
    inspections = db.scalars(
        select(Inspection).where(Inspection.object_id == obj.id)
    ).all()
    prescriptions = db.scalars(
        select(Prescription).where(Prescription.object_id == obj.id)
    ).all()
    return serialize_object(obj, equipment, inspections, prescriptions)


def visible_organizations_query(db: Session, user: User) -> Select[tuple[Organization]]:
    query = select(Organization)
    if user.role in {"admin", "central_office", "supervisor"}:
        return query

    owner_ids = db.scalars(
        scoped_objects_query(user).with_only_columns(SupervisorObject.owner_id).distinct()
    ).all()
    if not owner_ids:
        return query.where(Organization.id == "__none__")
    return query.where(Organization.id.in_(owner_ids))


def customer_organization_is_visible(user: User, customer_org: CustomerOrganization) -> bool:
    if user.role in {"admin", "central_office", "supervisor"}:
        return True

    if user.role in {"regional_inspector", "state_inspector"} and user.region_id:
        region_id, _ = customer_region(customer_org)
        return str(region_id or "") == str(user.region_id)

    return False


def organization_from_customer(customer_org: CustomerOrganization) -> Organization:
    return Organization(
        id=customer_org.id,
        name=customer_org.name,
        type="industrial",
    )


def customer_region(customer_org: CustomerOrganization | None) -> tuple[str | None, str | None]:
    address = customer_org.legal_address if customer_org else {}
    address = address or {}
    return (
        address.get("regionId") or address.get("region_id"),
        address.get("regionName") or address.get("region_name") or address.get("region"),
    )


def organization_sector(objects: list[SupervisorObject], customer_org: CustomerOrganization | None) -> tuple[str, str]:
    for obj in objects:
        hierarchy = obj.hierarchy or {}
        hazard_industry = hierarchy.get("hazardIndustry")
        if hazard_industry:
            value = HAZARD_INDUSTRY_SECTORS.get(hazard_industry, str(hazard_industry))
            label = HAZARD_INDUSTRY_LABELS.get(hazard_industry, str(hazard_industry))
            return value, label

    if customer_org and customer_org.industry:
        return customer_org.industry, customer_org.industry

    if objects:
        return objects[0].type, objects[0].type

    return "unknown", "Не указано"


def organization_status(
    objects: list[SupervisorObject], customer_org: CustomerOrganization | None
) -> str:
    customer_status = (customer_org.status if customer_org else None) or ""
    if CUSTOMER_STATUS_TO_SUPERVISOR_STATUS.get(customer_status) == "critical":
        return "critical"

    if any(risk_level(item.risk_index) == "red" for item in objects):
        return "critical"

    has_attention_object = any(
        risk_level(item.risk_index) == "yellow" or (item.is_new and not item.is_acknowledged)
        for item in objects
    )
    if has_attention_object:
        return "attention"

    return CUSTOMER_STATUS_TO_SUPERVISOR_STATUS.get(customer_status, "normal")


def format_contact(customer_org: CustomerOrganization | None) -> str:
    if not customer_org:
        return ""

    parts = [
        customer_org.contact_person,
        customer_org.contact_phone,
        customer_org.contact_email,
    ]
    return ", ".join(str(item) for item in parts if item)


def organization_payload(
    db: Session,
    user: User,
    organization: Organization,
    include_objects: bool = False,
) -> dict[str, Any]:
    objects = db.scalars(
        scoped_objects_query(user)
        .where(SupervisorObject.owner_id == organization.id)
        .order_by(SupervisorObject.updated_at.desc())
    ).all()
    customer_org = db.get(CustomerOrganization, organization.id)

    object_ids = [item.id for item in objects]
    inspections_count = (
        db.scalar(select(func.count(Inspection.id)).where(Inspection.object_id.in_(object_ids)))
        if object_ids
        else 0
    )

    legal_address = customer_org.legal_address if customer_org else {}
    legal_address = legal_address or {}
    region_id, region_name = customer_region(customer_org)
    if objects:
        region_id = region_id or objects[0].region_id
        region_name = region_name or objects[0].region_name

    sector, sector_name = organization_sector(objects, customer_org)
    updated_candidates = [
        item
        for item in [
            customer_org.updated_at if customer_org else None,
            *(obj.updated_at for obj in objects),
        ]
        if item is not None
    ]
    updated_at = max(updated_candidates) if updated_candidates else None
    address = (
        legal_address.get("fullAddress")
        or legal_address.get("address")
        or legal_address.get("regionName")
        or (objects[0].region_name if objects else "")
    )

    payload: dict[str, Any] = {
        "id": organization.id,
        "bin": customer_org.bin if customer_org else None,
        "name": customer_org.name if customer_org else organization.name,
        "type": organization.type,
        "region": str(region_id or "unknown"),
        "regionName": region_name or str(region_id or "Не указано"),
        "sector": sector,
        "sectorName": sector_name,
        "status": organization_status(objects, customer_org),
        "inspections": int(inspections_count or 0),
        "objectCount": len(objects),
        "updatedAt": isoformat(updated_at) or "",
        "address": address,
        "contact": format_contact(customer_org),
    }
    if include_objects:
        payload["objects"] = [object_with_relations(db, item) for item in objects]
    return payload


def apply_organization_filters(
    organizations: list[dict[str, Any]],
    search: str | None,
    region_id: str | int | None,
    sector: str | None,
    status_filter: str | None,
) -> list[dict[str, Any]]:
    filtered = organizations
    if search:
        normalized = search.strip().lower()
        filtered = [
            item
            for item in filtered
            if normalized
            in " ".join(
                str(value or "")
                for value in [
                    item.get("id"),
                    item.get("bin"),
                    item.get("name"),
                    item.get("regionName"),
                    item.get("sectorName"),
                    item.get("address"),
                    item.get("contact"),
                ]
            ).lower()
        ]
    if region_id is not None:
        filtered = [item for item in filtered if str(item.get("region")) == str(region_id)]
    if sector:
        filtered = [item for item in filtered if item.get("sector") == sector]
    if status_filter:
        filtered = [item for item in filtered if item.get("status") == status_filter]
    return filtered


def dashboard_payload(db: Session, user: User) -> dict[str, Any]:
    objects = db.scalars(scoped_objects_query(user)).all()
    prescriptions = db.scalars(scoped_prescriptions_query(user)).all()
    inspections = db.scalars(scoped_inspections_query(user)).all()

    counters = {
        "totalObjects": len(objects),
        "greenObjects": sum(1 for item in objects if risk_level(item.risk_index) == "green"),
        "yellowObjects": sum(1 for item in objects if risk_level(item.risk_index) == "yellow"),
        "redObjects": sum(1 for item in objects if risk_level(item.risk_index) == "red"),
        "activeInspections": sum(
            1
            for item in inspections
            if item.status in {"planned", "assigned", "in_progress"}
        ),
        "activePrescriptions": sum(
            1
            for item in prescriptions
            if item.status in {"created", "in_progress", "overdue"}
        ),
        "overduePrescriptions": sum(
            1 for item in prescriptions if serialize_prescription(item)["isOverdue"]
        ),
        "newUnprocessedObjects": sum(
            1 for item in objects if item.is_new and not item.is_acknowledged
        ),
    }
    attention_objects = [
        object_with_relations(db, item)
        for item in objects
        if risk_level(item.risk_index) == "red" or item.is_new
    ]
    attention_prescriptions = [
        serialize_prescription(item)
        for item in prescriptions
        if serialize_prescription(item)["isOverdue"]
        or serialize_prescription(item)["isDueSoon"]
    ]
    return {
        "counters": counters,
        "objectsRequiringAttention": attention_objects,
        "prescriptionsRequiringAttention": attention_prescriptions,
        "serverTime": now_iso(),
    }


def sync_object_status(obj: SupervisorObject) -> None:
    obj.status = risk_level(obj.risk_index)


@router.get("/dashboard")
def dashboard(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    return dashboard_payload(db, user)


@router.get("/organizations")
def get_organizations(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    search: str | None = None,
    region_id: str | int | None = None,
    sector: str | None = None,
    status: str | None = None,
):
    organizations = db.scalars(
        visible_organizations_query(db, user).order_by(Organization.name.asc())
    ).all()
    payloads_by_id = {
        item.id: organization_payload(db, user, item) for item in organizations
    }

    customer_organizations = db.scalars(
        select(CustomerOrganization).order_by(CustomerOrganization.name.asc())
    ).all()
    for customer_org in customer_organizations:
        if customer_org.id in payloads_by_id:
            continue
        if not customer_organization_is_visible(user, customer_org):
            continue

        payloads_by_id[customer_org.id] = organization_payload(
            db,
            user,
            organization_from_customer(customer_org),
        )

    payloads = sorted(
        payloads_by_id.values(),
        key=lambda item: str(item.get("name") or "").lower(),
    )
    payloads = apply_organization_filters(payloads, search, region_id, sector, status)
    return {"items": payloads, "total": len(payloads)}


@router.get("/organizations/{organization_id}")
def get_organization_details(
    organization_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    organization = db.get(Organization, organization_id)
    customer_org = db.get(CustomerOrganization, organization_id)
    if not organization and customer_org:
        organization = organization_from_customer(customer_org)
    if not organization:
        raise HTTPException(status_code=404, detail="Organization not found")

    visible = db.scalar(
        visible_organizations_query(db, user).where(Organization.id == organization_id)
    )
    visible_customer_org = (
        customer_org is not None and customer_organization_is_visible(user, customer_org)
    )
    if not visible and not visible_customer_org:
        raise HTTPException(status_code=404, detail="Organization not found")

    return organization_payload(db, user, organization, include_objects=True)


@router.post("/organizations/{organization_id}/notifications", status_code=status.HTTP_201_CREATED)
async def create_organization_notification(
    organization_id: str,
    payload: CreateOrganizationNotificationPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    organization = db.get(Organization, organization_id)
    customer_org = db.get(CustomerOrganization, organization_id)
    if not organization and customer_org:
        organization = organization_from_customer(customer_org)
    if not organization:
        raise HTTPException(status_code=404, detail="Organization not found")

    visible = db.scalar(
        visible_organizations_query(db, user).where(Organization.id == organization_id)
    )
    visible_customer_org = (
        customer_org is not None and customer_organization_is_visible(user, customer_org)
    )
    if not visible and not visible_customer_org:
        raise HTTPException(status_code=404, detail="Organization not found")
    if not customer_org:
        raise HTTPException(
            status_code=422,
            detail="Organization has no connected customer cabinet",
        )

    if payload.objectId:
        obj = db.get(SupervisorObject, payload.objectId)
        if not obj or obj.owner_id != organization_id:
            raise HTTPException(status_code=422, detail="objectId does not belong to organization")
        ensure_region_access(user, obj.region_id)

    notification_id = create_object_id("notif-customer")
    created_at = now_iso()
    item = CustomerNotification(
        id=notification_id,
        organization_id=customer_org.id,
        object_id=payload.objectId,
        equipment_id=payload.equipmentId,
        number=f"CN-{utcnow().strftime('%Y%m%d')}-{notification_id[-6:].upper()}",
        type=payload.type,
        title=payload.title.strip(),
        text=payload.text.strip(),
        due_date=payload.dueDate,
        priority=payload.priority,
        status="new",
        attachments=[
            {
                "type": "required_document",
                "documentType": payload.requiredDocumentType,
                "required": True,
            }
        ]
        if payload.requiredDocumentType
        else [],
        history=[
            {
                "id": create_object_id("hist"),
                "action": "sent_by_committee",
                "authorId": user.id,
                "authorName": user.full_name,
                "createdAt": created_at,
                "comment": payload.text.strip(),
                "requiredDocumentType": payload.requiredDocumentType,
            }
        ],
    )
    db.add(item)
    db.commit()
    response = customer_notification_payload(item)
    await broker.publish(
        "customer.notification.created",
        {"serverTime": now_iso(), "notification": response},
    )
    return response


@router.get("/customer-documents")
def get_customer_documents(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    organization_id: str | None = None,
    object_id: str | None = None,
    search: str | None = None,
):
    query = select(CustomerDocument).where(CustomerDocument.status == "accepted_by_customer")
    if organization_id:
        query = query.where(CustomerDocument.organization_id == organization_id)
    if object_id:
        query = query.where(CustomerDocument.object_id == object_id)
    if search:
        like = f"%{search.strip()}%"
        query = query.where(
            or_(
                CustomerDocument.file_name.ilike(like),
                CustomerDocument.document_type.ilike(like),
                CustomerDocument.uploaded_by_name.ilike(like),
            )
        )

    rows = db.scalars(query.order_by(CustomerDocument.uploaded_at.desc())).all()
    visible_rows = [item for item in rows if customer_document_is_visible(db, user, item)]
    return {
        "items": [customer_document_payload(db, item) for item in visible_rows],
        "total": len(visible_rows),
    }


@router.get("/objects")
def get_objects(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region_id: str | int | None = None,
    owner_id: str | None = None,
    type: str | None = None,
    risk_level: str | None = None,
    search: str | None = None,
    sort: str | None = Query(default=None),
    order: str = Query(default="asc", pattern="^(asc|desc)$"),
):
    query = apply_object_filters(
        scoped_objects_query(user), region_id, owner_id, type, risk_level, search
    )
    if sort:
        sort_map = {
            "name": SupervisorObject.name,
            "riskIndex": SupervisorObject.risk_index,
            "personnelCount": SupervisorObject.personnel_count,
            "createdAt": SupervisorObject.created_at,
        }
        column = sort_map.get(sort)
        if column is not None:
            query = query.order_by(column.desc() if order == "desc" else column.asc())
    else:
        query = query.order_by(SupervisorObject.risk_index.desc())

    items = db.scalars(query).all()
    return {
        "items": [object_with_relations(db, item) for item in items],
        "total": len(items),
    }


@router.get("/objects/map")
def get_map_objects(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region_id: str | int | None = None,
    owner_id: str | None = None,
    type: str | None = None,
    risk_level: str | None = None,
    search: str | None = None,
):
    query = apply_object_filters(
        scoped_objects_query(user), region_id, owner_id, type, risk_level, search
    )
    objects = db.scalars(query).all()
    return {"objects": [object_with_relations(db, item) for item in objects]}


@router.get("/objects/{object_id}")
def get_object_details(
    object_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    return object_with_relations(db, obj)


@router.patch("/objects/{object_id}")
async def update_object(
    object_id: str,
    payload: UpdateObjectPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    data = payload.model_dump(exclude_unset=True)

    if "name" in data and data["name"] is not None:
        obj.name = data["name"]
    if "type" in data and data["type"] is not None:
        obj.type = data["type"]
    if "regionId" in data and data["regionId"] is not None:
        ensure_region_access(user, str(data["regionId"]))
        obj.region_id = str(data["regionId"])
    if "ownerId" in data and data["ownerId"] is not None:
        obj.owner_id = data["ownerId"]
    if "personnelCount" in data and data["personnelCount"] is not None:
        obj.personnel_count = data["personnelCount"]
    if "lastInspectionDate" in data:
        obj.last_inspection_date = data["lastInspectionDate"]
    if "geo" in data and data["geo"] is not None:
        obj.latitude = data["geo"]["latitude"]
        obj.longitude = data["geo"]["longitude"]
    if "declaration" in data and data["declaration"] is not None:
        obj.declaration = {**(obj.declaration or {}), **data["declaration"]}
    if "hierarchy" in data and data["hierarchy"] is not None:
        obj.hierarchy = {**(obj.hierarchy or {}), **data["hierarchy"]}
    if "riskHistory" in data and data["riskHistory"] is not None:
        obj.risk_history = data["riskHistory"]
    if "isAcknowledged" in data and data["isAcknowledged"] is not None:
        obj.is_acknowledged = data["isAcknowledged"]
        if data["isAcknowledged"]:
            obj.is_new = False
    if "riskIndex" in data and data["riskIndex"] is not None:
        obj.risk_index = data["riskIndex"]
        obj.risk_history = [
            *(obj.risk_history or []),
            {
                "id": create_object_id(f"{obj.id}-risk"),
                "objectId": obj.id,
                "value": obj.risk_index,
                "level": risk_level(obj.risk_index),
                "updatedAt": now_iso(),
                "reasons": data.get("riskReasons") or ["Ручное обновление RiskIndex"],
            },
        ]
    if "equipment" in data and data["equipment"] is not None:
        db.query(Equipment).filter(Equipment.object_id == obj.id).delete()
        for item in data["equipment"]:
            db.add(
                Equipment(
                    id=item.get("id") or create_object_id("eq"),
                    object_id=obj.id,
                    name=item["name"],
                    type=item.get("type") or "Оборудование",
                    criticality=item.get("criticality") or "medium",
                    risk_index=item.get("riskIndex"),
                    technical_state=item.get("technicalState"),
                )
            )

    obj.updated_at = utcnow()
    sync_object_status(obj)
    db.commit()
    db.refresh(obj)
    response = object_with_relations(db, obj)
    await broker.publish(
        "risk.updated",
        {"serverTime": now_iso(), "objectId": obj.id, "riskIndex": obj.risk_index, "status": obj.status},
    )
    return response


@router.post("/objects/{object_id}/equipment")
def add_equipment(
    object_id: str,
    payload: EquipmentPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    equipment = Equipment(
        id=payload.id or create_object_id("eq"),
        object_id=obj.id,
        name=payload.name,
        type=payload.type or "Оборудование",
        criticality=payload.criticality or "medium",
        risk_index=payload.riskIndex,
        technical_state=payload.technicalState or "Добавлено вручную",
    )
    db.add(equipment)
    obj.updated_at = utcnow()
    db.commit()
    db.refresh(obj)
    return object_with_relations(db, obj)


@router.patch("/objects/{object_id}/equipment/{equipment_id}")
def update_equipment(
    object_id: str,
    equipment_id: str,
    payload: EquipmentPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    equipment = db.get(Equipment, equipment_id)
    if not equipment or equipment.object_id != obj.id:
        raise HTTPException(status_code=404, detail="Equipment not found")
    equipment.name = payload.name
    equipment.type = payload.type or equipment.type
    equipment.criticality = payload.criticality or equipment.criticality
    equipment.risk_index = payload.riskIndex
    equipment.technical_state = payload.technicalState or equipment.technical_state
    equipment.updated_at = utcnow()
    obj.updated_at = utcnow()
    db.commit()
    db.refresh(obj)
    return object_with_relations(db, obj)


@router.delete("/objects/{object_id}/equipment/{equipment_id}")
def delete_equipment(
    object_id: str,
    equipment_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    equipment = db.get(Equipment, equipment_id)
    if not equipment or equipment.object_id != obj.id:
        raise HTTPException(status_code=404, detail="Equipment not found")
    db.delete(equipment)
    obj.updated_at = utcnow()
    db.commit()
    db.refresh(obj)
    return object_with_relations(db, obj)


@router.get("/risks")
def get_risks(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region_id: str | int | None = None,
    owner_id: str | None = None,
    type: str | None = None,
    risk_level: str | None = None,
    search: str | None = None,
):
    query = apply_object_filters(
        scoped_objects_query(user), region_id, owner_id, type, risk_level, search
    )
    objects = db.scalars(query).all()
    return {"items": [serialize_risk(item) for item in objects], "total": len(objects)}


@router.get("/prescriptions")
def get_prescriptions(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region_id: str | int | None = None,
    organization_id: str | None = None,
    object_id: str | None = None,
    status: str | None = None,
    deadline_status: str | None = None,
    search: str | None = None,
):
    query = apply_prescription_filters(
        scoped_prescriptions_query(user),
        region_id,
        organization_id,
        object_id,
        status,
        deadline_status,
        search,
    ).order_by(Prescription.updated_at.desc())
    items = db.scalars(query).all()
    return {
        "items": [serialize_prescription(item) for item in items],
        "total": len(items),
    }


@router.get("/prescriptions/{prescription_id}")
def get_prescription_details(
    prescription_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    prescription = db.get(Prescription, prescription_id)
    if not prescription:
        raise HTTPException(status_code=404, detail="Prescription not found")
    ensure_region_access(user, prescription.region_id)
    return serialize_prescription(prescription)


@router.post("/prescriptions/{prescription_id}/status")
async def update_prescription_status(
    prescription_id: str,
    payload: UpdatePrescriptionStatusPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    prescription = db.get(Prescription, prescription_id)
    if not prescription:
        raise HTTPException(status_code=404, detail="Prescription not found")
    ensure_region_access(user, prescription.region_id)

    previous_status = prescription.status
    prescription.status = payload.status
    if payload.status == "resolved":
        prescription.deadline_status = "resolved"
        prescription.escalated_to_central = False
    elif payload.status == "overdue":
        prescription.deadline_status = "overdue"
        prescription.escalated_to_central = True
        prescription.escalated_at = now_iso()
    prescription.updated_at = utcnow()
    prescription.history = [
        {
            "id": create_object_id("hist"),
            "authorId": user.id,
            "authorName": user.full_name,
            "action": "status_changed",
            "comment": payload.comment,
            "createdAt": now_iso(),
            "previousStatus": previous_status,
            "nextStatus": payload.status,
        },
        *(prescription.history or []),
    ]
    db.commit()
    db.refresh(prescription)
    response = serialize_prescription(prescription)
    event_name = (
        "prescription.sla_overdue"
        if response["deadlineStatus"] == "overdue"
        else "prescription.updated"
    )
    await broker.publish(
        event_name,
        {"serverTime": now_iso(), "prescription": response},
    )
    return response


@router.post("/inspections", status_code=status.HTTP_201_CREATED)
async def create_inspection(
    payload: CreateInspectionPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, payload.objectId)
    inspector = db.get(User, payload.inspectorId) if payload.inspectorId else user
    if not inspector:
        inspector = user
    prescription = db.get(Prescription, payload.prescriptionId) if payload.prescriptionId else None
    inspection = Inspection(
        id=create_object_id("insp"),
        object_id=obj.id,
        object_name=obj.name,
        region_id=obj.region_id,
        region_name=obj.region_name,
        object_owner_id=obj.owner_id,
        object_owner_name=obj.owner_name,
        risk_index=obj.risk_index,
        priority="critical"
        if obj.status == "red"
        else "high"
        if obj.status == "yellow"
        else "normal",
        inspector_id=inspector.id,
        inspector_name=inspector.full_name,
        planned_date=payload.plannedDate,
        scheduled_end=(utcnow() + timedelta(days=1)).date().isoformat(),
        status="planned",
        trigger=payload.trigger,
        localized_target=payload.localizedTarget.model_dump()
        if payload.localizedTarget
        else None,
        prescription_id=prescription.id if prescription else None,
        prescription_title=prescription.title if prescription else None,
        prescription_status=prescription.status if prescription else None,
        notification_status="pending",
    )
    db.add(inspection)
    db.commit()
    db.refresh(inspection)
    response = serialize_inspection(inspection)
    await broker.publish(
        "inspection.created",
        {"serverTime": now_iso(), "inspection": response, "objectId": obj.id},
    )
    return response


@router.get("/inspections")
def get_inspections(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region_id: str | int | None = None,
    object_id: str | None = None,
    prescription_id: str | None = None,
    trigger: str | None = None,
    status: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    search: str | None = None,
):
    query = apply_inspection_filters(
        scoped_inspections_query(user),
        region_id,
        object_id,
        prescription_id,
        trigger,
        status,
        date_from,
        date_to,
        search,
    ).order_by(Inspection.planned_date.asc())
    inspections = db.scalars(query).all()
    return {
        "items": [serialize_inspection(item) for item in inspections],
        "total": len(inspections),
    }


@router.get("/inspections/{inspection_id}")
def get_inspection_details(
    inspection_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    inspection = db.get(Inspection, inspection_id)
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    ensure_region_access(user, inspection.region_id)
    return serialize_inspection(inspection)


@router.get("/inspectors")
def get_inspectors(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    query = select(User).where(
        User.role.in_(["admin", "regional_inspector", "state_inspector", "central_office"])
    )
    if user.role == "regional_inspector" and user.region_id:
        query = query.where(or_(User.region_id == str(user.region_id), User.region_id.is_(None)))
    users = db.scalars(query).all()
    return {
        "items": [serialize_inspector(item) for item in users],
        "total": len(users),
    }


@router.post("/inspections/{inspection_id}/act", status_code=status.HTTP_201_CREATED)
async def upload_inspection_act(
    inspection_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    file: UploadFile | None = File(default=None),
):
    inspection = db.get(Inspection, inspection_id)
    if not inspection:
        raise HTTPException(status_code=404, detail="Inspection not found")
    ensure_region_access(user, inspection.region_id)

    act_id = create_object_id("act")
    attachments = []
    if file:
        upload_root = Path(get_settings().upload_dir)
        upload_root.mkdir(parents=True, exist_ok=True)
        target = upload_root / f"{act_id}-{file.filename}"
        with target.open("wb") as output:
            shutil.copyfileobj(file.file, output)
        attachments.append(
            {
                "id": create_object_id("attachment"),
                "name": file.filename,
                "url": f"/media/acts/{target.name}",
                "uploadedAt": now_iso(),
            }
        )

    act = Act(
        id=act_id,
        inspection_id=inspection.id,
        violations=[
            {
                "id": create_object_id("violation"),
                "description": "Акт проверки загружен и ожидает разбора нарушений.",
                "severity": "medium",
                "targetType": "object",
            }
        ],
        attachments=attachments,
    )
    inspection.act_id = act.id
    inspection.status = "completed"
    inspection.updated_at = utcnow()
    db.add(act)
    db.commit()
    db.refresh(act)
    response = serialize_act(act)
    await broker.publish(
        "act.uploaded",
        {"serverTime": now_iso(), "act": response, "objectId": inspection.object_id},
    )
    return response


def ai_explanation_payload(db: Session, obj: SupervisorObject) -> dict[str, Any]:
    prescriptions = db.scalars(
        select(Prescription).where(Prescription.object_id == obj.id)
    ).all()
    equipment = db.scalars(select(Equipment).where(Equipment.object_id == obj.id)).all()
    inspections = db.scalars(select(Inspection).where(Inspection.object_id == obj.id)).all()
    reasons = [
        {
            "id": f"{obj.id}-reason-risk",
            "title": "Текущий RiskIndex",
            "description": f"RiskIndex объекта равен {obj.risk_index}.",
            "severity": "critical" if obj.status == "red" else "medium",
            "source": "risk_index",
            "weight": obj.risk_index,
        }
    ]
    if prescriptions:
        reasons.append(
            {
                "id": f"{obj.id}-reason-prescriptions",
                "title": "Открытые предписания",
                "description": f"Активных предписаний: {len(prescriptions)}.",
                "severity": "critical"
                if any(serialize_prescription(item)["isOverdue"] for item in prescriptions)
                else "high",
                "source": "prescriptions",
                "weight": 74,
            }
        )

    recommendations = [
        {
            "id": f"{obj.id}-rec-inspection",
            "title": "Назначить внеплановую проверку"
            if obj.risk_index > 70
            else "Оставить объект в плане наблюдения",
            "priority": "critical"
            if obj.risk_index > 70
            else "high"
            if obj.risk_index > 30
            else "normal",
            "action": "create_inspection",
            "trigger": "risk_index" if obj.risk_index > 70 else "scheduled",
            "prescriptionId": prescriptions[0].id if prescriptions else None,
            "target": {
                "type": "equipment" if (obj.hierarchy or {}).get("equipmentId") else "object",
                "id": (obj.hierarchy or {}).get("equipmentId", obj.id),
                "name": (obj.hierarchy or {}).get("equipmentName", obj.name),
            },
        }
    ]
    return {
        "objectId": obj.id,
        "objectName": obj.name,
        "ownerName": obj.owner_name,
        "regionName": obj.region_name,
        "riskIndex": obj.risk_index,
        "riskLevel": obj.status,
        "inspectionPriority": "critical"
        if obj.risk_index > 70
        else "high"
        if obj.risk_index > 30
        else "normal",
        "summary": "AI фиксирует высокий риск по совокупности RiskIndex, предписаний и оборудования."
        if obj.risk_index > 70
        else "AI рекомендует плановое наблюдение и контроль динамики RiskIndex.",
        "reasons": reasons,
        "violations": [
            {
                "id": f"{item.id}-violation",
                "prescriptionId": item.id,
                "number": item.number,
                "title": item.title,
                "description": item.description,
                "type": item.type,
                "severity": item.severity,
                "severityLabel": item.severity,
                "status": serialize_prescription(item)["status"],
                "deadline": item.deadline,
                "isOpen": serialize_prescription(item)["status"] != "resolved",
                "source": "prescription",
            }
            for item in prescriptions
        ],
        "equipmentInfluence": [
            {
                "equipmentId": item.id,
                "name": item.name,
                "type": item.type,
                "criticality": item.criticality,
                "riskIndex": item.risk_index,
                "technicalState": item.technical_state,
                "impact": max(10, round((item.risk_index or obj.risk_index) / 2)),
                "priority": "critical"
                if item.criticality == "critical"
                else "high"
                if item.criticality == "high"
                else "medium"
                if item.criticality == "medium"
                else "normal",
                "recommendation": "Проверить оборудование первым при выездной проверке."
                if item.criticality == "critical"
                else "Сверить технические параметры и актуальность документов.",
            }
            for item in equipment
        ],
        "recommendations": recommendations,
        "context": {
            "declaration": obj.declaration,
            "hierarchy": obj.hierarchy,
            "personnelCount": obj.personnel_count,
            "technicalParameters": [
                {
                    "key": "risk_index",
                    "label": "RiskIndex",
                    "value": obj.risk_index,
                    "unit": "баллов",
                },
                {
                    "key": "personnel",
                    "label": "Персонал",
                    "value": obj.personnel_count,
                    "unit": "чел.",
                },
            ],
            "riskHistory": obj.risk_history or [],
            "inspectionHistory": [serialize_inspection(item) for item in inspections],
            "generatedAt": now_iso(),
        },
        "contextSources": {
            "declaration": bool(obj.declaration),
            "equipmentCount": len(equipment),
            "inspectionCount": len(inspections),
            "prescriptionCount": len(prescriptions),
            "riskHistoryCount": len(obj.risk_history or []),
        },
        "sampleQuestions": [
            "Почему объект в красной зоне?",
            "Какое оборудование сильнее всего влияет на RiskIndex?",
            "Какая проверка нужна первой?",
        ],
    }


@router.get("/objects/{object_id}/ai-risk")
def get_object_ai_risk(
    object_id: str,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    return ai_explanation_payload(db, obj)


@router.post("/objects/{object_id}/ai-risk/question")
def ask_object_ai_risk_question(
    object_id: str,
    payload: AiQuestionPayload,
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    obj = get_object_or_404(db, user, object_id)
    explanation = ai_explanation_payload(db, obj)
    return {
        "objectId": obj.id,
        "objectName": obj.name,
        "question": payload.question,
        "answer": (
            "Ответ построен по текущему RiskIndex, открытым предписаниям, "
            "оборудованию, декларации и истории проверок. Приоритет следует "
            "дать узлу с максимальным вкладом в риск."
        ),
        "confidence": 0.87,
        "matchedContext": [
            *explanation["reasons"],
            *explanation["equipmentInfluence"][:1],
        ],
        "recommendations": explanation["recommendations"],
        "generatedAt": now_iso(),
    }
