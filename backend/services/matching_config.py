"""Validated, persisted settings shared by the HTTP API and pure engine."""

import math
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field, model_validator

ALGORITHM_VERSION = "3.0.0"


class MatchingLimitError(ValueError):
    """Only intentional, safe limit messages may be returned to API clients."""


class Classification(str, Enum):
    POTENTIAL_DUPLICATE = "POTENTIAL_DUPLICATE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
    SPECIFICATION_CONFLICT = "SPECIFICATION_CONFLICT"
    LOW_SIMILARITY = "LOW_SIMILARITY"


class MatchingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    cosine_weight: float = Field(0.50, ge=0, le=1, strict=True)
    rapidfuzz_weight: float = Field(0.50, ge=0, le=1, strict=True)
    high_threshold: float = Field(85, ge=0, le=100, strict=True)
    candidate_threshold: float = Field(65, ge=0, le=100, strict=True)
    top_k: int = Field(10, ge=1, le=50, strict=True)
    include_within_source: bool = Field(False, strict=True)
    max_records: int = Field(2000, ge=1, le=5000, strict=True)
    max_pairs: int = Field(20000, ge=1, le=50000, strict=True)

    @model_validator(mode="after")
    def validate_scoring(self):
        if not math.isclose(self.cosine_weight + self.rapidfuzz_weight, 1.0, abs_tol=1e-9):
            raise ValueError("Similarity weights must sum to 1")
        if self.high_threshold < self.candidate_threshold:
            raise ValueError("high_threshold must be at least candidate_threshold")
        return self
