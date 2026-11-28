"""Request bodies. Unknown fields are rejected so a client cannot smuggle
``organization_id`` or similar: tenant identity only ever comes from the
verified session and path."""

from __future__ import annotations

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LoginRequest(_Strict):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=1024)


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


class JobCreate(_Strict):
    kind: Literal["brand_snapshot"]
    brand_id: UUID
