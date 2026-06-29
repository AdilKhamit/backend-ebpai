from datetime import date, datetime, timezone
from typing import Any

from app.models import Act, Equipment, Inspection, Prescription, SupervisorObject, User


OBJECT_TYPE_LABELS = {
    "equipment": "Оборудование",
    "factory": "Завод",
    "field": "Месторождение",
    "organization_ao": "АО",
    "organization_too": "ТОО",
    "workshop": "Цех",
}


def risk_level(value: int | float | None) -> str:
    score = int(value or 0)
    if score <= 30:
        return "green"
    if score <= 70:
        return "yellow"
    return "red"


def isoformat(value: datetime | None) -> str | None:
    if value is None:
        return None
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def serialize_user(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "full_name": user.full_name,
        "role": user.role,
        "role_display": user.role_display,
        "organization_id": user.organization_id,
        "organization_name": user.organization_name,
        "organization_type": user.organization_type,
        "region_id": int(user.region_id) if str(user.region_id or "").isdigit() else user.region_id,
        "permissions": user.permissions or [],
    }


def serialize_inspector(user: User) -> dict[str, Any]:
    return {
        "id": user.id,
        "fullName": user.full_name,
        "email": user.email,
        "role": user.role,
        "roleDisplay": user.role_display,
        "regionId": int(user.region_id) if str(user.region_id or "").isdigit() else user.region_id,
        "regionName": None,
        "organizationId": user.organization_id,
        "organizationName": user.organization_name,
    }


def serialize_equipment(equipment: Equipment) -> dict[str, Any]:
    payload = {
        "id": equipment.id,
        "name": equipment.name,
        "type": equipment.type,
        "criticality": equipment.criticality,
        "technicalState": equipment.technical_state,
    }
    if equipment.risk_index is not None:
        payload["riskIndex"] = equipment.risk_index
    return payload


def serialize_inspection(inspection: Inspection) -> dict[str, Any]:
    payload = {
        "id": inspection.id,
        "objectId": inspection.object_id,
        "objectName": inspection.object_name,
        "regionId": int(inspection.region_id) if str(inspection.region_id).isdigit() else inspection.region_id,
        "regionName": inspection.region_name,
        "objectOwnerId": inspection.object_owner_id,
        "objectOwnerName": inspection.object_owner_name,
        "riskIndex": inspection.risk_index,
        "priority": inspection.priority,
        "inspectorId": inspection.inspector_id,
        "inspectorName": inspection.inspector_name,
        "plannedDate": inspection.planned_date,
        "scheduledEnd": inspection.scheduled_end,
        "status": inspection.status,
        "trigger": inspection.trigger,
        "localizedTarget": inspection.localized_target,
        "prescriptionId": inspection.prescription_id,
        "prescriptionTitle": inspection.prescription_title,
        "prescriptionStatus": inspection.prescription_status,
        "actId": inspection.act_id,
        "notificationStatus": inspection.notification_status,
        "createdAt": isoformat(inspection.created_at),
        "updatedAt": isoformat(inspection.updated_at),
    }
    return {key: value for key, value in payload.items() if value is not None}


def deadline_meta(deadline: str, status: str) -> tuple[int, str, bool, bool, str]:
    if status == "resolved":
        return 0, "resolved", False, False, "resolved"

    try:
        days_until = (date.fromisoformat(deadline) - date.today()).days
    except ValueError:
        days_until = 0

    if days_until < 0:
        return days_until, "overdue", True, False, "overdue"
    if days_until <= 14:
        return days_until, "due_soon", False, True, status
    return days_until, "on_track", False, False, status


def serialize_prescription(prescription: Prescription) -> dict[str, Any]:
    days, deadline_status, is_overdue, is_due_soon, response_status = deadline_meta(
        prescription.deadline, prescription.status
    )
    return {
        "id": prescription.id,
        "number": prescription.number,
        "title": prescription.title,
        "type": prescription.type,
        "severity": prescription.severity,
        "objectId": prescription.object_id,
        "objectName": prescription.object_name,
        "organizationId": prescription.organization_id,
        "organizationName": prescription.organization_name,
        "regionId": int(prescription.region_id) if str(prescription.region_id).isdigit() else prescription.region_id,
        "regionName": prescription.region_name,
        "description": prescription.description,
        "deadline": prescription.deadline,
        "daysUntilDeadline": days,
        "deadlineStatus": deadline_status,
        "isOverdue": is_overdue,
        "isDueSoon": is_due_soon,
        "status": response_status,
        "assignedToId": prescription.assigned_to_id,
        "assignedToName": prescription.assigned_to_name,
        "reportedById": prescription.reported_by_id,
        "reportedByName": prescription.reported_by_name,
        "escalatedToCentral": prescription.escalated_to_central,
        "escalatedAt": prescription.escalated_at,
        "history": prescription.history or [],
        "createdAt": isoformat(prescription.created_at),
        "updatedAt": isoformat(prescription.updated_at),
    }


def serialize_object(
    obj: SupervisorObject,
    equipment: list[Equipment] | None = None,
    inspections: list[Inspection] | None = None,
    prescriptions: list[Prescription] | None = None,
) -> dict[str, Any]:
    status = risk_level(obj.risk_index)
    hierarchy = obj.hierarchy or {}
    payload: dict[str, Any] = {
        "id": obj.id,
        "type": obj.type,
        "name": obj.name,
        "regionId": int(obj.region_id) if str(obj.region_id).isdigit() else obj.region_id,
        "regionName": obj.region_name,
        "ownerId": obj.owner_id,
        "ownerName": obj.owner_name,
        "geo": {"latitude": obj.latitude, "longitude": obj.longitude},
        "riskIndex": obj.risk_index,
        "status": status,
        "createdAt": isoformat(obj.created_at),
        "personnelCount": obj.personnel_count,
        "lastInspectionDate": obj.last_inspection_date,
        "isNew": obj.is_new,
        "isAcknowledged": obj.is_acknowledged,
        "hierarchy": obj.hierarchy,
        "hazardIndustry": hierarchy.get("hazardIndustry"),
        "hazardType": hierarchy.get("hazardType"),
        "registrationNumber": hierarchy.get("registrationNumber"),
        "declaration": obj.declaration,
        "riskHistory": obj.risk_history or [],
    }
    if equipment is not None:
        payload["equipment"] = [serialize_equipment(item) for item in equipment]
    if inspections is not None:
        payload["inspections"] = [serialize_inspection(item) for item in inspections]
    if prescriptions is not None:
        payload["prescriptions"] = [
            serialize_prescription(item) for item in prescriptions
        ]
    return payload


def serialize_risk(obj: SupervisorObject) -> dict[str, Any]:
    history = obj.risk_history or []
    reasons = history[-1].get("reasons", []) if history else []
    return {
        "id": f"{obj.id}-risk-current",
        "objectId": obj.id,
        "value": obj.risk_index,
        "level": risk_level(obj.risk_index),
        "updatedAt": now_iso(),
        "reasons": reasons,
    }


def serialize_act(act: Act) -> dict[str, Any]:
    return {
        "id": act.id,
        "inspectionId": act.inspection_id,
        "violations": act.violations or [],
        "ecpSignature": act.ecp_signature,
        "attachments": act.attachments or [],
        "createdAt": isoformat(act.created_at),
    }


def object_type_label(object_type: str) -> str:
    return OBJECT_TYPE_LABELS.get(object_type, object_type)
