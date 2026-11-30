"""What a connector may see. It receives a payload hash, not the citizen's answers."""

from typing import Protocol

from app.security.submission import ConnectorKind, SubmissionEvidence, Verification


class ConnectorFailed(Exception):
    """The runner did not finish. The message is never shown to the citizen."""


class ConnectorRunner(Protocol):
    connector_id: str
    kind: str

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        """Return evidence. Do not include document text or a citizen's answers."""


class UnreachableOfficialApi:
    """The built-in official runner. It does not call a government host.

    Until a real client exists, an official API ends as an unknown result.
    It does not invent a receipt.
    """

    def __init__(self, connector_id: str) -> None:
        self.connector_id = connector_id
        self.kind = ConnectorKind.OFFICIAL_API.value

    def execute(self, *, payload_hash: str) -> SubmissionEvidence:
        if not payload_hash:
            raise ConnectorFailed()
        return SubmissionEvidence(ConnectorKind.OFFICIAL_API, Verification.UNKNOWN, None)
