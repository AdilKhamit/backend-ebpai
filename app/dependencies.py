from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import User
from app.security import decode_token


def bearer_token(authorization: str | None) -> str:
    if not authorization:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authorization header is required",
        )

    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Bearer token is required",
        )

    return token


def get_current_user(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    payload = decode_token(bearer_token(authorization))
    user_id = payload.get("sub")
    user = db.get(User, user_id)

    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is not active",
        )

    return user


def get_optional_current_user(
    db: Annotated[Session, Depends(get_db)],
    authorization: Annotated[str | None, Header()] = None,
) -> User | None:
    if not authorization:
        return None
    return get_current_user(db, authorization)


def can_access_region(user: User, region_id: str | None) -> bool:
    if user.role in {"admin", "central_office", "supervisor"}:
        return True
    if user.role == "regional_inspector":
        return region_id is not None and str(region_id) == str(user.region_id)
    if user.region_id:
        return region_id is not None and str(region_id) == str(user.region_id)
    return True


def ensure_region_access(user: User, region_id: str | None) -> None:
    if not can_access_region(user, region_id):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access to this region is forbidden",
        )


def require_any_permission(user: User, permissions: set[str]) -> None:
    if user.role == "admin":
        return
    if not permissions.intersection(set(user.permissions or [])):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Permission denied",
        )
