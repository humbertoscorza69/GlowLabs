"""Response models of the foundation endpoints. They put the response shapes
into the OpenAPI contract, from which the web client's types are generated
(``scripts\\contract.ps1``). Decimals travel as strings; unknown values are
``null`` next to a reason field."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

JobStatus = Literal[
    "queued", "running", "cancel_requested", "retry_wait",
    "succeeded", "failed", "cancelled", "dead_letter",
]


class UserOut(BaseModel):
    id: UUID
    email: str
    display_name: str


class MembershipOut(BaseModel):
    organization_id: UUID
    organization_name: str
    organization_slug: str
    role: Literal["owner", "admin", "editor", "reviewer", "viewer"]
    permissions: list[str]


class MeOut(BaseModel):
    user: UserOut
    csrf_token: str
    memberships: list[MembershipOut]


class BrandOut(BaseModel):
    id: UUID
    organization_id: UUID
    name: str
    slug: str
    industry: str | None
    description: str | None
    audience: str | None
    primary_locale: str | None
    website_url: str | None
    instagram_handle: str | None
    version: int
    created_by: UUID | None
    created_at: datetime
    updated_at: datetime


class BrandList(BaseModel):
    items: list[BrandOut]


class JobOut(BaseModel):
    id: UUID
    organization_id: UUID
    brand_id: UUID
    kind: Literal[
        "brand_snapshot", "structured_summary", "evidence_brief", "conversation_flow", "instagram_sync",
    ]
    # The validated input of the kind; ``{}`` for a kind that takes none.
    input: dict[str, Any]
    schema_version: str
    status: JobStatus
    attempt: int
    max_attempts: int
    progress: int
    progress_stage: str | None
    error: dict[str, Any] | None
    created_by: UUID
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    cancel_requested_at: datetime | None


class JobSubmitted(JobOut):
    # True when the Idempotency-Key matched an earlier request.
    idempotent_replay: bool


class JobCancelResult(JobOut):
    cancel_outcome: Literal["cancelled", "cancel_requested", "already_requested"]


class JobList(BaseModel):
    items: list[JobOut]


class JobResultOut(BaseModel):
    job_id: UUID
    schema_version: str
    # Shape defined by ``schema_version`` (see glowlabs.domain.snapshot and
    # glowlabs.domain.summary and glowlabs.domain.brief).
    result: dict[str, Any]
    result_hash: str
    attempt: int
    created_at: datetime


class AuditEventOut(BaseModel):
    id: UUID
    actor_label: str
    action: str
    entity_type: str
    entity_id: UUID | None
    job_id: UUID | None
    data: dict[str, Any]
    created_at: datetime


class AuditEventList(BaseModel):
    items: list[AuditEventOut]


class UsageEventOut(BaseModel):
    id: UUID
    organization_id: UUID
    job_id: UUID
    attempt: int
    kind: str
    outcome: str
    usage_source: str
    duration_ms: int | None
    cpu_user_ms: int | None
    cpu_system_ms: int | None
    peak_memory_bytes: int | None
    resources_null_reason: str | None
    provider: str | None
    # What the caller asked for; null: no preference was expressed.
    requested_model: str | None
    # What the provider reported; null: it did not say, or did not answer.
    model: str | None
    input_tokens: int | None
    output_tokens: int | None
    tokens_null_reason: str | None
    # Decimal as a string, never a float.
    cost_amount: str | None
    cost_currency: str | None
    cost_kind: Literal["actual", "estimated", "allocated"] | None
    cost_null_reason: str | None
    created_at: datetime


class UsageEventList(BaseModel):
    items: list[UsageEventOut]


Role = Literal["owner", "admin", "editor", "reviewer", "viewer"]


class MemberOut(BaseModel):
    user_id: UUID
    email: str
    display_name: str
    role: Role
    status: Literal["active", "revoked"]
    # False when the account itself was deactivated (not a membership matter).
    user_active: bool
    is_self: bool
    # Roles the caller may give this member; empty when the caller may not
    # change this member at all (the server enforces it either way).
    assignable_roles: list[Role]
    created_at: datetime
    updated_at: datetime | None


class MemberList(BaseModel):
    items: list[MemberOut]
    # Roles the caller may invite a new person with.
    invitable_roles: list[Role]


class InvitationOut(BaseModel):
    id: UUID
    email: str
    role: Role
    # "expired" is a pending invitation past its expiry time.
    status: Literal["pending", "accepted", "revoked", "expired"]
    expires_at: datetime
    created_at: datetime
    accepted_at: datetime | None
    revoked_at: datetime | None


class InvitationCreated(InvitationOut):
    # Shown once, for manual delivery. Only its digest is stored.
    token: str


class InvitationList(BaseModel):
    items: list[InvitationOut]


class InvitationPreview(BaseModel):
    organization_name: str
    email: str
    role: Role
    expires_at: datetime
    # True: sign in with that account to accept. False: create the account.
    account_exists: bool


class InvitationAccepted(BaseModel):
    ok: bool
    organization_id: UUID
    role: Role


class GoalRules(BaseModel):
    """Allowed combinations for goals; the server still validates every goal."""

    units_for_metric: dict[str, list[str]]
    metrics_for_goal_type: dict[str, list[str]]
    sources_for_metric: dict[str, list[str]]


class Ok(BaseModel):
    ok: bool


class LogoutAllResult(Ok):
    revoked_sessions: int


class Health(BaseModel):
    status: str
    version: str


ConversationOutcome = Literal["no_match", "reply_intended", "reply_denied", "no_reply"]


class ConversationEventOut(BaseModel):
    id: UUID
    organization_id: UUID
    brand_id: UUID
    platform: Literal["instagram"]
    kind: Literal["comment"]
    # Always ``synthetic`` in this slice: no event comes from Instagram.
    source: Literal["synthetic"]
    external_event_id: str
    post_id: str
    comment_id: str
    author_id: str
    author_username: str
    body: str
    eligibility: dict[str, Any]
    flow_name: str
    job_id: UUID | None
    # ``null`` until the run has finished.
    outcome: ConversationOutcome | None
    denial_reason: str | None
    created_at: datetime
    processed_at: datetime | None


class ConversationEventSubmitted(ConversationEventOut):
    # True when this event (or this comment) had already been stored.
    duplicate: bool


class ConversationEventList(BaseModel):
    items: list[ConversationEventOut]


class ReplyIntentOut(BaseModel):
    id: UUID
    event_id: UUID
    contact_id: UUID | None
    job_id: UUID
    flow_name: str
    node_id: str
    channel: Literal["instagram_private_reply"]
    body: str
    # Nothing is delivered in this slice.
    status: Literal["simulated"]
    transport: Literal["fake"]
    transport_ref: str
    policy: dict[str, Any]
    created_at: datetime


class ContactOut(BaseModel):
    id: UUID
    brand_id: UUID
    platform: Literal["instagram"]
    platform_user_id: str
    username: str
    stage: Literal["lead"]
    source: Literal["instagram_comment"]
    synthetic: bool
    first_event_id: UUID
    last_event_id: UUID
    event_count: int
    created_at: datetime
    updated_at: datetime


class HandoffOut(BaseModel):
    id: UUID
    event_id: UUID
    contact_id: UUID
    job_id: UUID
    reason: str
    status: Literal["open"]
    created_at: datetime


class ConversationJobOut(BaseModel):
    id: UUID
    status: JobStatus
    attempt: int
    error: dict[str, Any] | None
    finished_at: datetime | None


class ConversationTrace(BaseModel):
    simulated: Literal[True]
    notice: str
    event: ConversationEventOut
    job: ConversationJobOut | None
    policy: dict[str, Any] | None
    steps: list[dict[str, Any]]
    reply_intents: list[ReplyIntentOut]
    contacts: list[ContactOut]
    handoffs: list[HandoffOut]
    audit_events: list[AuditEventOut]


InstagramStatus = Literal[
    "not_connected", "needs_account_choice", "connected", "reauthorization_required", "disconnected",
]


class InstagramAccountCandidate(BaseModel):
    id: str
    username: str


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
