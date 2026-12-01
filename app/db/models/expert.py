from __future__ import annotations

from datetime import datetime
from enum import Enum

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.session import Base


class ExpertStatus(str, Enum):
    AWAITING_PAYMENT = "awaiting_payment"
    PENDING = "pending"
    VERIFIED = "verified"
    REJECTED = "rejected"


class ExpertBadgeTier(str, Enum):
    VERIFIED = "verified"
    CREDENTIALLED = "credentialed"
    INSTITUTIONAL = "institutional"


class ConsultationStatus(str, Enum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    DECLINED = "declined"
    CANCELLED = "cancelled"
    COMPLETED = "completed"


class Expert(Base):
    __tablename__ = "experts_expert"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users_customuser.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True,
    )
    profession: Mapped[str] = mapped_column(String(150), nullable=False, index=True)
    license_number: Mapped[str | None] = mapped_column(String(120), nullable=True)
    license_issuer: Mapped[str | None] = mapped_column(String(200), nullable=True)
    bio: Mapped[str | None] = mapped_column(Text, nullable=True)
    expertise_areas: Mapped[str | None] = mapped_column(Text, nullable=True)
    organization: Mapped[str | None] = mapped_column(String(200), nullable=True)
    location: Mapped[str | None] = mapped_column(String(160), nullable=True)
    languages: Mapped[str | None] = mapped_column(String(255), nullable=True)
    consultation_methods: Mapped[str | None] = mapped_column(String(255), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ExpertStatus.PENDING.value, index=True)
    badge_tier: Mapped[str] = mapped_column(String(30), nullable=False, default=ExpertBadgeTier.VERIFIED.value)
    verified_by_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("users_customuser.id", ondelete="SET NULL"),
        nullable=True,
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    slug: Mapped[str] = mapped_column(String(150), unique=True, index=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    user: Mapped["CustomUser"] = relationship(
        back_populates="expert_profile",
        foreign_keys=[user_id],
    )
    verified_by: Mapped["CustomUser | None"] = relationship(foreign_keys=[verified_by_id])


class ExpertAvailability(Base):
    __tablename__ = "experts_availability"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expert_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("experts_expert.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    weekday: Mapped[int] = mapped_column(Integer, nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, default="Africa/Nairobi")
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    expert: Mapped["Expert"] = relationship()


class ConsultationRequest(Base):
    __tablename__ = "experts_consultationrequest"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    expert_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("experts_expert.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    requester_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users_customuser.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    consultation_method: Mapped[str] = mapped_column(String(80), nullable=False)
    topic: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default=ConsultationStatus.PENDING.value, index=True)
    expert_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    expert: Mapped["Expert"] = relationship()
    requester: Mapped["CustomUser"] = relationship(foreign_keys=[requester_id])
