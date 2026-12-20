from datetime import datetime
from typing import Generic, Literal, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class MessageResponse(BaseModel):
    message: str


class HealthResponse(BaseModel):
    status: str
    timestamp: datetime
    database: str = "ok"
    version: str = "2.0.0"


class Page(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = Field(ge=1)
    page_size: int = Field(ge=1)
    pages: int


class ProviderField(BaseModel):
    name: str
    label: str
    type: Literal["text", "password", "number", "url", "select"] = "text"
    required: bool = False
    secret: bool = False
    placeholder: str | None = None
    help: str | None = None
    default: str | None = None
    options: list[str] = Field(default_factory=list)


class PortalProviderDescriptor(BaseModel):
    provider: str
    label: str
    description: str
    supports_ingestion: bool
    supports_direct_apply: bool
    config_fields: list[ProviderField] = Field(default_factory=list)
    credential_fields: list[ProviderField] = Field(default_factory=list)
    notes: str | None = None
    docs_url: str | None = None
