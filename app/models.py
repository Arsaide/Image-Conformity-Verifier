"""SQLAlchemy ORM models."""
from datetime import datetime

from sqlalchemy import Column, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import relationship

from app.database import Base


class ReferenceImage(Base):
    """A reference (eталонне) image stored in the system."""

    __tablename__ = "reference_images"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(255), nullable=False, unique=True, index=True)
    original_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_sha256 = Column(String(64), nullable=False, index=True)
    phash = Column(String(32), nullable=False, index=True)
    dhash = Column(String(32), nullable=False)
    ahash = Column(String(32), nullable=False)
    width = Column(Integer, nullable=False)
    height = Column(Integer, nullable=False)
    size_bytes = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    verifications = relationship(
        "Verification",
        back_populates="reference",
        cascade="all, delete-orphan",
    )


class Verification(Base):
    """A single verification attempt against a reference image."""

    __tablename__ = "verifications"

    id = Column(Integer, primary_key=True, index=True)
    reference_id = Column(
        Integer, ForeignKey("reference_images.id", ondelete="CASCADE"), nullable=True, index=True
    )
    query_filename = Column(String(255), nullable=False)
    stored_filename = Column(String(255), nullable=False)
    file_sha256 = Column(String(64), nullable=False)
    phash = Column(String(32), nullable=False)
    phash_distance = Column(Integer, nullable=False)
    similarity = Column(Float, nullable=False)
    histogram_similarity = Column(Float, nullable=False)
    verdict = Column(String(32), nullable=False)
    threshold = Column(Float, nullable=False)
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False, index=True)

    reference = relationship("ReferenceImage", back_populates="verifications")
