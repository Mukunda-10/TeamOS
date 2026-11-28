"""Duplicate delivery policy tests for WebSocket outbox message IDs."""
from uuid import uuid4

from app.api.v1.websockets import SocketPeer, _remember_delivery


def test_duplicate_message_delivery_is_idempotent_per_socket() -> None:
    message_id = uuid4()
    peer = SocketPeer(object(), uuid4(), uuid4(), "test-instance", 0)
    assert _remember_delivery(peer, message_id) is True
    # Replayed or duplicate outbox rows share the durable message ID.
    assert _remember_delivery(peer, message_id) is False
    assert peer.delivered_message_ids == {message_id}
