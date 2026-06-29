from datetime import timedelta, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models import RefreshToken, User
from app.security import (
    create_access_token,
    create_object_id,
    create_refresh_token_value,
    token_hash,
    utcnow,
    verify_password,
)
from app.serializers import serialize_user
from app.settings import get_settings


router = APIRouter(prefix="/auth", tags=["Auth"])


class LoginRequest(BaseModel):
    email: str
    password: str
    device_id: str | None = None
    device_info: str | None = None


class RefreshRequest(BaseModel):
    refresh_token: str | None = None
    device_id: str | None = None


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


def token_response(db: Session, user: User, include_user: bool = True) -> dict:
    refresh_token = create_refresh_token(db, user)
    db.commit()
    payload = {
        "access_token": create_access_token(user),
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": get_settings().access_token_minutes * 60,
    }
    if include_user:
        payload["user"] = serialize_user(user)
    return payload


def refresh_expired(refresh: RefreshToken) -> bool:
    expires_at = refresh.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    return expires_at < utcnow()


@router.post("/login/json")
def login(payload: LoginRequest, db: Annotated[Session, Depends(get_db)]):
    user = db.scalar(select(User).where(User.email == payload.email.lower().strip()))

    if not user or not user.is_active or not verify_password(
        payload.password, user.password_hash
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Unable to sign in with provided credentials",
        )

    return token_response(db, user, include_user=True)


@router.post("/refresh")
def refresh(payload: RefreshRequest, db: Annotated[Session, Depends(get_db)]):
    if not payload.refresh_token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token is required",
        )

    refresh_row = db.scalar(
        select(RefreshToken).where(
            RefreshToken.token_hash == token_hash(payload.refresh_token),
            RefreshToken.revoked.is_(False),
        )
    )
    if not refresh_row or refresh_expired(refresh_row):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        )

    user = db.get(User, refresh_row.user_id)
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User is not active",
        )

    refresh_row.revoked = True
    return token_response(db, user, include_user=False)


@router.get("/me")
def me(user: Annotated[User, Depends(get_current_user)]):
    return serialize_user(user)


@router.post("/logout")
def logout(user: Annotated[User, Depends(get_current_user)]):
    return {"success": True, "userId": user.id}
