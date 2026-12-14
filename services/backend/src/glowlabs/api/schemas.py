"""Request bodies. Unknown fields are rejected so a client cannot smuggle
``organization_id`` or similar: tenant identity only ever comes from the
verified session and path."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from glowlabs.domain import goals, summary


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginRequest(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


# Like the login form, these models strip surrounding whitespace from every
# string, passwords included: a password is stored the way login will read it.
_Password = Annotated[str, Field(min_length=12, max_length=1024)]
Role = Literal["owner", "admin", "editor", "reviewer", "viewer"]
_Token = Annotated[str, Field(min_length=20, max_length=200)]


class PasswordChange(_Strict):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: _Password


class MemberUpdate(_Strict):
    role: Role | None = None
    status: Literal["active", "revoked"] | None = None


class InvitationCreate(_Strict):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    role: Role


class InvitationToken(_Strict):
    token: _Token


class InvitationRegister(_Strict):
    token: _Token
    display_name: str = Field(min_length=1, max_length=120)
    password: _Password


_SLUG = r"^[a-z0-9]+(-[a-z0-9]+)*$"


class BrandCreate(_Strict):
    name: str = Field(min_length=1, max_length=120)
    slug: str = Field(min_length=1, max_length=80, pattern=_SLUG)
    industry: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    audience: str | None = Field(default=None, max_length=2000)
    primary_locale: str | None = Field(default=None, max_length=10)
    website_url: str | None = Field(default=None, max_length=500)
    instagram_handle: str | None = Field(default=None, max_length=31)


class BrandUpdate(_Strict):
    # Optimistic concurrency: the version the client last saw.
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, max_length=120)
    description: str | None = Field(default=None, max_length=2000)
    audience: str | None = Field(default=None, max_length=2000)
    primary_locale: str | None = Field(default=None, max_length=10)
    website_url: str | None = Field(default=None, max_length=500)
    instagram_handle: str | None = Field(default=None, max_length=31)


JobKind = Literal[
    "brand_snapshot", "structured_summary", "evidence_brief", "conversation_flow", "instagram_sync",
    "instagram_history",
]


class StructuredSummaryInput(_Strict):
    """Input of a ``structured_summary`` job. The ``fake_*`` fields are
    simulated-outcome controls of the deterministic fake provider, for tests
    and demos; they are accepted only while that provider is the configured
    one and mean nothing to any other provider."""

    fake_behavior: Literal[*summary.FAKE_BEHAVIORS]
    fake_fail_attempts: int = Field(default=0, ge=0, le=9)
    fake_retry_after_seconds: int = Field(default=0, ge=0, le=600)
    fake_report_model: bool = True
    # Recorded and passed through; not interpreted (no routing in this slice).
    requested_model: str | None = Field(default=None, min_length=1, max_length=120)
    deadline_seconds: int = Field(default=5, ge=1, le=60)


class JobCreate(_Strict):
    # ``conversation_flow`` jobs are created by storing an event, never here.
    kind: Literal["brand_snapshot", "structured_summary", "evidence_brief"]
    brand_id: UUID
    # Required for ``structured_summary``; must be absent for ``brand_snapshot``.
    input: StructuredSummaryInput | None = None
    # Required for ``evidence_brief`` (a goal of that brand); absent otherwise.
    goal_id: UUID | None = None

    @model_validator(mode="before")
    @classmethod
    def _empty_input_is_absent(cls, data: Any) -> Any:
        if isinstance(data, dict) and data.get("input") == {} and data.get("kind") == "brand_snapshot":
            data = {key: value for key, value in data.items() if key != "input"}
        return data


# --- Brand goals -------------------------------------------------------------

_Amount = Annotated[Decimal, Field(ge=0, max_digits=20, decimal_places=4)]
GoalType = Literal[*goals.GOAL_TYPES]
GoalMetric = Literal[*goals.METRICS]
GoalDataSource = Literal[*goals.DATA_SOURCES]
GoalUnit = Literal[*goals.UNITS]
GoalDirection = Literal[*goals.DIRECTIONS]
BaselineNullReason = Literal[*goals.BASELINE_NULL_REASONS]
GoalEditableStatus = Literal[*goals.EDITABLE_STATUSES]
_CURRENCY = r"^[A-Z]{3}$"


class GoalCreate(_Strict):
    name: str = Field(min_length=1, max_length=120)
    goal_type: GoalType
    metric: GoalMetric
    metric_label: str | None = Field(default=None, min_length=1, max_length=120)
    data_source: GoalDataSource
    unit: GoalUnit
    currency: str | None = Field(default=None, pattern=_CURRENCY)
    direction: GoalDirection = "increase"
    baseline_value: _Amount | None = None
    baseline_null_reason: BaselineNullReason | None = None
    target_value: _Amount
    starts_on: date
    due_on: date
    status: Literal["draft", "active"] = "active"


class GoalUpdate(_Strict):
    # Optimistic concurrency: the version the client last saw.
    version: int = Field(ge=1)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    goal_type: GoalType | None = None
    metric: GoalMetric | None = None
    metric_label: str | None = Field(default=None, min_length=1, max_length=120)
    data_source: GoalDataSource | None = None
    unit: GoalUnit | None = None
    currency: str | None = Field(default=None, pattern=_CURRENCY)
    direction: GoalDirection | None = None
    baseline_value: _Amount | None = None
    baseline_null_reason: BaselineNullReason | None = None
    target_value: _Amount | None = None
    starts_on: date | None = None
    due_on: date | None = None
    status: GoalEditableStatus | None = None


class VersionOnly(_Strict):
    version: int = Field(ge=1)


class GoalOut(BaseModel):
    id: UUID
    organization_id: UUID
    brand_id: UUID
    name: str
    goal_type: GoalType
    metric: GoalMetric
    metric_label: str | None
    data_source: GoalDataSource
    unit: GoalUnit
    currency: str | None
    direction: GoalDirection
    # Decimals travel as strings so no precision is lost in JSON.
    baseline_value: Decimal | None
    baseline_null_reason: BaselineNullReason | None
    target_value: Decimal
    starts_on: date
    due_on: date
    status: Literal["draft", "active", "achieved", "missed", "archived"]
    archived_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime


class GoalList(BaseModel):
    items: list[GoalOut]


class SyntheticEligibility(_Strict):
    """Facts the messaging policy gate reads. In this slice they are stated by
    whoever builds the synthetic event; nothing measures them."""

    messaging_enabled: bool
    comment_age_hours: float = Field(ge=0, le=100000)
    commenter_is_account: bool = False


_ExternalId = Annotated[str, Field(min_length=1, max_length=200, pattern=r"^[A-Za-z0-9._:\-]+$")]


class SyntheticCommentCreate(_Strict):
    """One invented Instagram comment. No field is read from Instagram."""

    external_event_id: _ExternalId
    post_id: _ExternalId
    comment_id: _ExternalId
    author_id: _ExternalId
    author_username: str = Field(min_length=1, max_length=60, pattern=r"^[A-Za-z0-9._]+$")
    text: str = Field(min_length=1, max_length=1000)
    eligibility: SyntheticEligibility


class InstagramAccountChoice(_Strict):
    ig_user_id: str = Field(min_length=1, max_length=64, pattern=r"^[0-9]+$")


class InstagramLinkCreate(_Strict):
    """A client connection link; it expires after this many hours."""

    expires_in_hours: int = Field(default=72, ge=1, le=168)


class InstagramLinkToken(_Strict):
    """The secret of a client connection link, as the page read it from the
    address fragment. Travels in the body, never in an address."""

    token: str = Field(min_length=20, max_length=200)


class InstagramHistoryStart(_Strict):
    # Most media this run may read; default: the installation's setting.
    max_items: int | None = Field(default=None, ge=1, le=10000)
    # True: start a new import from the newest media instead of resuming.
    restart: bool = False
