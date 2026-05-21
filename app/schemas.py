"""Pydantic schemas for request/response validation."""
from datetime import datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict


class ReferenceImageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    original_filename: str
    file_sha256: str
    phash: str
    dhash: str
    ahash: str
    width: int
    height: int
    size_bytes: int
    created_at: datetime


class VerificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    reference_id: Optional[int]
    reference_name: Optional[str] = None
    query_filename: str
    file_sha256: str
    phash: str
    phash_distance: int
    similarity: float
    histogram_similarity: float
    verdict: str
    threshold: float
    notes: Optional[str]
    created_at: datetime


class VerifyResultMatch(BaseModel):
    reference_id: int
    reference_name: str
    phash_distance: int
    similarity: float
    histogram_similarity: float
    sha256_match: bool
    verdict: str


class VerifyResponse(BaseModel):
    query_filename: str
    query_phash: str
    query_sha256: str
    threshold: float
    matches: list[VerifyResultMatch]
    best_match: Optional[VerifyResultMatch]
