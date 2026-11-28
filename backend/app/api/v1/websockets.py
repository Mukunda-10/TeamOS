"""Cookie-authenticated WebSockets with MySQL-backed multi-instance fan-out."""
import asyncio
import logging
import threading
from dataclasses import dataclass, field
from datetime import timedelta
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from fastapi.exceptions import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.mysql import insert as mysql_insert
from sqlalchemy.orm import aliased
from starlette.concurrency import run_in_threadpool

from app.core.config import settings
from app.core.database import SessionLocal
from app.models.auth_session import AuthSession
from app.models.messaging import (Message, WebSocketOutboxAcknowledgement,
    WebSocketOutboxConsumer, WebSocketOutboxEvent)
from app.models.user import User, UserStatus
from app.services.authorization import require_permission
from app.services.jwt_tokens import InvalidAccessToken, decode_access_token
from app.services.messaging import is_participant, send_message
from app.services.sessions import utc_now_naive

logger = logging.getLogger(__name__)
router = APIRouter(tags=["websockets"])

_MAX_BATCH = 500
_CONSUMER_LEASE = timedelta(minutes=15)
_HEARTBEAT_INTERVAL = 5.0
_CLEANUP_INTERVAL = 300.0
_DELIVERED_PER_SOCKET_LIMIT = 10000


@dataclass
class SocketPeer:
    websocket: WebSocket
    user_id: UUID
    session_id: UUID
    instance_id: str
    connected_after_event_id: int
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    delivered_message_ids: set[UUID] = field(default_factory=set)
    delivered_order: list[UUID] = field(default_factory=list)


_peers: dict[tuple[UUID, UUID], list[SocketPeer]] = {}
_peers_lock = threading.RLock()


def _identity_and_membership(token: str, organization_id: UUID,
                              conversation_id: UUID) -> tuple[UUID, UUID] | None:
    try:
        claims = decode_access_token(token)
        with SessionLocal() as db:
            session = db.get(AuthSession, claims.session_id)
            user = db.get(User, claims.user_id)
            if (session is None or session.user_id != claims.user_id or session.revoked_at is not None
                    or session.expires_at <= utc_now_naive() or user is None
                    or user.status != UserStatus.ACTIVE.value):
                return None
            membership = require_permission(db, user, organization_id, "messages.use")
            if not is_participant(db, organization_id, conversation_id, membership.id):
                return None
            return user.id, session.id
    except (InvalidAccessToken, HTTPException):
        return None
    except Exception:
        logger.warning("WebSocket handshake authorization could not be verified")
        return None


def _active_peer(peer: SocketPeer, organization_id: UUID, conversation_id: UUID) -> bool:
    try:
        with SessionLocal() as db:
            session = db.get(AuthSession, peer.session_id)
            user = db.get(User, peer.user_id)
            if (session is None or session.user_id != peer.user_id or session.revoked_at is not None
                    or session.expires_at <= utc_now_naive() or user is None
                    or user.status != UserStatus.ACTIVE.value):
                return False
            try:
                membership = require_permission(db, user, organization_id, "messages.use")
            except HTTPException:
                return False
            return is_participant(db, organization_id, conversation_id, membership.id)
    except Exception:
        # A transient authorization-store failure must never authorize delivery.
        logger.warning("WebSocket delivery authorization check failed")
        return False


def _save_message(organization_id: UUID, conversation_id: UUID,
                  user_id: UUID, body: str) -> dict | None:
    try:
        with SessionLocal() as db:
            user = db.get(User, user_id)
            if user is None or user.status != UserStatus.ACTIVE.value:
                return None
            from app.models.organization import OrganizationMembership
            membership = db.scalar(select(OrganizationMembership).where(
                OrganizationMembership.organization_id == organization_id,
                OrganizationMembership.user_id == user_id,
                OrganizationMembership.status == "active"))
            if membership is None:
                return None
            require_permission(db, user, organization_id, "messages.use")
            message = send_message(db, organization_id, conversation_id, membership, body)
            return {"id": str(message.id), "conversation_id": str(message.conversation_id),
                    "author_membership_id": str(message.author_membership_id),
                    "body": message.body, "created_at": message.created_at.isoformat()}
    except HTTPException:
        return None
    except Exception:
        logger.warning("WebSocket message could not be persisted")
        return None


def _latest_event_id(organization_id: UUID, conversation_id: UUID) -> int:
    with SessionLocal() as db:
        return int(db.scalar(select(func.max(WebSocketOutboxEvent.id)).where(
            WebSocketOutboxEvent.organization_id == organization_id,
            WebSocketOutboxEvent.conversation_id == conversation_id)) or 0)


def _touch_consumer(consumer_id: str) -> None:
    now = utc_now_naive()
    with SessionLocal() as db:
        table = WebSocketOutboxConsumer.__table__
        db.execute(mysql_insert(table).values(consumer_id=consumer_id, last_seen_at=now)
            .on_duplicate_key_update(last_seen_at=now))
        db.commit()


def _poll_events(consumer_id: str) -> list[tuple[int, UUID, UUID, UUID]]:
    with SessionLocal() as db:
        acknowledged = select(WebSocketOutboxAcknowledgement.event_id).where(
            WebSocketOutboxAcknowledgement.consumer_id == consumer_id,
            WebSocketOutboxAcknowledgement.event_id == WebSocketOutboxEvent.id).exists()
        rows = db.execute(select(WebSocketOutboxEvent.id,
            WebSocketOutboxEvent.organization_id, WebSocketOutboxEvent.conversation_id,
            WebSocketOutboxEvent.message_id).where(~acknowledged)
            .order_by(WebSocketOutboxEvent.id).limit(_MAX_BATCH)).all()
        return [(int(row[0]), row[1], row[2], row[3]) for row in rows]


def _acknowledge_event(consumer_id: str, event_id: int) -> None:
    now = utc_now_naive()
    with SessionLocal() as db:
        table = WebSocketOutboxAcknowledgement.__table__
        db.execute(mysql_insert(table).values(consumer_id=consumer_id, event_id=event_id,
            acked_at=now).on_duplicate_key_update(event_id=event_id))
        db.execute(update(WebSocketOutboxConsumer).where(
            WebSocketOutboxConsumer.consumer_id == consumer_id).values(last_seen_at=now))
        db.commit()


def _cleanup_expired_events(batch_size: int = _MAX_BATCH) -> int:
    """Delete expired events only after current consumers process and all consumers ack."""
    now = utc_now_naive()
    lease_cutoff = now - _CONSUMER_LEASE
    with SessionLocal() as db:
        # A crashed consumer is retired only after a currently leased replacement
        # has processed every event it left unacknowledged.
        replacement = aliased(WebSocketOutboxConsumer)
        replacement_ack = aliased(WebSocketOutboxAcknowledgement)
        stale_ids = list(db.scalars(select(WebSocketOutboxConsumer.consumer_id).where(
            WebSocketOutboxConsumer.last_seen_at < lease_cutoff)))
        for stale_id in stale_ids:
            uncovered = select(WebSocketOutboxEvent.id).where(
                ~select(WebSocketOutboxAcknowledgement.event_id).where(
                    WebSocketOutboxAcknowledgement.consumer_id == stale_id,
                    WebSocketOutboxAcknowledgement.event_id == WebSocketOutboxEvent.id).exists(),
                ~select(replacement.consumer_id).join(replacement_ack,
                    replacement_ack.consumer_id == replacement.consumer_id).where(
                    replacement.last_seen_at >= lease_cutoff,
                    replacement_ack.event_id == WebSocketOutboxEvent.id).exists()
            ).exists()
            if not db.scalar(select(uncovered)):
                db.execute(delete(WebSocketOutboxConsumer).where(
                    WebSocketOutboxConsumer.consumer_id == stale_id))
        db.flush()
        any_ack = select(WebSocketOutboxAcknowledgement.event_id).where(
            WebSocketOutboxAcknowledgement.event_id == WebSocketOutboxEvent.id).exists()
        any_consumer_missing_ack = select(WebSocketOutboxConsumer.consumer_id).where(
            ~select(WebSocketOutboxAcknowledgement.event_id).where(
                WebSocketOutboxAcknowledgement.consumer_id == WebSocketOutboxConsumer.consumer_id,
                WebSocketOutboxAcknowledgement.event_id == WebSocketOutboxEvent.id).exists()
        ).exists()
        ids = list(db.scalars(select(WebSocketOutboxEvent.id).where(
            WebSocketOutboxEvent.expires_at <= now, any_ack, ~any_consumer_missing_ack)
            .order_by(WebSocketOutboxEvent.id).limit(max(1, min(batch_size, _MAX_BATCH)))))
        if ids:
            db.execute(delete(WebSocketOutboxEvent).where(WebSocketOutboxEvent.id.in_(ids)))
        db.commit()
        return len(ids)


def _message_payload(org_id: UUID, conversation_id: UUID, message_id: UUID) -> dict | None:
    with SessionLocal() as db:
        message = db.scalar(select(Message).where(Message.organization_id == org_id,
            Message.conversation_id == conversation_id, Message.id == message_id,
            Message.deleted_at.is_(None)))
        if message is None:
            return None
        return {"id": str(message.id), "conversation_id": str(message.conversation_id),
            "author_membership_id": str(message.author_membership_id), "body": message.body,
            "created_at": message.created_at.isoformat()}


def _remember_delivery(peer: SocketPeer, message_id: UUID) -> bool:
    """Return false for an already-sent message on this live socket."""
    if message_id in peer.delivered_message_ids:
        return False
    peer.delivered_message_ids.add(message_id)
    peer.delivered_order.append(message_id)
    if len(peer.delivered_order) > _DELIVERED_PER_SOCKET_LIMIT:
        peer.delivered_message_ids.discard(peer.delivered_order.pop(0))
    return True


async def _dispatch_to_instance(instance_id: str, org_id: UUID,
                                 conversation_id: UUID, message_id: UUID, event_id: int) -> bool:
    payload = await run_in_threadpool(_message_payload, org_id, conversation_id, message_id)
    if payload is None:
        return True
    key = (org_id, conversation_id)
    with _peers_lock:
        recipients = [peer for peer in _peers.get(key, ())
            if peer.instance_id == instance_id and event_id > peer.connected_after_event_id]
    event = {"type": "message", **payload}
    for recipient in recipients:
        if message_id in recipient.delivered_message_ids:
            continue
        if not await run_in_threadpool(_active_peer, recipient, org_id, conversation_id):
            try:
                await recipient.websocket.close(code=4403, reason="Access revoked")
            except Exception:
                pass
            continue
        try:
            async with recipient.lock:
                await recipient.websocket.send_json(event)
            _remember_delivery(recipient, message_id)
        except Exception:
            try:
                await recipient.websocket.close(code=1011, reason="Delivery interrupted")
            except Exception:
                pass
    return True


async def dispatch_outbox(instance_id: str) -> None:
    """Poll per-instance unacknowledged events and acknowledge only after dispatch.

    Querying all unacknowledged rows rather than relying on a high-water ID makes
    delayed commits discoverable regardless of transaction duration or ID order.
    """
    while True:
        try:
            await run_in_threadpool(_touch_consumer, instance_id)
            break
        except Exception:
            logger.warning("WebSocket outbox initialization failed; retrying")
            await asyncio.sleep(1.0)
    last_heartbeat = asyncio.get_running_loop().time()
    last_cleanup = last_heartbeat
    try:
        while True:
            try:
                now_mono = asyncio.get_running_loop().time()
                if now_mono - last_heartbeat >= _HEARTBEAT_INTERVAL:
                    await run_in_threadpool(_touch_consumer, instance_id)
                    last_heartbeat = now_mono
                if now_mono - last_cleanup >= _CLEANUP_INTERVAL:
                    last_cleanup = now_mono
                    await run_in_threadpool(_cleanup_expired_events)
                events = await run_in_threadpool(_poll_events, instance_id)
                for event_id, org_id, conversation_id, message_id in events:
                    try:
                        await _dispatch_to_instance(instance_id, org_id, conversation_id, message_id, event_id)
                        await run_in_threadpool(_acknowledge_event, instance_id, event_id)
                    except Exception:
                        # Leave this event unacknowledged for retry while still
                        # allowing later rows in the batch to make progress.
                        logger.warning("WebSocket outbox event processing failed")
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.warning("WebSocket outbox poll failed; retrying")
            await asyncio.sleep(0.25)
    except asyncio.CancelledError:
        return


@router.websocket("/ws/organizations/{organization_id}/conversations/{conversation_id}")
async def conversation_socket(websocket: WebSocket, organization_id: UUID, conversation_id: UUID):
    origin = websocket.headers.get("origin")
    if not origin or origin not in settings.cors_origin_list:
        await websocket.close(code=1008, reason="Origin not allowed")
        return
    token = websocket.cookies.get(settings.websocket_access_cookie_name)
    identity = await run_in_threadpool(_identity_and_membership, token or "", organization_id, conversation_id)
    if identity is None:
        await websocket.close(code=4401, reason="Authentication or access denied")
        return
    instance_id = getattr(websocket.app.state, "websocket_instance_id", "")
    if not instance_id:
        await websocket.close(code=1013, reason="Service unavailable")
        return
    try:
        connected_after_event_id = await run_in_threadpool(
            _latest_event_id, organization_id, conversation_id)
    except Exception:
        await websocket.close(code=1013, reason="Service unavailable")
        return
    peer = SocketPeer(websocket, *identity, instance_id=instance_id,
                      connected_after_event_id=connected_after_event_id)
    key = (organization_id, conversation_id)
    await websocket.accept()
    with _peers_lock:
        _peers.setdefault(key, []).append(peer)
    try:
        while True:
            payload = await websocket.receive_json()
            if not await run_in_threadpool(_active_peer, peer, organization_id, conversation_id):
                await websocket.close(code=4403, reason="Access revoked")
                break
            if not isinstance(payload, dict) or payload.get("type") != "message":
                await websocket.send_json({"type": "error", "detail": "Unsupported WebSocket action."})
                continue
            body = payload.get("body")
            if not isinstance(body, str) or not body.strip() or len(body) > 20000:
                await websocket.send_json({"type": "error", "detail": "Message body is invalid."})
                continue
            message = await run_in_threadpool(_save_message, organization_id, conversation_id, peer.user_id, body)
            if message is None:
                await websocket.close(code=4403, reason="Access revoked or message unavailable")
                break
            # Broadcast occurs from the transactional outbox poller, including to
            # sockets owned by other FastAPI instances.
    except WebSocketDisconnect:
        pass
    finally:
        with _peers_lock:
            current = _peers.get(key, [])
            if peer in current:
                current.remove(peer)
            if not current:
                _peers.pop(key, None)
