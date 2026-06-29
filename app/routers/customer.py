import asyncio
import hashlib
import json
import math
import shutil
from datetime import timedelta, timezone
from pathlib import Path
from typing import Annotated, Any
from urllib.parse import quote, urlsplit

from fastapi import APIRouter, Body, Depends, File, Form, Header, HTTPException, Query, UploadFile, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import bearer_token, get_current_user
from app.models import (
    CustomerApplication,
    CustomerAuditLog,
    CustomerConclusion,
    CustomerDocument,
    CustomerEquipmentDetails,
    CustomerNotification,
    CustomerObjectDetails,
    CustomerOrganization,
    Equipment,
    IntegrationClient,
    Organization,
    Prescription,
    RefreshToken,
    Region,
    SupervisorObject,
    User,
)
from app.region_reference import canonical_region_reference, normalize_region_text
from app.realtime import broker
from app.security import (
    create_access_token,
    create_object_id,
    create_refresh_token_value,
    decode_token,
    hash_password,
    token_hash,
    utcnow,
    verify_password,
)
from app.serializers import isoformat, now_iso, risk_level, serialize_equipment, serialize_object
from app.settings import get_settings


router = APIRouter(prefix="/customer", tags=["Customer"])


CUSTOMER_ROLE_LABELS = {
    "customer_admin": "Администратор компании",
    "customer_engineer": "Специалист компании",
    "customer_manager": "Менеджер компании",
    "customer_viewer": "Наблюдатель компании",
}

CUSTOMER_PERMISSIONS = {
    "customer_admin": [
        "customer:profile:read",
        "customer:organization:read",
        "customer:organization:update",
        "customer:objects:read",
        "customer:objects:create",
        "customer:objects:update",
        "customer:equipment:create",
        "customer:applications:read",
        "customer:applications:create",
        "customer:applications:review",
        "customer:conclusions:read",
        "customer:conclusions:upload",
        "customer:documents:read",
        "customer:documents:upload",
        "customer:documents:review",
        "customer:notifications:read",
        "customer:notifications:ack",
        "customer:users:manage",
    ],
    "customer_engineer": [
        "customer:profile:read",
        "customer:organization:read",
        "customer:objects:read",
        "customer:objects:create",
        "customer:objects:update",
        "customer:equipment:create",
        "customer:applications:read",
        "customer:applications:create",
        "customer:applications:review",
        "customer:conclusions:read",
        "customer:documents:read",
        "customer:documents:upload",
        "customer:documents:review",
        "customer:notifications:read",
        "customer:notifications:ack",
    ],
    "customer_manager": [
        "customer:profile:read",
        "customer:organization:read",
        "customer:objects:read",
        "customer:objects:update",
        "customer:applications:read",
        "customer:applications:create",
        "customer:applications:review",
        "customer:documents:read",
        "customer:documents:review",
        "customer:notifications:read",
        "customer:notifications:ack",
    ],
    "customer_viewer": [
        "customer:profile:read",
        "customer:organization:read",
        "customer:objects:read",
        "customer:applications:read",
        "customer:conclusions:read",
        "customer:documents:read",
        "customer:notifications:read",
    ],
}


class AddressPayload(BaseModel):
    country: str = "Казахстан"
    regionId: str | int | None = None
    regionName: str | None = None
    city: str | None = None
    district: str | None = None
    street: str | None = None
    building: str | None = None
    postalCode: str | None = None
    fullAddress: str | None = None
    latitude: float | None = Field(default=None, ge=-90, le=90)
    longitude: float | None = Field(default=None, ge=-180, le=180)


class RegisterPayload(BaseModel):
    bin: str
    organizationName: str
    fullName: str
    email: str
    password: str = Field(min_length=6)
    role: str = "customer_admin"


class LoginPayload(BaseModel):
    email: str
    password: str


class OrganizationPatchPayload(BaseModel):
    bin: str | None = None
    name: str | None = None
    shortName: str | None = None
    legalAddress: AddressPayload | dict[str, Any] | None = None
    actualAddress: AddressPayload | dict[str, Any] | None = None
    industry: str | None = None
    contactPerson: str | None = None
    contactPhone: str | None = None
    contactEmail: str | None = None
    website: str | None = None
    directorName: str | None = None
    chiefEngineerName: str | None = None
    safetyResponsibleName: str | None = None
    employeeCount: int | None = Field(default=None, ge=0)
    productionSiteCount: int | None = Field(default=None, ge=0)
    logoUrl: str | None = None
    status: str | None = None


class GeoPayload(BaseModel):
    latitude: float = Field(ge=-90, le=90)
    longitude: float = Field(ge=-180, le=180)


class ObjectPayload(BaseModel):
    id: str | None = None
    name: str
    type: str = "factory"
    hazardIndustry: str | None = None
    hazardType: str | None = None
    registrationNumber: str | None = None
    address: AddressPayload | dict[str, Any] | None = None
    regionId: str | int
    regionName: str
    geo: GeoPayload | None = None
    productionSite: str | None = None
    workshop: str | None = None
    commissioningYear: int | None = Field(default=None, ge=1800, le=2200)
    purpose: str | None = None
    responsiblePerson: str | None = None
    operationStatus: str | None = None
    lastDiagnosticDate: str | None = None
    nextDiagnosticDate: str | None = None
    comment: str | None = None
    riskIndex: int | None = Field(default=0, ge=0, le=100)
    personnelCount: int | None = Field(default=0, ge=0)


class EquipmentPayload(BaseModel):
    id: str | None = None
    name: str
    category: str | None = None
    type: str = "Оборудование"
    inventoryNumber: str | None = None
    serialNumber: str | None = None
    installationPlace: str | None = None
    manufacturer: str | None = None
    model: str | None = None
    releaseYear: int | None = Field(default=None, ge=1800, le=2200)
    commissioningDate: str | None = None
    nextDiagnosticDate: str | None = None
    responsiblePerson: str | None = None
    operationStatus: str = "operating"
    hasPassport: bool = False
    criticality: str = "medium"
    riskIndex: int | None = Field(default=None, ge=0, le=100)
    technicalParameters: dict[str, Any] = Field(default_factory=dict)
    comment: str | None = None


class ApplicationPayload(BaseModel):
    equipmentId: str | None = None
    reason: str
    inspectionType: str
    desiredDate: str | None = None
    problemDescription: str | None = None
    contactPerson: str | None = None
    accessConditions: str | None = None
    comment: str | None = None
    documentIds: list[str] = Field(default_factory=list)
    status: str = "created"


class ApplicationReviewPayload(BaseModel):
    status: str
    comment: str | None = None


class ConclusionPayload(BaseModel):
    applicationId: str | None = None
    number: str | None = None
    riskIndex: int | None = Field(default=None, ge=0, le=100)
    documentIds: list[str] = Field(default_factory=list)
    summary: str | None = None
    status: str = "uploaded"


class NotificationAckPayload(BaseModel):
    status: str = "acknowledged"
    comment: str | None = None
    responseText: str | None = None
    documentIds: list[str] = Field(default_factory=list)
    completedActions: list[str] = Field(default_factory=list)


class DocumentReviewPayload(BaseModel):
    status: str
    comment: str | None = None


class CreateUserPayload(BaseModel):
    fullName: str
    email: str
    password: str = Field(min_length=6)
    role: str = "customer_engineer"
    position: str | None = None
    phone: str | None = None


def normalize_bin(value: str) -> str:
    normalized = "".join(ch for ch in str(value or "") if ch.isdigit())
    if len(normalized) != 12:
        raise HTTPException(status_code=422, detail="BIN must contain 12 digits")
    return normalized


def owner_id_for_bin(bin_value: str) -> str:
    return f"bin-{bin_value}"


def address_dict(value: AddressPayload | dict[str, Any] | None) -> dict[str, Any]:
    if value is None:
        return {}
    if isinstance(value, AddressPayload):
        return value.model_dump(exclude_none=True)
    return {key: item for key, item in value.items() if item is not None}


def require_customer_user(user: User) -> User:
    if user.role not in CUSTOMER_ROLE_LABELS:
        raise HTTPException(status_code=403, detail="Customer role is required")
    return user


def require_permission(user: User, permission: str) -> None:
    if user.role == "customer_admin":
        return
    if permission not in set(user.permissions or []):
        raise HTTPException(status_code=403, detail="Permission denied")


def current_customer_user(user: Annotated[User, Depends(get_current_user)]) -> User:
    return require_customer_user(user)


def customer_org_for_user(db: Session, user: User) -> CustomerOrganization:
    org = db.get(CustomerOrganization, user.organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Customer organization not found")
    return org


def ensure_common_organization(db: Session, org: CustomerOrganization) -> Organization:
    existing = db.get(Organization, org.id)
    if existing:
        existing.name = org.name
        existing.type = "industrial"
        return existing
    common = Organization(id=org.id, name=org.name, type="industrial")
    db.add(common)
    return common


def _normalized_region_name(value: str | None) -> str:
    return normalize_region_text(value)


DEFAULT_FALLBACK_COORDINATES = (48.2, 67.3)


def _region_name_aliases(value: str | None) -> set[str]:
    normalized = _normalized_region_name(value)
    aliases = {normalized}
    reference = canonical_region_reference(None, value)
    if reference:
        aliases.update(_normalized_region_name(item) for item in (reference.name, *reference.aliases))
    return {item for item in aliases if item}


def _region_names_match(left: str | None, right: str | None) -> bool:
    return bool(_region_name_aliases(left) & _region_name_aliases(right))


def _is_default_fallback_coordinates(latitude: float, longitude: float) -> bool:
    return (
        abs(float(latitude) - DEFAULT_FALLBACK_COORDINATES[0]) < 0.000001
        and abs(float(longitude) - DEFAULT_FALLBACK_COORDINATES[1]) < 0.000001
    )


def _known_region_center(region_id: str | int | None, region_name: str | None) -> tuple[str, float, float, int] | None:
    reference = canonical_region_reference(region_id, region_name)
    if not reference:
        return None
    return (
        reference.name,
        reference.center_latitude,
        reference.center_longitude,
        reference.zoom,
    )


def _sync_known_region_center(region: Region, requested_region_name: str | None = None) -> None:
    known = _known_region_center(region.id, requested_region_name or region.name)
    if not known:
        return

    name, latitude, longitude, zoom = known
    region.name = name
    region.center_latitude = latitude
    region.center_longitude = longitude
    region.zoom = zoom


def _geo_coordinates(
    geo: GeoPayload | dict[str, Any] | None,
    *,
    allow_default_fallback: bool = False,
) -> tuple[float, float]:
    if geo is None:
        raise HTTPException(
            status_code=422,
            detail="geo.latitude and geo.longitude are required",
        )
    latitude = geo.latitude if isinstance(geo, GeoPayload) else geo.get("latitude")
    longitude = geo.longitude if isinstance(geo, GeoPayload) else geo.get("longitude")
    if latitude is None or longitude is None:
        raise HTTPException(
            status_code=422,
            detail="geo.latitude and geo.longitude are required",
        )
    try:
        latitude_value = float(latitude)
        longitude_value = float(longitude)
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail="geo.latitude and geo.longitude must be numbers",
        ) from None
    if not math.isfinite(latitude_value) or not -90 <= latitude_value <= 90:
        raise HTTPException(status_code=422, detail="geo.latitude must be between -90 and 90")
    if not math.isfinite(longitude_value) or not -180 <= longitude_value <= 180:
        raise HTTPException(status_code=422, detail="geo.longitude must be between -180 and 180")
    if _is_default_fallback_coordinates(latitude_value, longitude_value) and not allow_default_fallback:
        raise HTTPException(
            status_code=422,
            detail="Default fallback coordinates 48.2/67.3 are not allowed for customer objects",
        )
    return latitude_value, longitude_value


def _region_center_coordinates(region: Region) -> tuple[float, float]:
    latitude = float(region.center_latitude)
    longitude = float(region.center_longitude)
    if not math.isfinite(latitude) or not -90 <= latitude <= 90:
        raise HTTPException(status_code=422, detail=f"Region '{region.id}' has invalid center latitude")
    if not math.isfinite(longitude) or not -180 <= longitude <= 180:
        raise HTTPException(status_code=422, detail=f"Region '{region.id}' has invalid center longitude")
    return latitude, longitude


def resolve_object_coordinates(region: Region, geo: GeoPayload | dict[str, Any] | None) -> tuple[float, float]:
    if geo is None:
        return _region_center_coordinates(region)

    latitude, longitude = _geo_coordinates(geo, allow_default_fallback=True)
    if _is_default_fallback_coordinates(latitude, longitude):
        return _region_center_coordinates(region)
    return latitude, longitude


def validate_object_region_geo(
    db: Session,
    region_id: str | int | None,
    region_name: str | None,
    geo: GeoPayload | dict[str, Any] | None,
) -> Region:
    normalized_region_id = str(region_id or "").strip()
    if not normalized_region_id:
        raise HTTPException(status_code=422, detail="regionId is required")
    if not str(region_name or "").strip():
        raise HTTPException(status_code=422, detail="regionName is required")

    reference = canonical_region_reference(normalized_region_id, region_name)
    lookup_region_id = reference.id if reference else normalized_region_id
    region = db.get(Region, lookup_region_id)
    if not region:
        raise HTTPException(
            status_code=422,
            detail=f"regionId '{lookup_region_id}' was not found in Region reference",
        )
    _sync_known_region_center(region, region_name)
    resolve_object_coordinates(region, geo)
    if not _region_names_match(region_name, region.name):
        raise HTTPException(
            status_code=422,
            detail=f"regionName must match Region reference for regionId '{lookup_region_id}': '{region.name}'",
        )
    # TODO: Validate point-in-region when Region stores official polygon/boundary data.
    return region


def audit(
    db: Session,
    action: str,
    org: CustomerOrganization | None,
    user: User | None,
    payload: dict[str, Any] | None = None,
    object_id: str | None = None,
) -> None:
    db.add(
        CustomerAuditLog(
            id=create_object_id("audit"),
            actor_id=user.id if user else None,
            actor_role=user.role if user else None,
            organization_bin=org.bin if org else None,
            action=action,
            object_id=object_id,
            payload=payload or {},
        )
    )


def split_name(full_name: str) -> tuple[str, str]:
    parts = str(full_name).strip().split()
    if not parts:
        return "Customer", "User"
    if len(parts) == 1:
        return parts[0], "User"
    return parts[0], " ".join(parts[1:])


def create_refresh_token(db: Session, user: User) -> str:
    settings = get_settings()
    value = create_refresh_token_value()
    db.add(
        RefreshToken(
            id=create_object_id("refresh"),
            user_id=user.id,
            token_hash=token_hash(value),
            expires_at=utcnow() + timedelta(days=settings.refresh_token_days),
        )
    )
    return value


def customer_user_payload(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "fullName": user.full_name,
        "role": user.role,
        "roleLabel": CUSTOMER_ROLE_LABELS.get(user.role, user.role_display),
        "organizationId": user.organization_id,
        "organizationName": user.organization_name,
        "permissions": user.permissions or [],
    }


def auth_response(db: Session, user: User, org: CustomerOrganization) -> dict[str, Any]:
    refresh_token = create_refresh_token(db, user)
    db.commit()
    return {
        "access_token": create_access_token(user),
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": get_settings().access_token_minutes * 60,
        "user": customer_user_payload(user),
        "organization": organization_payload(org),
    }


def organization_payload(org: CustomerOrganization, objects: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    payload = {
        "id": org.id,
        "bin": org.bin,
        "name": org.name,
        "shortName": org.short_name,
        "legalAddress": org.legal_address or {},
        "actualAddress": org.actual_address,
        "industry": org.industry,
        "contactPerson": org.contact_person,
        "contactPhone": org.contact_phone,
        "contactEmail": org.contact_email,
        "website": org.website,
        "directorName": org.director_name,
        "chiefEngineerName": org.chief_engineer_name,
        "safetyResponsibleName": org.safety_responsible_name,
        "employeeCount": org.employee_count,
        "productionSiteCount": org.production_site_count,
        "logoUrl": org.logo_url,
        "status": org.status,
        "createdAt": isoformat(org.created_at),
        "updatedAt": isoformat(org.updated_at),
    }
    if objects is not None:
        payload["objects"] = objects
        payload["objectCount"] = len(objects)
    return payload


def equipment_payload(equipment: Equipment, details: CustomerEquipmentDetails | None = None) -> dict[str, Any]:
    payload = serialize_equipment(equipment)
    if details:
        payload.update(
            {
                "inventoryNumber": details.inventory_number,
                "serialNumber": details.serial_number,
                "installationPlace": details.installation_place,
                "manufacturer": details.manufacturer,
                "model": details.model,
                "releaseYear": details.release_year,
                "commissioningDate": details.commissioning_date,
                "nextDiagnosticDate": details.next_diagnostic_date,
                "responsiblePerson": details.responsible_person,
                "hasPassport": details.has_passport,
                "documentCount": details.document_count,
                "operationStatus": details.operation_status,
                "technicalParameters": details.technical_parameters or {},
                "comment": details.comment,
                "updatedAt": isoformat(details.updated_at),
            }
        )
    return payload


def object_payload(
    db: Session,
    obj: SupervisorObject,
    details: CustomerObjectDetails | None = None,
    include_related: bool = True,
) -> dict[str, Any]:
    equipment = db.scalars(select(Equipment).where(Equipment.object_id == obj.id)).all() if include_related else None
    prescriptions = db.scalars(select(Prescription).where(Prescription.object_id == obj.id)).all() if include_related else None
    payload = serialize_object(obj, equipment=equipment, prescriptions=prescriptions)
    payload["updatedAt"] = isoformat(obj.updated_at)
    payload["hazardIndustry"] = (obj.hierarchy or {}).get("hazardIndustry")
    payload["hazardType"] = (obj.hierarchy or {}).get("hazardType")
    if details:
        payload.update(
            {
                "registrationNumber": details.registration_number,
                "address": details.address or {},
                "productionSite": details.production_site,
                "workshop": details.workshop,
                "commissioningYear": details.commissioning_year,
                "purpose": details.purpose,
                "responsiblePerson": details.responsible_person,
                "operationStatus": details.operation_status,
                "lastDiagnosticDate": details.last_diagnostic_date,
                "nextDiagnosticDate": details.next_diagnostic_date,
                "comment": details.comment,
                "photoUrls": details.photo_urls or [],
                "documentCount": details.document_count,
                "lifecycleStatus": details.lifecycle_status,
                "customerUpdatedAt": isoformat(details.updated_at),
            }
        )
    if equipment is not None:
        details_rows = {
            row.equipment_id: row
            for row in db.scalars(
                select(CustomerEquipmentDetails).where(CustomerEquipmentDetails.equipment_id.in_([item.id for item in equipment]))
            ).all()
        } if equipment else {}
        payload["equipment"] = [equipment_payload(item, details_rows.get(item.id)) for item in equipment]
    return payload


def application_payload(item: CustomerApplication) -> dict[str, Any]:
    return {
        "id": item.id,
        "organizationId": item.organization_id,
        "objectId": item.object_id,
        "equipmentId": item.equipment_id,
        "number": item.number,
        "reason": item.reason,
        "inspectionType": item.inspection_type,
        "desiredDate": item.desired_date,
        "problemDescription": item.problem_description,
        "contactPerson": item.contact_person,
        "accessConditions": item.access_conditions,
        "comment": item.comment,
        "status": item.status,
        "documents": item.documents or [],
        "history": item.history or [],
        "createdAt": isoformat(item.created_at),
        "updatedAt": isoformat(item.updated_at),
    }


def conclusion_payload(item: CustomerConclusion) -> dict[str, Any]:
    return {
        "id": item.id,
        "organizationId": item.organization_id,
        "objectId": item.object_id,
        "applicationId": item.application_id,
        "number": item.number,
        "status": item.status,
        "riskIndex": item.risk_index,
        "documentIds": item.document_ids or [],
        "summary": item.summary,
        "createdAt": isoformat(item.created_at),
        "updatedAt": isoformat(item.updated_at),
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


def document_payload(item: CustomerDocument) -> dict[str, Any]:
    file_name = readable_file_name(item.file_name)
    return {
        "id": item.id,
        "organizationId": item.organization_id,
        "objectId": item.object_id,
        "equipmentId": item.equipment_id,
        "applicationId": item.application_id,
        "conclusionId": item.conclusion_id,
        "notificationId": item.notification_id,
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


def notification_payload(item: CustomerNotification) -> dict[str, Any]:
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


def require_integration_or_user(
    db: Session,
    x_api_key: str | None,
    authorization: str | None,
) -> User | None:
    if x_api_key:
        client = db.scalar(
            select(IntegrationClient).where(
                IntegrationClient.api_key_hash == token_hash(x_api_key),
                IntegrationClient.active.is_(True),
            )
        )
        if client:
            return None

    if authorization:
        payload = decode_token(bearer_token(authorization))
        user = db.get(User, payload.get("sub"))
        if user and user.is_active:
            return user

    raise HTTPException(status_code=401, detail="Valid Bearer token or X-API-Key is required")


def object_for_customer(db: Session, org: CustomerOrganization, object_id: str) -> SupervisorObject:
    obj = db.get(SupervisorObject, object_id)
    if not obj or obj.owner_id != org.id:
        raise HTTPException(status_code=404, detail="Object not found")
    return obj


def next_number(db: Session, model: type, prefix: str) -> str:
    year = utcnow().year
    count = db.scalar(select(func.count()).select_from(model)) or 0
    return f"{prefix}-{year}-{count + 1:04d}"


@router.post("/auth/register", status_code=status.HTTP_201_CREATED)
def register_customer(payload: RegisterPayload, db: Annotated[Session, Depends(get_db)]):
    bin_value = normalize_bin(payload.bin)
    role = payload.role if payload.role in CUSTOMER_ROLE_LABELS else "customer_admin"
    if role != "customer_admin":
        raise HTTPException(status_code=422, detail="First customer user must be customer_admin")

    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="User with this email already exists")

    org_id = owner_id_for_bin(bin_value)
    org = db.scalar(select(CustomerOrganization).where(CustomerOrganization.bin == bin_value))
    if org and db.scalar(select(User).where(User.organization_id == org.id, User.role.in_(list(CUSTOMER_ROLE_LABELS)))):
        raise HTTPException(status_code=409, detail="Company with this BIN is already registered")

    if not org:
        org = CustomerOrganization(
            id=org_id,
            bin=bin_value,
            name=payload.organizationName.strip(),
            legal_address={},
            status="draft",
        )
        db.add(org)
    else:
        org.name = payload.organizationName.strip() or org.name
        org.updated_at = utcnow()

    ensure_common_organization(db, org)
    first_name, last_name = split_name(payload.fullName)
    user = User(
        id=create_object_id("customer-user"),
        email=email,
        password_hash=hash_password(payload.password),
        first_name=first_name,
        last_name=last_name,
        full_name=payload.fullName.strip(),
        role=role,
        role_display=CUSTOMER_ROLE_LABELS[role],
        organization_id=org.id,
        organization_name=org.name,
        organization_type="customer",
        region_id=None,
        permissions=CUSTOMER_PERMISSIONS[role],
    )
    db.add(user)
    audit(db, "customer.organization.registered", org, user)
    return auth_response(db, user, org)


@router.post("/auth/login")
def login_customer(payload: LoginPayload, db: Annotated[Session, Depends(get_db)]):
    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))
    if not user or not user.is_active or not verify_password(payload.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Unable to sign in with provided credentials")
    require_customer_user(user)
    org = customer_org_for_user(db, user)
    audit(db, "customer.auth.login", org, user)
    return auth_response(db, user, org)


@router.get("/me")
def me_customer(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    org = customer_org_for_user(db, user)
    return {"user": customer_user_payload(user), "organization": organization_payload(org)}


@router.get("/organization")
def get_organization(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:organization:read")
    return organization_payload(customer_org_for_user(db, user))


@router.patch("/organization")
def patch_organization(
    payload: OrganizationPatchPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:organization:update")
    org = customer_org_for_user(db, user)
    data = payload.model_dump(exclude_unset=True)

    if "bin" in data and data["bin"]:
        bin_value = normalize_bin(data["bin"])
        if bin_value != org.bin and db.scalar(select(CustomerOrganization).where(CustomerOrganization.bin == bin_value)):
            raise HTTPException(status_code=409, detail="Company with this BIN already exists")
        org.bin = bin_value
        org.id = owner_id_for_bin(bin_value)
        user.organization_id = org.id
    if "name" in data and data["name"] is not None:
        org.name = data["name"].strip()
        user.organization_name = org.name
    if "shortName" in data:
        org.short_name = data["shortName"]
    if "legalAddress" in data and data["legalAddress"] is not None:
        org.legal_address = address_dict(data["legalAddress"])
    if "actualAddress" in data:
        org.actual_address = address_dict(data["actualAddress"]) if data["actualAddress"] is not None else None
    field_map = {
        "industry": "industry",
        "contactPerson": "contact_person",
        "contactPhone": "contact_phone",
        "contactEmail": "contact_email",
        "website": "website",
        "directorName": "director_name",
        "chiefEngineerName": "chief_engineer_name",
        "safetyResponsibleName": "safety_responsible_name",
        "employeeCount": "employee_count",
        "productionSiteCount": "production_site_count",
        "logoUrl": "logo_url",
        "status": "status",
    }
    for source, target in field_map.items():
        if source in data:
            setattr(org, target, data[source])

    if org.status == "draft" and org.bin and org.name and org.legal_address and org.contact_phone and org.contact_email:
        org.status = "filled"

    org.updated_at = utcnow()
    common = ensure_common_organization(db, org)
    common.name = org.name
    audit(db, "customer.organization.updated", org, user, data)
    db.commit()
    db.refresh(org)
    return organization_payload(org)


@router.get("/organizations/by-bin/{bin_value}")
def get_organization_by_bin(
    bin_value: str,
    db: Annotated[Session, Depends(get_db)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    require_integration_or_user(db, x_api_key, authorization)
    normalized = normalize_bin(bin_value)
    org = db.scalar(select(CustomerOrganization).where(CustomerOrganization.bin == normalized))
    if not org:
        raise HTTPException(status_code=404, detail="Customer organization not found")
    objects = db.scalars(select(SupervisorObject).where(SupervisorObject.owner_id == org.id)).all()
    return organization_payload(
        org,
        [object_payload(db, item, db.get(CustomerObjectDetails, item.id), include_related=False) for item in objects],
    )


@router.get("/organizations/search")
def search_organizations(
    db: Annotated[Session, Depends(get_db)],
    query: str = Query(min_length=1),
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    require_integration_or_user(db, x_api_key, authorization)
    normalized_query = query.strip()
    like = f"%{normalized_query}%"
    rows = db.scalars(
        select(CustomerOrganization)
        .where(or_(CustomerOrganization.bin.ilike(like), CustomerOrganization.name.ilike(like)))
        .order_by(CustomerOrganization.updated_at.desc())
        .limit(20)
    ).all()
    items = []
    for org in rows:
        count = db.scalar(select(func.count()).select_from(SupervisorObject).where(SupervisorObject.owner_id == org.id)) or 0
        payload = organization_payload(org)
        payload["objectCount"] = count
        items.append(payload)
    return {"items": items, "total": len(items)}


@router.get("/organizations/{organization_id}/objects")
def organization_objects(
    organization_id: str,
    db: Annotated[Session, Depends(get_db)],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    require_integration_or_user(db, x_api_key, authorization)
    org = db.get(CustomerOrganization, organization_id)
    if not org:
        raise HTTPException(status_code=404, detail="Customer organization not found")
    objects = db.scalars(select(SupervisorObject).where(SupervisorObject.owner_id == org.id)).all()
    return {
        "items": [object_payload(db, item, db.get(CustomerObjectDetails, item.id)) for item in objects],
        "total": len(objects),
    }


@router.get("/objects")
def get_objects(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:objects:read")
    org = customer_org_for_user(db, user)
    objects = db.scalars(select(SupervisorObject).where(SupervisorObject.owner_id == org.id).order_by(SupervisorObject.updated_at.desc())).all()
    return {
        "items": [object_payload(db, item, db.get(CustomerObjectDetails, item.id)) for item in objects],
        "total": len(objects),
    }


@router.post("/objects", status_code=status.HTTP_201_CREATED)
async def create_object(
    payload: ObjectPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:objects:create")
    org = customer_org_for_user(db, user)
    ensure_common_organization(db, org)
    region = validate_object_region_geo(db, payload.regionId, payload.regionName, payload.geo)
    region_id = region.id

    object_id = payload.id or create_object_id("obj-customer")
    if db.get(SupervisorObject, object_id):
        raise HTTPException(status_code=409, detail="Object with this id already exists")

    latitude, longitude = resolve_object_coordinates(region, payload.geo)
    risk_index = int(payload.riskIndex or 0)
    obj = SupervisorObject(
        id=object_id,
        type=payload.type,
        name=payload.name.strip(),
        region_id=region_id,
        region_name=region.name,
        owner_id=org.id,
        owner_name=org.name,
        latitude=float(latitude),
        longitude=float(longitude),
        risk_index=risk_index,
        status=risk_level(risk_index),
        personnel_count=int(payload.personnelCount or 0),
        last_inspection_date=payload.lastDiagnosticDate,
        is_new=True,
        is_acknowledged=False,
        hierarchy={
            "companyId": org.id,
            "companyName": org.name,
            "hazardIndustry": payload.hazardIndustry,
            "hazardType": payload.hazardType,
            "productionSiteName": payload.productionSite,
            "workshopName": payload.workshop,
            "registrationNumber": payload.registrationNumber,
        },
        risk_history=[
            {
                "id": create_object_id(f"{object_id}-risk"),
                "objectId": object_id,
                "value": risk_index,
                "level": risk_level(risk_index),
                "updatedAt": now_iso(),
                "reasons": ["Создано в платформе заказчика"],
            }
        ],
    )
    details = CustomerObjectDetails(
        object_id=obj.id,
        organization_id=org.id,
        registration_number=payload.registrationNumber,
        address=address_dict(payload.address),
        production_site=payload.productionSite,
        workshop=payload.workshop,
        commissioning_year=payload.commissioningYear,
        purpose=payload.purpose,
        responsible_person=payload.responsiblePerson,
        operation_status=payload.operationStatus,
        last_diagnostic_date=payload.lastDiagnosticDate,
        next_diagnostic_date=payload.nextDiagnosticDate,
        comment=payload.comment,
        lifecycle_status="submitted",
    )
    db.add(obj)
    db.add(details)
    audit(db, "customer.object.created", org, user, payload.model_dump(exclude_none=True), obj.id)
    db.commit()
    response = object_payload(db, obj, details)
    await broker.publish("object.created", {"serverTime": now_iso(), "object": response})
    await broker.publish("customer.object.submitted", {"serverTime": now_iso(), "object": response})
    return response


@router.get("/objects/{object_id}")
def get_object(
    object_id: str,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:objects:read")
    org = customer_org_for_user(db, user)
    obj = object_for_customer(db, org, object_id)
    return object_payload(db, obj, db.get(CustomerObjectDetails, obj.id))


@router.patch("/objects/{object_id}")
def patch_object(
    object_id: str,
    payload: ObjectPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:objects:update")
    org = customer_org_for_user(db, user)
    obj = object_for_customer(db, org, object_id)
    details = db.get(CustomerObjectDetails, obj.id)
    if not details:
        details = CustomerObjectDetails(object_id=obj.id, organization_id=org.id)
        db.add(details)

    region = validate_object_region_geo(
        db,
        payload.regionId,
        payload.regionName,
        payload.geo or {"latitude": obj.latitude, "longitude": obj.longitude},
    )
    region_id = region.id
    region_changed = (
        region_id != str(obj.region_id)
        or _normalized_region_name(payload.regionName) != _normalized_region_name(obj.region_name)
    )
    if region_changed or payload.geo is not None:
        patch_geo = payload.geo or {"latitude": obj.latitude, "longitude": obj.longitude}
        region = validate_object_region_geo(db, region_id, payload.regionName, patch_geo)
    else:
        region = db.get(Region, region_id)
        if not region:
            raise HTTPException(
                status_code=422,
                detail=f"regionId '{region_id}' was not found in Region reference",
            )

    obj.name = payload.name.strip()
    obj.type = payload.type
    obj.region_id = region_id
    obj.region_name = region.name
    if payload.geo is not None or region_changed or _is_default_fallback_coordinates(obj.latitude, obj.longitude):
        latitude, longitude = resolve_object_coordinates(
            region,
            payload.geo or {"latitude": obj.latitude, "longitude": obj.longitude},
        )
        obj.latitude = latitude
        obj.longitude = longitude
    obj.personnel_count = int(payload.personnelCount or obj.personnel_count or 0)
    obj.last_inspection_date = payload.lastDiagnosticDate
    obj.updated_at = utcnow()
    obj.hierarchy = {
        **(obj.hierarchy or {}),
        "companyId": org.id,
        "companyName": org.name,
        "hazardIndustry": payload.hazardIndustry,
        "hazardType": payload.hazardType,
        "productionSiteName": payload.productionSite,
        "workshopName": payload.workshop,
        "registrationNumber": payload.registrationNumber,
    }

    details.registration_number = payload.registrationNumber
    details.address = address_dict(payload.address)
    details.production_site = payload.productionSite
    details.workshop = payload.workshop
    details.commissioning_year = payload.commissioningYear
    details.purpose = payload.purpose
    details.responsible_person = payload.responsiblePerson
    details.operation_status = payload.operationStatus
    details.last_diagnostic_date = payload.lastDiagnosticDate
    details.next_diagnostic_date = payload.nextDiagnosticDate
    details.comment = payload.comment
    details.updated_at = utcnow()
    audit(db, "customer.object.updated", org, user, payload.model_dump(exclude_none=True), obj.id)
    db.commit()
    return object_payload(db, obj, details)


@router.post("/objects/{object_id}/equipment", status_code=status.HTTP_201_CREATED)
def create_equipment(
    object_id: str,
    payload: EquipmentPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:equipment:create")
    org = customer_org_for_user(db, user)
    obj = object_for_customer(db, org, object_id)
    equipment_id = payload.id or create_object_id("eq-customer")
    equipment = Equipment(
        id=equipment_id,
        object_id=obj.id,
        name=payload.name.strip(),
        type=payload.type,
        criticality=payload.criticality,
        risk_index=payload.riskIndex,
        technical_state=payload.comment or "",
    )
    details = CustomerEquipmentDetails(
        equipment_id=equipment_id,
        organization_id=org.id,
        inventory_number=payload.inventoryNumber,
        serial_number=payload.serialNumber,
        installation_place=payload.installationPlace,
        manufacturer=payload.manufacturer,
        model=payload.model,
        release_year=payload.releaseYear,
        commissioning_date=payload.commissioningDate,
        next_diagnostic_date=payload.nextDiagnosticDate,
        responsible_person=payload.responsiblePerson,
        has_passport=payload.hasPassport,
        operation_status=payload.operationStatus,
        technical_parameters=payload.technicalParameters,
        comment=payload.comment,
    )
    db.add(equipment)
    db.add(details)
    obj.updated_at = utcnow()
    audit(db, "customer.equipment.created", org, user, payload.model_dump(exclude_none=True), obj.id)
    db.commit()
    return object_payload(db, obj, db.get(CustomerObjectDetails, obj.id))


@router.get("/objects/{object_id}/applications")
def get_applications(
    object_id: str,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:applications:read")
    org = customer_org_for_user(db, user)
    object_for_customer(db, org, object_id)
    rows = db.scalars(
        select(CustomerApplication)
        .where(CustomerApplication.organization_id == org.id, CustomerApplication.object_id == object_id)
        .order_by(CustomerApplication.created_at.desc())
    ).all()
    return {"items": [application_payload(item) for item in rows], "total": len(rows)}


@router.post("/objects/{object_id}/applications", status_code=status.HTTP_201_CREATED)
async def create_application(
    object_id: str,
    payload: ApplicationPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:applications:create")
    org = customer_org_for_user(db, user)
    object_for_customer(db, org, object_id)
    item = CustomerApplication(
        id=create_object_id("app-customer"),
        organization_id=org.id,
        object_id=object_id,
        equipment_id=payload.equipmentId,
        number=next_number(db, CustomerApplication, "APP"),
        reason=payload.reason,
        inspection_type=payload.inspectionType,
        desired_date=payload.desiredDate,
        problem_description=payload.problemDescription,
        contact_person=payload.contactPerson,
        access_conditions=payload.accessConditions,
        comment=payload.comment,
        status=payload.status,
        documents=payload.documentIds,
        history=[
            {
                "id": create_object_id("hist"),
                "action": "created",
                "authorId": user.id,
                "authorName": user.full_name,
                "createdAt": now_iso(),
            }
        ],
    )
    db.add(item)
    audit(db, "customer.application.created", org, user, payload.model_dump(exclude_none=True), object_id)
    db.commit()
    response = application_payload(item)
    await broker.publish("customer.application.submitted", {"serverTime": now_iso(), "application": response})
    return response


@router.post("/applications/{application_id}/review")
async def review_application(
    application_id: str,
    payload: ApplicationReviewPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:applications:review")
    org = customer_org_for_user(db, user)
    item = db.get(CustomerApplication, application_id)
    if not item or item.organization_id != org.id:
        raise HTTPException(status_code=404, detail="Application not found")

    requested_status = payload.status.strip()
    if requested_status == "accepted":
        next_status = "accepted_by_customer"
    elif requested_status in {"accepted_by_customer", "needs_revision"}:
        next_status = requested_status
    else:
        raise HTTPException(status_code=422, detail="Status must be accepted_by_customer or needs_revision")

    comment = (payload.comment or "").strip()
    if next_status == "needs_revision" and not comment:
        raise HTTPException(status_code=422, detail="Comment is required when sending application to revision")

    previous_status = item.status
    action = "accepted_by_customer" if next_status == "accepted_by_customer" else "sent_to_revision"
    item.status = next_status
    item.updated_at = utcnow()
    item.history = [
        *(item.history or []),
        {
            "id": create_object_id("hist"),
            "action": action,
            "authorId": user.id,
            "authorName": user.full_name,
            "createdAt": now_iso(),
            "comment": comment,
            "previousStatus": previous_status,
            "nextStatus": next_status,
        },
    ]

    audit(
        db,
        f"customer.application.{action}",
        org,
        user,
        {"applicationId": item.id, "previousStatus": previous_status, "nextStatus": next_status, "comment": comment},
        item.object_id,
    )
    db.commit()
    response = application_payload(item)
    await broker.publish("customer.application.reviewed", {"serverTime": now_iso(), "application": response})
    return response


@router.get("/objects/{object_id}/conclusions")
def get_conclusions(
    object_id: str,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:conclusions:read")
    org = customer_org_for_user(db, user)
    object_for_customer(db, org, object_id)
    rows = db.scalars(
        select(CustomerConclusion)
        .where(CustomerConclusion.organization_id == org.id, CustomerConclusion.object_id == object_id)
        .order_by(CustomerConclusion.created_at.desc())
    ).all()
    return {"items": [conclusion_payload(item) for item in rows], "total": len(rows)}


@router.post("/objects/{object_id}/conclusions", status_code=status.HTTP_201_CREATED)
async def create_conclusion(
    object_id: str,
    payload: ConclusionPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:conclusions:upload")
    org = customer_org_for_user(db, user)
    obj = object_for_customer(db, org, object_id)
    item = CustomerConclusion(
        id=create_object_id("conclusion-customer"),
        organization_id=org.id,
        object_id=object_id,
        application_id=payload.applicationId,
        number=payload.number,
        status=payload.status,
        risk_index=payload.riskIndex,
        document_ids=payload.documentIds,
        summary=payload.summary,
    )
    if payload.riskIndex is not None:
        obj.risk_index = payload.riskIndex
        obj.status = risk_level(payload.riskIndex)
        obj.updated_at = utcnow()
        obj.risk_history = [
            *(obj.risk_history or []),
            {
                "id": create_object_id(f"{obj.id}-risk"),
                "objectId": obj.id,
                "value": payload.riskIndex,
                "level": risk_level(payload.riskIndex),
                "updatedAt": now_iso(),
                "reasons": ["Загружено заключение заказчика"],
            },
        ]
    db.add(item)
    audit(db, "customer.conclusion.uploaded", org, user, payload.model_dump(exclude_none=True), object_id)
    db.commit()
    response = conclusion_payload(item)
    await broker.publish("customer.conclusion.uploaded", {"serverTime": now_iso(), "conclusion": response})
    return response


@router.get("/documents")
def get_documents(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
    object_id: str | None = None,
):
    require_permission(user, "customer:documents:read")
    org = customer_org_for_user(db, user)
    query = select(CustomerDocument).where(CustomerDocument.organization_id == org.id)
    if object_id:
        query = query.where(CustomerDocument.object_id == object_id)
    rows = db.scalars(query.order_by(CustomerDocument.uploaded_at.desc())).all()
    return {"items": [document_payload(item) for item in rows], "total": len(rows)}


@router.post("/documents", status_code=status.HTTP_201_CREATED)
def upload_document(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(),
    documentType: str = Form("attachment"),
    objectId: str | None = Form(None),
    equipmentId: str | None = Form(None),
    applicationId: str | None = Form(None),
    conclusionId: str | None = Form(None),
    notificationId: str | None = Form(None),
):
    require_permission(user, "customer:documents:upload")
    org = customer_org_for_user(db, user)
    allowed = {".pdf", ".docx", ".xml", ".jpg", ".jpeg", ".png"}
    ext = Path(file.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(status_code=422, detail="Allowed formats: PDF, DOCX, XML, JPG, PNG")

    upload_root = Path(get_settings().upload_dir) / "customer"
    upload_root.mkdir(parents=True, exist_ok=True)
    document_id = create_object_id("doc-customer")
    stored_name = f"{document_id}{ext}"
    target = upload_root / stored_name
    hasher = hashlib.sha256()
    size = 0
    with target.open("wb") as output:
        while chunk := file.file.read(1024 * 1024):
            size += len(chunk)
            if size > 50 * 1024 * 1024:
                output.close()
                target.unlink(missing_ok=True)
                raise HTTPException(status_code=422, detail="File exceeds 50 MB")
            hasher.update(chunk)
            output.write(chunk)

    item = CustomerDocument(
        id=document_id,
        organization_id=org.id,
        object_id=objectId,
        equipment_id=equipmentId,
        application_id=applicationId,
        conclusion_id=conclusionId,
        notification_id=notificationId,
        document_type=documentType,
        file_name=file.filename or stored_name,
        stored_name=stored_name,
        mime_type=file.content_type,
        size=size,
        url=f"/media/acts/customer/{stored_name}",
        hash=hasher.hexdigest(),
        uploaded_by_id=user.id,
        uploaded_by_name=user.full_name,
        versions=[{"version": 1, "uploadedAt": now_iso(), "fileName": file.filename or stored_name}],
    )
    db.add(item)
    if objectId:
        details = db.get(CustomerObjectDetails, objectId)
        if details and details.organization_id == org.id:
            details.document_count += 1
            details.updated_at = utcnow()
    if equipmentId:
        details = db.get(CustomerEquipmentDetails, equipmentId)
        if details and details.organization_id == org.id:
            details.document_count += 1
            details.updated_at = utcnow()
            if documentType in {"equipment_passport", "passport"}:
                details.has_passport = True
    audit(db, "customer.document.uploaded", org, user, {"fileName": item.file_name, "documentType": documentType}, objectId)
    db.commit()
    return document_payload(item)


@router.post("/documents/{document_id}/review")
async def review_document(
    document_id: str,
    payload: DocumentReviewPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:documents:review")
    org = customer_org_for_user(db, user)
    item = db.get(CustomerDocument, document_id)
    if not item or item.organization_id != org.id:
        raise HTTPException(status_code=404, detail="Document not found")

    requested_status = payload.status.strip()
    if requested_status == "accepted":
        next_status = "accepted_by_customer"
    elif requested_status in {"accepted_by_customer", "needs_revision"}:
        next_status = requested_status
    else:
        raise HTTPException(status_code=422, detail="Status must be accepted_by_customer or needs_revision")

    comment = (payload.comment or "").strip()
    if next_status == "needs_revision" and not comment:
        raise HTTPException(status_code=422, detail="Comment is required when sending document to revision")

    previous_status = item.status
    action = "accepted_by_customer" if next_status == "accepted_by_customer" else "sent_to_revision"
    item.status = next_status
    item.parse_status = "reviewed" if next_status == "accepted_by_customer" else item.parse_status
    item.comments = [
        *(item.comments or []),
        {
            "id": create_object_id("comment"),
            "action": action,
            "authorId": user.id,
            "authorName": user.full_name,
            "text": comment,
            "createdAt": now_iso(),
            "previousStatus": previous_status,
            "nextStatus": next_status,
        },
    ]

    if item.application_id:
        application = db.get(CustomerApplication, item.application_id)
        if application and application.organization_id == org.id:
            application.status = "completed" if next_status == "accepted_by_customer" else "needs_clarification"
            application.updated_at = utcnow()
            application.history = [
                *(application.history or []),
                {
                    "id": create_object_id("hist"),
                    "action": action,
                    "authorId": user.id,
                    "authorName": user.full_name,
                    "createdAt": now_iso(),
                    "documentId": item.id,
                    "comment": comment,
                },
            ]

    audit(
        db,
        f"customer.document.{action}",
        org,
        user,
        {"documentId": item.id, "previousStatus": previous_status, "nextStatus": next_status, "comment": comment},
        item.object_id,
    )
    db.commit()
    response = document_payload(item)
    await broker.publish("customer.document.reviewed", {"serverTime": now_iso(), "document": response})
    if next_status == "accepted_by_customer":
        await broker.publish("supervisor.customer_document.accepted", {"serverTime": now_iso(), "document": response})
    return response


@router.get("/notifications")
def get_notifications(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:notifications:read")
    org = customer_org_for_user(db, user)
    rows = db.scalars(
        select(CustomerNotification)
        .where(CustomerNotification.organization_id == org.id)
        .order_by(CustomerNotification.created_at.desc())
    ).all()
    return {"items": [notification_payload(item) for item in rows], "total": len(rows)}


@router.get("/notifications/stream")
def notifications_stream(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:notifications:read")
    org = customer_org_for_user(db, user)
    rows = db.scalars(
        select(CustomerNotification)
        .where(CustomerNotification.organization_id == org.id)
        .order_by(CustomerNotification.created_at.desc())
    ).all()
    snapshot = {"type": "customer.notification.snapshot", "items": [notification_payload(item) for item in rows]}

    async def stream():
        yield f"event: customer.notification.snapshot\ndata: {json.dumps(snapshot, ensure_ascii=False)}\n\n"
        queue = broker.subscribe()
        try:
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=15)
                except asyncio.TimeoutError:
                    yield f"event: heartbeat\ndata: {json.dumps({'serverTime': now_iso()})}\n\n"
                    continue

                notification = event.payload.get("notification")
                if (
                    event.type.startswith("customer.notification")
                    and notification
                    and notification.get("organizationId") == org.id
                ):
                    yield (
                        f"event: {event.type}\n"
                        f"data: {json.dumps(event.payload, ensure_ascii=False)}\n\n"
                    )
        finally:
            broker.unsubscribe(queue)

    return StreamingResponse(stream(), media_type="text/event-stream")


@router.post("/notifications/{notification_id}/ack")
async def acknowledge_notification(
    notification_id: str,
    payload: NotificationAckPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:notifications:ack")
    org = customer_org_for_user(db, user)
    item = db.get(CustomerNotification, notification_id)
    if not item or item.organization_id != org.id:
        raise HTTPException(status_code=404, detail="Notification not found")
    item.status = payload.status
    item.acknowledged_at = now_iso()
    item.response = {
        "comment": payload.comment,
        "responseText": payload.responseText,
        "documentIds": payload.documentIds,
        "completedActions": payload.completedActions,
        "authorId": user.id,
        "authorName": user.full_name,
        "createdAt": now_iso(),
    }
    item.history = [
        {
            "id": create_object_id("hist"),
            "action": "acknowledged",
            "authorId": user.id,
            "authorName": user.full_name,
            "createdAt": now_iso(),
            "comment": payload.comment,
        },
        *(item.history or []),
    ]
    item.updated_at = utcnow()
    audit(db, "customer.notification.acknowledged", org, user, payload.model_dump(exclude_none=True), item.object_id)
    db.commit()
    response = notification_payload(item)
    await broker.publish("customer.notification.acknowledged", {"serverTime": now_iso(), "notification": response})
    return response


@router.get("/users")
def get_users(
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    org = customer_org_for_user(db, user)
    rows = db.scalars(select(User).where(User.organization_id == org.id, User.role.in_(list(CUSTOMER_ROLE_LABELS)))).all()
    return {"items": [customer_user_payload(item) for item in rows], "roles": CUSTOMER_ROLE_LABELS}


@router.post("/users", status_code=status.HTTP_201_CREATED)
def create_user(
    payload: CreateUserPayload,
    user: Annotated[User, Depends(current_customer_user)],
    db: Annotated[Session, Depends(get_db)],
):
    require_permission(user, "customer:users:manage")
    if payload.role not in CUSTOMER_ROLE_LABELS:
        raise HTTPException(status_code=422, detail="Unknown customer role")
    email = payload.email.lower().strip()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(status_code=409, detail="User with this email already exists")
    org = customer_org_for_user(db, user)
    first_name, last_name = split_name(payload.fullName)
    row = User(
        id=create_object_id("customer-user"),
        email=email,
        password_hash=hash_password(payload.password),
        first_name=first_name,
        last_name=last_name,
        full_name=payload.fullName.strip(),
        role=payload.role,
        role_display=CUSTOMER_ROLE_LABELS[payload.role],
        organization_id=org.id,
        organization_name=org.name,
        organization_type="customer",
        region_id=None,
        permissions=CUSTOMER_PERMISSIONS[payload.role],
    )
    db.add(row)
    audit(db, "customer.user.created", org, user, {"email": email, "role": payload.role})
    db.commit()
    return customer_user_payload(row)
