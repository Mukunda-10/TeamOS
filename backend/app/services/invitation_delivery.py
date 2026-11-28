"""Extensible invitation delivery contract and safe local development adapter."""
from typing import Protocol


class InvitationEmailProvider(Protocol):
    def send_invitation(self, email: str, invitation_url: str) -> None: ...


class DevelopmentInvitationProvider:
    """No email is sent locally; the endpoint may return the link to the caller."""

    def send_invitation(self, email: str, invitation_url: str) -> None:
        return None


def get_invitation_provider(environment: str) -> InvitationEmailProvider:
    if environment.lower() in {"production", "prod"}:
        raise RuntimeError("No production invitation email provider is configured")
    return DevelopmentInvitationProvider()
