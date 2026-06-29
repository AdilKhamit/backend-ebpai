from datetime import datetime, timezone

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, JSON, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    email: Mapped[str] = mapped_column(String, unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String)
    first_name: Mapped[str] = mapped_column(String)
    last_name: Mapped[str] = mapped_column(String)
    full_name: Mapped[str] = mapped_column(String)
    role: Mapped[str] = mapped_column(String, index=True)
    role_display: Mapped[str] = mapped_column(String)
    organization_id: Mapped[str | None] = mapped_column(String, nullable=True)
    organization_name: Mapped[str | None] = mapped_column(String, nullable=True)
    organization_type: Mapped[str | None] = mapped_column(String, nullable=True)
    region_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    permissions: Mapped[list[str]] = mapped_column(JSON, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    token_hash: Mapped[str] = mapped_column(String, unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Organization(Base):
    __tablename__ = "organizations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    type: Mapped[str] = mapped_column(String, default="industrial")


class Region(Base):
    __tablename__ = "regions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    center_latitude: Mapped[float] = mapped_column(Float)
    center_longitude: Mapped[float] = mapped_column(Float)
    zoom: Mapped[int] = mapped_column(Integer, default=7)


class SupervisorObject(Base):
    __tablename__ = "objects"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    type: Mapped[str] = mapped_column(String, index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    region_id: Mapped[str] = mapped_column(String, ForeignKey("regions.id"), index=True)
    region_name: Mapped[str] = mapped_column(String)
    owner_id: Mapped[str] = mapped_column(String, ForeignKey("organizations.id"), index=True)
    owner_name: Mapped[str] = mapped_column(String)
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    risk_index: Mapped[int] = mapped_column(Integer, default=0, index=True)
    status: Mapped[str] = mapped_column(String, default="green", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    personnel_count: Mapped[int] = mapped_column(Integer, default=0)
    last_inspection_date: Mapped[str | None] = mapped_column(String, nullable=True)
    is_new: Mapped[bool] = mapped_column(Boolean, default=True)
    is_acknowledged: Mapped[bool] = mapped_column(Boolean, default=False)
    hierarchy: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    declaration: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    risk_history: Mapped[list[dict]] = mapped_column(JSON, default=list)

    equipment: Mapped[list["Equipment"]] = relationship(
        back_populates="object", cascade="all, delete-orphan"
    )


class Equipment(Base):
    __tablename__ = "equipment"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), index=True)
    name: Mapped[str] = mapped_column(String)
    type: Mapped[str] = mapped_column(String, default="Оборудование")
    criticality: Mapped[str] = mapped_column(String, default="medium")
    risk_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    technical_state: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)

    object: Mapped[SupervisorObject] = relationship(back_populates="equipment")


class Prescription(Base):
    __tablename__ = "prescriptions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    number: Mapped[str] = mapped_column(String, unique=True)
    title: Mapped[str] = mapped_column(String)
    type: Mapped[str] = mapped_column(String)
    severity: Mapped[str] = mapped_column(String)
    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), index=True)
    object_name: Mapped[str] = mapped_column(String)
    organization_id: Mapped[str] = mapped_column(String, index=True)
    organization_name: Mapped[str] = mapped_column(String)
    region_id: Mapped[str] = mapped_column(String, index=True)
    region_name: Mapped[str] = mapped_column(String)
    description: Mapped[str] = mapped_column(Text)
    deadline: Mapped[str] = mapped_column(String)
    status: Mapped[str] = mapped_column(String, default="created", index=True)
    deadline_status: Mapped[str] = mapped_column(String, default="on_track", index=True)
    assigned_to_id: Mapped[str | None] = mapped_column(String, nullable=True)
    assigned_to_name: Mapped[str | None] = mapped_column(String, nullable=True)
    reported_by_id: Mapped[str | None] = mapped_column(String, nullable=True)
    reported_by_name: Mapped[str | None] = mapped_column(String, nullable=True)
    escalated_to_central: Mapped[bool] = mapped_column(Boolean, default=False)
    escalated_at: Mapped[str | None] = mapped_column(String, nullable=True)
    history: Mapped[list[dict]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Inspection(Base):
    __tablename__ = "inspections"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), index=True)
    object_name: Mapped[str] = mapped_column(String)
    region_id: Mapped[str] = mapped_column(String, index=True)
    region_name: Mapped[str] = mapped_column(String)
    object_owner_id: Mapped[str | None] = mapped_column(String, nullable=True)
    object_owner_name: Mapped[str | None] = mapped_column(String, nullable=True)
    risk_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    priority: Mapped[str | None] = mapped_column(String, nullable=True)
    inspector_id: Mapped[str] = mapped_column(String, index=True)
    inspector_name: Mapped[str | None] = mapped_column(String, nullable=True)
    planned_date: Mapped[str] = mapped_column(String)
    scheduled_end: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="planned", index=True)
    trigger: Mapped[str] = mapped_column(String, index=True)
    localized_target: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    prescription_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    prescription_title: Mapped[str | None] = mapped_column(String, nullable=True)
    prescription_status: Mapped[str | None] = mapped_column(String, nullable=True)
    act_id: Mapped[str | None] = mapped_column(String, nullable=True)
    notification_status: Mapped[str | None] = mapped_column(String, default="pending")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class Act(Base):
    __tablename__ = "acts"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    inspection_id: Mapped[str] = mapped_column(ForeignKey("inspections.id"), index=True)
    violations: Mapped[list[dict]] = mapped_column(JSON, default=list)
    attachments: Mapped[list[dict]] = mapped_column(JSON, default=list)
    ecp_signature: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IntegrationClient(Base):
    __tablename__ = "integration_clients"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    name: Mapped[str] = mapped_column(String)
    api_key_hash: Mapped[str] = mapped_column(String, unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSON, default=list)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class IntegrationEvent(Base):
    __tablename__ = "integration_events"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    event: Mapped[str] = mapped_column(String, index=True)
    source: Mapped[str] = mapped_column(String, default="api")
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String, default="accepted")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerOrganization(Base):
    __tablename__ = "customer_organizations"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    bin: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String)
    short_name: Mapped[str | None] = mapped_column(String, nullable=True)
    legal_address: Mapped[dict] = mapped_column(JSON, default=dict)
    actual_address: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    industry: Mapped[str | None] = mapped_column(String, nullable=True)
    contact_person: Mapped[str | None] = mapped_column(String, nullable=True)
    contact_phone: Mapped[str | None] = mapped_column(String, nullable=True)
    contact_email: Mapped[str | None] = mapped_column(String, nullable=True)
    website: Mapped[str | None] = mapped_column(String, nullable=True)
    director_name: Mapped[str | None] = mapped_column(String, nullable=True)
    chief_engineer_name: Mapped[str | None] = mapped_column(String, nullable=True)
    safety_responsible_name: Mapped[str | None] = mapped_column(String, nullable=True)
    employee_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    production_site_count: Mapped[int | None] = mapped_column(Integer, nullable=True)
    logo_url: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerObjectDetails(Base):
    __tablename__ = "customer_objects"

    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    registration_number: Mapped[str | None] = mapped_column(String, nullable=True)
    address: Mapped[dict] = mapped_column(JSON, default=dict)
    production_site: Mapped[str | None] = mapped_column(String, nullable=True)
    workshop: Mapped[str | None] = mapped_column(String, nullable=True)
    commissioning_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    purpose: Mapped[str | None] = mapped_column(Text, nullable=True)
    responsible_person: Mapped[str | None] = mapped_column(String, nullable=True)
    operation_status: Mapped[str | None] = mapped_column(String, nullable=True)
    last_diagnostic_date: Mapped[str | None] = mapped_column(String, nullable=True)
    next_diagnostic_date: Mapped[str | None] = mapped_column(String, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    photo_urls: Mapped[list[str]] = mapped_column(JSON, default=list)
    document_count: Mapped[int] = mapped_column(Integer, default=0)
    lifecycle_status: Mapped[str] = mapped_column(String, default="draft", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerEquipmentDetails(Base):
    __tablename__ = "customer_equipment"

    equipment_id: Mapped[str] = mapped_column(ForeignKey("equipment.id"), primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    inventory_number: Mapped[str | None] = mapped_column(String, nullable=True)
    serial_number: Mapped[str | None] = mapped_column(String, nullable=True)
    installation_place: Mapped[str | None] = mapped_column(String, nullable=True)
    manufacturer: Mapped[str | None] = mapped_column(String, nullable=True)
    model: Mapped[str | None] = mapped_column(String, nullable=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    commissioning_date: Mapped[str | None] = mapped_column(String, nullable=True)
    next_diagnostic_date: Mapped[str | None] = mapped_column(String, nullable=True)
    responsible_person: Mapped[str | None] = mapped_column(String, nullable=True)
    has_passport: Mapped[bool] = mapped_column(Boolean, default=False)
    document_count: Mapped[int] = mapped_column(Integer, default=0)
    operation_status: Mapped[str] = mapped_column(String, default="operating", index=True)
    technical_parameters: Mapped[dict] = mapped_column(JSON, default=dict)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerApplication(Base):
    __tablename__ = "customer_applications"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), index=True)
    equipment_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    number: Mapped[str] = mapped_column(String, unique=True, index=True)
    reason: Mapped[str] = mapped_column(String)
    inspection_type: Mapped[str] = mapped_column(String)
    desired_date: Mapped[str | None] = mapped_column(String, nullable=True)
    problem_description: Mapped[str | None] = mapped_column(Text, nullable=True)
    contact_person: Mapped[str | None] = mapped_column(String, nullable=True)
    access_conditions: Mapped[str | None] = mapped_column(Text, nullable=True)
    comment: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String, default="created", index=True)
    documents: Mapped[list[str]] = mapped_column(JSON, default=list)
    history: Mapped[list[dict]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerConclusion(Base):
    __tablename__ = "customer_conclusions"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    object_id: Mapped[str] = mapped_column(ForeignKey("objects.id"), index=True)
    application_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    number: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="uploaded", index=True)
    risk_index: Mapped[int | None] = mapped_column(Integer, nullable=True)
    document_ids: Mapped[list[str]] = mapped_column(JSON, default=list)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerDocument(Base):
    __tablename__ = "customer_documents"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    object_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    equipment_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    application_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    conclusion_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    notification_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    document_type: Mapped[str] = mapped_column(String, index=True)
    file_name: Mapped[str] = mapped_column(String)
    stored_name: Mapped[str] = mapped_column(String)
    mime_type: Mapped[str | None] = mapped_column(String, nullable=True)
    size: Mapped[int] = mapped_column(Integer, default=0)
    url: Mapped[str] = mapped_column(String)
    hash: Mapped[str | None] = mapped_column(String, nullable=True)
    status: Mapped[str] = mapped_column(String, default="uploaded", index=True)
    parse_status: Mapped[str] = mapped_column(String, default="not_required", index=True)
    uploaded_by_id: Mapped[str | None] = mapped_column(String, nullable=True)
    uploaded_by_name: Mapped[str | None] = mapped_column(String, nullable=True)
    comments: Mapped[list[dict]] = mapped_column(JSON, default=list)
    versions: Mapped[list[dict]] = mapped_column(JSON, default=list)
    uploaded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class CustomerNotification(Base):
    __tablename__ = "customer_notifications"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    organization_id: Mapped[str] = mapped_column(ForeignKey("customer_organizations.id"), index=True)
    object_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    equipment_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    number: Mapped[str] = mapped_column(String, unique=True, index=True)
    sender: Mapped[str] = mapped_column(String, default="Комитет промышленной безопасности")
    type: Mapped[str] = mapped_column(String, index=True)
    title: Mapped[str] = mapped_column(String)
    text: Mapped[str] = mapped_column(Text)
    due_date: Mapped[str | None] = mapped_column(String, nullable=True)
    priority: Mapped[str] = mapped_column(String, default="normal", index=True)
    status: Mapped[str] = mapped_column(String, default="new", index=True)
    assigned_to_id: Mapped[str | None] = mapped_column(String, nullable=True)
    assigned_to_name: Mapped[str | None] = mapped_column(String, nullable=True)
    attachments: Mapped[list[dict]] = mapped_column(JSON, default=list)
    response: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    history: Mapped[list[dict]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    acknowledged_at: Mapped[str | None] = mapped_column(String, nullable=True)


class CustomerAuditLog(Base):
    __tablename__ = "customer_audit_log"

    id: Mapped[str] = mapped_column(String, primary_key=True)
    actor_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    actor_role: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    organization_bin: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    action: Mapped[str] = mapped_column(String, index=True)
    object_id: Mapped[str | None] = mapped_column(String, nullable=True, index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
