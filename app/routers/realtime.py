import asyncio
import json
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.database import SessionLocal, get_db
from app.models import User
from app.realtime import RealtimeEvent, broker
from app.routers.supervisor import dashboard_payload
from app.security import decode_token
from app.serializers import now_iso


router = APIRouter(tags=["Realtime"])


def user_from_access_token(db: Session, access_token: str | None) -> User:
    if not access_token:
        raise HTTPException(status_code=401, detail="access_token is required")
    payload = decode_token(access_token)
    user = db.get(User, payload.get("sub"))
    if not user or not user.is_active:
        raise HTTPException(status_code=401, detail="Invalid realtime token")
    return user


def sse_frame(event_name: str, payload: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"


async def event_stream(user_id: str):
    db = SessionLocal()
    try:
        user = db.get(User, user_id)
        if user:
            yield sse_frame("supervisor.snapshot", {"type": "supervisor.snapshot", **dashboard_payload(db, user)})
    finally:
        db.close()

    queue = broker.subscribe()
    try:
        while True:
            try:
                event: RealtimeEvent = await asyncio.wait_for(queue.get(), timeout=20)
                yield sse_frame(event.type, event.payload)
            except asyncio.TimeoutError:
                yield sse_frame("heartbeat", {"type": "heartbeat", "serverTime": now_iso()})
    finally:
        broker.unsubscribe(queue)


@router.get("/ws/supervisor/realtime")
async def realtime_sse(
    db: Annotated[Session, Depends(get_db)],
    access_token: Annotated[str | None, Query()] = None,
):
    user = user_from_access_token(db, access_token)
    return StreamingResponse(
        event_stream(user.id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.websocket("/ws/supervisor/realtime")
async def realtime_websocket(websocket: WebSocket):
    access_token = websocket.query_params.get("access_token")
    db = SessionLocal()
    try:
        user = user_from_access_token(db, access_token)
        await websocket.accept()
        await websocket.send_json(
            {"type": "supervisor.snapshot", **dashboard_payload(db, user)}
        )
    except HTTPException:
        await websocket.close(code=1008)
        return
    finally:
        db.close()

    queue = broker.subscribe()
    try:
        while True:
            try:
                event = await asyncio.wait_for(queue.get(), timeout=20)
                await websocket.send_json(event.payload)
            except asyncio.TimeoutError:
                await websocket.send_json({"type": "heartbeat", "serverTime": now_iso()})
    except WebSocketDisconnect:
        pass
    finally:
        broker.unsubscribe(queue)
