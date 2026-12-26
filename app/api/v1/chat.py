"""
BrandForge AI — Conversational Chat-First Workspace API Router.

Provides persisted chat sessions, natural-language command execution,
inline post editing, and explicit confirmation gates for consequential actions.
"""

from __future__ import annotations

import json
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import BrandStrategy, get_db
from app.database.models import ChatMessage, ChatSession, ScheduledPost, User
from app.services.auth import get_current_user
from app.services.authorization import (
    filter_by_accessible_brands,
    require_resource_brand_access,
)
from app.services.chat_orchestrator import (
    _serialize_post_card,
    execute_confirmed_action,
    handle_chat_message_stream,
    handle_chat_message_with_timings,
)
from app.services.content_lifecycle import ContentStatus
from app.services.scheduler import DEFAULT_USER_TIMEZONE, to_utc

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/chat", tags=["Chat Workspace"])


class ChatMessageResponse(BaseModel):
    id: uuid.UUID
    session_id: uuid.UUID
    role: str
    content: str
    intent: Optional[str] = None
    structured_payload: Optional[Dict[str, Any]] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatSessionResponse(BaseModel):
    id: uuid.UUID
    title: str
    strategy_id: Optional[uuid.UUID] = None
    brand_name: Optional[str] = None
    context_json: Optional[Dict[str, Any]] = None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatSessionDetailResponse(ChatSessionResponse):
    messages: List[ChatMessageResponse] = Field(default_factory=list)


class ChatSessionCreateRequest(BaseModel):
    title: Optional[str] = Field(default="New Brand Workspace Chat", max_length=255)
    strategy_id: Optional[uuid.UUID] = None
    brand_name: Optional[str] = Field(default=None, max_length=255)
    timezone: str = Field(default=DEFAULT_USER_TIMEZONE, max_length=100)


class ChatMessageCreateRequest(BaseModel):
    session_id: Optional[uuid.UUID] = None
    strategy_id: Optional[uuid.UUID] = None
    message: str = Field(..., min_length=1, max_length=4000)
    platforms: Optional[List[str]] = None
    attachment_asset_id: Optional[uuid.UUID] = None


class ChatTurnResponse(BaseModel):
    session: ChatSessionResponse
    user_message: ChatMessageResponse
    assistant_message: ChatMessageResponse
    timings: Optional[Dict[str, Any]] = None


class ChatConfirmRequest(BaseModel):
    session_id: uuid.UUID
    confirmation_id: Optional[str] = None
    confirm: bool = True


class ChatInlinePostEditRequest(BaseModel):
    session_id: uuid.UUID
    post_id: uuid.UUID
    headline: Optional[str] = None
    content: Optional[str] = None
    hashtags: Optional[List[str]] = None
    call_to_action: Optional[str] = None
    scheduled_time: Optional[datetime] = None


class ChatBrandSwitchRequest(BaseModel):
    strategy_id: Optional[uuid.UUID] = None
    timezone: Optional[str] = None


@router.get("/sessions", response_model=List[ChatSessionResponse], summary="List Chat Sessions")
def list_chat_sessions(
    limit: int = Query(default=30, ge=1, le=100),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> List[ChatSessionResponse]:
    stmt = filter_by_accessible_brands(
        select(ChatSession).order_by(ChatSession.updated_at.desc()),
        ChatSession.strategy_id,
        db,
        current_user,
    ).limit(limit)
    sessions = db.execute(stmt).scalars().all()
    return [ChatSessionResponse.model_validate(s) for s in sessions]


@router.post(
    "/sessions",
    response_model=ChatSessionDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create Chat Session",
)
def create_chat_session(
    payload: ChatSessionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionDetailResponse:
    brand_name = payload.brand_name
    strategy_id = payload.strategy_id
    require_resource_brand_access(db, current_user, strategy_id, ("admin", "brand_manager"))

    if strategy_id is not None:
        strategy = db.get(BrandStrategy, strategy_id)
        if not strategy:
            raise HTTPException(status_code=404, detail="Selected strategy_id was not found.")
        brand_name = strategy.brand_name

    session = ChatSession(
        title=(payload.title or "New Brand Workspace Chat").strip()[:255],
        strategy_id=strategy_id,
        brand_name=brand_name,
        context_json={"timezone": payload.timezone or DEFAULT_USER_TIMEZONE},
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return ChatSessionDetailResponse(
        id=session.id,
        title=session.title,
        strategy_id=session.strategy_id,
        brand_name=session.brand_name,
        context_json=session.context_json,
        created_at=session.created_at,
        updated_at=session.updated_at,
        messages=[],
    )


@router.get("/sessions/{session_id}", response_model=ChatSessionDetailResponse, summary="Get Chat Session & History")
def get_chat_session(
    session_id: str,
    limit: int = Query(default=60, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionDetailResponse:
    try:
        parsed_id = uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id format.")

    session = db.get(ChatSession, parsed_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager", "viewer"))

    # Load only the most recent `limit` messages and reverse into chronological order
    recent_desc = list(
        db.execute(
            select(ChatMessage)
            .where(ChatMessage.session_id == parsed_id)
            .order_by(ChatMessage.created_at.desc())
            .limit(limit)
        )
        .scalars()
        .all()
    )
    msgs = list(reversed(recent_desc))
    return ChatSessionDetailResponse(
        id=session.id,
        title=session.title,
        strategy_id=session.strategy_id,
        brand_name=session.brand_name,
        context_json=session.context_json,
        created_at=session.created_at,
        updated_at=session.updated_at,
        messages=[ChatMessageResponse.model_validate(m) for m in msgs],
    )


@router.put("/sessions/{session_id}/brand", response_model=ChatSessionResponse, summary="Set Active Brand Context")
def set_session_brand(
    session_id: str,
    payload: ChatBrandSwitchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatSessionResponse:
    try:
        parsed_id = uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id format.")

    session = db.get(ChatSession, parsed_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager"))
    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))

    if payload.strategy_id is not None:
        strategy = db.get(BrandStrategy, payload.strategy_id)
        if not strategy:
            raise HTTPException(status_code=404, detail="Brand strategy not found.")
        session.strategy_id = strategy.id
        session.brand_name = strategy.brand_name
        if session.title == "New Brand Workspace Chat":
            session.title = f"{strategy.brand_name} Workspace"

    if payload.timezone:
        ctx = dict(session.context_json or {})
        ctx["timezone"] = payload.timezone.strip()
        session.context_json = ctx

    session.updated_at = datetime.now(timezone.utc)
    db.add(session)
    db.commit()
    db.refresh(session)
    return ChatSessionResponse.model_validate(session)


@router.delete("/sessions/{session_id}", summary="Delete Chat Session")
def delete_chat_session(
    session_id: str,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        parsed_id = uuid.UUID(session_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid session_id format.")

    session = db.get(ChatSession, parsed_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager"))

    db.delete(session)
    db.commit()
    return {"message": "Chat session deleted", "id": str(parsed_id)}


def _resolve_or_create_session(
    db: Session,
    payload: ChatMessageCreateRequest,
    cleaned_message: str,
    current_user: User,
) -> ChatSession:
    if payload.session_id is not None:
        session = db.get(ChatSession, payload.session_id)
        if not session:
            raise HTTPException(status_code=404, detail="Chat session not found.")
        require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager"))
        return session

    require_resource_brand_access(db, current_user, payload.strategy_id, ("admin", "brand_manager"))

    brand_name = None
    if payload.strategy_id:
        strat_name = db.scalar(
            select(BrandStrategy.brand_name).where(BrandStrategy.id == payload.strategy_id)
        )
        if strat_name:
            brand_name = strat_name
    session = ChatSession(
        title=cleaned_message[:55] + ("..." if len(cleaned_message) > 55 else ""),
        strategy_id=payload.strategy_id,
        brand_name=brand_name,
        context_json={"timezone": DEFAULT_USER_TIMEZONE},
    )
    db.add(session)
    db.commit()
    db.refresh(session)
    return session


@router.post("/message", response_model=ChatTurnResponse, summary="Send Conversational Command")
async def send_chat_message(
    payload: ChatMessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatTurnResponse:
    cleaned = payload.message.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Message cannot be blank.")

    session = _resolve_or_create_session(db, payload, cleaned, current_user)

    user_msg, assistant_msg, timings = await handle_chat_message_with_timings(
        db,
        session,
        cleaned,
        attachment_asset_id=payload.attachment_asset_id,
        requested_platforms=payload.platforms,
    )
    db.refresh(session)
    return ChatTurnResponse(
        session=ChatSessionResponse.model_validate(session),
        user_message=ChatMessageResponse.model_validate(user_msg),
        assistant_message=ChatMessageResponse.model_validate(assistant_msg),
        timings=timings,
    )


def _format_sse_event(event_name: str, data: Dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"


@router.post("/message/stream", summary="Send Conversational Command (Streaming SSE)")
async def stream_chat_message(
    payload: ChatMessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cleaned = payload.message.strip()
    if not cleaned:
        raise HTTPException(status_code=422, detail="Message cannot be blank.")

    session = _resolve_or_create_session(db, payload, cleaned, current_user)

    async def event_generator():
        try:
            async for event in handle_chat_message_stream(
                db,
                session,
                cleaned,
                attachment_asset_id=payload.attachment_asset_id,
                requested_platforms=payload.platforms,
            ):
                ev_type = event.get("type")
                if ev_type == "user_message":
                    yield _format_sse_event(
                        "user_message",
                        {
                            "session": ChatSessionResponse.model_validate(session).model_dump(mode="json"),
                            "user_message": ChatMessageResponse.model_validate(event["user_message"]).model_dump(mode="json"),
                        },
                    )
                elif ev_type == "status":
                    yield _format_sse_event("status", {"label": event.get("label", "Thinking...")})
                elif ev_type == "delta":
                    yield _format_sse_event("delta", {"text": event.get("text", "")})
                elif ev_type == "complete":
                    db.refresh(session)
                    yield _format_sse_event(
                        "done",
                        {
                            "session": ChatSessionResponse.model_validate(session).model_dump(mode="json"),
                            "user_message": ChatMessageResponse.model_validate(event["user_message"]).model_dump(mode="json"),
                            "assistant_message": ChatMessageResponse.model_validate(event["assistant_message"]).model_dump(mode="json"),
                            "timings": event.get("timings"),
                        },
                    )
        except Exception as exc:
            logger.error("Chat streaming error: %s", exc)
            yield _format_sse_event(
                "error",
                {"detail": "Unable to complete AI response. Please try again."},
            )

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/confirm", response_model=ChatMessageResponse, summary="Confirm or Cancel Pending Chat Action")
async def confirm_chat_action(
    payload: ChatConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    session = db.get(ChatSession, payload.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager"))

    ctx = dict(session.context_json or {})
    pending = ctx.get("pending_confirmation")
    if not pending:
        raise HTTPException(status_code=400, detail="No pending action is awaiting confirmation.")

    if payload.confirmation_id and pending.get("confirmation_id") != payload.confirmation_id:
        raise HTTPException(status_code=400, detail="Confirmation ID does not match active pending action.")

    if not payload.confirm:
        ctx.pop("pending_confirmation", None)
        reply_text = "Cancelled pending action. Nothing was saved or published."
        structured: Dict[str, Any] = {"type": "status", "status": "cancelled"}
    else:
        reply_text, structured, ctx = await execute_confirmed_action(db, session, pending, ctx)

    session.context_json = ctx
    session.updated_at = datetime.now(timezone.utc)
    db.add(session)

    msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=reply_text,
        intent="confirm_pending_action" if payload.confirm else "cancel_pending_action",
        structured_payload=structured,
        created_at=datetime.now(timezone.utc),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return ChatMessageResponse.model_validate(msg)


@router.post("/edit-post", response_model=ChatMessageResponse, summary="Save Inline Post Edits from Chat")
def edit_post_in_chat(
    payload: ChatInlinePostEditRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> ChatMessageResponse:
    session = db.get(ChatSession, payload.session_id)
    if not session:
        raise HTTPException(status_code=404, detail="Chat session not found.")
    require_resource_brand_access(db, current_user, session.strategy_id, ("admin", "brand_manager"))

    post = db.get(ScheduledPost, payload.post_id)
    if not post:
        raise HTTPException(status_code=404, detail="Scheduled post not found.")
    require_resource_brand_access(db, current_user, post.strategy_id, ("admin", "brand_manager"))
    if post.status == ContentStatus.PUBLISHED.value:
        raise HTTPException(status_code=400, detail="Cannot edit an already published post.")

    if payload.headline is not None:
        post.headline = payload.headline
    if payload.content is not None:
        post.content = payload.content
    if payload.hashtags is not None:
        post.hashtags = payload.hashtags
    if payload.call_to_action is not None:
        post.call_to_action = payload.call_to_action
    if payload.scheduled_time is not None:
        post.scheduled_time = to_utc(payload.scheduled_time, post.timezone or DEFAULT_USER_TIMEZONE)

    post.updated_at = datetime.now(timezone.utc)
    db.add(post)

    msg = ChatMessage(
        session_id=session.id,
        role="assistant",
        content=f"Updated **{post.platform.title()}** post changes.",
        intent="edit_post_saved",
        structured_payload={"type": "post_card", "post": _serialize_post_card(post)},
        created_at=datetime.now(timezone.utc),
    )
    db.add(msg)
    db.commit()
    db.refresh(msg)
    return ChatMessageResponse.model_validate(msg)
