from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import bearer_token
from app.models import (
    CustomerApplication,
    CustomerDocument,
    CustomerNotification,
    CustomerOrganization,
    Equipment,
    Inspection,
    IntegrationClient,
    IntegrationEvent,
    Organization,
    Prescription,
    Region,
    SupervisorObject,
    User,
)
from app.realtime import broker
from app.security import create_object_id, decode_token, token_hash, utcnow
from app.serializers import now_iso, risk_level, serialize_inspection, serialize_object, serialize_prescription


router = APIRouter(prefix="/integrations", tags=["Integrations"])


def payload_items(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return [item for item in payload if isinstance(item, dict)]
    if isinstance(payload, dict) and isinstance(payload.get("items"), list):
        return [item for item in payload["items"] if isinstance(item, dict)]
    if isinstance(payload, dict):
        return [payload]
    raise HTTPException(status_code=422, detail="Payload must be object or items array")


def integration_actor(
    db: Session,
    x_api_key: str | None,
    authorization: str | None,
) -> str:
    if x_api_key:
        client = db.scalar(
            select(IntegrationClient).where(
                IntegrationClient.api_key_hash == token_hash(x_api_key),
                IntegrationClient.active.is_(True),
            )
        )
        if client:
            return client.id

    if authorization:
        payload = decode_token(bearer_token(authorization))
        user = db.get(User, payload.get("sub"))
        if user and user.role in {"admin", "central_office", "supervisor"}:
            return user.id

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid integration API key or privileged Bearer token is required",
    )


def record_event(db: Session, event: str, source: str, payload: dict[str, Any]) -> None:
    db.add(
        IntegrationEvent(
            id=create_object_id("evt"),
            event=event,
            source=source,
            payload=payload,
            status="accepted",
        )
    )


def next_number(db: Session, model: type, prefix: str) -> str:
    year = utcnow().year
    count = db.scalar(select(func.count()).select_from(model)) or 0
    return f"{prefix}-{year}-{count + 1:04d}"


def ensure_customer_common_organization(db: Session, org: CustomerOrganization) -> None:
    organization = db.get(Organization, org.id)
    if organization:
        organization.name = org.name
        organization.type = "industrial"
        return
    db.add(Organization(id=org.id, name=org.name, type="industrial"))


def first_float(default: float, *values: Any) -> float:
    for value in values:
        if value is not None and value != "":
            return float(value)
    return default


def object_coordinates(item: dict[str, Any]) -> tuple[float, float]:
    geo = item.get("geo") or {}
    latitude = first_float(48.2, geo.get("latitude"), item.get("latitude"))
    longitude = first_float(67.3, geo.get("longitude"), item.get("longitude"))
    if latitude < -90 or latitude > 90:
        raise HTTPException(
            status_code=422,
            detail="geo.latitude must be between -90 and 90 for map display",
        )
    if longitude < -180 or longitude > 180:
        raise HTTPException(
            status_code=422,
            detail="geo.longitude must be between -180 and 180 for map display",
        )
    return latitude, longitude


def document_size(value: Any) -> int:
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def ensure_region(db: Session, region_id: str, region_name: str, geo: dict | None) -> Region:
    region = db.get(Region, region_id)
    if region:
        return region
    latitude = float((geo or {}).get("latitude") or 48.2)
    longitude = float((geo or {}).get("longitude") or 67.3)
    region = Region(
        id=region_id,
        name=region_name,
        center_latitude=latitude,
        center_longitude=longitude,
        zoom=7,
    )
    db.add(region)
    return region


def ensure_organization(db: Session, owner_id: str, owner_name: str) -> Organization:
    organization = db.get(Organization, owner_id)
    if organization:
        return organization
    organization = Organization(id=owner_id, name=owner_name, type="industrial")
    db.add(organization)
    return organization


@router.post("/objects/import", status_code=status.HTTP_201_CREATED)
async def import_objects(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    imported = []
    for item in payload_items(payload):
        geo = item.get("geo") or {}
        latitude, longitude = object_coordinates(item)
        region_id = str(item.get("regionId") or item.get("region_id") or "unknown")
        region_name = item.get("regionName") or item.get("region_name") or "Регион не указан"
        owner_id = item.get("ownerId") or item.get("owner_id") or item.get("organizationId") or "unknown-owner"
        owner_name = item.get("ownerName") or item.get("owner_name") or item.get("organizationName") or "Владелец не указан"
        risk_index = int(item.get("riskIndex") or item.get("risk_index") or 0)

        ensure_region(db, region_id, region_name, {"latitude": latitude, "longitude": longitude})
        ensure_organization(db, owner_id, owner_name)

        object_id = item.get("id") or create_object_id("obj")
        obj = db.get(SupervisorObject, object_id)
        if not obj:
            obj = SupervisorObject(
                id=object_id,
                type=item.get("type") or item.get("object_type") or "factory",
                name=item.get("name") or item.get("objectName") or "Новый объект",
                region_id=region_id,
                region_name=region_name,
                owner_id=owner_id,
                owner_name=owner_name,
                latitude=latitude,
                longitude=longitude,
                risk_index=risk_index,
                status=risk_level(risk_index),
                personnel_count=int(item.get("personnelCount") or item.get("personnel_count") or 0),
                last_inspection_date=item.get("lastInspectionDate") or item.get("last_inspection_date"),
                is_new=True,
                is_acknowledged=False,
                hierarchy=item.get("hierarchy"),
                declaration=item.get("declaration"),
                risk_history=[
                    {
                        "id": create_object_id(f"{object_id}-risk"),
                        "objectId": object_id,
                        "value": risk_index,
                        "level": risk_level(risk_index),
                        "updatedAt": now_iso(),
                        "reasons": item.get("riskReasons") or ["Импорт из внешней платформы"],
                    }
                ],
            )
            db.add(obj)
        else:
            obj.name = item.get("name") or obj.name
            obj.type = item.get("type") or item.get("object_type") or obj.type
            obj.region_id = region_id
            obj.region_name = region_name
            obj.owner_id = owner_id
            obj.owner_name = owner_name
            obj.latitude = latitude
            obj.longitude = longitude
            obj.risk_index = risk_index
            obj.status = risk_level(risk_index)
            obj.updated_at = utcnow()
        imported.append(obj)
        record_event(db, "object.imported", source, item)

    db.commit()
    response_items = [serialize_object(item) for item in imported]
    for item in response_items:
        await broker.publish("object.created", {"serverTime": now_iso(), "object": item})
    return {"items": response_items, "total": len(response_items)}


@router.post("/customer-applications/import", status_code=status.HTTP_201_CREATED)
async def import_customer_applications(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    imported = []
    notifications = []
    documents = []

    for item in payload_items(payload):
        customer_bin = "".join(ch for ch in str(item.get("customerBin") or item.get("bin") or "") if ch.isdigit())
        org = None
        if customer_bin:
            org = db.scalar(select(CustomerOrganization).where(CustomerOrganization.bin == customer_bin))
        if not org and item.get("customerId"):
            org = db.get(CustomerOrganization, str(item["customerId"]))
        if not org:
            raise HTTPException(status_code=404, detail="Customer organization not found")

        ensure_customer_common_organization(db, org)

        object_id = str(item.get("objectId") or create_object_id("obj-executor"))
        obj = db.get(SupervisorObject, object_id)
        if obj and obj.owner_id != org.id:
            raise HTTPException(status_code=409, detail="Object belongs to another organization")
        if not obj:
            geo = item.get("geo") or {}
            latitude = first_float(48.2, geo.get("latitude"), item.get("latitude"))
            longitude = first_float(67.3, geo.get("longitude"), item.get("longitude"))
            region_id = str(item.get("regionId") or "unknown")
            region_name = item.get("regionName") or "Регион не указан"
            ensure_region(db, region_id, region_name, {"latitude": latitude, "longitude": longitude})
            obj = SupervisorObject(
                id=object_id,
                type=item.get("objectType") or item.get("type") or "hazardous_object",
                name=item.get("objectName") or item.get("name") or "Объект по заявке исполнителя",
                region_id=region_id,
                region_name=region_name,
                owner_id=org.id,
                owner_name=org.name,
                latitude=latitude,
                longitude=longitude,
                risk_index=int(item.get("riskIndex") or 0),
                status=risk_level(item.get("riskIndex") or 0),
                personnel_count=int(item.get("personnelCount") or 0),
                last_inspection_date=item.get("inspectionDate"),
                is_new=True,
                is_acknowledged=False,
                hierarchy={
                    "companyId": org.id,
                    "companyName": org.name,
                    "companyBin": org.bin,
                    "hazardIndustry": item.get("objectType") or item.get("type"),
                    "executorRequestId": item.get("executorRequestId"),
                    "contractNumber": item.get("contractNumber"),
                },
                risk_history=[],
            )
            db.add(obj)
        else:
            obj.name = item.get("objectName") or item.get("name") or obj.name
            obj.type = item.get("objectType") or item.get("type") or obj.type
            obj.updated_at = utcnow()

        application_id = str(item.get("id") or create_object_id("app-executor"))
        executor_documents = [doc for doc in item.get("documents", []) if isinstance(doc, dict)]
        document_ids = []
        attachments = []
        imported_documents = []
        submitted_by = item.get("executorName") or item.get("executorOrganizationName") or source

        for doc in executor_documents:
            document_id = str(doc.get("id") or doc.get("documentId") or create_object_id("doc-executor"))
            file_name = str(doc.get("fileName") or doc.get("name") or document_id)
            document_type = str(doc.get("documentType") or doc.get("type") or "executor_document")
            document_ids.append(document_id)
            attachments.append(
                {
                    "id": document_id,
                    "fileName": file_name,
                    "documentType": document_type,
                    "contractNumber": doc.get("contractNumber") or item.get("contractNumber"),
                    "url": doc.get("url") or "",
                    "uploadedAt": doc.get("uploadedAt"),
                }
            )

            document = db.get(CustomerDocument, document_id)
            if not document:
                document = CustomerDocument(
                    id=document_id,
                    organization_id=org.id,
                    object_id=obj.id,
                    equipment_id=doc.get("equipmentId") or item.get("equipmentId"),
                    application_id=application_id,
                    conclusion_id=doc.get("conclusionId"),
                    notification_id=None,
                    document_type=document_type,
                    file_name=file_name,
                    stored_name=str(doc.get("storedName") or doc.get("stored_name") or file_name),
                    mime_type=doc.get("mimeType") or doc.get("mime_type"),
                    size=document_size(doc.get("size") or doc.get("fileSize")),
                    url=str(doc.get("url") or ""),
                    hash=doc.get("hash") or doc.get("sha256"),
                    status="customer_review",
                    parse_status=str(doc.get("parseStatus") or "not_required"),
                    uploaded_by_id=str(item.get("executorId") or source),
                    uploaded_by_name=str(submitted_by),
                    comments=[],
                    versions=[],
                )
                db.add(document)
            else:
                if document.organization_id != org.id:
                    raise HTTPException(status_code=409, detail="Document belongs to another organization")
                document.object_id = obj.id
                document.equipment_id = doc.get("equipmentId") or item.get("equipmentId") or document.equipment_id
                document.application_id = application_id
                document.document_type = document_type
                document.file_name = file_name
                document.stored_name = str(doc.get("storedName") or doc.get("stored_name") or document.stored_name or file_name)
                document.mime_type = doc.get("mimeType") or doc.get("mime_type") or document.mime_type
                document.size = document_size(doc.get("size") or doc.get("fileSize") or document.size)
                document.url = str(doc.get("url") or document.url or "")
                document.hash = doc.get("hash") or doc.get("sha256") or document.hash
                document.status = "customer_review"
                document.uploaded_by_id = str(item.get("executorId") or source)
                document.uploaded_by_name = str(submitted_by)

            document.comments = [
                *(document.comments or []),
                {
                    "id": create_object_id("comment"),
                    "action": "submitted_by_executor",
                    "authorId": str(item.get("executorId") or source),
                    "authorName": str(submitted_by),
                    "text": item.get("comment") or "Document submitted by executor for customer review",
                    "createdAt": now_iso(),
                },
            ]
            document.versions = [
                *(document.versions or []),
                {
                    "version": len(document.versions or []) + 1,
                    "source": "executor",
                    "uploadedAt": doc.get("uploadedAt") or now_iso(),
                    "fileName": file_name,
                    "url": doc.get("url") or "",
                },
            ]
            imported_documents.append(document)

        application = CustomerApplication(
            id=application_id,
            organization_id=org.id,
            object_id=obj.id,
            equipment_id=item.get("equipmentId"),
            number=next_number(db, CustomerApplication, "APP"),
            reason=item.get("reason") or "Заявка направлена исполнителем",
            inspection_type=item.get("inspectionType") or "executor_request",
            desired_date=item.get("inspectionDate") or item.get("desiredDate"),
            problem_description=item.get("problemDescription") or item.get("objectName") or obj.name,
            contact_person=item.get("executorName"),
            access_conditions=item.get("accessConditions"),
            comment=item.get("comment") or item.get("contractNumber"),
            status=item.get("status") or "customer_review",
            documents=document_ids,
            history=[
                {
                    "id": create_object_id("hist"),
                    "action": "imported_from_executor",
                    "authorId": source,
                    "authorName": item.get("executorName") or source,
                    "createdAt": now_iso(),
                    "executorRequestId": item.get("executorRequestId"),
                }
            ],
        )
        db.add(application)

        notification = CustomerNotification(
            id=create_object_id("notif"),
            organization_id=org.id,
            object_id=obj.id,
            number=next_number(db, CustomerNotification, "NOTIF"),
            sender=item.get("executorOrganizationName") or item.get("executorName") or "Кабинет исполнителя",
            type="executor_application",
            title="Новая заявка от исполнителя",
            text=f"{application.number}: {obj.name}",
            due_date=item.get("inspectionDate"),
            priority="normal",
            status="new",
            attachments=attachments,
            history=[
                {
                    "id": create_object_id("hist"),
                    "action": "created",
                    "authorId": source,
                    "authorName": item.get("executorName") or source,
                    "createdAt": now_iso(),
                }
            ],
        )
        db.add(notification)

        record_event(db, "customer.application.imported", source, item)
        imported.append(application)
        notifications.append(notification)
        documents.extend(imported_documents)

    db.commit()

    response_items = [
        {
            "id": item.id,
            "organizationId": item.organization_id,
            "objectId": item.object_id,
            "number": item.number,
            "status": item.status,
            "documents": item.documents or [],
            "createdAt": item.created_at.isoformat(),
        }
        for item in imported
    ]
    response_notifications = [
        {
            "id": item.id,
            "organizationId": item.organization_id,
            "objectId": item.object_id,
            "number": item.number,
            "type": item.type,
            "title": item.title,
            "text": item.text,
            "status": item.status,
            "attachments": item.attachments or [],
            "createdAt": item.created_at.isoformat(),
        }
        for item in notifications
    ]
    response_documents = [
        {
            "id": item.id,
            "organizationId": item.organization_id,
            "objectId": item.object_id,
            "applicationId": item.application_id,
            "documentType": item.document_type,
            "fileName": item.file_name,
            "url": item.url,
            "status": item.status,
            "uploadedAt": item.uploaded_at.isoformat(),
        }
        for item in documents
    ]
    for item in response_items:
        await broker.publish("customer.application.submitted", {"serverTime": now_iso(), "application": item})
    for item in response_notifications:
        await broker.publish("customer.notification.created", {"serverTime": now_iso(), "notification": item})
    for item in response_documents:
        await broker.publish("customer.document.submitted", {"serverTime": now_iso(), "document": item})
    return {
        "items": response_items,
        "notifications": response_notifications,
        "documents": response_documents,
        "total": len(response_items),
    }


@router.post("/equipment/import", status_code=status.HTTP_201_CREATED)
def import_equipment(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    imported = []
    for item in payload_items(payload):
        object_id = item.get("objectId") or item.get("object_id")
        if not object_id or not db.get(SupervisorObject, object_id):
            raise HTTPException(status_code=404, detail=f"Object {object_id} not found")
        equipment = Equipment(
            id=item.get("id") or create_object_id("eq"),
            object_id=object_id,
            name=item.get("name") or "Оборудование",
            type=item.get("type") or "Оборудование",
            criticality=item.get("criticality") or "medium",
            risk_index=item.get("riskIndex") or item.get("risk_index"),
            technical_state=item.get("technicalState") or item.get("technical_state"),
        )
        db.add(equipment)
        imported.append(equipment)
        record_event(db, "equipment.imported", source, item)
    db.commit()
    return {"items": [{"id": item.id, "objectId": item.object_id} for item in imported], "total": len(imported)}


@router.post("/prescriptions/import", status_code=status.HTTP_201_CREATED)
async def import_prescriptions(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    imported = []
    for item in payload_items(payload):
        obj = db.get(SupervisorObject, item.get("objectId") or item.get("object_id"))
        if not obj:
            raise HTTPException(status_code=404, detail="Object not found")
        prescription = Prescription(
            id=item.get("id") or create_object_id("presc"),
            number=item.get("number") or f"PRESC-{now_iso()}",
            title=item.get("title") or "Импортированное предписание",
            type=item.get("type") or "integration",
            severity=item.get("severity") or "medium",
            object_id=obj.id,
            object_name=obj.name,
            organization_id=obj.owner_id,
            organization_name=obj.owner_name,
            region_id=obj.region_id,
            region_name=obj.region_name,
            description=item.get("description") or "Предписание импортировано из внешней системы.",
            deadline=item.get("deadline") or utcnow().date().isoformat(),
            status=item.get("status") or "created",
            deadline_status=item.get("deadlineStatus") or item.get("deadline_status") or "on_track",
            history=[
                {
                    "id": create_object_id("hist"),
                    "authorId": source,
                    "authorName": source,
                    "action": "imported",
                    "createdAt": now_iso(),
                    "nextStatus": item.get("status") or "created",
                }
            ],
        )
        db.add(prescription)
        imported.append(prescription)
        record_event(db, "prescription.imported", source, item)
    db.commit()
    response_items = [serialize_prescription(item) for item in imported]
    for item in response_items:
        await broker.publish("prescription.updated", {"serverTime": now_iso(), "prescription": item})
    return {"items": response_items, "total": len(response_items)}


@router.post("/inspections/import", status_code=status.HTTP_201_CREATED)
def import_inspections(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    imported = []
    for item in payload_items(payload):
        obj = db.get(SupervisorObject, item.get("objectId") or item.get("object_id"))
        if not obj:
            raise HTTPException(status_code=404, detail="Object not found")
        inspection = Inspection(
            id=item.get("id") or create_object_id("insp"),
            object_id=obj.id,
            object_name=obj.name,
            region_id=obj.region_id,
            region_name=obj.region_name,
            object_owner_id=obj.owner_id,
            object_owner_name=obj.owner_name,
            risk_index=obj.risk_index,
            priority=item.get("priority") or "normal",
            inspector_id=item.get("inspectorId") or item.get("inspector_id") or source,
            inspector_name=item.get("inspectorName") or item.get("inspector_name") or source,
            planned_date=item.get("plannedDate") or item.get("planned_date") or utcnow().date().isoformat(),
            scheduled_end=item.get("scheduledEnd") or item.get("scheduled_end"),
            status=item.get("status") or "planned",
            trigger=item.get("trigger") or "scheduled",
            localized_target=item.get("localizedTarget") or item.get("localized_target"),
            prescription_id=item.get("prescriptionId") or item.get("prescription_id"),
            notification_status="pending",
        )
        db.add(inspection)
        imported.append(inspection)
        record_event(db, "inspection.imported", source, item)
    db.commit()
    return {"items": [serialize_inspection(item) for item in imported], "total": len(imported)}


@router.post("/declarations/import", status_code=status.HTTP_201_CREATED)
def import_declarations(
    db: Annotated[Session, Depends(get_db)],
    payload: Annotated[Any, Body()],
    x_api_key: Annotated[str | None, Header(alias="X-API-Key")] = None,
    authorization: Annotated[str | None, Header()] = None,
):
    source = integration_actor(db, x_api_key, authorization)
    updated = []
    for item in payload_items(payload):
        object_id = item.get("objectId") or item.get("object_id")
        obj = db.get(SupervisorObject, object_id)
        if not obj:
            raise HTTPException(status_code=404, detail="Object not found")
        obj.declaration = item.get("declaration") or {
            "id": item.get("id") or create_object_id("decl"),
            "status": item.get("status") or "submitted",
            "submittedAt": item.get("submittedAt") or item.get("submitted_at") or now_iso(),
            "approvedAt": item.get("approvedAt") or item.get("approved_at"),
            "sourceDocumentId": item.get("sourceDocumentId") or item.get("source_document_id"),
        }
        obj.updated_at = utcnow()
        updated.append(obj)
        record_event(db, "declaration.imported", source, item)
    db.commit()
    return {"items": [serialize_object(item) for item in updated], "total": len(updated)}
