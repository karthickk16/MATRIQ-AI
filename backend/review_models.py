"""Demo reviewer attribution and independently supplied evidence contracts."""

from datetime import datetime, timezone
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Reason = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
Identifier = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Status = Literal['pending','approved','rejected','deferred']


class VerifiedAttribute(BaseModel):
    model_config = ConfigDict(extra='forbid')
    value: Text | Annotated[list[Text], Field(min_length=1, max_length=20)]
    unit: Text | None = None
    system: Text | None = None
    meaning: Text | None = None
    order: Literal['as_written'] | None = None
    source_quote: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=2000)]


class TechnicalEvidence(BaseModel):
    model_config = ConfigDict(extra='forbid')
    material_id: Identifier
    verified_by: Text
    verified_at: datetime
    reference: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=1000)]
    source_quote: Annotated[str, StringConstraints(strip_whitespace=True,min_length=1,max_length=4000)]
    verification_reason: Reason
    attributes: dict[str, VerifiedAttribute] = Field(default_factory=dict, max_length=32)
    normalized_category: Text | None = None
    normalized_uom: Text | None = None
    resolved_warnings: list[Text] = Field(default_factory=list,max_length=32)
    critical_attributes: list[Text] = Field(default_factory=list,max_length=32)

    @field_validator('verified_at')
    @classmethod
    def verified_time(cls, value):
        if value.tzinfo is None or value > datetime.now(timezone.utc):
            raise ValueError('verified_at must include a timezone and must not be in the future')
        return value.astimezone(timezone.utc)

    @field_validator('attributes')
    @classmethod
    def attribute_names(cls, value):
        if any(not key.isidentifier() or len(key)>80 for key in value):
            raise ValueError('Attribute names must be identifiers of at most 80 characters')
        return value


class DecisionRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['approved','rejected','deferred']
    reviewer: Text
    reason: Reason
    idempotency_key: Annotated[str,StringConstraints(strip_whitespace=True,min_length=8,max_length=120)]
    target_unified_id: Identifier | None = None
    technical_evidence: list[TechnicalEvidence] = Field(default_factory=list,max_length=20)

    @field_validator('technical_evidence')
    @classmethod
    def unique_materials(cls, value):
        if len({item.material_id for item in value}) != len(value):
            raise ValueError('Supply at most one evidence bundle per material')
        return value
