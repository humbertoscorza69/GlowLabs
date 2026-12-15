"""Response models of the Instagram endpoints (connection, client connection
links, historical import). Split from ``schemas_out`` to keep files small; the
OpenAPI component names are the class names, so nothing moved in the contract."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from glowlabs.api.schemas_out import JobStatus


InstagramStatus = Literal[
    "not_connected", "needs_account_choice", "connected", "reauthorization_required", "disconnected",
]


class InstagramAccountCandidate(BaseModel):
    id: str
    username: str


class InstagramPendingReplacement(BaseModel):
    """A client's authorization from a link that would replace the brand's
    current connection, waiting for a member's approval. Never contains a
    token. Shown only to members allowed ``instagram:connect``."""

    id: UUID
    requested_at: datetime
    # After this it can no longer be approved and is deleted.
    expires_at: datetime
    # The link the client used.
    invitation_id: UUID
    # One account, or several when approving leads to an account choice.
    proposed_accounts: list[InstagramAccountCandidate]
    needs_account_choice: bool
    current_username: str | None
    current_status: InstagramStatus | None
    # What approving deletes: everything read for the current account.
    media_to_delete: int
    imports_to_delete: int


class InstagramConnectionOut(BaseModel):
    """Never contains a token."""

    brand_id: UUID
    # How this installation reaches Meta: ``null`` (not configured), ``mock``
    # (a stand-in, invented data) or ``live``.
    mode: Literal["mock", "live"] | None
    status: InstagramStatus
    # Which mode made the stored connection; ``null`` when there is none.
    source: Literal["mock", "live"] | None
    read_only: Literal[True]
    ig_user_id: str | None
    username: str | None
    candidates: list[InstagramAccountCandidate]
    scopes: list[str]
    insights_permission: bool
    token_expires_at: datetime | None
    # False: Meta did not say whether or when the authorization expires.
    token_expiry_known: bool
    # The profile as last read; a count is ``null`` with its reason in
    # ``profile.unavailable``.
    profile: dict[str, Any] | None
    connected_at: datetime | None
    disconnected_at: datetime | None
    last_synced_at: datetime | None
    last_sync_job_id: UUID | None
    last_error: str | None
    # True when the client authorized it from a connection link.
    connected_via_invitation: bool
    # ``null`` when there is none or the member may not approve it.
    pending_replacement: InstagramPendingReplacement | None = None


class InstagramAuthorization(BaseModel):
    authorization_url: str
    mode: Literal["mock", "live"]
    expires_in_seconds: int


class InstagramSyncSubmitted(BaseModel):
    job_id: UUID
    status: JobStatus
    already_running: bool


class InstagramMediaOut(BaseModel):
    id: UUID
    ig_media_id: str
    caption: str | None
    media_type: str | None
    media_product_type: str | None
    permalink: str | None
    posted_at: datetime | None
    # A metric is a number, or ``null`` with its reason in ``unavailable``.
    metrics: dict[str, float | None]
    unavailable: dict[str, str]
    source: Literal["mock", "live"]
    synced_at: datetime


class InstagramMediaList(BaseModel):
    items: list[InstagramMediaOut]
    # Every stored media item of the brand, whatever page this is.
    total: int


InstagramLinkStatus = Literal["pending", "used", "expired", "revoked"]


class InstagramLinkOut(BaseModel):
    """A client connection link. Never contains its secret."""

    id: UUID
    status: InstagramLinkStatus
    created_at: datetime
    expires_at: datetime
    opened_at: datetime | None
    used_at: datetime | None
    revoked_at: datetime | None
    last_outcome: str | None
    last_outcome_at: datetime | None


class InstagramLinkCreated(BaseModel):
    id: UUID
    status: Literal["pending"]
    # Shown once. The secret is in the fragment, so it reaches no server log.
    url: str
    expires_at: datetime
    created_at: datetime


class InstagramLinkList(BaseModel):
    items: list[InstagramLinkOut]


class InstagramLinkInfo(BaseModel):
    """What the client's page shows. An unknown link has only ``status``."""

    status: Literal["invalid", "pending", "expired", "revoked", "used"]
    organization_name: str | None = None
    brand_name: str | None = None
    expires_at: datetime | None = None
    # ``null``: this installation cannot connect to Instagram now.
    mode: Literal["mock", "live"] | None = None
    read_only: Literal[True] | None = None
    permissions: list[str] | None = None


class InstagramLinkResult(BaseModel):
    """How this browser's last authorization from a link ended. ``outcome``
    adds, for a link that would replace an existing connection:
    ``awaiting_approval`` (the agency has not decided; ``username`` or
    ``accounts`` name what this browser authorized), then ``connected`` /
    ``choose_account`` once approved, or ``not_approved`` once rejected,
    expired or superseded."""

    outcome: str
    organization_name: str | None = None
    brand_name: str | None = None
    username: str | None = None
    accounts: list[str] | None = None
    connection_status: str | None = None
    read_only: Literal[True] | None = None
    can_retry: bool | None = None


InstagramImportStatus = Literal["queued", "running", "waiting", "paused", "completed", "cancelled", "failed"]


class InstagramImportOut(BaseModel):
    id: UUID
    status: InstagramImportStatus
    pause_reason: Literal["item_limit", "attempts_exhausted"] | None
    error_code: str | None
    job_id: UUID | None
    job_status: JobStatus | None
    runs: int
    item_limit: int
    page_size: int
    exhausted: bool
    pages_done: int
    run_items: int
    items_seen: int
    items_new: int
    items_updated: int
    items_skipped: int
    rate_limit_hits: int
    provider_media_count: int | None
    oldest_posted_at: datetime | None
    newest_posted_at: datetime | None
    # ``null`` while the provider's count is unknown (or zero).
    progress_percent: int | None
    resumable: bool
    created_at: datetime
    started_at: datetime | None
    updated_at: datetime
    finished_at: datetime | None


class InstagramUnavailableCount(BaseModel):
    metric: str
    reason: str
    count: int


class InstagramCoverageGap(BaseModel):
    code: Literal[
        "never_imported", "not_exhausted", "provider_count_mismatch", "provider_limit_10k",
        "insights_older_than_retention", "insights_permission_not_granted", "items_skipped",
    ]
    count: int | None


class InstagramCoverageOut(BaseModel):
    stored_total: int
    oldest_posted_at: datetime | None
    newest_posted_at: datetime | None
    provider_media_count: int | None
    by_product_type: dict[str, int]
    unavailable: list[InstagramUnavailableCount]
    gaps: list[InstagramCoverageGap]


class InstagramHistoryStarted(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    import_: InstagramImportOut = Field(alias="import")
    already_running: bool


class InstagramHistoryView(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    import_: InstagramImportOut | None = Field(alias="import")
    coverage: InstagramCoverageOut


class InstagramHistoryCancelled(BaseModel):
    model_config = ConfigDict(populate_by_name=True)

    import_: InstagramImportOut = Field(alias="import")
