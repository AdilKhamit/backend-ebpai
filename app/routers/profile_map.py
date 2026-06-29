from typing import Annotated, Any

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import Region, SupervisorObject, User
from app.region_reference import reference_payloads
from app.serializers import object_type_label, risk_level


router = APIRouter(tags=["Profile Map"])


HAZARD_INDUSTRY_LABELS = {
    "mining_geology": "Горная и геологоразведочная работа",
    "oil_gas": "Нефтяная и газовая отрасль",
    "chemical": "Химическая отрасль",
    "metallurgy": "Металлургическая отрасль",
    "explosive": "Взрывные работы и другие опасные производственные процессы",
}


def object_feature(obj: SupervisorObject) -> dict[str, Any]:
    hierarchy = obj.hierarchy or {}
    hazard_industry = hierarchy.get("hazardIndustry")
    sector_name = HAZARD_INDUSTRY_LABELS.get(hazard_industry, object_type_label(obj.type))
    return {
        "type": "Feature",
        "id": obj.id,
        "geometry": {
            "type": "Point",
            "coordinates": [obj.longitude, obj.latitude],
        },
        "properties": {
            "id": obj.id,
            "name": obj.name,
            "object_name": obj.name,
            "owner_org_id": obj.owner_id,
            "owner_org_name": obj.owner_name,
            "owner_name": obj.owner_name,
            "region_id": obj.region_id,
            "region_name": obj.region_name,
            "object_type": obj.type,
            "object_type_name": object_type_label(obj.type),
            "hazard_industry": hazard_industry,
            "hazard_type": hierarchy.get("hazardType"),
            "registration_number": hierarchy.get("registrationNumber"),
            "sector_value": hazard_industry or obj.type,
            "sector_name": sector_name,
            "risk_index": obj.risk_index,
            "risk_level": risk_level(obj.risk_index),
            "next_inspection_date": obj.last_inspection_date,
        },
    }


def scoped_query(user: User):
    query = select(SupervisorObject)
    if user.role == "regional_inspector" and user.region_id:
        query = query.where(SupervisorObject.region_id == str(user.region_id))
    elif user.role == "state_inspector" and user.region_id:
        query = query.where(SupervisorObject.region_id == str(user.region_id))
    return query


def apply_map_filters(query, region: str | None, object_type: str | None):
    if region and region != "all":
        query = query.where(SupervisorObject.region_id == str(region))
    if object_type and object_type != "all":
        query = query.where(SupervisorObject.type == str(object_type))
    return query


@router.get("/objects/map/")
def objects_map(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
    region: str | None = None,
    object_type: str | None = None,
):
    query = apply_map_filters(scoped_query(user), region, object_type)
    objects = db.scalars(query).all()
    return {"type": "FeatureCollection", "features": [object_feature(item) for item in objects]}


@router.get("/objects/risks-map/")
def risks_map(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    objects = db.scalars(scoped_query(user)).all()
    return {"type": "FeatureCollection", "features": [object_feature(item) for item in objects]}


@router.get("/objects/risks-by-region/")
def risks_by_region(
    db: Annotated[Session, Depends(get_db)],
    user: Annotated[User, Depends(get_current_user)],
):
    objects = db.scalars(scoped_query(user)).all()
    region_map: dict[str, dict[str, Any]] = {}
    for obj in objects:
        current = region_map.setdefault(
            obj.region_id,
            {
                "region_name": obj.region_name,
                "values": [],
                "high_risk_count": 0,
                "object_count": 0,
            },
        )
        current["values"].append(obj.risk_index)
        current["high_risk_count"] += 1 if risk_level(obj.risk_index) == "red" else 0
        current["object_count"] += 1

    items = []
    for region in region_map.values():
        values = region.pop("values")
        items.append(
            {
                **region,
                "risk_index": round(sum(values) / len(values)) if values else None,
            }
        )
    return {"items": items}


@router.get("/reference/regions/")
def reference_regions(db: Annotated[Session, Depends(get_db)]):
    return {
        "items": reference_payloads(),
    }


@router.get("/reference/object-types/")
def reference_object_types(db: Annotated[Session, Depends(get_db)]):
    object_types = db.scalars(
        select(SupervisorObject.type).distinct().order_by(SupervisorObject.type.asc())
    ).all()
    return {
        "items": [
            {"label": object_type_label(item), "value": item, "code": item}
            for item in object_types
        ]
    }
